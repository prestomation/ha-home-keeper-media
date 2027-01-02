"""``api_surface.py`` names exactly the surfaces that the code has."""

from __future__ import annotations

import pytest
import surface_scan as scan

from custom_components.home_keeper_media import api_surface


def _names(rows) -> list[str]:
    return [row.name for row in rows]


def test_every_service_is_declared() -> None:
    found = [name for source in scan.sources() for name in scan.services(source)]
    assert sorted(found) == sorted(_names(api_surface.SERVICES))


def test_every_websocket_command_is_declared() -> None:
    found = [n for source in scan.sources() for n in scan.websocket_commands(source)]
    assert sorted(found) == sorted(_names(api_surface.WEBSOCKET_COMMANDS))


def test_every_event_is_declared() -> None:
    found = {name for source in scan.sources() for name in scan.events(source)}
    assert found == set(_names(api_surface.EVENTS))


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


@pytest.mark.parametrize(
    "source",
    [
        "hass.services.async_register(DOMAIN, NAME, handler)",
        "hass.bus.async_fire(event_type, {})",
    ],
)
def test_a_name_that_the_scan_cannot_read_is_an_error(source: str) -> None:
    with pytest.raises(ValueError, match="use a literal name"):
        scan.services(source)
        scan.events(source)
