"""The recognized item of a scan."""

from __future__ import annotations

import pytest
from core_support import context, small
from hypothesis import given
from hypothesis import strategies as st

from custom_components.home_keeper_media.core import rules
from custom_components.home_keeper_media.core import transitions as tr
from custom_components.home_keeper_media.core.fields import MediaError
from custom_components.home_keeper_media.core.lookup import RecognizedItem, recognized


def test_recognized():
    raw = {
        "title": " Night Ferry ",
        "kind": "movie",
        "label": "Vinyl",
        "creator": "Mira",
        "year": 2004,
        "format": "bluray",
        "edition": "Steelbook",
        "barcode": "4006381333931",
        "certainty": 0.5,
    }
    assert recognized(raw) == RecognizedItem(
        "Night Ferry",
        "movie",
        "",
        "Mira",
        2004,
        "bluray",
        "Steelbook",
        "4006381333931",
        0.5,
    )


def test_a_wrong_value_is_left_out():
    raw = {
        "title": "A",
        "kind": 3,
        "label": 3,
        "creator": 3,
        "year": "x",
        "format": "tape",
        "edition": 3,
        "barcode": "123",
        "certainty": "high",
    }
    assert recognized(raw) == RecognizedItem("A")
    assert recognized({"title": "A"}) == RecognizedItem("A")
    for value, want in ((7, 1.0), (-1, 0.0), (True, 0.0), (float("nan"), 0.0)):
        assert recognized({"title": "A", "certainty": value}).certainty == want
    with pytest.raises(MediaError) as info:
        recognized({})
    assert (info.value.key, info.value.placeholders["field"]) == (
        "field_required",
        "title",
    )


def test_an_unknown_kind_becomes_the_label():
    item = recognized({"title": "A", "kind": "Board game"})
    assert (item.kind, item.label) == ("other", "Board game")
    item = recognized({"title": "A", "kind": "music", "label": "Vinyl"})
    assert (item.kind, item.label) == ("other", "Vinyl")


def test_a_scan_goes_to_the_shelf():
    ctx = context()
    state = small(ctx)
    movie = recognized({"title": "Kite", "creator": "Yuki", "format": "bluray"})
    added = tr.add_item(state, movie.item_data(), ctx)
    assert rules.creators_of(added.record) == ["Yuki"]
    copy = tr.add_copy(added.state, added.record["id"], movie.copy_data("n3"), ctx)
    assert (copy.record["shelf_id"], copy.record["format"]) == ("n3", "bluray")
    assert movie.copy_data() == {"edition": "", "shelf_id": None, "format": "bluray"}
    assert "format" not in recognized({"title": "A"}).copy_data()
    vinyl = recognized({"title": "Kind", "kind": "Vinyl", "creator": "Ana"})
    added = tr.add_item(state, vinyl.item_data(), ctx)
    assert rules.label_of(added.record) == "Vinyl"
    assert rules.creators_of(added.record) == ["Ana"]
    assert recognized({"title": "A"}).item_data()["movie"] == {"directors": []}


_value = st.none() | st.booleans() | st.integers() | st.floats() | st.text(max_size=20)


@given(
    st.fixed_dictionaries(
        {"title": st.text(min_size=1).filter(lambda s: bool(s.strip()))},
        optional=dict.fromkeys(
            ("kind", "label", "creator", "year", "format", "edition", "barcode"),
            _value,
        )
        | {"certainty": _value},
    )
)
def test_each_recognized_item_can_be_added(raw):
    ctx = context()
    item = recognized(raw)
    added = tr.add_item(small(ctx), item.item_data(), ctx)
    data = item.copy_data()
    state = tr.add_copy(added.state, added.record["id"], data, ctx).state
    assert rules.problems(state) == []
    assert 0 <= item.certainty <= 1


def test_a_text_that_is_too_long_is_left_out():
    limits = {"kind": 100, "label": 100, "creator": 200, "edition": 200}
    raw = {"title": "A"} | {name: "x" * size for name, size in limits.items()}
    item = recognized(raw)
    assert (item.kind, item.label) == ("other", "x" * 100)
    assert (len(item.creator), len(item.edition)) == (200, 200)
    raw = {"title": "A"} | {name: "x" * (size + 1) for name, size in limits.items()}
    assert recognized(raw) == RecognizedItem("A")
