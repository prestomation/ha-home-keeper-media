"""Which values of an item belong to a lookup, and which ones to the user.

The link of an item is in ``item["refs"]``, as ``{source: id}``. The content goes into
the same fields that a user can type. ``local.lookup`` has 1 row for each item with a
link, and ``row["filled"]`` has a mark for each field:

* a short hash of the value that the lookup put there. While the field has that value,
  the lookup can change it or take it out.
* an empty text if the value belongs to the user, also an empty value. The lookup never
  changes it again.

Each change of the user comes through :func:`touched` or :func:`imported`. The hash
keeps the row small, and no text of the source stays after the field changes.

The title and the year name the item, so they stay when the content goes away. An item
with no title cannot exist, and an import finds an item by both.

An export has the marks, but no hash of content that it leaves out. So in a new home, a
field that the user emptied stays empty, and a renewal can change the title and the year
of the source.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Collection, Mapping
from typing import Any

from .fields import MediaError
from .lookup import SOURCES, Ref, check_ref_kind
from .models import Record, State, blank_item, blank_kind, blank_lookup

#: The purpose of the rows in ``local``.
LOCAL = "lookup"
#: The fields that stay when the content goes away.
NAME_FIELDS = ("title", "year")
#: The mark for the poster is beside the marks of the fields.
POSTER = "poster"
#: The field for the marks in a row of an export.
EXPORTED = "lookup_marks"
_MARK = re.compile("[0-9a-f]{16}|")
_FIELDS = tuple(name for source in SOURCES.values() for name in source.fields)


# ── Fields ───────────────────────────────────────────────────────────────────


def read(item: Record, name: str) -> Any:
    """The value of a field, such as ``year`` or ``movie.runtime``."""
    section, _, field = name.rpartition(".")
    if section:
        return (item["kinds"].get(section) or blank_kind(section))[field]
    return item[name]


def with_value(item: Record, name: str, value: Any) -> Record:
    """A new item with 1 other value."""
    section, _, field = name.rpartition(".")
    if not section:
        return item | {name: value}
    values = (item["kinds"].get(section) or blank_kind(section)) | {field: value}
    return item | {"kinds": item["kinds"] | {section: values}}


def blank(name: str) -> Any:
    """The value of a field that is empty."""
    section, _, field = name.rpartition(".")
    return blank_kind(section)[field] if section else blank_item("")[name]


def mark(value: Any) -> str:
    """A short hash of a value."""
    return hashlib.sha256(json.dumps(value).encode()).hexdigest()[:16]


# ── Rows ─────────────────────────────────────────────────────────────────────


def ref_of(item: Record) -> Ref | None:
    """The link of an item to a source that this version knows.

    An id of a source for another kind is no link. Ask only this function for the link.
    """
    for name, source in SOURCES.items():
        if name in item["refs"] and source.kind == item["kind"]:
            return Ref(name, item["refs"][name])
    return None


def has_id(item: Record) -> bool:
    """Whether the item names a record of a source, also of one for another kind."""
    return any(name in item["refs"] for name in SOURCES)


def check_new_ids(old: Mapping[str, str], item: Record) -> None:
    """Refuse a new id of a source that is for another kind. *old* are the ids before.

    An old id is no error, so a caller can send the full item with a new kind.
    """
    for name in SOURCES:
        if (ref := item["refs"].get(name)) is not None and ref != old.get(name):
            check_ref_kind(Ref(name, ref), item["kind"])


def row_of(state: State, item_id: str) -> Record:
    """The row of an item, or a blank one."""
    rows = state["local"].get(LOCAL, {})
    row: Record = rows.get(item_id, {})
    return blank_lookup() | row


def is_ours(item: Record, row: Record, name: str) -> bool:
    """Whether the field still has the value that the lookup put there."""
    old = row["filled"].get(name)
    return bool(old) and old == mark(read(item, name))


def wants_poster(row: Record, *, link: bool) -> bool:
    """Whether a read gets the poster too.

    The user can have removed it, and then only a new *link* brings one again.
    """
    return link or row["filled"].get(POSTER) != ""


# ── To take the content out ──────────────────────────────────────────────────


def emptied(item: Record, row: Record, keep: Collection[str]) -> tuple[Record, Record]:
    """An item without the content, and its row. The fields in *keep* stay."""
    marks = {}
    for name in row["filled"]:
        if name == POSTER or not is_ours(item, row, name):
            marks[name] = ""
        elif name in keep:
            marks[name] = row["filled"][name]
        else:
            item = with_value(item, name, blank(name))
    empty = {"language": "", "at": "", POSTER: "", "poster_due": False}
    return item, row | empty | {"filled": marks}


def unlinked(item: Record, row: Record, new: Collection[str] = ()) -> Record:
    """An item without its link and the content that came with it. The title stays.

    *new* has the sources whose id came with this change. Such an id stays, if the
    source is for the kind of the item.
    """
    item, _ = emptied(item, row, ("title",))
    refs = {
        name: ref
        for name, ref in item["refs"].items()
        if name not in SOURCES or (name in new and SOURCES[name].kind == item["kind"])
    }
    return item | {"refs": refs}


def sees_poster_go(old: Record, row: Record) -> bool:
    """Whether the item shows another picture after the poster of the source goes."""
    return bool(row[POSTER]) and old[POSTER] is None


# ── Changes of the user ──────────────────────────────────────────────────────


def _changed(old: Record, new: Record) -> list[str]:
    return [name for name in _FIELDS if read(old, name) != read(new, name)]


def _with_marks(row: Record, filled: dict[str, str]) -> Record | None:
    return None if filled == row["filled"] else row | {"filled": filled}


def touched(state: State, old: Record, new: Record) -> Record | None:
    """The new row after a user changed an item, or None if it stays as it is."""
    rows = state["local"].get(LOCAL, {})
    if old["id"] not in rows and ref_of(new) is None:
        return None
    row = row_of(state, old["id"])
    return _with_marks(row, row["filled"] | dict.fromkeys(_changed(old, new), ""))


# ── Export and import ────────────────────────────────────────────────────────


def to_export(item: Record, row: Record) -> dict[str, str]:
    """The marks for a row of an export."""
    if not has_id(item):
        return {}
    out = {}
    for name, old in row["filled"].items():
        if name == POSTER or not is_ours(item, row, name):
            out[name] = ""
        elif name in NAME_FIELDS:
            out[name] = old
    return out


def from_export(data: Record) -> dict[str, str]:
    """The checked marks of a row. A field that this version does not know is out."""
    marks = data.get(EXPORTED) or {}
    if not isinstance(marks, dict) or not all(
        isinstance(value, str) and _MARK.fullmatch(value) for value in marks.values()
    ):
        raise MediaError("invalid_field", field=EXPORTED)
    return {name: marks[name] for name in (*_FIELDS, POSTER) if name in marks}


def without_foreign(
    kind: str, values: Record, given: dict[str, str]
) -> tuple[Record, dict[str, str]]:
    """The general fields and the marks of a row of a file, without a wrong link.

    A file of an older version can have an id of a source for another kind. It goes, and
    so does each value that came with it. The title stays.
    """
    refs = values.get("refs", {})
    foreign = {name for name in refs if name in SOURCES and SOURCES[name].kind != kind}
    if not foreign:
        return values, given
    gone = {n for n in values if n != "title" and given.get(n) == mark(values[n])}
    kept = {name: value for name, value in values.items() if name not in gone}
    return kept | {"refs": {n: r for n, r in refs.items() if n not in foreign}}, {}


def imported(
    state: State, old: Record | None, new: Record, given: dict[str, str], *, found: bool
) -> Record | None:
    """The new row after an import, or None if it stays as it is.

    *given* has the marks of the file. An item that the import *found* by its title has
    the values of this home, so no hash of the file is for them.
    """
    if ref_of(new) is None:
        return None
    row = row_of(state, new["id"])
    if found:
        given = {name: value for name, value in given.items() if not value}
    if row[POSTER]:
        given = {name: value for name, value in given.items() if name != POSTER}
    changed = _changed(old, new) if old else []
    return _with_marks(
        row, given | row["filled"] | {name: given.get(name, "") for name in changed}
    )
