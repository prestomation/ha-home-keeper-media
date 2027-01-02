"""Runs 1 job at a time, and each one to its end. The store and the posters use it."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from .core.fields import MediaError


class Alone:
    """A queue of jobs that must not run at the same time.

    A job goes on when its caller is cancelled, such as the script of an automation that
    starts again. So the unload can wait for it with :meth:`async_close`.
    """

    def __init__(self, hass: HomeAssistant, name: str) -> None:
        self._hass = hass
        self._name = name
        self._lock = asyncio.Lock()
        self._closed = False

    async def async_run[T](self, job: Callable[[], Awaitable[T]]) -> T:
        """Run *job* after the other jobs, and give its result or its error.

        After the unload, raise ``MediaError`` with the key ``not_loaded``.
        """

        async def run() -> T | MediaError | HomeAssistantError:
            try:
                async with self._lock:
                    if self._closed:
                        raise MediaError("not_loaded")
                    return await job()
            except (MediaError, HomeAssistantError) as err:
                # An error that the task raises is in the log if the caller is gone.
                return err

        result = await asyncio.shield(self._hass.async_create_task(run(), self._name))
        if isinstance(result, MediaError | HomeAssistantError):
            raise result
        return result

    async def async_close(self) -> None:
        """Wait for the job that runs, and refuse each later one."""
        self._closed = True
        await self.async_wait()

    async def async_wait(self) -> None:
        """Wait for each job that came before."""
        async with self._lock:
            pass
