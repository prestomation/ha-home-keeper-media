"""The export and the import of the document.

The export is a dict of lists. It leaves out ``local`` and ``shelf_owner``, because
only 1 installation can use them, and the photos and the posters, because their files
come apart. It has the link of an item to a source, and not the content that came from
there: the source lets nobody keep that for long, and a file can become old. It has the
marks of ``marks.py``, which say what belongs to the user, also an emptied field.

The export has the fields that this version knows.

The import is an upsert. It finds a record by its id. A row with no good id gets an id
from its text, which is the same in each import. An import deletes nothing.

A row with a new id can still be a record that is here: an item with the same kind,
title and year whose maker fits, or a place with the same name below the same parent.
The import uses this match only if 1 row and 1 free record have the key. A record that
another row finds by its id is not free. After such a match the import only fills the
empty fields, so no value here is lost. In each other case the row is a new record.

A row that is not correct gives a problem, and the other rows go on. An import of the
same data again changes nothing.

While the library owns the places, the import changes none of them. It can add places,
and then the document has own places again, so :func:`~.places.next_step` asks for a
merge.
"""

from __future__ import annotations

import json
import re
import uuid
from collections import Counter
from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from typing import Any

from . import content, marks, rules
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
from .transitions import (
    Context,
    Draft,
    check_copy,
    check_free,
    check_loan,
    clear_wishlist,
)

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
    out["items"] = []
    for key, item in state["items"].items():
        row = {name: item[name] for name in _ITEM_KEYS} | {
            kind: dict(item["kinds"][kind]) for kind in KINDS if kind in item["kinds"]
        }
        content.leave_out(item, marks.row_of(state, key), row)
        out["items"].append(row)
    out["statuses"] = [
        {"person_id": person, "item_id": item_id, **row}
        for person, rows in state["statuses"].items()
        for item_id, row in rows.items()
    ]
    out["people"] = [{"person_id": p, **row} for p, row in state["people"].items()]
    return out


@dataclass(frozen=True)
class Problem:
    """A record, or a setting of a person, that the import left out."""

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
    #: The settings of the file that the import did not take. The rest of the row is in.
    kept: list[Problem] = field(default_factory=list)


@dataclass
class _Row:
    """A row of the file with the id that its record gets."""

    section: str
    index: int
    data: Record
    key: str
    values: Record = field(default_factory=dict)
    result: Record = field(default_factory=dict)
    marks: dict[str, str] = field(default_factory=dict)
    #: The fields of an item that the file has, such as ``movie.runtime``.
    names: set[str] = field(default_factory=set)


def _fill(record: Record, values: Record) -> Record:
    """*record* with the values of the file for its empty fields."""
    out = dict(record)
    for name, value in values.items():
        if isinstance(value, dict) and isinstance(out.get(name), dict):
            out[name] = _fill(out[name], value)
        elif out.get(name) in (None, "", []):
            out[name] = value
    return out


class _Import:
    def __init__(
        self, state: State, data: Record, ctx: Context, lists: Collection[str] | None
    ) -> None:
        self.lists = lists
        self.draft = Draft(state)
        self.ctx = ctx
        self.plan = ImportPlan(self.draft.state)
        #: The new rows of ``local.lookup``.
        self.marks: dict[str, Record] = {}
        self.shared = state["shelf_owner"] is not None
        #: ``{section: {id in the file: id here}}``.
        self.ids: dict[str, dict[str, str]] = {name: {} for name in RECORD_SECTIONS}
        #: The items that a row found by the title.
        self.found: set[str] = set()
        #: The items that the file puts on the wishlist, and the ones that it changes.
        self.wishes: set[str] = set()
        self.changed: set[str] = set()
        self.seen: set[tuple[str, ...]] = set()
        self.rows_without_id: Counter[str] = Counter()
        self.data: dict[str, list[Any]] = {}
        for section in _ORDER:
            rows = data.get(section, [])
            if not isinstance(rows, list):
                raise MediaError("import_damaged", section=section)
            self.data[section] = rows

    def run(self) -> ImportPlan:
        """Import each section, the parents first."""
        for section in PLACE_SECTIONS:
            rows = self.each(self.rows(section), self.read_place)
            self.match(rows, self.place_key, lambda row, old: True)
            self.each(rows, self.place)
        rows = self.each(self.rows("items"), self.read_item)
        self.match(
            rows, rules.item_key, lambda row, old: rules.can_be_same(row.result, old)
        )
        self.each(rows, self.item)
        if self.marks:
            old = self.draft.state["local"].get(marks.LOCAL, {})
            self.draft.section("local")[marks.LOCAL] = old | self.marks
        self.copies_and_loans()
        self.each(self.rows("statuses"), self.status)
        self.each(self.rows("people"), self.person)
        self.plan.problems.sort(key=lambda p: (_ORDER.index(p.section), p.index))
        return self.plan

    # ── Rows ─────────────────────────────────────────────────────────────────

    def rows(self, section: str) -> list[_Row]:
        """The rows of a section, each one with its id. An id counts 1 time."""
        out: list[_Row] = []
        for index, data in enumerate(self.data[section]):
            try:
                if not isinstance(data, dict):
                    raise MediaError("invalid_field", field=section)
                key = self.key(section, data) if section in self.ids else ""
                if key:
                    self.only_once(section, key)
            except MediaError as err:
                self.plan.problems.append(Problem(section, index, err))
            else:
                out.append(_Row(section, index, data, key))
        return out

    def only_once(self, *key: str) -> None:
        """Refuse a second row for the same record."""
        if key in self.seen:
            raise MediaError("import_double", id=key[1])
        self.seen.add(key)

    def each(self, rows: list[_Row], one: Callable[[_Row], None]) -> list[_Row]:
        """Call *one* for each row, and give the rows with no problem."""
        good, _, problems = self.attempt(rows, one)
        self.plan.problems.extend(problems)
        return good

    @staticmethod
    def attempt(
        rows: list[_Row], one: Callable[[_Row], None]
    ) -> tuple[list[_Row], list[_Row], list[Problem]]:
        """The rows with no problem, the other rows, and the problems."""
        good: list[_Row] = []
        bad: list[_Row] = []
        problems: list[Problem] = []
        for row in rows:
            try:
                one(row)
            except MediaError as err:
                bad.append(row)
                problems.append(Problem(row.section, row.index, err))
            else:
                good.append(row)
        return good, bad, problems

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

    def match(
        self,
        rows: list[_Row],
        key_of: Callable[[Record], Any],
        fits: Callable[[_Row, Record], bool],
    ) -> None:
        """Give a new row the record with the same key, if the match is not in doubt."""
        if not rows:
            return
        records: dict[str, Record] = self.draft.state[rows[0].section]
        used = {row.key for row in rows}
        count = Counter(key_of(row.result) for row in rows)
        free: dict[Any, list[str]] = {}
        for key, record in records.items():
            if key not in used:
                free.setdefault(key_of(record), []).append(key)
        for row in rows:
            keys = free.get(key_of(row.result), [])
            alone = count[key_of(row.result)] == 1 and len(keys) == 1
            if row.key not in records and alone and fits(row, records[keys[0]]):
                row.key = keys[0]
                row.result = _fill(records[row.key], row.values)
                self.found.add(row.key)

    def ref(self, section: str, row: Record, name: str) -> str:
        """The id here of the record that *row* names."""
        raw = text(row.get(name), name, MAX_SHORT, required=True)
        if raw in self.ids[section]:
            return self.ids[section][raw]
        if raw not in self.draft.state[section]:
            raise MediaError("import_no_record", field=name, id=raw)
        return raw

    def remember(self, row: _Row) -> None:
        """Let a later row name this record by the id of the file."""
        if raw := text(row.data.get("id"), "id", MAX_SHORT):
            self.ids[row.section][raw] = row.key

    def count(self, section: str, old: Any, new: Any) -> bool:
        if old == new:
            return False
        counts = self.plan.created if old is None else self.plan.updated
        counts[section] = counts.get(section, 0) + 1
        return True

    def store(self, row: _Row, new: Record) -> None:
        new["id"] = row.key
        if self.count(row.section, self.draft.state[row.section].get(row.key), new):
            self.draft.put(row.section, new)
        self.remember(row)

    @staticmethod
    def pick(checks: dict[str, Any], row: Record) -> Record:
        """The fields of *row* that this version knows, checked."""
        return check_fields(checks, {k: v for k, v in row.items() if k in checks})

    # ── Places ───────────────────────────────────────────────────────────────

    def read_place(self, row: _Row) -> None:
        section = row.section
        old = self.draft.state[section].get(row.key)
        row.values = self.pick(PLACE_FIELDS[section], row.data)
        if section in PARENTS:
            name, parent = PARENTS[section]
            row.values[name] = self.ref(parent, row.data, name)
        if old is None and not row.values.get("name"):
            raise MediaError("field_required", field="name")
        # The library wins for a place that is here.
        values = {} if old and self.shared else row.values
        row.result = (old or blank_place(section)) | values

    @staticmethod
    def place_key(place: Record) -> tuple[Any, str]:
        return place.get("room_id") or place.get("bookcase_id"), name_key(place["name"])

    def place(self, row: _Row) -> None:
        old = self.draft.state[row.section].get(row.key)
        if old and self.shared:
            row.result = dict(old)
        elif self.shared:
            self.draft.state["shelf_owner"] = None
        self.store(row, row.result)

    # ── Items ────────────────────────────────────────────────────────────────

    def read_item(self, row: _Row) -> None:
        data = row.data
        known = {"kind", *ITEM_FIELDS, *KINDS}
        row.marks = marks.from_export(data)
        kind, values, kinds = check_item({k: v for k, v in data.items() if k in known})
        if kind:
            values["kind"] = kind
        if data.get("updated_at"):
            values["updated_at"] = timestamp(data["updated_at"], "updated_at")
        if "wishlist" in data:
            wish = data["wishlist"]
            values["wishlist"] = None if wish is None else check_wishlist(wish)
        old = self.draft.state["items"].get(row.key)
        if old is None and data.get("created_at"):
            values["created_at"] = timestamp(data["created_at"], "created_at")
        base = old or blank_item(self.ctx.now)
        values, row.marks = marks.without_foreign(
            kind or base["kind"], values, row.marks
        )
        row.names = {*values, *(f"{k}.{n}" for k in kinds for n in kinds[k])}
        row.values = values | {
            "kinds": {
                name: blank_kind(name) | base["kinds"].get(name, {}) | section
                for name, section in kinds.items()
            }
        }
        item = base | row.values | {"kinds": base["kinds"] | row.values["kinds"]}
        if not item["title"]:
            raise MediaError("field_required", field="title")
        if item["kind"] == KIND_OTHER and not rules.label_of(item):
            raise MediaError("field_required", field="other.label")
        row.result = item

    def item(self, row: _Row) -> None:
        new = row.result
        old = self.draft.state["items"].get(row.key)
        linked: Record | None = old
        if old and old["kind"] != new["kind"]:
            # As in update_item. The fields of the file are the ones of the user.
            had = marks.row_of(self.draft.state, row.key)
            had = had | {"filled": had["filled"] | dict.fromkeys(row.names, "")}
            new = marks.unlinked(new, had, row.values.get("refs", ()))
            self.draft.drop_local(marks.LOCAL, row.key)
            linked = None
        if row.values.get("wishlist"):
            self.wishes.add(row.key)
        if new != old:
            self.changed.add(row.key)
        if old:
            given = "updated_at" in row.values and row.key not in self.found
            if new != old and not given:
                new["updated_at"] = self.ctx.now
            person = (new["wishlist"] or {}).get("person_id")
            if old["wishlist"] and old["wishlist"]["person_id"] != person:
                self.draft.leave_list(row.key)
        self.store(row, new)
        is_found = row.key in self.found
        mine = marks.imported(self.draft.state, linked, new, row.marks, found=is_found)
        if mine:
            self.marks[row.key] = mine

    # ── Copies and loans ─────────────────────────────────────────────────────

    def copies_and_loans(self) -> None:
        """Import the rows again and again, until no more of them fits.

        A row can need another one first. A copy can become digital only after its loan
        ends, and a loan can start only after the loan before it ends.
        """
        copies, loans = self.rows("copies"), self.rows("loans")
        while True:
            before = len(copies) + len(loans)
            _, copies, problems = self.attempt(copies, self.copy)
            _, loans, more = self.attempt(loans, self.loan)
            if len(copies) + len(loans) == before:
                self.plan.problems.extend(problems + more)
                return

    def copy(self, row: _Row) -> None:
        data = row.data
        old = self.draft.state["copies"].get(row.key)
        if old:
            self.remember(row)
        new = (old or blank_copy(self.ctx.now)) | self.pick(COPY_FIELDS, data)
        new["item_id"] = self.ref("items", data, "item_id")
        if old is None and data.get("created_at"):
            new["created_at"] = timestamp(data["created_at"], "created_at")
        if data.get("shelf_id"):
            new["shelf_id"] = self.ref("shelves", data, "shelf_id")
        check_copy(self.draft.state, new | {"id": row.key})
        if old and old["item_id"] != new["item_id"]:
            raise MediaError("import_other_item", id=old["id"])
        if old is None:
            self.first_copy(new["item_id"])
        self.store(row, new)

    def first_copy(self, item_id: str) -> None:
        """Take an item off the wishlist, if the file does not put it there."""
        state = self.draft.state
        item = state["items"][item_id]
        is_wish = item["wishlist"] and item_id not in self.wishes
        if is_wish and not rules.copies_of(state, item_id):
            clear_wishlist(self.draft, item)
            if item_id not in self.changed:
                self.count("items", item, None)

    def loan(self, row: _Row) -> None:
        data = row.data
        old = self.draft.state["loans"].get(row.key)
        new = (old or blank_loan(self.ctx.today)) | self.pick(LOAN_FIELDS, data)
        new["direction"] = choice(data.get("direction"), "direction", DIRECTIONS)
        new["item_id"] = self.ref("items", data, "item_id")
        if "returned" in data:
            new["returned"] = iso_date(data["returned"], "returned")
        if not new["party"]:
            raise MediaError("field_required", field="party")
        if new["started"] is None:
            raise MediaError("field_required", field="started")
        check_loan(new)
        if new["direction"] == "in":
            person = text(data.get("person_id"), "person_id", MAX_SHORT, required=True)
            new |= {"copy_id": None, "person_id": person}
        else:
            self.lent_copy(data, new, old)
        if old:
            self.draft.follow_task(old, new)
        self.store(row, new)

    def lent_copy(self, row: Record, new: Record, old: Record | None) -> None:
        """Check the copy of a loan, and that it is on 1 open loan at most."""
        new |= {"copy_id": self.ref("copies", row, "copy_id"), "person_id": None}
        copy = self.draft.state["copies"][new["copy_id"]]
        if copy["item_id"] != new["item_id"]:
            raise MediaError("import_other_item", id=copy["id"])
        here = rules.open_loan(self.draft.state, copy["id"])
        if rules.is_open(new) and not (here and old and here["id"] == old["id"]):
            check_free(self.draft.state, copy)

    # ── People ───────────────────────────────────────────────────────────────

    def status(self, row: _Row) -> None:
        data = row.data
        person = text(data.get("person_id"), "person_id", MAX_SHORT, required=True)
        item_id = self.ref("items", data, "item_id")
        self.only_once("statuses", person, item_id)
        rows = self.draft.state["statuses"].get(person, {})
        old = rows.get(item_id)
        values = self.pick(STATUS_FIELDS, data)
        if data.get("updated_at"):
            values["updated_at"] = timestamp(data["updated_at"], "updated_at")
        if old and item_id in self.found:
            # 0 is a value for a place, and here it says that the person did not finish.
            new = _fill(old, values)
            new["times"] = old["times"] or values.get("times", 0)
        else:
            new = (old or blank_status(self.ctx.now)) | values
        if self.count("statuses", old, new):
            self.draft.section("statuses")[person] = rows | {item_id: new}

    def person(self, row: _Row) -> None:
        data = row.data
        person = text(data.get("person_id"), "person_id", MAX_SHORT, required=True)
        self.only_once("people", person)
        old = self.draft.state["people"].get(person)
        here = rules.settings_of(self.draft.state, person)
        new = here | self.pick(PERSON_FIELDS, data)
        todo = new["wishlist_todo"]
        if old and new["share_status"] and not here["share_status"]:
            # Only the person starts to share.
            new["share_status"] = False
            self.keep(row, MediaError("import_share_kept", id=person))
        known = (None, here["wishlist_todo"], *(self.lists or ()))
        if self.lists is not None and todo not in known:
            # The integration writes to this list, so the check is as in the service.
            new["wishlist_todo"] = here["wishlist_todo"]
            self.keep(row, MediaError("todo_entity_not_found", entity_id=todo))
        if self.count("people", old, new):
            self.draft.section("people")[person] = new

    def keep(self, row: _Row, why: MediaError) -> None:
        """Report a setting of the file that the import does not take."""
        self.plan.kept.append(Problem(row.section, row.index, why))


def plan_import(
    state: State, data: Any, ctx: Context, lists: Collection[str] | None = None
) -> ImportPlan:
    """Plan the import of *data* into *state*. Neither argument changes.

    *lists* has the to-do lists that can be the list of a person. None permits each one.
    """
    version = data.get("format") if isinstance(data, dict) else None
    if type(version) is not int or version < 1:
        raise MediaError("import_damaged", section="format")
    if version > FORMAT:
        raise MediaError("import_newer", format=version, known=FORMAT)
    return _Import(state, data, ctx, lists).run()
