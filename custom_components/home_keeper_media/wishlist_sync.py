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
from .core.models import Record, State
from .core.schedule import Waiting
from .core.transitions import Change, Context, rename_list
from .runner import FAILURES, Runner, async_call
from .store import MediaStore

_LOGGER = logging.getLogger(__name__)

SWEEP = timedelta(minutes=10)
# A list that is gone for this many seconds gets a repair issue.
START_TIME = 120.0


@callback
def _is_rename(data: er.EventEntityRegistryUpdatedData) -> bool:
    """Whether a to-do list got another entity id."""
    old = str(data.get("old_entity_id", ""))
    return old.startswith(f"{TODO_DOMAIN}.")


def _follow_name(name: tuple[str, str], state: State, _ctx: Context) -> Change:
    return rename_list(state, *name)


class WishlistSync:
    """Keeps the to-do lists and the wishlist the same."""

    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, store: MediaStore
    ) -> None:
        self._hass = hass
        self._entry = entry
        self._store = store
        self._runner = Runner(hass, entry, self._async_pass)
        #: The to-do items that a list does not have, and the lists that are not there.
        self._missing = Waiting(SWEEP.total_seconds())
        self._gone = Waiting(START_TIME)
        #: Whether a step of the last round waits.
        self._waits = False
        #: The new entity ids of lists that the document does not have yet.
        self._names: list[tuple[str, str]] = []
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
        self._names.append((data["old_entity_id"], data["entity_id"]))
        self._runner.async_request()
        try:
            await self._async_save_names()
        except (MediaError, HomeAssistantError) as err:
            _LOGGER.debug("Cannot save the new name of a list: %r", err)

    async def _async_save_names(self) -> None:
        while self._names:
            name = self._names[0]
            await self._store.async_apply(partial(_follow_name, name))
            if self._names and self._names[0] is name:
                self._names.pop(0)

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
        failures: list[Exception] = []
        try:
            await self._async_save_names()
            while await self._async_round(failures):
                # Read the ids of the new to-do items, before the user completes one.
                pass
        except HomeAssistantError as err:
            failures.append(err)
        if failures:
            self._runner.async_try_later("Cannot update the to-do lists", failures[-1])
        elif not self._waits:
            self._runner.async_worked()

    async def _async_round(self, failures: list[Exception]) -> bool:
        """Read the lists, do the steps, and give whether there is a new to-do item."""
        names = wishlist.lists_to_read(self._store.state)
        self._async_follow(names)
        lists = {name: await self._async_read(name) for name in names}
        planned = self._store.state
        steps = wishlist.plan(planned, lists)
        wait = self._missing.left((s.key for s in steps if s.waits), monotonic())
        self._waits = any(wait.values())
        added = False
        for step in steps:
            if wait.get(step.key) or not wishlist.is_due(
                step, planned, self._store.state
            ):
                continue
            if step.adds:
                self._missing.again(step.key)
            try:
                await self._async_do(step, planned)
                added = added or step.adds
            except MediaError as err:
                # The document changed during the call, and that asks for the next pass.
                _LOGGER.debug("The wishlist changed during the pass: %r", err)
            except FAILURES as err:
                failures.append(err)
        return added

    @callback
    def _async_check_lists(self) -> None:
        """Show the repair issue while a list in use is not in Home Assistant."""
        present = {person.id for person in people.persons(self._hass)}
        names = wishlist.lists_to_fill(self._store.state, present)
        gone = [name for name in names if self._hass.states.get(name) is None]
        now = monotonic()
        if not self._hass.is_running:
            self._gone.left((), now)
        wait = self._gone.left(gone, now)
        if waits := [seconds for seconds in wait.values() if seconds]:
            self._runner.async_request(min(waits))
        missing = sorted(name for name, seconds in wait.items() if not seconds)
        if not missing:
            ir.async_delete_issue(self._hass, DOMAIN, ISSUE_TODO_LIST_MISSING)
            return
        ir.async_create_issue(
            self._hass,
            DOMAIN,
            ISSUE_TODO_LIST_MISSING,
            is_fixable=False,
            is_persistent=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=ISSUE_TODO_LIST_MISSING,
            translation_placeholders={"lists": ", ".join(missing)},
        )

    async def _async_call(
        self, service: str, entity_id: str, data: Record, *, reply: bool = False
    ) -> Any:
        data = data | {"entity_id": entity_id}
        return await async_call(self._hass, TODO_DOMAIN, service, data, reply=reply)

    async def _async_read(self, entity_id: str) -> list[Record] | None:
        """The to-do items of a list, or None if the list does not answer."""
        state = self._hass.states.get(entity_id)
        if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return None
        try:
            status = {"status": ["needs_action", "completed"]}
            reply = await self._async_call("get_items", entity_id, status, reply=True)
            return list(reply[entity_id]["items"])
        except FAILURES as err:
            _LOGGER.debug("Cannot read %s: %r", entity_id, err)
            return None

    async def _async_do(self, step: wishlist.Step, planned: State) -> None:
        if step.adds:
            # The to-do item can come after a time-out, a stop or a failed write.
            await self._store.async_apply(partial(wishlist.is_late, step))
            # The user can change the wishlist during that.
            await self._store.async_saved()
            if not wishlist.can_add(step, self._store.state):
                await self._store.async_apply(partial(wishlist.no_add, step))
                return
            await self._async_call("add_item", step.entity_id, {"item": step.text})
        elif step.do == "drop" and step.uid:
            await self._async_call("remove_item", step.entity_id, {"item": step.uid})
        await self._store.async_apply(partial(wishlist.done, step, planned))
