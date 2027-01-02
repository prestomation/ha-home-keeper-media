"""The config flow of Home Keeper Media: 1 step that the user confirms.

The manifest sets ``single_config_entry``, so Home Assistant permits 1 config entry. The
flow checks Home Keeper first, and stops with the reason when it is not ready.
"""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult

from .const import DOMAIN
from .home_keeper import async_check, placeholders

NAME = "Home Keeper Media"


class MediaConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add the config entry."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Check Home Keeper, then let the user confirm."""
        if (reason := await async_check(self.hass)) is not None:
            return self.async_abort(
                reason=reason, description_placeholders=placeholders(reason)
            )
        if user_input is None:
            return self.async_show_form(step_id="user")
        return self.async_create_entry(title=NAME, data={})
