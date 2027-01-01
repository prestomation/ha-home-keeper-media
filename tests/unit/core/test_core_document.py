"""The reader of the stored document keeps what it does not know."""

from __future__ import annotations

import copy
import json

import pytest
from core_support import context, small
from hypothesis import given
from hypothesis import strategies as st

from custom_components.home_keeper_media.core import document, models
from custom_components.home_keeper_media.core.fields import MediaError


def refused(raw):
    before = copy.deepcopy(raw)
    with pytest.raises(MediaError) as info:
        document.load(raw)
    assert raw == before
    return info.value.key, info.value.placeholders


def test_load():
    assert document.load(None) == models.empty_state()
    state = small(context())
    assert document.load(json.loads(json.dumps(state))) == state
    assert document.load({"format": 1}) == models.empty_state()


def test_unknown_data_stays():
    state = small(context())
    state["extra"] = {"a": 1}
    state["items"]["n5"]["later_field"] = 3
    loaded = document.load(state)
    assert loaded["extra"] == {"a": 1}
    assert loaded["items"]["n5"]["later_field"] == 3


def test_newer_data_is_refused():
    state = small(context())
    assert refused(state | {"format": 2}) == (
        "document_newer",
        {"format": "2", "known": "1"},
    )
    state["items"]["n5"]["kind"] = "game"
    assert refused(state) == ("document_newer", {"format": "game", "known": "1"})


@pytest.mark.parametrize("version", [None, "1", True, 0])
def test_a_document_without_a_format_is_damaged(version):
    assert refused({"format": version}) == ("document_damaged", {"section": "format"})


def test_damage_is_refused():
    assert refused([1]) == ("document_damaged", {"section": "document"})
    for name in models.MAP_SECTIONS:
        assert refused({"format": 1, name: []}) == (
            "document_damaged",
            {"section": name},
        )
    for name in (*models.RECORD_SECTIONS, "statuses", "people"):
        bad = {"format": 1, name: {"a": 1}}
        assert refused(bad) == ("document_damaged", {"section": name})


_json = st.recursive(
    st.none() | st.booleans() | st.integers() | st.text(max_size=3),
    lambda inner: (
        st.lists(inner, max_size=3) | st.dictionaries(st.text(max_size=3), inner)
    ),
    max_leaves=6,
)


@given(st.dictionaries(st.sampled_from(["format", *models.MAP_SECTIONS, "x"]), _json))
def test_load_keeps_all_data_or_refuses(raw):
    try:
        loaded = document.load(raw)
    except MediaError:
        return
    assert all(loaded[key] == value for key, value in raw.items())
