"""Diagnostics of Home Keeper Media: versions, states and counts, with no titles."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from .core import content
from .core.models import MAP_SECTIONS
from .runtime import MediaConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: MediaConfigEntry
) -> dict[str, Any]:
    """The diagnostics of the config entry. ``home_keeper`` is ``ready`` or a reason."""
    data = entry.runtime_data
    state = data.store.state
    return {
        "entry": {"version": entry.version, "minor_version": entry.minor_version},
        "home_keeper": data.home_keeper.reason or "ready",
        "library": data.library.status,
        "lookup": {
            "status": data.lookups.status,
            "links": sum(
                content.ref_of(i) is not None for i in state["items"].values()
            ),
            "with_content": sum(
                bool(row["at"])
                for row in state["local"].get(content.LOCAL, {}).values()
            ),
        },
        "format": state["format"],
        "counts": {name: len(state[name]) for name in MAP_SECTIONS},
    }
