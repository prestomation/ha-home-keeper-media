"""Fixtures for the component tier: a real Home Assistant in the test process.

``pytest-homeassistant`` gives a real ``hass`` with real registries and config entries,
and mocks the I/O. It pulls in ``pytest-socket``, so this tier never runs in the same
pytest call as the Docker tier. Run it with ``bash ci/test-python-component.sh``.

Home Keeper is a fake here (``fake_home_keeper/custom_components/home_keeper``).
``custom_components`` is a namespace package, so the fake directory on ``sys.path``
adds ``home_keeper`` next to this integration. ``LIBRARY_SRC`` names a checkout of Home
Keeper Library. With it, the real library is there too, and ``with_library/`` runs.

3 checks are autouse, so a new test gets them with no extra work:

* **Loop steps.** Asyncio debug mode is on and every event-loop step of the test body is
  timed. A step over :data:`LOOP_STEP_BUDGET` fails the test. A test that must do a long
  step says why with ``@pytest.mark.loop_steps_opt_out(reason=...)``.
* **Logs.** A WARNING or ERROR from this integration or from Home Assistant's template
  helper fails the test. A test that provokes one on purpose names it with
  ``@pytest.mark.allowed_log(pattern, reason=...)``.
* **Blocking calls.** A test in which this integration blocks the loop fails.

``test_opt_outs.py`` lists every test that opts out.
"""

from __future__ import annotations

import asyncio
import gc
import logging
import os
import re
import sys
import threading
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from blockbuster import BlockBuster, blockbuster_ctx

ROOT = Path(__file__).resolve().parents[2]
LIBRARY_SRC = os.environ.get("LIBRARY_SRC", "")
_PATHS = [
    ROOT,
    Path(__file__).parent / "fake_home_keeper",
    ROOT / "tests" / "fake_tmdb",
]
if LIBRARY_SRC:
    _PATHS.append(Path(LIBRARY_SRC).resolve())
for _path in _PATHS:
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

# Import the namespace package now. Home Assistant imports ``custom_components`` when it
# starts, with the test config directory of the harness first on ``sys.path``, and that
# directory has a regular ``custom_components`` package that would hide the others.
import server as tmdb_server  # noqa: E402
from ha_harness import (  # noqa: E402
    AiohttpClientMockResponse,
    MockConfigEntry,
    async_fire_time_changed,
)
from homeassistant.core import Context, HomeAssistant  # noqa: E402
from homeassistant.helpers import entity_registry as er  # noqa: E402
from homeassistant.util import dt as dt_util  # noqa: E402

import custom_components  # noqa: E402, F401
from custom_components.home_keeper_media import tmdb_client  # noqa: E402
from custom_components.home_keeper_media.const import (  # noqa: E402
    CONF_TMDB_TOKEN,
    DOMAIN,
)
from custom_components.home_keeper_media.home_keeper import RECHECK_DELAY  # noqa: E402
from custom_components.home_keeper_media.runner import DELAY  # noqa: E402

collect_ignore = [] if LIBRARY_SRC else ["with_library"]

#: The longest event-loop step a component test may take, with asyncio debug on.
#: A shared CI runner is several times slower than a workstation and varies.
LOOP_STEP_BUDGET = 0.25

#: The loggers whose WARNING and ERROR records fail a test.
CHECKED_LOGGERS = (
    "custom_components.home_keeper_media",
    "homeassistant.helpers.template",
)


class LoopSteps:
    """Times every event-loop step (each ``Handle._run``) while it is on.

    The time is the CPU time of the thread. With the time of a clock, a test fails by
    chance when other programs keep the machine busy. A step that only waits is a
    blocking call, which the ``blockbuster`` fixture finds.

    The time of a full garbage collection in a step does not count. It walks all objects
    of Home Assistant and of the tests, and it comes in any step. So its time says
    nothing about that step. The other collections walk only new objects and count.
    """

    def __init__(self) -> None:
        self.on = False
        self._clear()

    def _clear(self) -> None:
        self.longest = 0.0
        self.where = ""
        self.samples: list[float] = []

    async def start_over(self) -> None:
        """End the current step, then forget every step so far.

        A step is timed when it ends. So the work before this call is in the same step
        as the work after it, unless the step ends here. There is no other way to clear
        the times, so a test cannot count its own preparation.
        """
        await asyncio.sleep(0)
        self._clear()

    @staticmethod
    def describe(handle: asyncio.Handle) -> str:
        owner = getattr(handle._callback, "__self__", None)
        if isinstance(owner, asyncio.Task):
            coro = owner.get_coro()
            return getattr(coro, "__qualname__", repr(coro))
        callback = handle._callback
        return str(getattr(callback, "__qualname__", repr(callback)))[:200]

    def install(self) -> Iterator[None]:
        original = asyncio.events.Handle._run
        steps = self
        thread = threading.get_ident()
        collected = collection = 0.0

        def note_collection(phase: str, info: dict[str, int]) -> None:
            nonlocal collected, collection
            if info["generation"] != 2 or threading.get_ident() != thread:
                return
            if phase == "start":
                collection = time.thread_time()
            else:
                collected += time.thread_time() - collection

        def timed(handle: asyncio.Handle) -> None:
            if not steps.on:
                return original(handle)
            before = collected
            start = time.thread_time()
            try:
                return original(handle)
            finally:
                spent = time.thread_time() - start - (collected - before)
                steps.samples.append(spent)
                if spent > steps.longest:
                    steps.longest = spent
                    steps.where = steps.describe(handle)

        gc.callbacks.append(note_collection)
        asyncio.events.Handle._run = timed  # type: ignore[method-assign]
        try:
            yield
        finally:
            asyncio.events.Handle._run = original  # type: ignore[method-assign]
            gc.callbacks.remove(note_collection)


@pytest.fixture(autouse=True)
async def loop_steps(request: pytest.FixtureRequest) -> AsyncIterator[LoopSteps]:
    """Fail a test whose body holds the event loop longer than the budget."""
    steps = LoopSteps()
    loop = asyncio.get_running_loop()
    debug, slow = loop.get_debug(), loop.slow_callback_duration
    loop.set_debug(True)
    loop.slow_callback_duration = 0.05
    gen = steps.install()
    next(gen)
    steps.on = True
    try:
        yield steps
    finally:
        steps.on = False
        next(gen, None)
        loop.set_debug(debug)
        loop.slow_callback_duration = slow
    if request.node.get_closest_marker("loop_steps_opt_out") is not None:
        return
    assert steps.longest <= LOOP_STEP_BUDGET, (
        f"1 event-loop step took {steps.longest * 1000:.0f} ms in {steps.where} "
        f"(budget {LOOP_STEP_BUDGET * 1000:.0f} ms)"
    )


@pytest.fixture(autouse=True)
def checked_logs(
    request: pytest.FixtureRequest, caplog: pytest.LogCaptureFixture
) -> Iterator[None]:
    """Fail a test that logs a WARNING or ERROR from a checked logger."""
    caplog.set_level(logging.WARNING)
    yield
    allowed = [
        re.compile(marker.args[0])
        for marker in request.node.iter_markers("allowed_log")
    ]
    bad = [
        f"{record.name} {record.levelname}: {record.getMessage()}"
        for record in caplog.get_records("call") + caplog.get_records("setup")
        if record.levelno >= logging.WARNING
        and record.name.startswith(CHECKED_LOGGERS)
        and not any(pattern.search(record.getMessage()) for pattern in allowed)
    ]
    assert bad == [], "Home Keeper Media logged a warning or an error:\n" + "\n".join(
        bad
    )


@pytest.fixture(autouse=True)
def blockbuster() -> Iterator[BlockBuster]:
    """Fail a test when this integration blocks the event loop.

    Blockbuster raises ``BlockingError`` when a blocking call (file and socket I/O,
    sleep, and others) runs on the event loop thread. It looks only at calls with a
    frame of this integration in the stack, because Home Assistant and its harness do
    blocking work of their own.
    """
    with blockbuster_ctx("custom_components.home_keeper_media") as bb:
        # The harness logs to a stream handler on the loop thread. A running Home
        # Assistant logs through a queue, so this write is a test artifact.
        bb.functions["io.TextIOWrapper.write"].can_block_in(
            "logging/__init__.py", "emit"
        )
        yield bb


@pytest.fixture
def hass_config_dir(hass_tmp_config_dir: str) -> str:
    """A temporary config directory, so a test writes nothing into the repository."""
    return hass_tmp_config_dir


@pytest.fixture
def hass(hass: HomeAssistant, tmp_path: Path) -> HomeAssistant:
    """Home Assistant with its own config directory, before each config entry.

    The harness of an older version has 1 directory for all tests.
    """
    hass.config.config_dir = str(tmp_path)
    return hass


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: Any) -> Any:
    """Load the custom integrations in each test."""
    return enable_custom_integrations


@pytest.fixture
async def hk_entry(hass) -> MockConfigEntry:
    """A loaded config entry of the fake Home Keeper."""
    entry = MockConfigEntry(domain="home_keeper", title="Home Keeper")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


@pytest.fixture
async def media_entry(hass) -> MockConfigEntry:
    """A loaded config entry of Home Keeper Media. Ask for ``hk_entry`` first."""
    entry = MockConfigEntry(domain=DOMAIN, title="Home Keeper Media", data={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def recheck(hass) -> None:
    """Let the check run that waits after a change of a Home Keeper entry."""
    async_fire_time_changed(
        hass, dt_util.utcnow() + timedelta(seconds=RECHECK_DELAY + 1)
    )
    await hass.async_block_till_done(wait_background_tasks=True)


async def settle(hass, runs: int = 4) -> None:
    """Let each link do its runs. 1 run can cause the next one."""
    for _ in range(runs):
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=DELAY + 1))
        await hass.async_block_till_done(wait_background_tasks=True)


@pytest.fixture
async def media(hass, hk_entry, media_entry) -> Any:
    """The data of the loaded entry, with Home Keeper, after the first runs."""
    await settle(hass)
    return media_entry.runtime_data


def add_person(hass, person_id: str, user_id: str | None = None) -> None:
    """Add a person. ``alex`` has the entity ``person.alex`` and the name ``Alex``."""
    hass.states.async_set(
        f"person.{person_id}",
        "home",
        {"id": person_id, "user_id": user_id, "friendly_name": person_id.title()},
    )


@pytest.fixture
def library_list(hass) -> str:
    """A to-do list of Home Keeper Library, such as the books that a person wants."""
    registry = er.async_get(hass)
    key = ("todo", "home_keeper_library", "alex_want")
    entity_id = registry.async_get_or_create(*key).entity_id
    hass.states.async_set(entity_id, "0")
    return str(entity_id)


@pytest.fixture
def alex(hass, hass_admin_user: Any) -> Any:
    """Alex is an admin."""
    add_person(hass, "alex", hass_admin_user.id)
    return hass_admin_user


@pytest.fixture
def sam(hass, hass_read_only_user: Any) -> Any:
    """Sam is not an admin."""
    # As each user of Home Assistant who is not an admin, Sam can control entities.
    hass_read_only_user.mock_policy({"entities": True})
    add_person(hass, "sam", hass_read_only_user.id)
    return hass_read_only_user


Call = Callable[..., Awaitable[dict[str, Any]]]


@pytest.fixture
def call(hass) -> Call:
    """Call a service and get its reply. ``user`` is who calls it."""

    async def run(service: str, user: Any = None, **data: Any) -> dict[str, Any]:
        context = Context(user_id=user.id) if user else Context()
        return await hass.services.async_call(
            DOMAIN, service, data, blocking=True, return_response=True, context=context
        )

    return run


@pytest.fixture
async def home(hass, media, call) -> dict[str, str]:
    """1 room with 1 bookcase and 2 shelves, and 1 movie on the first shelf: the ids."""
    ids = {"room": (await call("add_room", name="Den"))["room"]["id"]}
    case = await call("add_bookcase", room_id=ids["room"], name="Case")
    ids["bookcase"] = case["bookcase"]["id"]
    for key, name in (("shelf", "Top"), ("low", "Low")):
        row = await call("add_shelf", bookcase_id=ids["bookcase"], name=name)
        ids[key] = row["shelf"]["id"]
    item = await call("add_item", title="Night Ferry", copy={"shelf_id": ids["shelf"]})
    ids |= {"item": item["item"]["id"], "copy": item["item"]["copies"][0]["id"]}
    return ids


class FakeTmdb:
    """TMDB with the invented records of ``tests/fake_tmdb``.

    ``answer`` replaces the reply of each address that has its key in it. It is a status
    with a body and headers, or an error to raise. ``hold`` stops each read until a test
    sets it.
    """

    def __init__(self, mocker: Any) -> None:
        self._mocker = mocker
        self.token = tmdb_server.TOKEN
        self.answer: dict[str, Any] = {}
        self.hold: asyncio.Event | None = None
        self.waiting = asyncio.Event()
        mocker.get(
            re.compile(r"^https://(api\.themoviedb|image\.tmdb)\.org/"),
            side_effect=self._reply,
        )

    @property
    def calls(self) -> list[Any]:
        """The address of each request."""
        return [call[1] for call in self._mocker.mock_calls]

    @property
    def headers(self) -> list[dict[str, str]]:
        """The headers of each request."""
        return [call[3] for call in self._mocker.mock_calls]

    def paths(self) -> list[str]:
        """The path of each request since the last call of this method."""
        paths = [url.path for url in self.calls]
        self._mocker.mock_calls.clear()
        return paths

    async def _reply(self, method: str, url: Any, _data: Any) -> Any:
        sent = self._mocker.mock_calls[-1][3].get("Authorization")
        if self.hold is not None:
            self.waiting.set()
            await self.hold.wait()
        status, body, _ = tmdb_server.reply(str(url), sent)
        headers = {}
        for key, answer in self.answer.items():
            if key in str(url):
                if isinstance(answer, Exception):
                    raise answer
                status, body, *more = answer
                headers = more[0] if more else {}
        return AiohttpClientMockResponse(
            method, url, status=status, response=body, headers=headers
        )


@pytest.fixture
def tmdb(aioclient_mock, monkeypatch) -> FakeTmdb:
    """TMDB for a test, with no time between 2 requests."""
    monkeypatch.setattr(tmdb_client, "INTERVAL", 0.0)
    return FakeTmdb(aioclient_mock)


@pytest.fixture
async def keyed(hass, tmdb, hk_entry) -> MockConfigEntry:
    """A loaded config entry with a token of TMDB. It writes real files."""
    data = {CONF_TMDB_TOKEN: tmdb.token}
    entry = MockConfigEntry(domain=DOMAIN, title="Home Keeper Media", data=data)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await settle(hass)
    return entry
