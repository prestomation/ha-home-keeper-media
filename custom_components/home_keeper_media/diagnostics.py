"""Diagnostics of Home Keeper Media: the entry version and the Home Keeper state."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from . import MediaConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: MediaConfigEntry
) -> dict[str, Any]:
    """The diagnostics of the config entry. ``home_keeper`` is ``ready`` or a reason."""
    return {
        "entry": {"version": entry.version, "minor_version": entry.minor_version},
        "home_keeper": entry.runtime_data.reason or "ready",
    }
