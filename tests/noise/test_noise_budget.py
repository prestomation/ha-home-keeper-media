"""Noise budget: how much each action writes to the logbook, the store and the repairs.

Each test is 1 named scenario. It does 1 action on the shared Home Assistant and checks
the counts against ``baseline.json``: logbook rows, flips to and from unavailable,
``home_keeper_media_*`` events, store writes, entry reloads and repair issue changes.

The scenarios run in file order and share state. Run the file whole, with
``bash ci/test-noise.sh``. Each new service adds its scenario here, and a second call
with the same data adds one that is pinned at 0.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import time
from typing import Any

from conftest import HA_URL, Baseline, HomeAssistantClient, check, measure

HOME_KEEPER_ENTRY = "home_keeper_test_entry"


def _run(
    ha: HomeAssistantClient, baseline: Baseline, name: str, action: Any, **kw: Any
) -> None:
    measured, _result = measure(ha, action, **kw)
    check(baseline, name, measured)


def test_cold_start(ha: HomeAssistantClient, baseline: Baseline) -> None:
    # The counts since the probe set up, which is before the integration. Runs first.
    boot = dt.datetime.now(dt.UTC) - dt.timedelta(minutes=10)
    _run(ha, baseline, "cold_start", None, reset=False, since=boot)


def test_idle(ha: HomeAssistantClient, baseline: Baseline) -> None:
    _run(ha, baseline, "idle", lambda: time.sleep(20))


def test_home_keeper_reload(ha: HomeAssistantClient, baseline: Baseline) -> None:
    # A reload unloads Home Keeper for a moment. The user must see no repair issue.
    _run(
        ha,
        baseline,
        "home_keeper_reload",
        lambda: ha.call(
            "homeassistant", "reload_config_entry", {"entry_id": HOME_KEEPER_ENTRY}
        ),
    )


def test_restart(ha: HomeAssistantClient, baseline: Baseline) -> None:
    # Runs last: a restart sets the counts of the probe to 0.
    def restart() -> None:
        # The connection can close before the reply.
        with contextlib.suppress(Exception):
            ha.call("homeassistant", "restart", {})
        # Wait for the old process to stop, so wait_running sees the new one.
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            try:
                ha.http.get(f"{HA_URL}/api/", timeout=2)
            except Exception:
                break
            time.sleep(0.5)
        ha.wait_running()

    _run(ha, baseline, "restart", restart, reset=False)
