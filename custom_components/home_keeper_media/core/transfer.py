"""The export and the import of the document.

The export is a dict of lists. It leaves out ``local`` and ``shelf_owner``, because
only 1 installation can use them, and the photos, because their files come apart.

The import is an upsert. It finds a record by its id, and an item also by its kind, its
title and its year. It deletes nothing. A record that is not correct gives a problem,
and the other records go on. An import of the same data again changes nothing.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from . import rules
from .fields import MAX_SHORT, MediaError, choice, fold, iso_date, text, timestamp
from .models import (
    COPY_FIELDS,
    DIRECTIONS,
    FORMAT,
    FORMAT_DIGITAL,
    ITEM_FIELDS,
    KIND_MOVIE,
    KIND_OTHER,
    KINDS,
    LOAN_FIELDS,
    PARENTS,
    PERSON_FIELDS,
    PLACE_FIELDS,
    PLACE_SECTIONS,
    RECORD_SECTIONS,
    STATUS_FIELDS,
    Record,
    State,
    blank_copy,
    blank_item,
    blank_kind,
    blank_loan,
    blank_place,
    blank_status,
    check_fields,
    check_item,
    check_wishlist,
)
from .transitions import Context, Draft

#: An id from a file goes into paths and addresses, so it has only safe characters.
_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
_ITEM_KEYS = ("id", "kind", *ITEM_FIELDS, "wishlist", "created_at", "updated_at")


def build_export(state: State) -> Record:
    """The data for a file."""
    out: Record = {"format": FORMAT}
    for section in RECORD_SECTIONS:
        out[section] = [dict(row) for row in state[section].values()]
    out["items"] = [
        {name: item[name] for name in _ITEM_KEYS}
        | {kind: dict(item["kinds"][kind]) for kind in KINDS if kind in item["kinds"]}
        for item in state["items"].values()
    ]
    out["statuses"] = [
        {"person_id": person, "item_id": item_id, **row}
        for person, rows in state["statuses"].items()
        for item_id, row in rows.items()
    ]
    out["people"] = [{"person_id": p, **row} for p, row in state["people"].items()]
    return out


@dataclass(frozen=True)
class Problem:
    """A record that the import left out."""

    section: str
    index: int
    error: MediaError


@dataclass
class ImportPlan:
    """The document after the import. Until the caller stores it, nothing changes."""

    state: State
    created: dict[str, int] = field(default_factory=dict)
    updated: dict[str, int] = field(default_factory=dict)
    problems: list[Problem] = field(default_factory=list)
    places_changed: bool = False
    """Whether the import wrote a place. When the library owns the places, the caller
    must then merge them into the library."""


class _Import:
    def __init__(self, state: State, data: Record, ctx: Context) -> None:
        self.draft = Draft(state)
        self.data = data
        self.ctx = ctx
        self.plan = ImportPlan(self.draft.state)
        #: ``{section: {id in the file: id here}}``.
        self.ids: dict[str, dict[str, str]] = {name: {} for name in RECORD_SECTIONS}
        self.titles = {
            rules.item_key(item): key for key, item in state["items"].items()
        }

    def run(self) -> ImportPlan:
        """Import each section, the parents first."""
        for section in PLACE_SECTIONS:
            self.each(section, lambda row, name=section: self.place(name, row))
        self.each("items", self.item)
        self.each("copies", self.copy)
        self.each("loans", self.loan)
        self.each("statuses", self.status)
        self.each("people", self.person)
        return self.plan

    def each(self, section: str, one: Any) -> None:
        rows = self.data.get(section, [])
        if not isinstance(rows, list):
            raise MediaError("import_damaged", section=section)
        for index, row in enumerate(rows):
            try:
                if not isinstance(row, dict):
                    raise MediaError("invalid_field", field=section)
                one(row)
            except MediaError as err:
                self.plan.problems.append(Problem(section, index, err))

    def ref(self, section: str, row: Record, name: str) -> str:
        """The id here of the record that *row* names."""
        raw = text(row.get(name), name, MAX_SHORT, required=True)
        if raw not in self.ids[section]:
            raise MediaError("import_no_record", field=name, id=raw)
        return self.ids[section][raw]

    def count(self, section: str, old: Any, new: Any) -> bool:
        if old == new:
            return False
        counts = self.plan.created if old is None else self.plan.updated
        counts[section] = counts.get(section, 0) + 1
        return True

    def store(self, section: str, row: Record, key: str | None, new: Record) -> None:
        """Store *new* under *key*, or under the id of the file."""
        raw = text(row.get("id"), "id", MAX_SHORT)
        if key is None:
            key = raw if _ID.fullmatch(raw) else self.ctx.new_id()
        new["id"] = key
        if self.count(section, self.draft.state[section].get(key), new):
            self.draft.put(section, new)
            self.plan.places_changed |= section in PLACE_SECTIONS
        if raw:
            self.ids[section][raw] = key

    def old(self, section: str, row: Record) -> Record | None:
        records: dict[str, Record] = self.draft.state[section]
        raw = row.get("id")
        return records.get(raw) if isinstance(raw, str) else None

    @staticmethod
    def pick(checks: dict[str, Any], row: Record) -> Record:
        """The fields of *row* that this version knows, checked."""
        return check_fields(checks, {k: v for k, v in row.items() if k in checks})

    def place(self, section: str, row: Record) -> None:
        old = self.old(section, row)
        new = (old or blank_place(section)) | self.pick(PLACE_FIELDS[section], row)
        above = None
        if section in PARENTS:
            name, parent = PARENTS[section]
            above = new[name] = self.ref(parent, row, name)
        if not new["name"]:
            raise MediaError("field_required", field="name")
        if old is None:
            # 2 places side by side never get the same name from a file.
            for key, other in self.draft.state[section].items():
                beside = above is None or other[PARENTS[section][0]] == above
                taken = key in self.ids[section].values()
                if beside and not taken and fold(other["name"]) == fold(new["name"]):
                    old, new = other, other | new | {"order": other["order"]}
                    break
        self.store(section, row, old["id"] if old else None, new)

    def item(self, row: Record) -> None:
        old = self.old("items", row)
        known = {"kind", *ITEM_FIELDS, *KINDS}
        kind, general, sections = check_item(
            {k: v for k, v in row.items() if k in known}
        )
        new = (old or blank_item(self.ctx.now)) | general
        new["kind"] = kind or (old["kind"] if old else KIND_MOVIE)
        new["kinds"] = new["kinds"] | {
            name: blank_kind(name) | new["kinds"].get(name, {}) | values
            for name, values in sections.items()
        }
        for name in ("created_at", "updated_at"):
            if row.get(name):
                new[name] = timestamp(row[name], name)
        if "wishlist" in row:
            wish = row["wishlist"]
            new["wishlist"] = None if wish is None else check_wishlist(wish)
        if not new["title"]:
            raise MediaError("field_required", field="title")
        if new["kind"] == KIND_OTHER and not rules.label_of(new):
            raise MediaError("field_required", field="other.label")
        if old is None:
            key = self.titles.get(rules.item_key(new))
            if key and key not in self.ids["items"].values():
                old = self.draft.state["items"][key]
                kept = {"photos": old["photos"], "created_at": old["created_at"]}
                new |= kept | {"kinds": old["kinds"] | new["kinds"]}
        self.store("items", row, old["id"] if old else None, new)

    def copy(self, row: Record) -> None:
        old = self.old("copies", row)
        new = (old or blank_copy(self.ctx.now)) | self.pick(COPY_FIELDS, row)
        new["item_id"] = self.ref("items", row, "item_id")
        if row.get("created_at"):
            new["created_at"] = timestamp(row["created_at"], "created_at")
        if row.get("shelf_id"):
            new["shelf_id"] = self.ref("shelves", row, "shelf_id")
        if new["format"] == FORMAT_DIGITAL:
            if new["shelf_id"]:
                raise MediaError("digital_no_shelf")
            if old and rules.open_loan(self.draft.state, old["id"]):
                raise MediaError("digital_no_loan")
        if old and old["item_id"] != new["item_id"]:
            raise MediaError("import_other_item", id=old["id"])
        self.store("copies", row, None, new)

    def loan(self, row: Record) -> None:
        old = self.old("loans", row)
        new = (old or blank_loan(self.ctx.today)) | self.pick(LOAN_FIELDS, row)
        new["direction"] = choice(row.get("direction"), "direction", DIRECTIONS)
        new["item_id"] = self.ref("items", row, "item_id")
        new["returned"] = iso_date(row.get("returned"), "returned")
        if not new["party"]:
            raise MediaError("field_required", field="party")
        if new["started"] is None:
            raise MediaError("field_required", field="started")
        ends = [day for day in (new["due"], new["returned"]) if day]
        if any(day < new["started"] for day in ends):
            raise MediaError("due_before_start")
        if new["direction"] == "in":
            person = text(row.get("person_id"), "person_id", MAX_SHORT, required=True)
            new |= {"copy_id": None, "person_id": person}
        else:
            self.lent_copy(row, new, old)
        self.store("loans", row, None, new)

    def lent_copy(self, row: Record, new: Record, old: Record | None) -> None:
        """Check the copy of a loan, and that it is on 1 open loan at most."""
        new |= {"copy_id": self.ref("copies", row, "copy_id"), "person_id": None}
        copy = self.draft.state["copies"][new["copy_id"]]
        if copy["item_id"] != new["item_id"]:
            raise MediaError("import_other_item", id=copy["id"])
        if not rules.is_open(new):
            return
        if copy["format"] == FORMAT_DIGITAL:
            raise MediaError("digital_no_loan")
        other = rules.open_loan(self.draft.state, copy["id"])
        if other and (old is None or other["id"] != old["id"]):
            raise MediaError("copy_already_lent")

    def status(self, row: Record) -> None:
        person = text(row.get("person_id"), "person_id", MAX_SHORT, required=True)
        item_id = self.ref("items", row, "item_id")
        rows = self.draft.state["statuses"].get(person, {})
        old = rows.get(item_id)
        new = (old or blank_status(self.ctx.now)) | self.pick(STATUS_FIELDS, row)
        if row.get("updated_at"):
            new["updated_at"] = timestamp(row["updated_at"], "updated_at")
        if self.count("statuses", old, new):
            self.draft.section("statuses")[person] = rows | {item_id: new}

    def person(self, row: Record) -> None:
        person = text(row.get("person_id"), "person_id", MAX_SHORT, required=True)
        old = self.draft.state["people"].get(person)
        new = rules.settings_of(self.draft.state, person)
        new |= self.pick(PERSON_FIELDS, row)
        if self.count("people", old, new):
            self.draft.section("people")[person] = new


def plan_import(state: State, data: Any, ctx: Context) -> ImportPlan:
    """Plan the import of *data* into *state*. Neither argument changes."""
    if not isinstance(data, dict) or not isinstance(data.get("format"), int):
        raise MediaError("import_damaged", section="format")
    if data["format"] > FORMAT:
        raise MediaError("import_newer", format=data["format"], known=FORMAT)
    return _Import(state, data, ctx).run()
