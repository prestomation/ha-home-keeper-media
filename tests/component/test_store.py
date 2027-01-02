"""The store: what a save, a failed save, a damaged file and a removal do."""

from __future__ import annotations

import asyncio
import gc
import threading
from collections.abc import Iterator
from copy import deepcopy
from typing import Any
from unittest.mock import patch

import pytest
from conftest import settle
from ha_harness import MockConfigEntry, async_capture_events
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import Context, CoreState, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.storage import Store
from homeassistant.util.file import WriteError

from custom_components.home_keeper_media.const import DOMAIN, SIGNAL_CHANGED
from custom_components.home_keeper_media.core import transfer
from custom_components.home_keeper_media.core.fields import MediaError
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


class SlowDisk:
    """A disk that stops in the first write, until the test opens ``gate``."""

    def __init__(self) -> None:
        self.entered, self.gate = asyncio.Event(), asyncio.Event()


@pytest.fixture
def slow_disk() -> Iterator[SlowDisk]:
    disk, real = SlowDisk(), Store._async_write_data

    async def write(self, data):
        if self.key == DOMAIN and not disk.entered.is_set():
            disk.entered.set()
            await disk.gate.wait()
        await real(self, data)

    with patch.object(Store, "_async_write_data", write):
        yield disk


def titles(state) -> set[str]:
    return {item["title"] for item in state["items"].values()}


async def test_a_cancelled_call_gives_a_full_change(
    hass, hass_storage, media, home, call, slow_disk
) -> None:
    events = async_capture_events(hass, f"{DOMAIN}_item_updated")
    change = hass.async_create_task(
        call("update_item", item_id=home["item"], title="Dawn")
    )
    await slow_disk.entered.wait()
    change.cancel()
    with pytest.raises(asyncio.CancelledError):
        await change
    slow_disk.gate.set()
    await hass.async_block_till_done()
    assert titles(media.store.state) == {"Dawn"}
    assert hass_storage[DOMAIN]["data"] == media.store.state
    assert len(events) == 1


async def test_a_refused_change_with_no_caller_is_not_in_the_log(
    hass, media, home, call
) -> None:
    """The log check of each test sees an error of asyncio too."""
    errors: list[dict] = []
    hass.loop.set_exception_handler(lambda _, data: errors.append(data))
    async with media.store._alone._lock:
        change = hass.async_create_task(
            call("update_item", item_id="gone", title="Dawn")
        )
        await asyncio.sleep(0.01)
        change.cancel()
        with pytest.raises(asyncio.CancelledError):
            await change
    await hass.async_block_till_done()
    gc.collect()
    assert errors == []


@pytest.mark.parametrize("remove", [False, True])
async def test_an_unload_waits_for_the_change_that_runs(
    hass, hass_storage, media_entry, media, home, call, slow_disk, remove
) -> None:
    change = hass.async_create_task(call("add_item", title="Dusk"))
    await slow_disk.entered.wait()
    act = (
        hass.config_entries.async_remove if remove else hass.config_entries.async_reload
    )
    stop = hass.async_create_task(act(media_entry.entry_id))
    late = hass.async_create_task(call("add_item", title="Late"))
    done, _ = await asyncio.wait({stop}, timeout=0.05)
    assert done == set()
    slow_disk.gate.set()
    assert await stop
    assert (await change)["item"]["title"] == "Dusk"
    with pytest.raises(ServiceValidationError) as caught:
        await late
    assert caught.value.translation_key == "not_loaded"
    if remove:
        assert DOMAIN not in hass_storage
        return
    state = media_entry.runtime_data.store.state
    assert titles(state) == {"Night Ferry", "Dusk"}
    await call("add_item", title="Dawn")
    assert titles(hass_storage[DOMAIN]["data"]) == {"Night Ferry", "Dusk", "Dawn"}


async def test_a_store_writes_nothing_after_a_removal(
    hass, hass_storage, media_entry, media, home
) -> None:
    """Also when the unload fails, so that the store still works."""
    with patch.object(
        config_entries.ConfigEntries, "async_unload_platforms", return_value=False
    ):
        await hass.config_entries.async_remove(media_entry.entry_id)
    assert DOMAIN not in hass_storage
    with pytest.raises(MediaError, match="not_loaded"):
        await media.store.async_apply(lambda state, _: pytest.fail("it ran"))
    assert DOMAIN not in hass_storage
    # Stop the timers, which the failed unload left.
    await media_entry._async_process_on_unload(hass)


async def test_only_the_first_setup_saves_a_document(
    hass, hass_storage, media_entry
) -> None:
    assert hass_storage[DOMAIN]["data"] == empty_state()
    assert media_entry.data == {"has_document": True}
    with patch.object(Store, "_async_write_data") as write:
        assert await hass.config_entries.async_reload(media_entry.entry_id)
    assert not [c for c in write.mock_calls if c.args[0].get("key") == DOMAIN]


@pytest.mark.allowed_log("disk full|ready yet", reason="a failed write is the case")
async def test_a_first_save_that_fails_gets_a_new_try(hass, hass_storage) -> None:
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    with patch.object(Store, "_async_write_data", side_effect=WriteError("disk full")):
        assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert entry.data == {}


async def test_a_change_while_home_assistant_stops_is_not_called_saved(
    hass, media, call, monkeypatch
) -> None:
    """Home Assistant writes the file later, so a scan must not go to an AI now."""
    before = media.store.state
    monkeypatch.setattr(hass, "state", CoreState.stopping)
    with pytest.raises(HomeAssistantError) as error:
        await call("add_item", title="Dusk")
    assert error.value.translation_key == "save_failed"
    assert media.store.state is before


@pytest.mark.allowed_log(
    "no stored data|Error setting up", reason="a file that is gone is the case"
)
async def test_a_file_that_is_gone_is_no_new_start(
    hass, hass_storage, media_entry, media, home, call
) -> None:
    data = {"party": "Robin", "due": "2030-05-01"}
    await call("lend_copy", copy_id=home["copy"], **data)
    await settle(hass)
    assert await hass.config_entries.async_unload(media_entry.entry_id)
    backup = hass_storage.pop(DOMAIN)
    assert not await hass.config_entries.async_setup(media_entry.entry_id)
    assert media_entry.state is ConfigEntryState.SETUP_ERROR
    assert media_entry.error_reason_translation_key == "document_missing"
    assert media_entry.error_reason_translation_placeholders == {
        "file": f".storage/{DOMAIN}"
    }
    await settle(hass)
    assert len(hass.data["home_keeper_fake"]["tasks"]) == 1
    # A backup works.
    hass_storage[DOMAIN] = deepcopy(backup)
    assert await hass.config_entries.async_reload(media_entry.entry_id)
    assert titles(media_entry.runtime_data.store.state) == {"Night Ferry"}
    # And so does a new start.
    assert await hass.config_entries.async_unload(media_entry.entry_id)
    del hass_storage[DOMAIN]
    await hass.config_entries.async_remove(media_entry.entry_id)
    new = MockConfigEntry(domain=DOMAIN)
    new.add_to_hass(hass)
    assert await hass.config_entries.async_setup(new.entry_id)
    await settle(hass)
    assert new.runtime_data.store.state == empty_state()
    assert len(hass.data["home_keeper_fake"]["tasks"]) == 1


@pytest.fixture
def slow_plan(monkeypatch) -> Iterator[tuple[threading.Event, threading.Event]]:
    """The plan of an import waits in its thread. Gives ``entered`` and ``gate``."""
    entered, gate, real = threading.Event(), threading.Event(), transfer.plan_import

    def plan(*args):
        entered.set()
        assert gate.wait(10)
        return real(*args)

    monkeypatch.setattr(transfer, "plan_import", plan)
    yield entered, gate
    gate.set()


DUSK = {"format": 1, "items": [{"id": "dusk", "title": "Dusk"}]}


async def test_a_change_during_the_plan_of_an_import(
    hass, hass_storage, media, home, call, slow_plan
) -> None:
    entered, gate = slow_plan
    done = hass.async_create_task(call("import_data", document=DUSK))
    await asyncio.to_thread(entered.wait, 10)
    change = hass.async_create_task(call("add_item", title="Dawn"))
    finished, _ = await asyncio.wait({change}, timeout=0.05)
    assert finished == set()
    gate.set()
    await asyncio.gather(done, change)
    assert titles(media.store.state) == {"Night Ferry", "Dusk", "Dawn"}
    assert hass_storage[DOMAIN]["data"] == media.store.state


@pytest.mark.parametrize("when", ["plan", "write"])
async def test_a_cancelled_import_is_a_full_import(
    hass, hass_storage, media, home, call, slow_plan, slow_disk, when
) -> None:
    events = async_capture_events(hass, f"{DOMAIN}_data_imported")
    entered, gate = slow_plan
    done = hass.async_create_task(call("import_data", document=DUSK))
    await asyncio.to_thread(entered.wait, 10)
    if when == "write":
        gate.set()
        await slow_disk.entered.wait()
    done.cancel()
    with pytest.raises(asyncio.CancelledError):
        await done
    # The next change waits for the import.
    change = hass.async_create_task(call("add_item", title="Dawn"))
    await asyncio.sleep(0.01)
    gate.set()
    slow_disk.gate.set()
    await change
    assert titles(media.store.state) == {"Night Ferry", "Dusk", "Dawn"}
    assert hass_storage[DOMAIN]["data"] == media.store.state
    assert len(events) == 1
