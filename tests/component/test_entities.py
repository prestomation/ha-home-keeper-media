"""The sensors and the to-do list of each person."""

from __future__ import annotations

import asyncio
import threading
import time
from datetime import timedelta
from unittest.mock import patch

import pytest
from conftest import add_person, settle
from ha_harness import async_capture_events, async_fire_time_changed
from homeassistant.components.todo import intent as todo_intent
from homeassistant.core import Context
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import intent
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from custom_components.home_keeper_media.const import DOMAIN
from custom_components.home_keeper_media.core.wishlist import Titles


@pytest.fixture
async def people(hass, home, alex, sam) -> None:
    await settle(hass)


def find(hass, platform: str, key: str) -> str:
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, key)
    assert entity_id is not None, key
    return entity_id


def state(hass, key: str):
    return hass.states.get(find(hass, "sensor", key))


async def todo(hass, user, service: str, person: str = "alex", **data):
    return await hass.services.async_call(
        "todo",
        service,
        data | {"entity_id": find(hass, "todo", f"{person}_up_next")},
        blocking=True,
        return_response=service == "get_items",
        context=Context(user_id=user.id if user else None),
    )


async def wanted(hass, person: str = "alex") -> list[str]:
    reply = await todo(hass, None, "get_items", person)
    ((_, row),) = reply.items()
    return [item["summary"] for item in row["items"]]


async def test_the_entities_and_their_devices(hass, people, media_entry) -> None:
    registry = er.async_get(hass)
    rows = er.async_entries_for_config_entry(registry, media_entry.entry_id)
    assert {(row.domain, row.unique_id) for row in rows} == {
        ("sensor", "items"),
        ("sensor", "loans_out"),
        ("sensor", "loans_overdue"),
        *(
            (domain, f"{person}_{key}")
            for person in ("alex", "sam")
            for domain, key in (
                ("sensor", "finished_this_year"),
                ("sensor", "in_progress"),
                ("todo", "up_next"),
            )
        ),
    }
    assert all(row.has_entity_name and row.translation_key for row in rows)
    devices = dr.async_entries_for_config_entry(
        dr.async_get(hass), media_entry.entry_id
    )
    assert [device.name for device in devices] == ["Home Keeper Media"]


async def test_the_counts(hass, people, home, call) -> None:
    assert state(hass, "items").state == "1"
    day = dt_util.now().date() - timedelta(days=1)
    dates = {"started": "2026-01-01", "due": day.isoformat()}
    await call("lend_copy", copy_id=home["copy"], party="Kim", **dates)
    assert state(hass, "loans_out").state == "1"
    assert state(hass, "loans_overdue").state == "1"


async def test_a_loan_gets_overdue_at_midnight(hass, people, home, call) -> None:
    now = dt_util.now()
    due = now.date().isoformat()
    await call("lend_copy", copy_id=home["copy"], party="Kim", due=due)
    assert state(hass, "loans_overdue").state == "0"
    next_day = dt_util.start_of_local_day(now) + timedelta(days=1, minutes=1)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(dt_util, "now", lambda *_: next_day)
        async_fire_time_changed(hass, next_day)
        await hass.async_block_till_done()
        assert state(hass, "loans_overdue").state == "1"


async def test_the_sensors_of_a_person(hass, people, home, alex, call) -> None:
    item = {"item_id": home["item"]}
    await call("set_status", alex, **item, status="started")
    sensor = state(hass, "alex_in_progress")
    assert (sensor.state, sensor.attributes["titles"]) == ("1", ["Night Ferry"])
    await call("set_person_settings", alex, yearly_goal=20)
    await call("set_status", alex, **item, status="done")
    sensor = state(hass, "alex_finished_this_year")
    assert sensor.state == "1"
    assert sensor.attributes["goal"] == 20
    assert sensor.attributes["year"] == dt_util.now().year
    assert state(hass, "sam_finished_this_year").state == "0"
    assert state(hass, "alex_in_progress").state == "0"


async def test_the_list_of_a_person(hass, people, home, media, sam, call) -> None:
    await todo(hass, sam, "add_item", "sam", item="night ferry")
    await todo(hass, sam, "add_item", "sam", item="Dusk")
    assert await wanted(hass, "sam") == ["Night Ferry", "Dusk"]
    assert len(media.store.state["items"]) == 2
    await todo(hass, sam, "update_item", "sam", item="Dusk", status="completed")
    assert await wanted(hass, "sam") == ["Night Ferry"]
    await todo(hass, sam, "remove_item", "sam", item="Night Ferry")
    assert await wanted(hass, "sam") == []
    assert home["item"] not in media.store.state["statuses"]["sam"]


async def test_a_wish_to_see_it_again(hass, people, home, media, alex, call) -> None:
    item = {"item_id": home["item"]}
    await call("set_status", alex, **item, status="done", finished="2026-02-03")
    await call("set_status", alex, **item, status="want")
    await todo(hass, alex, "remove_item", item="Night Ferry")
    row = media.store.state["statuses"]["alex"][home["item"]]
    assert (row["status"], row["times"], row["finished"]) == ("done", 1, "2026-02-03")


async def test_a_deleted_wish_keeps_the_rest(hass, people, home, media, alex, call):
    data = {"rating": 4, "private_notes": "my notes", "started": "2026-01-02"}
    await call("set_status", alex, item_id=home["item"], status="want", **data)
    await todo(hass, alex, "remove_item", item="Night Ferry")
    row = media.store.state["statuses"]["alex"][home["item"]]
    assert row["status"] is None
    assert {name: row[name] for name in data} == data
    assert await wanted(hass) == []


async def test_many_to_do_items_in_short_steps(
    hass, people, media, alex, call, loop_steps
) -> None:
    """The budget for 1 step of the event loop is in ``conftest.py``."""
    ids = [f"{n:032x}" for n in range(2000)]
    items = [{"id": key, "title": f"The Long Title {key}"} for key in ids]
    wants = [{"person_id": "alex", "item_id": key, "status": "want"} for key in ids]
    data = {"format": 1, "items": items, "statuses": wants}
    await call("import_data", document=data)
    await settle(hass)
    # Home Assistant looks for each to-do item in the full list.
    await loop_steps.start_over()
    await todo(hass, alex, "remove_item", item=ids[:500])
    assert len(media.store.state["statuses"]["alex"]) == 1500
    await todo(hass, alex, "add_item", item="Something else")
    assert await wanted(hass) != []


async def test_only_the_person_and_an_admin_change_a_list(
    hass, people, media, alex, sam
) -> None:
    for service, data in (("add_item", {"item": "Dusk"}),):
        with pytest.raises(HomeAssistantError) as caught:
            await todo(hass, sam, service, "alex", **data)
        assert caught.value.translation_key == "todo_not_allowed"
        assert caught.value.translation_placeholders == {"person": "Alex"}
    await todo(hass, alex, "add_item", "sam", item="Dusk")
    await todo(hass, None, "add_item", "sam", item="Dawn")
    assert await wanted(hass, "sam") == ["Dusk", "Dawn"]
    for service, data in (
        ("update_item", {"item": "Dusk", "status": "completed"}),
        ("remove_item", {"item": "Dusk"}),
    ):
        await todo(hass, alex, "add_item", item="Dusk")
        with pytest.raises(HomeAssistantError):
            await todo(hass, sam, service, "alex", **data)
    assert await wanted(hass) == ["Dusk"]


@pytest.fixture
async def assist(hass, people):
    """Say a sentence of Assist about the list of Alex."""
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "intent", {})
    await hass.async_block_till_done()

    async def say(intent_type: str, item: str) -> None:
        name = hass.states.get(find(hass, "todo", "alex_up_next")).name
        slots = {"item": {"value": item}, "name": {"value": name}}
        await intent.async_handle(hass, "test", intent_type, slots)

    return say


ADD, COMPLETE = "HassListAddItem", "HassListCompleteItem"


async def test_assist_changes_a_list(hass, media, home, assist) -> None:
    # An older Home Assistant has fewer intents.
    known = {
        value for name, value in vars(todo_intent).items() if name.startswith("INTENT_")
    }
    assert known >= {ADD, COMPLETE}
    for intent_type in sorted(known - {ADD}):
        await assist(ADD, "Night Ferry")
        assert await wanted(hass) == ["Night Ferry"]
        await assist(intent_type, "Night Ferry")
        assert await wanted(hass) == []
    row = media.store.state["statuses"]["alex"][home["item"]]
    assert row["status"] == "done"


@pytest.mark.parametrize("step", ["same", "next"])
@pytest.mark.parametrize("before", ["read", "no such item", "not allowed", "changed"])
async def test_assist_does_not_use_an_old_context(
    hass, media, alex, sam, assist, before, step
) -> None:
    """Home Assistant keeps the context of each call on the entity."""
    user, item = (alex if before == "changed" else sam), "Dawn"
    if before == "read":
        await todo(hass, sam, "get_items")
    elif before == "changed":
        await todo(hass, alex, "add_item", item=item)
    else:
        service = "remove_item" if before == "no such item" else "add_item"
        with pytest.raises(HomeAssistantError):
            await todo(hass, user, service, item=item)
    names = ("home_keeper_media_item_added", "state_changed")
    added, states = (async_capture_events(hass, name) for name in names)
    if step == "next":
        await asyncio.sleep(0)
    await assist(ADD, "Dusk")
    await hass.async_block_till_done()
    assert "Dusk" in await wanted(hass)
    assert states
    assert {event.context.user_id for event in (*added, *states)} == {None}


async def test_assist_in_an_automation_of_a_change(hass, media, alex, assist) -> None:
    """An automation runs in a copy of the task that changed the list."""

    async def automation(_event) -> None:
        if len(events) == 1:
            await assist(ADD, "Dusk")

    events = async_capture_events(hass, "home_keeper_media_item_added")
    hass.bus.async_listen("home_keeper_media_item_added", automation)
    await todo(hass, alex, "add_item", item="Dawn")
    await hass.async_block_till_done()
    assert await wanted(hass) == ["Dawn", "Dusk"]
    assert [event.context.user_id for event in events] == [alex.id, None]


async def test_calls_at_the_same_time(hass, people, media, alex, sam, assist) -> None:
    """Each call keeps its own user while the titles load in a thread."""
    events = async_capture_events(hass, "home_keeper_media_item_added")
    update = Titles.update

    def slow(titles, state) -> None:
        if threading.current_thread() is not threading.main_thread():
            time.sleep(0.05)
        update(titles, state)

    with patch.object(Titles, "update", slow):
        results = await asyncio.gather(
            todo(hass, sam, "add_item", item="Dusk"),
            todo(hass, alex, "add_item", item="Dawn"),
            assist(ADD, "Noon"),
            todo(hass, sam, "add_item", item="Night"),
            return_exceptions=True,
        )
    assert [getattr(err, "translation_key", None) for err in results] == [
        "todo_not_allowed",
        None,
        None,
        "todo_not_allowed",
    ]
    assert sorted(await wanted(hass)) == ["Dawn", "Noon"]
    titles = {item["id"]: item["title"] for item in media.store.state["items"].values()}
    users = {titles[event.data["id"]]: event.context.user_id for event in events}
    assert users == {"Dawn": alex.id, "Noon": None}


async def test_a_new_text_changes_nothing(hass, people, media, alex) -> None:
    await todo(hass, alex, "add_item", item="Night Ferry")
    before = media.store.state
    await todo(hass, alex, "update_item", item="Night Ferry", rename="Dusk")
    assert media.store.state is before


async def test_a_wrong_title_gives_a_translated_error(hass, people, alex) -> None:
    with pytest.raises(ServiceValidationError) as caught:
        await todo(hass, alex, "add_item", item="x" * 5000)
    assert caught.value.translation_domain == DOMAIN


async def test_a_person_comes_and_goes(hass, people, media_entry) -> None:
    add_person(hass, "kim")
    await settle(hass)
    assert find(hass, "todo", "kim_up_next")
    hass.states.async_remove("person.kim")
    await settle(hass)
    entity_id = find(hass, "todo", "kim_up_next")
    assert hass.states.get(entity_id).state == "unavailable"


KEYS = (("sensor", "in_progress"), ("todo", "up_next"))


@pytest.mark.parametrize("new_name", ["Alex", "Robin"])
async def test_a_person_with_a_new_entity_id(hass, people, new_name) -> None:
    """An older Home Assistant removes the person and adds it again."""
    attributes = dict(hass.states.get("person.alex").attributes)
    hass.states.async_remove("person.alex")
    await settle(hass)
    for platform, key in KEYS:
        shown = hass.states.get(find(hass, platform, f"alex_{key}"))
        assert shown.state == "unavailable"
    attributes["friendly_name"] = new_name
    hass.states.async_set("person.robin", "home", attributes)
    await settle(hass)
    for platform, key in KEYS:
        shown = hass.states.get(find(hass, platform, f"alex_{key}"))
        assert shown.state == "0"
        assert f"{new_name} " in shown.name


async def test_a_person_with_a_new_name(hass, people, media_entry, call, alex, home):
    registry = er.async_get(hass)
    own = find(hass, "todo", "alex_up_next")
    registry.async_update_entity(own, name="My list")
    attributes = dict(hass.states.get("person.alex").attributes)
    attributes["friendly_name"] = "Robin"
    hass.states.async_set("person.alex", "home", attributes)
    await settle(hass)
    assert "Robin in progress" in state(hass, "alex_in_progress").name
    assert "My list" in hass.states.get(own).name
    await call("set_status", alex, item_id=home["item"], status="started")
    assert state(hass, "alex_in_progress").state == "1"
    assert "Sam in progress" in state(hass, "sam_in_progress").name


async def test_a_person_who_moves_writes_no_entity(hass, people) -> None:
    sensor = find(hass, "sensor", "alex_in_progress")
    before = hass.states.get(sensor).last_reported
    attributes = dict(hass.states.get("person.alex").attributes)
    hass.states.async_set("person.alex", "not_home", attributes)
    await settle(hass)
    assert hass.states.get(sensor).last_reported == before


async def test_a_person_who_does_not_share(
    hass, people, home, alex, call, hass_ws_client, hass_read_only_access_token
) -> None:
    await call("set_status", alex, item_id=home["item"], status="want")
    client = await hass_ws_client(hass, hass_read_only_access_token)
    message = {
        "type": "todo/item/list",
        "entity_id": find(hass, "todo", "alex_up_next"),
    }
    for share, count in ((True, 1), (False, 0)):
        await call("set_person_settings", alex, share_status=share)
        await client.send_json_auto_id(message)
        assert len((await client.receive_json())["result"]["items"]) == count
        for platform, key in (
            ("sensor", "finished_this_year"),
            ("sensor", "in_progress"),
            ("todo", "up_next"),
        ):
            shown = hass.states.get(find(hass, platform, f"alex_{key}"))
            assert (shown.state != "unavailable") is share
            assert share or "titles" not in shown.attributes
