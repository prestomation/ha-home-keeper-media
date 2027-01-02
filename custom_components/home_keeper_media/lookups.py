"""The title search, and the work that keeps its content correct.

``core/content.py`` decides what must go and what to read. This module asks the
provider of a source, saves the poster, and puts both in the document as 1 change.

**In the background.** A pass runs soon after a change of the document or of the token,
and each 6 hours. First it takes out the content that must go: without a token, without
a link, or too old. Then it reads the items that are due, at most 20 of them, and
the next ones after 5 minutes. 1 batch is 1 save. So an import of 5000
links takes about 1 day, and it never holds up the home.

**Loop guard.** A pass writes to the document, and that change asks for the next pass.
An item that was read is not due for 150 days, and one that the source does not have is
not due for 1 hour or more. So that pass finds nothing for them, and it saves nothing.

**The token** is in the data of the config entry, and this module reads it there for
each request. If the source refuses it, Home Assistant asks the user for a new one, and
the background reads stop until then.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator, Collection
from contextlib import asynccontextmanager
from datetime import timedelta
from typing import Any
from weakref import WeakValueDictionary

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import Context as HAContext
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import (
    async_dispatcher_connect,
    async_dispatcher_send,
)
from homeassistant.helpers.event import async_track_time_interval

from .const import CONF_TMDB_TOKEN, SIGNAL_CHANGED, SIGNAL_LOOKUP
from .core import content, marks, transitions
from .core.batch import Batch, Pace
from .core.fields import MediaError
from .core.lookup import (
    SOURCES,
    TMDB,
    Access,
    Found,
    LookupProvider,
    Ref,
    check_ref_kind,
    source_of,
)
from .core.models import Record, State, blank_lookup
from .core.transitions import Change, Context
from .posters import PosterFiles
from .runner import Runner
from .store import MediaStore, Step
from .tmdb_client import TmdbClient

_LOGGER = logging.getLogger(__name__)

TICK = timedelta(hours=6)
CLEAN = 24 * 60 * 60.0


class Lookups:
    """The sources of the loaded config entry."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        store: MediaStore,
        posters: PosterFiles,
    ) -> None:
        self._hass = hass
        self._entry = entry
        self._store = store
        self._posters = posters
        self._providers: dict[str, LookupProvider] = {
            TMDB.name: TmdbClient(hass, lambda: self._token)
        }
        self._access = Access()
        self._was_ready = self.ready
        #: 1 refresh of an item at a time, so the last link that a user asks for wins.
        self._locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()
        self._runner = Runner(hass, entry, self._async_pass)
        self._pace = Pace()
        self._next_clean = 0.0

    @callback
    def async_start(self) -> None:
        """Run a pass now, after each change, and each 6 hours."""
        on_unload = self._entry.async_on_unload
        on_unload(
            async_dispatcher_connect(self._hass, SIGNAL_CHANGED, self._async_changed)
        )
        on_unload(
            async_track_time_interval(self._hass, self._async_changed, TICK),
        )
        self._runner.async_request()

    @callback
    def _async_changed(self, _what: Any) -> None:
        self._runner.async_request()

    @callback
    def async_token_changed(self) -> None:
        """Use the token that a flow checked, or work without the removed one."""
        self._access = Access()
        self._tell()
        self._pace.restart()
        self._runner.async_request(0)

    # ── The token ────────────────────────────────────────────────────────────

    @property
    def _token(self) -> str | None:
        return self._entry.data.get(CONF_TMDB_TOKEN) or None

    @property
    def status(self) -> str:
        """``ready``, ``no_key``, or ``refused`` while the source refuses the token."""
        return self._access.status(self._token)

    @property
    def ready(self) -> bool:
        """Whether a search can work."""
        return self.status == "ready"

    @callback
    def _tell(self) -> None:
        """Tell the open screens if the search starts or stops to work."""
        if self._was_ready != self.ready:
            self._was_ready = self.ready
            async_dispatcher_send(self._hass, SIGNAL_LOOKUP)

    @asynccontextmanager
    async def _asking(self) -> AsyncIterator[None]:
        """Note what a read says about its token, and ask the user for a new one."""
        used = self._token
        # A cancelled read says nothing about the token.
        error: str | None = "cancelled"
        try:
            yield
            error = None
        except MediaError as err:
            error = err.key
            raise
        finally:
            self._access = self._access.after(used, self._token, error)
            self._tell()
            if (
                error == "lookup_refused"
                and self.status == "refused"
                and self._entry.state is ConfigEntryState.LOADED
            ):
                self._entry.async_start_reauth(self._hass)

    # ── What a user asks ─────────────────────────────────────────────────────

    async def async_search(
        self, kind: str, title: str, year: int | None = None
    ) -> list[Found]:
        """The records with this title. The scan of a cover can use it too."""
        provider = self._providers[source_of(kind).name]
        async with self._asking():
            return await provider.search(title, year)

    async def async_search_barcode(self, kind: str, code: str) -> list[Found]:
        """The records with this barcode, if the source has barcodes."""
        provider = self._providers[source_of(kind).name]
        async with self._asking():
            return await provider.search_barcode(code)

    def picture_url(self, kind: str, found: Found) -> str | None:
        """The address of the small poster of a result."""
        provider = self._providers[source_of(kind).name]
        return provider.picture_url(found.poster) if found.poster else None

    async def async_read(self, ref: Ref) -> content.Reading:
        """Read a record for a new item."""
        return await self._async_read(ref, blank_lookup(), True)

    async def async_refresh(
        self, item_id: str, ref: Ref | None, context: HAContext | None
    ) -> None:
        """Read the content of an item now. With *ref*, that is the new link."""
        # The variable keeps the lock in the map while a call waits for it.
        lock = self._locks.setdefault(item_id, asyncio.Lock())
        async with lock:
            start = self._store.state
            item = transitions.get(start, "items", item_id)
            if ref:
                check_ref_kind(ref, item["kind"])
            if (wanted := ref or marks.ref_of(item)) is None:
                raise MediaError("lookup_no_link")
            row, link = marks.row_of(start, item_id), ref is not None
            poster = marks.wants_poster(row, link=link)
            reading = await self._async_read(wanted, row, poster)
            await self.async_use(
                [reading],
                lambda s, ctx: content.refresh(
                    s, start, item_id, reading, ctx, link=link
                ),
                context,
            )

    async def async_use(
        self,
        readings: Collection[content.Reading],
        step: Step,
        context: HAContext | None = None,
    ) -> Change:
        """Do the change that uses these readings, and delete the posters that it drops.

        If the caller is cancelled, the change can still come. A poster that nothing
        uses then goes away with the next clean-up. If the user removed the token during
        the read, the content must not come in.
        """

        def use(state: State, ctx: Context) -> Change:
            if self._token is None:
                raise MediaError("lookup_no_key")
            return step(state, ctx)

        try:
            change = await self._store.async_apply(use, context=context)
        except (MediaError, HomeAssistantError):
            await self._posters.async_delete([r.poster for r in readings])
            raise
        await self._posters.async_delete([r.poster for r in readings])
        return change

    # ── Reads ────────────────────────────────────────────────────────────────

    async def _async_read(self, ref: Ref, row: Record, poster: bool) -> content.Reading:
        """Read a record with its poster. *row* is what the item has of a lookup.

        If only the poster does not come, the one that is there stays, and a pass asks
        for it again.
        """
        provider = self._providers[ref.source]
        language = provider.language
        file: str | None = ""
        async with self._asking():
            found = await provider.fetch(ref.id)
            if found is None:
                label = SOURCES[ref.source].label
                raise MediaError("lookup_not_found", source=label, id=ref.id)
            if poster and found.poster:
                try:
                    data = await provider.picture(found.poster)
                except MediaError:
                    file = None
                else:
                    if data is not None:
                        saved = await self._posters.async_save(
                            ref.source, data, row["poster"]
                        )
                        file = saved or ""
        return content.reading(ref, found, language, row, file)

    # ── The background work ──────────────────────────────────────────────────

    async def _async_pass(self) -> None:
        try:
            await self._async_clean()
            languages = {
                name: provider.language
                for name, provider in self._providers.items()
                if self._token is not None
            }
            change = await self._store.async_apply(
                lambda s, ctx: content.tidy(s, ctx.now, languages), in_executor=True
            )
            if change.record["read"] and self.ready:
                await self._async_read_due(change.record["read"])
        except HomeAssistantError as err:
            self._runner.async_try_later("The lookup content was not saved", err)
        else:
            self._runner.async_worked()

    async def _async_clean(self) -> None:
        """Each day: delete the files that nothing uses, and find the missing ones."""
        now = self._hass.loop.time()
        if now < self._next_clean:
            return
        self._next_clean = now + CLEAN
        if missing := await self._posters.async_clean():
            await self._store.async_apply(lambda s, _: content.lost_posters(s, missing))

    async def _async_read_due(self, due: list[str]) -> None:
        """Read the next batch, and store it as 1 change."""
        loop = self._hass.loop
        if wait := self._pace.left(loop.time()):
            self._runner.async_request(wait)
            return
        number = self._pace.start(loop.time())
        batch = Batch(self._store.state, due)
        while read := batch.next(self._store.state):
            try:
                batch.took(await self._async_read(read.ref, read.row, read.poster))
            except MediaError as err:
                batch.fail(err.key)
        if batch.readings or batch.failed:
            try:
                await self.async_use(batch.readings.values(), batch.step)
            except MediaError as err:
                # The user removed the token, or the entry closes.
                _LOGGER.debug("The batch is not used: %s", err.key)
                return
        self._pace.end(number, loop.time() + batch.pause())
        if self.ready:
            self._runner.async_request(self._pace.left(loop.time()))
