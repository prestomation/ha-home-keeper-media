"""A stateful model test: random changes, and the rules after each one.

The machine has a fake Home Keeper Library with the same rules for an import as the
real one: a record with a known id is updated, a record with the name of a place beside
it joins that place, and each other record is added. It keeps its id if the id has 32
hexadecimal digits, else it gets a new one.
"""

from __future__ import annotations

import copy
import itertools
import json
import re
import uuid
from functools import partial

import hypothesis.strategies as st
from core_support import (
    check_events,
    copy_fields,
    dates,
    examples,
    hex_context,
    item_fields,
    loan_fields,
    names,
    status_fields,
    words,
)
from hypothesis import settings
from hypothesis.stateful import (
    RuleBasedStateMachine,
    initialize,
    invariant,
    precondition,
    rule,
)

from custom_components.home_keeper_media.core import (
    document,
    models,
    places,
    rules,
    scan,
    transfer,
)
from custom_components.home_keeper_media.core import transitions as tr
from custom_components.home_keeper_media.core.fields import MediaError, fold
from custom_components.home_keeper_media.core.lookup import recognized

#: What a reader of a cover says. Each value can be wrong.
readings = st.fixed_dictionaries(
    {"title": words},
    optional={
        "kind": st.sampled_from([*models.KINDS, "game"]),
        "label": words | st.just(""),
        "creator": words,
        "year": st.sampled_from([1995, 99999, "x"]),
        "barcode": st.sampled_from(["4006381333931", "1"]),
        "format": st.sampled_from([*models.FORMATS, "tape"]),
    },
)
PEOPLE = st.sampled_from(["alex", "sam"])
PICK = st.integers(0, 50)
#: The fields of an item that a scan can read.
READ = ("title", "kind", "label", "creator", "year", "barcode")
# The same title must come often, because an import also looks for a title.
titles = st.sampled_from(["Night Ferry", "night ferry", "!!!"]) | words
SPACE = uuid.UUID(int=7)


def exported(state):
    """What an export keeps: no photos, no reading and no data of 1 installation."""
    items = {
        key: item | {"photos": [], "read": None} for key, item in state["items"].items()
    }
    return state | {"items": items, "shelf_owner": None, "local": {}}


class FakeLibrary:
    """The places of Home Keeper Library."""

    def __init__(self, entry_id: str) -> None:
        self.entry_id = entry_id
        self.places = {name: {} for name in models.PLACE_SECTIONS}

    def add(self, section: str, key: str, **values) -> None:
        self.places[section][key] = models.blank_place(section) | values | {"id": key}

    def import_data(self, missing) -> None:
        maps = {name: {} for name in models.PLACE_SECTIONS}
        for section in models.PLACE_SECTIONS:
            field, parent = models.PARENTS.get(section, (None, ""))
            for row in missing[section]:
                new = models.blank_place(section) | row
                if field:
                    above = row[field]
                    new[field] = maps[parent].get(above, above)
                key = row["id"]
                if key not in self.places[section]:
                    if not re.fullmatch("[0-9a-f]{32}", key):
                        key = uuid.uuid4().hex
                    for other, old in self.places[section].items():
                        beside = field is None or old[field] == new[field]
                        if beside and fold(old["name"]) == fold(new["name"]):
                            key = other
                            break
                maps[section][row["id"]] = key
                self.places[section][key] = new | {"id": key}


class MediaMachine(RuleBasedStateMachine):
    """Random use of the integration in a home."""

    def __init__(self) -> None:
        super().__init__()
        self.ctx = hex_context()
        self.backup = None
        self.entries = itertools.count(1)
        self.state = models.empty_state()
        self.library: FakeLibrary | None = None
        self.status = "absent"

    def apply(self, call, *args, **kwargs):
        """Do a transition. A refusal must leave the document as it was."""
        before = copy.deepcopy(self.state)
        try:
            change = call(self.state, *args, **kwargs)
        except MediaError:
            assert self.state == before
            return None
        assert self.state == before
        assert bool(change.events) or change.state == before
        check_events(change)
        self.state = change.state
        return change

    def pick(self, section: str, number: int) -> str:
        keys = list(self.state[section])
        return keys[number % len(keys)] if keys else "none"

    @initialize(
        shelves=st.lists(names, min_size=1, max_size=4),
        formats=st.lists(st.sampled_from(models.FORMATS), min_size=1, max_size=4),
    )
    def furnish(self, shelves, formats):
        """Start with a home that has shelves and copies, so that few steps are lost."""
        self.add_place("rooms", "A", 0)
        self.add_place("bookcases", "A", 0)
        for name in shelves:
            self.add_place("shelves", name, 0)
        for n, form in enumerate(formats):
            if n % 2 == 0:
                self.add_item({}, f"Film {n}", "movie")
            shelf = None if form == models.FORMAT_DIGITAL else n
            self.add_copy({"format": form}, n // 2, shelf)

    # ── Places ───────────────────────────────────────────────────────────────

    @rule(section=st.sampled_from(models.PLACE_SECTIONS), name=names, n=PICK)
    def add_place(self, section, name, n):
        data = {"name": name}
        if section in models.PARENTS:
            field, parent = models.PARENTS[section]
            data[field] = self.pick(parent, n)
        self.apply(tr.add_place, section, data, self.ctx)

    @rule(section=st.sampled_from(models.PLACE_SECTIONS), name=names, n=PICK)
    def rename_place(self, section, name, n):
        self.apply(tr.update_place, section, self.pick(section, n), {"name": name})

    @rule(section=st.sampled_from(models.PLACE_SECTIONS), n=PICK, force=st.booleans())
    def delete_place(self, section, n, force):
        self.apply(tr.delete_place, section, self.pick(section, n), force=force)

    # ── Items, copies, loans and status ──────────────────────────────────────

    @rule(data=item_fields, title=titles, kind=st.sampled_from([*models.KINDS, "game"]))
    def add_item(self, data, title, kind):
        self.apply(tr.add_item, data | {"title": title, "kind": kind}, self.ctx)

    @rule(data=item_fields, n=PICK)
    def update_item(self, data, n):
        self.apply(tr.update_item, self.pick("items", n), data, self.ctx)

    @rule(fields=readings, n=PICK, shelf=st.none() | PICK)
    def scan_an_item(self, fields, n, shelf):
        shelf_id = None if shelf is None else self.pick("shelves", shelf)
        change = self.apply(
            scan.add_scanned,
            recognized(fields),
            photos=[tr.new_photo(f"{n}.jpg", self.ctx)],
            read=models.blank_read(self.ctx.now),
            shelf_id=shelf_id,
            ctx=self.ctx,
        )
        assert change is not None, "a scan that the user confirmed is never lost"

    @rule(fields=readings, n=PICK, names=st.sets(st.sampled_from(sorted(READ))))
    def read_an_item_again(self, fields, n, names):
        """Only the accepted fields change, and never a copy, a loan or a note."""
        key = self.pick("items", n)
        if key == "none":
            return
        before = self.state
        values = scan.reading_values(before["items"][key], fields)
        change = self.apply(
            scan.use_reading,
            key,
            {name: value for name, value in values.items() if name in names},
            photos=before["items"][key]["photos"],
            read=models.blank_read(self.ctx.now),
            ctx=self.ctx,
        )
        if change is None:
            return
        assert self.state | {"items": before["items"]} == before
        old, new = before["items"][key], self.state["items"][key]
        for name in old.keys() - {*READ, "creators", "kinds", "read", "updated_at"}:
            assert old[name] == new[name]
        was, now = rules.scan_values(old), rules.scan_values(new)
        assert {name for name in was if was[name] != now[name]} <= names | (
            # The label and the creators of an item depend on its kind.
            {"label", "creator"} if "kind" in names else set()
        )

    @rule()
    def delete_the_photos(self):
        self.apply(scan.delete_photos)
        assert scan.photo_files(self.state) == set()

    @rule(label=words, n=PICK)
    def change_kind_and_back(self, label, n):
        key = self.pick("items", n)
        if key == "none":
            return
        old = self.state["items"][key]
        other = next(kind for kind in models.KINDS if kind != old["kind"])
        data = {"kind": other}
        if other == models.KIND_OTHER and not old["kinds"].get("other"):
            data["other"] = {"label": label}
        changed = self.apply(tr.update_item, key, data, self.ctx).record
        for name, section in old["kinds"].items():
            assert changed["kinds"][name] == section
        back = self.apply(tr.update_item, key, {"kind": old["kind"]}, self.ctx).record
        # The marks of the typed fields stay, because the user did change the kind.
        other = ("kinds", "updated_at", "read")
        assert {k: v for k, v in back.items() if k not in other} == {
            k: v for k, v in old.items() if k not in other
        }

    @rule(n=PICK)
    def delete_item(self, n):
        self.apply(tr.delete_item, self.pick("items", n))

    @rule(data=copy_fields, n=PICK, shelf=st.none() | PICK)
    def add_copy(self, data, n, shelf):
        if shelf is not None:
            data = data | {"shelf_id": self.pick("shelves", shelf)}
        self.apply(tr.add_copy, self.pick("items", n), data, self.ctx)

    @rule(data=copy_fields, n=PICK)
    def update_copy(self, data, n):
        self.apply(tr.update_copy, self.pick("copies", n), data)

    @rule(n=PICK, shelf=PICK)
    def move_copy(self, n, shelf):
        data = {"shelf_id": self.pick("shelves", shelf)}
        self.apply(tr.update_copy, self.pick("copies", n), data)

    @rule(n=PICK)
    def delete_copy(self, n):
        self.apply(tr.delete_copy, self.pick("copies", n))

    @rule(data=loan_fields, n=PICK)
    def lend(self, data, n):
        self.apply(tr.lend, self.pick("copies", n), data, self.ctx)

    @rule(data=loan_fields, n=PICK)
    def lend_and_return(self, data, n):
        key = self.pick("copies", n)
        before = self.state
        lent = self.apply(tr.lend, key, data, self.ctx)
        if lent is None:
            return
        record = self.state["copies"][key]
        assert rules.where_is(self.state, record) == ("loan", lent.record["id"])
        self.apply(tr.return_loan, lent.record["id"], self.ctx)
        assert rules.where_is(self.state, record) == rules.where_is(before, record)
        assert self.state["copies"] == before["copies"]

    @rule(data=loan_fields, n=PICK, person=PEOPLE)
    def borrow(self, data, n, person):
        self.apply(tr.borrow, self.pick("items", n), person, data, self.ctx)

    @rule(n=PICK)
    def return_loan(self, n):
        self.apply(tr.return_loan, self.pick("loans", n), self.ctx)

    @rule(n=PICK, returned=st.none() | dates)
    def end_or_open_a_loan(self, n, returned):
        self.apply(tr.update_loan, self.pick("loans", n), {"returned": returned})

    @rule(n=PICK)
    def delete_loan(self, n):
        self.apply(tr.delete_loan, self.pick("loans", n))

    @rule(data=status_fields, n=PICK, person=PEOPLE)
    def set_status(self, data, n, person):
        self.apply(tr.set_status, self.pick("items", n), person, data, self.ctx)

    @rule(n=PICK, person=PEOPLE)
    def unwant(self, n, person):
        key = self.pick("items", n)
        old = self.state["statuses"].get(person, {}).get(key)
        self.apply(tr.unwant, [key], person, self.ctx)
        new = self.state["statuses"].get(person, {}).get(key)
        if old and old["status"] != "want":
            assert new == old
        elif new:
            other = ("status", "updated_at")
            assert all(new[k] == old[k] for k in old if k not in other)
            assert new["status"] != "want"

    @rule(n=PICK, person=PEOPLE)
    def clear_status(self, n, person):
        self.apply(tr.clear_status, self.pick("items", n), person)

    @rule(n=PICK, person=PEOPLE, buy=st.booleans())
    def wish(self, n, person, buy):
        self.apply(tr.wish, self.pick("items", n), person, self.ctx, buy=buy)

    @rule(n=PICK)
    def unwish(self, n):
        self.apply(tr.unwish, self.pick("items", n))

    @rule(goal=st.none() | st.integers(1, 99), person=PEOPLE)
    def set_person(self, goal, person):
        self.apply(tr.set_person, person, {"yearly_goal": goal})

    # ── Reload, export and import ────────────────────────────────────────────

    @rule()
    def reload(self):
        loaded = document.load(json.loads(json.dumps(self.state)))
        assert loaded == self.state
        self.state = loaded

    @rule()
    def export_and_import(self):
        data = json.loads(json.dumps(transfer.build_export(self.state)))
        new = transfer.plan_import(models.empty_state(), data, self.ctx)
        assert new.problems == []
        assert new.state == exported(self.state)
        again = transfer.plan_import(self.state, data, self.ctx)
        assert again.problems == []
        assert again.state == self.state

    @rule()
    def make_a_backup(self):
        self.backup = json.loads(json.dumps(transfer.build_export(self.state)))

    @rule(n=PICK, section=st.sampled_from(["items", "copies", "loans"]))
    def lose_a_record_and_restore_it(self, n, section):
        """The export from before a delete gives equal data."""
        key = self.pick(section, n)
        if key == "none":
            return
        before = self.state
        self.make_a_backup()
        call = {
            "items": tr.delete_item,
            "copies": tr.delete_copy,
            "loans": tr.delete_loan,
        }
        self.apply(call[section], key)
        self.import_the_backup()
        owner = {"shelf_owner": self.state["shelf_owner"]}
        assert exported(self.state) | owner == exported(before) | {
            "shelf_owner": before["shelf_owner"]
        }

    @precondition(lambda self: self.backup is not None)
    @rule()
    def import_the_backup(self):
        """An old export gives back what is gone. A second import changes nothing."""
        shelves, copies = set(self.state["shelves"]), set(self.state["copies"])
        result = transfer.plan_import(self.state, self.backup, self.ctx)
        # Only a conflict with a change after the backup can stop a record.
        assert {p.error.key for p in result.problems} <= {
            "copy_already_lent",
            "digital_no_loan",
        }
        assert shelves <= set(result.state["shelves"])
        assert copies <= set(result.state["copies"])
        # An item that the user added again has another id, and the title finds it.
        ids = {row["id"] for row in self.backup["items"]}
        others = [
            fold(item["title"])
            for key, item in self.state["items"].items()
            if key not in ids
        ]
        for row in self.backup["items"]:
            if row["id"] not in result.state["items"]:
                others.remove(fold(row["title"]))
        # A conflict with a copy stops only a loan, and the copy itself is still there.
        refused = {p.index for p in result.problems if p.section == "loans"}
        loans = [r for n, r in enumerate(self.backup["loans"]) if n not in refused]
        for section, rows in (("copies", self.backup["copies"]), ("loans", loans)):
            assert {row["id"] for row in rows} <= set(result.state[section])
        # A merge can give a shelf another id, but each one has its own shelf here.
        assert len(result.state["shelves"]) >= len(self.backup["shelves"])
        owner = self.state["shelf_owner"]
        self.state = result.state
        shelves = len(self.state["shelves"])
        homes = self.homes()
        self.refresh()
        assert all(path for key, path in self.homes().items() if homes[key])
        assert len(self.state["shelves"]) >= shelves
        again = transfer.plan_import(self.state, self.backup, self.ctx)
        if owner and not self.state["shelf_owner"]:
            # The library won the first time, and now the backup wins for a place.
            assert again.created == {}
            assert set(again.updated) <= set(models.PLACE_SECTIONS)
            self.state = again.state
            again = transfer.plan_import(self.state, self.backup, self.ctx)
        assert (again.created, again.updated) == ({}, {})
        assert again.state == self.state

    # ── Home Keeper Library comes and goes ───────────────────────────────────

    def homes(self) -> dict[str, tuple[str, ...] | None]:
        """The path of names of the shelf of each copy, with no numbers on a name."""
        return {
            key: row["shelf_id"] and rules.place_path(self.state, row["shelf_id"])
            for key, row in self.state["copies"].items()
        }

    def refresh(
        self, *, was_emptied: bool = False, is_new: bool = False, fails: str = ""
    ) -> None:
        """A pass of ``library.py``.

        *is_new* is the time just after a change of the library. *fails* says when the
        import into the library fails: ``before`` or ``after`` the library has it.
        """
        entry = self.library.entry_id if self.library else None
        step = places.next_step(self.state, places.Library(self.status, entry))
        if step == "release":
            before = self.homes()
            self.state = places.release(self.state).state
            assert self.homes() == before
        if step not in ("merge", "mirror"):
            return
        here = self.library.places
        if places.is_lost(self.state, here, entry, was_emptied) and is_new:
            return
        before, known = self.state, set(here["shelves"])
        shares = partial(places.share, here, entry, was_emptied)
        change = shares(before, self.ctx)
        if change.record:
            assert change.state is before
            if fails != "before":
                self.library.import_data(change.record)
            if fails:
                return
            change = shares(before, self.ctx)
        assert change.record == {}
        self.state = change.state
        if before["shelf_owner"] != entry:
            self.check_merge(before, known)
        seen = places.Library("ready", entry)
        assert places.next_step(self.state, seen) == "mirror"

    def check_merge(self, before, known) -> None:
        plan = places.plan_merge(before, self.library.places)
        # Each own shelf has its own shelf in the library, and none is there 2 times.
        targets = set(plan.ids["shelves"].values())
        assert len(targets) == len(before["shelves"])
        assert len(self.library.places["shelves"]) == len(known | targets)
        # Copies that were on 1 shelf are on 1 shelf, and none lost its shelf.
        assert self.groups(self.state) == self.groups(before)

    @staticmethod
    def groups(state) -> set[frozenset[str]]:
        out: dict[str, set[str]] = {}
        for key, row in state["copies"].items():
            if row["shelf_id"]:
                out.setdefault(row["shelf_id"], set()).add(key)
        return {frozenset(keys) for keys in out.values()}

    @precondition(lambda self: self.library is None)
    @rule(
        rooms=st.lists(names, max_size=2),
        shelves=st.lists(names, max_size=2),
        fails=st.sampled_from(["", "before", "after"]),
    )
    def install_library(self, rooms, shelves, fails):
        """Each room of the library has 1 bookcase with the same shelves."""
        self.library = FakeLibrary(f"entry{next(self.entries)}")
        for n, name in enumerate(rooms):
            key = uuid.uuid5(SPACE, f"{self.library.entry_id} {n}").hex
            self.library.add("rooms", key, name=name)
            self.library.add("bookcases", key, name=name, room_id=key)
            for m, shelf in enumerate(shelves):
                shelf_id = uuid.uuid5(SPACE, f"{key} {m}").hex
                self.library.add("shelves", shelf_id, name=shelf, bookcase_id=key)
        self.status = "ready"
        self.refresh(fails=fails)
        self.refresh()

    @precondition(lambda self: self.library is not None)
    @rule(status=st.sampled_from(["loading", "absent", "too_old", "ready"]))
    def library_changes_its_status(self, status):
        """A reload, a disabled entry, an older version, and the way back."""
        before = self.homes()
        shared = self.state["shelf_owner"]
        self.status = status
        if status != "ready":
            self.refresh()
            assert self.homes() == before
            waits = status == "loading" and shared
            assert self.state["shelf_owner"] == (shared if waits else None)
        else:
            self.refresh()
            assert all(path for key, path in self.homes().items() if before[key])

    @precondition(lambda self: self.library is not None)
    @rule()
    def remove_library(self):
        before = self.homes()
        self.library, self.status = None, "absent"
        self.refresh()
        assert self.homes() == before

    @precondition(lambda self: self.library is not None)
    @rule()
    def replace_library_while_this_integration_is_off(self):
        """A new empty library must not take the shelves away."""
        shelves = len(self.state["shelves"])
        self.library = FakeLibrary(f"entry{next(self.entries)}")
        self.status = "ready"
        self.refresh()
        assert len(self.state["shelves"]) == shelves

    @precondition(lambda self: self.status == "ready")
    @rule()
    def the_library_loses_its_file(self):
        """Home Assistant starts it with no data, and the config entry is the same."""
        before = places.places_of(self.state)
        for section in self.library.places.values():
            section.clear()
        copies, state = self.state["copies"], self.state
        self.refresh(is_new=True)
        # The user can delete the last room too, and the event comes later.
        assert self.state is state or not before["rooms"]
        self.refresh()
        assert self.state["copies"] == copies
        for section, rows in before.items():
            assert self.state[section].keys() == rows.keys()

    @precondition(lambda self: self.status == "ready")
    @rule(is_read_before=st.booleans())
    def delete_each_room_in_the_library(self, is_read_before):
        for section in self.library.places.values():
            section.clear()
        if is_read_before:
            self.refresh(is_new=True)
        self.refresh(was_emptied=True, is_new=True)
        assert not any(places.places_of(self.state).values())
        assert not any(self.homes().values())

    @precondition(lambda self: self.status == "ready")
    @rule(n=PICK, back=st.booleans())
    def delete_in_the_library(self, n, back):
        """A shelf that goes away in the library. A backup from before gives it back."""
        shelves = self.library.places["shelves"]
        if not shelves:
            return
        key = list(shelves)[n % len(shelves)]
        self.make_a_backup()
        del shelves[key]
        self.refresh()
        assert key not in self.state["shelves"]
        if back:
            self.import_the_backup()
            assert key in self.state["shelves"]

    @precondition(lambda self: self.status == "ready")
    @rule(name=names, n=PICK)
    def rename_in_the_library(self, name, n):
        shelves = self.library.places["shelves"]
        if shelves:
            key = list(shelves)[n % len(shelves)]
            shelves[key] = shelves[key] | {"name": name}
        before = {k: v["shelf_id"] for k, v in self.state["copies"].items()}
        self.refresh()
        assert {k: v["shelf_id"] for k, v in self.state["copies"].items()} == before

    # ── The rules after each step ────────────────────────────────────────────

    @invariant()
    def the_document_obeys_the_rules(self):
        assert rules.problems(self.state) == []

    @invariant()
    def a_copy_is_in_1_place(self):
        for record in self.state["copies"].values():
            open_loans = [
                loan
                for loan in self.state["loans"].values()
                if loan["copy_id"] == record["id"] and rules.is_open(loan)
            ]
            where, _ = rules.where_is(self.state, record)
            assert len(open_loans) == (where == "loan")
        counts = rules.shelf_counts(self.state)
        assert set(counts) <= set(self.state["shelves"])

    @invariant()
    def shared_places_are_the_places_of_the_library(self):
        if self.state["shelf_owner"] and self.status == "ready":
            assert places.places_of(self.state) == places.clean(self.library.places)


MediaMachine.TestCase.settings = settings(
    max_examples=examples(300), stateful_step_count=30, deadline=None
)
TestMedia = MediaMachine.TestCase


def test_a_backup_finds_an_item_that_the_user_added_again():
    """The model found this sequence. The import makes no second item."""
    model = MediaMachine()
    model.furnish(shelves=["A"], formats=["dvd"])
    model.add_item(data={}, kind="movie", title="Night Ferry")
    model.make_a_backup()
    model.delete_item(n=1)
    model.add_item(data={}, kind="movie", title="Night Ferry")
    before = set(model.state["items"])
    model.import_the_backup()
    assert set(model.state["items"]) == before


def test_a_second_import_while_the_library_is_away():
    """The first import adds a room, so the library does not own the places now."""
    model = MediaMachine()
    model.furnish(shelves=["A", "A"], formats=["dvd"])
    model.install_library(fails="", rooms=[], shelves=[])
    model.delete_in_the_library(back=False, n=0)
    model.remove_library()
    model.install_library(fails="", rooms=["A", "A"], shelves=[])
    model.library_changes_its_status(status="loading")
    assert model.state["shelf_owner"]
    model.import_the_backup()
    assert model.state["shelf_owner"] is None
