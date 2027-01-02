"""Runs a job soon after something changed, and calls the other integrations.

Each link to another integration uses both parts. A call that hangs would hold the lock
of its link, so each call has a time limit.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, Context, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_call_later

from .core.fields import MediaError
from .core.schedule import Schedule

_LOGGER = logging.getLogger(__name__)

# The time to the next try after an error of the other integration.
RETRY_DELAY = 60.0

# 1 action can cause many changes. 1 run after this many seconds sees them all.
DELAY = 1.0

# Another integration has this many seconds for an answer.
CALL_TIMEOUT = 60.0

#: What a call of another integration, or a reply with another shape, can raise. A
#: ``MediaError`` is a ``ValueError``, so catch it first.
FAILURES = (
    HomeAssistantError,
    LookupError,
    TimeoutError,
    TypeError,
    ValueError,
    vol.Invalid,
)


async def async_call(
    hass: HomeAssistant,
    domain: str,
    service: str,
    data: dict[str, Any],
    *,
    reply: bool = False,
    context: Context | None = None,
) -> Any:
    """Call a service of another integration, and wait for its end."""
    async with asyncio.timeout(CALL_TIMEOUT):
        return await hass.services.async_call(
            domain, service, data, blocking=True, context=context, return_response=reply
        )


class Runner:
    """Runs *job* after a request, 1 run at a time.

    ``core/schedule.py`` decides when. A ``Debouncer`` of Home Assistant drops a request
    during a run.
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
        self._schedule = Schedule()
        self._timer: CALLBACK_TYPE | None = None
        entry.async_on_unload(self._async_cancel)

    @callback
    def async_request(self, delay: float = DELAY) -> None:
        """Run the job in *delay* seconds, or sooner if an earlier request says so."""
        if self._schedule.request(self._hass.loop.time() + delay):
            self._async_cancel()
            self._timer = async_call_later(self._hass, delay, self._async_start)

    async def async_run(self) -> None:
        """Run the job now, after the run that is in progress."""
        async with self._lock:
            self._schedule.begin()
            try:
                await self._job()
            except MediaError as err:
                # The document changed during the run, and that change asks for the next
                # run. Or the store is closed, and no run comes after this one.
                _LOGGER.debug("%s stopped: %r", self._job.__qualname__, err)

    @callback
    def async_try_later(self, what: str, err: Exception) -> None:
        """Log an error 1 time as a warning, and run the job again later."""
        level = logging.WARNING if self._schedule.fail() else logging.DEBUG
        _LOGGER.log(
            level, "%s. The next try is in %d seconds: %r", what, RETRY_DELAY, err
        )
        self.async_request(RETRY_DELAY)

    @callback
    def async_worked(self) -> None:
        """Let the next error be a warning again."""
        self._schedule.work()

    @callback
    def _async_start(self, _now: datetime) -> None:
        self._timer = None
        if self._schedule.fire():
            self._entry.async_create_background_task(
                self._hass,
                self.async_run(),
                f"{self._entry.domain} {self._job.__name__}",
            )

    @callback
    def _async_cancel(self) -> None:
        if self._timer is not None:
            self._timer()
            self._timer = None
