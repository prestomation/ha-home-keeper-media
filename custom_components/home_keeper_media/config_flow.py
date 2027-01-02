"""The config flow of Home Keeper Media.

The first step has nothing to fill in. The manifest sets ``single_config_entry``, so
Home Assistant permits 1 config entry. The flow checks Home Keeper first, and stops with
the reason when it is not ready.

The read access token of TMDB comes in through ``reconfigure``, and through ``reauth``
after TMDB refuses it. Each step asks TMDB before it stores a token. A form never shows
a token that is stored. Without a token, all but the title search works.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    SOURCE_REAUTH,
    ConfigEntry,
    ConfigEntryState,
    ConfigFlow,
    ConfigFlowResult,
)
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import CONF_TMDB_TOKEN, DOMAIN, NAME, TMDB_TOKEN_URL
from .core import tmdb
from .core.fields import MediaError
from .home_keeper import async_check, placeholders
from .tmdb_client import TmdbClient

_TOKEN_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_TMDB_TOKEN): TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        )
    }
)


class MediaConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add the config entry, and change the token of TMDB."""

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

    async def async_step_reconfigure(
        self, _user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a token. If there is one, the user can also remove it."""
        if CONF_TMDB_TOKEN in self._get_reconfigure_entry().data:
            return self.async_show_menu(
                step_id="reconfigure", menu_options=["token", "remove_token"]
            )
        return await self.async_step_token()

    async def async_step_token(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Take a first token or a new one."""
        entry = self._get_reconfigure_entry()
        return await self._async_take_token("token", entry, user_input)

    async def async_step_remove_token(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Remove the token, after the user confirms."""
        if user_input is None:
            return self.async_show_form(step_id="remove_token")
        return self._store(self._get_reconfigure_entry(), None, "token_removed")

    async def async_step_reauth(
        self, _entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Start here after TMDB refused the token."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Take a new token."""
        entry = self._get_reauth_entry()
        return await self._async_take_token("reauth_confirm", entry, user_input)

    async def _async_take_token(
        self, step_id: str, entry: ConfigEntry, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        errors = {}
        if user_input is not None:
            token = user_input[CONF_TMDB_TOKEN].strip()
            if (error := await self._async_check(token)) is None:
                return self._store(entry, token, "token_saved")
            errors[CONF_TMDB_TOKEN] = error
        return self.async_show_form(
            step_id=step_id,
            data_schema=_TOKEN_SCHEMA,
            errors=errors,
            description_placeholders={"url": TMDB_TOKEN_URL},
        )

    async def _async_check(self, token: str) -> str | None:
        """The key of the error, or None for a token that TMDB accepts."""
        if error := tmdb.token_error(token):
            return error
        try:
            await TmdbClient(self.hass, lambda: token).async_check()
        except MediaError as err:
            return err.key
        return None

    def _store(
        self, entry: ConfigEntry, token: str | None, reason: str
    ) -> ConfigFlowResult:
        """Put the token in the entry, or take it out. The entry needs no reload."""
        data = {k: v for k, v in entry.data.items() if k != CONF_TMDB_TOKEN}
        if token:
            data[CONF_TMDB_TOKEN] = token
        self.hass.config_entries.async_update_entry(entry, data=data)
        if entry.state is ConfigEntryState.LOADED:
            entry.runtime_data.lookups.async_token_changed()
        for flow in entry.async_get_active_flows(self.hass, {SOURCE_REAUTH}):
            # The question for a new token has its answer.
            if flow["flow_id"] != self.flow_id:
                self.hass.config_entries.flow.async_abort(flow["flow_id"])
        return self.async_abort(reason=reason)
