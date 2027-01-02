"""The export and the import."""

from __future__ import annotations

import copy
import json
import re

import pytest
from core_support import NOW, TODAY, context, examples, hex_context, small, todo_link
from hypothesis import given, settings
from hypothesis import strategies as st

from custom_components.home_keeper_media.core import models, rules, transfer
from custom_components.home_keeper_media.core import transitions as tr
from custom_components.home_keeper_media.core.fields import MediaError

LATER = "2027-01-01T00:00:00+00:00"


@pytest.fixture
def state():
    ctx = context()
    state = tr.lend(small(ctx), "n6", {"party": "P"}, ctx).state
    state = tr.set_status(state, "n5", "alex", {"rating": 3}, ctx).state
    state = tr.set_person(state, "alex", {"yearly_goal": 5}).state
    state = tr.wish(state, "n5", "alex", ctx).state
    other = {"title": "Green", "kind": "other", "other": {"label": "Vinyl"}}
    return tr.add_item(state, other, ctx).state


def plan(state, data):
    later = context("z", now=LATER, today="2027-01-01")
    before = copy.deepcopy((state, data))
    result = transfer.plan_import(state, data, later)
    assert (state, data) == before
    assert rules.problems(result.state) == []
    return result


def problems(result):
    return [
        (p.section, p.index, p.error.key, p.error.placeholders) for p in result.problems
    ]


def test_the_export_then_the_import_gives_equal_data():
    ctx = hex_context()
    state = tr.add_place(models.empty_state(), "rooms", {"name": "Den"}, ctx)
    room = state.record["id"]
    data = {"name": "Case", "room_id": room}
    state = tr.add_place(state.state, "bookcases", data, ctx)
    case = state.record["id"]
    for name in ("Top", "Low"):
        data = {"name": name, "bookcase_id": case}
        state = tr.add_place(state.state, "shelves", data, ctx)
    shelf = state.record["id"]
    state = tr.add_item(state.state, {"title": "Night Ferry"}, ctx)
    item = state.record["id"]
    state = tr.add_copy(state.state, item, {"shelf_id": shelf}, ctx)
    state = tr.lend(state.state, state.record["id"], {"party": "P"}, ctx).state
    state = tr.set_status(state, item, "alex", {"rating": 3}, ctx).state
    state = tr.set_person(state, "alex", {"yearly_goal": 5}).state
    state = tr.wish(state, item, "alex", ctx).state
    other = {"title": "Green", "kind": "other", "other": {"label": "Vinyl"}}
    state = tr.add_item(state, other, ctx).state
    data = json.loads(json.dumps(transfer.build_export(state)))
    result = plan(models.empty_state(), data)
    assert result.problems == []
    assert result.state == state
    assert result.created == {
        "rooms": 1,
        "bookcases": 1,
        "shelves": 2,
        "items": 2,
        "copies": 1,
        "loans": 1,
        "statuses": 1,
        "people": 1,
    }
    again = plan(result.state, data)
    assert again.state == result.state
    assert (again.created, again.updated) == ({}, {})


def test_the_export_leaves_out_local_data(state):
    state |= {"shelf_owner": "lib", "local": {"loans": {"n7": {"task": "t"}}}}
    state["items"]["n5"]["photos"] = [{"id": "p", "file": "secret.jpg"}]
    data = transfer.build_export(state)
    assert "local" not in data
    assert "shelf_owner" not in data
    assert "secret" not in json.dumps(data)
    assert set(data) == {"format", *models.RECORD_SECTIONS, "statuses", "people"}


def test_an_import_updates_by_id(state):
    data = {
        "format": 1,
        "items": [{"id": "n5", "title": "New", "movie": {"cast": ["A"]}}],
    }
    result = plan(state, data)
    assert result.updated == {"items": 1}
    assert result.created == {}
    item = result.state["items"]["n5"]
    assert item["title"] == "New"
    assert item["kinds"]["movie"]["cast"] == ["A"]
    assert item["wishlist"] == state["items"]["n5"]["wishlist"]
    assert item["created_at"] == NOW


def test_an_import_finds_an_item_by_its_title(state):
    data = {
        "format": 1,
        "items": [{"id": "x", "title": "night ferry!"}],
        "copies": [{"id": "c", "item_id": "x"}],
    }
    result = plan(state, data)
    assert result.state["copies"]["c"]["item_id"] == "n5"
    assert result.state["items"] == state["items"]
    other = {"id": "x", "title": "Green", "kind": "other", "other": {"label": "CD"}}
    assert "x" in plan(state, {"format": 1, "items": [other]}).state["items"]


def test_a_title_that_is_in_doubt_is_a_new_item(state):
    """2 rows or 2 items with the title: a wrong match would mix 2 items."""
    rows = [{"id": "x", "title": "Night Ferry"}, {"id": "y", "title": "Night Ferry"}]
    data = {"format": 1, "items": rows}
    result = plan(state, data)
    assert set(result.state["items"]) == {"n5", "n8", "x", "y"}
    assert plan(result.state, data).state == result.state
    twin = tr.add_item(state, {"title": "Night Ferry"}, context("t")).state
    assert "x" in plan(twin, {"format": 1, "items": rows[:1]}).state["items"]


def test_an_import_keeps_the_photos_of_an_item(state):
    state = tr.add_photo(state, "n5", "a.jpg", context("p")).state
    data = {
        "format": 1,
        "items": [{"id": "x", "title": "Night Ferry", "kind": "movie"}],
    }
    item = plan(state, data).state["items"]["n5"]
    assert item["photos"] == state["items"]["n5"]["photos"]
    assert item["created_at"] == NOW


def test_an_import_finds_a_place_by_its_name(state):
    data = {
        "format": 1,
        "rooms": [{"id": "r", "name": "DEN"}, {"id": "c" * 32, "name": "Attic"}],
        "bookcases": [{"id": "b", "room_id": "r", "name": "Case", "note": "Oak"}],
        "shelves": [
            {"id": "s", "bookcase_id": "b", "name": "Top"},
            {"id": "d" * 32, "bookcase_id": "b", "name": "New"},
        ],
    }
    result = plan(state, data)
    assert set(result.state["rooms"]) == {"n1", "c" * 32}
    assert result.state["bookcases"]["n2"]["note"] == "Oak"
    assert set(result.state["shelves"]) == {"n3", "n4", "d" * 32}
    assert result.state["shelves"]["d" * 32]["bookcase_id"] == "n2"


def test_a_bad_record_leaves_the_rest():
    data = {
        "format": 1,
        "rooms": [3, {"name": ""}, {"id": "r", "name": "A"}],
        "bookcases": [{"id": "b", "room_id": "no", "name": "A"}],
        "items": [
            {"id": "i", "title": "A"},
            {"id": "g", "title": "A", "kind": "game"},
            {"id": "o", "title": "A", "kind": "other"},
            {"id": "t"},
        ],
        "copies": [
            {"id": "c", "item_id": "i"},
            {"id": "d", "item_id": "i", "format": "digital"},
            {"id": "e", "item_id": "g"},
            {"id": "f", "item_id": "i", "shelf_id": "no"},
            {"id": "h", "item_id": "i", "created_at": "x"},
        ],
        "loans": [
            {
                "id": "1",
                "direction": "out",
                "item_id": "i",
                "copy_id": "c",
                "party": "P",
            },
            {
                "id": "2",
                "direction": "out",
                "item_id": "i",
                "copy_id": "c",
                "party": "P",
            },
            {
                "id": "3",
                "direction": "out",
                "item_id": "i",
                "copy_id": "d",
                "party": "P",
            },
            {"id": "4", "direction": "in", "item_id": "i", "party": "P"},
            {"id": "5", "direction": "up", "item_id": "i"},
            {
                "id": "6",
                "direction": "in",
                "item_id": "i",
                "person_id": "a",
                "party": "P",
                "started": "2026-01-02",
                "due": "2026-01-01",
            },
            {"id": "7", "direction": "in", "item_id": "i", "person_id": "a"},
            {
                "id": "8",
                "direction": "in",
                "item_id": "i",
                "person_id": "a",
                "party": "P",
                "started": None,
            },
        ],
        "statuses": [{"item_id": "i"}, {"item_id": "no", "person_id": "a"}],
        "people": [{"person_id": "a", "yearly_goal": 0}],
    }
    result = plan(models.empty_state(), data)
    assert list(result.state["items"]) == ["i"]
    assert list(result.state["copies"]) == ["c", "d"]
    assert list(result.state["loans"]) == ["1"]
    assert result.state["statuses"] == result.state["people"] == {}
    assert problems(result) == [
        ("rooms", 0, "invalid_field", {"field": "rooms"}),
        ("rooms", 1, "field_required", {"field": "name"}),
        ("bookcases", 0, "import_no_record", {"field": "room_id", "id": "no"}),
        ("items", 1, "unknown_kind", {"kind": "game", "kinds": "movie, other"}),
        ("items", 2, "field_required", {"field": "other.label"}),
        ("items", 3, "field_required", {"field": "title"}),
        ("copies", 2, "import_no_record", {"field": "item_id", "id": "g"}),
        ("copies", 3, "import_no_record", {"field": "shelf_id", "id": "no"}),
        ("copies", 4, "invalid_date", {"field": "created_at"}),
        ("loans", 1, "copy_already_lent", {}),
        ("loans", 2, "digital_no_loan", {}),
        ("loans", 3, "field_required", {"field": "person_id"}),
        ("loans", 4, "invalid_choice", {"field": "direction", "options": "out, in"}),
        ("loans", 5, "due_before_start", {}),
        ("loans", 6, "field_required", {"field": "party"}),
        ("loans", 7, "field_required", {"field": "started"}),
        ("statuses", 0, "field_required", {"field": "person_id"}),
        ("statuses", 1, "import_no_record", {"field": "item_id", "id": "no"}),
        (
            "people",
            0,
            "out_of_range",
            {"field": "yearly_goal", "low": "1", "high": "10000"},
        ),
    ]


def test_an_import_obeys_the_rules_of_the_document(state):
    base = transfer.build_export(state)
    rows = [{"id": "n6", "item_id": "n8", "shelf_id": "n3"}]
    result = plan(state, base | {"copies": rows, "loans": []})
    assert problems(result) == [("copies", 0, "import_other_item", {"id": "n6"})]
    rows = [{"id": "n6", "item_id": "n5", "format": "digital", "shelf_id": "n3"}]
    result = plan(state, base | {"copies": rows, "loans": []})
    assert problems(result) == [("copies", 0, "digital_no_shelf", {})]
    rows = [{"id": "n6", "item_id": "n5", "format": "digital", "shelf_id": None}]
    result = plan(state, base | {"copies": rows, "loans": []})
    assert problems(result) == [("copies", 0, "digital_no_loan", {})]
    loan = base["loans"][0] | {"item_id": "n8"}
    result = plan(state, base | {"loans": [loan]})
    assert problems(result) == [("loans", 0, "import_other_item", {"id": "n6"})]


@pytest.mark.parametrize(
    ("data", "key"),
    [
        (None, "import_damaged"),
        ({}, "import_damaged"),
        ({"format": "1"}, "import_damaged"),
        ({"format": True}, "import_damaged"),
        ({"format": 0}, "import_damaged"),
        ({"format": 1, "items": {}}, "import_damaged"),
        ({"format": 2}, "import_newer"),
    ],
)
def test_a_file_that_is_not_an_export_is_refused(data, key):
    with pytest.raises(MediaError) as info:
        transfer.plan_import(models.empty_state(), data, context())
    assert info.value.key == key
    want = {"section": "items" if data and "items" in data else "format"}
    if key == "import_newer":
        want = {"format": "2", "known": "1"}
    assert info.value.placeholders == want


def test_an_import_updates_only_the_fields_of_the_file(state):
    """Each record keeps the fields that its row does not have."""
    state = tr.update_copy(state, "n6", {"note": "Hi"}).state
    vinyl = tr.update_item(state, "n8", {"movie": {"cast": ["Ana"]}}, context("p"))
    data = {
        "format": 1,
        "rooms": [{"id": "n1", "area_id": "den"}],
        "bookcases": [{"id": "n2", "room_id": "n1", "note": "Oak"}],
        "shelves": [{"id": "n4", "bookcase_id": "n2", "name": "Bottom"}],
        "items": [
            {"id": "n8", "other": {"label": "LP"}, "movie": {"runtime": 9}},
            {"id": "n5", "year": 2004},
        ],
        "copies": [{"id": "n6", "item_id": "n5", "edition": "Box"}],
        "loans": [
            {
                "id": "n7",
                "direction": "out",
                "item_id": "n5",
                "copy_id": "n6",
                "note": "Soon",
            }
        ],
        "statuses": [{"item_id": "n5", "person_id": "alex", "times": 2}],
        "people": [{"person_id": "alex", "share_status": False}],
    }
    result = plan(vinyl.state, data)
    assert result.problems == []
    assert result.created == {}
    new, old = result.state, vinyl.state
    assert new["rooms"]["n1"] == old["rooms"]["n1"] | {"area_id": "den"}
    assert new["bookcases"]["n2"] == old["bookcases"]["n2"] | {"note": "Oak"}
    assert new["shelves"]["n4"] == old["shelves"]["n4"] | {"name": "Bottom"}
    assert new["items"]["n5"] == old["items"]["n5"] | {
        "year": 2004,
        "updated_at": LATER,
    }
    assert new["items"]["n8"] == old["items"]["n8"] | {
        "updated_at": LATER,
        "kinds": {
            "other": {"label": "LP"},
            "movie": vinyl.record["kinds"]["movie"] | {"runtime": 9},
        },
    }
    assert new["copies"]["n6"] == old["copies"]["n6"] | {"edition": "Box"}
    assert new["loans"]["n7"] == old["loans"]["n7"] | {"note": "Soon"}
    row = old["statuses"]["alex"]["n5"]
    assert new["statuses"]["alex"]["n5"] == row | {"times": 2}
    assert new["people"]["alex"] == old["people"]["alex"] | {"share_status": False}


def rich(state):
    """The state with a value in each field of 1 item, 1 room and 1 bookcase."""
    data = {
        "creators": ["Mira"],
        "barcode": "4006381333931",
        "description": "D",
        "genres": ["G"],
        "tags": ["T"],
        "notes": "N",
        "refs": {"s": "1"},
        "movie": {"cast": ["Ana"], "directors": ["Mira"], "original_title": "O"},
        "other": {"label": "Tape"},
    }
    state = tr.update_item(state, "n5", data, context("p")).state
    state = tr.update_place(state, "rooms", "n1", {"area_id": "den"}).state
    return tr.update_place(state, "bookcases", "n2", {"note": "Oak", "order": 4}).state


def test_a_match_by_name_keeps_what_the_file_does_not_have(state):
    state = rich(state)
    data = {
        "format": 1,
        "rooms": [{"id": "r", "name": "Den", "order": 9}],
        "bookcases": [{"id": "b", "room_id": "r", "name": "case"}],
        "items": [{"id": "x", "title": "Night Ferry", "movie": {"runtime": 90}}],
    }
    result = plan(state, data)
    assert result.created == {}
    old, new = state["items"]["n5"], result.state["items"]["n5"]
    movie = old["kinds"]["movie"] | {"runtime": 90}
    kinds = old["kinds"] | {"movie": movie}
    assert new == old | {"kinds": kinds, "updated_at": LATER}
    assert result.state["rooms"] == state["rooms"]
    case = state["bookcases"]["n2"]
    assert result.state["bookcases"]["n2"] == case
    again = plan(result.state, data)
    assert (again.state, again.updated) == (result.state, {})


def test_an_empty_value_clears_only_a_record_with_the_same_id(state):
    """The export of another home has an empty text for each field without a value."""
    state = rich(state)
    blank = models.blank_item(NOW) | {"title": "Night Ferry", "kinds": None}
    row = {k: v for k, v in blank.items() if k in transfer._ITEM_KEYS}
    row |= {"movie": models.blank_kind("movie"), "id": "x"}
    data = {
        "format": 1,
        "rooms": [{"id": "r", "name": "Den", "area_id": None}],
        "items": [row],
    }
    result = plan(state, data)
    assert result.state == state
    result = plan(state, data | {"items": [row | {"id": "n5"}]})
    new = result.state["items"]["n5"]
    assert (new["notes"], new["creators"], new["wishlist"]) == ("", [], None)


@pytest.mark.parametrize(
    ("row", "same"),
    [
        ({"creators": ["ABBA"]}, False),
        ({"creators": ["queen!", "Other"]}, True),
        ({}, True),
        ({"refs": {"s": "2"}}, False),
        ({"refs": {"s": "1"}}, True),
        ({"refs": {"t": "2"}}, True),
        ({"year": 1999}, False),
        ({"other": {"label": "CD"}}, False),
    ],
)
def test_2_albums_with_the_same_title(row, same):
    data = {"title": "Greatest Hits", "kind": "other", "other": {"label": "Vinyl"}}
    more = {"creators": ["Queen"], "refs": {"s": "1"}}
    state = tr.add_item(models.empty_state(), data | more, context()).state
    result = plan(state, {"format": 1, "items": [data | {"id": "x"} | row]})
    assert len(result.state["items"]) == (1 if same else 2)


def test_a_backup_gives_back_1_of_2_twins():
    ctx = hex_context()
    change = tr.add_place(models.empty_state(), "rooms", {"name": "A"}, ctx)
    room = change.record["id"]
    change = tr.add_place(change.state, "rooms", {"name": "A"}, ctx)
    change = tr.add_item(change.state, {"title": "Night Ferry"}, ctx)
    film = change.record["id"]
    state = tr.add_item(change.state, {"title": "Night Ferry"}, ctx).state
    backup = transfer.build_export(state)
    gone = tr.delete_item(tr.delete_place(state, "rooms", room).state, film).state
    result = plan(gone, backup)
    assert result.created == {"rooms": 1, "items": 1}
    assert result.updated == {}
    assert result.state == state


def test_rows_without_a_good_id_get_the_same_id_again(state):
    copies = [{"item_id": "n5"}, {"item_id": "n5"}, {"id": "c 1", "item_id": "n5"}]
    loan = {"direction": "in", "item_id": "n5", "person_id": "a", "party": "P"}
    data = {
        "format": 1,
        "items": [{"id": "n5"}, {"title": "!!!"}],
        "copies": copies,
        "loans": [loan],
    }
    result = plan(state, data)
    assert result.created == {"items": 1, "copies": 3, "loans": 1}
    assert plan(result.state, data).state == result.state


def test_a_space_around_an_id_is_not_a_part_of_it(state):
    state = tr.update_copy(state, "n6", {"note": "Hi"}).state
    data = {
        "format": 1,
        "items": [{"id": " n5", "year": 2004}],
        "copies": [{"id": "n6 ", "item_id": "n5"}],
    }
    result = plan(state, data)
    assert result.problems == []
    assert result.state["copies"] == state["copies"]
    assert result.state["items"]["n5"]["year"] == 2004


def test_loans_of_a_file_in_each_order(state):
    """An ended loan stays ended, and it makes its copy free first."""
    ended = transfer.build_export(state)["loans"][0] | {"returned": TODAY}
    new = ended | {"id": "L2", "returned": None}
    base = {
        "format": 1,
        "items": [{"id": "n5"}],
        "copies": [{"id": "n6", "item_id": "n5"}],
    }
    for rows in ([new, ended], [ended, new]):
        result = plan(state, base | {"loans": rows})
        assert result.problems == []
        assert rules.open_loan(result.state, "n6")["id"] == "L2"
    short = {k: v for k, v in ended.items() if k != "returned"}
    again = plan(result.state, base | {"loans": [new, short]})
    assert again.state == result.state
    # A problem has the place of its row in the file.
    rows = [new, {"id": "3"}, ended, {"id": "4", "returned": TODAY}]
    found = problems(plan(state, base | {"loans": rows}))
    assert [index for _, index, _, _ in found] == [1, 3]


def test_an_import_while_the_library_owns_the_places(state):
    state |= {"shelf_owner": "lib"}
    top = {"id": "n3", "bookcase_id": "n2", "name": "New name", "order": 7}
    rooms, cases = [{"id": "n1"}], [{"id": "n2", "room_id": "n1"}]
    data = {"format": 1, "rooms": rooms, "bookcases": cases, "shelves": [top]}
    result = plan(state, data)
    assert result.state == state
    shelf = {"id": "e" * 32, "bookcase_id": "n2", "name": "More"}
    more = plan(state, data | {"shelves": [top, shelf]})
    assert more.state["shelves"]["n3"] == state["shelves"]["n3"]
    assert more.state["shelves"]["e" * 32]["name"] == "More"
    # The new shelf must go to the library, so the next step is a merge.
    assert more.state["shelf_owner"] is None


def test_names_with_only_signs_are_different_names(state):
    state = tr.add_place(state, "rooms", {"name": "!!!"}, context("r")).state
    data = {"format": 1, "rooms": [{"id": "x", "name": "???"}]}
    assert plan(state, data).created == {"rooms": 1}


def test_a_to_do_item_goes_with_its_wish(state):
    state |= {"local": {"todo": {"n5": todo_link()}}}
    leaves = {"todo.alex u1": {"entity_id": "todo.alex", "uid": "u1"}}
    wish = {"person_id": "alex", "added_at": NOW}
    for new, local in (
        (wish, state["local"]),
        (None, {"todo": {}, "todo_remove": leaves}),
        (wish | {"person_id": "sam"}, {"todo": {}, "todo_remove": leaves}),
    ):
        result = plan(state, {"format": 1, "items": [{"id": "n5", "wishlist": new}]})
        assert result.state["local"] == local


def test_a_loan_that_an_import_opens_again_keeps_its_task(state):
    state = tr.remember(state, "tasks", "n7", {"task_id": "t"}).state
    data = transfer.build_export(state)
    assert plan(state, data).state["local"] == state["local"]
    ended = tr.update_loan(state, "n7", {"returned": "2027-01-01"}).state
    result = plan(ended, data)
    assert result.state["loans"]["n7"]["returned"] is None
    link = {"task_id": "t", "due": None}
    assert result.state["local"]["tasks"] == {"n7": link}
    both_ended = transfer.build_export(ended)
    assert plan(ended, both_ended).state["local"] == ended["local"]


def kept(result):
    return [
        (p.section, p.index, p.error.key, p.error.placeholders) for p in result.kept
    ]


def test_an_import_does_not_share_the_status_of_a_person(state):
    row = {"person_id": "sam", "share_status": True, "yearly_goal": 7}
    data = {"format": 1, "people": [{"person_id": "alex"}, row]}
    new = plan(state, data)
    assert (new.state["people"]["sam"]["share_status"], kept(new)) == (True, [])
    state = tr.set_person(state, "sam", {"share_status": False}).state
    result = plan(state, data)
    assert result.state["people"]["sam"]["share_status"] is False
    assert result.state["people"]["sam"]["yearly_goal"] == 7
    assert kept(result) == [("people", 1, "import_share_kept", {"id": "sam"})]
    assert result.problems == []
    # An import can stop it, and says nothing when it changes nothing.
    off = {"format": 1, "people": [{"person_id": "alex", "share_status": False}]}
    assert plan(state, off).state["people"]["alex"]["share_status"] is False
    assert kept(plan(state, {"format": 1, "people": [{"person_id": "sam"}]})) == []


def test_an_import_checks_the_to_do_list(state):
    def run(todo, lists):
        row = {"person_id": "alex", "wishlist_todo": todo, "yearly_goal": 8}
        data = {"format": 1, "people": [{"person_id": "sam"}, row]}
        result = transfer.plan_import(state, data, context("z"), lists)
        assert result.state["people"]["alex"]["yearly_goal"] == 8
        return result.state["people"]["alex"]["wishlist_todo"], kept(result)

    bad = ("people", 1, "todo_entity_not_found", {"entity_id": "todo.x"})
    assert run("todo.x", ["todo.shop"]) == (None, [bad])
    assert run("todo.shop", ["todo.shop"]) == ("todo.shop", [])
    assert run(None, []) == (None, [])
    assert run("todo.x", None) == ("todo.x", [])
    # The list of now stays, also while Home Assistant does not have it.
    state = tr.set_person(state, "alex", {"wishlist_todo": "todo.old"}).state
    assert run("todo.old", []) == ("todo.old", [])
    assert run("todo.x", []) == ("todo.old", [bad])


def test_new_records_of_an_import_have_the_time_of_the_import():
    data = {
        "format": 1,
        "items": [{"id": "i", "title": "A"}],
        "copies": [{"id": "c", "item_id": "i"}],
        "statuses": [{"item_id": "i", "person_id": "a"}],
    }
    new = plan(models.empty_state(), data).state
    now = "2027-01-01T00:00:00+00:00"
    assert new["items"]["i"]["created_at"] == new["items"]["i"]["updated_at"] == now
    assert new["copies"]["c"]["created_at"] == now
    assert new["statuses"]["a"]["i"]["updated_at"] == now


@pytest.mark.parametrize(
    ("section", "values", "key", "field"),
    [
        ("items", {"id": 3}, "invalid_field", "id"),
        ("items", {"id": ["a"]}, "invalid_field", "id"),
        ("items", {"updated_at": "x"}, "invalid_date", "updated_at"),
        ("copies", {"item_id": None}, "field_required", "item_id"),
        ("copies", {"item_id": 3}, "invalid_field", "item_id"),
        ("loans", {"returned": "x"}, "invalid_date", "returned"),
        ("statuses", {"updated_at": "x"}, "invalid_date", "updated_at"),
        ("statuses", {"person_id": 3}, "invalid_field", "person_id"),
        ("people", {"person_id": None}, "field_required", "person_id"),
        ("people", {"person_id": 3}, "invalid_field", "person_id"),
    ],
)
def test_a_problem_names_the_field(state, section, values, key, field):
    data = transfer.build_export(state)
    data[section][0] = data[section][0] | values
    found = problems(plan(state, data))[0]
    assert found == (section, 0, key, {"field": field})


def test_an_import_without_ids():
    data = {"format": 1, "rooms": [{"name": "A"}], "items": [{"title": "B"}]}
    result = plan(models.empty_state(), data)
    (room,), (item,) = result.state["rooms"], result.state["items"]
    assert re.fullmatch("[0-9a-f]{32}", room)
    assert result.state["items"][item]["kind"] == "movie"


def test_an_import_of_the_wishlist(state):
    row = {"id": "n5", "title": "Night Ferry"}
    off = plan(state, {"format": 1, "items": [row | {"wishlist": None}]})
    assert off.state["items"]["n5"]["wishlist"] is None
    for wish, field in (
        (3, "wishlist"),
        ({}, "person_id"),
        ({"person_id": "a"}, "added_at"),
    ):
        result = plan(state, {"format": 1, "items": [row | {"wishlist": wish}]})
        assert result.state == state
        key = "field_required" if wish != 3 else "invalid_field"
        assert result.problems[0].error.key == key
        assert result.problems[0].error.placeholders == {"field": field}
    for name, bad in (("person_id", 3), ("buy", 3), ("added_at", 3)):
        wish = {"person_id": "a", "added_at": NOW, name: bad}
        result = plan(state, {"format": 1, "items": [row | {"wishlist": wish}]})
        assert result.problems[0].error.placeholders == {"field": name}
    wish = {"person_id": "a", "added_at": NOW}
    result = plan(state, {"format": 1, "items": [row | {"wishlist": wish}]})
    assert result.state["items"]["n5"]["wishlist"] == wish | {"buy": False}


def test_an_id_with_unsafe_characters_gets_a_new_id():
    rows = [{"id": "../x", "title": "A"}, {"id": "a" * 64, "title": "B"}]
    copies = [{"id": "c", "item_id": "../x"}]
    data = {"format": 1, "items": rows, "copies": copies}
    result = plan(models.empty_state(), data)
    new, kept = result.state["items"]
    assert re.fullmatch("[0-9a-f]{32}", new)
    assert kept == "a" * 64
    assert result.state["copies"]["c"]["item_id"] == new
    assert plan(result.state, data).state == result.state


def test_each_imported_place_has_an_id_that_the_library_keeps():
    """Else the library gives a new id, and each merge adds the shelf again."""
    good = "0123456789abcdef" * 2
    rows = [{"id": i, "name": i} for i in (good, good[1:], good.upper(), "s1", "a-b")]
    result = plan(models.empty_state(), {"format": 1, "rooms": rows})
    assert good in result.state["rooms"]
    assert len(result.state["rooms"]) == 5
    assert all(re.fullmatch("[0-9a-f]{32}", key) for key in result.state["rooms"])


def test_a_shelf_matches_a_name_only_in_the_same_bookcase(state):
    data = {
        "format": 1,
        "rooms": [{"id": "n1"}],
        "bookcases": [{"id": "a" * 32, "room_id": "n1", "name": "New case"}],
        "shelves": [{"id": "b" * 32, "bookcase_id": "a" * 32, "name": "Top"}],
    }
    result = plan(state, data)
    assert result.created == {"bookcases": 1, "shelves": 1}
    assert result.state["shelves"]["n3"] == state["shelves"]["n3"]


def test_an_import_on_a_later_day_changes_nothing(state):
    """A file with no times must not give each item a new time each day."""
    data = {"format": 1, "items": [{"id": "x", "title": "Night Ferry", "year": None}]}
    for row in ({"id": "n5"}, {"id": "x", "title": "Night Ferry"}):
        result = plan(state, data | {"items": [row]})
        assert result.state == state
        assert (result.created, result.updated) == ({}, {})
    given = {"id": "n5", "year": 2004, "updated_at": NOW}
    item = plan(state, data | {"items": [given]}).state["items"]["n5"]
    assert item["updated_at"] == NOW


def test_different_rows_without_an_id_are_different_records():
    rooms = [{"name": "A"}, {"name": "B"}]
    first = plan(models.empty_state(), {"format": 1, "rooms": rooms}).state
    second = plan(first, {"format": 1, "rooms": [{"name": "C"}]}).state
    assert [room["name"] for room in second["rooms"].values()] == ["A", "B", "C"]


def test_a_new_place_needs_a_name():
    data = {"format": 1, "rooms": [{"id": "a" * 32}]}
    result = plan(models.empty_state(), data)
    assert problems(result) == [("rooms", 0, "field_required", {"field": "name"})]


def test_a_new_copy_and_a_wrong_time(state):
    data = {"format": 1, "items": [{"id": "n5"}, {"title": "B", "created_at": "x"}]}
    result = plan(state, data | {"copies": [{"id": "c", "item_id": "n5"}]})
    assert result.state["copies"]["c"]["format"] == "other"
    assert problems(result) == [("items", 1, "invalid_date", {"field": "created_at"})]


def test_a_match_by_title_only_fills_empty_fields(state):
    status = {"rating": 5, "private_notes": "keep"}
    state = tr.set_status(rich(state), "n5", "alex", status, context("q")).state
    row = {
        "id": "x",
        "title": "Night Ferry",
        "notes": "Other",
        "tags": ["x"],
        "description": "D2",
        "refs": {"s": "1", "t": "2"},
        "updated_at": NOW,
    }
    rating = {"item_id": "x", "person_id": "alex", "rating": None, "private_notes": ""}
    new = rating | {"person_id": "sam", "rating": 2, "updated_at": NOW}
    data = {"format": 1, "items": [row], "statuses": [rating, new]}
    result = plan(state, data)
    assert result.problems == []
    want = state["items"]["n5"] | {"refs": {"s": "1", "t": "2"}, "updated_at": LATER}
    assert result.state["items"]["n5"] == want
    assert result.state["statuses"]["alex"] == state["statuses"]["alex"]
    assert result.state["statuses"]["sam"]["n5"]["rating"] == 2
    assert plan(result.state, data).state == result.state


@pytest.mark.parametrize(
    ("status", "times", "want"),
    [
        ({"status": "started"}, {"times": 2}, 2),
        ({"status": "started"}, {}, 0),
        ({"status": "done"}, {"times": 2}, 1),
    ],
)
def test_a_match_by_title_keeps_how_often(state, status, times, want):
    """The person set a status again before the import."""
    state = tr.add_item(state, {"title": "Dusk"}, context("d")).state
    key = [*state["items"]][-1]
    state = tr.set_status(state, key, "sam", status, context("s")).state
    row = {"item_id": "x", "person_id": "sam", "status": "done", **times}
    data = {"format": 1, "items": [{"id": "x", "title": "Dusk"}], "statuses": [row]}
    result = plan(state, data)
    old = state["statuses"]["sam"][key]
    assert result.state["statuses"]["sam"][key] == old | {"times": want}


def test_a_second_row_for_the_same_record_is_a_problem(state):
    data = {
        "format": 1,
        "items": [{"id": "n5"}, {"id": "n5", "title": "B"}],
        "statuses": [
            {"item_id": "n5", "person_id": "alex"},
            {"item_id": "n5", "person_id": "alex", "rating": 1},
            {"item_id": "n5", "person_id": "sam"},
        ],
        "people": [{"person_id": "alex"}, {"person_id": "alex", "yearly_goal": 1}],
    }
    result = plan(state, data)
    assert problems(result) == [
        ("items", 1, "import_double", {"id": "n5"}),
        ("statuses", 1, "import_double", {"id": "alex"}),
        ("people", 1, "import_double", {"id": "alex"}),
    ]
    assert result.state["items"] == state["items"]


@pytest.mark.parametrize("section", [*models.RECORD_SECTIONS, "statuses", "people"])
@pytest.mark.parametrize("bad", [None, 3, {}, "x"])
def test_a_section_that_is_no_list_is_damage(section, bad):
    with pytest.raises(MediaError) as info:
        transfer.plan_import(models.empty_state(), {"format": 1, section: bad}, None)
    assert info.value.key == "import_damaged"
    assert info.value.placeholders == {"section": section}


def test_a_backup_from_before_a_copy_was_digital_and_the_other_way():
    """A copy can change its format only after its loan changes."""
    ctx = hex_context()
    change = tr.add_item(models.empty_state(), {"title": "A"}, ctx)
    change = tr.add_copy(change.state, change.record["id"], {}, ctx)
    disc = change.record["id"]
    lent = tr.lend(change.state, disc, {"party": "P"}, ctx)
    back = tr.return_loan(lent.state, lent.record["id"], ctx).state
    digital = tr.update_copy(back, disc, {"format": "digital"}).state
    for old, new in ((lent.state, digital), (digital, lent.state)):
        result = plan(old, transfer.build_export(new))
        assert result.problems == []
        assert result.state == new


def test_a_loan_that_moves_makes_its_copy_free():
    ctx = hex_context()
    change = tr.add_item(models.empty_state(), {"title": "A"}, ctx)
    item = change.record["id"]
    first = tr.add_copy(change.state, item, {}, ctx)
    second = tr.add_copy(first.state, item, {}, ctx)
    lent = tr.lend(second.state, first.record["id"], {"party": "P"}, ctx)
    data = transfer.build_export(lent.state)
    loan = data["loans"][0]
    new = loan | {"id": "L2"}
    data["loans"] = [new, loan | {"copy_id": second.record["id"]}]
    result = plan(lent.state, data)
    assert result.problems == []
    assert plan(result.state, data).state == result.state


_ids = st.sampled_from([None, "a/1", "a/2", "b", "c", "1" * 32, "2" * 32])
_few = st.sampled_from(["T", "t", "U", "!!!"])


def _rows(**fields):
    rows = st.fixed_dictionaries({"id": _ids}, optional=fields)
    clean = rows.map(lambda r: {k: v for k, v in r.items() if v is not None})
    return st.lists(clean, max_size=4)


_files = st.fixed_dictionaries(
    {
        "format": st.just(1),
        "rooms": _rows(name=_few),
        "bookcases": _rows(name=_few, room_id=_ids, note=_few),
        "shelves": _rows(name=_few, bookcase_id=_ids),
        "items": _rows(
            title=_few,
            creators=st.lists(_few, max_size=2),
            refs=st.dictionaries(st.sampled_from("st"), st.sampled_from("12")),
            notes=_few,
            updated_at=st.just(NOW),
        ),
        "copies": _rows(
            item_id=_ids, shelf_id=_ids, format=st.sampled_from(["dvd", "digital"])
        ),
        "loans": _rows(
            item_id=_ids,
            copy_id=_ids,
            direction=st.just("out"),
            party=_few,
            returned=st.sampled_from([None, "2099-01-01"]),
        ),
        "statuses": _rows(
            item_id=_ids, person_id=st.just("a"), rating=st.integers(1, 3)
        ),
    }
)


@settings(max_examples=examples(300))
@given(st.lists(_files, min_size=2, max_size=3))
def test_an_import_mixes_no_records_and_is_the_same_2_times(files):
    """Each good row has its own record, whatever ids and titles a file has."""
    state = models.empty_state()
    for data in files:
        result = plan(state, data)
        for section in models.RECORD_SECTIONS:
            bad = sum(p.section == section for p in result.problems)
            assert set(state[section]) <= set(result.state[section])
            assert len(result.state[section]) >= len(data[section]) - bad
        again = plan(result.state, data)
        assert again.state == result.state
        assert (again.created, again.updated) == ({}, {})
        assert problems(again) == problems(result)
        state = result.state


def test_a_bookcase_matches_only_in_its_room():
    """2 rooms can each have a bookcase with the same name."""
    rooms = [{"id": "a" * 32, "name": "Den"}, {"id": "b" * 32, "name": "Attic"}]
    cases = [
        {"id": n * 32, "name": "Case", "room_id": room["id"]}
        for n, room in zip("cd", rooms, strict=True)
    ]
    old = {"format": 1, "rooms": rooms, "bookcases": cases}
    state = plan(models.empty_state(), old).state
    new = [case | {"id": n * 32} for n, case in zip("ef", cases, strict=True)]
    result = plan(state, old | {"bookcases": new})
    assert result.problems == []
    assert result.state == state


def test_a_person_has_a_status_for_each_item(state):
    rows = [
        {"item_id": item, "person_id": "sam", "rating": rating}
        for item, rating in (("n5", 2), ("n8", 4))
    ]
    result = plan(
        state, {"format": 1, "items": [{"id": "n5"}, {"id": "n8"}]} | {"statuses": rows}
    )
    assert result.problems == []
    saved = result.state["statuses"]["sam"]
    assert {item: row["rating"] for item, row in saved.items()} == {"n5": 2, "n8": 4}


def test_the_first_copy_of_a_file_takes_the_item_off_the_wishlist():
    """As the service does it. The file can also say that the item stays there."""
    state = tr.add_item(small(context()), {"title": "Dawn"}, context("a")).state
    key = next(k for k, item in state["items"].items() if item["title"] == "Dawn")
    state = tr.wish(state, key, "alex", context("w"), buy=True).state
    state = tr.remember(state, "todo", key, todo_link()).state
    copies = [{"id": name, "item_id": key, "format": "dvd"} for name in ("p", "q")]
    data = {"format": 1, "copies": copies}

    def wish_of(state):
        return state["items"][key]["wishlist"]

    result = plan(state, data)
    assert result.problems == []
    assert wish_of(result.state) is None
    assert result.state["local"]["todo"] == {}
    assert len(result.state["local"]["todo_remove"]) == 1
    assert (result.created, result.updated) == ({"copies": 2}, {"items": 1})
    row = {"id": key, "title": "Dusk"}
    result = plan(state, data | {"items": [row]})
    assert wish_of(result.state) is None
    assert result.updated == {"items": 1}
    row["wishlist"] = tr.wish(state, key, "alex", context("t")).record["wishlist"]
    result = plan(state, data | {"items": [row]})
    assert wish_of(result.state)["person_id"] == "alex"
    # A change of a copy and a second copy say nothing about the wish.
    state = plan(state, data | {"copies": copies[:1]}).state
    state = tr.wish(state, key, "alex", context("v")).state
    for copy_row in copies:
        result = plan(state, data | {"copies": [copy_row | {"note": "x"}]})
        assert wish_of(result.state) is not None


def test_a_row_can_name_a_record_that_is_not_in_the_file(state):
    (item_id, *_), (shelf_id, *_) = state["items"], state["shelves"]
    data = {
        "format": 1,
        "copies": [
            {"id": "p", "item_id": item_id, "format": "dvd", "shelf_id": shelf_id}
        ],
        "statuses": [{"person_id": "kim", "item_id": item_id, "status": "want"}],
    }
    result = plan(state, data)
    assert result.problems == []
    assert result.state["copies"]["p"]["shelf_id"] == shelf_id
    assert result.state["statuses"]["kim"][item_id]["status"] == "want"
