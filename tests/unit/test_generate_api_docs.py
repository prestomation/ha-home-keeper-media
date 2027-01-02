"""The API reference has each call, field and event, with the text of the dialogs."""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).parents[2]
_spec = importlib.util.spec_from_file_location(
    "generate_api_docs", ROOT / "ci" / "generate_api_docs.py"
)
assert _spec and _spec.loader
gen = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gen)

#: Runs the script of the first argument, and stops an import of Home Assistant.
_ALONE = """
import runpy, sys
sys.modules["homeassistant"] = None
del sys.argv[0]
runpy.run_path(sys.argv[0], run_name="__main__")
"""


@pytest.fixture(scope="module")
def page() -> str:
    described = yaml.safe_load((gen.COMPONENT / "services.yaml").read_text("utf-8"))
    strings = json.loads((gen.COMPONENT / "strings.json").read_text("utf-8"))
    return gen.render(gen.load_surface(), described, strings)


def test_the_script_runs_alone(page: str) -> None:
    """The docs build runs it with no Home Assistant and no stubs of the tests."""
    script = ROOT / "ci" / "generate_api_docs.py"
    done = subprocess.run(
        [sys.executable, "-c", _ALONE, str(script), "--stdout"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == page.strip()


def test_each_name_is_there(page: str) -> None:
    surface = gen.load_surface()
    for call in surface.SERVICES:
        assert f"### `home_keeper_media.{call.name}`\n" in page
    for name in [*surface.WEBSOCKET_COMMANDS, *surface.EVENTS]:
        assert f"| `{name.name}` |" in page


def test_a_service_has_its_gate_and_fields(page: str) -> None:
    part = page.split("### `home_keeper_media.set_status`")[1].split("###")[0]
    assert "**All users**.\n" in part
    assert "| `item_id` (required) | Item | text | The ID of the item. |" in part
    assert "| `rating` | Rating | number (min 1, max 5) |" in part
    assert "**Admin only**. Ask for the reply" in page


def test_cells() -> None:
    assert gen.cell("a |\n b") == r"a \| b"
    choice = {"select": {"options": ["a", {"value": "b"}]}}
    assert gen.selector(choice) == "select (a, b)"
    assert gen.selector({"text": None}) == "text"
    assert gen.selector(None) == ""


def test_the_map_of_the_site_knows_the_page() -> None:
    text = (ROOT / "website" / "scripts" / "doc-map.mjs").read_text("utf-8")
    entry = re.search(r"out: 'api.md'.*?title: '([^']+)'.*?pos: (\d+)", text, re.S)
    assert entry
    assert (entry[1], int(entry[2])) == (gen.TITLE, gen.POSITION)
