"""Each service: its fields, its reply and its errors."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from conftest import add_person, settle
from ha_harness import async_capture_events
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from homeassistant.helpers import entity_registry as er

from custom_components.home_keeper_media import services
from custom_components.home_keeper_media.api_surface import EVENTS, SERVICES
from custom_components.home_keeper_media.const import DOMAIN
from custom_components.home_keeper_media.core import models
from custom_components.home_keeper_media.scan_kit import extract, photos, readers

COMPONENT = Path(services.__file__).parent
NAMES = {spec.name for spec in SERVICES}


def refused(caught) -> tuple[str, dict[str, str]]:
    return caught.value.translation_key, caught.value.translation_placeholders


def test_the_tables_have_the_same_services() -> None:
    assert set(services.FIELDS) == set(services.HANDLERS) == NAMES


def test_services_yaml_has_the_fields_of_the_schemas() -> None:
    text = yaml.safe_load((COMPONENT / "services.yaml").read_text(encoding="utf-8"))
    assert set(text) == NAMES
    for name, fields in services.FIELDS.items():
        shown = (text[name] or {}).get("fields") or {}
        assert set(shown) == {str(key) for key in fields}, name
        for key in fields:
            if type(key).__name__ == "Required":
                assert shown[str(key)].get("required") is True, f"{name}.{key}"


def test_the_choices_in_services_yaml_are_those_of_the_core() -> None:
    text = yaml.safe_load((COMPONENT / "services.yaml").read_text(encoding="utf-8"))

    def options(service: str, field: str) -> list[str]:
        return text[service]["fields"][field]["selector"]["select"]["options"]

    assert options("add_item", "kind") == list(models.KINDS)
    assert options("add_copy", "format") == list(models.FORMATS)
    assert options("add_copy", "condition") == list(models.CONDITIONS)
    assert options("set_status", "status") == list(models.STATUSES)
    assert options("list_loans", "direction") == list(models.DIRECTIONS)
    for service in ("add_scan", "add_scan_photo"):
        assert options(service, "side") == list(models.SIDES)
    assert set(photos.SIZES) == set(models.SIDES) == set(extract.SIDES)
    assert set(options("set_scan_settings", "scan_with")) == set(readers.SETTINGS)


async def test_places(hass, media, home, call) -> None:
    reply = await call("list_places")
    (room,) = reply["rooms"]
    assert reply["status"] == "own"
    assert room["bookcases"][0]["shelves"][0]["copies"] == 1
    renamed = await call("update_room", room_id=home["room"], name="Attic", order=3.0)
    assert renamed["room"]["order"] == 3
    with pytest.raises(ServiceValidationError) as caught:
        await call("delete_shelf", shelf_id=home["shelf"])
    assert refused(caught) == ("shelf_not_empty", {"count": "1"})
    assert await call("delete_shelf", shelf_id=home["shelf"], force=True) == {
        "deleted": home["shelf"]
    }
    assert media.store.state["copies"][home["copy"]]["shelf_id"] is None
    assert await call("delete_bookcase", bookcase_id=home["bookcase"], force="yes")
    moved = await call("add_bookcase", room_id=home["room"], name="New", note="n")
    assert moved["bookcase"]["note"] == "n"
    with pytest.raises(ServiceValidationError) as caught:
        await call("add_room")
    assert refused(caught) == ("field_required", {"field": "name"})


async def test_an_item_with_a_copy_on_a_shelf_in_1_call(hass, media, home, call):
    """This is the call of a scan of a cover."""
    with_copy = async_capture_events(hass, f"{DOMAIN}_copy_added")
    reply = await call(
        "add_item",
        kind="other",
        title=1917,
        year="1999",
        barcode="4006381333931",
        creators="The Lanterns",
        other={"label": "Vinyl"},
        copy={"shelf_id": home["low"], "price": "12.5"},
    )
    item = reply["item"]
    assert (item["title"], item["year"]) == ("1917", 1999)
    assert item["creators"] == ["The Lanterns"]
    assert item["other"] == {"label": "Vinyl"}
    (copy,) = item["copies"]
    assert copy["place"] == ["Den", "Case", "Low"]
    assert (copy["format"], copy["price"]) == ("other", 12.5)
    assert len(with_copy) == 1

    count = len(media.store.state["items"])
    with pytest.raises(ServiceValidationError) as caught:
        await call("add_item", title="Dusk", copy={"shelf_id": "nowhere"})
    assert refused(caught) == ("shelf_not_found", {"id": "nowhere"})
    assert len(media.store.state["items"]) == count
    plain = await call("add_item", title="Dusk")
    assert plain["item"]["copies"] == []


@pytest.mark.parametrize(
    ("data", "key", "placeholders"),
    [
        (
            {"title": "A", "kind": "book"},
            "unknown_kind",
            {"kind": "book", "kinds": "movie, other"},
        ),
        ({"title": "A", "barcode": "123"}, "invalid_barcode", {}),
        ({"title": "A", "year": "nan"}, "invalid_field", {"field": "year"}),
        ({"title": "A", "year": 12.5}, "invalid_field", {"field": "year"}),
        ({"title": "A", "kind": "other"}, "field_required", {"field": "other.label"}),
        ({"kind": "movie"}, "field_required", {"field": "title"}),
        (
            {"title": "A", "copy": {"format": "vhs"}},
            "invalid_choice",
            {"field": "format", "options": ", ".join(models.FORMATS)},
        ),
    ],
)
async def test_a_wrong_item_is_refused(media, call, data, key, placeholders) -> None:
    with pytest.raises(ServiceValidationError) as caught:
        await call("add_item", **data)
    assert refused(caught) == (key, placeholders)
    assert caught.value.translation_domain == DOMAIN
    assert media.store.state["items"] == {}


async def test_the_error_has_a_text(hass, media, call) -> None:
    with pytest.raises(ServiceValidationError) as caught:
        await call("add_item", title="A", kind="book")
    assert str(caught.value) == ('The kind "book" is unknown. Use one of: movie, other')


async def test_items_and_copies(hass, media, home, call) -> None:
    item_id = home["item"]
    reply = await call("update_item", item_id=item_id, movie={"cast": "A"})
    assert reply["item"]["movie"]["cast"] == ["A"]
    copy = (await call("add_copy", item_id=item_id, format="digital"))["copy"]
    assert copy["where"] == "digital"
    copy = (await call("update_copy", copy_id=home["copy"], note="x"))["copy"]
    assert copy["note"] == "x"
    copy = (await call("move_copy", copy_id=home["copy"], shelf_id=None))["copy"]
    assert copy["where"] == "none"
    assert await call("delete_copy", copy_id=home["copy"]) == {"deleted": home["copy"]}
    found = await call("list_items", query="ferry", format="digital", limit=5)
    assert [row["id"] for row in found["items"]] == [item_id]
    assert await call("delete_item", item_id=item_id) == {"deleted": item_id}
    with pytest.raises(ServiceValidationError) as caught:
        await call("get_item", item_id=item_id)
    assert refused(caught) == ("item_not_found", {"id": item_id})


async def test_loans(hass, media, home, alex, call) -> None:
    loan = {"party": "Robin", "started": "2026-01-01"}
    lent = await call("lend_copy", copy_id=home["copy"], **loan)
    loan_id = lent["loan"]["id"]
    assert lent["loan"]["title"] == "Night Ferry"
    with pytest.raises(ServiceValidationError) as caught:
        await call("lend_copy", copy_id=home["copy"], party="Kim")
    assert refused(caught) == ("copy_already_lent", {})
    changed = await call("update_loan", loan_id=loan_id, due="2026-01-05")
    assert changed["loan"]["overdue"] is True
    borrowed = await call("borrow_item", alex, item_id=home["item"], party="Kim")
    assert borrowed["loan"]["person_id"] == "alex"
    rows = (await call("list_loans", open=True, direction="out"))["loans"]
    assert [row["id"] for row in rows] == [loan_id]
    back = await call("return_loan", loan_id=loan_id, returned="2026-01-03")
    assert back["loan"]["returned"] == "2026-01-03"
    rows = (await call("list_loans", open=False))["loans"]
    assert [row["id"] for row in rows] == [loan_id]
    assert await call("delete_loan", loan_id=loan_id) == {"deleted": loan_id}


async def test_the_status_of_a_person(hass, media, home, alex, sam, call) -> None:
    item_id = home["item"]
    own = await call("set_status", sam, item_id=item_id, status="done", rating=4)
    assert (own["person_id"], own["status"]["times"]) == ("sam", 1)
    by_entity = await call(
        "set_status", alex, item_id=item_id, person_id="person.sam", rating=5
    )
    assert by_entity["status"]["rating"] == 5
    with pytest.raises(ServiceValidationError) as caught:
        await call("set_status", item_id=item_id, status="want")
    assert refused(caught) == ("no_person", {})
    with pytest.raises(ServiceValidationError) as caught:
        await call("set_status", alex, item_id=item_id, person_id="kim")
    assert refused(caught) == ("person_not_found", {"id": "kim"})
    gone = await call("clear_status", sam, item_id=item_id)
    assert gone == {"item_id": item_id, "person_id": "sam", "status": None}


async def test_the_wishlist(hass, media, home, alex, sam, call) -> None:
    item_id = (await call("add_item", title="Dusk"))["item"]["id"]
    reply = await call("add_to_wishlist", alex, item_id=item_id, buy=True)
    assert reply["item"]["wishlist"]["buy"] is True
    # Without `buy`, the entry keeps it.
    reply = await call("add_to_wishlist", alex, item_id=item_id, person_id="sam")
    wish = reply["item"]["wishlist"]
    assert (wish["person_id"], wish["buy"], wish["bought"]) == ("sam", True, False)
    rows = (await call("list_items", wishlist=True))["items"]
    assert [row["id"] for row in rows] == [item_id]
    reply = await call("remove_from_wishlist", item_id=item_id)
    assert reply["item"]["wishlist"] is None


async def test_a_copy_and_the_wishlist(hass, media, home, alex, call) -> None:
    """A second copy leaves the entry, and `off_wishlist` takes it away."""

    async def wished() -> bool:
        reply = await call("get_item", item_id=home["item"])
        return reply["item"]["wishlist"] is not None

    await call("add_copy", item_id=home["item"])
    await call("add_to_wishlist", alex, item_id=home["item"])
    await call("add_copy", item_id=home["item"])
    assert await wished()
    copy = (await call("add_copy", item_id=home["item"], off_wishlist=True))["copy"]
    assert not await wished()
    assert "off_wishlist" not in copy


async def test_person_settings(hass, media, alex, sam, call) -> None:
    hass.states.async_set("todo.shop", "0", {"friendly_name": "Shop"})
    reply = await call("set_person_settings", sam, yearly_goal=12)
    assert reply["settings"]["yearly_goal"] == 12
    data = {"person_id": "sam", "wishlist_todo": "todo.shop"}
    reply = await call("set_person_settings", alex, **data)
    assert reply["settings"]["wishlist_todo"] == "todo.shop"
    reply = await call("set_person_settings", alex, person_id="sam", wishlist_todo=None)
    assert reply["settings"]["wishlist_todo"] is None
    people = (await call("list_people", alex))["people"]
    assert [row["name"] for row in people] == ["Alex", "Sam"]
    assert people[1]["entity_id"] == "person.sam"


async def test_some_lists_cannot_be_the_wishlist(
    hass, media, alex, call, library_list
) -> None:
    """A new to-do item in a list of the library is a new book."""
    await settle(hass)
    own = er.async_get(hass).async_get_entity_id("todo", DOMAIN, "alex_up_next")
    for entity_id in (own, library_list, "todo.none", "light.lamp"):
        with pytest.raises(ServiceValidationError) as caught:
            await call("set_person_settings", alex, wishlist_todo=entity_id)
        assert refused(caught) == ("todo_entity_not_found", {"entity_id": entity_id})


async def test_export_and_import(hass, media_entry, home, alex, call) -> None:
    store = media_entry.runtime_data.store
    await call("set_status", alex, item_id=home["item"], private_notes="secret")
    export = await call("export_data")
    assert export["format"] == 1
    assert export["skipped"]["private_notes"] == 1
    before = store.state
    same = await call("import_data", document=export)
    assert same == {"ok": True, "dry_run": False, "counts": {}, "problems": []}
    assert store.state is before

    data = {
        "format": 1,
        "items": [{"title": "Dusk"}, {"title": "Dawn", "kind": "book"}],
    }
    dry = await call("import_data", document=data, dry_run=True)
    assert store.state is before
    events = async_capture_events(hass, f"{DOMAIN}_data_imported")
    done = await call("import_data", document=data)
    assert done == dry | {"dry_run": False}
    assert done["counts"] == {"items": {"created": 1, "updated": 0, "dropped": 1}}
    assert done["problems"] == [
        {
            "level": "warning",
            "path": "items[1]",
            "key": "unknown_kind",
            "message": 'The kind "book" is unknown. Use one of: movie, other.',
        }
    ]
    (event,) = events
    assert event.data == {"created": {"items": 1}, "updated": {}, "problems": 1}
    with pytest.raises(ServiceValidationError) as caught:
        await call("import_data", document={"format": 9})
    assert refused(caught) == ("import_newer", {"format": "9", "known": "1"})


async def test_an_import_checks_the_settings_of_a_person(
    hass, media, alex, sam, call, library_list
) -> None:
    await settle(hass)
    hass.states.async_set("todo.shop", "0")
    own = er.async_get(hass).async_get_entity_id("todo", DOMAIN, "alex_up_next")
    await call("set_person_settings", sam, share_status=False)

    def document(todo: str) -> dict:
        people = [{"person_id": "sam", "share_status": True, "wishlist_todo": todo}]
        return {"format": 1, "people": people}

    for todo in (own, library_list, "not an entity"):
        reply = await call("import_data", alex, document=document(todo), dry_run=True)
        assert reply["counts"] == {}
        assert [(p["path"], p["key"]) for p in reply["problems"]] == [
            ("people[0]", "import_share_kept"),
            ("people[0]", "todo_entity_not_found"),
        ]
    await call("import_data", alex, document=document("todo.shop"))
    sams = media.store.state["people"]["sam"]
    assert (sams["share_status"], sams["wishlist_todo"]) == (False, "todo.shop")


async def test_an_admin_clears_the_row_of_a_person_who_is_gone(
    hass, media, home, alex, sam, call
) -> None:
    add_person(hass, "kim")
    row = {"item_id": home["item"], "person_id": "kim"}
    await call("set_status", alex, **row, status="done")
    hass.states.async_remove("person.kim")
    with pytest.raises(Unauthorized):
        await call("clear_status", sam, **row)
    assert (await call("clear_status", alex, **row))["status"] is None
    assert media.store.state["statuses"] == {}
    with pytest.raises(ServiceValidationError) as caught:
        await call("clear_status", alex, **row)
    assert caught.value.translation_key == "person_not_found"


async def test_an_admin_changes_the_settings_of_a_person_who_is_gone(
    hass, media, home, alex, sam, call
) -> None:
    add_person(hass, "kim")
    hass.states.async_set("todo.shop", "0")
    await call("set_person_settings", alex, person_id="kim", wishlist_todo="todo.shop")
    hass.states.async_remove("person.kim")
    data = {"person_id": "kim", "wishlist_todo": None}
    with pytest.raises(Unauthorized):
        await call("set_person_settings", sam, **data)
    reply = await call("set_person_settings", alex, **data)
    assert reply["person_id"] == "kim"
    assert reply["settings"]["wishlist_todo"] is None
    people = (await call("list_people", alex))["people"]
    assert "kim" not in {row["person_id"] for row in people}
    export = await call("export_data", alex)
    assert (await call("import_data", alex, document=export))["counts"] == {}
    with pytest.raises(ServiceValidationError) as caught:
        await call("set_person_settings", alex, **data | {"person_id": "nobody"})
    assert caught.value.translation_key == "person_not_found"


async def test_each_event_has_its_fields(hass, media, home, alex, sam, call) -> None:
    """Every event of the core goes on the bus, with the keys of the table."""
    events = [e for spec in EVENTS for e in [async_capture_events(hass, spec.name)]]
    item, copy = home["item"], home["copy"]
    await call("update_item", item_id=item, year=1999)
    await call("set_status", alex, item_id=item, status="want")
    loan = (await call("lend_copy", copy_id=copy, party="Kim"))["loan"]["id"]
    await call("return_loan", loan_id=loan)
    fields = {spec.name: set(spec.fields) for spec in EVENTS}
    fired = [event for rows in events for event in rows]
    assert {event.event_type.removeprefix(f"{DOMAIN}_") for event in fired} == {
        "item_updated",
        "status_changed",
        "loan_started",
        "loan_returned",
    }
    for event in fired:
        assert set(event.data) == fields[event.event_type]


async def test_a_person_id_that_is_not_a_person(hass, media, sam, call) -> None:
    add_person(hass, "kim")
    for person_id in ("kim", "nobody"):
        with pytest.raises(Unauthorized):
            await call("set_person_settings", sam, person_id=person_id, yearly_goal=1)
    with pytest.raises(ServiceValidationError) as caught:
        await call("list_items", status="want", person_id="nobody")
    assert refused(caught) == ("person_not_found", {"id": "nobody"})
