"""The to-do items for the things to buy. ``core/wishlist.py`` plans each step.

A pass runs after a change of the document, when a list in use changes, and at each
:data:`SWEEP`, because not each list changes its state when an item changes.

**Loop guard.** A step changes a list, and that change asks for 1 more pass. That pass
finds the link and the to-do item equal, and does nothing.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from functools import partial
from typing import Any

import voluptuous as vol
from homeassistant.components.todo import DOMAIN as TODO_DOMAIN
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_interval,
)

from .const import SIGNAL_CHANGED
from .core import wishlist
from .core.models import Record
from .core.transitions import Change, remember, wish
from .runner import Runner
from .store import MediaStore

_LOGGER = logging.getLogger(__name__)

SWEEP = timedelta(minutes=10)

_FAILURES = (HomeAssistantError, LookupError, TypeError, vol.Invalid)


class WishlistSync:
    """Keeps the to-do lists and the wishlist the same."""

    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, store: MediaStore
    ) -> None:
        self._hass = hass
        self._entry = entry
        self._store = store
        self._runner = Runner(hass, entry, self._async_pass)
        #: The links of items that left the wishlist, with a to-do item to remove.
        self._left: list[Record] = []
        self._followed: list[str] = []
        self._stop_following: CALLBACK_TYPE | None = None

    @callback
    def async_start(self) -> None:
        """Do a pass soon, and follow the document and the lists."""
        entry = self._entry
        entry.async_on_unload(
            async_dispatcher_connect(
                self._hass, SIGNAL_CHANGED, self._async_document_changed
            )
        )
        entry.async_on_unload(
            async_track_time_interval(self._hass, self._async_changed, SWEEP)
        )
        entry.async_on_unload(lambda: self._async_follow([]))
        self._runner.async_request()

    @callback
    def _async_changed(self, _event: Any) -> None:
        self._runner.async_request()

    @callback
    def _async_document_changed(self, change: Change) -> None:
        self._left += [
            row.row
            for row in change.dropped
            if row.purpose == "todo" and row.row["uid"] and not row.row["bought"]
        ]
        self._runner.async_request()

    @callback
    def _async_follow(self, lists: list[str]) -> None:
        if lists == self._followed:
            return
        if self._stop_following is not None:
            self._stop_following()
            self._stop_following = None
        self._followed = lists
        if lists:
            self._stop_following = async_track_state_change_event(
                self._hass, lists, self._async_changed
            )

    async def _async_pass(self) -> None:
        # In the document, such a link also survives a restart.
        try:
            while self._left:
                await self._async_link(self._left[0]["uid"], self._left[0])
                del self._left[0]
        except HomeAssistantError as err:
            _LOGGER.debug("Cannot save the links: %r", err)
        names = wishlist.lists_to_read(self._store.state)
        self._async_follow(names)
        lists = {name: await self._async_read(name) for name in names}
        for step in wishlist.plan(self._store.state, lists):
            try:
                await self._async_do(step)
            except _FAILURES as err:
                # The list is the one of the user, and the next pass tries again.
                _LOGGER.debug("Cannot change %s: %r", step.entity_id, err)

    async def _async_link(self, key: str, row: Record | None) -> None:
        await self._store.async_apply(
            lambda state, _: remember(state, "todo", key, row)
        )

    async def _async_call(
        self, service: str, entity_id: str, data: Record, *, reply: bool = False
    ) -> Any:
        return await self._hass.services.async_call(
            TODO_DOMAIN,
            service,
            data | {"entity_id": entity_id},
            blocking=True,
            return_response=reply,
        )

    async def _async_read(self, entity_id: str) -> list[Record] | None:
        """The to-do items of a list, or None if the list does not answer."""
        try:
            status = {"status": ["needs_action", "completed"]}
            reply = await self._async_call("get_items", entity_id, status, reply=True)
            return list(reply[entity_id]["items"])
        except _FAILURES as err:
            _LOGGER.debug("Cannot read %s: %r", entity_id, err)
            return None

    async def _async_do(self, step: wishlist.Step) -> None:
        match step.do:
            case "add":
                await self._async_call("add_item", step.entity_id, {"item": step.text})
                await self._async_link(step.item_id, step.link)
            case "link":
                await self._async_link(step.item_id, step.link)
            case "remove":
                if step.uid:
                    await self._async_call(
                        "remove_item", step.entity_id, {"item": step.uid}
                    )
                await self._async_link(step.item_id, None)
            case "keep":
                await self._store.async_apply(partial(_do_not_buy, step.item_id))


def _do_not_buy(item_id: str, state: Any, ctx: Any) -> Change:
    """Turn ``buy`` off, and forget the link."""
    change = remember(state, "todo", item_id, None)
    entry = state["items"][item_id]["wishlist"]
    return change.then(lambda s, _: wish(s, item_id, entry["person_id"], ctx))
