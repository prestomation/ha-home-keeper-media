"""The places that the library and this integration share."""

from __future__ import annotations

import pytest
from core_support import context, small

from custom_components.home_keeper_media.core import models, places, rules
from custom_components.home_keeper_media.core import transitions as tr
from custom_components.home_keeper_media.core.places import Library


def library(**sections):
    return {name: sections.get(name, {}) for name in models.PLACE_SECTIONS}


def room(key, name, order=0):
    return {"id": key, "name": name, "area_id": None, "order": order}


@pytest.mark.parametrize(
    ("status", "entry", "own", "shared"),
    [
        ("absent", None, "own", "release"),
        ("too_old", "a", "own", "release"),
        ("loading", "a", "own", "wait"),
        ("ready", "a", "merge", "mirror"),
        ("ready", "b", "merge", "merge"),
    ],
)
def test_next_step(status, entry, own, shared):
    state = models.empty_state()
    assert places.next_step(state, Library(status, entry)) == own
    state |= {"shelf_owner": "a"}
    assert places.next_step(state, Library(status, entry)) == shared


def test_merge_into_an_empty_library():
    state = small(context())
    plan = places.plan_merge(state, library())
    assert not plan.complete
    assert plan.missing["rooms"] == [{"id": "n1", "name": "Den", "area_id": None}]
    assert plan.missing["bookcases"] == [
        {"id": "n2", "room_id": "n1", "name": "Case", "note": ""}
    ]
    assert [row["id"] for row in plan.missing["shelves"]] == ["n3", "n4"]
    with pytest.raises(LookupError, match="n1"):
        places.adopt(state, library(), "lib", plan)


def test_merge_by_name_moves_the_copies():
    state = small(context())
    lib = library(
        rooms={"R": room("R", "den")},
        bookcases={"B": {"room_id": "R", "name": "CASE", "note": "Oak", "order": 2}},
        shelves={
            "S": {"bookcase_id": "B", "name": "top", "order": 0, "copies": 9},
            "T": {"bookcase_id": "B", "name": "Low", "order": 1},
        },
    )
    plan = places.plan_merge(state, lib)
    assert plan.complete
    assert plan.ids == {
        "rooms": {"n1": "R"},
        "bookcases": {"n2": "B"},
        "shelves": {"n3": "S", "n4": "T"},
    }
    change = places.adopt(state, lib, "lib", plan)
    assert change.state["shelf_owner"] == "lib"
    assert change.state["copies"]["n6"]["shelf_id"] == "S"
    assert change.state["shelves"]["S"] == {
        "id": "S",
        "bookcase_id": "B",
        "name": "top",
        "order": 0,
    }
    assert set(change.state["shelves"]) == {"S", "T"}
    assert rules.problems(change.state) == []
    assert change.events[0].data == {"id": "R"}
    names = [event.name for event in change.events]
    assert names.count("shelf_added") == names.count("shelf_removed") == 2
    assert "copy_moved" not in names
    assert change.events[-1].name == "places_owner_changed"
    assert change.events[-1].data == {"shared": True}


def test_a_name_counts_only_below_the_same_parent():
    state = small(context())
    lib = library(
        rooms={"Q": room("Q", "Attic")},
        bookcases={"B": {"room_id": "Q", "name": "Case", "note": "", "order": 0}},
    )
    plan = places.plan_merge(state, lib)
    assert [row["id"] for row in plan.missing["bookcases"]] == ["n2"]


def test_places_with_the_same_name_stay_apart():
    ctx = context()
    state = models.empty_state()
    for name in ("Den", "Den", "x" * 100, "X" * 100):
        state = tr.add_place(state, "rooms", {"name": name}, ctx).state
    plan = places.plan_merge(state, library(rooms={"R": room("R", "den")}))
    assert plan.ids["rooms"]["n1"] == "R"
    assert [row["name"] for row in plan.missing["rooms"]] == [
        "Den (2)",
        "x" * 100,
        "X" * 96 + " (2)",
    ]


def test_an_id_wins_over_a_name():
    ctx = context()
    state = models.empty_state()
    for name in ("Den", "Attic"):
        state = tr.add_place(state, "rooms", {"name": name}, ctx).state
    plan = places.plan_merge(state, library(rooms={"n2": room("n2", "Den")}))
    assert plan.ids["rooms"] == {"n1": "n1", "n2": "n2"}
    assert [row["name"] for row in plan.missing["rooms"]] == ["Den (2)"]


def test_a_library_that_lost_its_places():
    state, rooms = small(context()), {"a": room("a", "Den")}
    state = state | {"shelf_owner": "e"}
    assert places.is_lost(state, library(), "e", False) is True
    assert places.is_lost(state, library(), "e", True) is False
    assert places.is_lost(state, library(), "other", False) is False
    assert places.is_lost(state, library(rooms=rooms), "e", False) is False
    empty = models.empty_state() | {"shelf_owner": "e"}
    assert places.is_lost(empty, library(), "e", False) is False


def test_mirror_and_release():
    state = small(context()) | {"shelf_owner": "lib"}
    lib = {name: dict(state[name]) for name in models.PLACE_SECTIONS}
    assert places.mirror(state, lib).events == ()
    lib["rooms"]["n1"] = lib["rooms"]["n1"] | {"name": "Living room"}
    del lib["shelves"]["n3"]
    change = places.mirror(state, lib)
    assert [event.name for event in change.events] == [
        "room_updated",
        "copy_moved",
        "shelf_removed",
    ]
    assert change.events[0].data == {"id": "n1", "changed": ["name"]}
    assert change.state["shelf_owner"] == "lib"
    assert change.state["copies"]["n6"]["shelf_id"] is None
    own = places.release(change.state).state
    assert own == change.state | {"shelf_owner": None}
    released = places.release(change.state)
    assert [(e.name, e.data) for e in released.events] == [
        ("places_owner_changed", {"shared": False})
    ]
    assert places.release(own).events == ()
    assert places.places_of(own)["rooms"]["n1"]["name"] == "Living room"


def test_merge_takes_the_places_in_their_order():
    ctx = context()
    state = models.empty_state()
    for name, order in (("Den", 5), ("DEN", 1), ("Hall", 9)):
        data = {"name": name, "order": order}
        state = tr.add_place(state, "rooms", data, ctx).state
    lib = library(rooms={"n3": room("n3", "Hall"), "R": room("R", "den")})
    plan = places.plan_merge(state, lib)
    # The room with the lower order gets the room of the library.
    assert plan.ids["rooms"] == {"n1": "n1", "n2": "R", "n3": "n3"}
    assert [row["name"] for row in plan.missing["rooms"]] == ["Den (2)"]


def test_a_known_place_does_not_stop_the_merge():
    ctx = context()
    state = models.empty_state()
    for name in ("Den", "Attic"):
        state = tr.add_place(state, "rooms", {"name": name}, ctx).state
    plan = places.plan_merge(state, library(rooms={"n1": room("n1", "Den")}))
    assert [row["name"] for row in plan.missing["rooms"]] == ["Attic"]


def test_clean_fills_a_missing_field():
    out = places.clean(library(bookcases={"B": {"room_id": "R", "name": "A"}}))
    assert out["bookcases"]["B"] == {
        "id": "B",
        "room_id": "R",
        "name": "A",
        "note": "",
        "order": 0,
    }


def test_names_with_only_signs_are_different_names():
    ctx = context()
    state = models.empty_state()
    for name in ("\N{CLAPPER BOARD}", "!!!"):
        state = tr.add_place(state, "rooms", {"name": name}, ctx).state
    lib = library(
        rooms={"R": room("R", "\N{BOOKS}"), "S": room("S", "!!!")},
    )
    plan = places.plan_merge(state, lib)
    assert plan.ids["rooms"] == {"n1": "n1", "n2": "S"}
    # The library would join it with "R", so it gets a number.
    assert [r["name"] for r in plan.missing["rooms"]] == ["\N{CLAPPER BOARD} (2)"]


def test_the_copy_keeps_a_field_of_a_newer_version():
    state = small(context()) | {"shelf_owner": "lib"}
    lib = {name: dict(state[name]) for name in models.PLACE_SECTIONS}
    new = state["shelves"]["n3"] | {"later": 1}
    state["shelves"] = state["shelves"] | {"n3": new}
    assert places.mirror(state, lib).state == state
    assert places.release(state).state["shelves"]["n3"] == new
