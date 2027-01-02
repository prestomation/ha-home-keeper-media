"""Setup, unload, the repair issue for Home Keeper, and the diagnostics."""

from __future__ import annotations

import asyncio
from unittest.mock import patch

from conftest import recheck
from ha_harness import MockConfigEntry
from homeassistant.config_entries import ConfigEntryDisabler, ConfigEntryState
from homeassistant.helpers import issue_registry as ir
from homeassistant.loader import IntegrationNotFound

from custom_components.home_keeper_media.const import DOMAIN, HOME_KEEPER_INSTALL_URL
from custom_components.home_keeper_media.core.models import MAP_SECTIONS
from custom_components.home_keeper_media.diagnostics import (
    async_get_config_entry_diagnostics,
)


def issues(hass) -> set[str]:
    return {
        issue_id
        for (domain, issue_id), issue in ir.async_get(hass).issues.items()
        if domain == DOMAIN and issue.active
    }


async def test_setup_with_home_keeper_shows_no_issue(
    hass, hk_entry, media_entry
) -> None:
    assert media_entry.state is ConfigEntryState.LOADED
    assert media_entry.runtime_data.home_keeper.reason is None
    assert issues(hass) == set()


async def test_setup_without_a_home_keeper_entry_loads_and_shows_the_issue(
    hass, media_entry
) -> None:
    assert media_entry.state is ConfigEntryState.LOADED
    assert issues(hass) == {"home_keeper_not_set_up"}
    issue = ir.async_get(hass).async_get_issue(DOMAIN, "home_keeper_not_set_up")
    assert issue.translation_key == "home_keeper_not_set_up"
    assert issue.severity is ir.IssueSeverity.WARNING
    assert issue.learn_more_url == HOME_KEEPER_INSTALL_URL
    assert not issue.is_fixable and not issue.is_persistent


async def test_setup_without_home_keeper_shows_the_link(hass) -> None:
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    with patch(
        "custom_components.home_keeper_media.home_keeper.async_get_integration",
        side_effect=IntegrationNotFound("home_keeper"),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert issues(hass) == {"home_keeper_missing"}
    issue = ir.async_get(hass).async_get_issue(DOMAIN, "home_keeper_missing")
    assert issue.translation_placeholders == {"url": HOME_KEEPER_INSTALL_URL}


async def test_the_issue_goes_when_home_keeper_loads(hass, media_entry) -> None:
    hk = MockConfigEntry(domain="home_keeper", title="Home Keeper")
    hk.add_to_hass(hass)
    assert await hass.config_entries.async_setup(hk.entry_id)
    await recheck(hass)
    assert issues(hass) == set()
    assert media_entry.runtime_data.home_keeper.reason is None


async def test_the_issue_comes_when_home_keeper_is_disabled(
    hass, hk_entry, media_entry
) -> None:
    await hass.config_entries.async_set_disabled_by(
        hk_entry.entry_id, ConfigEntryDisabler.USER
    )
    await recheck(hass)
    assert issues(hass) == {"home_keeper_not_set_up"}


async def test_a_reload_of_home_keeper_shows_no_issue(
    hass, hk_entry, media_entry
) -> None:
    seen = []
    hass.bus.async_listen(
        ir.EVENT_REPAIRS_ISSUE_REGISTRY_UPDATED, lambda event: seen.append(event.data)
    )
    assert await hass.config_entries.async_reload(hk_entry.entry_id)
    await recheck(hass)
    assert seen == []
    assert media_entry.runtime_data.home_keeper.reason is None


async def test_a_change_of_another_entry_starts_no_check(hass, media_entry) -> None:
    with patch("custom_components.home_keeper_media.home_keeper.async_check") as check:
        MockConfigEntry(domain="other").add_to_hass(hass)
        await recheck(hass)
    check.assert_not_called()


async def test_unload_deletes_the_issue_and_stops_the_check(hass, media_entry) -> None:
    hk = MockConfigEntry(domain="home_keeper")
    hk.add_to_hass(hass)
    await hass.config_entries.async_setup(hk.entry_id)
    assert await hass.config_entries.async_unload(media_entry.entry_id)
    assert media_entry.state is ConfigEntryState.NOT_LOADED
    assert issues(hass) == set()
    with patch("custom_components.home_keeper_media.home_keeper.async_check") as check:
        await recheck(hass)
    check.assert_not_called()


async def test_a_check_that_ends_after_the_unload_shows_no_issue(
    hass, media_entry
) -> None:
    go = asyncio.Event()

    async def slow(_hass):
        await go.wait()
        return "home_keeper_missing"

    link = media_entry.runtime_data.home_keeper
    with patch("custom_components.home_keeper_media.home_keeper.async_check", slow):
        check = hass.async_create_task(link.async_refresh())
        await asyncio.sleep(0)
        assert await hass.config_entries.async_unload(media_entry.entry_id)
        go.set()
        await check
    assert issues(hass) == set()


async def test_remove_leaves_no_issue(hass, media_entry) -> None:
    assert await hass.config_entries.async_remove(media_entry.entry_id)
    await hass.async_block_till_done()
    assert issues(hass) == set()


async def test_diagnostics_say_what_home_keeper_is(hass, media_entry) -> None:
    data = await async_get_config_entry_diagnostics(hass, media_entry)
    assert data == {
        "entry": {"version": 1, "minor_version": 1},
        "home_keeper": "home_keeper_not_set_up",
        "library": "own",
        "lookup": {"status": "no_key", "links": 0, "with_content": 0},
        "format": 1,
        "counts": dict.fromkeys(MAP_SECTIONS, 0),
    }
    MockConfigEntry(domain="home_keeper").add_to_hass(hass)
    hk = hass.config_entries.async_entries("home_keeper")[0]
    assert await hass.config_entries.async_setup(hk.entry_id)
    await recheck(hass)
    data = await async_get_config_entry_diagnostics(hass, media_entry)
    assert data["home_keeper"] == "ready"
