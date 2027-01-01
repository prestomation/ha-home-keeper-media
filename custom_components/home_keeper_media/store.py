"""The store: the only way to change the document.

A change is a function of the core that gets the document and returns a ``Change`` with
a new one. The store saves the new document, and only then uses it, fires its events
and tells the listeners. So a refused call or a failed save leaves the document as it
was. A document is never changed in place, and a reader can keep it as long as it wants.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Callable
from typing import Any

from homeassistant.core import Context as HAContext
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN, SIGNAL_CHANGED, STORAGE_KEY, STORAGE_VERSION
from .core import document, transfer
from .core.models import State, empty_state
from .core.transitions import Change, Context, Event

type Step = Callable[[State, Context], Change]


def today() -> str:
    """The date at home, as ``YYYY-MM-DD``."""
    return dt_util.now().date().isoformat()


def _context() -> Context:
    # UTC, because the core sorts records by this text.
    return Context(dt_util.utcnow().isoformat(), today(), lambda: uuid.uuid4().hex)


class _File(Store[dict[str, Any]]):
    """The storage file. ``failed`` is True after a write that failed.

    Home Assistant logs a failed write, and ``async_save`` then returns as if it worked.
    """

    failed = False

    async def _async_write_data(self, *args: Any) -> None:
        self.failed = True
        await super()._async_write_data(*args)
        self.failed = False


class MediaStore:
    """The document, its file and its events."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        # A document is never changed in place, so a thread can make its JSON.
        self._file = _File(
            hass, STORAGE_VERSION, STORAGE_KEY, serialize_in_event_loop=False
        )
        # 1 change at a time, so each change starts from the result of the one before.
        self._lock = asyncio.Lock()
        self.state: State = empty_state()

    async def async_load(self) -> None:
        """Read the file. Raise ``MediaError`` for a damaged or a newer document."""
        raw = await self._file.async_load()
        self.state = await self._hass.async_add_executor_job(document.load, raw)

    async def async_remove(self) -> None:
        """Delete the file."""
        await self._file.async_remove()

    async def async_apply(
        self, step: Step, *, context: HAContext | None = None, quiet: bool = False
    ) -> Change:
        """Do 1 change. Raise ``MediaError`` if the core refuses it.

        *quiet* is for a change of ``local`` that no listener can use, such as a step
        of a scan. It sends no ``SIGNAL_CHANGED``.
        """
        async with self._lock:
            change = step(self.state, _context())
            await self._async_commit(change, context, quiet=quiet)
            return change

    async def async_import(
        self, data: Any, *, dry_run: bool, context: HAContext | None = None
    ) -> transfer.ImportPlan:
        """Import the data of an export. With *dry_run*, nothing changes.

        The plan of a large file takes some time, so it runs in the executor. Other
        changes wait for it.
        """
        async with self._lock:
            plan = await self._hass.async_add_executor_job(
                transfer.plan_import, self.state, data, _context()
            )
            if not dry_run:
                counts = {
                    "created": dict(plan.created),
                    "updated": dict(plan.updated),
                    "problems": len(plan.problems),
                }
                event = Event("data_imported", counts)
                change = Change(plan.state, {}, (event,), tuple(plan.dropped))
                await self._async_commit(change, context)
            return plan

    async def _async_commit(
        self, change: Change, context: HAContext | None, *, quiet: bool = False
    ) -> None:
        # A change copies only the sections that it writes.
        if all(change.state[name] is self.state.get(name) for name in change.state):
            return
        await self._file.async_save(change.state)
        if self._file.failed:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="save_failed"
            )
        self.state = change.state
        for event in change.events:
            self._hass.bus.async_fire(
                f"{DOMAIN}_{event.name}", event.data, context=context
            )
        if not quiet:
            async_dispatcher_send(self._hass, SIGNAL_CHANGED, change)
