"""The rooms and shelves that Home Keeper Media and the real library share.

The fake library in ``test_library_link.py`` covers a slow and a failing library. Here
the services, the events and the replies are the real ones.
"""

from __future__ import annotations

import asyncio
from unittest.mock import patch

import pytest
from conftest import settle
from ha_harness import MockConfigEntry, async_capture_events
from homeassistant.config_entries import ConfigEntryDisabler
from homeassistant.const import EVENT_CALL_SERVICE
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.helpers.storage import Store

from custom_components.home_keeper_media.const import LIBRARY_DOMAIN
from custom_components.home_keeper_media.core.schedule import Waiting


@pytest.fixture
async def library(hass, home, media):
    """The library comes after Home Keeper Media, and gets its places."""
    entry = MockConfigEntry(domain=LIBRARY_DOMAIN, title=LIBRARY_DOMAIN)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await settle(hass)
    assert media.library.status == "shared"
    return entry


async def ask(hass, service: str, **data):
    return await hass.services.async_call(
        LIBRARY_DOMAIN, service, data, blocking=True, return_response=True
    )


async def tree(hass) -> dict[str, dict[str, list[str]]]:
    """``{room: {bookcase: [shelf]}}`` of the library."""
    rooms = (await ask(hass, "list_locations"))["rooms"]
    return {
        room["name"]: {
            case["name"]: [shelf["name"] for shelf in case["shelves"]]
            for case in room["bookcases"]
        }
        for room in rooms
    }


async def test_the_library_gets_the_places_with_their_ids(hass, library, home, media):
    assert await tree(hass) == {"Den": {"Case": ["Top", "Low"]}}
    state = media.store.state
    assert home["shelf"] in state["shelves"]
    assert state["copies"][home["copy"]]["shelf_id"] == home["shelf"]


async def test_a_change_in_the_library_comes_here(hass, library, home, media) -> None:
    room = (await ask(hass, "add_room", name="Attic"))["room"]
    await ask(hass, "update_shelf", shelf_id=home["shelf"], name="First")
    await settle(hass)
    state = media.store.state
    assert state["rooms"][room["id"]]["name"] == "Attic"
    assert state["shelves"][home["shelf"]]["name"] == "First"
    await ask(hass, "delete_shelf", shelf_id=home["shelf"], force=True)
    await settle(hass)
    state = media.store.state
    assert home["shelf"] not in state["shelves"]
    assert state["copies"][home["copy"]]["shelf_id"] is None


async def test_each_place_service_works_through_the_library(
    hass, library, home, media, call
) -> None:
    room = (await call("add_room", name="Attic"))["room"]
    case = await call("add_bookcase", room_id=room["id"], name="Box")
    case_id = case["bookcase"]["id"]
    shelf = (await call("add_shelf", bookcase_id=case_id, name="One"))["shelf"]
    assert shelf["id"] in media.store.state["shelves"]
    data = {"shelf_id": shelf["id"], "name": "Two", "order": 4}
    assert (await call("update_shelf", **data))["shelf"]["name"] == "Two"
    data = {"bookcase_id": case_id, "name": "Crate"}
    assert (await call("update_bookcase", **data))["bookcase"]["name"] == "Crate"
    data = {"room_id": room["id"], "name": "Loft"}
    assert (await call("update_room", **data))["room"]["name"] == "Loft"
    assert (await tree(hass))["Loft"] == {"Crate": ["Two"]}
    for kind, key in (("shelf", shelf["id"]), ("bookcase", case_id)):
        reply = await call(f"delete_{kind}", **{f"{kind}_id": key})
        assert reply == {"deleted": key}
    assert await call("delete_room", room_id=room["id"]) == {"deleted": room["id"]}
    assert set(await tree(hass)) == {"Den"}
    assert set(media.store.state["rooms"]) == {home["room"]}


async def test_a_shelf_with_a_copy_is_not_empty(hass, library, home, media, call):
    """The library knows its books only, so the check for the copies is here."""
    with pytest.raises(HomeAssistantError) as caught:
        await call("delete_shelf", shelf_id=home["shelf"])
    assert caught.value.translation_key == "shelf_not_empty"
    assert home["shelf"] in media.store.state["shelves"]
    await call("delete_shelf", shelf_id=home["shelf"], force=True)
    assert await tree(hass) == {"Den": {"Case": ["Low"]}}


async def test_the_user_of_the_call_goes_to_the_library(
    hass, library, home, media, alex, sam, call
) -> None:
    with pytest.raises(Unauthorized):
        await call("add_room", sam, name="Attic")
    seen = async_capture_events(hass, EVENT_CALL_SERVICE)
    await call("add_room", alex, name="Attic")
    assert [
        event.context.user_id
        for event in seen
        if (event.data["domain"], event.data["service"]) == (LIBRARY_DOMAIN, "add_room")
    ] == [alex.id]


async def test_off_and_on_again(hass, library, home, media, call) -> None:
    set_disabled = hass.config_entries.async_set_disabled_by
    await set_disabled(library.entry_id, ConfigEntryDisabler.USER)
    await settle(hass)
    assert media.library.status == "own"
    await call("add_room", name="Attic")
    await set_disabled(library.entry_id, None)
    await settle(hass)
    assert media.library.status == "shared"
    assert set(await tree(hass)) == {"Den", "Attic"}


async def test_the_library_lost_its_file(
    hass, hass_storage, library, home, media, monkeypatch
) -> None:
    monkeypatch.setattr(media.library, "_lost", Waiting(0))
    assert await hass.config_entries.async_unload(library.entry_id)
    del hass_storage[LIBRARY_DOMAIN]
    assert await hass.config_entries.async_setup(library.entry_id)
    await settle(hass)
    assert await tree(hass) == {"Den": {"Case": ["Top", "Low"]}}
    assert media.store.state["copies"][home["copy"]]["shelf_id"] == home["shelf"]
    # A delete in the library still comes here.
    await ask(hass, "delete_room", room_id=home["room"], force=True)
    await settle(hass)
    assert media.store.state["rooms"] == {}
    assert await tree(hass) == {}


async def test_a_read_while_the_library_saves_a_deletion(
    hass, library, home, media
) -> None:
    entered, gate, real = asyncio.Event(), asyncio.Event(), Store.async_save

    async def slow(self, data):
        if self.key == LIBRARY_DOMAIN:
            entered.set()
            await gate.wait()
        await real(self, data)

    with patch.object(Store, "async_save", slow):
        room = {"room_id": home["room"], "force": True}
        delete = hass.async_create_task(ask(hass, "delete_room", **room))
        await entered.wait()
        await media.library._runner.async_run()
        gate.set()
        await delete
        await settle(hass)
    assert await tree(hass) == {}
    assert media.store.state["rooms"] == {}


async def test_a_new_install_of_the_library(hass, library, home, media) -> None:
    assert await hass.config_entries.async_remove(library.entry_id)
    await settle(hass)
    assert media.library.status == "own"
    entry = MockConfigEntry(domain=LIBRARY_DOMAIN, title=LIBRARY_DOMAIN)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await settle(hass)
    assert await tree(hass) == {"Den": {"Case": ["Top", "Low"]}}
    state = media.store.state
    assert state["copies"][home["copy"]]["shelf_id"] in state["shelves"]
