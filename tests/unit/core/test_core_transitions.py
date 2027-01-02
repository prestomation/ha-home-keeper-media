"""Each transition: its result, its events and its refusals."""

from __future__ import annotations

import copy
from datetime import date

import pytest
from core_support import NOW, TODAY, context, small, todo_link

from custom_components.home_keeper_media.core import (
    document,
    fields,
    lookup,
    models,
    rules,
    transfer,
)
from custom_components.home_keeper_media.core import transitions as tr
from custom_components.home_keeper_media.core.fields import MediaError

#: The link of an item, and what is left to do after the item leaves the wishlist.
LINK = todo_link()
LEAVES = {"todo.alex u1": {"entity_id": "todo.alex", "uid": "u1"}}


@pytest.fixture
def ctx():
    return context()


@pytest.fixture
def state(ctx):
    return small(ctx)


def refused(call, *args, **kwargs):
    with pytest.raises(MediaError) as info:
        call(*args, **kwargs)
    return info.value.key, info.value.placeholders


def fired(change):
    return [(event.name, event.data) for event in change.events]


# ── Places ───────────────────────────────────────────────────────────────────


def test_the_small_document(state):
    assert rules.problems(state) == []
    assert state["rooms"]["n1"] == {
        "id": "n1",
        "name": "Den",
        "area_id": None,
        "order": 0,
    }
    assert [state["shelves"][key]["order"] for key in ("n3", "n4")] == [0, 1]
    assert rules.place_path(state, "n3") == ("Den", "Case", "Top")
    assert rules.place_path(state, None) == ()


def test_add_place(ctx):
    change = tr.add_place(
        models.empty_state(), "rooms", {"name": " Den ", "order": 7}, ctx
    )
    assert change.record == {"id": "n1", "name": "Den", "area_id": None, "order": 7}
    assert fired(change) == [("room_added", {"id": "n1"})]
    more = tr.add_place(change.state, "rooms", {"name": "B"}, ctx)
    assert more.record["order"] == 8


def test_add_place_needs_a_name_and_a_parent(state, ctx):
    assert refused(tr.add_place, state, "rooms", {}, ctx) == (
        "field_required",
        {"field": "name"},
    )
    assert refused(tr.add_place, state, "shelves", {"name": "A"}, ctx) == (
        "field_required",
        {"field": "bookcase_id"},
    )
    data = {"name": "A", "bookcase_id": "no"}
    assert refused(tr.add_place, state, "shelves", data, ctx) == (
        "bookcase_not_found",
        {"id": "no"},
    )
    data = {"name": "A", "room_id": "no"}
    assert refused(tr.add_place, state, "bookcases", data, ctx)[0] == "room_not_found"
    assert refused(tr.add_place, state, "rooms", {"name": "A", "x": 1}, ctx) == (
        "unknown_field",
        {"field": "x"},
    )


def test_update_place(state, ctx):
    change = tr.update_place(state, "shelves", "n3", {"name": "New", "order": 0})
    assert change.record["name"] == "New"
    assert fired(change) == [("shelf_updated", {"id": "n3", "changed": ["name"]})]
    same = tr.update_place(change.state, "shelves", "n3", {"name": "New"})
    assert same.events == ()
    assert same.state == change.state
    assert refused(tr.update_place, state, "shelves", "n3", {"bookcase_id": "no"}) == (
        "bookcase_not_found",
        {"id": "no"},
    )
    assert refused(tr.update_place, state, "rooms", "no", {})[0] == "room_not_found"


def test_delete_place(state):
    assert refused(tr.delete_place, state, "rooms", "n1") == (
        "room_not_empty",
        {"count": "1"},
    )
    assert refused(tr.delete_place, state, "bookcases", "n2") == (
        "bookcase_not_empty",
        {"count": "2"},
    )
    assert refused(tr.delete_place, state, "shelves", "n3") == (
        "shelf_not_empty",
        {"count": "1"},
    )
    empty = tr.delete_place(state, "shelves", "n4")
    assert fired(empty) == [("shelf_removed", {"id": "n4"})]
    change = tr.delete_place(state, "rooms", "n1", force=True)
    assert not any(change.state[name] for name in models.PLACE_SECTIONS)
    assert change.state["copies"]["n6"]["shelf_id"] is None
    assert fired(change) == [
        ("copy_moved", {"id": "n6", "item_id": "n5"}),
        ("shelf_removed", {"id": "n3"}),
        ("shelf_removed", {"id": "n4"}),
        ("bookcase_removed", {"id": "n2"}),
        ("room_removed", {"id": "n1"}),
    ]
    assert change.record["name"] == "Den"


def test_shared_places_are_read_only(state, ctx):
    shared = state | {"shelf_owner": "lib"}
    for call in (
        lambda: tr.add_place(shared, "rooms", {"name": "A"}, ctx),
        lambda: tr.update_place(shared, "rooms", "n1", {"name": "A"}),
        lambda: tr.delete_place(shared, "shelves", "n4"),
    ):
        assert refused(call) == ("places_shared", {})


# ── Items ────────────────────────────────────────────────────────────────────


def test_add_item(ctx):
    data = {"title": "Kite", "year": 2020, "movie": {"directors": ["Yuki"]}}
    change = tr.add_item(models.empty_state(), data, ctx)
    assert change.record == {
        "id": "n1",
        "kind": "movie",
        "title": "Kite",
        "creators": [],
        "year": 2020,
        "barcode": "",
        "description": "",
        "genres": [],
        "tags": [],
        "notes": "",
        "refs": {},
        "kinds": {
            "movie": {
                "original_title": "",
                "runtime": None,
                "directors": ["Yuki"],
                "cast": [],
            }
        },
        "photos": [],
        "poster": None,
        "read": None,
        "wishlist": None,
        "created_at": NOW,
        "updated_at": NOW,
    }
    assert fired(change) == [("item_added", {"id": "n1", "kind": "movie"})]


def test_add_item_refuses(ctx):
    empty = models.empty_state()
    assert refused(tr.add_item, empty, {}, ctx) == (
        "field_required",
        {"field": "title"},
    )
    for kind in ("game", "music", None, ["movie"]):
        key, holes = refused(tr.add_item, empty, {"title": "A", "kind": kind}, ctx)
        assert key == "unknown_kind"
        assert holes == {"kind": str(kind), "kinds": "movie, other"}
    for data in ({"kind": "other"}, {"kind": "other", "other": {}}):
        assert refused(tr.add_item, empty, {"title": "A"} | data, ctx) == (
            "field_required",
            {"field": "other.label"},
        )
    assert refused(tr.add_item, empty, {"title": "A", "movie": 3}, ctx) == (
        "invalid_field",
        {"field": "movie"},
    )
    assert refused(tr.add_item, empty, {"title": "A", "movie": {"x": 3}}, ctx) == (
        "unknown_field",
        {"field": "movie.x"},
    )
    assert refused(tr.add_item, empty, {"title": "A", "directors": []}, ctx) == (
        "unknown_field",
        {"field": "directors"},
    )


def test_update_item(state):
    later = context("z", now="2026-10-05T10:00:00+00:00")
    change = tr.update_item(state, "n5", {"movie": {"cast": ["Ana"]}}, later)
    change = tr.update_item(change.state, "n5", {"movie": {"runtime": 90}}, later)
    assert change.record["kinds"]["movie"]["cast"] == ["Ana"]
    assert change.record["kinds"]["movie"]["runtime"] == 90
    assert change.record["updated_at"] == later.now
    assert change.record["created_at"] == NOW
    assert fired(change) == [
        ("item_updated", {"id": "n5", "kind": "movie", "changed": ["kinds"]})
    ]
    same = tr.update_item(state, "n5", {"title": "Night Ferry"}, later)
    assert same.events == ()
    assert same.state == state
    assert refused(tr.update_item, state, "no", {}, later) == (
        "item_not_found",
        {"id": "no"},
    )
    assert refused(tr.update_item, state, "n5", {"title": ""}, later)[0] == (
        "field_required"
    )


def test_a_kind_change_loses_nothing(state, ctx):
    data = {"creators": ["Ana"], "movie": {"directors": ["Mira"], "runtime": 97}}
    movie = tr.update_item(state, "n5", data, ctx)
    assert rules.creators_of(movie.record) == ["Mira"]
    vinyl = tr.update_item(
        movie.state, "n5", {"kind": "other", "other": {"label": "Vinyl"}}, ctx
    )
    assert rules.label_of(vinyl.record) == "Vinyl"
    assert rules.group_key(vinyl.record) == ("other", "vinyl")
    assert rules.creators_of(vinyl.record) == ["Ana"]
    assert vinyl.record["kinds"]["movie"] == movie.record["kinds"]["movie"]
    back = tr.update_item(vinyl.state, "n5", {"kind": "movie"}, ctx)
    assert back.record["kinds"]["other"] == {"label": "Vinyl"}
    assert rules.label_of(back.record) == ""
    assert rules.group_key(back.record) == ("movie", "")
    again = tr.update_item(back.state, "n5", {"kind": "other"}, ctx)
    assert again.record == vinyl.record
    assert refused(tr.update_item, state, "n5", {"kind": "other"}, ctx)[0] == (
        "field_required"
    )


def test_photos(state, ctx):
    change = tr.add_photo(state, "n5", "a.jpg", ctx)
    photo = {"id": "n7", "file": "a.jpg", "side": "cover", "text": "", "added_at": NOW}
    assert change.record["photos"] == [photo]
    assert fired(change) == [
        ("item_updated", {"id": "n5", "kind": "movie", "changed": ["photos"]})
    ]
    assert refused(tr.add_photo, state, "n5", "", ctx) == (
        "field_required",
        {"field": "file"},
    )
    assert refused(tr.add_photo, state, "n5", "a.jpg", ctx, side="top")[1] == {
        "field": "side",
        "options": "cover, spine, back",
    }
    assert refused(tr.remove_photo, change.state, "n5", "no", ctx) == (
        "photo_not_found",
        {"id": "no"},
    )
    assert tr.remove_photo(change.state, "n5", "n7", ctx).record["photos"] == []


def test_delete_item(state, ctx):
    state = tr.lend(state, "n6", {"party": "Priya"}, ctx).state
    state = tr.add_item(state, {"title": "Other"}, ctx).state
    state = tr.set_status(state, "n5", "alex", {}, ctx).state
    state = tr.set_status(state, "n5", "sam", {}, ctx).state
    state = tr.set_status(state, "n8", "sam", {}, ctx).state
    local = {"tasks": {"n7": 1, "x": 2}, "todo": {"n5": LINK}, "lookup": {"n5": 4}}
    change = tr.delete_item(state | {"local": local}, "n5")
    assert list(change.state["items"]) == ["n8"]
    assert change.state["copies"] == change.state["loans"] == {}
    assert list(change.state["statuses"]) == ["sam"]
    assert list(change.state["statuses"]["sam"]) == ["n8"]
    assert change.state["local"] == {
        "tasks": {"x": 2},
        "todo": {},
        "todo_remove": LEAVES,
        "lookup": {},
    }
    assert [name for name, _ in fired(change)] == [
        "loan_removed",
        "copy_removed",
        "item_removed",
    ]
    assert fired(change)[1:] == [
        ("copy_removed", {"id": "n6", "item_id": "n5"}),
        ("item_removed", {"id": "n5", "kind": "movie"}),
    ]


# ── Copies ───────────────────────────────────────────────────────────────────


def test_add_copy(state, ctx):
    assert state["copies"]["n6"]["format"] == "dvd"
    change = tr.add_copy(state, "n5", {"format": "digital", "price": 9.5}, ctx)
    assert change.record["item_id"] == "n5"
    assert change.record["price"] == 9.5
    assert rules.where_is(change.state, change.record) == ("digital", None)
    assert fired(change) == [("copy_added", {"id": "n7", "item_id": "n5"})]
    vinyl = {"title": "Kind of Green", "kind": "other", "other": {"label": "Vinyl"}}
    other = tr.add_item(state, vinyl, ctx)
    record = tr.add_copy(other.state, other.record["id"], {}, ctx).record
    assert record["format"] == "other"
    assert refused(tr.add_copy, state, "no", {}, ctx)[0] == "item_not_found"
    assert refused(tr.add_copy, state, "n5", {"shelf_id": "no"}, ctx) == (
        "shelf_not_found",
        {"id": "no"},
    )
    digital = {"shelf_id": "n3", "format": "digital"}
    assert refused(tr.add_copy, state, "n5", digital, ctx) == ("digital_no_shelf", {})


def test_update_copy(state, ctx):
    change = tr.update_copy(state, "n6", {"shelf_id": "n4", "note": "Hi"})
    assert fired(change) == [
        ("copy_moved", {"id": "n6", "item_id": "n5"}),
        ("copy_updated", {"id": "n6", "item_id": "n5", "changed": ["note"]}),
    ]
    assert rules.shelf_counts(change.state) == {"n4": 1}
    assert tr.update_copy(state, "n6", {"shelf_id": "n3"}).events == ()
    digital = tr.update_copy(state, "n6", {"format": "digital"})
    assert digital.record["shelf_id"] is None
    both = {"format": "digital", "shelf_id": "n3"}
    assert refused(tr.update_copy, state, "n6", both)[0] == "digital_no_shelf"
    lent = tr.lend(state, "n6", {"party": "P"}, ctx).state
    assert refused(tr.update_copy, lent, "n6", {"format": "digital"}) == (
        "digital_no_loan",
        {},
    )
    assert refused(tr.update_copy, state, "n6", {"item_id": "n5"})[0] == "unknown_field"


def test_delete_copy(state, ctx):
    state = tr.add_copy(state, "n5", {}, ctx).state
    state = tr.lend(state, "n6", {"party": "P"}, ctx).state
    state = tr.lend(state, "n7", {"party": "Q"}, ctx).state
    change = tr.delete_copy(state, "n6")
    assert list(change.state["copies"]) == ["n7"]
    assert [loan["party"] for loan in change.state["loans"].values()] == ["Q"]
    assert change.record["id"] == "n6"


# ── Loans ────────────────────────────────────────────────────────────────────


def test_lend_and_return(state, ctx):
    before = rules.where_is(state, state["copies"]["n6"])
    assert before == ("shelf", "n3")
    lent = tr.lend(state, "n6", {"party": "Priya", "due": "2026-10-20"}, ctx)
    assert lent.record == {
        "id": "n7",
        "direction": "out",
        "item_id": "n5",
        "copy_id": "n6",
        "person_id": None,
        "party": "Priya",
        "started": TODAY,
        "due": "2026-10-20",
        "returned": None,
        "note": "",
        "format": None,
    }
    ids = {"id": "n7", "item_id": "n5", "copy_id": "n6", "direction": "out"}
    assert fired(lent) == [("loan_started", ids)]
    assert rules.where_is(lent.state, lent.state["copies"]["n6"]) == ("loan", "n7")
    assert refused(tr.lend, lent.state, "n6", {"party": "Q"}, ctx) == (
        "copy_already_lent",
        {},
    )
    back = tr.return_loan(lent.state, "n7", ctx)
    assert back.record["returned"] == TODAY
    assert fired(back) == [("loan_returned", ids)]
    assert rules.where_is(back.state, back.state["copies"]["n6"]) == before
    assert refused(tr.return_loan, back.state, "n7", ctx) == (
        "loan_already_returned",
        {},
    )
    assert tr.lend(back.state, "n6", {"party": "Q"}, ctx).record["party"] == "Q"


def test_loan_dates(state, ctx):
    early = {"party": "P", "started": "2026-10-10", "due": "2026-10-09"}
    assert refused(tr.lend, state, "n6", early, ctx) == ("due_before_start", {})
    same = tr.lend(state, "n6", early | {"due": "2026-10-10"}, ctx)
    assert tr.return_loan(same.state, "n7", ctx).record["returned"] == "2026-10-10"
    assert refused(tr.return_loan, same.state, "n7", ctx, returned="2026-10-09") == (
        "returned_before_start",
        {},
    )
    day = tr.return_loan(same.state, "n7", ctx, returned="2026-11-01")
    assert day.record["returned"] == "2026-11-01"
    assert tr.lend(state, "n6", {"party": "P", "started": None}, ctx).record[
        "started"
    ] == (TODAY)
    assert refused(tr.lend, state, "n6", {}, ctx) == (
        "field_required",
        {"field": "party"},
    )


def test_lend_refuses_a_digital_copy(state, ctx):
    state = tr.update_copy(state, "n6", {"format": "digital"}).state
    assert refused(tr.lend, state, "n6", {"party": "P"}, ctx) == ("digital_no_loan", {})


def test_borrow(state, ctx):
    change = tr.borrow(state, "n5", "alex", {"party": "Library", "format": "dvd"}, ctx)
    assert change.record["direction"] == "in"
    assert change.record["copy_id"] is None
    assert change.record["person_id"] == "alex"
    assert change.record["format"] == "dvd"
    assert refused(tr.borrow, state, "n5", "", {"party": "L"}, ctx) == (
        "field_required",
        {"field": "person_id"},
    )
    assert refused(tr.borrow, state, "no", "a", {"party": "L"}, ctx)[0] == (
        "item_not_found"
    )


def test_a_borrowed_item_has_a_format_of_its_kind(state, ctx):
    other = {"title": "Green", "kind": "other", "other": {"label": "Vinyl"}}
    change = tr.add_item(state, other, ctx)
    state, item = change.state, change.record["id"]
    data = {"party": "P", "format": "dvd"}
    error = ("invalid_choice", {"field": "format", "options": "other, digital"})
    assert refused(tr.borrow, state, item, "alex", data, ctx) == error
    for name in ("other", "digital", None, ""):
        loan = tr.borrow(state, item, "alex", data | {"format": name}, ctx).record
        assert loan["format"] == (name or None)
    lent = tr.borrow(state, item, "alex", {"party": "P"}, ctx)
    loan = lent.record["id"]
    assert refused(tr.update_loan, lent.state, loan, {"format": "dvd"}) == error
    assert tr.update_loan(lent.state, loan, {"format": "other"}).record["format"] == (
        "other"
    )


def test_an_old_loan_in_a_format_of_another_kind_stays(state, ctx):
    """Such a loan is in the documents of 0.1.0b2 and after a change of the kind."""
    state = tr.borrow(state, "n5", "alex", {"party": "P", "format": "dvd"}, ctx).state
    label = {"kind": "other", "other": {"label": "Vinyl"}}
    state = tr.update_item(state, "n5", label, ctx).state
    assert rules.problems(state) == []
    assert document.load(copy.deepcopy(state)) == state
    for data in ({"note": "x"}, {"note": "x", "format": "dvd"}):
        assert tr.update_loan(state, "n7", data).record["format"] == "dvd"
    plan = transfer.plan_import(
        models.empty_state(), transfer.build_export(state), context("z")
    )
    assert plan.problems == []
    assert [loan["format"] for loan in plan.state["loans"].values()] == ["dvd"]


OLD, LATE = ("1000-01-01", "2200-12-31")


def test_a_typed_date_has_a_likely_year(state, ctx):
    """A browser sends the year 0002 while a user types 2024."""
    lent = tr.lend(state, "n6", {"party": "P", "started": OLD}, ctx).state
    party = {"party": "P"}
    calls = {
        "acquired": [
            lambda d: tr.add_copy(state, "n5", d, ctx),
            lambda d: tr.update_copy(state, "n6", d),
        ],
        "started": [
            lambda d: tr.lend(state, "n6", party | d, ctx),
            lambda d: tr.borrow(state, "n5", "alex", party | d, ctx),
            lambda d: tr.update_loan(lent, "n7", d),
            lambda d: tr.set_status(state, "n5", "alex", d, ctx),
        ],
        "due": [
            lambda d: tr.lend(state, "n6", party | d, ctx),
            lambda d: tr.update_loan(lent, "n7", d),
        ],
        "finished": [lambda d: tr.set_status(state, "n5", "alex", d, ctx)],
        "returned": [
            lambda d: tr.update_loan(lent, "n7", d),
            lambda d: tr.return_loan(lent, "n7", ctx, **d),
        ],
    }
    for name, changes in calls.items():
        for change in changes:
            for bad in ("0002-03-04", "0999-12-31", "2201-01-01", date(2, 3, 4)):
                assert refused(change, {name: bad}) == (
                    "out_of_range",
                    {"field": name, "low": OLD, "high": LATE},
                )
            assert change({name: LATE}).record[name] == LATE
    assert tr.set_status(state, "n5", "a", {"started": OLD}, ctx).record["started"] == (
        OLD
    )


def test_a_stored_date_with_an_old_year_stays(state, ctx):
    state = tr.set_status(state, "n5", "alex", {"started": "2024-03-04"}, ctx).state
    state["statuses"]["alex"]["n5"]["started"] = "0002-01-04"
    assert document.load(copy.deepcopy(state)) == state
    change = tr.set_status(state, "n5", "alex", {"rating": 2}, ctx)
    assert change.record["started"] == "0002-01-04"
    plan = transfer.plan_import(
        models.empty_state(), transfer.build_export(state), context("z")
    )
    assert plan.problems == []
    (row,) = plan.state["statuses"]["alex"].values()
    assert row["started"] == "0002-01-04"


def test_a_stored_loan_with_an_old_year_still_changes(state, ctx):
    """0.1.0b5 stored the half-typed year 0002. The user can change the rest."""
    state = tr.borrow(state, "n5", "alex", {"party": "P", "format": "dvd"}, ctx).state
    vinyl = {"kind": "other", "other": {"label": "Vinyl"}}
    state = tr.update_item(state, "n5", vinyl, ctx).state
    dates = {"started": "0002-01-04", "due": "0002-02-04"}
    state["loans"]["n7"] = state["loans"]["n7"] | dates
    assert document.load(copy.deepcopy(state)) == state
    plan = transfer.plan_import(
        models.empty_state(), transfer.build_export(state), context("z")
    )
    assert plan.problems == []
    for here in (state, plan.state):
        (loan_id,) = here["loans"]
        change = tr.update_loan(here, loan_id, {"note": "x"})
        want = dates | {"format": "dvd", "note": "x"}
        assert {name: change.record[name] for name in want} == want
        assert fired(change)[0][1]["changed"] == ["note"]


def test_update_and_delete_loan(state, ctx):
    state = tr.lend(state, "n6", {"party": "P"}, ctx).state
    change = tr.update_loan(state, "n7", {"due": "2026-12-01"})
    assert fired(change)[0][0] == "loan_updated"
    assert fired(change)[0][1]["changed"] == ["due"]
    assert tr.update_loan(state, "n7", {"party": "P"}).events == ()
    assert refused(tr.update_loan, state, "n7", {"due": "2020-01-01"})[0] == (
        "due_before_start"
    )
    assert refused(tr.update_loan, state, "n7", {"started": None}) == (
        "field_required",
        {"field": "started"},
    )
    gone = tr.delete_loan(state | {"local": {"tasks": {"n7": 1}}}, "n7")
    assert gone.state["loans"] == {}
    assert gone.state["local"] == {"tasks": {}}
    assert gone.record["id"] == "n7"
    assert fired(gone)[0][0] == "loan_removed"


# ── Status ───────────────────────────────────────────────────────────────────


def test_a_loan_can_end_and_open_again(state, ctx):
    lent = tr.lend(state, "n6", {"party": "P", "started": "2026-01-01"}, ctx).state
    state = tr.remember(lent, "tasks", "n7", {"task_id": "t"}).state
    ids = {"id": "n7", "item_id": "n5", "copy_id": "n6", "direction": "out"}
    end = tr.update_loan(state, "n7", {"returned": "2026-02-01", "note": "ok"})
    assert end.record["returned"] == "2026-02-01"
    assert fired(end) == [
        ("loan_returned", ids),
        ("loan_updated", ids | {"changed": ["note"]}),
    ]
    only = tr.update_loan(state, "n7", {"returned": "2026-02-01"})
    assert fired(only) == [("loan_returned", ids)]
    assert end.state["local"] == state["local"]
    back = tr.update_loan(end.state, "n7", {"returned": None})
    assert back.record["returned"] is None
    # The task can be open, such as when Home Keeper was off.
    assert back.state["local"] == {"tasks": {"n7": {"task_id": "t", "due": None}}}
    for link, kept in (
        ({"due": "2026-03-01"}, {"n7": {"due": None}}),
        # The user can want a task again.
        ({"task_id": None}, {}),
    ):
        linked = tr.remember(end.state, "tasks", "n7", link).state
        opened = tr.update_loan(linked, "n7", {"returned": None}).state
        assert opened["local"] == {"tasks": kept}
    assert fired(back) == [("loan_updated", ids | {"changed": ["returned"]})]
    other = tr.update_loan(end.state, "n7", {"returned": "2026-03-01"})
    assert fired(other) == [("loan_updated", ids | {"changed": ["returned"]})]
    assert refused(tr.update_loan, state, "n7", {"returned": "2025-12-31"}) == (
        "returned_before_start",
        {},
    )
    again = tr.lend(end.state, "n6", {"party": "Q"}, ctx).state
    assert refused(tr.update_loan, again, "n7", {"returned": None}) == (
        "copy_already_lent",
        {},
    )
    digital = tr.update_copy(end.state, "n6", {"format": "digital"}).state
    assert refused(tr.update_loan, digital, "n7", {"returned": None}) == (
        "digital_no_loan",
        {},
    )
    for call in (tr.lend, tr.borrow):
        args = ("n5", "alex") if call is tr.borrow else ("n6",)
        data = {"party": "P", "returned": "2030-01-01"}
        key, where = refused(call, end.state, *args, data, ctx)
        assert (key, where) == ("unknown_field", {"field": "returned"})


def test_a_borrowed_item_opens_again(state, ctx):
    state = tr.borrow(state, "n5", "alex", {"party": "P"}, ctx).state
    state = tr.return_loan(state, "n7", ctx).state
    assert tr.update_loan(state, "n7", {"returned": None}).record["returned"] is None


def test_set_status(state, ctx):
    change = tr.set_status(state, "n5", "alex", {"rating": 4}, ctx)
    assert change.record == models.blank_status(NOW) | {"rating": 4}
    assert fired(change) == [
        (
            "status_changed",
            {"item_id": "n5", "person_id": "alex", "changed": ["status", "rating"]},
        )
    ]
    started = tr.set_status(change.state, "n5", "alex", {"status": "started"}, ctx)
    assert started.record["started"] == TODAY
    done = tr.set_status(started.state, "n5", "alex", {"status": "done"}, ctx)
    assert (done.record["finished"], done.record["times"]) == (TODAY, 1)
    same = tr.set_status(done.state, "n5", "alex", {"status": "done"}, ctx)
    assert same.events == ()
    again = tr.set_status(done.state, "n5", "alex", {"status": "want"}, ctx)
    data = {"status": "done", "times": 9, "finished": "2026-01-01"}
    own = tr.set_status(again.state, "n5", "alex", data, ctx).record
    assert (own["finished"], own["times"]) == ("2026-01-01", 9)
    data = {"status": "started", "started": "2026-01-01"}
    own = tr.set_status(state, "n5", "alex", data, ctx).record
    assert own["started"] == "2026-01-01"


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ({}, None),
        ({"rating": 4}, {"status": None, "rating": 4}),
        ({"private_notes": "Mine"}, {"status": None, "private_notes": "Mine"}),
        ({"started": "2026-01-02"}, {"status": None, "started": "2026-01-02"}),
        ({"finished": "2026-01-03"}, {"status": None, "finished": "2026-01-03"}),
        (
            {"times": 2, "finished": "2026-01-03", "rating": 5},
            {"status": "done", "times": 2, "finished": "2026-01-03", "rating": 5},
        ),
    ],
)
def test_unwant(state, ctx, before, after):
    state = tr.add_item(state, {"title": "Other"}, ctx).state
    for key, data in (("n5", before), ("n7", {})):
        state = tr.set_status(state, key, "alex", {"status": "want"} | data, ctx).state
    later = context("z", now="2026-11-01T00:00:00+00:00")
    change = tr.unwant(state, ["gone", "n5", "n5"], "alex", later)
    rows = change.state["statuses"]["alex"]
    assert rows["n7"] == state["statuses"]["alex"]["n7"]
    if after is None:
        assert "n5" not in rows
    else:
        blank = models.blank_status("2026-11-01T00:00:00+00:00")
        assert rows["n5"] == blank | after
    ids = {"item_id": "n5", "person_id": "alex"}
    assert fired(change) == [("status_changed", ids | {"changed": ["status"]})]


def test_unwant_leaves_each_other_status(state, ctx):
    state = tr.set_status(state, "n5", "alex", {"status": "started"}, ctx).state
    assert tr.unwant(state, ["n5"], "alex", ctx).state == state
    assert tr.unwant(state, ["n5"], "sam", ctx).state["statuses"] is state["statuses"]


def test_no_status(state, ctx):
    data = {"status": "want", "rating": 2}
    state = tr.set_status(state, "n5", "alex", data, ctx).state
    change = tr.set_status(state, "n5", "alex", {"status": None}, ctx)
    assert (change.record["status"], change.record["rating"]) == (None, 2)
    again = tr.set_status(change.state, "n5", "alex", {"status": "done"}, ctx)
    assert again.record["times"] == 1


def test_clear_status(state, ctx):
    change = tr.set_status(state, "n5", "alex", {}, ctx)
    assert fired(change)[0][1]["changed"] == ["status"]
    gone = tr.clear_status(change.state, "n5", "alex")
    assert gone.state["statuses"] == {}
    assert fired(gone) == [
        (
            "status_changed",
            {"item_id": "n5", "person_id": "alex", "changed": ["status"]},
        )
    ]
    assert refused(tr.clear_status, gone.state, "n5", "alex") == (
        "status_not_found",
        {},
    )
    assert refused(tr.set_status, state, "no", "alex", {}, ctx)[0] == "item_not_found"
    assert refused(tr.set_status, state, "n5", "", {}, ctx)[1] == {"field": "person_id"}


# ── People and wishlist ──────────────────────────────────────────────────────


def test_set_person(state):
    change = tr.set_person(state, "alex", {"yearly_goal": 24})
    assert change.record == {
        "share_status": True,
        "wishlist_todo": None,
        "yearly_goal": 24,
        "scan_auto": True,
    }
    assert tr.set_person(state, "alex", {"scan_auto": False}).record["scan_auto"] is (
        False
    )
    assert rules.settings_of(change.state, "alex") == change.record
    assert rules.settings_of(state, "alex") == models.blank_person()
    assert fired(change) == [
        ("person_settings_updated", {"person_id": "alex", "changed": ["yearly_goal"]})
    ]
    assert tr.set_person(state, "alex", {"share_status": True}).state == state
    assert refused(tr.set_person, state, "", {})[1] == {"field": "person_id"}


def test_wishlist(state, ctx):
    item = tr.add_item(state, {"title": "Orbit Zero"}, ctx)
    key = item.record["id"]
    wish = tr.wish(item.state, key, "alex", ctx)
    assert wish.record["wishlist"] == {
        "person_id": "alex",
        "buy": False,
        "added_at": NOW,
    }
    assert fired(wish) == [("wishlist_added", {"item_id": key, "person_id": "alex"})]
    later = context("z", now="2026-11-01T00:00:00+00:00")
    buy = tr.wish(wish.state, key, "alex", later, buy=True)
    ids = {"item_id": key, "person_id": "alex"}
    assert fired(buy) == [("wishlist_updated", ids | {"changed": ["buy"]})]
    assert buy.record["wishlist"] == {"person_id": "alex", "buy": True, "added_at": NOW}
    assert tr.wish(buy.state, key, "alex", later, buy=True).events == ()
    gone = ("wishlist_removed", {"item_id": key, "person_id": "alex"})
    local = {"local": {"todo": {key: LINK}, "lookup": {key: 2}}}
    same = tr.wish(buy.state | local, key, "alex", later)
    assert same.state["local"] == local["local"]
    # The to-do item is on the list of the first person.
    other = tr.wish(buy.state | local, key, "sam", later)
    assert fired(other) == [("wishlist_added", {"item_id": key, "person_id": "sam"})]
    off = tr.unwish(buy.state | local, key)
    assert off.record["wishlist"] is None
    assert other.state["local"]["todo_remove"] == LEAVES
    assert off.state["local"] == {
        "todo": {},
        "todo_remove": LEAVES,
        "lookup": {key: 2},
    }
    assert fired(off) == [gone]
    assert refused(tr.unwish, off.state, key) == ("not_on_wishlist", {})
    bought = tr.add_copy(buy.state, key, {}, ctx)
    assert bought.state["items"][key]["wishlist"] is None
    assert fired(bought)[0] == gone
    owned = tr.wish(state, "n5", "alex", ctx)
    second = tr.add_copy(owned.state, "n5", {}, ctx)
    assert second.state["items"]["n5"]["wishlist"] is not None
    # "Got it" takes the item off the list, also with a copy from before.
    got = tr.add_copy(owned.state, "n5", {}, ctx, off_wishlist=True)
    assert got.state["items"]["n5"]["wishlist"] is None
    assert [name for name, _ in fired(got)] == ["wishlist_removed", "copy_added"]
    none = tr.add_copy(state, "n5", {}, ctx, off_wishlist=True)
    assert [name for name, _ in fired(none)] == ["copy_added"]
    assert refused(tr.wish, state, "n5", "", ctx)[0] == "field_required"


@pytest.mark.parametrize("link", [todo_link(None), todo_link(bought=True)])
def test_a_to_do_item_that_stays_on_its_list(state, ctx, link):
    """It is done, or a link of an earlier version has no id and no text."""
    state = tr.wish(state, "n5", "alex", ctx).state | {"local": {"todo": {"n5": link}}}
    assert tr.unwish(state, "n5").state["local"] == {"todo": {}}


@pytest.mark.parametrize("known", [None, "u1"])
def test_an_item_leaves_its_list(state, ctx, known):
    """The plan can know the id before the link has it."""
    state = tr.wish(state, "n5", "alex", ctx).state
    state |= {"local": {"todo": {"n5": todo_link(known), "x": LINK}}}
    before = copy.deepcopy(state)
    change = tr.leave_list(state, "n5", "u1")
    assert state == before
    assert change.events == ()
    assert change.state["local"] == {"todo": {"x": LINK}, "todo_remove": LEAVES}
    gone = tr.leave_list(state, "n5", None)
    assert gone.state["local"] == {"todo": {"x": LINK}}


def test_a_to_do_item_that_is_on_its_way(state, ctx):
    """2 of them can have the same text, and a new name of the list keeps both."""
    link = todo_link(None) | {"text": "Dusk", "is_late": True}
    for _ in range(2):
        state = tr.wish(state, "n5", "alex", ctx).state
        state = tr.remember(state, "todo", "n5", link).state
        state = tr.unwish(state, "n5").state
    row = {"entity_id": "todo.alex", "uid": None, "text": "Dusk"}
    rows = {"todo.alex ?0": row, "todo.alex ?1": row}
    assert state["local"] == {"todo": {}, "todo_remove": rows}
    other = {"entity_id": "todo.new", "uid": None, "text": "Dawn"}
    state = tr.remember(state, "todo_remove", "todo.new ?0", other).state
    new = tr.rename_list(state, "todo.alex", "todo.new").state
    moved = row | {"entity_id": "todo.new"}
    assert new["local"]["todo_remove"] == {
        "todo.new ?0": other,
        "todo.new ?1": moved,
        "todo.new ?2": moved,
    }


def test_equal_uids_of_2_lists(state, ctx):
    state |= {"local": {"todo_remove": LEAVES}}
    state = tr.wish(state, "n5", "alex", ctx).state
    state["local"]["todo"] = {"n5": todo_link(entity_id="todo.gifts")}
    assert tr.unwish(state, "n5").state["local"]["todo_remove"] == LEAVES | {
        "todo.gifts u1": {"entity_id": "todo.gifts", "uid": "u1"}
    }


def test_a_list_with_a_new_name(state):
    for person, todo in (("alex", "todo.alex"), ("sam", "todo.sam")):
        state = tr.set_person(state, person, {"wishlist_todo": todo}).state
    other = todo_link("u2", entity_id="todo.sam")
    state |= {"local": {"todo": {"n5": LINK, "n6": other}, "todo_remove": LEAVES}}
    before = copy.deepcopy(state)
    change = tr.rename_list(state, "todo.alex", "todo.new")
    assert state == before
    people = change.state["people"]
    assert people["alex"]["wishlist_todo"] == "todo.new"
    assert people["sam"]["wishlist_todo"] == "todo.sam"
    new = {"entity_id": "todo.new", "uid": "u1"}
    assert change.state["local"] == {
        "todo": {"n5": LINK | {"entity_id": "todo.new"}, "n6": other},
        "todo_remove": {"todo.new u1": new},
    }
    assert fired(change) == [
        ("person_settings_updated", {"person_id": "alex", "changed": ["wishlist_todo"]})
    ]
    none = tr.rename_list(state | {"local": {}}, "todo.alex", "todo.new").state
    assert none["people"]["alex"]["wishlist_todo"] == "todo.new"
    same = tr.rename_list(state, "todo.x", "todo.y")
    assert (same.state, same.events) == (state, ())
    assert same.state["local"] is state["local"]


def test_remember(state):
    first = tr.remember(state, "tasks", "n9", {"task_id": "t"})
    assert first.state["local"] == {"tasks": {"n9": {"task_id": "t"}}}
    assert state["local"] == {}
    assert (first.events, first.record) == ((), {})
    same = tr.remember(first.state, "tasks", "n9", {"task_id": "t"})
    assert same.state["local"] is first.state["local"]
    second = tr.remember(first.state, "tasks", "n8", 1)
    gone = tr.remember(second.state, "tasks", "n9", None)
    assert gone.state["local"] == {"tasks": {"n8": 1}}
    assert tr.remember(state, "todo", "n9", None).state == state


def test_2_steps_are_1_change(state, ctx):
    change = tr.add_item(state, {"title": "Orbit Zero"}, ctx).then(
        lambda s, item: tr.add_copy(s, item["id"], {"shelf_id": "n4"}, ctx)
    )
    assert change.record["shelf_id"] == "n4"
    assert change.record["item_id"] in change.state["items"]
    assert [event.name for event in change.events] == ["item_added", "copy_added"]
    local = state | {"local": {"todo": {"n5": LINK}, "lookup": {"n5": 2}}}
    both = tr.remember(local, "x", "y", 1).then(lambda s, _: tr.delete_item(s, "n5"))
    later = tr.delete_item(local, "n5").then(lambda s, _: tr.remember(s, "x", "y", 1))
    left = {"todo": {}, "lookup": {}, "todo_remove": LEAVES, "x": {"y": 1}}
    assert both.state["local"] == later.state["local"] == left


def test_a_transition_leaves_its_document(state, ctx):
    state = tr.lend(state, "n6", {"party": "P"}, ctx).state
    state = tr.set_status(state, "n5", "alex", {}, ctx).state
    before = copy.deepcopy(state)
    tr.delete_place(state, "rooms", "n1", force=True)
    tr.update_item(state, "n5", {"title": "B", "movie": {"cast": ["C"]}}, ctx)
    tr.set_status(state, "n5", "sam", {}, ctx)
    tr.clear_status(state, "n5", "alex")
    tr.add_photo(state, "n5", "a.jpg", ctx)
    tr.delete_item(state, "n5")
    assert state == before


def test_the_values_of_a_new_copy(state, ctx):
    assert tr.add_copy(state, "n5", {}, ctx).record == {
        "id": "n7",
        "item_id": "n5",
        "shelf_id": None,
        "format": "dvd",
        "edition": "",
        "condition": None,
        "acquired": None,
        "acquired_from": "",
        "price": None,
        "value": None,
        "note": "",
        "created_at": NOW,
    }


def test_the_values_of_a_new_status(state, ctx):
    assert tr.set_status(state, "n5", "alex", {}, ctx).record == {
        "status": "want",
        "rating": None,
        "started": None,
        "finished": None,
        "times": 0,
        "private_notes": "",
        "updated_at": NOW,
    }


@pytest.mark.parametrize("bad", [3, "x" * 201])
def test_a_person_id_is_a_short_text(state, ctx, bad):
    for call in (
        lambda: tr.set_status(state, "n5", bad, {}, ctx),
        lambda: tr.wish(state, "n5", bad, ctx),
        lambda: tr.borrow(state, "n5", bad, {"party": "L"}, ctx),
        lambda: tr.set_person(state, bad, {}),
    ):
        assert refused(call)[1]["field"] == "person_id"


def test_more_refusals(state, ctx):
    assert refused(tr.wish, state, "n5", "alex", ctx, buy=3)[1] == {"field": "buy"}
    lent = tr.lend(state, "n6", {"party": "P"}, ctx).state
    assert refused(tr.return_loan, lent, "n7", ctx, returned="x") == (
        "invalid_date",
        {"field": "returned"},
    )
    assert refused(tr.add_photo, state, "n5", "x" * 201, ctx) == (
        "field_too_long",
        {"field": "file", "max": "200"},
    )
    assert tr.add_photo(state, "n5", "x" * 200, ctx).record["photos"]


def test_a_number_that_the_code_raises_stays_in_its_limits(state, ctx):
    data = {"status": "done", "times": 1000}
    full = tr.set_status(state, "n5", "alex", data, ctx).state
    full = tr.set_status(full, "n5", "alex", {"status": "want"}, ctx).state
    done = tr.set_status(full, "n5", "alex", {"status": "done"}, ctx)
    assert done.record["times"] == 1000
    last = tr.update_place(state, "rooms", "n1", {"order": 1_000_000}).state
    room = tr.add_place(last, "rooms", {"name": "B"}, ctx)
    assert room.record["order"] == 1_000_000


def test_a_new_kind_is_1_entry(monkeypatch, ctx):
    """What a later version adds for music, and an item that changes to it."""
    music = models.Kind(
        fields={"tracks": models.ITEM_FIELDS["tags"], "artists": fields.str_list},
        blank={"tracks": [], "artists": []},
        formats=("other",),
        creators="artists",
    )
    data = {
        "title": "Kind",
        "kind": "other",
        "creators": ["Ana"],
        "other": {"label": "Vinyl"},
    }
    vinyl = tr.add_item(models.empty_state(), data, ctx)
    monkeypatch.setitem(models.KINDS, "music", music)
    key = vinyl.record["id"]
    change = tr.update_item(vinyl.state, key, {"kind": "music"}, ctx)
    assert rules.creators_of(change.record) == ["Ana"]
    assert change.record["kinds"]["other"] == {"label": "Vinyl"}
    scan = lookup.recognized({"title": "New", "kind": "Music", "creator": "Bo"})
    added = tr.add_item(change.state, scan.item_data(), ctx)
    assert added.record["kinds"] == {"music": {"tracks": [], "artists": ["Bo"]}}
    copied = tr.add_copy(added.state, added.record["id"], scan.copy_data(), ctx)
    assert copied.record["format"] == "other"
    assert rules.problems(copied.state) == []
    assert document.load(copied.state) == copied.state
    export = transfer.build_export(copied.state)
    plan = transfer.plan_import(models.empty_state(), export, ctx)
    assert plan.state == copied.state


def test_refs(state, ctx):
    full = {str(n): "x" for n in range(50)}
    assert tr.update_item(state, "n5", {"refs": full}, ctx).record["refs"] == full
    item = tr.update_item(state, "n5", {"refs": {" s ": " 1 ", "t": ""}}, ctx)
    assert item.record["refs"] == {"s": "1"}
    assert tr.update_item(item.state, "n5", {"refs": None}, ctx).record["refs"] == {}
    for bad, key, more in (
        ("x", "invalid_field", {}),
        ({"s": 3}, "invalid_field", {}),
        ({3: "s"}, "invalid_field", {}),
        ({" ": "s"}, "field_required", {}),
        (full | {"more": "x"}, "field_too_long", {"max": "50"}),
    ):
        call = (tr.update_item, state, "n5", {"refs": bad}, ctx)
        assert refused(*call) == (key, {"field": "refs"} | more)


def test_more_values(state, ctx):
    later = context("z", now="2026-11-01T00:00:00+00:00", today="2026-11-01")
    photo = tr.add_photo(state, "n5", "a.jpg", later)
    assert photo.record["updated_at"] == later.now
    # The order counts only the shelves of the same bookcase.
    case = {"room_id": "n1", "name": "Other"}
    other = tr.add_place(state, "bookcases", case, ctx)
    shelf = {"bookcase_id": other.record["id"], "name": "Top"}
    assert tr.add_place(other.state, "shelves", shelf, ctx).record["order"] == 0
    lent = tr.lend(state, "n6", {"party": "P"}, ctx)
    ids = {
        "id": lent.record["id"],
        "item_id": "n5",
        "copy_id": "n6",
        "direction": "out",
    }
    assert lent.record["started"] == TODAY
    updated = tr.update_loan(lent.state, ids["id"], {"note": "Hi"})
    assert fired(updated) == [("loan_updated", ids | {"changed": ["note"]})]
    deleted = tr.delete_loan(lent.state, ids["id"])
    assert fired(deleted) == [("loan_removed", ids)]


def test_a_cleared_status_leaves_the_other_items(state, ctx):
    state = tr.add_item(state, {"title": "B"}, ctx).state
    for key in ("n5", "n7"):
        state = tr.set_status(state, key, "alex", {"status": "done"}, ctx).state
    left = tr.clear_status(state, "n5", "alex").state["statuses"]["alex"]
    assert left == {"n7": state["statuses"]["alex"]["n7"]}
    # A change of another field does not count as done again.
    again = tr.set_status(state, "n5", "alex", {"rating": 4}, ctx)
    assert (again.record["status"], again.record["times"]) == ("done", 1)
    assert fired(again)[0][1]["changed"] == ["rating"]


def test_the_settings_of_a_person_keep_each_value(state):
    state = tr.set_person(state, "alex", {"yearly_goal": 5}).state
    new = tr.set_person(state, "alex", {"share_status": False}).record
    assert new == models.blank_person() | {"share_status": False, "yearly_goal": 5}
