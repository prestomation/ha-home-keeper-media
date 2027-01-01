"""The merge of the places against the real import code of Home Keeper Library.

``LIBRARY_SRC`` is the path of a checkout of ``ha-home-keeper-library``. CI runs this
test for the newest ``main`` and for the newest release. The model test in
``tests/unit/core`` has a fake library with the same rules, and this test shows that
the fake is right.
"""

from __future__ import annotations

import importlib
import os
import sys
import types
import uuid
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from custom_components.home_keeper_media.core import models, places, rules, transfer
from custom_components.home_keeper_media.core import transitions as tr

SRC = os.environ.get("LIBRARY_SRC")
if not SRC:
    pytest.skip("LIBRARY_SRC is not set", allow_module_level=True)

DOMAIN = "home_keeper_library"
NOW = "2026-10-04T10:00:00+00:00"
NAMES = st.sampled_from(["A", "A", "a", "B", "!!!", "???", "2", "x" * 100])


def _library(module: str) -> types.ModuleType:
    """A pure module of the library, with no start of Home Assistant."""
    package = f"custom_components.{DOMAIN}"
    if package not in sys.modules:
        stub = types.ModuleType(package)
        stub.__path__ = [str(Path(SRC) / "custom_components" / DOMAIN)]
        sys.modules[package] = stub
    return importlib.import_module(f"{package}.{module}")


def _import(state, sections):
    plan = _library("import_export").plan_import(
        state,
        {"format": 1, **sections},
        persons={},
        areas={},
        todo_entities={},
        now=NOW,
    )
    assert not [p for p in plan.problems if p.level == "error"], plan.problems
    return plan.state


def _places(shelf_names, other_names, new_id=lambda: uuid.uuid4().hex):
    """Own places: 1 room, 1 bookcase for each list, and a copy on each shelf."""
    ctx = tr.Context(NOW, NOW[:10], new_id)
    state = tr.add_item(models.empty_state(), {"title": "Film"}, ctx)
    item, state = state.record["id"], state.state
    room = tr.add_place(state, "rooms", {"name": "A"}, ctx)
    state = room.state
    for names in (shelf_names, other_names):
        data = {"name": "A", "room_id": room.record["id"]}
        case = tr.add_place(state, "bookcases", data, ctx)
        state = case.state
        for name in names:
            data = {"name": name, "bookcase_id": case.record["id"]}
            shelf = tr.add_place(state, "shelves", data, ctx)
            data = {"shelf_id": shelf.record["id"]}
            state = tr.add_copy(shelf.state, item, data, ctx).state
    return state


@settings(max_examples=300, deadline=None)
@given(
    st.lists(NAMES, max_size=4),
    st.lists(NAMES, max_size=3),
    st.lists(NAMES, max_size=3),
    st.booleans(),
)
def test_each_shelf_gets_its_own_shelf_in_the_library(
    first, second, in_library, from_a_file
):
    state = _places(first, second)
    if from_a_file:
        # A file from another program can have ids that the library does not keep.
        other = _places(first, second, lambda: str(uuid.uuid4()))
        data = transfer.build_export(other)
        ctx = tr.Context(NOW, NOW[:10], lambda: uuid.uuid4().hex)
        plan = transfer.plan_import(models.empty_state(), data, ctx)
        assert plan.problems == []
        state = plan.state
    library = _library("models").empty_state()
    source = _places(in_library, [])
    library = _import(
        library, {name: list(source[name].values()) for name in models.PLACE_SECTIONS}
    )
    known = set(library["shelves"])
    plan = places.plan_merge(state, library)
    if not plan.complete:
        library = _import(library, plan.missing)
        plan = places.plan_merge(state, library)
    assert plan.complete
    targets = set(plan.ids["shelves"].values())
    assert len(targets) == len(state["shelves"])
    assert set(library["shelves"]) == known | targets
    merged = places.adopt(state, library, "entry", plan).state
    assert rules.problems(merged) == []
    assert all(copy["shelf_id"] for copy in merged["copies"].values())
    assert places.mirror(merged, library).events == ()
