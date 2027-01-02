"""What 1 caller can read of the document. Each reply goes through :class:`View`.

* The private notes of a person go only to that person, also not to an admin.
* A user who is not an admin gets no price, value or source of a copy, and no other
  party of a loan.
* The status and the goal of another person go to such a user only if that person shares
  the status. The to-do list of another person never does.

An item in a reply has the same form as in the export and in a service call: each kind
section is a field with the name of the kind.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from . import content, marks, rules, transfer
from .fields import (
    MAX_LONG,
    MAX_NAME,
    MAX_NOTE,
    MAX_SHORT,
    MAX_TITLE,
    barcode,
    fold,
)
from .models import (
    CONDITIONS,
    COPY_FIELDS,
    FORMAT_DIGITAL,
    KIND_MOVIE,
    KINDS,
    PLACE_SECTIONS,
    RANGES,
    STATUS_FIELDS,
    STATUSES,
    Record,
    State,
    blank_kind,
    check_kind,
)
from .transitions import get

PRIVATE_STATUS_FIELDS = ("private_notes",)
#: The fields that only an admin reads.
ADMIN_COPY_FIELDS = ("price", "value", "acquired_from")
ADMIN_LOAN_FIELDS = ("party",)
ADMIN_PERSON_FIELDS = ("wishlist_todo",)
#: The settings that another user reads only if the person shares their status.
SHARED_PERSON_FIELDS = ("yearly_goal", "scan_auto")
_NOT_IN_A_REPLY = ("kinds",)
#: The text on a photo is only for a later reading.
_NOT_IN_A_PHOTO = ("text",)
#: The name of the AI entity of the home.
ADMIN_READ_FIELDS = ("name",)
#: The address of a poster, with the name of its file after it.
POSTERS_URL = "/api/home_keeper_media/posters/"


def choices() -> Record:
    """The values that a caller can select, each list in its display order.

    The first format of a kind is for a new copy.
    """
    return {
        "kinds": {name: list(kind.formats) for name, kind in KINDS.items()},
        "statuses": list(STATUSES),
        "conditions": list(CONDITIONS),
    }


def limits() -> Record:
    """The most characters of each type of text, and the range of each number."""
    return {
        "name": MAX_NAME,
        "short": MAX_SHORT,
        "title": MAX_TITLE,
        "note": MAX_NOTE,
        "long": MAX_LONG,
        **{name: {"min": low, "max": high} for name, (low, high) in RANGES.items()},
    }


def _without(record: Record, names: tuple[str, ...]) -> Record:
    return {name: value for name, value in record.items() if name not in names}


def _copy(value: Any) -> Any:
    """A copy of JSON data, so a caller cannot change the document."""
    if isinstance(value, dict):
        return {key: _copy(entry) for key, entry in value.items()}
    return [_copy(entry) for entry in value] if isinstance(value, list) else value


def _by_order(row: Record) -> tuple[int, str, str]:
    return row["order"], row["name"].casefold(), row["id"]


class View:
    """The document as 1 caller reads it.

    *viewer* is the person of the caller, or None. It reads the copies and the loans 1
    time and keeps an index, so a list of all items is 1 pass over the document.
    """

    def __init__(
        self, state: State, viewer: str | None, *, is_admin: bool, today: str
    ) -> None:
        self._state = state
        self._viewer = viewer
        self._is_admin = is_admin
        self._today = today
        self._copies = rules.copies_by_item(state)
        self._loans = rules.open_loans(state)
        #: The people whose status the caller can read.
        self._people = [person for person in state["statuses"] if self._reads(person)]

    def _reads(self, person_id: str) -> bool:
        """Whether the caller can read the status and the goal of a person."""
        if self._is_admin or person_id == self._viewer:
            return True
        return bool(rules.settings_of(self._state, person_id)["share_status"])

    # ── Records ──────────────────────────────────────────────────────────────

    def status(self, person_id: str, row: Record) -> Record:
        """The status row of a person."""
        mine = person_id == self._viewer
        return dict(row) if mine else _without(row, PRIVATE_STATUS_FIELDS)

    def settings(self, person_id: str) -> Record:
        """The settings of a person."""
        row = rules.settings_of(self._state, person_id)
        if self._is_admin or person_id == self._viewer:
            return row
        hidden = () if row["share_status"] else SHARED_PERSON_FIELDS
        return _without(row, ADMIN_PERSON_FIELDS + hidden)

    def progress(self, person_id: str) -> Record:
        """What a person finished this year, if the caller can read their status."""
        if not self._reads(person_id):
            return {}
        year = int(self._today[:4])
        return {"done_this_year": rules.done_in_year(self._state, person_id, year)}

    def copy(self, copy: Record) -> Record:
        """A copy, with where it is now.

        ``place`` has the names of the room, the bookcase and the shelf, also while the
        copy is on loan.
        """
        where, where_id = rules.where_is(self._state, copy, self._loans)
        row = copy if self._is_admin else _without(copy, ADMIN_COPY_FIELDS)
        return row | {
            "where": where,
            "loan_id": where_id if where == "loan" else None,
            "place": list(rules.place_path(self._state, copy["shelf_id"])),
        }

    def loan(self, loan: Record) -> Record:
        """A loan with the title of its item."""
        row = loan if self._is_admin else _without(loan, ADMIN_LOAN_FIELDS)
        return row | {
            "title": self._state["items"][loan["item_id"]]["title"],
            "overdue": rules.is_overdue(loan, self._today),
            "days_left": rules.days_left(loan, self._today),
        }

    def item(self, item: Record) -> Record:
        """An item with its copies and the status of each person.

        ``bought`` of a wishlist entry is True after the to-do item is done.
        ``made_by`` has the directors of a movie, or the creators. ``ref`` is the link
        to a source. ``poster`` is the address of the picture, which needs a login, and
        ``poster_source`` is ``own`` or the name of the source.
        """
        kind = item["kind"]
        sections = {kind: blank_kind(kind)} | item["kinds"]
        out: Record = _copy(_without(item, _NOT_IN_A_REPLY) | sections)
        ref = marks.ref_of(item)
        poster = content.poster_of(self._state, item)
        out["ref"] = {"source": ref.source, "id": ref.id} if ref else None
        out["poster"] = POSTERS_URL + poster[0] if poster else None
        out["poster_source"] = poster[1] if poster else None
        out["photos"] = [_without(photo, _NOT_IN_A_PHOTO) for photo in out["photos"]]
        if out["read"] and not self._is_admin:
            out["read"] = _without(out["read"], ADMIN_READ_FIELDS)
        if out["wishlist"]:
            row = self._state["local"].get("todo", {}).get(item["id"]) or {}
            out["wishlist"]["bought"] = bool(row.get("bought"))
        out["made_by"] = rules.creators_of(item)
        out["copies"] = [self.copy(c) for c in self._copies.get(item["id"], ())]
        out["statuses"] = self._statuses(item["id"])
        return out

    def _statuses(self, item_id: str) -> dict[str, Record]:
        rows = self._state["statuses"]
        return {
            person: self.status(person, rows[person][item_id])
            for person in self._people
            if item_id in rows[person]
        }

    def item_detail(self, item_id: str) -> Record:
        """An item, with its loans too."""
        item = get(self._state, "items", item_id)
        loans = [row for row in self.loans() if row["item_id"] == item_id]
        return self.item(item) | {"loans": loans}

    # ── Lists ────────────────────────────────────────────────────────────────

    def items(self, filters: Record) -> list[Record]:
        """The items that fit each filter, sorted by title."""
        wanted = self._check_filters(filters)
        items = self._state["items"].values()
        found = [item for item in items if self._fits(item, wanted)]
        found.sort(key=lambda item: (fold(item["title"]), item["title"], item["id"]))
        return [self.item(item) for item in found[: wanted.get("limit")]]

    def _check_filters(self, filters: Record) -> Record:
        """The filters that are set, each with a correct value."""
        out = {k: v for k, v in filters.items() if v is not None and v != ""}
        if "kind" in out:
            check_kind(out["kind"])
        if "barcode" in out:
            out["barcode"] = barcode(out["barcode"], "barcode")
        if "query" in out:
            out["query"] = fold(out["query"])
        for name, checks in (("format", COPY_FIELDS), ("status", STATUS_FIELDS)):
            if name in out:
                checks[name](out[name], name)
        return out

    def _fits(self, item: Record, wanted: Record) -> bool:
        for name in ("kind", "barcode"):
            if name in wanted and item[name] != wanted[name]:
                return False
        copies = self._copies.get(item["id"], ())
        if "owned" in wanted and wanted["owned"] != bool(copies):
            return False
        if "wishlist" in wanted and wanted["wishlist"] != bool(item["wishlist"]):
            return False
        for name in ("format", "shelf_id"):
            if name in wanted and all(c[name] != wanted[name] for c in copies):
                return False
        if "room_id" in wanted and all(
            self._room_of(c) != wanted["room_id"] for c in copies
        ):
            return False
        if wanted.keys() & {"status", "person_id"} and not self._has_status(
            item["id"], wanted
        ):
            return False
        return "query" not in wanted or wanted["query"] in _search_text(item)

    def _room_of(self, copy: Record) -> Any:
        if copy["shelf_id"] is None:
            return None
        shelf = self._state["shelves"][copy["shelf_id"]]
        return self._state["bookcases"][shelf["bookcase_id"]]["room_id"]

    def _has_status(self, item_id: str, wanted: Record) -> bool:
        """Whether the person, or a person if none is given, has the status.

        With no status in the filter, each one fits.
        """
        person = wanted.get("person_id", self._viewer)
        return any(
            row["status"] is not None
            and row["status"] == wanted.get("status", row["status"])
            for key, row in self._statuses(item_id).items()
            if person is None or key == person
        )

    def loans(
        self, *, is_open: bool | None = None, direction: str | None = None
    ) -> list[Record]:
        """The loans, the oldest first."""
        rows = [
            self.loan(loan)
            for loan in self._state["loans"].values()
            if (is_open is None or rules.is_open(loan) == is_open)
            and direction in (None, loan["direction"])
        ]
        return sorted(rows, key=lambda row: (row["started"], row["id"]))

    def places(self, books: Mapping[str, int]) -> Record:
        """The rooms with their bookcases and shelves, and the copies on each shelf.

        *books* has the number of books on each shelf, from the library. A shelf that it
        does not name has no ``library_books``.
        """
        counts = rules.shelf_counts(self._state)
        rooms, cases, shelves = (
            sorted(self._state[name].values(), key=_by_order) for name in PLACE_SECTIONS
        )
        return {
            "rooms": [
                room
                | {
                    "bookcases": [
                        case
                        | {
                            "shelves": [
                                shelf
                                | {"copies": counts.get(shelf["id"], 0)}
                                | (
                                    {"library_books": books[shelf["id"]]}
                                    if shelf["id"] in books
                                    else {}
                                )
                                for shelf in shelves
                                if shelf["bookcase_id"] == case["id"]
                            ]
                        }
                        for case in cases
                        if case["room_id"] == room["id"]
                    ]
                }
                for room in rooms
            ],
            "no_shelf": sum(
                copy["shelf_id"] is None and copy["format"] != FORMAT_DIGITAL
                for copy in self._state["copies"].values()
            ),
        }

    def export(self) -> tuple[Record, dict[str, int]]:
        """The data for a file, and the number of things that it lacks.

        These are the private notes of other people, the items with content of a source,
        and the own posters.
        """
        data = transfer.build_export(self._state)
        notes = 0
        for index, row in enumerate(data["statuses"]):
            shown = self.status(row["person_id"], row)
            notes += bool(row["private_notes"]) and "private_notes" not in shown
            data["statuses"][index] = shown
        rows = self._state["local"].get(marks.LOCAL, {}).values()
        return _copy(data), {
            "private_notes": notes,
            "lookup_content": sum(bool(row["at"]) for row in rows),
            "own_posters": sum(
                bool(i["poster"]) for i in self._state["items"].values()
            ),
        }


def _search_text(item: Record) -> str:
    movie = item["kinds"].get(KIND_MOVIE) or {}
    return fold(
        " ".join(
            [
                item["title"],
                movie.get("original_title", ""),
                rules.label_of(item),
                *item["creators"],
                *movie.get("directors", ()),
                *movie.get("cast", ()),
                *item["genres"],
                *item["tags"],
            ]
        )
    )
