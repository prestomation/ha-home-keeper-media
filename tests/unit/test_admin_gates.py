"""The ``admin_only`` flag of each surface is the gate that the code has.

``services.async_run`` reads the flag of a service and of its websocket twin, and
``tests/component/test_privilege.py`` calls each one as a user who is not an admin.
Another websocket command is admin-only when its handler has
``@websocket_api.require_admin``. The list of the open services is here too, so a
change of 1 flag fails a test.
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


def test_the_open_services() -> None:
    services = _flags(api_surface.SERVICES)
    assert {name for name, admin_only in services.items() if not admin_only} == {
        # A user who is not an admin changes only their own status and settings.
        "set_status",
        "clear_status",
        "set_person_settings",
        # Each reply goes through the projections.
        "list_items",
        "get_item",
        "list_places",
        "list_loans",
        "list_people",
    }


def test_the_handlers_have_1_caller() -> None:
    """So no call goes around the gate."""
    uses = [
        source.count("HANDLERS[") - source.count('HANDLERS[f"')
        for source in scan.sources()
    ]
    assert sum(uses) == 1


def test_each_other_command_has_the_gate_that_it_declares() -> None:
    found = _merged(scan.websocket_commands)
    flags = _flags(api_surface.WEBSOCKET_COMMANDS)
    assert found == {name: flags[name] for name in found}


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
