"""``api_surface.py`` names exactly the surfaces that the code has."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
import surface_scan as scan

from custom_components.home_keeper_media import api_surface
from custom_components.home_keeper_media.core import projections


def _names(rows) -> list[str]:
    return [row.name for row in rows]


def test_every_service_comes_from_the_table() -> None:
    assert [name for source in scan.sources() for name in scan.services(source)] == []
    loops = {
        path.name: len(scan.table_loops(path.read_text(encoding="utf-8")))
        for path in scan.FILES
    }
    assert {name: n for name, n in loops.items() if n} == {
        "services.py": 1,
        "websocket_api.py": 1,
    }


def test_every_websocket_command_is_declared() -> None:
    found = [n for source in scan.sources() for n in scan.websocket_commands(source)]
    twins = [f"{scan.DOMAIN}/{name}" for name in _names(api_surface.SERVICES)]
    assert sorted(found + twins) == sorted(_names(api_surface.WEBSOCKET_COMMANDS))


@pytest.mark.skipif(
    "mutants" in Path(__file__).parts, reason="mutmut rewrites the source of the core"
)
def test_every_event_is_declared() -> None:
    assert {name for source in scan.sources() for name in scan.events(source)} == set()
    found = {name for source in scan.sources() for name in scan.core_events(source)}
    assert found == set(_names(api_surface.EVENTS))


def test_no_name_is_declared_2_times() -> None:
    for rows in (
        api_surface.SERVICES,
        api_surface.WEBSOCKET_COMMANDS,
        api_surface.EVENTS,
    ):
        assert len(set(_names(rows))) == len(rows)


def test_every_name_has_the_domain() -> None:
    for name in _names(api_surface.WEBSOCKET_COMMANDS):
        assert name.startswith(f"{scan.DOMAIN}/")
    for name in _names(api_surface.EVENTS):
        assert name.startswith(f"{scan.DOMAIN}_")


def test_the_scan_sees_each_surface() -> None:
    source = (
        "hass.services.async_register(DOMAIN, 'add_item', handler)\n"
        "async_register_admin_service(hass, DOMAIN, 'import_data', handler)\n"
        "hass.bus.async_fire(f'{DOMAIN}_item_added', {})\n"
        "@websocket_api.websocket_command({vol.Required('type'): f'{DOMAIN}/list'})\n"
        "def ws_list(hass, connection, msg): ...\n"
    )
    assert scan.services(source) == {"add_item": False, "import_data": True}
    assert scan.websocket_commands(source) == {"home_keeper_media/list": False}
    assert scan.events(source) == {"home_keeper_media_item_added"}
    core = "draft.fire(f'{NOUNS[section]}_added', id=1)\ndraft.fire('copy_moved')\n"
    assert scan.core_events(core) == {
        "home_keeper_media_room_added",
        "home_keeper_media_bookcase_added",
        "home_keeper_media_shelf_added",
        "home_keeper_media_copy_moved",
    }


@pytest.mark.parametrize(
    "source",
    [
        "hass.services.async_register(DOMAIN, NAME, handler)",
        "hass.bus.async_fire(event_type, {})",
        "for spec in SERVICES:\n    hass.services.async_register(DOMAIN, other, run)",
        "for spec in MORE:\n    hass.services.async_register(DOMAIN, spec.name, run)",
    ],
)
def test_a_name_that_the_scan_cannot_read_is_an_error(source: str) -> None:
    with pytest.raises(ValueError, match="use a literal name"):
        scan.services(source)
        scan.events(source)


def test_the_address_of_a_poster() -> None:
    """A reply has the address that the view listens on."""
    assert projections.POSTERS_URL + "{name}" == api_surface.POSTER_PATH


def test_the_declarations_need_no_other_file() -> None:
    """The Docker tier loads the file alone."""
    tree = ast.parse(Path(api_surface.__file__).read_text(encoding="utf-8"))
    found = [n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)]
    assert sorted(found) == ["__future__", "dataclasses"]


def test_every_http_method_is_declared() -> None:
    """Each view of Home Assistant has its methods as functions of the class."""
    found = set()
    for source in scan.sources():
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.ClassDef) and "HomeAssistantView" in map(
                ast.unparse, node.bases
            ):
                body = {ast.unparse(line) for line in node.body}
                assert "requires_auth = True" in body, node.name
                found |= {
                    (node.name, part.name.upper())
                    for part in node.body
                    if isinstance(part, ast.AsyncFunctionDef)
                    and not part.name.startswith("_")
                }
    views = {
        api_surface.POSTER_PATH: "PosterView",
        api_surface.SCAN_PHOTO_PATH: "PhotoView",
    }
    assert found == {(views[c.path], c.method) for c in api_surface.HTTP_CALLS}
