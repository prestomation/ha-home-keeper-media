"""The reads from TMDB. ``core/tmdb.py`` has the form of the replies.

* The token of the user is only in the ``Authorization`` header. It is never in an
  address, a log line or an error. An error of aiohttp can hold the request with its
  headers, so no such error leaves this module, also not as the cause of another one.
* Each request has a time limit and a size limit, and it follows no redirect.
* There is a short time between 2 requests. After the answer "too many requests", no
  request goes out until the time that TMDB gives is over.
* The environment variable :data:`URL_ENV` replaces the address of TMDB. Only the tests
  with Docker set it, for the server in ``tests/fake_tmdb``.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from collections.abc import Callable
from http import HTTPStatus
from typing import Any

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import PANEL_VERSION
from .core import tmdb
from .core.fields import MediaError
from .core.lookup import TMDB, Content, Found

_LOGGER = logging.getLogger(__name__)

URL = "https://api.themoviedb.org"
IMAGE_URL = "https://image.tmdb.org"
URL_ENV = "HOME_KEEPER_MEDIA_TMDB_URL"
USER_AGENT = f"HomeKeeperMedia/{PANEL_VERSION}"

TIMEOUT = 15.0
MAX_JSON = 4 * 1024 * 1024
MAX_PICTURE = 2 * 1024 * 1024
#: The seconds between 2 requests. TMDB permits about 40 requests in 1 second.
INTERVAL = 0.1
#: The seconds to wait if the answer "too many requests" gives no time, and the most.
BUSY = 10
MAX_BUSY = 600
#: The width of a stored poster, and of a picture in the list of results.
POSTER_SIZE = "w342"
SMALL_SIZE = "w154"


def _content(body: bytes) -> Any:
    return json.loads(body)


class TmdbClient:
    """Reads movies, collections and posters. It is a ``LookupProvider``."""

    source = TMDB

    def __init__(self, hass: HomeAssistant, token: Callable[[], str | None]) -> None:
        self._hass = hass
        self._token = token
        other = os.environ.get(URL_ENV, "").rstrip("/")
        self._url, self._image_url = (other or URL), (other or IMAGE_URL)
        self._lock = asyncio.Lock()
        #: No request goes out before this time of the event loop.
        self._next = 0.0
        self._busy_until = 0.0

    @property
    def language(self) -> str:
        """The language of Home Assistant, as TMDB names it."""
        return tmdb.language_tag(self._hass.config.language)

    async def async_check(self) -> None:
        """Ask TMDB for a small reply. Raise ``MediaError`` if that does not work."""
        if await self._get("configuration", self._key()) is None:
            raise MediaError("lookup_offline")

    async def search(self, title: str, year: int | None = None) -> list[Found]:
        """The movies with this title, then the box sets."""
        params = {
            "query": title,
            "language": self.language,
            "include_adult": "false",
        }
        in_year = {"year": str(year)} if year else {}
        token = self._key()
        movies = await self._get("search/movie", token, **params, **in_year)
        sets = await self._get("search/collection", token, **params)
        return [
            *tmdb.results(movies, box_set=False),
            *tmdb.results(sets, box_set=True),
        ]

    async def search_barcode(self, code: str) -> list[Found]:
        """TMDB has no barcodes."""
        raise MediaError("lookup_no_barcode", source=TMDB.label)

    async def fetch(self, ref: str) -> Content | None:
        """The details of a movie or of a collection."""
        token = self._key()
        if (path := tmdb.record_path(ref)) is None:
            return None
        params = {"language": self.language}
        if path.startswith("movie/"):
            params["append_to_response"] = "credits"
        reply = await self._get(path, token, **params)
        if reply is None:
            return None
        if (found := tmdb.content(reply)) is None:
            _LOGGER.debug("TMDB gave a reply that is not a record")
            raise MediaError("lookup_offline")
        return found

    async def picture(self, name: str) -> bytes | None:
        """The file of a poster. This request needs no token, and it has none."""
        if tmdb.picture(name) is None:
            return None
        url = f"{self._image_url}/t/p/{POSTER_SIZE}{name}"
        return await self._read(url, {}, {}, MAX_PICTURE)

    def picture_url(self, name: str) -> str:
        """The address of a small poster at TMDB. The browser of the user reads it."""
        return f"{self._image_url}/t/p/{SMALL_SIZE}{name}"

    # ── Requests ─────────────────────────────────────────────────────────────

    def _key(self) -> str:
        if token := self._token():
            return token
        raise MediaError("lookup_no_key")

    async def _get(self, path: str, token: str, **params: str) -> Any:
        """The JSON of a path below ``/3/``, or None if TMDB does not have it."""
        headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
        body = await self._read(f"{self._url}/3/{path}", params, headers, MAX_JSON)
        if body is None:
            return None
        try:
            # A reply with all the actors of a movie can be large.
            return await self._hass.async_add_executor_job(_content, body)
        except (ValueError, RecursionError):
            _LOGGER.debug("TMDB gave a reply that is not JSON")
        raise MediaError("lookup_offline")

    async def _wait(self) -> None:
        """Wait for the next free moment."""
        loop = self._hass.loop
        async with self._lock:
            if loop.time() < self._busy_until:
                raise MediaError("lookup_busy")
            await asyncio.sleep(max(0.0, self._next - loop.time()))
            self._next = loop.time() + INTERVAL

    async def _read(
        self, url: str, params: dict[str, str], headers: dict[str, str], limit: int
    ) -> bytes | None:
        """The body of a reply, or None if it is not there (404)."""
        await self._wait()
        http = async_get_clientsession(self._hass)
        try:
            async with http.get(
                url,
                params=params,
                headers={"User-Agent": USER_AGENT, **headers},
                timeout=aiohttp.ClientTimeout(total=TIMEOUT),
                allow_redirects=False,
            ) as response:
                status = response.status
                if status == HTTPStatus.OK:
                    body = bytearray()
                    async for part in response.content.iter_chunked(64 * 1024):
                        body += part
                        if len(body) > limit:
                            break
                    else:
                        return bytes(body)
                wait = response.headers.get("Retry-After", "")
        except (TimeoutError, aiohttp.ClientError, OSError) as err:
            problem = type(err).__name__
        else:
            if status == HTTPStatus.NOT_FOUND:
                return None
            if status == HTTPStatus.TOO_MANY_REQUESTS:
                seconds = int(wait) if wait.isascii() and wait.isdigit() else BUSY
                self._busy_until = self._hass.loop.time() + min(seconds, MAX_BUSY)
                raise MediaError("lookup_busy")
            if status in (HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN) and headers:
                raise MediaError("lookup_refused")
            problem = f"HTTP {status}" if status != HTTPStatus.OK else "too large"
        # This is outside the `except`, so the error has no cause with the headers.
        _LOGGER.debug("TMDB cannot be read: %s", problem)
        raise MediaError("lookup_offline")
