"""The link to Home Keeper: the check and the repair issue.

Home Keeper is an ``after_dependency``, so Home Keeper Media also loads when Home Keeper
is absent, and can then say what to do. :func:`async_check` returns the reason why Home
Keeper is not ready, or None:

* ``home_keeper_missing``: Home Keeper is not installed.
* ``home_keeper_not_set_up``: Home Keeper has no loaded config entry.

The config flow stops with that reason. :class:`HomeKeeperLink` runs the same check at
setup and :data:`RECHECK_DELAY` after a Home Keeper config entry changes, and shows the
reason as a repair issue. A retry cannot install Home Keeper, so the setup shows the
issue and raises no ``ConfigEntryNotReady``.
"""

from __future__ import annotations

from datetime import datetime

from homeassistant.config_entries import (
    SIGNAL_CONFIG_ENTRY_CHANGED,
    ConfigEntry,
    ConfigEntryChange,
)
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import async_call_later
from homeassistant.loader import IntegrationNotFound, async_get_integration

from .const import (
    DOMAIN,
    HOME_KEEPER_DOMAIN,
    HOME_KEEPER_INSTALL_URL,
    HOME_KEEPER_REASONS,
    ISSUE_HOME_KEEPER_MISSING,
    ISSUE_HOME_KEEPER_NOT_SET_UP,
)

# A reload of Home Keeper unloads its entry for a moment. The check waits this many
# seconds after the last change, so a reload shows no repair issue.
RECHECK_DELAY = 5.0


def placeholders(reason: str) -> dict[str, str]:
    """The message placeholders of a reason."""
    if reason == ISSUE_HOME_KEEPER_MISSING:
        return {"url": HOME_KEEPER_INSTALL_URL}
    return {}


async def async_check(hass: HomeAssistant) -> str | None:
    """The reason why Home Keeper is not ready, or None."""
    try:
        await async_get_integration(hass, HOME_KEEPER_DOMAIN)
    except IntegrationNotFound:
        return ISSUE_HOME_KEEPER_MISSING
    if not hass.config_entries.async_loaded_entries(HOME_KEEPER_DOMAIN):
        return ISSUE_HOME_KEEPER_NOT_SET_UP
    return None


@callback
def async_set_issue(hass: HomeAssistant, reason: str | None) -> None:
    """Show the repair issue of *reason*, and delete the issues of the other reasons."""
    for other in HOME_KEEPER_REASONS:
        if other != reason:
            ir.async_delete_issue(hass, DOMAIN, other)
    if reason is None:
        return
    ir.async_create_issue(
        hass,
        DOMAIN,
        reason,
        is_fixable=False,
        is_persistent=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key=reason,
        translation_placeholders=placeholders(reason),
        learn_more_url=HOME_KEEPER_INSTALL_URL,
    )


class HomeKeeperLink:
    """Follows Home Keeper, and keeps the repair issue true."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self._hass = hass
        self._entry = entry
        self._cancel: CALLBACK_TYPE | None = None
        #: The number of the newest check. An older check shows no result.
        self._check = 0
        self.reason: str | None = None

    async def async_start(self) -> None:
        """Run the check now, and again after a Home Keeper config entry changes.

        Loop guard: the handler reads signals of Home Keeper entries only, and it writes
        only the repair issue of this integration. So it never starts itself.
        """
        self._entry.async_on_unload(
            async_dispatcher_connect(
                self._hass, SIGNAL_CONFIG_ENTRY_CHANGED, self._async_entry_changed
            )
        )
        self._entry.async_on_unload(self._async_stop)
        await self.async_refresh()

    async def async_refresh(self, _now: datetime | None = None) -> None:
        """Run the check and show its result."""
        self._cancel = None
        self._check += 1
        check = self._check
        reason = await async_check(self._hass)
        if check != self._check:
            return
        self.reason = reason
        async_set_issue(self._hass, self.reason)

    @callback
    def _async_entry_changed(
        self, _change: ConfigEntryChange, entry: ConfigEntry
    ) -> None:
        if entry.domain != HOME_KEEPER_DOMAIN:
            return
        if self._cancel is not None:
            self._cancel()
        self._cancel = async_call_later(self._hass, RECHECK_DELAY, self.async_refresh)

    @callback
    def _async_stop(self) -> None:
        """Stop the check. An integration that is off or removed shows no issue."""
        if self._cancel is not None:
            self._cancel()
            self._cancel = None
        self._check += 1
        async_set_issue(self._hass, None)
