"""The scans of covers and spines: the queue, the photos, the reader and the settings.

The rules are in ``scan_kit``, which is a copy of Home Keeper Scanner. The queue is in
the document of the library, so a confirmed scan and its new item are 1 save.

A scan changes nothing in the library before the user confirms it.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Callable, Coroutine, Mapping
from contextlib import suppress
from dataclasses import replace
from datetime import datetime, timedelta
from functools import wraps
from typing import Any, Concatenate

from homeassistant.auth.models import User
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STOP, EVENT_STATE_CHANGED
from homeassistant.core import Context as HAContext
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import (
    async_dispatcher_connect,
    async_dispatcher_send,
)
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.start import async_at_started
from homeassistant.util import dt as dt_util

from . import scan_rows
from .const import DOMAIN, NAME, PHOTO_FOLDER, SIGNAL_CHANGED, SIGNAL_SCANS
from .core import scan, transitions
from .core.fields import MediaError
from .core.models import Record, State
from .core.transitions import Change
from .media_source import scan_pictures
from .scan_form import SCAN_FORM
from .scan_kit import ai, readers, store, view
from .scan_kit import queue as q
from .scan_kit.extract import ScanError, from_phone, typed_title
from .scan_kit.files import PhotoFiles
from .scan_kit.photos import SIZES
from .scan_kit.runner import Runner
from .store import MediaStore

_LOGGER = logging.getLogger(__name__)
_AI_DOMAIN = "ai_task."
#: A refused action or a failed save.
_ERRORS = (HomeAssistantError, MediaError, q.QueueError)
#: How often old scans and the photos that nothing names go away.
_CLEAN = timedelta(days=1)
_DEFAULTS = {"scan_with": readers.AUTOMATIC, "ai_entity_id": None}


def _now() -> float:
    return dt_util.utcnow().timestamp()


def read_queue(state: State) -> q.Queue:
    """The stored queue. Raise ``MediaError`` if this version cannot read the scans."""
    rows = state["local"].get(scan.LOCAL, {})
    try:
        if not isinstance(rows.get(scan.SETTINGS, {}), dict):
            raise TypeError("settings")
        return store.load(rows.get(scan.QUEUE))
    except store.NewerFormat as err:
        raise MediaError("document_newer", format=err, known=store.FORMAT) from err
    except Exception as err:
        raise MediaError("document_damaged", section="local.scan") from err


def _whole[**P, T](
    action: Callable[Concatenate[Scans, P], Coroutine[Any, Any, T]],
) -> Callable[Concatenate[Scans, P], Coroutine[Any, Any, T]]:
    """Run an action to its end, also when its caller is cancelled.

    The store saves a change after a cancel too. Without this, the queue in memory would
    not know a scan that is confirmed, and a second tap would add a second item.
    """

    @wraps(action)
    async def run(scans: Scans, /, *args: P.args, **kwargs: P.kwargs) -> T:
        async def end() -> T | Exception:
            try:
                return await action(scans, *args, **kwargs)
            except _ERRORS as err:
                # An error that the task raises is in the log if the caller is gone.
                return err

        task = scans.hass.async_create_task(end(), f"{DOMAIN} scan")
        result = await asyncio.shield(task)
        if isinstance(result, Exception):
            raise result
        return result

    return run


class Scans:
    """The scanner of the loaded config entry."""

    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, media: MediaStore
    ) -> None:
        """Read the queue. Raise ``MediaError`` if it cannot be read."""
        self.hass = hass
        self._entry = entry
        self._store = media
        self.files = PhotoFiles(hass, PHOTO_FOLDER)
        # 1 action of a user at a time. An answer of the AI needs no lock.
        self._lock = asyncio.Lock()
        self._runner = Runner(
            read_queue(media.state),
            read=self._async_read,
            save=self._async_save,
            changed=self._changed,
            may_send=self._may_send,
            now=_now,
            new_id=lambda: uuid.uuid4().hex,
        )
        #: The photos that the AI has now, by request.
        self._sent: dict[str, set[str]] = {}
        self._item_files = scan.photo_files(media.state)
        self._used = self._used_files()
        self._reader = self.reader()

    @callback
    def async_start(self) -> None:
        """Send the scans that wait, and follow the library and the AI."""
        on_unload = self._entry.async_on_unload
        on_unload(
            async_dispatcher_connect(self.hass, SIGNAL_CHANGED, self._library_changed)
        )
        on_unload(
            self.hass.bus.async_listen(
                EVENT_STATE_CHANGED, self._ai_changed, event_filter=_is_ai
            )
        )
        on_unload(
            self.hass.bus.async_listen(EVENT_HOMEASSISTANT_STOP, self._async_stop)
        )
        on_unload(async_track_time_interval(self.hass, self._async_clean, _CLEAN))
        # The AI entities are not there before Home Assistant started.
        on_unload(async_at_started(self.hass, self._async_first))

    async def _async_first(self, _hass: HomeAssistant) -> None:
        await self._async_clean()

    async def async_close(self) -> None:
        """Stop the requests. Their scans keep the photos."""
        await self._runner.close()
        # The action that runs now still needs the store.
        async with self._lock:
            pass

    async def _async_stop(self, _event: Event) -> None:
        await self.async_close()

    # ── The reader and the settings ──────────────────────────────────────────

    @property
    def settings(self) -> Record:
        """``scan_with`` and ``ai_entity_id``."""
        rows = self._store.state["local"].get(scan.LOCAL, {})
        saved: Record = rows.get(scan.SETTINGS, {})
        return _DEFAULTS | saved

    def reader(self) -> readers.Choice:
        """Who reads a scan that starts now."""
        settings = self.settings
        return ai.reader_now(self.hass, settings["scan_with"], settings["ai_entity_id"])

    def _reader_for(self, on_phone: bool, seen: str | None) -> readers.Reader:
        """The reader of a scan. *seen* is the id of the reader on the screen.

        A scan never goes to an AI that the screen did not show.
        """
        if on_phone:
            return readers.ON_PHONE
        reader = self.reader().reader
        if seen is not None and seen != reader.entity_id:
            async_dispatcher_send(self.hass, SIGNAL_SCANS)
            raise MediaError("scan_reader_changed")
        return reader

    async def async_settings(self) -> Record:
        """The settings, the AI entities, and the size of the stored photos."""
        entities = [
            {"entity_id": found.entity_id, "name": found.name}
            for state in self.hass.states.async_all(_AI_DOMAIN[:-1])
            if (found := ai.find(self.hass, state.entity_id))
            and found.features & readers.GENERATE_DATA
        ]
        count, size = await self.files.async_size(self._item_files)
        on_phone = sum(
            1
            for item in self._store.state["items"].values()
            if item["photos"] and (item["read"] or {}).get("by") == q.BY_PHONE
        )
        return self.settings | {
            "entities": sorted(entities, key=lambda e: e["name"].casefold()),
            "reader": view.reader(self.reader()),
            "photos": {"count": count, "bytes": size},
            "read_on_phone": on_phone,
        }

    @_whole
    async def async_set(self, changes: Record) -> Record:
        """Change the settings. With On this phone, nothing more goes to an AI."""
        scan_with, picked = changes.get("scan_with"), changes.get("ai_entity_id")
        if scan_with is not None and scan_with not in readers.SETTINGS:
            raise MediaError(
                "invalid_choice",
                field="scan_with",
                options=", ".join(readers.SETTINGS),
            )
        if picked and not (
            picked.startswith(_AI_DOMAIN) and self.hass.states.get(picked)
        ):
            raise MediaError("ai_entity_not_found", entity_id=picked)
        new: Record = {}

        async def change() -> None:
            async with self._lock:
                # Another call can have changed the settings up to now.
                new.update(self.settings | changes)
                new["ai_entity_id"] = new["ai_entity_id"] or None
                # The default values are no row, so to set them again saves nothing.
                row = None if new == _DEFAULTS else dict(new)
                await self._store.async_apply(
                    lambda s, _: transitions.remember(
                        s, scan.LOCAL, scan.SETTINGS, row
                    ),
                    quiet=True,
                )

        if scan_with == readers.PHONE:
            # A request that waits for its save does not go out after this tap.
            await self._runner.phone_only(change)
        else:
            await change()
        self._reader_moved()
        return new

    # ── The screen ───────────────────────────────────────────────────────────

    def rows(self) -> Record:
        """The reader and the scans, for the scan screen.

        ``background`` has the items that are in the library while the AI still reads
        them. The user can stop such a request.
        """
        queue, now = self._runner.queue, _now()
        rows = {row.id: row for row in queue.rows}
        return {
            "reader": view.reader(self.reader()),
            "rows": [
                shown | self._about(rows[shown["id"]])
                for shown in view.rows(queue, SCAN_FORM, now)
            ],
            "background": [
                {
                    "id": row.id,
                    "item_id": row.item_id,
                    "reader_name": row.request.reader.name,
                    "passed": max(0.0, now - row.request.started),
                }
                for row in queue.rows
                if row.state == q.DONE and row.request
            ],
        }

    def row(self, scan_id: str) -> Record | None:
        """1 scan as the screen shows it, or None if it is gone."""
        queue, now = self._runner.queue, _now()
        row = next((r for r in queue.rows if r.id == scan_id), None)
        if row is None or row.state == q.DONE:
            return None
        left = q.estimate(queue, scan_id, now)
        return view.row(SCAN_FORM, row, now, left) | self._about(row)

    def _about(self, row: q.Row) -> Record:
        item = self._store.state["items"].get(row.item_id or "")
        return {
            "shelf_id": row.target.get("shelf_id"),
            "created": row.created,
            "seen": scan_rows.seen(row, item),
            "differences": [
                {
                    "field": d.field,
                    "old": d.old,
                    "new": d.new,
                    "by_hand": d.by_hand,
                    "selected": d.selected,
                }
                for d in (scan_rows.differences(row, item) if item else ())
            ],
        }

    # ── What the user does ───────────────────────────────────────────────────

    async def _async_change(
        self,
        make: Callable[[q.Queue, float], q.Queue],
        file: str | None = None,
        new_id: str = "",
    ) -> None:
        """Do 1 action on the queue, and save it. *file* is a photo that must exist.

        A late copy of the scan *new_id* needs no photo, because it changes nothing.
        """
        async with self._lock:
            # Under the lock, so that no delete of a scan takes the photo away.
            needed = file is not None and not self._knows(new_id)
            if needed and not await self.files.async_exists(file or ""):
                raise MediaError("photo_not_found", id=file)
            await self._runner.put(make(self._runner.queue, _now()))
            await self._async_tidy()

    def _knows(self, scan_id: str) -> bool:
        """True if the scan is there, or if the user confirmed or deleted it."""
        queue = self._runner.queue
        return scan_id in queue.ended or any(r.id == scan_id for r in queue.rows)

    @_whole
    async def async_add(
        self,
        scan_id: str,
        *,
        shelf_id: str | None,
        file: str | None,
        side: str,
        text: str,
        titles: list[str],
        title: str | None,
        auto: bool,
        on_phone: bool,
        reader_id: str | None,
        user_id: str | None,
    ) -> None:
        """Add a scan: a photo, or only a title that the user typed.

        The same id again is the same scan, also after the user confirmed or deleted
        it. If the first save failed, this saves it.
        """
        _check_side(side)
        photos = (q.Photo(file=file, side=side),) if file is not None else ()
        typed = typed_title(title)
        if not photos and not typed:
            raise MediaError("field_required", field="title")

        def add(queue: q.Queue, now: float) -> q.Queue:
            if self._knows(scan_id):
                # Also if the shelf is gone or another reader is used now.
                return queue
            if shelf_id is not None:
                transitions.get(self._store.state, "shelves", shelf_id)
            if file in self._item_files:
                raise MediaError("scan_already_added")
            row = q.Row(
                id=scan_id,
                user_id=user_id or "",
                created=now,
                changed=now,
                target={"shelf_id": shelf_id},
                photos=photos,
                reader=self._reader_for(on_phone or not photos, reader_id),
            )
            return q.scan(
                queue,
                row,
                text=text,
                fields=from_phone(SCAN_FORM, titles),
                title=typed,
                auto=auto,
                now=now,
            )

        await self._async_change(add, file, scan_id)

    @_whole
    async def async_add_photo(
        self,
        scan_id: str,
        *,
        file: str,
        side: str,
        text: str,
        on_phone: bool,
        reader_id: str | None,
        user_id: str | None,
    ) -> None:
        """Add a photo of another side. An AI then reads all photos."""
        _check_side(side)
        photo = q.Photo(file=file, side=side)
        await self._async_change(
            # The tidy deletes the old files, because it knows the items too.
            lambda queue, now: q.add_photo(
                queue,
                scan_id,
                photo,
                text,
                self._reader_for(on_phone, reader_id),
                now,
                user_id or "",
            )[0],
            file,
        )

    @_whole
    async def async_update(self, scan_id: str, data: Record) -> None:
        """Change a scan: a typed title, a reading of the phone, or what it shows."""
        for side in data.get("texts", ()):
            _check_side(side)

        def update(queue: q.Queue, now: float) -> q.Queue:
            q.find(queue, scan_id)
            if "wait_for_back" in data:
                queue = q.wait_for_back(queue, scan_id, data["wait_for_back"], now)
            if "titles" in data or "texts" in data:
                fields = from_phone(SCAN_FORM, data.get("titles", ()))
                texts = data.get("texts", {})
                queue = q.read_on_phone(queue, scan_id, texts, fields, now)
            if data.get("show_newest"):
                last = len(q.find(queue, scan_id).readings) - 1
                queue = q.show(queue, scan_id, last, now)
            if "title" in data:
                if not (title := typed_title(data["title"])):
                    raise MediaError("field_required", field="title")
                queue = q.type_title(queue, scan_id, title, now)
            return queue

        await self._async_change(update)

    @_whole
    async def async_send(
        self, scan_id: str, reader_id: str | None, user_id: str | None
    ) -> None:
        """Send a scan to the AI again. Only a tap of the user does this."""
        await self._async_change(
            lambda queue, now: q.send_again(
                queue, scan_id, self._reader_for(False, reader_id), now, user_id or ""
            )
        )

    @_whole
    async def async_stop_request(self, scan_id: str) -> None:
        """Stop the request of a scan. The scan keeps its photos."""
        async with self._lock:
            await self._async_end(q.find(self._runner.queue, scan_id).request)
            await self._async_tidy()

    async def _async_end(self, request: q.Request | None) -> None:
        if request is not None:
            self._sent.pop(request.id, None)
            await self._runner.stop(request.id)

    @_whole
    async def async_delete(self, scan_id: str) -> None:
        """Delete a scan with its photos. The photos of an item stay."""
        async with self._lock:
            request = q.find(self._runner.queue, scan_id).request
            try:
                await self._runner.put(q.remove(self._runner.queue, scan_id)[0])
            finally:
                # Nobody waits for the answer, so the next scan can go.
                await self._async_end(request)
            await self._async_tidy()

    @_whole
    async def async_read_again(
        self,
        item_ids: list[str],
        *,
        on_phone: bool,
        reader_id: str | None,
        user_id: str | None,
    ) -> Record:
        """Read items of the library again. Each one gets 1 scan with its photos.

        An item with no photo, or with nothing that this reader can use, is left out.
        """
        for item_id in item_ids:
            transitions.get(self._store.state, "items", item_id)
        reply: Record = {}

        def again(queue: q.Queue, now: float) -> q.Queue:
            queue, reply["scans"], reply["skipped"] = scan_rows.read_again(
                self._store.state,
                queue,
                item_ids,
                reader=self._reader_for(on_phone, reader_id),
                user_id=user_id or "",
                now=now,
                new_id=lambda: uuid.uuid4().hex,
            )
            return queue

        await self._async_change(again)
        return reply

    @_whole
    async def async_confirm(
        self, scan_id: str, data: Record, context: HAContext | None
    ) -> str:
        """Add the item of a scan, or change the item that was read again.

        The item and the queue are 1 save, so a stop of Home Assistant never leaves the
        scan of an item that is there. Return the id of the item.
        """
        async with self._lock:
            readings = 0

            def step(state: State, ctx: transitions.Context) -> Change:
                nonlocal readings
                row = q.find(self._runner.queue, scan_id)
                readings = len(row.readings)
                change = scan_rows.confirm(state, row, data, ctx)
                item = change.record
                after = q.confirm(self._runner.queue, scan_id, item["id"], _now())
                return change.then(lambda s, _: scan_rows.keep(s, after)).then(
                    lambda s, _: Change(s, item, ())
                )

            def saved(change: Change) -> None:
                self._runner.queue = q.confirmed(
                    self._runner.queue, scan_id, change.record["id"], _now(), readings
                )

            change = await self._store.async_apply(step, context=context, saved=saved)
            await self._async_put_saved()
        return str(change.record["id"])

    async def _async_put_saved(self) -> None:
        """Go on with a queue that was saved with an item.

        The ``saved`` step of the store changed the queue in memory, so a save for the
        AI that waited for the store does not write the old one. An answer of the AI can
        be in it too. If this save fails, the next change saves the queue.
        """
        with suppress(HomeAssistantError, MediaError):
            await self._runner.put(self._runner.queue)
        await self._async_tidy()

    @_whole
    async def async_delete_photos(self, context: HAContext | None) -> int:
        """Delete the photos of all items. The items and the open scans stay."""
        async with self._lock:
            bare = scan_rows.without_item_photos

            def saved(_: Change) -> None:
                self._runner.queue = bare(self._runner.queue)

            # 1 save, as for a confirmed scan.
            change = await self._store.async_apply(
                lambda s, _: scan.delete_photos(s).then(
                    lambda s, count: replace(
                        scan_rows.keep(s, bare(self._runner.queue)), record=count
                    )
                ),
                context=context,
                saved=saved,
            )
            await self._async_put_saved()
        return int(change.record["items"])

    # ── The photos ───────────────────────────────────────────────────────────

    def may_read(self, user: User, file: str) -> bool:
        """Each user sees the photos of the items. Only an admin sees an open scan."""
        return user.is_admin or file in self._item_files

    def _used_files(self) -> set[str]:
        return scan_rows.used_files(
            self._runner.queue, self._item_files, self._sent.values()
        )

    async def _async_tidy(self) -> None:
        """Delete the photos that neither an item nor a scan has now.

        The caller has the lock, so no action can take such a photo in that time.
        """
        before, self._used = self._used, self._used_files()
        await self.files.async_delete(before - self._used)

    async def _async_clean(self, _now_utc: datetime | None = None) -> None:
        """Delete the scans that nobody confirmed for a long time, and lost photos."""
        await self._async_follow()
        with suppress(HomeAssistantError, MediaError):
            await self._async_change(lambda queue, now: q.expire(queue, now)[0])
        async with self._lock:
            await self.files.async_sweep(self._used_files())

    @callback
    def _library_changed(self, _change: Change) -> None:
        """An item or its photos can be gone. This writes only the queue, which sends
        no ``SIGNAL_CHANGED``, so it never starts itself."""
        self._item_files = scan.photo_files(self._store.state)
        if self._gone_items() or self._used - self._used_files():
            self._entry.async_create_background_task(
                self.hass, self._async_follow(), "home_keeper_media scans"
            )

    def _gone_items(self) -> set[str]:
        return scan_rows.lost_items(self._store.state, self._runner.queue)

    async def _async_follow(self) -> None:
        """Forget the scans of the items that are gone, and delete their photos."""
        async with self._lock:
            for item_id in self._gone_items():
                queue = self._runner.queue
                open_now = [r.request for r in queue.rows if r.item_id == item_id]
                with suppress(HomeAssistantError, MediaError):
                    try:
                        await self._runner.put(q.item_deleted(queue, item_id))
                    finally:
                        for request in open_now:
                            await self._async_end(request)
            await self._async_tidy()

    # ── The runner ───────────────────────────────────────────────────────────

    async def _async_read(self, row: q.Row) -> Mapping[str, Any]:
        """Ask the AI for the fields of a scan."""
        if (request := row.request) is None:
            raise ScanError("scan_stopped")
        # A new photo of a side can come now. The AI can still open the old one.
        self._sent[request.id] = {p.file for p in row.photos}
        try:
            # The new photo can also be there before this request went out.
            files = [p.file for p in row.photos]
            there = [f for f in files if await self.files.async_exists(f)]
            if not self._runner.may_send(row):
                raise ScanError("scan_phone_only")
            return await ai.async_read(
                self.hass,
                reader=request.reader,
                task_name=f"{NAME} scan",
                form=SCAN_FORM,
                texts=row.texts,
                pictures=[path for f in there if (path := self.files.path(f))],
                source=scan_pictures(self.hass),
                user_id=row.user_id or None,
            )
        finally:
            if self._sent.pop(request.id, None) and self._used - self._used_files():
                self._entry.async_create_background_task(
                    self.hass, self._async_follow(), "home_keeper_media scan photos"
                )

    def _may_send(self, _row: q.Row) -> bool:
        """With On this phone, nothing goes to an AI. The runner asks this."""
        return bool(self.settings["scan_with"] != readers.PHONE)

    async def _async_save(self, _queue: q.Queue) -> None:
        # The newest queue, because a confirmed scan can have waited for this save.
        await self._store.async_apply(
            lambda s, _: scan_rows.keep(s, self._runner.queue), quiet=True
        )

    @callback
    def _changed(self, _queue: q.Queue) -> None:
        async_dispatcher_send(self.hass, SIGNAL_SCANS)

    @callback
    def _ai_changed(self, _event: Event[EventStateChangedData]) -> None:
        self._reader_moved()

    @callback
    def _reader_moved(self) -> None:
        """Tell the open screens that another reader is used now."""
        if (reader := self.reader()) != self._reader:
            self._reader = reader
            async_dispatcher_send(self.hass, SIGNAL_SCANS)


@callback
def _is_ai(data: EventStateChangedData) -> bool:
    return data["entity_id"].startswith(_AI_DOMAIN)


def _check_side(side: str) -> None:
    if side not in SIZES:
        raise MediaError("invalid_choice", field="side", options=", ".join(SIZES))
