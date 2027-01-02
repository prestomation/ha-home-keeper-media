"""The blockbuster fixture of this tier is on, and it sees a call of the integration."""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest
from blockbuster import BlockingError

COMPONENT = Path(__file__).resolve().parents[2] / "custom_components/home_keeper_media"


async def test_a_blocking_call_of_the_integration_fails() -> None:
    # The name of the file makes this a frame of the integration.
    code = compile("time.sleep(0)", str(COMPONENT / "probe.py"), "exec")
    with pytest.raises(BlockingError):
        exec(code, {"time": time, "__name__": "custom_components.home_keeper_media.x"})


async def test_a_blocking_call_of_another_module_passes() -> None:
    os.stat(COMPONENT)
