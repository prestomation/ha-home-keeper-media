"""The link to Home Keeper Library, with a fake library that can be slow or fail.

``with_library/test_together.py`` does the main flows with the real library.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any
from unittest.mock import patch

import pytest
from conftest import settle
from ha_harness import (
    MockConfigEntry,
    MockModule,
    async_fire_time_changed,
    mock_config_flow,
    mock_integration,
    mock_platform,
)
from homeassistant.config_entries import (
    ConfigEntryDisabler,
    ConfigEntryState,
    ConfigFlow,
)
from homeassistant.core import SupportsResponse, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.loader import IntegrationNotFound
from homeassistant.util import dt as dt_util

from custom_components.home_keeper_media import library as link_module
from custom_components.home_keeper_media import runner
from custom_components.home_keeper_media.const import (
    DOMAIN,
    LIBRARY_DOMAIN,
    SIGNAL_BOOKS,
)
from custom_components.home_keeper_media.library import LOST_DELAY
from custom_components.home_keeper_media.runner import RETRY_DELAY

WARNING = "Cannot use the rooms and shelves"


class LibraryFlow(ConfigFlow):
    """The flow that Home Assistant needs to load an entry."""


class FakeLibrary:
    """The place services of the library, with its replies and its events."""

    def __init__(self, hass) -> None:
        self.hass = hass
        self.rooms: list[dict[str, Any]] = []
        self.calls: list[str] = []
        self.error: Exception | None = None
        self.wait: asyncio.Event | None = None
        self.called = asyncio.Event()
        mock_integration(
            hass,
            MockModule(
                LIBRARY_DOMAIN,
                async_setup_entry=self._setup_entry,
                async_unload_entry=self._unload_entry,
            ),
            built_in=False,
        )
        mock_platform(hass, f"{LIBRARY_DOMAIN}.config_flow", None)
        self.entry = MockConfigEntry(domain=LIBRARY_DOMAIN)

    async def _setup_entry(self, _hass, _entry) -> bool:
        return True

    async def _unload_entry(self, _hass, _entry) -> bool:
        return True

    def register(self, *names: str) -> None:
        handlers = {
            "list_locations": self._list,
            "import_data": self._import,
            "add_room": self._add_room,
        }
        for name in names or handlers:
            self.hass.services.async_register(
                LIBRARY_DOMAIN,
                name,
                handlers[name],
                supports_response=SupportsResponse.OPTIONAL,
            )

    async def _answer(self, name: str) -> None:
        self.calls.append(name)
        self.called.set()
        if self.wait:
            await self.wait.wait()
        if self.error:
            raise self.error

    async def _list(self, _call) -> dict[str, Any]:
        await self._answer("list_locations")
        return {"rooms": self.rooms}

    async def _import(self, call) -> dict[str, Any]:
        await self._answer("import_data")
        document = call.data["document"]
        for room in document.get("rooms", []):
            self.rooms.append(room | {"bookcases": []})
        cases = {c["id"]: c for r in self.rooms for c in r["bookcases"]}
        for case in document.get("bookcases", []):
            cases[case["id"]] = case | {"shelves": []}
            (room,) = [r for r in self.rooms if r["id"] == case["room_id"]]
            room["bookcases"].append(cases[case["id"]])
        for shelf in document.get("shelves", []):
            rows = cases[shelf["bookcase_id"]]["shelves"]
            rows.append(shelf | {"order": len(rows)})
        self.fire("import_completed")
        return {"ok": True, "problems": []}

    async def _add_room(self, call) -> dict[str, Any]:
        await self._answer("add_room")
        room = self.room(call.data["name"])
        self.fire("room_added")
        return {"room": room}

    def room(self, name: str) -> dict[str, Any]:
        row = {"id": uuid.uuid4().hex, "name": name, "order": 0, "area_id": None}
        self.rooms.append(row | {"note": "", "bookcases": []})
        return self.rooms[-1]

    def fire(self, name: str) -> None:
        self.hass.bus.async_fire(f"{LIBRARY_DOMAIN}_{name}")

    async def start(self) -> None:
        """Add the entry of the library and load it."""
        self.register()
        self.entry.add_to_hass(self.hass)
        assert await self.hass.config_entries.async_setup(self.entry.entry_id)
        assert self.entry.state is ConfigEntryState.LOADED


@pytest.fixture
def library(hass) -> Iterator[FakeLibrary]:
    with mock_config_flow(LIBRARY_DOMAIN, LibraryFlow):
        yield FakeLibrary(hass)


@pytest.fixture
async def shared(hass, library, home, media) -> FakeLibrary:
    """The places of ``home`` are in the library."""
    await library.start()
    await settle(hass)
    assert media.library.status == "shared"
    library.calls.clear()
    return library


def names(media) -> set[str]:
    return {row["name"] for row in media.store.state["rooms"].values()}


async def later(hass, seconds: float) -> None:
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds))
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_the_library_comes_and_gets_the_places(hass, library, home, media, call):
    await library.start()
    await settle(hass)
    state = media.store.state
    assert state["shelf_owner"] == library.entry.entry_id
    assert library.rooms[0]["bookcases"][0]["shelves"][0]["id"] == home["shelf"]
    assert state["copies"][home["copy"]]["shelf_id"] == home["shelf"]
    # The loop ends: 2 reads for the merge, and 1 after the events of the import.
    assert library.calls == ["list_locations", "import_data"] + ["list_locations"] * 2
    await settle(hass)
    assert len(library.calls) == 4
    assert (await call("list_places"))["status"] == "shared"


async def test_a_change_in_the_library_comes_here_in_1_read(hass, shared, media):
    for name in ("Attic", "Cellar", "Porch"):
        shared.room(name)
        shared.fire("room_added")
    await settle(hass)
    assert names(media) == {"Den", "Attic", "Cellar", "Porch"}
    assert shared.calls == ["list_locations"]


async def test_a_change_here_goes_to_the_library(hass, shared, media, call) -> None:
    reply = await call("add_room", name="Attic")
    assert reply["room"]["name"] == "Attic"
    assert reply["room"]["id"] in media.store.state["rooms"]
    assert shared.calls == ["add_room", "list_locations"]
    # The core checks the call first.
    with pytest.raises(ServiceValidationError) as caught:
        await call("add_room", name="")
    assert caught.value.translation_key == "field_required"
    assert shared.calls.count("add_room") == 1


async def test_an_error_of_the_library_goes_to_the_caller(hass, shared, media, call):
    shared.error = ServiceValidationError("the library says no")
    with pytest.raises(ServiceValidationError, match="the library says no"):
        await call("add_room", name="Attic")
    assert names(media) == {"Den"}


@pytest.mark.allowed_log(WARNING, reason="a library that fails is the case")
async def test_a_library_that_fails_gets_a_new_try(
    hass, library, home, media, caplog
) -> None:
    library.error = HomeAssistantError("busy")
    await library.start()
    await settle(hass)
    assert library.calls == ["list_locations"]
    assert media.library.status == "own"
    await later(hass, RETRY_DELAY + 1)
    assert len(library.calls) == 2
    assert caplog.text.count(WARNING) == 1
    library.error = None
    await later(hass, RETRY_DELAY + 1)
    await settle(hass)
    assert media.library.status == "shared"


@pytest.mark.allowed_log(WARNING, reason="a library that fails is the case")
@pytest.mark.parametrize("rooms", [None, [{"id": "a"}], "x", [{"name": "A"}]])
async def test_a_reply_with_another_shape_changes_nothing(
    hass, library, home, media, rooms
) -> None:
    library.rooms = rooms
    before = media.store.state
    await library.start()
    await settle(hass)
    assert media.store.state is before


@pytest.mark.allowed_log(WARNING, reason="a slow library is the case")
async def test_a_slow_library_stops_nothing(hass, library, home, media, call) -> None:
    library.wait = asyncio.Event()
    await library.start()
    with patch.object(runner, "CALL_TIMEOUT", 0.01):
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
        async with asyncio.timeout(5):
            await library.called.wait()
        # The places are own places until the library answers.
        assert (await call("add_room", name="Attic"))["room"]["name"] == "Attic"
        await hass.async_block_till_done(wait_background_tasks=True)
    assert media.library.status == "own"
    library.wait.set()
    await later(hass, RETRY_DELAY + 1)
    await settle(hass)
    assert {room["name"] for room in library.rooms} == {"Den", "Attic"}


async def test_an_unload_during_a_slow_call(hass, library, home, media_entry) -> None:
    library.wait = asyncio.Event()
    await library.start()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
    # The call is in a background task, so Home Assistant does not wait for it.
    async with asyncio.timeout(5):
        await library.called.wait()
    store = media_entry.runtime_data.store
    assert await hass.config_entries.async_unload(media_entry.entry_id)
    library.wait.set()
    await settle(hass)
    assert store.state["shelf_owner"] is None
    library.fire("room_added")
    await settle(hass)
    assert library.calls == ["list_locations"]


async def test_a_disabled_library_gives_the_places_back(hass, shared, media, call):
    await hass.config_entries.async_set_disabled_by(
        shared.entry.entry_id, ConfigEntryDisabler.USER
    )
    await settle(hass)
    assert media.library.status == "own"
    assert names(media) == {"Den"}
    assert (await call("add_room", name="Attic"))["room"]
    await hass.config_entries.async_set_disabled_by(shared.entry.entry_id, None)
    await settle(hass)
    assert media.library.status == "shared"
    assert {room["name"] for room in shared.rooms} == {"Den", "Attic"}


async def test_a_removed_library_gives_the_places_back(hass, shared, media):
    assert await hass.config_entries.async_remove(shared.entry.entry_id)
    await settle(hass)
    assert media.library.status == "own"
    assert names(media) == {"Den"}


async def test_a_library_without_its_files_gives_the_places_back(hass, shared, media):
    assert await hass.config_entries.async_unload(shared.entry.entry_id)
    with patch.object(
        link_module,
        "async_get_integration",
        side_effect=IntegrationNotFound(LIBRARY_DOMAIN),
    ):
        await settle(hass)
    assert media.library.status == "own"


async def test_a_reload_of_the_library_keeps_the_copy(hass, shared, media, call):
    before = media.store.state
    assert await hass.config_entries.async_unload(shared.entry.entry_id)
    await settle(hass)
    assert media.library.status == "waiting"
    assert media.store.state is before
    with pytest.raises(ServiceValidationError) as caught:
        await call("add_room", name="Attic")
    assert caught.value.translation_key == "places_shared"
    # Other changes work.
    assert (await call("add_item", title="Dusk"))["item"]["title"] == "Dusk"
    assert await hass.config_entries.async_setup(shared.entry.entry_id)
    await settle(hass)
    assert media.library.status == "shared"


async def test_a_library_that_lost_its_data_gets_the_places_back(
    hass, shared, home, media, monkeypatch
) -> None:
    """Home Assistant starts it with no data after damage to its file."""
    before, now = media.store.state, 1000.0
    monkeypatch.setattr(link_module, "monotonic", lambda: now)
    shared.rooms.clear()
    assert await hass.config_entries.async_reload(shared.entry.entry_id)
    await settle(hass)
    # It can also be a deletion, and its event comes later.
    assert (shared.rooms, media.store.state) == ([], before)
    now += LOST_DELAY
    await later(hass, LOST_DELAY + 1)
    await settle(hass)
    assert media.library.status == "shared"
    assert media.store.state is before
    assert shared.rooms[0]["bookcases"][0]["shelves"][0]["id"] == home["shelf"]


async def test_a_deletion_that_the_library_still_saves(
    hass, shared, home, media
) -> None:
    """The library gives the new places before it fires the event."""
    shared.rooms.clear()
    await media.library._runner.async_run()
    shared.fire("room_removed")
    await settle(hass)
    assert media.store.state["rooms"] == {}
    assert shared.rooms == []


async def test_a_deletion_during_the_read(hass, shared, home, media) -> None:
    shared.called.clear()
    shared.wait = asyncio.Event()
    run = hass.async_create_task(media.library._runner.async_run())
    await shared.called.wait()
    shared.rooms.clear()
    shared.fire("room_removed")
    shared.wait.set()
    await run
    assert media.store.state["rooms"] == {}


@pytest.mark.allowed_log(WARNING, reason="a library that fails is the case")
@pytest.mark.parametrize("fails", [False, True])
async def test_the_last_room_that_the_library_deletes(
    hass, shared, home, media, fails
) -> None:
    shared.rooms.clear()
    if fails:
        shared.error = HomeAssistantError("busy")
    shared.fire("room_removed")
    await settle(hass)
    shared.error = None
    await later(hass, RETRY_DELAY + 1)
    assert media.store.state["rooms"] == {}
    assert media.store.state["copies"][home["copy"]]["shelf_id"] is None
    assert shared.rooms == []


async def test_an_old_library_leaves_the_places_here(hass, library, home, media):
    library.register("list_locations")
    library.entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(library.entry.entry_id)
    await settle(hass)
    assert media.library.status == "own"
    assert library.calls == []


async def test_an_import_with_a_new_place_is_merged(hass, shared, media, call) -> None:
    data = {"format": 1, "rooms": [{"id": uuid.uuid4().hex, "name": "Attic"}]}
    assert (await call("import_data", document=data))["ok"]
    await settle(hass)
    assert media.library.status == "shared"
    assert {room["name"] for room in shared.rooms} == {"Den", "Attic"}


async def test_the_library_is_there_first(hass, library, hk_entry) -> None:
    library.room("Attic")
    await library.start()
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert library.calls == []
    await settle(hass)
    assert names(entry.runtime_data) == {"Attic"}
    assert library.calls == ["list_locations"]


@pytest.mark.allowed_log(WARNING, reason="an import that fails is the case")
async def test_an_import_that_adds_nothing_ends(hass, library, home, media) -> None:
    async def nothing(_call):
        library.calls.append("import_data")
        return {"ok": True, "problems": []}

    await library.start()
    hass.services.async_register(
        LIBRARY_DOMAIN, "import_data", nothing, supports_response="optional"
    )
    await settle(hass)
    assert library.calls.count("import_data") == link_module.MERGE_ROUNDS
    assert media.library.status == "own"


async def test_the_books_on_a_shelf(hass, shared, home, media, call) -> None:
    told = []
    async_dispatcher_connect(hass, SIGNAL_BOOKS, callback(lambda: told.append(1)))
    shelf = shared.rooms[0]["bookcases"][0]["shelves"][0]
    assert "library_books" not in str(await call("list_places"))
    shelf["books"] = 4
    for name in ("copy_added", "copy_moved", "copy_updated", "copy_removed"):
        shared.fire(name)
    await settle(hass)
    assert media.library.books == {home["shelf"]: 4}
    assert (shared.calls, told) == (["list_locations"], [1])
    # The same number tells nobody, and the document does not have it.
    before = media.store.state
    shared.fire("copy_updated")
    await settle(hass)
    assert told == [1]
    assert media.store.state is before
    for name in ("book_removed", "import_completed", "data_imported"):
        shelf["books"] += 1
        shared.fire(name)
        await settle(hass)
    assert media.library.books == {home["shelf"]: 7}


@pytest.mark.parametrize("books", [None, "4", [1]])
async def test_a_wrong_number_of_books_is_no_number(hass, shared, media, books) -> None:
    shared.rooms[0]["bookcases"][0]["shelves"][0]["books"] = books
    shared.fire("copy_added")
    await settle(hass)
    assert media.library.books == {}


@pytest.mark.parametrize("late", [False, True])
async def test_a_library_that_needs_long_for_a_change(
    hass, shared, home, media, call, late
) -> None:
    """The user gets an error, and then sees what the library has."""
    gate, work = asyncio.Event(), []

    async def change() -> None:
        if late:
            await gate.wait()
            shared.room("Attic")
            shared.fire("room_added")
        else:
            # The library stops before its event and its answer.
            shared.room("Attic")
            await gate.wait()

    async def handler(_call) -> None:
        # As in the library, the change goes on without its caller.
        work.append(hass.loop.create_task(change()))
        await asyncio.shield(work[0])

    hass.services.async_register(
        LIBRARY_DOMAIN, "add_room", handler, supports_response="optional"
    )
    with (
        patch.object(runner, "CALL_TIMEOUT", 0.01),
        pytest.raises(HomeAssistantError) as caught,
    ):
        await call("add_room", name="Attic")
    assert caught.value.translation_key == "library_slow"
    if late:
        await settle(hass)
        assert names(media) == {"Den"}
        gate.set()
    await settle(hass)
    assert names(media) == {"Den", "Attic"}
    gate.set()
    await work[0]
