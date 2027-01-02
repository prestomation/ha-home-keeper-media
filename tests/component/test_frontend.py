"""The Media tab in Home Keeper, the companion row, and the card for each dashboard."""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
import voluptuous as vol
from conftest import recheck
from ha_harness import MockConfigEntry
from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL
from homeassistant.components.lovelace.const import LOVELACE_DATA
from homeassistant.core import callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from custom_components.home_keeper_media import card, frontend_assets, home_keeper
from custom_components.home_keeper_media.const import DOMAIN, SIGNAL_TAB

PANEL_TABS = "custom_components.home_keeper.panel_tabs"
CARD = re.compile(r"/home_keeper_media_static/media-card\.js\?v=([0-9a-f]{12}|missing)")


def tabs(hass) -> list:
    registry = hass.data.get("home_keeper_panel_tabs")
    return registry.tabs() if registry else []


def companions(hass) -> dict:
    return hass.data["home_keeper_fake"]["companions"]


async def test_the_tab_is_in_home_keeper(hass, hk_entry, media_entry) -> None:
    (tab,) = tabs(hass)
    assert (tab.companion, tab.id) == (DOMAIN, "media")
    assert tab.element == "home-keeper-media-tab"
    assert (tab.icon, tab.order, tab.host_api) == ("mdi:movie-open", 51, 1)
    assert re.fullmatch(
        r"/home_keeper_media_static/media-tab\.js\?v=([0-9a-f]{12}|missing)",
        tab.module_url,
    )
    locales = Path(frontend_assets.__file__).parent / "translations"
    assert set(tab.titles) == {path.stem for path in locales.glob("*.json")}
    assert (tab.titles["en"], tab.titles["de"]) == ("Media", "Medien")
    assert media_entry.runtime_data.home_keeper.has_tab


async def test_an_unload_takes_the_tab_away(hass, hk_entry, media_entry) -> None:
    assert await hass.config_entries.async_unload(media_entry.entry_id)
    assert tabs(hass) == []
    assert await hass.config_entries.async_setup(media_entry.entry_id)
    await hass.async_block_till_done()
    assert len(tabs(hass)) == 1


async def test_the_tab_follows_home_keeper(hass, hk_entry, media_entry) -> None:
    link = media_entry.runtime_data.home_keeper
    assert await hass.config_entries.async_unload(hk_entry.entry_id)
    await recheck(hass)
    assert tabs(hass) == [] and not link.has_tab
    assert await hass.config_entries.async_setup(hk_entry.entry_id)
    await recheck(hass)
    assert len(tabs(hass)) == 1 and link.has_tab


async def test_a_link_to_the_tab_needs_a_tab_that_shows(
    hass, hk_entry, media_entry
) -> None:
    """The card has a link only while the tab is there and not turned off."""
    link = media_entry.runtime_data.home_keeper
    told: list[bool] = []
    told_now = callback(lambda: told.append(link.shows_tab))
    async_dispatcher_connect(hass, SIGNAL_TAB, told_now)
    assert link.shows_tab
    for hidden in (["library", "media"], ["library"]):
        options = {"hidden_panel_tabs": hidden}
        hass.config_entries.async_update_entry(hk_entry, options=options)
        await recheck(hass)
    assert await hass.config_entries.async_unload(hk_entry.entry_id)
    await recheck(hass)
    await link.async_refresh()
    assert told == [False, True, False]


async def test_the_tab_comes_back_after_home_keeper_forgets_it(
    hass, hk_entry, media_entry
) -> None:
    hass.data.pop("home_keeper_panel_tabs")
    assert await hass.config_entries.async_reload(hk_entry.entry_id)
    await recheck(hass)
    assert len(tabs(hass)) == 1


async def test_an_old_home_keeper_gives_a_repair_issue_and_no_tab(
    hass, hk_entry, media_entry, monkeypatch
) -> None:
    monkeypatch.setitem(sys.modules, PANEL_TABS, None)
    await media_entry.runtime_data.home_keeper.async_refresh()
    issue = ir.async_get(hass).async_get_issue(DOMAIN, "home_keeper_too_old")
    assert issue is not None and issue.translation_placeholders == {}
    assert tabs(hass) == []
    monkeypatch.delitem(sys.modules, PANEL_TABS)
    await media_entry.runtime_data.home_keeper.async_refresh()
    assert not ir.async_get(hass).async_get_issue(DOMAIN, "home_keeper_too_old")
    assert len(tabs(hass)) == 1


async def test_an_unload_during_the_check_adds_no_tab(
    hass, hk_entry, media_entry
) -> None:
    link = media_entry.runtime_data.home_keeper
    real = frontend_assets.async_panel_texts

    async def unload_first(hass, key):
        await hass.config_entries.async_unload(media_entry.entry_id)
        return await real(hass, key)

    with patch.object(home_keeper, "async_panel_texts", unload_first):
        await link.async_refresh()
    assert tabs(hass) == []


@pytest.mark.allowed_log(
    "refused the Media tab", reason="the test makes Home Keeper refuse it"
)
async def test_a_refused_tab_stops_nothing(hass, hk_entry) -> None:
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    with patch(f"{PANEL_TABS}.async_register_panel_tab", side_effect=ValueError("no")):
        assert await hass.config_entries.async_setup(entry.entry_id)
    assert not entry.runtime_data.home_keeper.has_tab


async def test_the_companion_row(hass, hk_entry, media_entry) -> None:
    assert companions(hass)[DOMAIN] == {
        "domain": DOMAIN,
        "name": "Home Keeper Media",
        "icon": "mdi:movie-open",
        "description": (
            "Movies and other media, with their shelves, loans and wishlists."
        ),
        "config_entry_id": media_entry.entry_id,
        "docs_url": "https://github.com/prestomation/ha-home-keeper-media",
    }
    companions(hass).clear()
    hass.config.language = "de"
    assert await hass.config_entries.async_reload(hk_entry.entry_id)
    await hass.async_block_till_done()
    assert companions(hass)[DOMAIN]["description"].startswith("Filme und andere")


async def test_the_companion_row_is_optional(hass, hk_entry, media_entry) -> None:
    async def never(_call) -> None:
        raise AssertionError("the schema refuses the data first")

    hass.services.async_register(
        "home_keeper", "register_companion", never, schema=vol.Schema({})
    )
    await home_keeper.async_register_companion(hass, media_entry)
    hass.services.async_remove("home_keeper", "register_companion")
    await home_keeper.async_register_companion(hass, media_entry)


def resources(hass) -> list[dict]:
    rows = hass.data[LOVELACE_DATA].resources.async_items()
    return [row for row in rows if "media-card.js" in str(row.get("url"))]


def modules(hass) -> list[str]:
    urls = hass.data[DATA_EXTRA_MODULE_URL].urls
    return [url for url in urls if "media-card.js" in url]


async def test_the_card_is_1_resource_and_needs_no_home_keeper(
    hass, media_entry
) -> None:
    """Both ways at the same time would be a race (card.py)."""
    (row,) = resources(hass)
    assert row["type"] == "module" and CARD.fullmatch(row["url"])
    assert modules(hass) == []
    assert await hass.config_entries.async_reload(media_entry.entry_id)
    await hass.async_block_till_done()
    assert resources(hass) == [row]
    assert await hass.config_entries.async_remove(media_entry.entry_id)
    await hass.async_block_till_done()
    assert resources(hass) == []
    again = MockConfigEntry(domain=DOMAIN)
    again.add_to_hass(hass)
    assert await hass.config_entries.async_setup(again.entry_id)
    await hass.async_block_till_done()
    assert len(resources(hass)) == 1


async def test_the_card_is_a_module_when_the_resources_are_yaml(
    hass, monkeypatch
) -> None:
    monkeypatch.setattr(card, "_storage_resources", lambda hass: None)
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    (url,) = modules(hass)
    assert CARD.fullmatch(url)
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert modules(hass) == []


@pytest.mark.allowed_log(
    "Could not register the media card", reason="the test makes the write fail"
)
async def test_the_card_is_a_module_when_the_resource_fails(hass) -> None:
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    with patch.object(card, "_async_sync_resource", side_effect=OSError("disk")):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert len(modules(hass)) == 1


async def test_the_resource_mode_of_each_home_assistant(hass) -> None:
    """Home Assistant before 2026.2 has only ``mode``."""
    rows = object()
    for data, found in (
        ({"mode": "storage"}, rows),
        ({"mode": "yaml"}, None),
        ({"mode": "yaml", "resource_mode": "storage"}, rows),
    ):
        hass.data[LOVELACE_DATA] = SimpleNamespace(resources=rows, **data)
        assert card._storage_resources(hass) is found


def test_the_bundle_url_has_the_hash_of_the_file(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(frontend_assets, "DIST_DIR", tmp_path)
    assert frontend_assets._bundle_url("a.js").endswith("/a.js?v=missing")
    (tmp_path / "a.js").write_text("1")
    first = frontend_assets._bundle_url("a.js")
    (tmp_path / "a.js").write_text("2")
    assert first != frontend_assets._bundle_url("a.js")


def test_each_language_has_a_short_title() -> None:
    """Home Keeper permits 50 characters."""
    locales = Path(frontend_assets.__file__).parent / "translations"
    for path in locales.glob("*.json"):
        texts = json.loads(path.read_text())["selector"]["panel"]["options"]
        assert 0 < len(texts["tab"]) <= 50
