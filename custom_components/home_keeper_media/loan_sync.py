"""The tasks in Home Keeper for the loans. ``core/loan_tasks.py`` plans each step.

**Loop guard.** A step of this module can fire an event of Home Keeper, and that event
asks for 1 more pass. That pass finds equal tasks and loans, and does nothing.
"""

from __future__ import annotations

import logging
from functools import partial
from typing import Any

from homeassistant.config_entries import (
    SIGNAL_CONFIG_ENTRY_CHANGED,
    ConfigEntry,
    ConfigEntryChange,
)
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.util import dt as dt_util

from .const import DOMAIN, HOME_KEEPER_DOMAIN, ICON, NAME, SIGNAL_CHANGED
from .core import loan_tasks
from .core.fields import MediaError
from .core.models import Record, State
from .core.transitions import Change
from .runner import FAILURES, Runner, async_call
from .store import MediaStore
from .texts import async_text

_LOGGER = logging.getLogger(__name__)

EVENT_COMPLETED = f"{HOME_KEEPER_DOMAIN}_task_completed"
EVENT_UPDATED = f"{HOME_KEEPER_DOMAIN}_task_updated"
EVENT_DELETED = f"{HOME_KEEPER_DOMAIN}_task_deleted"


async def _async_call(
    hass: HomeAssistant, service: str, data: Record, *, reply: bool = False
) -> Any:
    return await async_call(hass, HOME_KEEPER_DOMAIN, service, data, reply=reply)


async def async_delete_tasks(hass: HomeAssistant) -> None:
    """Delete each task of a loan, because Home Keeper Media is removed."""
    if not hass.config_entries.async_loaded_entries(HOME_KEEPER_DOMAIN):
        return
    try:
        for task in (await _async_call(hass, "list_tasks", {}, reply=True))["tasks"]:
            if loan_tasks.loan_of(task):
                data = {"task_id": task["id"], "force": True}
                await _async_call(hass, "delete_task", data)
    except FAILURES as err:
        _LOGGER.warning("Cannot delete the loan tasks in Home Keeper: %r", err)


class LoanSync:
    """Keeps the tasks and the loans the same."""

    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, store: MediaStore
    ) -> None:
        self._hass = hass
        self._entry = entry
        self._store = store
        self._runner = Runner(hass, entry, self._async_pass)
        self._loans: Any = None
        self._deleted = loan_tasks.Deleted()

    @callback
    def async_start(self) -> None:
        """Do a pass soon, and after each change of a loan or a task."""
        entry, bus = self._entry, self._hass.bus
        entry.async_on_unload(
            async_dispatcher_connect(
                self._hass, SIGNAL_CONFIG_ENTRY_CHANGED, self._async_entry_changed
            )
        )
        entry.async_on_unload(
            async_dispatcher_connect(
                self._hass, SIGNAL_CHANGED, self._async_document_changed
            )
        )
        entry.async_on_unload(
            bus.async_listen(EVENT_COMPLETED, self._async_task_changed)
        )
        entry.async_on_unload(bus.async_listen(EVENT_UPDATED, self._async_task_changed))
        entry.async_on_unload(bus.async_listen(EVENT_DELETED, self._async_task_deleted))
        self._runner.async_request()

    @callback
    def _async_document_changed(self, change: Change) -> None:
        if change.state["loans"] is not self._loans:
            self._loans = change.state["loans"]
            self._runner.async_request()

    @callback
    def _async_entry_changed(
        self, _change: ConfigEntryChange, entry: ConfigEntry
    ) -> None:
        if entry.domain == HOME_KEEPER_DOMAIN:
            self._runner.async_request()

    @callback
    def _async_task_changed(self, event: Event[Any]) -> None:
        if loan_tasks.loan_of(event.data):
            self._runner.async_request()

    async def _async_task_deleted(self, event: Event[Any]) -> None:
        """Remember that the user does not want the task of this loan."""
        task_id, loan_id = event.data.get("task_id"), loan_tasks.loan_of(event.data)
        if loan_id is None:
            return
        self._runner.async_request()
        if self._deleted.is_refusal(self._store.state, loan_id, task_id):
            try:
                await self._async_link(loan_id, {"task_id": None})
            except (MediaError, HomeAssistantError) as err:
                _LOGGER.debug("Cannot save that the task is gone: %r", err)

    async def _async_link(self, loan_id: str, row: Record | None) -> None:
        await self._store.async_apply(
            lambda state, _: loan_tasks.store_link(state, loan_id, row)
        )

    async def _async_pass(self) -> None:
        if not self._hass.config_entries.async_loaded_entries(HOME_KEEPER_DOMAIN):
            return
        failure: Exception | None = None
        planned = self._store.state
        try:
            reply = await _async_call(self._hass, "list_tasks", {}, reply=True)
            self._deleted.listed()
            planned = self._store.state
            steps = loan_tasks.plan(
                planned,
                reply["tasks"],
                self._entry.entry_id,
                dt_util.get_default_time_zone(),
            )
        except FAILURES as err:
            steps, failure = [], err
        for step in steps:
            try:
                await self._async_do(step, planned)
            except MediaError:
                # The user changed the loan during the pass, and that change asks for
                # the next pass.
                _LOGGER.debug("A loan changed during the pass")
            except FAILURES as err:
                failure = err
        if failure:
            self._runner.async_try_later(
                "Cannot update the loan tasks in Home Keeper", failure
            )
        else:
            self._runner.async_worked()

    async def _async_do(self, step: loan_tasks.Step, planned: State) -> None:
        loan_id, deleted = step.loan_id, self._deleted
        if not loan_tasks.is_due(step, planned, self._store.state):
            return
        loan = planned["loans"].get(loan_id)
        task: Record = {"task_id": step.task_id}
        match step.do:
            case "delete":
                deleted.own = step.task_id
                try:
                    await _async_call(self._hass, "delete_task", task | {"force": True})
                finally:
                    deleted.own = None
                await self._async_link(loan_id, None)
            case "complete":
                await _async_call(
                    self._hass, "complete_task", task | {"origin": DOMAIN}
                )
                await self._async_link(loan_id, None)
            case "due" if loan:
                await _async_call(
                    self._hass, "update_task", task | {"due": loan["due"]}
                )
                await self._async_link(loan_id, deleted.link(step.task_id, loan["due"]))
            case "add" if loan:
                if deleted.is_by_user(loan_tasks.link_of(planned, loan_id)):
                    await self._async_link(loan_id, {"task_id": None})
                    return
                data = await self._async_task_data(loan)
                # A refusal can wait for the disk now.
                await self._store.async_saved()
                if not loan_tasks.is_due(step, planned, self._store.state):
                    return
                deleted.add_starts(loan_id)
                new = await _async_call(self._hass, "add_task", data, reply=True)
                link = deleted.link(new["task_id"], loan["due"])
                await self._async_link(loan_id, link)
                deleted.add_ends(loan_id)
            case "link" | "take" | "return" | "forget":
                await self._store.async_apply(
                    partial(loan_tasks.apply, step, planned, deleted)
                )

    async def _async_task_data(self, loan: Record) -> Record:
        text = f"selector.{loan_tasks.TEXTS}.options."
        name = await async_text(
            self._hass,
            f"{text}{loan['direction']}",
            title=self._store.state["items"][loan["item_id"]]["title"],
            party=loan["party"],
        )
        return {
            "name": name,
            "recurrence_type": "one-off",
            "due": loan["due"],
            "source": {loan_tasks.SOURCE: {"loan_id": loan["id"]}},
            "managed_by": {
                "integration": DOMAIN,
                "display_name": NAME,
                "icon": ICON,
                "config_entry_id": self._entry.entry_id,
                "locked_fields": ["name", "recurrence_type"],
                "completion_prompt": await async_text(self._hass, f"{text}prompt"),
            },
        }
