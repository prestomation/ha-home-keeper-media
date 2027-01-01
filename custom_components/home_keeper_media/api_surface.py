"""The list of every surface that another program can use.

An automation, a script, an AI agent or another integration can call or read these. A
name here is a promise to them. ``tests/unit/test_api_surface.py`` reads the source of
the integration and fails on a surface that is not in this list, and on an entry here
that the code does not have. ``tests/unit/test_admin_gates.py`` compares the
``admin_only`` flag of each entry with the gate in the code.

The integration has only a config entry now, so the lists are empty. The first service
adds the first row.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Call:
    """A service or a websocket command.

    *admin_only* is True when a user who is not an admin gets ``Unauthorized``.
    """

    name: str
    admin_only: bool


@dataclass(frozen=True)
class EventSpec:
    """A Home Assistant bus event, with the keys of its data."""

    name: str
    fields: tuple[str, ...]


SERVICES: tuple[Call, ...] = ()
WEBSOCKET_COMMANDS: tuple[Call, ...] = ()
EVENTS: tuple[EventSpec, ...] = ()
