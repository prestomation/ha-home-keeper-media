"""Home Keeper Media beside the real Home Keeper Library.

It runs only with ``LIBRARY_SRC``, a checkout of the library (ci/test-with-library.sh).
Both integrations share the rooms and shelves of a home. These tests check that both
load in 1 Home Assistant, in each order, and that each one leaves the other alone.
"""

from __future__ import annotations

import pytest
from conftest import recheck
from ha_harness import MockConfigEntry
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import issue_registry as ir
from homeassistant.loader import async_get_integration

MEDIA = "home_keeper_media"
LIBRARY = "home_keeper_library"


async def _add(hass, domain: str) -> MockConfigEntry:
    entry = MockConfigEntry(domain=domain, title=domain)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


@pytest.mark.parametrize("order", [(MEDIA, LIBRARY), (LIBRARY, MEDIA)])
async def test_both_load_in_each_order(hass, hk_entry, order) -> None:
    entries = [await _add(hass, domain) for domain in order]
    await recheck(hass)
    assert [entry.state for entry in entries] == [ConfigEntryState.LOADED] * 2
    assert not [key for key in ir.async_get(hass).issues if key[0] == MEDIA]


async def test_the_library_keeps_its_services_when_media_unloads(
    hass, hk_entry
) -> None:
    await _add(hass, LIBRARY)
    before = set(hass.services.async_services().get(LIBRARY, {}))
    assert before
    media = await _add(hass, MEDIA)
    assert await hass.config_entries.async_unload(media.entry_id)
    assert set(hass.services.async_services()[LIBRARY]) == before


async def test_media_waits_for_the_library_at_start(hass) -> None:
    library = await async_get_integration(hass, LIBRARY)
    media = await async_get_integration(hass, MEDIA)
    assert library.domain in media.after_dependencies
