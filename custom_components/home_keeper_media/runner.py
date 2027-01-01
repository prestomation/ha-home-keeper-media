"""Runs a job soon after something changed. The links to other integrations use it."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later

from .core.fields import MediaError

_LOGGER = logging.getLogger(__name__)

# The time to the next try after an error of the other integration.
RETRY_DELAY = 60.0

# 1 action can cause many changes. 1 run after this many seconds sees them all.
DELAY = 1.0


class Runner:
    """Runs *job* after a request, 1 run at a time.

    Requests close together give 1 run. A request during a run gives 1 more run, because
    the first one can have missed the change. A ``Debouncer`` drops that request.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        job: Callable[[], Awaitable[None]],
    ) -> None:
        self._hass = hass
        self._entry = entry
        self._job = job
        self._lock = asyncio.Lock()
        self._timer: CALLBACK_TYPE | None = None
        self._due = 0.0
        #: A run waits for the lock. It will see each change up to now.
        self._waiting = False
        self._failed = False
        entry.async_on_unload(self._async_cancel)

    @callback
    def async_request(self, delay: float = DELAY) -> None:
        """Run the job in *delay* seconds, or sooner if an earlier request says so."""
        due = self._hass.loop.time() + delay
        if self._timer is not None:
            if self._due <= due:
                return
            self._timer()
        self._due = due
        self._timer = async_call_later(self._hass, delay, self._async_start)

    async def async_run(self) -> None:
        """Run the job now, after the run that is in progress."""
        async with self._lock:
            self._waiting = False
            try:
                await self._job()
            except MediaError as err:
                # The document changed during the run, and that change asks for the next
                # run. Or the store is closed, and no run comes after this one.
                _LOGGER.debug("%s stopped: %r", self._job.__qualname__, err)

    @callback
    def async_try_later(self, what: str, err: Exception) -> None:
        """Log an error 1 time as a warning, and run the job again later."""
        level = logging.DEBUG if self._failed else logging.WARNING
        self._failed = True
        _LOGGER.log(
            level, "%s. The next try is in %d seconds: %r", what, RETRY_DELAY, err
        )
        self.async_request(RETRY_DELAY)

    @callback
    def async_worked(self) -> None:
        """Let the next error be a warning again."""
        self._failed = False

    @callback
    def _async_start(self, _now: datetime) -> None:
        self._timer = None
        if self._waiting:
            return
        self._waiting = True
        self._entry.async_create_background_task(
            self._hass, self.async_run(), f"{self._entry.domain} {self._job.__name__}"
        )

    @callback
    def _async_cancel(self) -> None:
        if self._timer is not None:
            self._timer()
            self._timer = None
