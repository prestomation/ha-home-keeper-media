"""A scanned item in the library: to add it, and to use a new reading of it."""

from __future__ import annotations

import pytest
from core_support import NOW, check_events, context, small

from custom_components.home_keeper_media.core import content, models, rules, scan
from custom_components.home_keeper_media.core import transitions as tr
from custom_components.home_keeper_media.core.fields import MediaError
from custom_components.home_keeper_media.core.lookup import Content, Ref, recognized

LATER = "2026-12-01T00:00:00+00:00"
HEAT = {
    "title": "Heat",
    "kind": "movie",
    "label": "",
    "creator": "Michael Mann",
    "year": 1995,
    "barcode": "4006381333931",
    "format": "bluray",
    "edition": "Box",
}


@pytest.fixture
def ctx():
    return context()


@pytest.fixture
def state(ctx):
    return small(ctx)


def reading(by="ai", **more):
    return models.blank_read(LATER) | {"by": by} | more


def names(change):
    check_events(change)
    return [event.name for event in change.events]


def scanned(state, ctx, shelf="n3", fields=HEAT, **more):
    photos = [tr.new_photo("a.jpg", ctx, seen="HEAT")]
    found = recognized(fields)
    data = {"photos": photos, "read": reading(**more), "shelf_id": shelf, "ctx": ctx}
    return scan.add_scanned(state, found, **data)


def use(state, item_id, values, photos=(), **more):
    return scan.use_reading(
        state,
        item_id,
        values,
        photos=list(photos),
        read=reading(**more),
        ctx=context("z", now=LATER),
    )


# ── Add ──────────────────────────────────────────────────────────────────────


def test_add_a_scanned_item(state, ctx):
    change = scanned(state, ctx)
    item = change.record
    assert change.state["items"][item["id"]] == item
    assert item["photos"] == [
        {"id": "n7", "file": "a.jpg", "side": "cover", "text": "HEAT", "added_at": NOW}
    ]
    assert item["read"] == reading()
    assert rules.scan_values(item) == {
        name: HEAT[name] for name in ("title", "kind", "label", "creator", "year")
    } | {"barcode": HEAT["barcode"]}
    (copy,) = rules.copies_by_item(change.state)[item["id"]]
    assert (copy["shelf_id"], copy["format"], copy["edition"]) == (
        "n3",
        "bluray",
        "Box",
    )
    assert names(change) == ["item_added", "copy_added"]
    assert rules.problems(change.state) == []
    assert scan.photo_files(change.state) == {"a.jpg"}
    assert scan.photo_files(state) == set()


def test_a_shelf_that_is_gone(state, ctx):
    for shelf in ("no", None):
        change = scanned(state, ctx, shelf)
        (copy,) = rules.copies_by_item(change.state)[change.record["id"]]
        assert copy["shelf_id"] is None


def test_a_digital_copy_has_no_cover(state, ctx):
    change = scanned(state, ctx, fields=HEAT | {"format": "digital"})
    (copy,) = rules.copies_by_item(change.state)[change.record["id"]]
    assert (copy["format"], copy["shelf_id"]) == ("dvd", "n3")


# ── Compare ──────────────────────────────────────────────────────────────────


def test_the_values_of_a_reading(state, ctx):
    item = scanned(state, ctx).record
    values = {name: HEAT[name] for name in ("title", "creator", "year", "barcode")}
    assert scan.reading_values(item, HEAT) == values | {"kind": "movie"}
    # The same person in other letters, or 1 of more people, is no difference.
    item["kinds"]["movie"]["directors"] = ["Ann Lee", "michael MANN"]
    assert scan.reading_values(item, HEAT)["creator"] == "Ann Lee, michael MANN"
    other = HEAT | {"creator": "Rin Oda"}
    assert scan.reading_values(item, other)["creator"] == "Rin Oda"


@pytest.mark.parametrize(
    ("fields", "kind", "label"),
    [
        ({"kind": "movie"}, "movie", None),
        ({"kind": "other", "label": "Vinyl"}, "other", "Vinyl"),
        # An item of the kind "other" needs a label.
        ({"kind": "other", "label": ""}, None, None),
        ({"kind": "other"}, None, None),
        # A kind of a later version, and no kind.
        ({"kind": "book", "label": "Book"}, None, None),
        ({}, None, None),
    ],
)
def test_the_kind_of_a_reading(state, fields, kind, label):
    values = scan.reading_values(state["items"]["n5"], {"title": "A"} | fields)
    assert (values.get("kind"), values.get("label")) == (kind, label)


def test_the_label_of_an_other_item(state, ctx):
    item = tr.add_item(
        state, {"title": "A", "kind": "other", "other": {"label": "Vinyl"}}, ctx
    ).record
    values = scan.reading_values(item, {"title": "A", "label": "CD"})
    assert values["label"] == "CD"
    assert scan.reading_values(item, {"title": "A"})["label"] == ""


def test_a_long_label_loses_its_end(state):
    fields = {"title": "A", "kind": "other", "label": "x" * 99 + " y" * 60}
    values = scan.reading_values(state["items"]["n5"], fields)
    assert values["label"] == "x" * 99
    assert recognized(fields).label == "x" * 99
    after = use(state, "n5", {"kind": "other", "label": values["label"]}).record
    assert rules.label_of(after) == "x" * 99


# ── Use ──────────────────────────────────────────────────────────────────────


def test_use_some_fields(state, ctx):
    first = scanned(state, ctx, fields={"title": "Heet"}, by="phone")
    item = first.record
    change = use(first.state, item["id"], {"title": "Heat", "creator": "Michael Mann"})
    after = change.state["items"][item["id"]]
    assert change.record == after
    assert (after["title"], after["year"]) == ("Heat", None)
    assert after["kinds"]["movie"]["directors"] == ["Michael Mann"]
    assert after["read"] == reading()
    assert (after["photos"], after["updated_at"]) == (item["photos"], LATER)
    assert names(change) == ["item_updated"]
    assert change.events[0].data["changed"] == ["title", "kinds"]
    for section in ("copies", "loans", "statuses"):
        assert change.state[section] == first.state[section]


def test_a_new_kind_with_its_label_and_its_creator(state, ctx):
    first = scanned(state, ctx)
    item = first.record
    values = {"kind": "other", "label": "Vinyl", "creator": "The Lanterns"}
    after = use(first.state, item["id"], values).record
    assert (after["kind"], after["creators"]) == ("other", ["The Lanterns"])
    assert after["kinds"]["other"] == {"label": "Vinyl"}
    assert after["kinds"]["movie"] == item["kinds"]["movie"]


def test_a_new_kind_takes_the_creators_along(state, ctx):
    """The reading has the same creator, so the proposal does not name that field."""
    first = scanned(state, ctx)
    item_id = first.record["id"]
    two = {"movie": {"directors": ["Michael Mann", "Ann Lee"]}}
    both = tr.update_item(first.state, item_id, two, ctx)
    other = use(both.state, item_id, {"kind": "other", "label": "Vinyl"})
    assert rules.creators_of(other.record) == ["Michael Mann", "Ann Lee"]
    assert other.record["creators"] == ["Michael Mann", "Ann Lee"]
    new = tr.update_item(other.state, item_id, {"creators": ["Rin Oda"]}, ctx)
    back = use(new.state, item_id, {"kind": "movie"}).record
    assert back["kinds"]["movie"]["directors"] == ["Rin Oda"]
    # An item with no general creators keeps the directors that it had.
    bare = tr.update_item(other.state, item_id, {"creators": []}, ctx)
    back = use(bare.state, item_id, {"kind": "movie"}).record
    assert rules.creators_of(back) == ["Michael Mann", "Ann Lee"]
    # With the same kind, the creators stay as they are.
    same = use(both.state, item_id, {"year": 1996}).record
    assert rules.creators_of(same) == ["Michael Mann", "Ann Lee"]


def test_a_typed_field_keeps_its_mark(state, ctx):
    first = scanned(state, ctx)
    item_id = first.record["id"]
    typed = tr.update_item(
        first.state, item_id, {"title": "Mine", "year": 1990, "notes": "x"}, ctx
    )
    assert typed.record["read"]["by_hand"] == ["title", "year"]
    later = tr.update_item(typed.state, item_id, {"barcode": ""}, ctx)
    assert later.record["read"]["by_hand"] == ["barcode", "title", "year"]
    # Only the accepted field is now from the reading.
    after = use(later.state, item_id, {"title": "Heat"}, name="New").record
    assert after["read"] == reading(name="New", by_hand=["barcode", "year"])
    # A title that the user typed in the proposal keeps its mark.
    after = use(later.state, item_id, {"title": "Heat"}, by_hand=["title"]).record
    assert after["read"]["by_hand"] == ["barcode", "title", "year"]


def test_an_item_with_no_reading_gets_no_mark(state, ctx):
    change = tr.update_item(state, "n5", {"title": "Mine"}, ctx)
    assert change.record["read"] is None
    after = use(change.state, "n5", {"title": "Heat"}).record
    assert after["read"] == reading()


def test_keep_the_old_values(state, ctx):
    first = scanned(state, ctx, by="phone")
    change = use(first.state, first.record["id"], {}, first.record["photos"])
    assert change.record == first.record
    assert change.state["items"] == first.state["items"]
    assert change.events == ()
    # The same value again is no change either.
    change = use(first.state, first.record["id"], {"title": "Heat"})
    assert (change.record, change.events) == (first.record, ())


def test_a_new_photo_replaces_the_photos(state, ctx):
    first = scanned(state, ctx)
    photos = [*first.record["photos"], tr.new_photo("b.jpg", ctx, side="back")]
    change = use(first.state, first.record["id"], {}, photos)
    assert change.record["photos"] == photos
    assert names(change) == ["item_updated"]
    assert change.events[0].data["changed"] == ["photos"]


def test_a_reading_that_is_not_correct(state):
    with pytest.raises(MediaError, match="item_not_found"):
        use(state, "no", {"title": "A"})
    with pytest.raises(MediaError, match="field_required"):
        use(state, "n5", {"title": ""})


# ── Delete ───────────────────────────────────────────────────────────────────


def test_delete_all_photos(state, ctx):
    first = scanned(state, ctx)
    second = scanned(first.state, ctx)
    change = scan.delete_photos(second.state)
    assert change.record == {"items": 2}
    assert names(change) == ["scan_photos_removed"]
    assert change.events[0].data == {"items": 2}
    assert scan.photo_files(change.state) == set()
    assert change.state["items"]["n5"] is second.state["items"]["n5"]
    item_id = first.record["id"]
    assert change.state["items"][item_id] == first.record | {"photos": []}
    again = scan.delete_photos(change.state)
    assert (again.record, again.events) == ({"items": 0}, ())


def test_the_names_in_the_document():
    assert (scan.LOCAL, scan.QUEUE, scan.SETTINGS) == ("scan", "queue", "settings")


def test_a_new_kind_does_not_take_the_names_of_a_lookup_along():
    """They go away with the link. The names that the user typed come along."""
    values = {"title": "Heat", "movie": {"directors": ["Mann"]}}
    found = content.Reading(Ref("tmdb", "7"), Content(values), "en")
    kind = {"kind": "other", "label": "VHS"}
    empty = models.empty_state()
    linked = content.add_item(empty, {}, found, context()).state
    assert use(linked, "n1", kind).record["creators"] == []
    general = tr.update_item(linked, "n1", {"creators": ["Ada"]}, context()).state
    assert use(general, "n1", kind).record["creators"] == ["Ada"]
    same = {"kind": "movie", "year": 1995}
    assert use(general, "n1", same).record["kinds"]["movie"]["directors"] == ["Mann"]
    data = {"movie": {"directors": ["Mine"]}}
    typed = tr.update_item(linked, "n1", data, context()).state
    assert use(typed, "n1", kind).record["creators"] == ["Mine"]
