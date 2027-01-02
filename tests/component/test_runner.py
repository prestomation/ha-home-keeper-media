"""The timer and the lock of a link. ``core/schedule.py`` has a model test."""

from __future__ import annotations

import asyncio
from datetime import timedelta
from unittest.mock import patch

import pytest
from conftest import settle
from ha_harness import async_fire_time_changed
from homeassistant.util import dt as dt_util

from custom_components.home_keeper_media import runner as runner_module
from custom_components.home_keeper_media.runner import DELAY, Runner, async_call


class Job:
    """A job that waits in each run until the test lets it go on."""

    def __init__(self) -> None:
        self.now = self.most = self.ended = 0
        self.gate = asyncio.Semaphore(0)

    async def run(self) -> None:
        self.now += 1
        self.most = max(self.most, self.now)
        try:
            await self.gate.acquire()
        finally:
            self.now -= 1
        self.ended += 1


@pytest.fixture
def job() -> Job:
    return Job()


@pytest.fixture
def runner(hass, media_entry, job) -> Runner:
    return Runner(hass, media_entry, job.run)


async def fire(hass, seconds: float = DELAY) -> None:
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=seconds + 0.5))
    await hass.async_block_till_done()


async def test_1_run_at_a_time(hass, runner, job) -> None:
    runner.async_request()
    await fire(hass)
    # Such as a change of a place in the library.
    direct = hass.async_create_background_task(runner.async_run(), "direct")
    runner.async_request()
    await fire(hass)
    assert job.now == 1
    for _ in range(3):
        job.gate.release()
    await direct
    await hass.async_block_till_done(wait_background_tasks=True)
    assert (job.most, job.ended) == (1, 3)


async def test_a_request_during_a_run_gives_1_more_run(hass, runner, job) -> None:
    runner.async_request()
    await fire(hass)
    for _ in range(3):
        runner.async_request()
        await fire(hass)
    for _ in range(4):
        job.gate.release()
    await hass.async_block_till_done(wait_background_tasks=True)
    assert job.ended == 2


async def test_the_sooner_request_counts(hass, runner, job) -> None:
    job.gate.release()
    runner.async_request(100)
    runner.async_request()
    runner.async_request(200)
    await fire(hass)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert job.ended == 1
    job.gate.release()
    await fire(hass, 300)
    await hass.async_block_till_done(wait_background_tasks=True)
    assert job.ended == 1


async def test_an_unload_stops_the_timer(hass, media_entry, runner, job) -> None:
    runner.async_request()
    assert await hass.config_entries.async_unload(media_entry.entry_id)
    await settle(hass)
    assert (job.now, job.ended) == (0, 0)


async def test_a_call_that_hangs_ends(hass) -> None:
    async def hang(_call) -> None:
        await asyncio.Event().wait()

    hass.services.async_register("other", "hang", hang)
    with (
        patch.object(runner_module, "CALL_TIMEOUT", 0.01),
        pytest.raises(runner_module.FAILURES),
    ):
        await async_call(hass, "other", "hang", {})
