"""The export and the import of the document.

The export is a dict of lists. It leaves out ``local`` and ``shelf_owner``, because
only 1 installation can use them, and the photos, because their files come apart.

The export has the fields that this version knows.

The import is an upsert. It finds a record by its id. It also finds an item by its
kind, its title, its year and who made it, and a place by its name below the same
parent. A record that is in the file by its own id is never the match of another row.
After a match without the id, an empty value in the file changes nothing.

The import deletes nothing. A record that is not correct gives a problem, and the other
records go on. An import of the same data again changes nothing.

While the library owns the places, the import changes none of them. It can add places,
and then the document has own places again, so :func:`~.places.next_step` asks for a
merge.
"""

from __future__ import annotations

import json
import re
import uuid
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial
from typing import Any

from . import rules
from .fields import (
    MAX_SHORT,
    MediaError,
    choice,
    iso_date,
    name_key,
    text,
    timestamp,
)
from .models import (
    COPY_FIELDS,
    DIRECTIONS,
    FORMAT,
    FORMAT_DIGITAL,
    ITEM_FIELDS,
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
from .transitions import Context, Draft, Dropped, check_loan

#: An id from a file goes into paths and addresses, so it has only safe characters.
_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
#: The library keeps only such an id, see ``models.py``.
_PLACE_ID = re.compile(r"[0-9a-f]{32}")
#: The name space for an id that comes from the text of a row.
_SPACE = uuid.UUID("5d0c4c3e-2f0b-4f0e-9a43-6b1f0f6a7c21")
_ORDER = (*RECORD_SECTIONS, "statuses", "people")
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
    dropped: list[Dropped] = field(default_factory=list)


def _has_value(value: Any) -> bool:
    return value not in (None, "", [], {})


class _Import:
    def __init__(self, state: State, data: Record, ctx: Context) -> None:
        self.draft = Draft(state)
        self.data = data
        self.ctx = ctx
        self.plan = ImportPlan(self.draft.state, dropped=self.draft.dropped)
        self.shared = state["shelf_owner"] is not None
        #: ``{section: {id in the file: id here}}``.
        self.ids: dict[str, dict[str, str]] = {name: {} for name in RECORD_SECTIONS}
        #: The records that are not free for a match by name or title.
        self.used: dict[str, set[str]] = {
            name: self._in_file(name) for name in RECORD_SECTIONS
        }
        self.rows_without_id: Counter[str] = Counter()
        self.titles: dict[Any, list[str]] = {}
        for key, item in state["items"].items():
            self.titles.setdefault(rules.item_key(item), []).append(key)

    def _in_file(self, section: str) -> set[str]:
        rows = self.data.get(section, [])
        if not isinstance(rows, list):
            raise MediaError("import_damaged", section=section)
        ids = [row.get("id") for row in rows if isinstance(row, dict)]
        return {raw.strip() for raw in ids if isinstance(raw, str)}

    def run(self) -> ImportPlan:
        """Import each section, the parents first."""
        for section in PLACE_SECTIONS:
            self.each(section, partial(self.place, section))
        self.each("items", self.item)
        self.each("copies", self.copy)
        # An ended loan makes its copy free for an open loan in the same file.
        self.each("loans", self.loan, last=lambda row: not row.get("returned"))
        self.each("statuses", self.status)
        self.each("people", self.person)
        self.plan.problems.sort(key=lambda p: (_ORDER.index(p.section), p.index))
        return self.plan

    def each(
        self,
        section: str,
        one: Callable[[Record], None],
        last: Callable[[Record], bool] = lambda row: False,
    ) -> None:
        rows = self.data.get(section, [])
        if not isinstance(rows, list):
            raise MediaError("import_damaged", section=section)
        good: list[tuple[int, Record]] = []
        for index, row in enumerate(rows):
            if isinstance(row, dict):
                good.append((index, row))
            else:
                error = MediaError("invalid_field", field=section)
                self.plan.problems.append(Problem(section, index, error))
        for index, row in sorted(good, key=lambda pair: last(pair[1])):
            try:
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

    def key(self, section: str, row: Record) -> str:
        """The id of the file, or an id that the same row always gets."""
        raw = text(row.get("id"), "id", MAX_SHORT)
        safe = _PLACE_ID if section in PLACE_SECTIONS else _ID
        if raw in self.draft.state[section] or safe.fullmatch(raw):
            return raw
        seed = f"{section} id {raw}"
        if not raw:
            seed = f"{section} row {json.dumps(row, default=str)}"
            self.rows_without_id[seed] += 1
            seed = f"{seed} {self.rows_without_id[seed]}"
        return uuid.uuid5(_SPACE, seed).hex

    def store(self, section: str, row: Record, key: str, new: Record) -> None:
        """Store *new* under *key*, and remember the id of the file."""
        new["id"] = key
        if self.count(section, self.draft.state[section].get(key), new):
            self.draft.put(section, new)
        self.used[section].add(key)
        if raw := text(row.get("id"), "id", MAX_SHORT):
            self.ids[section][raw] = key

    @staticmethod
    def pick(checks: dict[str, Any], row: Record) -> Record:
        """The fields of *row* that this version knows, checked."""
        return check_fields(checks, {k: v for k, v in row.items() if k in checks})

    def place(self, section: str, row: Record) -> None:
        key = self.key(section, row)
        places = self.draft.state[section]
        old = places.get(key)
        values = self.pick(PLACE_FIELDS[section], row)
        if section in PARENTS:
            name, parent = PARENTS[section]
            values[name] = self.ref(parent, row, name)
        if old is None:
            if not values.get("name"):
                raise MediaError("field_required", field="name")
            if old := self.same_name(section, values):
                key = old["id"]
                keep = {k: v for k, v in values.items() if _has_value(v)}
                values = keep | {"order": old["order"]}
        if self.shared:
            if old:
                values = {}
            else:
                self.draft.state["shelf_owner"] = None
        self.store(section, row, key, (old or blank_place(section)) | values)

    def same_name(self, section: str, values: Record) -> Record | None:
        """A place with this name below the same parent that no other row has."""
        above = PARENTS[section][0] if section in PARENTS else None
        for key, other in self.draft.state[section].items():
            beside = above is None or other[above] == values[above]
            same = name_key(other["name"]) == name_key(values["name"])
            if beside and same and key not in self.used[section]:
                return dict(other)
        return None

    def item(self, row: Record) -> None:
        key = self.key("items", row)
        old = self.draft.state["items"].get(key)
        values = self.item_values(row)
        if old is None:
            new = self.with_values(blank_item(self.ctx.now), values)
            self.check_title(new)
            if row.get("created_at"):
                new["created_at"] = timestamp(row["created_at"], "created_at")
            if old := self.same_item(new):
                key = old["id"]
                values = {k: v for k, v in values.items() if _has_value(v)}
                values["kinds"] = {
                    name: {k: v for k, v in section.items() if _has_value(v)}
                    for name, section in values.get("kinds", {}).items()
                }
        if old:
            new = self.with_values(old, values)
            self.check_title(new)
            if new != old and "updated_at" not in values:
                new["updated_at"] = self.ctx.now
            person = (new["wishlist"] or {}).get("person_id")
            if old["wishlist"] and old["wishlist"]["person_id"] != person:
                self.draft.drop_local("todo", key)
        self.store("items", row, key, new)

    @staticmethod
    def item_values(row: Record) -> Record:
        """The checked values of the row, with the kinds in 1 field."""
        known = {"kind", *ITEM_FIELDS, *KINDS}
        kind, values, kinds = check_item({k: v for k, v in row.items() if k in known})
        values["kinds"] = kinds
        if kind:
            values["kind"] = kind
        if row.get("updated_at"):
            values["updated_at"] = timestamp(row["updated_at"], "updated_at")
        if "wishlist" in row:
            wish = row["wishlist"]
            values["wishlist"] = None if wish is None else check_wishlist(wish)
        return values

    @staticmethod
    def with_values(item: Record, values: Record) -> Record:
        kinds = item["kinds"] | {
            name: blank_kind(name) | item["kinds"].get(name, {}) | section
            for name, section in values["kinds"].items()
        }
        return item | values | {"kinds": kinds}

    @staticmethod
    def check_title(item: Record) -> None:
        if not item["title"]:
            raise MediaError("field_required", field="title")
        if item["kind"] == KIND_OTHER and not rules.label_of(item):
            raise MediaError("field_required", field="other.label")

    def same_item(self, new: Record) -> Record | None:
        """An item with the same title that no other row has."""
        for key in self.titles.get(rules.item_key(new), []):
            other = self.draft.state["items"][key]
            if key not in self.used["items"] and rules.can_be_same(new, other):
                return dict(other)
        return None

    def copy(self, row: Record) -> None:
        key = self.key("copies", row)
        old = self.draft.state["copies"].get(key)
        new = (old or blank_copy(self.ctx.now)) | self.pick(COPY_FIELDS, row)
        new["item_id"] = self.ref("items", row, "item_id")
        if old is None and row.get("created_at"):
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
        self.store("copies", row, key, new)

    def loan(self, row: Record) -> None:
        key = self.key("loans", row)
        old = self.draft.state["loans"].get(key)
        new = (old or blank_loan(self.ctx.today)) | self.pick(LOAN_FIELDS, row)
        new["direction"] = choice(row.get("direction"), "direction", DIRECTIONS)
        new["item_id"] = self.ref("items", row, "item_id")
        if "returned" in row:
            new["returned"] = iso_date(row["returned"], "returned")
        if not new["party"]:
            raise MediaError("field_required", field="party")
        if new["started"] is None:
            raise MediaError("field_required", field="started")
        check_loan(new)
        if new["direction"] == "in":
            person = text(row.get("person_id"), "person_id", MAX_SHORT, required=True)
            new |= {"copy_id": None, "person_id": person}
        else:
            self.lent_copy(row, new, old)
        self.store("loans", row, key, new)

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
    version = data.get("format") if isinstance(data, dict) else None
    if type(version) is not int or version < 1:
        raise MediaError("import_damaged", section="format")
    if version > FORMAT:
        raise MediaError("import_newer", format=version, known=FORMAT)
    return _Import(state, data, ctx).run()
