"""Architecture rules that the code must keep. Each one is easy to break by accident.

* **The core is pure.** ``core/`` imports only the standard library and itself, so the
  unit tier and the mutation gate can run it with no Home Assistant.
* **The core reads no clock.** The caller gives the time, so a test can choose it.
* **No reload for a data change.** A reload of the config entry makes every entity go
  ``unavailable`` and back. Only the places in :data:`RELOAD_ALLOWED` may reload.

The rules are in ``.amazonq/rules/architecture.md``. Each check runs on a snippet too,
so a check that finds nothing is known to work.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import pytest

COMPONENT = (
    Path(__file__).resolve().parents[2] / "custom_components" / "home_keeper_media"
)
CORE = sorted((COMPONENT / "core").rglob("*.py"))
ALL = sorted(COMPONENT.rglob("*.py"))
PACKAGE = "custom_components.home_keeper_media.core"

#: ``(module, function)`` that may reload the config entry, and why.
RELOAD_ALLOWED: dict[tuple[str, str], str] = {}

#: The calls that read the clock, as the last 2 parts of the dotted name.
CLOCK = {
    "datetime.now",
    "datetime.utcnow",
    "datetime.today",
    "date.today",
    "time.time",
    "time.time_ns",
    "time.monotonic",
    "time.perf_counter",
    "time.localtime",
    "time.gmtime",
}
#: The same calls after ``from time import ...``.
CLOCK_NAMES = {name.split(".")[1] for name in CLOCK if name.startswith("time.")}


def impure_imports(source: str) -> list[str]:
    """Each import that is not the standard library and not the core itself."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level == 1:
                continue
            names = ["." * node.level + (node.module or "")]
        else:
            continue
        found += [
            name
            for name in names
            if name.split(".")[0] not in sys.stdlib_module_names
            and name != PACKAGE
            and not name.startswith(PACKAGE + ".")
        ]
    return found


def clock_reads(source: str) -> list[str]:
    """Each use of a name that reads the clock, a call or not."""
    tree = ast.parse(source)
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            name = ".".join(ast.unparse(node).split(".")[-2:])
            if name in CLOCK:
                found.append(name)
        elif isinstance(node, ast.ImportFrom) and node.module == "time":
            found += [a.name for a in node.names if a.name in CLOCK_NAMES]
    return found


def _real_name(name: str) -> str:
    """*name* without the renaming of the mutation gate.

    In its ``mutants/`` copy, mutmut keeps each function as ``x_<name>__mutmut_<n>``
    (``xǁ<class>ǁ<name>__mutmut_<n>`` for a method) beside a wrapper of the real name.
    """
    if "__mutmut_" not in name:
        return name
    name = name.split("__mutmut_")[0]
    return name.rsplit("ǁ", 1)[-1] if "ǁ" in name else name.removeprefix("x_")


def reloads(source: str) -> set[str]:
    """The name of each function that reloads a config entry."""
    found: set[str] = set()

    def visit(node: ast.AST, owner: str) -> None:
        for child in ast.iter_child_nodes(node):
            inner = owner
            if isinstance(child, ast.FunctionDef | ast.AsyncFunctionDef):
                inner = _real_name(child.name)
            if isinstance(child, ast.Attribute) and child.attr in (
                "async_reload",
                "async_schedule_reload",
            ):
                found.add(inner)
            visit(child, inner)

    visit(ast.parse(source), "<module>")
    return found


def test_the_core_is_there() -> None:
    assert CORE


@pytest.mark.skipif(
    not (COMPONENT.parents[1] / ".git").exists(),
    reason="mutmut adds its own import to each module of its copy",
)
@pytest.mark.parametrize("path", CORE, ids=lambda p: p.name)
def test_the_core_imports_only_the_standard_library_and_itself(path: Path) -> None:
    assert impure_imports(path.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("path", CORE, ids=lambda p: p.name)
def test_the_core_reads_no_clock(path: Path) -> None:
    found = clock_reads(path.read_text(encoding="utf-8"))
    assert found == [], "Take the time from the caller."


def test_only_the_allowed_places_reload_the_entry() -> None:
    found = {
        (str(path.relative_to(COMPONENT)), name)
        for path in ALL
        for name in reloads(path.read_text(encoding="utf-8"))
    }
    # A place that reloads and is not in the list, or a stale row of the list.
    assert found == set(RELOAD_ALLOWED)


def test_the_import_check_sees_each_form() -> None:
    source = (
        "import json, voluptuous\n"
        "from homeassistant.core import callback\n"
        "from .. import const\n"
        "from ..store import Store\n"
        "from .models import State\n"
        "from . import rules\n"
        f"from {PACKAGE}.fields import text\n"
        "def f():\n    import requests\n"
    )
    assert impure_imports(source) == [
        "voluptuous",
        "homeassistant.core",
        "..",
        "..store",
        "requests",
    ]


@pytest.mark.parametrize(
    ("line", "found"),
    [
        ("datetime.now(UTC)", ["datetime.now"]),
        ("datetime.datetime.utcnow()", ["datetime.utcnow"]),
        ("dt.date.today()", ["date.today"]),
        ("field(default_factory=datetime.now)", ["datetime.now"]),
        ("from time import time", ["time"]),
        ("ctx.now", []),
        ("date.fromisoformat(value)", []),
    ],
)
def test_the_clock_check_sees_each_form(line: str, found: list[str]) -> None:
    assert clock_reads(line) == found


def test_the_reload_check_names_the_function() -> None:
    source = (
        "async def async_save(hass, entry):\n"
        "    hass.config_entries.async_schedule_reload(entry.entry_id)\n"
        "async def x_async_load__mutmut_3(hass, entry):\n"
        "    await hass.config_entries.async_reload(entry.entry_id)\n"
    )
    assert reloads(source) == {"async_save", "async_load"}
    assert _real_name("xǁStoreǁ_save__mutmut_orig") == "_save"
