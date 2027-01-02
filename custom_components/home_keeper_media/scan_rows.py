"""The rules between a row of the scan queue and an item of the library.

Pure: no Home Assistant, no clock and no file. ``scans.py`` has the lock and the saves.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Collection, Iterable
from dataclasses import replace

from .core import rules, scan, transitions
from .core.fields import MediaError
from .core.lookup import recognized
from .core.models import Record, State, blank_read
from .core.transitions import Change, Context
from .scan_kit import proposal, readers, store, view
from .scan_kit import queue as q

_PAIR = {"kind", "label"}


def typed_fields(row: q.Row) -> set[str]:
    """The fields of the shown reading that the user typed."""
    return set(row.reading.fields.get("typed", ()) if row.reading else ())


def seen(row: q.Row, item: Record | None) -> str:
    """A mark for the values that the screen shows. It changes when 1 of them does."""
    values = [
        item and rules.scan_values(item),
        row.reading and dict(row.reading.fields),
        row.shown,
    ]
    text = json.dumps(values, sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()[:16]


def differences(row: q.Row, item: Record) -> list[proposal.Difference]:
    """The fields that the shown reading can change in the item."""
    if row.reading is None:
        return []
    return proposal.compare(
        rules.scan_values(item),
        scan.reading_values(item, dict(row.reading.fields)),
        (item["read"] or {}).get("by_hand", ()),
    )


def _photos(row: q.Row, ctx: Context) -> list[Record]:
    return [
        transitions.new_photo(p.file, ctx, side=p.side, seen=row.texts.get(p.side, ""))
        for p in row.photos
    ]


def _read(row: q.Row, ctx: Context, typed: Iterable[str]) -> Record:
    """How the reading that the user confirmed was made."""
    reading = row.reading
    return blank_read(ctx.now) | {
        "by": reading.by if reading else "",
        "name": reading.name if reading else "",
        "certainty": q.certainty(row),
        "by_hand": sorted(typed),
    }


def _add(state: State, row: q.Row, choice: str | None, ctx: Context) -> Change:
    fields = dict(row.reading.fields) if row.reading else {}
    if title := view.chosen(row, choice):
        fields["title"] = title
    return scan.add_scanned(
        state,
        recognized(fields),
        photos=_photos(row, ctx),
        read=_read(row, ctx, typed_fields(row)),
        shelf_id=row.target.get("shelf_id"),
        ctx=ctx,
    )


def _use(state: State, row: q.Row, fields: Collection[str], ctx: Context) -> Change:
    item = transitions.get(state, "items", row.item_id)
    shown = differences(row, item)
    accepted = set(fields)
    if accepted & _PAIR:
        # Only an item of the kind "other" has a label, so 1 goes with the other.
        accepted |= {d.field for d in shown if d.field in _PAIR}
    try:
        values = proposal.accept(rules.scan_values(item), shown, accepted)
    except proposal.StaleProposal as err:
        raise MediaError("scan_changed") from err
    return scan.use_reading(
        state,
        item["id"],
        values,
        photos=_photos(row, ctx),
        read=_read(row, ctx, typed_fields(row) & accepted),
        ctx=ctx,
    )


def confirm(state: State, row: q.Row, data: Record, ctx: Context) -> Change:
    """Add the item of a scan, or change the item that was read again.

    ``data`` can have ``seen``, the mark of what the user saw, and then the ``choice``
    for a new item or the accepted ``fields`` for a proposal.
    """
    item = state["items"].get(row.item_id or "")
    if data.get("seen") not in (None, seen(row, item)):
        raise MediaError("scan_changed")
    if row.item_id is None:
        return _add(state, row, data.get("choice"), ctx)
    return _use(state, row, data.get("fields") or (), ctx)


def confirm_and_keep(
    state: State, queue: q.Queue, row: q.Row, data: Record, ctx: Context, now: float
) -> Change:
    """Confirm a scan, and put the queue in the document, in 1 change.

    The save can wait for other saves, and the AI can end its request in that time. So
    ``row`` is the scan at the tap of the user, and ``queue`` is the newest queue. The
    request then ended after the tap, and its event says so.
    """
    change = confirm(state, row, data, ctx)
    item = change.record
    # Raises an error if the scan was confirmed before.
    tapped = q.confirm(q.Queue(rows=(row,)), row.id, item["id"], now).rows
    after = q.confirmed(queue, row.id, item["id"], now, len(row.readings))
    if any(r.id == row.id and _busy(r) for r in _stored(state).rows):
        rows = (tapped[0] if tapped and r.id == row.id else r for r in queue.rows)
        queue = replace(queue, rows=tuple(rows))
    change = change.then(lambda s, _: keep(s, queue)).then(lambda s, _: keep(s, after))
    return change.then(lambda s, _: Change(s, item, ()))


def _newest_photos(
    item: Record | None, queue: q.Queue
) -> tuple[tuple[q.Photo, ...], dict[str, str]]:
    """The photo of each side, and its text. Those of an open scan are newer."""
    photos: dict[str, q.Photo] = {}
    texts: dict[str, str] = {}
    for p in item["photos"] if item else ():
        photos[p["side"]] = q.Photo(file=p["file"], side=p["side"])
        texts[p["side"]] = p["text"]
    for row in queue.rows:
        if item and row.item_id == item["id"]:
            photos |= {p.side: p for p in row.photos}
            texts |= {p.side: row.texts.get(p.side, "") for p in row.photos}
    return tuple(photos.values()), {side: text for side, text in texts.items() if text}


def read_again(
    state: State,
    queue: q.Queue,
    item_ids: Iterable[str],
    *,
    reader: readers.Reader,
    user_id: str,
    now: float,
    new_id: Callable[[], str],
) -> tuple[q.Queue, list[str], list[str]]:
    """Give each item 1 scan with its photos. Return the queue, its scans and the rest.

    An item that is gone, that has no photo, or that has nothing for this reader, is in
    the rest. If an item has an open scan, the photos that the user took for it stay.
    """
    scans: list[str] = []
    skipped: list[str] = []
    for item_id in item_ids:
        item = state["items"].get(item_id)
        photos, texts = _newest_photos(item, queue)
        if item is None or not photos:
            skipped.append(item_id)
            continue
        row = q.Row(
            id=new_id(),
            user_id=user_id,
            created=now,
            changed=now,
            photos=photos,
            texts=texts,
            reader=reader,
            item_id=item_id,
        )
        try:
            queue, scan_id = q.read_again(queue, row)
        except q.QueueError:
            skipped.append(item_id)
        else:
            scans.append(scan_id)
    return queue, scans, skipped


def without_item_photos(queue: q.Queue) -> q.Queue:
    """The queue after the photos of all items are deleted."""
    for row in queue.rows:
        if row.item_id is not None:
            queue = q.photos_deleted(queue, row.item_id)
    return queue


def used_files(
    queue: q.Queue, of_items: Collection[str], sent: Iterable[Collection[str]]
) -> set[str]:
    """The photos that must stay: of an item, of a scan, or that an AI reads now."""
    return q.used_files(queue).union(of_items, *sent)


def _stored(state: State) -> q.Queue:
    """The queue in the document."""
    return store.load(state["local"].get(scan.LOCAL, {}).get(scan.QUEUE))


def keep(state: State, queue: q.Queue) -> Change:
    """Put the queue in the document, with an event for each scan that the AI ended.

    The user can confirm a scan while the AI still reads it. If the AI then gives no
    answer, the scan leaves the queue, and its event has the state ``failed``.

    A home with no scan gets no row for the queue.
    """
    old = _stored(state)
    row = None if queue == q.Queue() else store.dump(queue)
    change = transitions.remember(state, scan.LOCAL, scan.QUEUE, row)
    draft = transitions.Draft(change.state)
    busy = {r.id for r in old.rows if _busy(r)}
    for r in queue.rows:
        if r.id in busy and not _busy(r):
            draft.fire(
                "scan_reading_finished", id=r.id, item_id=r.item_id, state=r.state
            )
    there = {r.id for r in queue.rows}
    for r in old.rows:
        if r.state == q.DONE and r.id not in there and r.item_id in state["items"]:
            draft.fire(
                "scan_reading_finished", id=r.id, item_id=r.item_id, state=q.FAILED
            )
    return change.then(lambda _, record: draft.done(record))


def _busy(row: q.Row) -> bool:
    """True if the row waits for the AI, or if the AI still has it."""
    return row.state == q.WAITING or row.request is not None


def lost_items(state: State, queue: q.Queue) -> set[str]:
    """The items that have a scan, and that are not in the library any more."""
    return {r.item_id for r in queue.rows if r.item_id} - set(state["items"])
