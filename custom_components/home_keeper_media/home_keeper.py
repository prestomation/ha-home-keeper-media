"""The link to Home Keeper: the check, the repair issue and the Media tab.

Home Keeper is an ``after_dependency``, so Home Keeper Media also loads when Home Keeper
is absent, and can then say what to do. :func:`async_check` returns the reason why Home
Keeper is not ready, or None:

* ``home_keeper_missing``: Home Keeper is not installed.
* ``home_keeper_not_set_up``: Home Keeper has no loaded config entry.
* ``home_keeper_too_old``: Home Keeper has no place for the tab of another integration.
  The check looks for that feature and not for a version, so a beta works.

The config flow stops with that reason. :class:`HomeKeeperLink` runs the same check at
setup and :data:`RECHECK_DELAY` after a Home Keeper config entry changes. With a reason
there is a repair issue and no tab. The store, the services, the entities and the card
still work. A retry cannot install Home Keeper, so the setup raises no
``ConfigEntryNotReady``.
"""

from __future__ import annotations

import importlib
import logging
from collections.abc import Callable
from datetime import datetime
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    SIGNAL_CONFIG_ENTRY_CHANGED,
    ConfigEntry,
    ConfigEntryChange,
)
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import (
    async_dispatcher_connect,
    async_dispatcher_send,
)
from homeassistant.helpers.event import async_call_later
from homeassistant.loader import IntegrationNotFound, async_get_integration

from .const import (
    DOCS_URL,
    DOMAIN,
    HOME_KEEPER_DOMAIN,
    HOME_KEEPER_EVENT_REGISTER_COMPANIONS,
    HOME_KEEPER_INSTALL_URL,
    HOME_KEEPER_OPTION_HIDDEN_TABS,
    HOME_KEEPER_REASONS,
    ICON,
    ISSUE_HOME_KEEPER_MISSING,
    ISSUE_HOME_KEEPER_NOT_SET_UP,
    ISSUE_HOME_KEEPER_TOO_OLD,
    NAME,
    SIGNAL_TAB,
    TAB_ELEMENT,
    TAB_HOST_API,
    TAB_ID,
    TAB_JS_FILENAME,
    TAB_ORDER,
)
from .frontend_assets import async_bundle_url, async_panel_texts

_LOGGER = logging.getLogger(__name__)
PANEL_TABS_MODULE = f"custom_components.{HOME_KEEPER_DOMAIN}.panel_tabs"

# A reload of Home Keeper unloads its entry for a moment. The check waits this many
# seconds after the last change, so a reload shows no repair issue.
RECHECK_DELAY = 5.0


def placeholders(reason: str) -> dict[str, str]:
    """The message placeholders of a reason."""
    if reason == ISSUE_HOME_KEEPER_MISSING:
        return {"url": HOME_KEEPER_INSTALL_URL}
    return {}


async def async_panel_tabs(hass: HomeAssistant) -> Any | None:
    """The ``panel_tabs`` module of Home Keeper, or None if it has none."""
    try:
        return await hass.async_add_import_executor_job(
            importlib.import_module, PANEL_TABS_MODULE
        )
    except ImportError:
        return None


async def async_check(hass: HomeAssistant) -> str | None:
    """The reason why Home Keeper is not ready, or None."""
    try:
        await async_get_integration(hass, HOME_KEEPER_DOMAIN)
    except IntegrationNotFound:
        return ISSUE_HOME_KEEPER_MISSING
    if not hass.config_entries.async_loaded_entries(HOME_KEEPER_DOMAIN):
        return ISSUE_HOME_KEEPER_NOT_SET_UP
    if await async_panel_tabs(hass) is None:
        return ISSUE_HOME_KEEPER_TOO_OLD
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


async def async_register_companion(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Add a row to the companions of Home Keeper. That row has the switch of the tab.

    The tab works without the row, so an error is only a debug message.
    """
    if not hass.services.has_service(HOME_KEEPER_DOMAIN, "register_companion"):
        return
    texts = await async_panel_texts(hass, "companion")
    data = {
        "domain": DOMAIN,
        "name": NAME,
        "icon": ICON,
        "description": texts.get(hass.config.language, texts["en"]),
        "config_entry_id": entry.entry_id,
        "docs_url": DOCS_URL,
    }
    try:
        await hass.services.async_call(
            HOME_KEEPER_DOMAIN, "register_companion", data, blocking=True
        )
    except (HomeAssistantError, ValueError, vol.Invalid) as err:
        _LOGGER.debug("Cannot register with Home Keeper: %s", err)


class HomeKeeperLink:
    """Follows Home Keeper, and keeps the repair issue and the tab true."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self._hass = hass
        self._entry = entry
        self._cancel: CALLBACK_TYPE | None = None
        #: The number of the newest check. An older check shows no result.
        self._check = 0
        self._remove_tab: Callable[[], None] | None = None
        self.reason: str | None = None
        #: The last value of ``shows_tab`` that the clients know.
        self._shown = False

    async def async_start(self) -> None:
        """Run the check now, and again after a Home Keeper config entry changes.

        Loop guard: the handlers read signals of Home Keeper only. They write the repair
        issue, the tab and the companion row, and none of these sends such a signal.
        """
        self._entry.async_on_unload(
            async_dispatcher_connect(
                self._hass, SIGNAL_CONFIG_ENTRY_CHANGED, self._async_entry_changed
            )
        )
        self._entry.async_on_unload(
            self._hass.bus.async_listen(
                HOME_KEEPER_EVENT_REGISTER_COMPANIONS, self._async_asked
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
        was_ready, self.reason = self.has_tab, reason
        async_set_issue(self._hass, self.reason)
        if reason is not None:
            self._async_drop_tab()
            self._async_tell()
            return
        module = await async_panel_tabs(self._hass)
        url = await async_bundle_url(self._hass, TAB_JS_FILENAME)
        titles = await async_panel_texts(self._hass, "tab")
        if module is None or check != self._check:
            return
        # Home Keeper forgets the tabs when its entry is removed. So register again
        # after each change, in 1 step of the loop.
        self._async_drop_tab()
        try:
            self._remove_tab = module.async_register_panel_tab(
                self._hass,
                module.PanelTab(
                    companion=DOMAIN,
                    id=TAB_ID,
                    titles=titles,
                    icon=ICON,
                    module_url=url,
                    element=TAB_ELEMENT,
                    host_api=TAB_HOST_API,
                    order=TAB_ORDER,
                ),
            )
        except ValueError as err:
            _LOGGER.error("Home Keeper refused the Media tab: %s", err)
        self._async_tell()
        if not was_ready:
            # After its own reload, Home Keeper asks for the companions itself.
            await async_register_companion(self._hass, self._entry)

    @property
    def has_tab(self) -> bool:
        """Whether the Media tab is in the panel of Home Keeper."""
        return self._remove_tab is not None

    @property
    def shows_tab(self) -> bool:
        """Whether a link to the Media tab works. An admin can turn the tab off."""
        return self.has_tab and not any(
            TAB_ID in entry.options.get(HOME_KEEPER_OPTION_HIDDEN_TABS, ())
            for entry in self._hass.config_entries.async_entries(HOME_KEEPER_DOMAIN)
        )

    @callback
    def _async_tell(self) -> None:
        """Tell the clients when ``shows_tab`` changed."""
        if self._shown != self.shows_tab:
            self._shown = self.shows_tab
            async_dispatcher_send(self._hass, SIGNAL_TAB)

    @callback
    def _async_drop_tab(self) -> None:
        if self._remove_tab is not None:
            self._remove_tab()
            self._remove_tab = None

    async def _async_asked(self, _event: Event) -> None:
        """Home Keeper asks for its companions."""
        if self.reason is None:
            await async_register_companion(self._hass, self._entry)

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
        self._async_drop_tab()
        async_set_issue(self._hass, None)
