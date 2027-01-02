"""What a lookup filled in an item: to fill it, to renew it and to take it out again.

``marks.py`` knows which values belong to the lookup. ``row["at"]`` is the time of the
last read, and it is empty while there is no content. ``row["tried"]`` is the time of
the last read that failed, and ``row["fails"]`` is the number of them. ``row["poster"]``
is the file of the poster of the source. The own poster of the user is
``item["poster"]`` and wins.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum, auto
from typing import Any

from . import transitions
from .fields import MAX_SHORT, MediaError, text
from .lookup import SOURCES, Content, Ref, check_ref_kind
from .marks import (
    EXPORTED,
    LOCAL,
    NAME_FIELDS,
    POSTER,
    blank,
    emptied,
    has_id,
    is_ours,
    mark,
    read,
    ref_of,
    row_of,
    sees_poster_go,
    to_export,
    unlinked,
    wants_poster,
    with_value,
)
from .models import Record, State, blank_lookup, check_item
from .transitions import Change, Context, Draft

OWN = "own"
#: How long a record waits after a read that failed, and the most. There must be some
#: tries between ``renew_days`` and ``keep_days`` of a source.
FIRST_PAUSE = timedelta(hours=1)
MAX_PAUSE = timedelta(days=8)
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


class NoPoster(Enum):
    """Why a read has no file of a poster."""

    #: The item wants none, or the source has none. An error 404 says the same.
    NONE = auto()
    #: The source gave no answer.
    FAILED = auto()
    #: The source gave an answer that is not a picture.
    NOT_A_PICTURE = auto()


def reading(
    ref: Ref, content: Content, language: str, row: Record, poster: str | NoPoster
) -> Reading:
    """The content of a record with the saved file of its *poster*.

    If the source has a poster that did not come, the one that is there stays, if it is
    the poster of the same record. A pass then asks again. So an error page with the
    status 200 deletes no good poster.
    """
    if poster is NoPoster.NONE:
        return Reading(ref, content, language)
    if isinstance(poster, str):
        return Reading(ref, content, language, poster)
    old = row[POSTER] if _is_of(row, ref) else ""
    return Reading(ref, content, language, old, poster_due=True)


def _is_of(row: Record, ref: Ref) -> bool:
    """Whether the row is about this record."""
    return Ref(row["source"], row["id"]) == ref


# ── Fields ───────────────────────────────────────────────────────────────────


def _is_empty(value: Any) -> bool:
    return value in (None, "", [])


def _changed(old: Record, new: Record) -> list[str]:
    return [name for name in new if new[name] != old.get(name)]


# ── What is there ────────────────────────────────────────────────────────────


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


def leave_out(item: Record, row: Record, out: Record) -> bool:
    """Take the content out of *out*, which is an item in the form of an export.

    Return whether there was content. The fields are gone and not empty, so an import
    into the same home leaves them as they are. The marks of the user go with it.
    """
    names = [n for n in row["filled"] if n not in (*NAME_FIELDS, POSTER)]
    found = [name for name in names if is_ours(item, row, name)]
    for name in found:
        section, _, field = name.rpartition(".")
        (out[section] if section else out).pop(field)
    if marks := to_export(item, row):
        out[EXPORTED] = marks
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
    if link:
        # The kind can be another one since the start of the read.
        check_ref_kind(ref, old["kind"])
    elif ref_of(old) != ref:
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
        now = read(old, name)
        free = _is_empty(now) and (link or name not in before["filled"])
        if not free and not is_ours(old, before, name):
            filled[name] = ""
            continue
        value = values.get(name, blank(name))
        item = with_value(item, name, value)
        if not _is_empty(value):
            filled[name] = mark(read(item, name))
    poster, due = reading.poster, reading.poster_due
    if not wants_poster(before, link=link):
        filled[POSTER], poster, due = "", "", False
    row = before | {
        "source": ref.source,
        "id": ref.id,
        "language": reading.language,
        "at": ctx.now,
        "tried": ctx.now if due else "",
        "fails": (before["fails"] + 1 if _is_of(before, ref) else 1) if due else 0,
        "filled": filled,
        "poster": poster,
        "poster_due": due,
    }
    seen = old["poster"] is None and poster != before["poster"]
    return _put(state, old, item, row, *([POSTER] if seen else []))


def input_for(data: Record, ref: Ref) -> Record:
    """The input for a new item from a record. An empty field is as one not given.

    Raise ``MediaError`` if the source does not have the kind.
    """
    data = {name: value for name, value in data.items() if not _is_empty(value)}
    check_ref_kind(ref, data.setdefault("kind", SOURCES[ref.source].kind))
    return data


def refresh(
    state: State,
    start: State,
    item_id: str,
    reading: Reading,
    ctx: Context,
    *,
    link: bool,
) -> Change:
    """Use the reading that a user asked for. *start* is the document before the read.

    If another user changed the link during the read, that later change wins.
    """
    old = transitions.get(state, "items", item_id)
    if ref_of(old) != ref_of(transitions.get(start, "items", item_id)):
        raise MediaError("lookup_changed")
    return fill(state, item_id, reading, ctx, link=link)


def add_item(state: State, data: Record, reading: Reading, ctx: Context) -> Change:
    """Add an item with the content of a record. A value in *data* wins."""
    data = input_for(data, reading.ref)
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


def unlink_item(state: State, item_id: str) -> Change:
    """Remove the link of an item, and the content that came with it.

    The title stays. This also cleans up after a caller who changed ``refs``, and it
    removes an id of a source for another kind, which older versions could store.
    """
    old = transitions.get(state, "items", item_id)
    row = row_of(state, item_id)
    gone = [POSTER] if sees_poster_go(old, row) else []
    return _put(state, old, unlinked(old, row), None, *gone)


def remove_content(state: State, item_ids: Iterable[str]) -> Change:
    """Take the content out of these items. The links stay, so it can come back.

    All items are 1 change with 1 event, because this can be the full library.
    """
    draft = Draft(state)
    rows = dict(state["local"].get(LOCAL, {}))
    count = 0
    for item_id in item_ids:
        old = state["items"][item_id]
        item, rows[item_id] = emptied(old, rows[item_id], NAME_FIELDS)
        count += 1
        if item != old:
            draft.put("items", item)
    if count:
        draft.section("local")[LOCAL] = rows
        draft.fire("lookup_data_removed", items=count)
    return draft.done({"items": count})


def missed(state: State, refs: Mapping[str, Ref], ctx: Context) -> Change:
    """Note that the reads of these records failed. Each one waits for some time."""
    draft = Draft(state)
    rows = {}
    for item_id, ref in refs.items():
        item = state["items"].get(item_id)
        if item is not None and ref_of(item) == ref:
            row = row_of(state, item_id)
            ids = {"source": ref.source, "id": ref.id}
            fails = row["fails"] + 1 if _is_of(row, ref) else 1
            rows[item_id] = row | ids | {"tried": ctx.now, "fails": fails}
    if rows:
        old = state["local"].get(LOCAL, {})
        draft.section("local")[LOCAL] = old | rows
    return draft.done({})


def lost_posters(state: State, files: Collection[str]) -> Change:
    """Ask for the posters of a source again, whose files are gone."""
    draft = Draft(state)
    rows = state["local"].get(LOCAL, {})
    lost = {
        key: row | {POSTER: "", "poster_due": True, "tried": "", "fails": 0}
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


def pause_after(fails: int) -> timedelta:
    """How long a record waits after this many failed reads, one after the other.

    It can be a record that the source does not have, one with a bad reply, or a poster
    that did not come. Each pause is 4 times as long as the one before, up to 8 days.
    """
    return min(FIRST_PAUSE * 4 ** min(max(fails, 1) - 1, 5), MAX_PAUSE)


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
    unlink, remove = [], []
    due: list[tuple[str, str]] = []
    for key, item in state["items"].items():
        if (ref := ref_of(item)) is None:
            if key in rows or has_id(item):
                unlink.append(key)
            continue
        source = SOURCES[ref.source]
        row = rows.get(key) or blank_lookup()
        is_same = _is_of(row, ref)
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
        ) and not timedelta(0) <= _age(row["tried"], time) < pause_after(row["fails"]):
            due.append((row["at"], key))
    return Plan(tuple(unlink), tuple(remove), tuple(key for _, key in sorted(due)))


def tidy(state: State, now: str, languages: Mapping[str, str]) -> Change:
    """Take out what must go. The record has ``read``: the items to read, in order."""
    todo = plan(state, now, languages)
    change = Change(state, {}, ())
    for item_id in todo.unlink:
        change = change.then(lambda s, _, key=item_id: unlink_item(s, key))  # type: ignore[misc]
    if todo.remove:
        change = change.then(lambda s, _: remove_content(s, todo.remove))
    return Change(change.state, {"read": list(todo.read)}, change.events)
