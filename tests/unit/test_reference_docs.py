"""docs/EVENTS.md, docs/SECURITY.md and docs/INTEGRATING.md name what the code has."""

from __future__ import annotations

import re
from pathlib import Path

from custom_components.home_keeper_media import api_surface

DOCS = Path(__file__).resolve().parents[2] / "docs"


def _rows(name: str, heading: str) -> list[list[str]]:
    """The cells of each row of the first table below a heading."""
    text = (DOCS / name).read_text(encoding="utf-8")
    section = re.split(r"^## ", text.partition(f"\n## {heading}\n")[2], flags=re.M)[0]
    lines = [line for line in section.splitlines() if line.startswith("|")]
    return [[c.strip() for c in line.strip("|").split("|")] for line in lines[2:]]


def _names(cell: str) -> list[str]:
    return re.findall(r"`([^`]+)`", cell)


def test_the_events() -> None:
    rows = _rows("EVENTS.md", "Events")
    found = {_names(name)[0]: tuple(_names(data)) for name, _, data in rows}
    assert found == {event.name: event.fields for event in api_surface.EVENTS}
    assert len(rows) == len(found)


def test_the_access_of_each_service() -> None:
    rows = _rows("SECURITY.md", "Services")
    found = {name: row[1] for row in rows for name in _names(row[0])}
    assert set(found) == {spec.name for spec in api_surface.SERVICES}
    for spec in api_surface.SERVICES:
        assert found[spec.name].startswith("Admin") is spec.admin_only, spec.name


def test_the_access_of_each_other_command() -> None:
    rows = _rows("SECURITY.md", "Websocket commands")[1:]
    found = {_names(row[0])[0]: row[1].startswith("Admin") for row in rows}
    services = {f"home_keeper_media/{spec.name}" for spec in api_surface.SERVICES}
    assert found == {
        spec.name: spec.admin_only
        for spec in api_surface.WEBSOCKET_COMMANDS
        if spec.name not in services
    }


def test_the_access_of_each_http_method() -> None:
    rows = _rows("SECURITY.md", "HTTP address")
    found = {(_names(row[0])[0], _names(row[1])[0]): row[2] for row in rows}
    assert set(found) == {(c.method, c.path) for c in api_surface.HTTP_CALLS}
    for call in api_surface.HTTP_CALLS:
        access = found[call.method, call.path]
        assert access.startswith("Admin") is call.admin_only


def test_the_groups_of_services() -> None:
    names = [n for row in _rows("INTEGRATING.md", "Services") for n in _names(row[1])]
    places = {
        f"{verb}_{noun}"
        for verb in ("add", "update", "delete")
        for noun in ("bookcase", "shelf")
    }
    found = (set(names) - {"bookcase", "shelf"}) | places
    assert found == {spec.name for spec in api_surface.SERVICES}
