"""The ``admin_only`` flag of each surface is the gate that the code has.

A service is admin-only when ``async_register_admin_service`` registers it. A websocket
command is admin-only when its handler has ``@websocket_api.require_admin``. A command
and a service with the same name do the same work, so their gates must match.
"""

from __future__ import annotations

import surface_scan as scan

from custom_components.home_keeper_media import api_surface


def _flags(rows) -> dict[str, bool]:
    return {row.name: row.admin_only for row in rows}


def _merged(read) -> dict[str, bool]:
    return {k: v for source in scan.sources() for k, v in read(source).items()}


def _mismatched_twins(
    services: dict[str, bool], commands: dict[str, bool]
) -> list[str]:
    return [
        name
        for name, admin in commands.items()
        if services.get(name.split("/")[-1], admin) != admin
    ]


def test_each_service_has_the_gate_that_it_declares() -> None:
    assert _merged(scan.services) == _flags(api_surface.SERVICES)


def test_each_websocket_command_has_the_gate_that_it_declares() -> None:
    assert _merged(scan.websocket_commands) == _flags(api_surface.WEBSOCKET_COMMANDS)


def test_a_service_and_its_websocket_twin_have_the_same_gate() -> None:
    services = _flags(api_surface.SERVICES)
    commands = _flags(api_surface.WEBSOCKET_COMMANDS)
    assert _mismatched_twins(services, commands) == []


def test_the_gate_scan_sees_require_admin() -> None:
    body = "def handler(hass, connection, msg): ...\n"
    command = "@websocket_api.websocket_command({'type': f'{DOMAIN}/delete_item'})\n"
    gated = "@websocket_api.require_admin\n" + command + body
    assert scan.websocket_commands(gated) == {"home_keeper_media/delete_item": True}
    assert scan.websocket_commands(command + body) == {
        "home_keeper_media/delete_item": False
    }


def test_the_twin_check_sees_a_different_gate() -> None:
    commands = {"home_keeper_media/delete_item": False, "home_keeper_media/list": True}
    assert _mismatched_twins({"delete_item": True}, commands) == [
        "home_keeper_media/delete_item"
    ]
