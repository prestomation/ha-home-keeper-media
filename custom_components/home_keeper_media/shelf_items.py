"""Tells Home Keeper Library how many items are on each of its shelves.

The library shows the number, and it asks before it deletes a shelf with items. It reads
the counts when it needs them. Its page "Integrate with Home Keeper Library" has the
contract.
"""

from __future__ import annotations

import importlib
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .const import DOMAIN, LIBRARY_DOMAIN, NAME, SIGNAL_CHANGED
from .core import rules
from .core.transitions import Change
from .runner import Runner
from .store import MediaStore

MODULE = f"custom_components.{LIBRARY_DOMAIN}.shelf_users"
API_VERSION = 1
#: The page with the items of 1 shelf. The library shows the number as a link to it.
SHELF_PATH = "/home-keeper/media/items;shelf={shelf_id}"


class ShelfItems:
    """The registration at the library."""

    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, store: MediaStore
    ) -> None:
        self._hass = hass
        self._entry = entry
        self._store = store
        self._runner = Runner(hass, entry, self._async_tell)
        self._tried = False
        self._library: Any = None
        self._copies: Any = None
        self._told: dict[str, int] = {}

    async def async_register(self) -> None:
        """Register 1 time. Call it when the library is loaded.

        A library before 0.5.0 has no such module, and it then shows no count.
        """
        if self._tried:
            return
        self._tried = True
        try:
            module: Any = await self._hass.async_add_import_executor_job(
                importlib.import_module, MODULE
            )
        except ImportError:
            return
        if module.API_VERSION != API_VERSION:
            return
        self._told = self._counts()
        user = module.ShelfUser(
            domain=DOMAIN, name=NAME, shelf_counts=self._counts, shelf_path=SHELF_PATH
        )
        entry = self._entry
        entry.async_on_unload(module.async_register_shelf_user(self._hass, user))
        entry.async_on_unload(
            async_dispatcher_connect(
                self._hass, SIGNAL_CHANGED, self._async_document_changed
            )
        )
        self._library = module

    def _counts(self) -> dict[str, int]:
        return rules.items_on_shelves(self._store.state)

    @callback
    def _async_document_changed(self, change: Change) -> None:
        if change.state["copies"] is not self._copies:
            self._copies = change.state["copies"]
            self._runner.async_request()

    async def _async_tell(self) -> None:
        """Tell the library about a batch of changes, if a count is different."""
        counts = self._counts()
        if counts != self._told:
            self._told = counts
            self._library.async_shelf_items_changed(self._hass)
