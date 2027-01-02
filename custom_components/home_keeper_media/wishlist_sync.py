"""The to-do items for the things to buy. ``core/wishlist.py`` plans each step.

A pass runs after a change of the document, when a list in use changes, and at each
:data:`SWEEP`, because not each list changes its state when an item changes.

A list that is unavailable or unknown gives no answer. A list that is not in Home
Assistant gets a repair issue after :data:`START_TIME`, because its integration can
start later than this one.

**Loop guard.** A step changes a list, and that change asks for 1 more pass. That pass
finds the link and the to-do item equal, and does nothing.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from functools import partial
from time import monotonic
from typing import Any

import voluptuous as vol
from homeassistant.components.todo import DOMAIN as TODO_DOMAIN
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_interval,
)

from . import people
from .const import DOMAIN, ISSUE_TODO_LIST_MISSING, SIGNAL_CHANGED
from .core import wishlist
from .core.fields import MediaError
from .core.models import Record
from .core.transitions import (
    TODO_REMOVE,
    Change,
    leave_list,
    remember,
    rename_list,
    wish,
)
from .runner import Runner
from .store import MediaStore

_LOGGER = logging.getLogger(__name__)

SWEEP = timedelta(minutes=10)
# A list that is gone for this many seconds gets a repair issue.
START_TIME = 120.0

_FAILURES = (HomeAssistantError, LookupError, TypeError, vol.Invalid)


@callback
def _is_rename(data: er.EventEntityRegistryUpdatedData) -> bool:
    """Whether a to-do list got another entity id."""
    old = str(data.get("old_entity_id", ""))
    return old.startswith(f"{TODO_DOMAIN}.")


class WishlistSync:
    """Keeps the to-do lists and the wishlist the same."""

    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, store: MediaStore
    ) -> None:
        self._hass = hass
        self._entry = entry
        self._store = store
        self._runner = Runner(hass, entry, self._async_pass)
        #: When a pass first saw that the to-do item of an item was gone.
        self._absent: dict[str, float] = {}
        #: When a pass first saw that a list in use was gone.
        self._list_gone: float | None = None
        self._followed: list[str] = []
        self._stop_following: CALLBACK_TYPE | None = None

    @callback
    def async_start(self) -> None:
        """Do a pass soon, and follow the document and the lists."""
        entry = self._entry
        entry.async_on_unload(
            async_dispatcher_connect(self._hass, SIGNAL_CHANGED, self._async_changed)
        )
        entry.async_on_unload(
            async_track_time_interval(self._hass, self._async_changed, SWEEP)
        )
        entry.async_on_unload(
            self._hass.bus.async_listen(
                er.EVENT_ENTITY_REGISTRY_UPDATED,
                self._async_list_renamed,
                event_filter=_is_rename,
            )
        )
        entry.async_on_unload(self._async_stop)
        self._runner.async_request()

    @callback
    def _async_changed(self, _event: Any) -> None:
        self._runner.async_request()

    async def _async_list_renamed(
        self, event: Event[er.EventEntityRegistryUpdatedData]
    ) -> None:
        """Follow a list that gets another entity id."""
        data: Any = event.data
        old = data["old_entity_id"]
        try:
            await self._store.async_apply(
                lambda state, _: rename_list(state, old, data["entity_id"])
            )
        except (MediaError, HomeAssistantError) as err:
            _LOGGER.debug("Cannot save the new name of %s: %r", old, err)

    @callback
    def _async_stop(self) -> None:
        self._async_follow([])
        ir.async_delete_issue(self._hass, DOMAIN, ISSUE_TODO_LIST_MISSING)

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
        self._async_check_lists()
        names = wishlist.lists_to_read(self._store.state)
        self._async_follow(names)
        lists = {name: await self._async_read(name) for name in names}
        steps = wishlist.plan(self._store.state, lists)
        now = monotonic()
        self._absent = {
            step.key: self._absent.get(step.key, now)
            for step in steps
            if step.do == "keep"
        }
        added = False
        for step in steps:
            if (
                step.do == "keep"
                and now - self._absent[step.key] < SWEEP.total_seconds()
            ):
                # A list can load its items late, so 1 read is not enough.
                continue
            try:
                await self._async_do(step)
                added = added or step.do == "add"
            except (MediaError, *_FAILURES) as err:
                # The list is the one of the user, and the next pass tries again.
                _LOGGER.debug("Cannot change %s: %r", step.entity_id, err)
        if added:
            # Read the ids of the new to-do items, before the user completes one.
            await self._async_pass()

    @callback
    def _async_check_lists(self) -> None:
        """Show the repair issue while a list in use is not in Home Assistant."""
        present = {person.id for person in people.persons(self._hass)}
        names = wishlist.lists_to_fill(self._store.state, present)
        gone = sorted(name for name in names if self._hass.states.get(name) is None)
        if not gone:
            self._list_gone = None
            ir.async_delete_issue(self._hass, DOMAIN, ISSUE_TODO_LIST_MISSING)
            return
        now = monotonic()
        if self._list_gone is None or not self._hass.is_running:
            self._list_gone = now
        if (wait := self._list_gone + START_TIME - now) > 0:
            self._runner.async_request(wait)
            return
        ir.async_create_issue(
            self._hass,
            DOMAIN,
            ISSUE_TODO_LIST_MISSING,
            is_fixable=False,
            is_persistent=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=ISSUE_TODO_LIST_MISSING,
            translation_placeholders={"lists": ", ".join(gone)},
        )

    async def _async_link(self, item_id: str, row: Record | None) -> None:
        await self._store.async_apply(
            lambda state, _: remember(state, "todo", item_id, row)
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
        state = self._hass.states.get(entity_id)
        if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return None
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
                await self._async_link(step.key, step.link)
            case "link":
                await self._async_link(step.key, step.link)
            case "leave":
                await self._store.async_apply(
                    lambda state, _: leave_list(state, step.key, step.uid)
                )
            case "drop":
                if step.uid:
                    data = {"item": step.uid}
                    await self._async_call("remove_item", step.entity_id, data)
                await self._store.async_apply(
                    lambda state, _: remember(state, TODO_REMOVE, step.key, None)
                )
            case "keep":
                await self._store.async_apply(partial(_do_not_buy, step.key))


def _do_not_buy(item_id: str, state: Any, ctx: Any) -> Change:
    """Turn ``buy`` off, and forget the link."""
    change = remember(state, "todo", item_id, None)
    entry = state["items"][item_id]["wishlist"]
    return change.then(lambda s, _: wish(s, item_id, entry["person_id"], ctx))
