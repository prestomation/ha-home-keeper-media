"""Noise budget: how much each action writes to the logbook, the store and the repairs.

Each test is 1 named scenario. It does 1 action on the shared Home Assistant and checks
the counts against ``baseline.json``: logbook rows, flips to and from unavailable,
``home_keeper_media_*`` events, store writes, entry reloads and repair issue changes.

The scenarios run in file order and share state. Run the file whole, with
``bash ci/test-noise.sh``. Each new service adds its scenario here, and a second call
with the same data adds one that is pinned at 0.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import time
from typing import Any

from conftest import HA_URL, Baseline, HomeAssistantClient, check, measure

HOME_KEEPER_ENTRY = "home_keeper_test_entry"
MEDIA_ENTRY = "home_keeper_media_test_entry"


def _run(
    ha: HomeAssistantClient, baseline: Baseline, name: str, action: Any, **kw: Any
) -> None:
    measured, _result = measure(ha, action, **kw)
    check(baseline, name, measured)


def test_cold_start(ha: HomeAssistantClient, baseline: Baseline) -> None:
    # The counts since the probe set up, which is before the integration. Runs first.
    # The fixture has no document, so this setup saves 1. A later one saves none:
    # ``test_store.py::test_only_the_first_setup_saves_a_document``.
    boot = dt.datetime.now(dt.UTC) - dt.timedelta(minutes=10)
    _run(ha, baseline, "cold_start", None, reset=False, since=boot)


def test_idle(ha: HomeAssistantClient, baseline: Baseline) -> None:
    _run(ha, baseline, "idle", lambda: time.sleep(20))


def test_home_keeper_reload(ha: HomeAssistantClient, baseline: Baseline) -> None:
    # A reload unloads Home Keeper for a moment. The user must see no repair issue.
    _run(
        ha,
        baseline,
        "home_keeper_reload",
        lambda: ha.call(
            "homeassistant", "reload_config_entry", {"entry_id": HOME_KEEPER_ENTRY}
        ),
    )


def _media(ha: HomeAssistantClient, service: str, **data: Any) -> Any:
    return ha.call("home_keeper_media", service, data)


def _home(ha: HomeAssistantClient) -> dict[str, Any]:
    """What the scenarios before made, as ``get_state`` shows it."""
    return dict(ha.ws({"type": "home_keeper_media/get_state"}))


def _item(ha: HomeAssistantClient) -> dict[str, Any]:
    return dict(_home(ha)["items"][0])


def test_add_places(ha: HomeAssistantClient, baseline: Baseline) -> None:
    def add() -> None:
        room = _media(ha, "add_room", name="Den")["room"]["id"]
        case = _media(ha, "add_bookcase", room_id=room, name="Case")["bookcase"]["id"]
        for name in ("Top", "Low"):
            _media(ha, "add_shelf", bookcase_id=case, name=name)

    _run(ha, baseline, "add_places", add)


def test_add_item_with_a_copy(ha: HomeAssistantClient, baseline: Baseline) -> None:
    shelf = _home(ha)["places"]["rooms"][0]["bookcases"][0]["shelves"][0]["id"]
    _run(
        ha,
        baseline,
        "add_item_with_a_copy",
        lambda: _media(ha, "add_item", title="Night Ferry", copy={"shelf_id": shelf}),
    )


def test_reads(ha: HomeAssistantClient, baseline: Baseline) -> None:
    def read() -> None:
        item_id = _item(ha)["id"]
        for service in ("list_items", "list_places", "list_loans", "list_people"):
            _media(ha, service)
        _media(ha, "get_item", item_id=item_id)
        _media(ha, "export_data")

    _run(ha, baseline, "reads", read)


def test_same_data_again(ha: HomeAssistantClient, baseline: Baseline) -> None:
    item = _item(ha)
    copy = item["copies"][0]

    def again() -> None:
        _media(ha, "update_item", item_id=item["id"], title=item["title"])
        _media(ha, "update_copy", copy_id=copy["id"], format=copy["format"])
        _media(ha, "move_copy", copy_id=copy["id"], shelf_id=copy["shelf_id"])
        _media(ha, "import_data", document=_media(ha, "export_data"))
        _media(ha, "set_scan_settings", scan_with="automatic")
        _media(ha, "delete_scan_photos")

    _run(ha, baseline, "same_data_again", again)


def test_scan_and_confirm(ha: HomeAssistantClient, baseline: Baseline) -> None:
    """A scan writes only the file of the library, and its item is 1 item."""

    def scan() -> None:
        _media(ha, "add_scan", scan_id="5" * 32, title="Dusk")
        _media(ha, "list_scans")
        _media(ha, "confirm_scan", scan_id="5" * 32)

    _run(ha, baseline, "scan_and_confirm", scan)


def test_set_status(ha: HomeAssistantClient, baseline: Baseline) -> None:
    person = _home(ha)["people"][0]["person_id"]
    data = {"item_id": _item(ha)["id"], "person_id": person}

    def change() -> None:
        for status in ("want", "started", "done"):
            _media(ha, "set_status", **data, status=status)

    _run(ha, baseline, "set_status", change)


def test_loan_with_a_task(ha: HomeAssistantClient, baseline: Baseline) -> None:
    # 2 writes: the loan, and the link to its task.
    data = {"copy_id": _item(ha)["copies"][0]["id"], "due": "2035-05-01"}
    _run(
        ha,
        baseline,
        "loan_with_a_task",
        lambda: _media(ha, "lend_copy", **data, party="Robin"),
    )


def test_return_a_loan(ha: HomeAssistantClient, baseline: Baseline) -> None:
    loan = _home(ha)["loans"][0]["id"]
    _run(ha, baseline, "return_a_loan", lambda: _media(ha, "return_loan", loan_id=loan))


def test_wishlist_to_do_item(ha: HomeAssistantClient, baseline: Baseline) -> None:
    ha.call("hkm_noise_probe", "reset")
    person = _home(ha)["people"][0]["person_id"]
    flow = ha.http.post(
        f"{HA_URL}/api/config/config_entries/flow",
        json={"handler": "local_todo"},
        timeout=30,
    ).json()["flow_id"]
    ha.http.post(
        f"{HA_URL}/api/config/config_entries/flow/{flow}",
        json={"todo_list_name": "Shop"},
        timeout=30,
    ).raise_for_status()
    _media(ha, "set_person_settings", person_id=person, wishlist_todo="todo.shop")
    item = _media(ha, "add_item", title="Dusk")["item"]["id"]
    ha.settle()
    _run(
        ha,
        baseline,
        "wishlist_to_do_item",
        lambda: _media(ha, "add_to_wishlist", item_id=item, person_id=person, buy=True),
    )


def test_add_item_from_the_title_search(
    ha: HomeAssistantClient, baseline: Baseline
) -> None:
    # 1 write and 1 event for the item, its content, its poster and its copy.
    path = f"{HA_URL}/api/config/config_entries/flow"
    data = {"handler": "home_keeper_media", "entry_id": MEDIA_ENTRY}
    flow = ha.http.post(path, json=data, timeout=30).json()["flow_id"]
    token = {"tmdb_token": "fixture-read-access-token-00000000000000000000"}
    done = ha.http.post(f"{path}/{flow}", json=token, timeout=30).json()
    assert done["reason"] == "token_saved"
    ha.settle()
    ref = {"source": "tmdb", "id": "900001"}
    _run(
        ha,
        baseline,
        "add_item_from_the_title_search",
        lambda: _media(ha, "add_item", ref=ref, copy={}),
    )


def _linked(ha: HomeAssistantClient) -> str:
    return next(str(item["id"]) for item in _home(ha)["items"] if item["ref"])


def test_refresh_an_item(ha: HomeAssistantClient, baseline: Baseline) -> None:
    # The content is the same, so there is no event. The write is the time of the read.
    item_id = _linked(ha)
    _run(
        ha,
        baseline,
        "refresh_an_item",
        lambda: _media(ha, "refresh_item", item_id=item_id),
    )


def test_lookup_reads(ha: HomeAssistantClient, baseline: Baseline) -> None:
    data = {"kind": "movie", "query": "harbor"}
    _run(ha, baseline, "lookup_reads", lambda: _media(ha, "lookup", **data))


def test_idle_with_data(ha: HomeAssistantClient, baseline: Baseline) -> None:
    _run(ha, baseline, "idle_with_data", lambda: time.sleep(20))


def test_unlink_an_item(ha: HomeAssistantClient, baseline: Baseline) -> None:
    item_id = _linked(ha)

    def unlink() -> None:
        _media(ha, "unlink_item", item_id=item_id)

    _run(ha, baseline, "unlink_an_item", unlink)

    def again() -> None:
        unlink()
        _media(ha, "remove_poster", item_id=item_id)

    _run(ha, baseline, "unlink_an_item_again", again)


def test_entry_reload(ha: HomeAssistantClient, baseline: Baseline) -> None:
    _run(
        ha,
        baseline,
        "entry_reload",
        lambda: ha.call(
            "homeassistant", "reload_config_entry", {"entry_id": MEDIA_ENTRY}
        ),
    )


def test_restart(ha: HomeAssistantClient, baseline: Baseline) -> None:
    # Runs last: a restart sets the counts of the probe to 0.
    def restart() -> None:
        # The connection can close before the reply.
        with contextlib.suppress(Exception):
            ha.call("homeassistant", "restart", {})
        # Wait for the old process to stop, so wait_running sees the new one.
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            try:
                ha.http.get(f"{HA_URL}/api/", timeout=2)
            except Exception:
                break
            time.sleep(0.5)
        ha.wait_running()

    _run(ha, baseline, "restart", restart, reset=False)
