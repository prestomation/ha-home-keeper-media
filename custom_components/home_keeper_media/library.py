"""The link to Home Keeper Library, which owns the rooms and shelves when it is ready.

``core/places.py`` decides what to do. This module sees the state of the library, reads
its places with ``list_locations`` and sends own places with ``import_data``. The same
reply has the number of books on each shelf. ``shelf_items.py`` gives the library the
number of items.

**Loop guard.** An import into the library fires events of the library, and each one
asks for a refresh. That refresh is a mirror, and a mirror writes only to the document
here. With equal places it changes nothing, so the loop ends after 1 refresh.
"""

from __future__ import annotations

import asyncio
from functools import partial
from time import monotonic
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    SIGNAL_CONFIG_ENTRY_CHANGED,
    ConfigEntry,
    ConfigEntryChange,
    ConfigEntryState,
)
from homeassistant.core import Context, Event, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import (
    async_dispatcher_connect,
    async_dispatcher_send,
)
from homeassistant.loader import IntegrationNotFound, async_get_integration

from .const import LIBRARY_DOMAIN, SIGNAL_BOOKS, SIGNAL_CHANGED
from .core import places
from .core.models import PLACE_SECTIONS, Record, State
from .core.transitions import NOUNS, Change
from .runner import Runner
from .shelf_items import ShelfItems
from .store import MediaStore

#: The events of the library after which its places, or the number of books on a shelf,
#: can be different.
EVENTS = (
    *(
        f"{LIBRARY_DOMAIN}_{NOUNS[section]}_{verb}"
        for section in PLACE_SECTIONS
        for verb in ("added", "updated", "removed")
    ),
    *(
        f"{LIBRARY_DOMAIN}_copy_{verb}"
        for verb in ("added", "updated", "moved", "removed")
    ),
    f"{LIBRARY_DOMAIN}_book_removed",
    f"{LIBRARY_DOMAIN}_import_completed",
    f"{LIBRARY_DOMAIN}_data_imported",
)
REMOVED_EVENTS = {
    f"{LIBRARY_DOMAIN}_{NOUNS[section]}_removed" for section in PLACE_SECTIONS
}
SERVICES = ("list_locations", "import_data")
# The library has this many seconds for an answer.
CALL_TIMEOUT = 60.0
# The library can save a deletion for some seconds before it fires the event.
LOST_DELAY = 10.0
# A place that the user adds during a merge needs 1 more round.
MERGE_ROUNDS = 3

#: What a call of the library, or a reply with another shape, can raise.
_FAILURES = (HomeAssistantError, LookupError, TimeoutError, TypeError, vol.Invalid)


def _places(reply: Any) -> places.Places:
    """The 3 sections from a ``list_locations`` reply, which is a tree."""
    out: places.Places = {section: {} for section in PLACE_SECTIONS}
    for room in reply["rooms"]:
        out["rooms"][room["id"]] = room
        for bookcase in room["bookcases"]:
            out["bookcases"][bookcase["id"]] = bookcase
            for shelf in bookcase["shelves"]:
                out["shelves"][shelf["id"]] = shelf
    return places.clean(out)


def _books(reply: Any) -> dict[str, int]:
    """The books on each shelf. An older library does not count them."""
    return {
        shelf["id"]: shelf["books"]
        for room in reply["rooms"]
        for bookcase in room["bookcases"]
        for shelf in bookcase["shelves"]
        if isinstance(shelf.get("books"), int)
    }


def _share(
    library: places.Places,
    owner: str,
    missing: dict[str, list[Record]],
    was_emptied: bool,
    state: State,
    _ctx: Any,
) -> Change:
    """Use the places of the library, or put what it lacks in *missing*.

    It runs inside the store, so no change comes between the plan and the new document.
    Without *was_emptied*, an empty library lost its data, and it gets the places back.
    """
    is_lost = places.is_lost(state, library) and not was_emptied
    if state["shelf_owner"] == owner and not is_lost:
        return places.mirror(state, library)
    plan = places.plan_merge(state, library)
    if plan.complete:
        return places.adopt(state, library, owner, plan)
    missing.update(plan.missing)
    return Change(state, {}, ())


class LibraryLink:
    """Follows the library, and keeps the places of both the same."""

    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, store: MediaStore
    ) -> None:
        self._hass = hass
        self._entry = entry
        self._store = store
        #: The library told that a place is gone, and no read came after that.
        self._removed = False
        #: When a pass first saw that the library lost its places.
        self._lost_since: float | None = None
        #: The number of books on each shelf. It is never in the document.
        self.books: dict[str, int] = {}
        self._items = ShelfItems(hass, entry, store)
        self._runner = Runner(hass, entry, self._async_refresh)

    @callback
    def async_start(self) -> None:
        """Look at the library soon, and again after each of its changes.

        The setup of this integration does not wait, because the library can be slow.
        """
        entry = self._entry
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
        for name in EVENTS:
            entry.async_on_unload(
                self._hass.bus.async_listen(name, self._async_library_event)
            )
        self._runner.async_request()

    @callback
    def _async_entry_changed(
        self, _change: ConfigEntryChange, entry: ConfigEntry
    ) -> None:
        if entry.domain == LIBRARY_DOMAIN:
            self._runner.async_request()

    @callback
    def _async_document_changed(self, change: Change) -> None:
        # An import can add a place, and the document then has own places again.
        if change.state["shelf_owner"] is None and self._library().status == "ready":
            self._runner.async_request()

    @callback
    def _async_library_event(self, event: Event[Any]) -> None:
        if event.event_type in REMOVED_EVENTS:
            self._removed = True
        self._runner.async_request()

    # ── The state of the library ─────────────────────────────────────────────

    def _library(self) -> places.Library:
        entries = self._hass.config_entries.async_entries(
            LIBRARY_DOMAIN, include_ignore=False, include_disabled=False
        )
        if not entries:
            return places.Library("absent")
        if entries[0].state is not ConfigEntryState.LOADED:
            return places.Library("loading")
        has_service = self._hass.services.has_service
        if not all(has_service(LIBRARY_DOMAIN, name) for name in SERVICES):
            return places.Library("too_old")
        return places.Library("ready", entries[0].entry_id)

    @property
    def status(self) -> str:
        """Who owns the places: ``own``, ``shared``, or ``waiting`` for the library."""
        if self._store.state["shelf_owner"] is None:
            return "own"
        step = places.next_step(self._store.state, self._library())
        return "shared" if step == "mirror" else "waiting"

    # ── Keep the places the same ─────────────────────────────────────────────

    async def _async_refresh(self) -> None:
        """Do the next step for the library as it is now."""
        library = self._library()
        if library.status == "loading" and not await self._async_installed():
            library = places.Library("absent")
        step = places.next_step(self._store.state, library)
        if library.status not in ("ready", "loading"):
            self._async_set_books({})
        try:
            if step == "release":
                await self._store.async_apply(lambda state, _: places.release(state))
            elif library.entry_id and step in ("merge", "mirror"):
                await self._items.async_register()
                await self._async_share(library.entry_id)
        except _FAILURES as err:
            self._runner.async_try_later(
                "Cannot use the rooms and shelves of Home Keeper Library", err
            )
        else:
            self._runner.async_worked()

    async def _async_installed(self) -> bool:
        """Whether the files of the library are there. Its entry can outlive them."""
        try:
            await async_get_integration(self._hass, LIBRARY_DOMAIN)
        except IntegrationNotFound:
            return False
        return True

    async def _async_share(self, owner: str) -> None:
        was_emptied, self._removed = self._removed, False
        try:
            await self._async_merge_or_mirror(owner, was_emptied)
        except BaseException:
            # The next try needs to know it too.
            self._removed = self._removed or was_emptied
            raise

    async def _async_merge_or_mirror(self, owner: str, was_emptied: bool) -> None:
        for _ in range(MERGE_ROUNDS):
            locations = await self._async_call("list_locations", {})
            library = _places(locations)
            # An event can come during the read.
            was_emptied = was_emptied or self._removed
            if not was_emptied and self._async_is_new_loss(owner, library):
                return
            missing: dict[str, list[Record]] = {}
            await self._store.async_apply(
                partial(_share, library, owner, missing, was_emptied)
            )
            if not missing:
                self._async_set_books(_books(locations))
                return
            document = {"format": 1, **missing}
            reply = await self._async_call("import_data", {"document": document})
            if not reply["ok"]:
                raise LookupError(f"the import has problems: {reply['problems']}")
        raise LookupError("the library still lacks places after the import")

    @callback
    def _async_is_new_loss(self, owner: str, library: places.Places) -> bool:
        """Whether the library lost its places just now. A later pass reads again."""
        state = self._store.state
        if state["shelf_owner"] != owner or not places.is_lost(state, library):
            self._lost_since = None
            return False
        if self._lost_since is None:
            self._lost_since = monotonic()
        if (wait := self._lost_since + LOST_DELAY - monotonic()) <= 0:
            return False
        self._runner.async_request(wait)
        return True

    @callback
    def _async_set_books(self, books: dict[str, int]) -> None:
        """Keep the new numbers, and let the open tabs read again."""
        if books != self.books:
            self.books = books
            async_dispatcher_send(self._hass, SIGNAL_BOOKS)

    async def _async_call(self, service: str, data: dict[str, Any]) -> Any:
        async with asyncio.timeout(CALL_TIMEOUT):
            return await self._hass.services.async_call(
                LIBRARY_DOMAIN, service, data, blocking=True, return_response=True
            )

    # ── Changes of a place ───────────────────────────────────────────────────

    async def async_change(
        self, service: str, data: dict[str, Any], context: Context | None
    ) -> Any:
        """Let the library change a place, and read its places again.

        Call it only while :attr:`status` is ``shared``. An error of the library goes to
        the caller as it is. The call has the user of the caller, so the library checks
        the user too.
        """
        reply = await self._hass.services.async_call(
            LIBRARY_DOMAIN,
            service,
            data,
            blocking=True,
            return_response=True,
            context=context,
        )
        await self._runner.async_run()
        return reply
