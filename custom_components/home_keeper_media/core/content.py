"""What a lookup filled in an item: to fill it, to renew it and to take it out again.

The link of an item is in ``item["refs"]``, as ``{source: id}``. The content goes into
the same fields that a user can type. ``local.lookup`` has 1 row for each item with a
link, and ``row["filled"]`` has a mark for each field:

* a short hash of the value that the lookup put there. While the field has that value,
  the lookup can change it or take it out.
* an empty text if the value belongs to the user. The lookup never changes it again.

So a change of the user needs no extra step, whichever way it comes in. The hash keeps
the row small, and no text of the source stays after the field changes.

The title and the year name the item, so they stay when the content goes away. An item
with no title cannot exist, and an import finds an item by both.

``row["at"]`` is the time of the last read, and it is empty while there is no content.
``row["poster"]`` is the file of the poster of the source. The own poster of the user is
``item["poster"]`` and wins.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from . import transitions
from .fields import MAX_SHORT, text
from .lookup import SOURCES, Content, Ref, check_ref_kind
from .models import (
    Record,
    State,
    blank_item,
    blank_kind,
    blank_lookup,
    check_item,
)
from .transitions import Change, Context, Draft

#: The purpose of the rows in ``local``.
LOCAL = "lookup"
#: The fields that stay when the content goes away.
NAME_FIELDS = ("title", "year")
#: The mark for the poster is beside the marks of the fields.
POSTER = "poster"
#: A record that the source does not have is asked for again after this time. So is a
#: poster that did not come.
TRY_AGAIN = timedelta(days=1)
OWN = "own"
#: The most items that are read in 1 batch, and the seconds to the next batch.
BATCH = 20
PACE = 300.0
#: The seconds after a batch that had all items, so a new link gets its content soon.
QUICK = 10.0
#: The seconds to the next try if the source gives no answer.
RETRY = 900.0
#: A file that nothing names stays for this time, because its change can still come.
KEEP_SECONDS = 60 * 60


@dataclass(frozen=True)
class Reading:
    """The content of a record with its poster, after the read.

    ``poster`` is the name of the saved file, or empty. ``poster_due`` is True if the
    source has a poster that did not come.
    """

    ref: Ref
    content: Content
    language: str
    poster: str = ""
    poster_due: bool = False


# ── Fields ───────────────────────────────────────────────────────────────────


def _read(item: Record, name: str) -> Any:
    section, _, field = name.rpartition(".")
    if section:
        return (item["kinds"].get(section) or blank_kind(section))[field]
    return item[name]


def _with(item: Record, name: str, value: Any) -> Record:
    """A new item with 1 other value."""
    section, _, field = name.rpartition(".")
    if not section:
        return item | {name: value}
    values = (item["kinds"].get(section) or blank_kind(section)) | {field: value}
    return item | {"kinds": item["kinds"] | {section: values}}


def _blank(name: str) -> Any:
    section, _, field = name.rpartition(".")
    return blank_kind(section)[field] if section else blank_item("")[name]


def _is_empty(value: Any) -> bool:
    return value in (None, "", [])


def mark(value: Any) -> str:
    """A short hash of a value."""
    return hashlib.sha256(json.dumps(value).encode()).hexdigest()[:16]


def _is_ours(item: Record, row: Record, name: str) -> bool:
    """Whether the field still has the value that the lookup put there."""
    old = row["filled"].get(name)
    return bool(old) and old == mark(_read(item, name))


def _changed(old: Record, new: Record) -> list[str]:
    return [name for name in new if new[name] != old.get(name)]


# ── What is there ────────────────────────────────────────────────────────────


def ref_of(item: Record) -> Ref | None:
    """The link of an item to a source that this version knows."""
    for source in SOURCES:
        if source in item["refs"]:
            return Ref(source, item["refs"][source])
    return None


def row_of(state: State, item_id: str) -> Record:
    """The row of an item, or a blank one."""
    rows = state["local"].get(LOCAL, {})
    row: Record = rows.get(item_id, {})
    return blank_lookup() | row


def poster_of(state: State, item: Record) -> tuple[str, str] | None:
    """The file of the poster, and ``own`` or the name of its source."""
    if item["poster"]:
        return item["poster"], OWN
    row = row_of(state, item["id"])
    return (row["poster"], row["source"]) if row["poster"] else None


def poster_files(state: State) -> set[str]:
    """Each poster file that the document names."""
    own = {item["poster"] for item in state["items"].values()}
    rows = state["local"].get(LOCAL, {}).values()
    return (own | {row["poster"] for row in rows}) - {None, ""}


def is_own(file: str) -> bool:
    """Whether a file is a picture of the user, and not of a source."""
    return file.startswith(f"{OWN}-")


def unused(state: State, files: Iterable[str]) -> set[str]:
    """The files that the document does not name."""
    return set(files) - poster_files(state)


def sweep(
    state: State, files: Mapping[str, float], now: float
) -> tuple[set[str], set[str]]:
    """Compare the folder with the document: what to delete, and what is missing.

    *files* has the time of the last change of each file, in seconds, as *now* is.
    """
    old = {name for name, time in files.items() if time < now - KEEP_SECONDS}
    return unused(state, old), poster_files(state) - set(files)


def takes_poster(state: State, item_id: str) -> bool:
    """Whether a renewal gets the poster too. The user can have removed it."""
    return bool(row_of(state, item_id)["filled"].get(POSTER) != "")


def leave_out(item: Record, row: Record, out: Record) -> bool:
    """Take the content out of *out*, which is an item in the form of an export.

    Return whether there was content. The fields are gone and not empty, so an import
    into the same home leaves them as they are.
    """
    names = [n for n in row["filled"] if n not in (*NAME_FIELDS, POSTER)]
    found = [name for name in names if _is_ours(item, row, name)]
    for name in found:
        section, _, field = name.rpartition(".")
        (out[section] if section else out).pop(field)
    return bool(found)


# ── Changes ──────────────────────────────────────────────────────────────────


def _put(
    state: State, old: Record, item: Record, row: Record | None, *also: str
) -> Change:
    """Store an item with its row. The event names the changed fields and *also*."""
    draft = Draft(state)
    rows = state["local"].get(LOCAL, {})
    if row is None:
        draft.drop_local(LOCAL, item["id"])
    elif row != rows.get(item["id"]):
        draft.section("local")[LOCAL] = rows | {item["id"]: row}
    changed = list(dict.fromkeys([*_changed(old, item), *also]))
    if item != old:
        draft.put("items", item)
    if changed:
        draft.fire("item_updated", id=item["id"], kind=item["kind"], changed=changed)
    return draft.done(item)


def fill(
    state: State, item_id: str, reading: Reading, ctx: Context, *, link: bool = False
) -> Change:
    """Put the content of a record in an item.

    An empty field gets the value, and a field that the lookup filled gets the new one.
    A value that the user typed, changed or removed stays.

    With *link*, the user selected this record. It becomes the link of the item, and
    each empty field counts as free again, also the poster. Without it, this is a
    renewal: if the link is another one now, nothing changes.
    """
    old = transitions.get(state, "items", item_id)
    ref = reading.ref
    if not link and ref_of(old) != ref:
        return Change(state, dict(old), ())
    before = row_of(state, item_id)
    source = SOURCES[ref.source]
    # The check also gives each value the form that a user value has.
    _, general, sections = check_item(reading.content.values)
    values = general | {
        f"{section}.{field}": value
        for section, fields in sections.items()
        for field, value in fields.items()
    }
    item = old | {"refs": old["refs"] | {ref.source: ref.id}}
    filled: dict[str, str] = {}
    for name in source.fields:
        now = _read(old, name)
        free = _is_empty(now) and (link or name not in before["filled"])
        if not free and not _is_ours(old, before, name):
            filled[name] = ""
            continue
        value = values.get(name, _blank(name))
        item = _with(item, name, value)
        if not _is_empty(value):
            filled[name] = mark(_read(item, name))
    poster, due = reading.poster, reading.poster_due
    if not link and not takes_poster(state, item_id):
        filled[POSTER], poster, due = "", "", False
    row = before | {
        "source": ref.source,
        "id": ref.id,
        "language": reading.language,
        "at": ctx.now,
        "tried": ctx.now if due else "",
        "filled": filled,
        "poster": poster,
        "poster_due": due,
    }
    seen = old["poster"] is None and poster != before["poster"]
    return _put(state, old, item, row, *([POSTER] if seen else []))


def is_unchanged(state: State, start: State, item_id: str) -> bool:
    """Whether the lookup has done nothing with an item since *start*.

    A user can delete, link or refresh an item while a batch is read.
    """
    return item_id in state["items"] and row_of(state, item_id) == row_of(
        start, item_id
    )


def fill_batch(
    state: State,
    start: State,
    readings: Mapping[str, Reading],
    missing: Mapping[str, Ref],
    ctx: Context,
) -> Change:
    """Use all readings of a batch as 1 change, and note the records that are not there.

    *start* is the document from before the reads. An item that is not the same as there
    is left out.
    """
    gone = {k: ref for k, ref in missing.items() if is_unchanged(state, start, k)}
    change = not_found(state, gone, ctx)
    for item_id, reading in readings.items():
        if is_unchanged(state, start, item_id):
            after = fill(change.state, item_id, reading, ctx)
            change = Change(after.state, {}, change.events + after.events)
    return change


def add_item(state: State, data: Record, reading: Reading, ctx: Context) -> Change:
    """Add an item with the content of a record. A value in *data* wins."""
    data = {name: value for name, value in data.items() if not _is_empty(value)}
    kind = data.setdefault("kind", SOURCES[reading.ref.source].kind)
    check_ref_kind(reading.ref, kind)
    start = {"title": reading.content.values["title"]}
    added = transitions.add_item(state, start | data, ctx)
    item_id = added.record["id"]
    if "title" not in data:
        # The lookup gave the title, so a renewal can change it.
        filled = {"title": mark(added.record["title"])}
        row = blank_lookup() | {"filled": filled}
        added = added.then(lambda s, _: transitions.remember(s, LOCAL, item_id, row))
    after = fill(added.state, item_id, reading, ctx, link=True)
    return Change(after.state, after.record, added.events)


def _emptied(item: Record, row: Record, keep: Collection[str]) -> tuple[Record, Record]:
    """An item without the content, and its row. The fields in *keep* stay."""
    marks = {}
    for name in row["filled"]:
        if name == POSTER or not _is_ours(item, row, name):
            marks[name] = ""
        elif name in keep:
            marks[name] = row["filled"][name]
        else:
            item = _with(item, name, _blank(name))
    empty = {"language": "", "at": "", POSTER: "", "poster_due": False}
    return item, row | empty | {"filled": marks}


def unlink_item(state: State, item_id: str) -> Change:
    """Remove the link of an item, and the content that came with it.

    The title stays. This also cleans up after a caller who changed ``refs``.
    """
    old = transitions.get(state, "items", item_id)
    row = row_of(state, item_id)
    item, _ = _emptied(old, row, ("title",))
    item["refs"] = {k: v for k, v in old["refs"].items() if k not in SOURCES}
    gone = row["poster"] and old["poster"] is None
    return _put(state, old, item, None, *([POSTER] if gone else []))


def remove_content(state: State, item_ids: Iterable[str]) -> Change:
    """Take the content out of these items. The links stay, so it can come back.

    All items are 1 change with 1 event, because this can be the full library.
    """
    draft = Draft(state)
    rows = dict(state["local"].get(LOCAL, {}))
    count = 0
    for item_id in item_ids:
        old = state["items"][item_id]
        item, rows[item_id] = _emptied(old, rows[item_id], NAME_FIELDS)
        count += 1
        if item != old:
            draft.put("items", item)
    if count:
        draft.section("local")[LOCAL] = rows
        draft.fire("lookup_data_removed", items=count)
    return draft.done({"items": count})


def not_found(state: State, refs: Mapping[str, Ref], ctx: Context) -> Change:
    """Note that the source does not have these records now. They wait for 1 day."""
    draft = Draft(state)
    rows = {}
    for item_id, ref in refs.items():
        item = state["items"].get(item_id)
        if item is not None and ref_of(item) == ref:
            ids = {"source": ref.source, "id": ref.id}
            rows[item_id] = row_of(state, item_id) | ids | {"tried": ctx.now}
    if rows:
        old = state["local"].get(LOCAL, {})
        draft.section("local")[LOCAL] = old | rows
    return draft.done({})


def lost_posters(state: State, files: Collection[str]) -> Change:
    """Ask for the posters of a source again, whose files are gone."""
    draft = Draft(state)
    rows = state["local"].get(LOCAL, {})
    lost = {
        key: row | {POSTER: "", "poster_due": True, "tried": ""}
        for key, row in rows.items()
        if row[POSTER] in files
    }
    if lost:
        draft.section("local")[LOCAL] = rows | lost
    return draft.done({})


def set_poster(state: State, item_id: str, file: str) -> Change:
    """Give an item its own poster. The caller deletes the file of the one before."""
    old = transitions.get(state, "items", item_id)
    name = text(file, POSTER, MAX_SHORT, required=True)
    rows = state["local"].get(LOCAL, {})
    return _put(state, old, old | {POSTER: name}, rows.get(item_id))


def remove_poster(state: State, item_id: str) -> Change:
    """Remove the poster that the item shows.

    After the own poster goes, the one of the source shows again. If that one goes, a
    renewal does not bring it back.
    """
    old = transitions.get(state, "items", item_id)
    row = state["local"].get(LOCAL, {}).get(item_id)
    if old[POSTER]:
        return _put(state, old, old | {POSTER: None}, row)
    if row is None or not row[POSTER]:
        return Change(state, dict(old), ())
    marks = row["filled"] | {POSTER: ""}
    row = row | {POSTER: "", "poster_due": False, "filled": marks}
    return _put(state, old, old, row, POSTER)


# ── The background work ──────────────────────────────────────────────────────


@dataclass(frozen=True)
class Plan:
    """What to do now, as ids of items. ``read`` has the most urgent one first."""

    unlink: tuple[str, ...]
    remove: tuple[str, ...]
    read: tuple[str, ...]


def _age(stamp: str, now: datetime) -> timedelta:
    """The time since *stamp*. An empty text, and damage, are very old."""
    try:
        return now - datetime.fromisoformat(stamp)
    except (TypeError, ValueError):
        return timedelta.max


def plan(state: State, now: str, languages: Mapping[str, str]) -> Plan:
    """Compare the links with the content.

    *languages* has the language for each source with a key. Without its key, all the
    content of a source must go.
    """
    time = datetime.fromisoformat(now)
    rows = state["local"].get(LOCAL, {})
    refs = {key: ref_of(item) for key, item in state["items"].items()}
    unlink, remove = [], []
    due: list[tuple[str, str]] = []
    for key, ref in refs.items():
        if ref is None:
            if key in rows:
                unlink.append(key)
            continue
        source = SOURCES[ref.source]
        row = rows.get(key) or blank_lookup()
        is_same = Ref(row["source"], row["id"]) == ref
        has_key = ref.source in languages

        age = _age(row["at"], time)
        # After a start, a clock can be behind for some time. So a time after now is
        # no reason to delete content, but it is a reason to read it again.
        is_old = age >= timedelta(days=source.keep_days)
        if row["at"] and (is_old or not (is_same and has_key)):
            remove.append(key)
        if not has_key:
            continue
        if not is_same:
            due.append(("", key))
        elif (
            not timedelta(days=-1) < age < timedelta(days=source.renew_days)
            or row["language"] != languages[ref.source]
            or row["poster_due"]
        ) and not timedelta(0) <= _age(row["tried"], time) < TRY_AGAIN:
            due.append((row["at"], key))
    return Plan(tuple(unlink), tuple(remove), tuple(key for _, key in sorted(due)))


def pause(due: int, *, stopped: bool) -> float:
    """The seconds from a batch to the next one.

    *due* is the number of items that were due before the batch. *stopped* is True if
    the source gave no answer.
    """
    if stopped:
        return RETRY
    return PACE if due > BATCH else QUICK


def tidy(state: State, now: str, languages: Mapping[str, str]) -> Change:
    """Take out what must go. The record has ``read``: the items to read, in order."""
    todo = plan(state, now, languages)
    change = Change(state, {}, ())
    for item_id in todo.unlink:
        change = change.then(lambda s, _, key=item_id: unlink_item(s, key))  # type: ignore[misc]
    if todo.remove:
        change = change.then(lambda s, _: remove_content(s, todo.remove))
    return Change(change.state, {"read": list(todo.read)}, change.events)
