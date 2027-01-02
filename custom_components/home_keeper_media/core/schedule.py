"""When the job of a link runs, and how long it waits before it believes something.

``runner.py`` has the timer and the lock. The caller gives each time in seconds.
"""

from __future__ import annotations

from collections.abc import Iterable


class Schedule:
    """The requests, the timer and the runs of 1 job.

    Requests close together give 1 run. A request during a run gives 1 more run, because
    the first one can have missed the change.
    """

    def __init__(self) -> None:
        #: When the timer fires, or None without a timer.
        self.due: float | None = None
        #: A run waits for the one before. It will see each change up to now.
        self._waiting = False
        self._failed = False

    def request(self, due: float) -> bool:
        """Ask for a run at *due* or sooner. Whether the timer must change."""
        if self.due is not None and self.due <= due:
            return False
        self.due = due
        return True

    def fire(self) -> bool:
        """The timer fired. Whether a new run must start."""
        self.due = None
        is_new = not self._waiting
        self._waiting = True
        return is_new

    def begin(self) -> None:
        """A run begins. It misses each change from now on."""
        self._waiting = False

    def fail(self) -> bool:
        """The job failed. Whether this is the first failure since it worked."""
        is_first = not self._failed
        self._failed = True
        return is_first

    def work(self) -> None:
        """The job worked."""
        self._failed = False


class Waiting:
    """How long some things are already so, such as a to-do item that is missing.

    Another integration can load its data late, so 1 look is not enough.
    """

    def __init__(self, limit: float) -> None:
        self._limit = limit
        self._since: dict[str, float] = {}

    def again(self, key: str) -> None:
        """Start the time of a thing again."""
        self._since.pop(key, None)

    def left(self, keys: Iterable[str], now: float) -> dict[str, float]:
        """The seconds that each key still waits, 0 at the end.

        *keys* has each thing that is so now. The time of another one starts again.
        """
        self._since = {key: self._since.get(key, now) for key in keys}
        return {
            key: max(since + self._limit - now, 0) for key, since in self._since.items()
        }
