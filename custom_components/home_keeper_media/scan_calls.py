"""The fields and the handlers of the scan services. ``services.py`` has the gate."""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any

import voluptuous as vol
from homeassistant.helpers import config_validation as cv

from .core.fields import MediaError
from .core.models import Record

if TYPE_CHECKING:
    from .services import Request

#: The id comes from the caller, so the same call again is the same scan.
_ID = re.compile(r"[0-9a-f]{32}")
#: The queue is read on the event loop, so 1 call cannot make it very long.
MAX_ITEMS = 500
_TEXT = vol.Any(None, cv.string)
_SCAN = {vol.Required("scan_id"): cv.string}
_READER = {vol.Optional("reader_id"): _TEXT}
_ON_PHONE = {vol.Optional("on_phone", default=False): cv.boolean}
_TITLES = {vol.Optional("titles"): vol.All(cv.ensure_list, [cv.string])}

FIELDS: dict[str, dict[Any, Any]] = {
    "add_scan": _SCAN
    | {
        vol.Optional("shelf_id"): _TEXT,
        vol.Optional("file"): cv.string,
        vol.Optional("side", default="cover"): cv.string,
        vol.Optional("text", default=""): cv.string,
        vol.Optional("title"): _TEXT,
        vol.Optional("automatic", default=False): cv.boolean,
    }
    | _TITLES
    | _ON_PHONE
    | _READER,
    "add_scan_photo": _SCAN
    | {
        vol.Required("file"): cv.string,
        vol.Required("side"): cv.string,
        vol.Optional("text", default=""): cv.string,
    }
    | _ON_PHONE
    | _READER,
    "update_scan": _SCAN
    | {
        vol.Optional("title"): _TEXT,
        vol.Optional("texts"): {cv.string: cv.string},
        vol.Optional("show_newest"): cv.boolean,
        vol.Optional("wait_for_back"): cv.boolean,
    }
    | _TITLES,
    "read_scan": _SCAN | _READER,
    "stop_scan": _SCAN,
    "confirm_scan": _SCAN
    | {
        vol.Optional("choice"): _TEXT,
        vol.Optional("fields"): vol.All(cv.ensure_list, [cv.string]),
        vol.Optional("seen"): _TEXT,
    },
    "delete_scan": _SCAN,
    "read_again": {
        vol.Required("item_ids"): vol.All(
            cv.ensure_list, vol.Length(max=MAX_ITEMS), [cv.string]
        )
    }
    | _ON_PHONE
    | _READER,
    "set_scan_settings": {
        vol.Optional("scan_with"): cv.string,
        vol.Optional("ai_entity_id"): _TEXT,
    },
    "delete_scan_photos": {},
    "list_scans": {},
}


def _shown(req: Request, scan_id: str) -> Record:
    return {"scan": req.media.scans.row(scan_id)}


def _user_id(req: Request) -> str | None:
    return req.context.user_id if req.context else None


async def _add(req: Request) -> Record:
    data = req.data
    if not _ID.fullmatch(data["scan_id"]):
        raise MediaError("invalid_field", field="scan_id")
    await req.media.scans.async_add(
        data["scan_id"],
        shelf_id=data.get("shelf_id"),
        file=data.get("file"),
        side=data["side"],
        text=data["text"],
        titles=data.get("titles", []),
        title=data.get("title"),
        auto=data["automatic"],
        on_phone=data["on_phone"],
        reader_id=data.get("reader_id"),
        user_id=_user_id(req),
    )
    return _shown(req, data["scan_id"])


async def _add_photo(req: Request) -> Record:
    data = req.data
    await req.media.scans.async_add_photo(
        data["scan_id"],
        file=data["file"],
        side=data["side"],
        text=data["text"],
        on_phone=data["on_phone"],
        reader_id=data.get("reader_id"),
        user_id=_user_id(req),
    )
    return _shown(req, data["scan_id"])


async def _update(req: Request) -> Record:
    scan_id = req.data["scan_id"]
    await req.media.scans.async_update(scan_id, req.without("scan_id"))
    return _shown(req, scan_id)


async def _read(req: Request) -> Record:
    scan_id = req.data["scan_id"]
    await req.media.scans.async_send(scan_id, req.data.get("reader_id"), _user_id(req))
    return _shown(req, scan_id)


async def _stop(req: Request) -> Record:
    scan_id = req.data["scan_id"]
    await req.media.scans.async_stop_request(scan_id)
    return _shown(req, scan_id)


async def _confirm(req: Request) -> Record:
    item_id = await req.media.scans.async_confirm(
        req.data["scan_id"], req.without("scan_id"), req.context
    )
    return {"item": req.view.item_detail(item_id)}


async def _delete(req: Request) -> Record:
    scan_id = req.data["scan_id"]
    await req.media.scans.async_delete(scan_id)
    return {"deleted": scan_id}


async def _read_again(req: Request) -> Record:
    return await req.media.scans.async_read_again(
        req.data["item_ids"],
        on_phone=req.data["on_phone"],
        reader_id=req.data.get("reader_id"),
        user_id=_user_id(req),
    )


async def _set_settings(req: Request) -> Record:
    return {"settings": await req.media.scans.async_set(req.data)}


async def _delete_photos(req: Request) -> Record:
    return {"items": await req.media.scans.async_delete_photos(req.context)}


async def _list(req: Request) -> Record:
    return req.media.scans.rows()


HANDLERS: dict[str, Callable[[Request], Awaitable[Record]]] = {
    "add_scan": _add,
    "add_scan_photo": _add_photo,
    "update_scan": _update,
    "read_scan": _read,
    "stop_scan": _stop,
    "confirm_scan": _confirm,
    "delete_scan": _delete,
    "read_again": _read_again,
    "set_scan_settings": _set_settings,
    "delete_scan_photos": _delete_photos,
    "list_scans": _list,
}
