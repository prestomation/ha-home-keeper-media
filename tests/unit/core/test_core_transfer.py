"""The export and the import."""

from __future__ import annotations

import copy
import json

import pytest
from core_support import NOW, context, small

from custom_components.home_keeper_media.core import models, rules, transfer
from custom_components.home_keeper_media.core import transitions as tr
from custom_components.home_keeper_media.core.fields import MediaError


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
    later = context("z", now="2027-01-01T00:00:00+00:00", today="2027-01-01")
    before = copy.deepcopy((state, data))
    result = transfer.plan_import(state, data, later)
    assert (state, data) == before
    assert rules.problems(result.state) == []
    return result


def problems(result):
    return [
        (p.section, p.index, p.error.key, p.error.placeholders) for p in result.problems
    ]


def test_the_export_then_the_import_gives_equal_data(state):
    data = json.loads(json.dumps(transfer.build_export(state)))
    result = plan(models.empty_state(), data)
    assert result.problems == []
    assert result.state == state
    assert result.places_changed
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
    assert (again.created, again.updated, again.places_changed) == ({}, {}, False)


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
    rows = [{"id": "x", "title": "night ferry!"}, {"id": "y", "title": "Night Ferry"}]
    data = {
        "format": 1,
        "items": rows,
        "copies": [{"id": "c", "item_id": "x"}],
    }
    result = plan(state, data)
    assert result.state["copies"]["c"]["item_id"] == "n5"
    assert result.state["items"]["n5"]["title"] == "night ferry!"
    # The second row does not go into the same item.
    assert result.state["items"]["y"]["title"] == "Night Ferry"
    assert "x" not in result.state["items"]
    other = {"id": "x", "title": "Green", "kind": "other", "other": {"label": "CD"}}
    assert "x" in plan(state, {"format": 1, "items": [other]}).state["items"]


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
        "rooms": [{"id": "r", "name": "DEN"}, {"id": "r2", "name": "Den"}],
        "bookcases": [{"id": "b", "room_id": "r", "name": "Case", "note": "Oak"}],
        "shelves": [
            {"id": "s", "bookcase_id": "b", "name": "Top"},
            {"id": "s2", "bookcase_id": "b", "name": "New"},
        ],
    }
    result = plan(state, data)
    assert set(result.state["rooms"]) == {"n1", "r2"}
    assert result.state["bookcases"]["n2"]["note"] == "Oak"
    assert set(result.state["shelves"]) == {"n3", "n4", "s2"}
    assert result.state["shelves"]["s2"]["bookcase_id"] == "n2"
    assert result.places_changed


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
    assert new["items"]["n5"] == old["items"]["n5"] | {"year": 2004}
    assert new["items"]["n8"] == old["items"]["n8"] | {
        "kinds": {
            "other": {"label": "LP"},
            "movie": vinyl.record["kinds"]["movie"] | {"runtime": 9},
        }
    }
    assert new["copies"]["n6"] == old["copies"]["n6"] | {"edition": "Box"}
    assert new["loans"]["n7"] == old["loans"]["n7"] | {"note": "Soon"}
    row = old["statuses"]["alex"]["n5"]
    assert new["statuses"]["alex"]["n5"] == row | {"times": 2}
    assert new["people"]["alex"] == old["people"]["alex"] | {"share_status": False}


def test_a_match_by_name_keeps_what_the_file_does_not_have(state):
    data = {"movie": {"cast": ["Ana"]}, "other": {"label": "Tape"}}
    state = tr.update_item(state, "n5", data, context("p")).state
    data = {
        "format": 1,
        "rooms": [{"id": "r", "name": "Den", "order": 9}],
        "items": [{"id": "x", "title": "Night Ferry", "movie": {"runtime": 90}}],
    }
    new = plan(state, data).state
    assert new["rooms"]["n1"]["order"] == 0
    kinds = new["items"]["n5"]["kinds"]
    assert kinds["other"] == {"label": "Tape"}
    assert kinds["movie"]["runtime"] == 90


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
    assert list(result.state["rooms"]) == ["z1"]
    assert result.state["items"]["z2"]["kind"] == "movie"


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
    assert list(result.state["items"]) == ["z1", "a" * 64]
    assert result.state["copies"]["c"]["item_id"] == "z1"
