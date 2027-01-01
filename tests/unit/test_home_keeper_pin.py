"""The Home Keeper of the Docker tiers is a stable release, named in 1 file."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_the_pin_is_a_stable_release() -> None:
    text = (ROOT / "ci" / "companions.env").read_text(encoding="utf-8")
    assert re.search(r"^HOME_KEEPER_REF=v\d+\.\d+\.\d+$", text, re.M)
