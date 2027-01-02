"""The store: the only way to change the document.

A change is a function of the core that gets the document and returns a ``Change`` with
a new one. The store saves the new document, and only then uses it, fires its events
and tells the listeners. So a refused call or a failed save leaves the document as it
was. A document is never changed in place, and a reader can keep it as long as it wants.

1 change runs to its end, also when its caller is cancelled, such as the script of an
automation that starts again. So the file, the document and the events always agree.
"""

from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import Callable, Collection, Coroutine
from typing import Any

from homeassistant.core import Context as HAContext
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import STORAGE_DIR
from homeassistant.util import dt as dt_util

from .const import DOMAIN, SIGNAL_CHANGED, STORAGE_KEY, STORAGE_VERSION
from .core import document, transfer
from .core.fields import MediaError
from .core.models import State, empty_state
from .core.transitions import Change, Context, Event
from .core.wishlist import Titles
from .scan_kit.checked_store import CheckedStore, NotSaved

#: What Home Assistant raises for a file that it cannot use as a storage file.
_BAD_FILE = (HomeAssistantError, LookupError, NotImplementedError, TypeError)

type Step = Callable[[State, Context], Change]


def today() -> str:
    """The date at home, as ``YYYY-MM-DD``."""
    return dt_util.now().date().isoformat()


def _context() -> Context:
    # UTC, because the core sorts records by this text.
    return Context(dt_util.utcnow().isoformat(), today(), lambda: uuid.uuid4().hex)


async def async_keep(hass: HomeAssistant, path: str) -> str | None:
    """Give a file or a folder another name, and return its path. None if it is gone."""
    kept = f"{path}.kept.{dt_util.utcnow():%Y%m%dT%H%M%S}"
    try:
        await hass.async_add_executor_job(os.rename, path, kept)
    except FileNotFoundError:
        return None
    return kept


class MediaStore:
    """The document, its file and its events."""

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        # A document is never changed in place, so a thread can make its JSON.
        self._file: CheckedStore[dict[str, Any]] = CheckedStore(
            hass, STORAGE_VERSION, STORAGE_KEY, serialize_in_event_loop=False
        )
        # 1 change at a time, so each change starts from the result of the one before.
        self._lock = asyncio.Lock()
        self._closed = False
        self.state: State = empty_state()
        self.titles = Titles()

    async def async_load(self, *, required: bool) -> bool:
        """Read the file, and give whether there is one.

        Raise ``MediaError`` for a damaged or a newer document. With *required*, also
        raise it if there is no file. Home Assistant moves a file away that is not JSON,
        and an empty document would then replace the data of the user.
        """
        try:
            raw = await self._file.async_load()
        except _BAD_FILE as err:
            raise MediaError("document_damaged", section="document") from err
        if raw is None and required:
            raise MediaError("document_missing", file=f"{STORAGE_DIR}/{STORAGE_KEY}")
        self.state = await self._hass.async_add_executor_job(document.load, raw)
        return raw is not None

    async def async_save(self) -> None:
        """Save the document of a new installation."""
        await self._async_write(self.state)

    async def async_close(self) -> None:
        """Wait for the change that runs, and refuse each later one."""
        self._closed = True
        await self.async_saved()

    async def async_remove(self) -> None:
        """Delete the file."""
        await self._file.async_remove()

    async def async_keep(self) -> str | None:
        """Give the file another name, and return its path. None if there is no file."""
        return await async_keep(self._hass, self._file.path)

    async def async_apply(
        self,
        step: Step,
        *,
        context: HAContext | None = None,
        quiet: bool = False,
        saved: Callable[[Change], None] | None = None,
    ) -> Change:
        """Do 1 change. Raise ``MediaError`` if the core refuses it.

        *saved* runs after the save and before the next change.

        *quiet* is for a change of ``local`` that no listener can use, such as a step
        of a scan. It sends no ``SIGNAL_CHANGED``.
        """

        async def run() -> Change:
            change = step(self.state, _context())
            await self._async_commit(change, context, quiet=quiet)
            if saved is not None:
                saved(change)
            return change

        return await self._async_alone(run)

    async def async_saved(self) -> None:
        """Wait for each change that came before, so that ``state`` has it."""
        async with self._lock:
            pass

    async def _async_alone[T](self, job: Callable[[], Coroutine[Any, Any, T]]) -> T:
        """Run *job* after the other changes, and to its end."""

        async def run() -> T | MediaError | HomeAssistantError:
            try:
                async with self._lock:
                    if self._closed:
                        raise MediaError("not_loaded")
                    return await job()
            except (MediaError, HomeAssistantError) as err:
                # An error that the task raises is in the log if the caller is gone.
                return err

        task = self._hass.async_create_task(run(), f"{DOMAIN} change")
        result = await asyncio.shield(task)
        if isinstance(result, MediaError | HomeAssistantError):
            raise result
        return result

    async def async_import(
        self,
        data: Any,
        *,
        dry_run: bool,
        lists: Collection[str],
        context: HAContext | None = None,
    ) -> transfer.ImportPlan:
        """Import the data of an export. With *dry_run*, nothing changes.

        The plan of a large file takes some time, so it runs in the executor. Other
        changes wait for it. *lists* has the to-do lists that a person can have.
        """

        async def run() -> transfer.ImportPlan:
            plan = await self._hass.async_add_executor_job(
                transfer.plan_import, self.state, data, _context(), lists
            )
            if not dry_run:
                counts = {
                    "created": dict(plan.created),
                    "updated": dict(plan.updated),
                    "problems": len(plan.problems),
                }
                event = Event("data_imported", counts)
                change = Change(plan.state, {}, (event,))
                await self._async_commit(change, context)
            return plan

        return await self._async_alone(run)

    async def _async_commit(
        self, change: Change, context: HAContext | None, *, quiet: bool = False
    ) -> None:
        # A change copies only the sections that it writes.
        if all(change.state[name] is self.state.get(name) for name in change.state):
            return
        await self._async_write(change.state)
        self.state = change.state
        for event in change.events:
            self._hass.bus.async_fire(
                f"{DOMAIN}_{event.name}", event.data, context=context
            )
        if not quiet:
            async_dispatcher_send(self._hass, SIGNAL_CHANGED, change)

    async def _async_write(self, state: State) -> None:
        try:
            await self._file.async_save(state)
        except NotSaved as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="save_failed"
            ) from err
