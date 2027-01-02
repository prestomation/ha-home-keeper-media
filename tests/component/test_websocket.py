"""The websocket commands."""

from __future__ import annotations

from datetime import timedelta

import pytest
from conftest import settle
from ha_harness import async_capture_events, async_fire_time_changed
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.util import dt as dt_util

from custom_components.home_keeper_media.const import DOMAIN, SIGNAL_LOOKUP, SIGNAL_TAB


@pytest.fixture
async def ask(hass, media, alex, hass_ws_client):
    """Send a command as an admin, and get the full reply."""
    client = await hass_ws_client(hass)

    async def run(command: str, **data):
        await client.send_json_auto_id({"type": f"{DOMAIN}/{command}", **data})
        return await client.receive_json()

    run.client = client
    return run


async def test_a_twin_does_the_same_as_the_service(hass, home, ask, call) -> None:
    reply = await ask("get_item", item_id=home["item"])
    assert reply["success"]
    assert reply["result"] == await call("get_item", item_id=home["item"])
    seen = async_capture_events(hass, f"{DOMAIN}_item_added")
    assert (await ask("add_item", title="Dusk"))["success"]
    assert seen[0].context.user_id is not None


async def test_an_error_has_its_key_and_its_text(ask) -> None:
    error = (await ask("get_item", item_id="x"))["error"]
    assert error == {
        "code": "item_not_found",
        "message": "No item has the ID x",
        "translation_domain": DOMAIN,
        "translation_key": "item_not_found",
        "translation_placeholders": {"id": "x"},
    }
    assert (await ask("add_item", nonsense=1))["error"]["code"] == "invalid_format"


async def test_get_state(hass, home, ask) -> None:
    result = (await ask("get_state"))["result"]
    lists = {"items", "loans", "places", "people"}
    more = {"me", "lookup", "today", "choices", "limits", "tab"}
    assert set(result) == lists | more
    # This home has no Home Keeper.
    assert result["tab"] is False
    assert result["today"] == dt_util.now().date().isoformat()
    assert result["people"][0]["done_this_year"] == 0
    assert result["choices"]["kinds"]["movie"][0] == "dvd"
    assert result["limits"]["title"] == 500
    assert [item["title"] for item in result["items"]] == ["Night Ferry"]
    assert result["places"]["status"] == "own"
    assert result["people"][0]["name"] == "Alex"


async def test_subscribe(hass, home, ask, call) -> None:
    await ask("subscribe")
    await call("update_item", item_id=home["item"], year=2000)
    assert (await ask.client.receive_json())["event"] == {"type": "changed"}
    # A call that changes nothing sends nothing.
    await call("update_item", item_id=home["item"], year=2000)
    reply = await ask("list_places")
    assert reply["type"] == "result"
    # The title search started to work.
    async_dispatcher_send(hass, SIGNAL_LOOKUP)
    assert (await ask.client.receive_json())["event"] == {"type": "changed"}
    async_dispatcher_send(hass, SIGNAL_TAB)
    assert (await ask.client.receive_json())["event"] == {"type": "changed"}


async def test_subscribe_tells_the_new_day(hass, home, ask) -> None:
    await ask("subscribe")
    midnight = dt_util.start_of_local_day(dt_util.now() + timedelta(days=1))
    async_fire_time_changed(hass, midnight)
    assert (await ask.client.receive_json())["event"] == {"type": "changed"}


async def test_the_to_do_lists(hass, ask, library_list) -> None:
    await settle(hass)
    hass.states.async_set("todo.shop", "0", {"friendly_name": "Shop"})
    assert len(hass.states.async_all("todo")) == 3
    reply = await ask("list_todo_entities")
    assert reply["result"] == {"lists": [{"entity_id": "todo.shop", "name": "Shop"}]}


async def test_an_unloaded_entry(hass, media_entry, ask, call) -> None:
    assert await hass.config_entries.async_unload(media_entry.entry_id)
    for command in ("get_state", "list_items"):
        assert (await ask(command))["error"]["code"] == "not_loaded"
