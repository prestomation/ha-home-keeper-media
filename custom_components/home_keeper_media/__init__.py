"""Home Keeper Media: the movies and other media of a home, for Home Keeper.

The integration loads from 1 config entry. It follows Home Keeper and shows a repair
issue while Home Keeper is not ready.
"""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .home_keeper import HomeKeeperLink

type MediaConfigEntry = ConfigEntry[HomeKeeperLink]


async def async_setup_entry(hass: HomeAssistant, entry: MediaConfigEntry) -> bool:
    """Set up Home Keeper Media from its config entry."""
    link = HomeKeeperLink(hass, entry)
    entry.runtime_data = link
    await link.async_start()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: MediaConfigEntry) -> bool:
    """Unload the config entry. The link stops through ``entry.async_on_unload``."""
    return True
