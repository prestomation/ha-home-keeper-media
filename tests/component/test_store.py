"""The store: what a save, a failed save, a damaged file and a removal do."""

from __future__ import annotations

import asyncio
from copy import deepcopy
from typing import Any
from unittest.mock import patch

import pytest
from conftest import settle
from ha_harness import MockConfigEntry, async_capture_events
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import Context, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.util.file import WriteError

from custom_components.home_keeper_media.const import DOMAIN, SIGNAL_CHANGED
from custom_components.home_keeper_media.core.models import empty_state


def stored(data: Any) -> dict[str, Any]:
    return {"version": 1, "minor_version": 1, "key": DOMAIN, "data": data}


async def test_a_change_is_saved_then_fired(hass, hass_storage, media, call) -> None:
    events = async_capture_events(hass, f"{DOMAIN}_item_added")
    on_disk = []
    async_dispatcher_connect(
        hass,
        SIGNAL_CHANGED,
        callback(lambda _: on_disk.append(len(hass_storage[DOMAIN]["data"]["items"]))),
    )
    context = Context()
    await hass.services.async_call(
        DOMAIN, "add_item", {"title": "Dusk"}, blocking=True, context=context
    )
    (item,) = media.store.state["items"].values()
    assert hass_storage[DOMAIN]["data"] == media.store.state
    assert on_disk == [1]
    (event,) = events
    assert event.data == {"id": item["id"], "kind": "movie"}
    assert event.context is context


async def test_the_document_is_there_after_a_reload(hass, media_entry, home) -> None:
    before = media_entry.runtime_data.store.state
    assert await hass.config_entries.async_reload(media_entry.entry_id)
    assert media_entry.runtime_data.store.state == before
    assert media_entry.runtime_data.store.state is not before


async def test_a_call_that_changes_nothing_saves_nothing(hass, media, home, call):
    seen = []
    async_dispatcher_connect(
        hass, SIGNAL_CHANGED, callback(lambda change: seen.append(change))
    )
    with patch("homeassistant.helpers.storage.Store.async_save") as save:
        await call("update_item", item_id=home["item"], title="Night Ferry")
        await call("move_copy", copy_id=home["copy"], shelf_id=home["shelf"])
        with pytest.raises(ServiceValidationError):
            await call("update_item", item_id=home["item"], title="")
    save.assert_not_called()
    assert seen == []


@pytest.mark.allowed_log("disk full", reason="a failed write is the case")
async def test_a_failed_save_changes_nothing(hass, media, home, call) -> None:
    before, copy = media.store.state, deepcopy(media.store.state)
    events = async_capture_events(hass, f"{DOMAIN}_item_updated")
    with (
        patch(
            "homeassistant.helpers.storage.Store._async_write_data",
            side_effect=WriteError("disk full"),
        ),
        pytest.raises(HomeAssistantError) as caught,
    ):
        await call("update_item", item_id=home["item"], title="Dawn")
    assert caught.value.translation_key == "save_failed"
    assert media.store.state is before
    assert before == copy
    assert events == []
    # The next change works.
    await call("update_item", item_id=home["item"], title="Dawn")
    assert media.store.state["items"][home["item"]]["title"] == "Dawn"
    assert len(events) == 1


@pytest.mark.parametrize(
    ("data", "key", "placeholders"),
    [
        (empty_state() | {"items": []}, "document_damaged", {"section": "items"}),
        (
            empty_state() | {"format": 2},
            "document_newer",
            {"format": "2", "known": "1"},
        ),
        (
            empty_state() | {"items": {"a": {"kind": "book"}}},
            "document_unknown_kind",
            {"kind": "book", "kinds": "movie, other"},
        ),
    ],
)
async def test_a_file_that_cannot_be_read_stays(
    hass, hass_storage, call, data, key, placeholders
) -> None:
    hass_storage[DOMAIN] = stored(data)
    before = deepcopy(hass_storage[DOMAIN])
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert entry.error_reason_translation_key == key
    assert entry.error_reason_translation_placeholders == placeholders
    with pytest.raises(ServiceValidationError) as caught:
        await call("add_item", title="Dusk")
    assert caught.value.translation_key == "not_loaded"
    assert hass_storage[DOMAIN] == before


async def test_remove_deletes_the_document(hass, hass_storage, media_entry, home):
    assert DOMAIN in hass_storage
    assert await hass.config_entries.async_remove(media_entry.entry_id)
    await settle(hass)
    assert DOMAIN not in hass_storage


async def test_an_unload_keeps_the_document(hass, hass_storage, media_entry, home):
    assert await hass.config_entries.async_unload(media_entry.entry_id)
    assert home["item"] in hass_storage[DOMAIN]["data"]["items"]


async def test_2_changes_at_the_same_time_both_stay(hass, media, call) -> None:
    await asyncio.gather(*(call("add_item", title=f"Film {n}") for n in range(5)))
    assert len(media.store.state["items"]) == 5
