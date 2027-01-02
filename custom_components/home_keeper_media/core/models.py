"""The records of the library, and the fields that a caller can set.

The document has these sections. Each one is a map by id::

    rooms, bookcases, shelves   the places
    items                       a title: a film, an album, a game
    copies                      1 disc, box or file of an item
    loans                       a copy that is out, or an item that came in
    statuses                    {person_id: {item_id: row}}
    people                      {person_id: settings}
    local                       what only this installation knows, such as a task id

``shelf_owner`` is the id of the config entry of Home Keeper Library while that
integration owns the places, or None.

An item has general fields and a ``kind``. The fields of 1 kind are in
``item["kinds"][kind]``. A change of the kind leaves each of these sections in place,
so the change back gives the same item. ``KINDS`` names the kinds of this version. A
later version adds a kind with 1 more entry.

``local`` has 1 map for each purpose: ``tasks`` by loan id, ``todo`` by item id,
``todo_remove`` for the to-do items that must go, ``lookup`` by item id for what a
lookup filled in the item (``marks.py``), and ``scan`` for the queue of the scans and
the settings of the scanner.

``poster`` of an item is the file of the picture that the user gave, or None.

``read`` of an item tells how a scan read it: the reader, its certainty, the time, and
the fields that the user typed. It is None for an item with no scan.

The ``status`` of a row can be None. The person then has only a rating, dates or notes.

The id of a record is 32 hexadecimal digits. Home Keeper Library keeps only such an id
when it gets a place, and the merge of the places needs equal ids.
"""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from typing import Any

from .fields import (
    MAX_LONG,
    MAX_NAME,
    MAX_NOTE,
    MAX_ORDER,
    MAX_SHORT,
    MAX_TIMES,
    MAX_TITLE,
    Check,
    MediaError,
    barcode,
    boolean,
    choice,
    choice_of,
    choice_or_none,
    count_of,
    id_or_none,
    int_of,
    iso_date,
    money,
    str_list,
    str_map,
    text,
    text_of,
)

Record = dict[str, Any]
State = dict[str, Any]

#: The format of the document and of the export. It goes up when an older version
#: cannot read the data.
FORMAT = 1

PLACE_SECTIONS = ("rooms", "bookcases", "shelves")
RECORD_SECTIONS = (*PLACE_SECTIONS, "items", "copies", "loans")
MAP_SECTIONS = (*RECORD_SECTIONS, "statuses", "people", "local")
#: ``section: (parent field, parent section)``, the parents first.
PARENTS: dict[str, tuple[str, str]] = {
    "bookcases": ("room_id", "rooms"),
    "shelves": ("bookcase_id", "bookcases"),
}

KIND_MOVIE = "movie"
KIND_OTHER = "other"
FORMAT_DIGITAL = "digital"
CONDITIONS = ("new", "fine", "good", "fair", "poor")
STATUSES = ("want", "started", "done", "dropped")
DIRECTIONS = ("out", "in")
#: The sides of an item that a scan can have.
SIDES = ("cover", "spine", "back")

_NAME = text_of(MAX_NAME, required=True)
#: The lowest and the highest value of a number. ``get_state`` sends them to a client.
RANGES = {
    "year": (1000, 2200),
    "runtime": (1, 100_000),
    "times": (0, MAX_TIMES),
    "yearly_goal": (1, 10_000),
}

PLACE_FIELDS: dict[str, dict[str, Check]] = {
    "rooms": {"name": _NAME, "area_id": id_or_none, "order": count_of(MAX_ORDER)},
    "bookcases": {
        "room_id": text_of(MAX_SHORT, required=True),
        "name": _NAME,
        "note": text_of(MAX_NOTE),
        "order": count_of(MAX_ORDER),
    },
    "shelves": {
        "bookcase_id": text_of(MAX_SHORT, required=True),
        "name": _NAME,
        "order": count_of(MAX_ORDER),
    },
}
ITEM_FIELDS: dict[str, Check] = {
    "title": text_of(MAX_TITLE, required=True),
    "creators": str_list,
    "year": int_of(*RANGES["year"]),
    "barcode": barcode,
    "description": text_of(MAX_LONG),
    "genres": str_list,
    "tags": str_list,
    "notes": text_of(MAX_LONG),
    "refs": str_map,
}


@dataclass(frozen=True)
class Kind:
    """What is special for 1 kind of item.

    The first format is the format of a new copy. ``creators`` names the field for who
    made the item, when the kind has a field of its own for that.
    """

    fields: dict[str, Check]
    blank: Record
    formats: tuple[str, ...]
    creators: str | None = None


KINDS: dict[str, Kind] = {
    KIND_MOVIE: Kind(
        fields={
            "original_title": text_of(MAX_TITLE),
            "runtime": int_of(*RANGES["runtime"]),
            "directors": str_list,
            "cast": str_list,
        },
        blank={"original_title": "", "runtime": None, "directors": [], "cast": []},
        formats=("dvd", "bluray", "4k_bluray", FORMAT_DIGITAL, "other"),
        creators="directors",
    ),
    KIND_OTHER: Kind(
        fields={"label": text_of(MAX_NAME, required=True)},
        blank={"label": ""},
        formats=("other", FORMAT_DIGITAL),
    ),
}
#: The formats of all kinds. A copy can have each one, because the kind can change.
FORMATS = tuple(dict.fromkeys(f for kind in KINDS.values() for f in kind.formats))
COPY_FIELDS: dict[str, Check] = {
    "shelf_id": id_or_none,
    "format": choice_of(FORMATS),
    "edition": text_of(MAX_SHORT),
    "condition": choice_or_none(CONDITIONS),
    "acquired": iso_date,
    "acquired_from": text_of(MAX_SHORT),
    "price": money,
    "value": money,
    "note": text_of(MAX_NOTE),
}
LOAN_FIELDS: dict[str, Check] = {
    "party": text_of(MAX_SHORT, required=True),
    "started": iso_date,
    "due": iso_date,
    "note": text_of(MAX_NOTE),
    "format": choice_or_none(FORMATS),
}
STATUS_FIELDS: dict[str, Check] = {
    "status": choice_or_none(STATUSES),
    "rating": int_of(1, 5),
    "started": iso_date,
    "finished": iso_date,
    "times": count_of(RANGES["times"][1]),
    "private_notes": text_of(MAX_LONG),
}
PERSON_FIELDS: dict[str, Check] = {
    "share_status": boolean,
    "scan_auto": boolean,
    "wishlist_todo": id_or_none,
    "yearly_goal": int_of(*RANGES["yearly_goal"]),
}

_BLANK_PLACE: dict[str, Record] = {
    "rooms": {"name": "", "area_id": None, "order": 0},
    "bookcases": {"room_id": "", "name": "", "note": "", "order": 0},
    "shelves": {"bookcase_id": "", "name": "", "order": 0},
}


def empty_state() -> State:
    """The document of a new installation."""
    state: State = {"format": FORMAT, "shelf_owner": None}
    return state | {name: {} for name in MAP_SECTIONS}


def check_fields(checks: dict[str, Check], data: Record, *, prefix: str = "") -> Record:
    """The checked value of each field in *data*. An unknown field is refused."""
    for name in data:
        if name not in checks:
            raise MediaError("unknown_field", field=f"{prefix}{name}")
    return {
        name: checks[name](value, f"{prefix}{name}") for name, value in data.items()
    }


def check_input(checks: dict[str, Check], data: Record) -> Record:
    """Like :func:`check_fields`, for what a caller types.

    The year of a date must be in ``RANGES``, because a browser sends the year 0002
    while a user types 2024. A document and an export with such a date still load.
    """
    values = check_fields(checks, data)
    first, last = f"{RANGES['year'][0]}-01-01", f"{RANGES['year'][1]}-12-31"
    for name, value in values.items():
        if checks[name] is iso_date and not first <= (value or first) <= last:
            raise MediaError("out_of_range", field=name, low=first, high=last)
    return values


def check_loan_format(kind: str, value: str | None) -> None:
    """Refuse a borrowed item in a format that its kind does not have."""
    if value is not None:
        choice(value, "format", KINDS[kind].formats)


def check_kind(value: Any) -> str:
    """A kind that this version knows."""
    if not isinstance(value, str) or value not in KINDS:
        raise MediaError("unknown_kind", kind=value, kinds=", ".join(KINDS))
    return value


def blank_place(section: str) -> Record:
    """The values of a new room, bookcase or shelf."""
    return dict(_BLANK_PLACE[section])


def blank_kind(kind: str) -> Record:
    """The values of the kind section of a new item."""
    return deepcopy(KINDS[kind].blank)


def blank_item(now: str) -> Record:
    """The values of a new item."""
    return {
        "kind": KIND_MOVIE,
        "title": "",
        "creators": [],
        "year": None,
        "barcode": "",
        "description": "",
        "genres": [],
        "tags": [],
        "notes": "",
        "refs": {},
        "kinds": {},
        "photos": [],
        "poster": None,
        "read": None,
        "wishlist": None,
        "created_at": now,
        "updated_at": now,
    }


def blank_photo() -> Record:
    """A photo of a scan. ``text`` is what the phone read, for a later reading."""
    return {"id": "", "file": "", "side": "cover", "text": "", "added_at": ""}


def blank_read(now: str) -> Record:
    """How a scan read an item. ``by`` is ``ai``, ``phone`` or empty."""
    return {"by": "", "name": "", "certainty": 0.0, "at": now, "by_hand": []}


def blank_copy(now: str) -> Record:
    """The values of a new copy."""
    return {
        "item_id": "",
        "shelf_id": None,
        "format": "other",
        "edition": "",
        "condition": None,
        "acquired": None,
        "acquired_from": "",
        "price": None,
        "value": None,
        "note": "",
        "created_at": now,
    }


def blank_loan(today: str) -> Record:
    """The values of a new loan."""
    return {
        "direction": "out",
        "item_id": "",
        "copy_id": None,
        "person_id": None,
        "party": "",
        "started": today,
        "due": None,
        "returned": None,
        "note": "",
        "format": None,
    }


def blank_status(now: str) -> Record:
    """The values of a new status row."""
    return {
        "status": "want",
        "rating": None,
        "started": None,
        "finished": None,
        "times": 0,
        "private_notes": "",
        "updated_at": now,
    }


def blank_person() -> Record:
    """The settings of a person who has set nothing."""
    return {
        "share_status": True,
        "scan_auto": True,
        "wishlist_todo": None,
        "yearly_goal": None,
    }


def blank_lookup() -> Record:
    """The values of a new row in ``local.lookup``, see ``content.py``."""
    return {
        "source": "",
        "id": "",
        "language": "",
        "at": "",
        "tried": "",
        "fails": 0,
        "filled": {},
        "poster": "",
        "poster_due": False,
    }


def check_item(data: Record) -> tuple[str | None, Record, dict[str, Record]]:
    """``(kind, general fields, kind sections)`` from the input for an item."""
    kind = check_kind(data["kind"]) if "kind" in data else None
    general = {k: v for k, v in data.items() if k != "kind" and k not in KINDS}
    sections: dict[str, Record] = {}
    for name, entry in KINDS.items():
        if name in data:
            if not isinstance(data[name], dict):
                raise MediaError("invalid_field", field=name)
            sections[name] = check_fields(entry.fields, data[name], prefix=f"{name}.")
    return kind, check_fields(ITEM_FIELDS, general), sections


def check_wishlist(data: Any) -> Record:
    """A wishlist entry from its stored or exported form."""
    if not isinstance(data, dict):
        raise MediaError("invalid_field", field="wishlist")
    return {
        "person_id": text(data.get("person_id"), "person_id", MAX_SHORT, required=True),
        "buy": boolean(data.get("buy", False), "buy"),
        "added_at": text(data.get("added_at"), "added_at", MAX_SHORT, required=True),
    }
