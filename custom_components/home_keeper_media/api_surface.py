"""The list of every surface that another program can use.

An automation, a script or another integration can call or read these. A name here is a
promise to them. ``services.py`` and ``websocket_api.py`` register exactly the calls in
these tables. ``tests/unit/test_api_surface.py`` fails on a surface that the source
registers in another way, and on an event that is not here.
``tests/component/test_privilege.py`` calls each one as a user who is not an admin.

This module imports nothing from Home Assistant.
"""

from __future__ import annotations

from dataclasses import dataclass

_DOMAIN = "home_keeper_media"


@dataclass(frozen=True)
class Call:
    """A service or a websocket command.

    *admin_only* is True when a user who is not an admin gets ``Unauthorized``.
    *only_reply* is True when the call changes nothing, so a caller must ask for the
    reply.
    """

    name: str
    admin_only: bool
    only_reply: bool = False


@dataclass(frozen=True)
class EventSpec:
    """A Home Assistant bus event, with the keys of its data."""

    name: str
    fields: tuple[str, ...]


SERVICES: tuple[Call, ...] = (
    Call("add_room", admin_only=True),
    Call("update_room", admin_only=True),
    Call("delete_room", admin_only=True),
    Call("add_bookcase", admin_only=True),
    Call("update_bookcase", admin_only=True),
    Call("delete_bookcase", admin_only=True),
    Call("add_shelf", admin_only=True),
    Call("update_shelf", admin_only=True),
    Call("delete_shelf", admin_only=True),
    Call("add_item", admin_only=True),
    Call("update_item", admin_only=True),
    Call("delete_item", admin_only=True),
    Call("add_copy", admin_only=True),
    Call("update_copy", admin_only=True),
    Call("move_copy", admin_only=True),
    Call("delete_copy", admin_only=True),
    Call("lend_copy", admin_only=True),
    Call("borrow_item", admin_only=True),
    Call("return_loan", admin_only=True),
    Call("update_loan", admin_only=True),
    Call("delete_loan", admin_only=True),
    Call("add_to_wishlist", admin_only=True),
    Call("remove_from_wishlist", admin_only=True),
    # A user who is not an admin changes only their own status and settings.
    Call("set_status", admin_only=False),
    Call("clear_status", admin_only=False),
    Call("set_person_settings", admin_only=False),
    # A lookup uses the token of the home, and it sends the title to the source.
    Call("lookup", admin_only=True, only_reply=True),
    Call("refresh_item", admin_only=True),
    Call("unlink_item", admin_only=True),
    Call("remove_poster", admin_only=True),
    Call("export_data", admin_only=True, only_reply=True),
    Call("import_data", admin_only=True),
    # The scans write to the library, and a scan can go to the AI of the home.
    Call("add_scan", admin_only=True),
    Call("add_scan_photo", admin_only=True),
    Call("update_scan", admin_only=True),
    Call("read_scan", admin_only=True),
    Call("stop_scan", admin_only=True),
    Call("confirm_scan", admin_only=True),
    Call("delete_scan", admin_only=True),
    Call("read_again", admin_only=True),
    Call("set_scan_settings", admin_only=True),
    Call("delete_scan_photos", admin_only=True),
    Call("list_scans", admin_only=True, only_reply=True),
    Call("list_items", admin_only=False, only_reply=True),
    Call("get_item", admin_only=False, only_reply=True),
    Call("list_places", admin_only=False, only_reply=True),
    Call("list_loans", admin_only=False, only_reply=True),
    Call("list_people", admin_only=False, only_reply=True),
)
#: Each service has a command with the same name, the same fields and the same gate.
WEBSOCKET_COMMANDS: tuple[Call, ...] = (
    *(Call(f"{_DOMAIN}/{call.name}", call.admin_only) for call in SERVICES),
    Call(f"{_DOMAIN}/get_state", admin_only=False),
    Call(f"{_DOMAIN}/subscribe", admin_only=False),
    Call(f"{_DOMAIN}/list_todo_entities", admin_only=True),
    Call(f"{_DOMAIN}/get_scan_settings", admin_only=True),
)


@dataclass(frozen=True)
class HttpCall:
    """A method of an HTTP address. Each one needs a login."""

    method: str
    path: str
    admin_only: bool


#: The address of ``poster_view.py``. This file has no import, so that a test without
#: Home Assistant can load it. A test compares the address with the one in the replies.
POSTER_PATH = f"/api/{_DOMAIN}/posters/{{name}}"
#: The address of the scan photos, from ``scan_kit/files.py``. A user who is not an
#: admin gets only the photo of an item.
SCAN_PHOTO_PATH = f"/api/{_DOMAIN}/scan_photos/{{file}}"
HTTP_CALLS: tuple[HttpCall, ...] = (
    HttpCall("GET", POSTER_PATH, admin_only=False),
    HttpCall("POST", POSTER_PATH, admin_only=True),
    HttpCall("GET", SCAN_PHOTO_PATH, admin_only=False),
    HttpCall("POST", SCAN_PHOTO_PATH, admin_only=True),
)

_ITEM = ("id", "kind")
_COPY = ("id", "item_id")
_LOAN = ("id", "item_id", "copy_id", "direction")
_PERSON = ("item_id", "person_id")
_FIELDS: dict[str, tuple[str, ...]] = {
    "room_added": ("id",),
    "room_updated": ("id", "changed"),
    "room_removed": ("id",),
    "bookcase_added": ("id",),
    "bookcase_updated": ("id", "changed"),
    "bookcase_removed": ("id",),
    "shelf_added": ("id",),
    "shelf_updated": ("id", "changed"),
    "shelf_removed": ("id",),
    "places_owner_changed": ("shared",),
    "item_added": _ITEM,
    "item_updated": (*_ITEM, "changed"),
    "item_removed": _ITEM,
    "copy_added": _COPY,
    "copy_moved": _COPY,
    "copy_updated": (*_COPY, "changed"),
    "copy_removed": _COPY,
    "loan_started": _LOAN,
    "loan_updated": (*_LOAN, "changed"),
    "loan_returned": _LOAN,
    "loan_removed": _LOAN,
    "status_changed": (*_PERSON, "changed"),
    "wishlist_added": _PERSON,
    "wishlist_updated": (*_PERSON, "changed"),
    "wishlist_removed": _PERSON,
    "person_settings_updated": ("person_id", "changed"),
    "lookup_data_removed": ("items",),
    "data_imported": ("created", "updated", "problems"),
    "scan_photos_removed": ("items",),
    "scan_reading_finished": ("id", "item_id", "state"),
}
EVENTS: tuple[EventSpec, ...] = tuple(
    EventSpec(f"{_DOMAIN}_{name}", fields) for name, fields in _FIELDS.items()
)
