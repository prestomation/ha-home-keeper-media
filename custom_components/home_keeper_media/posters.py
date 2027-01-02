"""The files of the posters. ``poster_view.py`` has the address that shows them.

The files are in a folder of their own in ``.storage``. So the backup of Home Assistant
has them, and no address shows them without a login. The name of a file is
``<source>-<32 random hexadecimal digits>``, with the source ``own`` for a picture of
the user. The document has the names, and ``content.poster_files`` gives them all.

* A picture of a source stays as it came, because its terms permit no change.
* A picture of a user becomes a new and smaller JPEG. This also removes its metadata,
  such as the place of the photo.
* A file goes away when the document does not name it any more. After a stop in the
  middle, :meth:`PosterFiles.async_clean` finds what is left.
"""

from __future__ import annotations

import asyncio
import io
import logging
import re
import secrets
import shutil
import time
from collections.abc import Callable, Collection
from contextlib import suppress
from pathlib import Path
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from PIL import Image, ImageOps

from .const import DOMAIN, POSTER_FOLDER, SIGNAL_CHANGED
from .core import content
from .core.fields import MediaError
from .store import MediaStore

_LOGGER = logging.getLogger(__name__)

NAME = re.compile(r"[a-z]+-[0-9a-f]{32}\.(jpg|png|webp)")
#: ``{format of Pillow: (ending, content type)}`` of the pictures that are permitted.
TYPES = {
    "JPEG": ("jpg", "image/jpeg"),
    "PNG": ("png", "image/png"),
    "WEBP": ("webp", "image/webp"),
}
MAX_PIXELS = 50_000_000
#: The longest side of an own poster.
MAX_SIDE = 1200
#: A file that nothing names stays for this time, because its change can still come.
KEEP_SECONDS = 60 * 60
#: What Pillow raises for a file that is damaged or not a picture.
_BAD = (Image.DecompressionBombError, OSError, SyntaxError, ValueError)


def ending_of(data: bytes) -> str | None:
    """The ending for the file of a picture, or None for other data. This blocks."""
    try:
        with Image.open(io.BytesIO(data), formats=tuple(TYPES)) as image:
            if image.width * image.height > MAX_PIXELS:
                return None
            ending = TYPES[str(image.format)][0]
            image.verify()
    except _BAD:
        return None
    return ending


def new_picture(data: bytes) -> bytes:
    """A JPEG of at most ``MAX_SIDE`` pixels with no metadata. This blocks."""
    try:
        with Image.open(io.BytesIO(data), formats=tuple(TYPES)) as image:
            if image.width * image.height > MAX_PIXELS:
                raise MediaError("poster_unreadable")
            # A large JPEG is read in a smaller size, which needs less memory.
            image.draft("RGB", (MAX_SIDE, MAX_SIDE))
            image.thumbnail((MAX_SIDE, MAX_SIDE))
            turned = ImageOps.exif_transpose(image).convert("RGBA")
            out = Image.new("RGB", turned.size, "white")
            out.paste(turned, mask=turned.getchannel("A"))
            file = io.BytesIO()
            out.save(file, "JPEG", quality=85)
    except _BAD as err:
        raise MediaError("poster_unreadable") from err
    return file.getvalue()


class PosterFiles:
    """The folder of the posters.

    1 job at a time changes the folder, and it goes on when its caller is cancelled. So
    the unload can wait for it, and a removed folder does not come back.
    """

    def __init__(self, hass: HomeAssistant, store: MediaStore) -> None:
        self._hass = hass
        self._store = store
        self._folder = Path(hass.config.path(".storage", POSTER_FOLDER))
        self._lock = asyncio.Lock()
        self._closed = False
        self._known: set[str] = set()

    @callback
    def async_start(self, entry: ConfigEntry) -> None:
        """Delete a file after the change that takes its name out of the document."""
        self._known = content.poster_files(self._store.state)
        entry.async_on_unload(
            async_dispatcher_connect(self._hass, SIGNAL_CHANGED, self._async_changed)
        )

    @callback
    def _async_changed(self, _change: Any) -> None:
        now = content.poster_files(self._store.state)
        gone, self._known = self._known - now, now
        if gone:
            self._hass.async_create_task(self.async_delete(gone), f"{DOMAIN} posters")

    def path(self, file: str) -> Path | None:
        """The path of a poster, or None for a name that is not correct."""
        return self._folder / file if NAME.fullmatch(file) else None

    async def _async_alone[T](self, job: Callable[[], T], closed: T) -> T:
        """Run *job* in the executor, after the other jobs and to its end.

        After the unload, it does nothing and returns *closed*.
        """

        async def run() -> T | MediaError | OSError:
            try:
                async with self._lock:
                    if self._closed:
                        return closed
                    return await self._hass.async_add_executor_job(job)
            except (MediaError, OSError) as err:
                # An error that the task raises is in the log if the caller is gone.
                return err

        task = self._hass.async_create_task(run(), f"{DOMAIN} posters")
        result = await asyncio.shield(task)
        if isinstance(result, OSError):
            _LOGGER.error("The folder of the posters cannot be used: %s", result)
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="save_failed"
            ) from result
        if isinstance(result, MediaError):
            raise result
        return result

    async def async_save(self, source: str, data: bytes, now: str = "") -> str | None:
        """Store a picture of a source as it is, and return the name of the file.

        *now* is the file that the item has. With the same picture, it stays. None is
        for data that is not a picture.
        """

        def save() -> str | None:
            if (path := self.path(now)) is not None:
                with suppress(OSError):
                    if path.read_bytes() == data:
                        return now
            ending = ending_of(data)
            return self._write(source, data, ending) if ending else None

        return await self._async_alone(save, None)

    async def async_save_own(self, data: bytes) -> str:
        """Store a picture of the user, and return the name of the file."""

        def save() -> str:
            return self._write(content.OWN, new_picture(data), "jpg")

        if name := await self._async_alone(save, ""):
            return name
        raise MediaError("not_loaded")

    def _write(self, source: str, data: bytes, ending: str) -> str:
        name = f"{source}-{secrets.token_hex(16)}.{ending}"
        self._folder.mkdir(parents=True, exist_ok=True)
        new = self._folder / f"{name}.tmp"
        try:
            new.write_bytes(data)
            new.replace(self._folder / name)
        finally:
            new.unlink(missing_ok=True)
        return name

    async def async_delete(self, files: Collection[str]) -> None:
        """Delete these posters. A poster that the document names stays."""
        paths = {file: path for file in files if (path := self.path(file))}

        def delete() -> None:
            used = content.poster_files(self._store.state)
            for file, path in paths.items():
                if file not in used:
                    path.unlink(missing_ok=True)

        if paths:
            try:
                await self._async_alone(delete, None)
            except HomeAssistantError:
                # The next clean-up tries again.
                _LOGGER.debug("A poster was not deleted")

    async def async_clean(self) -> set[str]:
        """Delete the old files that nothing names. Return the names with no file."""

        def clean() -> set[str]:
            used = content.poster_files(self._store.state)
            limit = time.time() - KEEP_SECONDS
            there = set()
            for path in self._folder.glob("*"):
                if path.name in used:
                    there.add(path.name)
                elif path.stat().st_mtime < limit:
                    path.unlink(missing_ok=True)
            return used - there

        return await self._async_alone(clean, set())

    async def async_close(self) -> None:
        """Wait for the job that runs, and do no later one."""
        self._closed = True
        async with self._lock:
            pass

    async def async_remove(self) -> None:
        """Delete the folder."""
        await self._hass.async_add_executor_job(
            lambda: shutil.rmtree(self._folder, ignore_errors=True)
        )

    async def async_keep(self, end: str) -> Path | None:
        """Keep only the posters of the user, in a folder with *end* in its name."""

        def keep() -> Path | None:
            own = False
            for path in self._folder.glob("*"):
                if path.name.startswith(f"{content.OWN}-"):
                    own = True
                else:
                    path.unlink(missing_ok=True)
            if not own:
                shutil.rmtree(self._folder, ignore_errors=True)
                return None
            return self._folder.rename(f"{self._folder}{end}")

        return await self._hass.async_add_executor_job(keep)
