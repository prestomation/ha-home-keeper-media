"""Books and media on 1 shelf: each integration shows the number of the other.

The library has this from 0.5.0. With an older one, the last test here runs alone.
"""

from __future__ import annotations

import importlib
import json
import os
import re
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from conftest import settle
from ha_harness import MockConfigEntry
from homeassistant.config_entries import ConfigEntryDisabler
from homeassistant.exceptions import HomeAssistantError

from custom_components.home_keeper_media.const import DOMAIN, LIBRARY_DOMAIN
from custom_components.home_keeper_media.shelf_items import MODULE, SHELF_PATH


def _shelf_users() -> ModuleType | None:
    try:
        return importlib.import_module(MODULE)
    except ImportError:
        return None


new_library = pytest.mark.skipif(
    _shelf_users() is None, reason="this library does not count the items of others"
)


async def _ask(hass, service: str, **data: Any) -> Any:
    return await hass.services.async_call(
        LIBRARY_DOMAIN, service, data, blocking=True, return_response=True
    )


@pytest.fixture
async def library(hass, home, media):
    entry = MockConfigEntry(domain=LIBRARY_DOMAIN, title=LIBRARY_DOMAIN)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await settle(hass)
    return entry


@pytest.fixture
async def book(hass, library, home) -> dict[str, str]:
    """A book with 1 copy on the shelf of the movie."""
    row = (await _ask(hass, "add_book", title="The Lighthouse"))["book"]
    copy = await _ask(hass, "add_copy", book_id=row["id"], shelf_id=home["shelf"])
    await settle(hass)
    return {"book": row["id"], "copy": copy["copy"]["id"]}


def _shelves(reply: dict[str, Any], field: str) -> dict[str, Any]:
    return {
        shelf["name"]: shelf.get(field)
        for room in reply["rooms"]
        for case in room["bookcases"]
        for shelf in case["shelves"]
    }


@new_library
async def test_the_library_counts_the_items(hass, library, home, call) -> None:
    async def items() -> dict[str, Any]:
        return _shelves(await _ask(hass, "list_locations"), "other_items")

    row = {"domain": DOMAIN, "name": "Home Keeper Media", "count": 1}
    assert await items() == {"Top": [row], "Low": []}
    # 2 copies of 1 item are 1 item.
    await call("add_copy", item_id=home["item"], shelf_id=home["shelf"])
    assert await items() == {"Top": [row], "Low": []}
    await call("add_item", title="Dusk", copy={"shelf_id": home["shelf"]})
    assert await items() == {"Top": [row | {"count": 2}], "Low": []}
    (user,) = _shelf_users().registry(hass).rows()
    assert user["shelf_path"] == SHELF_PATH


@new_library
async def test_a_batch_tells_the_library_1_time(hass, library, home, call) -> None:
    told = []
    _shelf_users().registry(hass).on_change = lambda: told.append(1)
    for title in ("Dusk", "Dawn", "Noon"):
        await call("add_item", title=title, copy={"shelf_id": home["low"]})
    await settle(hass)
    assert told == [1]
    await call("update_copy", copy_id=home["copy"], note="a note")
    await settle(hass)
    assert told == [1]


@new_library
async def test_an_unload_takes_the_items_away(hass, library, media_entry) -> None:
    registry = _shelf_users().registry(hass)
    assert len(registry.rows()) == 1
    assert await hass.config_entries.async_reload(media_entry.entry_id)
    await settle(hass)
    assert len(registry.rows()) == 1
    assert await hass.config_entries.async_unload(media_entry.entry_id)
    assert registry.rows() == []


@new_library
async def test_a_book_that_moves(hass, book, home, media, call, sam) -> None:
    async def books() -> dict[str, Any]:
        # A user who is not an admin reads the numbers too.
        return _shelves(await call("list_places", sam), "library_books")

    assert await books() == {"Top": 1, "Low": 0}
    await _ask(hass, "move_copy", copy_id=book["copy"], shelf_id=home["low"])
    await settle(hass)
    assert await books() == {"Top": 0, "Low": 1}
    assert "library_books" not in json.dumps(media.store.state)
    await _ask(hass, "delete_book", book_id=book["book"])
    await settle(hass)
    assert await books() == {"Top": 0, "Low": 0}


@new_library
async def test_the_open_tab_reads_again(
    hass, book, home, sam, hass_ws_client, hass_read_only_access_token
) -> None:
    client = await hass_ws_client(hass, hass_read_only_access_token)
    await client.send_json_auto_id({"type": f"{DOMAIN}/subscribe"})
    assert (await client.receive_json())["success"]
    await _ask(hass, "move_copy", copy_id=book["copy"], shelf_id=home["low"])
    await settle(hass)
    assert (await client.receive_json())["event"] == {"type": "changed"}
    await client.send_json_auto_id({"type": f"{DOMAIN}/get_state"})
    places = (await client.receive_json())["result"]["places"]
    assert _shelves(places, "library_books") == {"Top": 0, "Low": 1}


@new_library
@pytest.mark.parametrize("end", ["disable", "remove"])
async def test_the_numbers_go_with_the_library(
    hass, library, book, media, call, end
) -> None:
    if end == "disable":
        await hass.config_entries.async_set_disabled_by(
            library.entry_id, ConfigEntryDisabler.USER
        )
    else:
        assert await hass.config_entries.async_remove(library.entry_id)
    await settle(hass)
    places = await call("list_places")
    assert places["status"] == "own"
    assert _shelves(places, "library_books") == {"Top": None, "Low": None}


@new_library
async def test_a_shelf_with_books_is_not_empty(hass, book, home, media, call) -> None:
    await call("delete_copy", copy_id=home["copy"])
    with pytest.raises(HomeAssistantError):
        await call("delete_shelf", shelf_id=home["shelf"])
    assert home["shelf"] in media.store.state["shelves"]


@new_library
async def test_the_library_asks_before_it_deletes_a_shelf_with_items(
    hass, library, home
) -> None:
    with pytest.raises(HomeAssistantError) as caught:
        await _ask(hass, "delete_shelf", shelf_id=home["shelf"])
    assert caught.value.translation_key == "shelf_has_other_items"


async def test_each_library_shares_its_places(hass, book, media, call) -> None:
    """An older library gives no numbers, and the log check finds no error."""
    places = await call("list_places")
    assert places["status"] == "shared"
    if _shelf_users() is None:
        assert _shelves(places, "library_books") == {"Top": None, "Low": None}


def test_the_links_to_the_library_go_to_its_pages() -> None:
    """The addresses in this frontend, and the router of the library."""
    here = (
        Path(__file__).parents[3] / "custom_components/home_keeper_media/frontend/src"
    )
    there = Path(os.environ["LIBRARY_SRC"]) / "custom_components/home_keeper_library"
    tab = re.search(r'^TAB_ID.*= "(.+)"$', (there / "const.py").read_text(), re.M)
    assert tab
    markup = (here / "markup.ts").read_text()
    assert f"LIBRARY_BASE = '/home-keeper/{tab[1]}';" in markup
    router = (there / "frontend/src/utils.ts").read_text()
    assert "`${LIBRARY_BASE}/books;shelf=${" in markup
    filters = re.search(r"^  books: \[(.+)\],$", router, re.M)
    assert filters
    assert "'shelf'" in filters[1]
    assert "`${LIBRARY_BASE}/shelves${" in (here / "tab-shelves.ts").read_text()
    assert "head === 'shelves'" in router
