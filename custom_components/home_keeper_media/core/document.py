"""Read the stored document. The reader never loses data that it cannot read.

A document from a newer version, or a document with damage, raises an error. The caller
then starts nothing and writes nothing, so the file stays as it is. Sections and
fields that this version does not know stay in the document. A field that an older
version did not have gets its default value.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from . import marks
from .fields import MediaError
from .models import (
    FORMAT,
    KINDS,
    MAP_SECTIONS,
    PLACE_SECTIONS,
    Record,
    State,
    blank_copy,
    blank_item,
    blank_kind,
    blank_loan,
    blank_lookup,
    blank_person,
    blank_photo,
    blank_place,
    blank_read,
    blank_status,
    empty_state,
)
from .rules import problems

#: The type of a field that can be None. Each other such field is a text.
_TYPES: dict[str, tuple[type, ...]] = {
    "year": (int,),
    "runtime": (int,),
    "rating": (int,),
    "yearly_goal": (int,),
    "price": (int, float),
    "value": (int, float),
    "wishlist": (dict,),
    "read": (dict,),
}


def _damaged(section: str) -> MediaError:
    return MediaError("document_damaged", section=section)


def _fill(section: str, record: Any, blank: Record) -> Record:
    """*record* with each missing field, if each field has the correct type."""
    if not isinstance(record, dict):
        raise _damaged(section)
    for name, default in blank.items():
        value = record.get(name, default)
        if default is None:
            ok = value is None or type(value) in _TYPES.get(name, (str,))
        else:
            ok = type(value) is type(default)
        if not ok:
            raise _damaged(f"{section}.{name}")
    return blank | record


def _all(section: str, record: Any, blank: Record) -> None:
    """Check a record that has no default for a missing field."""
    _fill(section, record, blank)
    if not blank.keys() <= record.keys():
        raise _damaged(section)


def _item(record: Any) -> Record:
    item = _fill("items", record, blank_item(""))
    kind = item["kind"]
    if kind not in KINDS:
        raise MediaError("document_unknown_kind", kind=kind, kinds=", ".join(KINDS))
    if item["wishlist"] is not None:
        wish = {"person_id": "", "buy": False, "added_at": ""}
        _all("items.wishlist", item["wishlist"], wish)
    for photo in item["photos"]:
        _all("items.photos", photo, blank_photo())
    if item["read"] is not None:
        _all("items.read", item["read"], blank_read(""))
    kinds: dict[str, Any] = item["kinds"]
    for name in KINDS.keys() & kinds.keys():
        kinds = kinds | {name: _fill(f"items.{name}", kinds[name], blank_kind(name))}
    return item | {"kinds": kinds}


def _rows(rows: Any) -> Record:
    """The status rows of 1 person."""
    checked = _fill("statuses", rows, {})
    # The status can be None.
    blank = blank_status("") | {"status": None}
    return {k: _fill("statuses", v, blank) for k, v in checked.items()}


def _lookup(record: Any) -> Record:
    """What a lookup filled in 1 item."""
    row = _fill("local.lookup", record, blank_lookup())
    if not all(isinstance(value, str) for value in row["filled"].values()):
        raise _damaged("local.lookup.filled")
    return row


_READERS: dict[str, Callable[[Any], Record]] = {
    **{
        section: lambda record, name=section: _fill(name, record, blank_place(name))
        for section in PLACE_SECTIONS
    },
    "items": _item,
    "copies": lambda record: _fill("copies", record, blank_copy("")),
    "loans": lambda record: _fill("loans", record, blank_loan("")),
    "people": lambda record: _fill("people", record, blank_person()),
    "statuses": _rows,
    "local": lambda rows: _fill("local", rows, {}),
}


def load(raw: Any) -> State:
    """The document from its stored form. None is a new installation.

    The result obeys each rule in :func:`~.rules.problems`.
    """
    if raw is None:
        return empty_state()
    if not isinstance(raw, dict):
        raise _damaged("document")
    version = raw.get("format")
    if type(version) is not int or version < 1:
        raise _damaged("format")
    if version > FORMAT:
        raise MediaError("document_newer", format=version, known=FORMAT)
    # A change of the format adds its step here, before the document gets the number.
    state: State = empty_state() | raw | {"format": FORMAT}
    if not isinstance(state["shelf_owner"], str | None):
        raise _damaged("shelf_owner")
    for name in MAP_SECTIONS:
        if not isinstance(state[name], dict):
            raise _damaged(name)
        state[name] = {key: _READERS[name](row) for key, row in state[name].items()}
    if marks.LOCAL in state["local"]:
        rows = state["local"][marks.LOCAL]
        state["local"][marks.LOCAL] = {
            key: _lookup(row) for key, row in rows.items() if key in state["items"]
        }
    if broken := problems(state):
        raise _damaged(broken[0])
    return state
