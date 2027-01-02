"""A small fake of Home Keeper for the component tier: a config entry and no more.

The real Home Keeper has its own storage, frontend and entity platforms, which make each
test slower. The Docker tier runs the integration beside the real one.
"""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Load the entry."""
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload the entry."""
    return True
