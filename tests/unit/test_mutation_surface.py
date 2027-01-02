"""Every module of the pure core is in the mutation gate, and each other pure one."""

from __future__ import annotations

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CORE = Path("custom_components/home_keeper_media/core")
#: Pure, but it also needs the queue of ``scan_kit``, which the core cannot import.
MORE = {"custom_components/home_keeper_media/scan_rows.py"}


def test_each_core_module_is_mutated() -> None:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    modules = {
        str(CORE / path.name)
        for path in (ROOT / CORE).glob("*.py")
        if path.name != "__init__.py"
    }
    assert set(config["tool"]["mutmut"]["only_mutate"]) == modules | MORE
