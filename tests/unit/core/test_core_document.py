"""The reader of the stored document keeps what it does not know."""

from __future__ import annotations

import copy
import json

import pytest
from core_support import NOW, context, small
from hypothesis import given
from hypothesis import strategies as st

from custom_components.home_keeper_media.core import document, models
from custom_components.home_keeper_media.core import transitions as tr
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


@pytest.mark.parametrize("more", [{}, {"text": "Night Ferry"}])
def test_a_link_to_a_new_to_do_item(more):
    """A link of an earlier version has no text."""
    link = {"entity_id": "todo.alex", "uid": None, "bought": False, "is_late": True}
    state = small(context()) | {"local": {"todo": {"n5": link | more}}}
    assert document.load(json.loads(json.dumps(state))) == state


def test_newer_data_is_refused():
    state = small(context())
    assert refused(state | {"format": 2}) == (
        "document_newer",
        {"format": "2", "known": "1"},
    )
    state["items"]["n5"]["kind"] = "game"
    assert refused(state) == (
        "document_unknown_kind",
        {"kind": "game", "kinds": "movie, other"},
    )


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
    assert keeps(loaded, raw)


def keeps(new, old):
    """Whether each value of *old* is in *new*."""
    if isinstance(old, dict):
        return all(key in new and keeps(new[key], row) for key, row in old.items())
    return new == old


def lent():
    """A document with a record in each section."""
    ctx = context()
    state = tr.lend(small(ctx), "n6", {"party": "P"}, ctx).state
    state = tr.update_item(state, "n5", {"movie": {"runtime": 9}}, ctx).state
    state = tr.set_status(state, "n5", "alex", {"rating": 3}, ctx).state
    state = tr.set_person(state, "alex", {"yearly_goal": 5}).state
    return tr.wish(state, "n5", "alex", ctx).state


def record_of(state, path):
    for name in path.split("/"):
        state = state[name]
    return state


RECORDS = {
    "rooms/n1": "name",
    "bookcases/n2": "room_id",
    "shelves/n3": "name",
    "items/n5": "title",
    "items/n5/kinds/movie": "directors",
    "copies/n6": "item_id",
    "loans/n7": "started",
    "statuses/alex/n5": "times",
    "people/alex": "share_status",
}


@pytest.mark.parametrize("path", RECORDS)
def test_a_missing_field_gets_its_default(path):
    """A later version can add a field with no new format."""
    state = json.loads(json.dumps(lent()))
    record = record_of(state, path)
    gone = {"rooms": "area_id", "items": "refs", "shelves": "order", "people": None}
    name = gone.get(path.split("/", 1)[0], "note")
    name = {"items/n5/kinds/movie": "cast", "statuses/alex/n5": "private_notes"}.get(
        path, name
    )
    want = copy.deepcopy(state)
    if path == "people/alex":
        name = "wishlist_todo"
    del record[name]
    record_of(want, path)[name] = {"order": 0, "refs": {}, "cast": []}.get(
        name, None if name in ("area_id", "wishlist_todo") else ""
    )
    assert document.load(state) == want


@pytest.mark.parametrize(("path", "name"), RECORDS.items())
def test_a_field_with_a_wrong_type_is_damage(path, name):
    for bad in (None, 3.5, {}, "x", True):
        state = json.loads(json.dumps(lent()))
        record = record_of(state, path)
        if type(bad) is type(record[name]):
            continue
        record[name] = bad
        assert refused(state)[0] == "document_damaged"


@pytest.mark.parametrize(
    ("path", "name", "bad", "section"),
    [
        ("items/n5", "year", "2004", "items.year"),
        ("items/n5", "year", True, "items.year"),
        ("items/n5", "wishlist", "x", "items.wishlist"),
        ("items/n5", "kinds", None, "items.kinds"),
        ("items/n5", "wishlist", {"x": 1}, "items.wishlist"),
        ("items/n5", "wishlist", {"person_id": 3}, "items.wishlist.person_id"),
        ("items/n5", "photos", [{"id": "a"}], "items.photos"),
        ("items/n5", "photos", ["a.jpg"], "items.photos"),
        ("items/n5/kinds/movie", "runtime", "9", "items.movie.runtime"),
        ("copies/n6", "price", "9", "copies.price"),
        ("copies/n6", "shelf_id", 3, "copies.shelf_id"),
        ("loans/n7", "due", 3, "loans.due"),
        ("statuses/alex/n5", "rating", "3", "statuses.rating"),
        ("people/alex", "yearly_goal", "3", "people.yearly_goal"),
    ],
)
def test_the_error_names_the_wrong_field(path, name, bad, section):
    state = json.loads(json.dumps(lent()))
    record_of(state, path)[name] = bad
    assert refused(state) == ("document_damaged", {"section": section})


def test_a_number_field_can_be_a_float_only_for_money():
    state = json.loads(json.dumps(lent()))
    state["copies"]["n6"]["price"] = 2.5
    assert document.load(state) == state


def test_more_damage_is_refused():
    state = lent()
    assert refused(state | {"shelf_owner": 3})[1] == {"section": "shelf_owner"}
    assert refused(state | {"local": {"tasks": 3}})[1] == {"section": "local"}
    bad = state | {"statuses": {"alex": {"n5": 3}}}
    assert refused(bad)[1] == {"section": "statuses"}
    bad = state | {"shelves": {}}
    assert refused(bad)[1] == {"section": "copies n6: no shelf"}


def test_an_older_format_gets_the_new_number(monkeypatch):
    monkeypatch.setattr(document, "FORMAT", 2)
    assert document.load({"format": 1})["format"] == 2


@pytest.mark.parametrize("gone", [("poster", "read"), ("poster",), ("read",)])
def test_a_document_of_a_beta(gone):
    """0.1.0b2 had no poster and no reading, and 0.1.0b4 had no poster."""
    state = small(context())
    want = copy.deepcopy(state)
    for item in state["items"].values():
        for name in gone:
            del item[name]
    assert document.load(state) == want


def test_a_document_keeps_its_photos():
    state = small(context())
    item = state["items"]["n5"]
    photo = models.blank_photo() | {"id": "p", "file": "p.jpg", "side": "back"}
    item["photos"] = [photo]
    item["read"] = models.blank_read(NOW) | {"by": "ai", "name": "Fake"}
    loaded = document.load(state)["items"]["n5"]
    assert (loaded["photos"], loaded["read"]) == ([photo], item["read"])


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("read", "phone"),
        ("read", {"by": "ai"}),
        ("read", models.blank_read(NOW) | {"by_hand": "title"}),
        ("photos", [{"id": "p", "file": "p.jpg"}]),
        ("photos", [models.blank_photo() | {"text": None}]),
    ],
)
def test_damage_in_a_photo_or_a_reading(field, value):
    state = small(context())
    state["items"]["n5"][field] = value
    with pytest.raises(MediaError, match="document_damaged"):
        document.load(state)
