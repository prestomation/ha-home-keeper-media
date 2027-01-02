"""Who can do what: each service and each websocket command, and what a reply shows."""

from __future__ import annotations

import json

import pytest
from homeassistant.exceptions import HomeAssistantError, Unauthorized

from custom_components.home_keeper_media.api_surface import SERVICES, WEBSOCKET_COMMANDS
from custom_components.home_keeper_media.const import DOMAIN

#: The fields that the schema of each service needs.
NEEDED = {
    "update_room": {"room_id": "x"},
    "delete_room": {"room_id": "x"},
    "update_bookcase": {"bookcase_id": "x"},
    "delete_bookcase": {"bookcase_id": "x"},
    "update_shelf": {"shelf_id": "x"},
    "delete_shelf": {"shelf_id": "x"},
    "import_data": {"document": {}},
    "lookup": {"kind": "movie"},
    "move_copy": {"copy_id": "x", "shelf_id": "x"},
    "add_copy": {"item_id": "x"},
    "add_scan_photo": {"scan_id": "x", "file": "x", "side": "cover"},
    "read_again": {"item_ids": ["x"]},
    **{
        name: {"scan_id": "x"}
        for name in (
            "add_scan",
            "update_scan",
            "read_scan",
            "stop_scan",
            "confirm_scan",
            "delete_scan",
        )
    },
    **{name: {"copy_id": "x"} for name in ("update_copy", "delete_copy", "lend_copy")},
    **{n: {"loan_id": "x"} for n in ("return_loan", "update_loan", "delete_loan")},
    **{
        name: {"item_id": "x"}
        for name in (
            "update_item",
            "delete_item",
            "borrow_item",
            "add_to_wishlist",
            "remove_from_wishlist",
            "set_status",
            "clear_status",
            "get_item",
            "refresh_item",
            "unlink_item",
            "remove_poster",
        )
    },
}


async def _refused(call, service, user) -> bool:
    try:
        await call(service, user, **NEEDED.get(service, {}))
    except Unauthorized:
        return True
    except HomeAssistantError:
        pass
    return False


async def test_each_service_has_its_gate(hass, media, alex, sam, call) -> None:
    for spec in SERVICES:
        assert await _refused(call, spec.name, sam) is spec.admin_only, spec.name
        assert not await _refused(call, spec.name, alex), spec.name


async def test_each_command_has_its_gate(
    hass, media, sam, hass_ws_client, hass_read_only_access_token
) -> None:
    client = await hass_ws_client(hass, hass_read_only_access_token)
    for spec in WEBSOCKET_COMMANDS:
        name = spec.name.removeprefix(f"{DOMAIN}/")
        await client.send_json_auto_id({"type": spec.name, **NEEDED.get(name, {})})
        reply = await client.receive_json()
        code = None if reply["success"] else reply["error"]["code"]
        assert (code == "unauthorized") is spec.admin_only, spec.name


async def test_a_user_changes_only_their_own_rows(hass, media, home, alex, sam, call):
    item = {"item_id": home["item"], "person_id": "alex"}
    await call("set_status", alex, **item, status="want")
    for service, data in (
        ("set_status", item | {"status": "done"}),
        ("clear_status", item),
        ("set_person_settings", {"person_id": "alex", "share_status": False}),
        # An admin chooses the list, because the integration writes to it.
        ("set_person_settings", {"wishlist_todo": None}),
    ):
        with pytest.raises(Unauthorized):
            await call(service, sam, **data)
    assert media.store.state["statuses"]["alex"][home["item"]]["status"] == "want"
    assert media.store.state["people"] == {}


@pytest.fixture
async def secrets(hass, home, alex, sam, call) -> dict[str, str]:
    """A private note of each person, a price, and a borrower."""
    for user, note in ((alex, "note-of-alex"), (sam, "note-of-sam")):
        await call("set_status", user, item_id=home["item"], private_notes=note)
    await call(
        "update_copy", copy_id=home["copy"], price=98765.25, acquired_from="Corner"
    )
    loan = await call("lend_copy", copy_id=home["copy"], party="Robin")
    return home | {"loan": loan["loan"]["id"]}


READS = ("list_items", "get_item", "list_places", "list_loans", "list_people")


@pytest.mark.parametrize("who", ["alex", "sam", None])
async def test_no_reply_has_a_private_note_of_another_person(
    request, media, secrets, call, who
) -> None:
    user = request.getfixturevalue(who) if who else None
    item = {"item_id": secrets["item"]}
    replies = [
        await call(name, user, **(item if name == "get_item" else {})) for name in READS
    ]
    if who:
        replies.append(await call("set_status", user, **item, rating=3))
    if who != "sam":
        replies.append(await call("export_data", user))
        replies.append(
            await call("set_status", user, **item, person_id="sam", rating=2)
        )
        replies.append(await call("update_item", user, **item, year=2001))
        replies.append(await call("return_loan", user, loan_id=secrets["loan"]))
    text = json.dumps(replies)
    for person in ("alex", "sam"):
        assert (f"note-of-{person}" in text) == (person == who)
    for word in ("98765.25", "Corner", "Robin"):
        assert (word in text) == (who != "sam")


async def test_the_state_of_the_websocket_is_the_same_view(
    hass, secrets, hass_ws_client, hass_read_only_access_token
) -> None:
    for token, own, other, admin in (
        ((), "alex", "sam", True),
        ((hass_read_only_access_token,), "sam", "alex", False),
    ):
        client = await hass_ws_client(hass, *token)
        await client.send_json_auto_id({"type": f"{DOMAIN}/get_state"})
        result = (await client.receive_json())["result"]
        text = json.dumps(result)
        assert f"note-of-{own}" in text
        assert f"note-of-{other}" not in text
        assert ("98765.25" in text and "Robin" in text) is admin
        assert result["me"] == {"person_id": own, "is_admin": admin}


async def test_a_status_that_is_not_shared(hass, secrets, sam, alex, call) -> None:
    await call("set_person_settings", alex, share_status=False)
    item = (await call("get_item", sam, item_id=secrets["item"]))["item"]
    assert set(item["statuses"]) == {"sam"}
    rows = await call("list_items", sam, status="want", person_id="alex")
    assert rows == {"items": []}
