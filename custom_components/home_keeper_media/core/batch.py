"""The reads in the background: which one is next, when to stop, and when to go on.

``lookups.py`` asks the source and has the clock of the event loop. All it does between
2 reads is to ask a :class:`Batch`, and between 2 batches to ask a :class:`Pace`.
"""

from __future__ import annotations

from dataclasses import dataclass

from .content import Reading, fill, missed
from .fields import MediaError
from .lookup import Ref
from .marks import ref_of, row_of, wants_poster
from .models import Record, State
from .transitions import Change, Context

#: The most items that are read in 1 batch, and the seconds to the next batch.
BATCH = 20
PACE = 300.0
#: The seconds after a batch that had all items, so a new link gets its content soon.
QUICK = 10.0
#: The seconds to the next try if the source gives no answer.
RETRY = 900.0
#: After this many records with a bad reply, one after the other, the source is down.
MAX_BAD = 3


@dataclass(frozen=True)
class Read:
    """The next read: the link of an item, its row, and whether it gets a poster."""

    item_id: str
    ref: Ref
    row: Record
    poster: bool


class Batch:
    """The reads of 1 batch.

    An error of 1 record does not stop the others. That record waits for some time, see
    :func:`~.content.pause_after`. Each other error says that no read can work now.
    """

    def __init__(self, start: State, due: list[str]) -> None:
        self._start = start
        self._left = due[:BATCH]
        self._has_more = len(due) > BATCH
        self._now: Read | None = None
        self._bad = 0
        self.readings: dict[str, Reading] = {}
        self.failed: dict[str, Ref] = {}
        self.stopped = False

    def next(self, state: State) -> Read | None:
        """The next read, or None at the end."""
        self._now = None
        while self._left and not self.stopped:
            item_id = self._left.pop(0)
            if not is_unchanged(state, self._start, item_id):
                continue
            if ref := ref_of(state["items"][item_id]):
                row = row_of(state, item_id)
                poster = wants_poster(row, link=False)
                self._now = Read(item_id, ref, row, poster)
                break
        return self._now

    def took(self, reading: Reading) -> None:
        """The read gave this content."""
        assert self._now is not None
        self.readings[self._now.item_id] = reading
        self._bad = 0

    def fail(self, key: str) -> None:
        """The read gave an error with this key."""
        assert self._now is not None
        if key not in ("lookup_not_found", "lookup_bad_reply"):
            self.stopped = True
            return
        self.failed[self._now.item_id] = self._now.ref
        self._bad = self._bad + 1 if key == "lookup_bad_reply" else 0
        self.stopped = self._bad >= MAX_BAD

    def step(self, state: State, ctx: Context) -> Change:
        """Use all readings as 1 change, and note the records that failed.

        A user can change an item during the reads. That item is left out.
        """
        failed = dict(self.failed)
        change = Change(state, {}, ())
        for item_id, reading in self.readings.items():
            if is_unchanged(state, self._start, item_id):
                try:
                    after = fill(change.state, item_id, reading, ctx)
                except MediaError:
                    # 1 reading with a bad value must not stop the others.
                    failed[item_id] = reading.ref
                else:
                    change = Change(after.state, {}, change.events + after.events)
        failed = {
            k: r for k, r in failed.items() if is_unchanged(state, self._start, k)
        }
        return change.then(lambda s, _: missed(s, failed, ctx))

    def pause(self) -> float:
        """The seconds to the next batch."""
        if self.stopped:
            return RETRY
        return PACE if self._has_more else QUICK


def is_unchanged(state: State, start: State, item_id: str) -> bool:
    """Whether nothing of the lookup of an item is another one than in *start*.

    A change of a field by the user changes a mark, so it counts too.
    """
    return item_id in state["items"] and row_of(state, item_id) == row_of(
        start, item_id
    )


class Pace:
    """The time of the next batch, in seconds of the event loop."""

    def __init__(self) -> None:
        self._next = 0.0
        self._number = 0

    def left(self, now: float) -> float:
        """The seconds until a batch can start."""
        return max(self._next - now, 0.0)

    def start(self, now: float) -> int:
        """A batch starts. The result is for :meth:`end`.

        The long wait stays if the batch never ends, such as with a full disk.
        """
        self._next = now + RETRY
        return self._number

    def end(self, number: int, due: float) -> None:
        """The batch ended, and the next one is *due* then.

        After :meth:`restart`, an old batch says nothing about the next one.
        """
        if number == self._number:
            self._next = due

    def restart(self) -> None:
        """There is a new token, so the next batch starts at once."""
        self._number += 1
        self._next = 0.0
