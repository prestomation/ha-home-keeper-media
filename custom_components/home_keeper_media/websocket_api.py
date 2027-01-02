"""The websocket commands for the tab and the card.

* Each service has a twin ``home_keeper_media/<service>`` with the same fields, gate and
  reply. It calls :func:`.services.async_run`.
* ``get_state`` gives all that the caller can read, in 1 reply.
* ``subscribe`` sends ``{"type": "changed"}`` after each change. The client then asks
  for the state again, so an event never has data of another person. An admin also gets
  ``{"type": "scans_changed"}`` after each step of a scan.
* ``list_todo_entities`` gives the to-do lists for the wishlist setting. Admin-only.
* ``get_scan_settings`` gives the settings of the scanner, the AI entities and the size
  of the photos. Admin-only.
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.event import async_track_time_change

from . import people
from .api_surface import SERVICES, Call
from .const import (
    DOMAIN,
    SIGNAL_BOOKS,
    SIGNAL_CHANGED,
    SIGNAL_LOOKUP,
    SIGNAL_SCANS,
    SIGNAL_TAB,
)
from .core.lookup import SOURCES
from .core.projections import View, choices, limits
from .runtime import loaded
from .services import FIELDS, async_run, people_rows, todo_lists
from .store import today


@callback
def async_register_commands(hass: HomeAssistant) -> None:
    """Register each command."""
    for command in (
        ws_get_state,
        ws_subscribe,
        ws_list_todo_entities,
        ws_get_scan_settings,
    ):
        websocket_api.async_register_command(hass, command)
    for spec in SERVICES:
        name = f"{DOMAIN}/{spec.name}"
        schema = {vol.Required("type"): name, **FIELDS[spec.name]}
        websocket_api.async_register_command(
            hass,
            name,
            _twin(spec),
            websocket_api.BASE_COMMAND_MESSAGE_SCHEMA.extend(schema),
        )


def _send_error(
    connection: websocket_api.ActiveConnection, msg_id: int, err: HomeAssistantError
) -> None:
    """Send an error with its translation key, and with its text in English."""
    connection.send_error(
        msg_id,
        err.translation_key or websocket_api.ERR_HOME_ASSISTANT_ERROR,
        str(err),
        translation_key=err.translation_key,
        translation_domain=err.translation_domain,
        translation_placeholders=err.translation_placeholders,
    )


def _twin(spec: Call) -> websocket_api.WebSocketCommandHandler:
    """The command that does the same as a service."""

    async def run(
        hass: HomeAssistant,
        connection: websocket_api.ActiveConnection,
        msg: dict[str, Any],
    ) -> None:
        data = {
            name: value for name, value in msg.items() if name not in ("id", "type")
        }
        context = connection.context(msg)
        try:
            reply = await async_run(hass, spec, data, context, connection.user.id)
        except Unauthorized:
            # Home Assistant sends the code `unauthorized`.
            raise
        except HomeAssistantError as err:
            _send_error(connection, msg["id"], err)
            return
        connection.send_result(msg["id"], reply)

    return websocket_api.async_response(run)


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/get_state"})
@websocket_api.async_response
async def ws_get_state(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Send the items, the loans, the places, the people and the title search."""
    try:
        media = loaded(hass)
    except HomeAssistantError as err:
        _send_error(connection, msg["id"], err)
        return
    caller = await people.async_caller(hass, connection.user.id)
    state, day, books = media.store.state, today(), media.library.books

    def read() -> tuple[View, dict[str, Any]]:
        view = View(state, caller.person_id, is_admin=caller.is_admin, today=day)
        lists = {"items": view.items({}), "loans": view.loans()}
        return view, lists | {"places": view.places(books)}

    view, reply = await hass.async_add_executor_job(read)
    me = {"person_id": caller.person_id, "is_admin": caller.is_admin}
    rows = [row | view.progress(row["person_id"]) for row in people_rows(hass, view)]
    reply |= {"people": rows, "me": me, "today": day}
    reply |= {"choices": choices(), "limits": limits()}
    # A link to the Media tab works only while this is True.
    reply["tab"] = media.home_keeper.shows_tab
    reply["places"]["status"] = media.library.status
    reply["lookup"] = {
        "ready": media.lookups.ready,
        "attribution": {
            source.name: {
                "name": source.label,
                "notice": source.notice,
                "url": source.url,
            }
            for source in SOURCES.values()
        },
    }
    connection.send_result(msg["id"], reply)


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/subscribe"})
@callback
def ws_subscribe(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Tell the client to read again after a change of what ``get_state`` gives.

    The client gets the message at midnight too, because ``days_left`` then changes.
    """

    @callback
    def changed(_change: Any = None) -> None:
        message = websocket_api.event_message(msg["id"], {"type": "changed"})
        connection.send_message(message)

    @callback
    def scans_changed() -> None:
        message = websocket_api.event_message(msg["id"], {"type": "scans_changed"})
        connection.send_message(message)

    stops = [
        async_dispatcher_connect(hass, SIGNAL_CHANGED, changed),
        async_dispatcher_connect(hass, SIGNAL_BOOKS, changed),
        async_track_time_change(hass, changed, hour=0, minute=0, second=0),
        async_dispatcher_connect(hass, SIGNAL_LOOKUP, changed),
        async_dispatcher_connect(hass, SIGNAL_TAB, changed),
    ]
    if connection.user.is_admin:
        stops.append(async_dispatcher_connect(hass, SIGNAL_SCANS, scans_changed))

    @callback
    def stop() -> None:
        for stop_one in stops:
            stop_one()

    connection.subscriptions[msg["id"]] = stop
    connection.send_result(msg["id"])


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/list_todo_entities"})
@websocket_api.require_admin
@callback
def ws_list_todo_entities(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Send the to-do lists that can be the wishlist of a person."""
    lists = [
        {"entity_id": entity_id, "name": name}
        for entity_id, name in sorted(todo_lists(hass).items())
    ]
    connection.send_result(msg["id"], {"lists": lists})


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/get_scan_settings"})
@websocket_api.require_admin
@websocket_api.async_response
async def ws_get_scan_settings(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Send the settings of the scanner."""
    try:
        scans = loaded(hass).scans
    except HomeAssistantError as err:
        _send_error(connection, msg["id"], err)
        return
    connection.send_result(msg["id"], await scans.async_settings())
