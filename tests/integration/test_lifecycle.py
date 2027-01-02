"""The integration in a real Home Assistant, beside the real Home Keeper."""

from __future__ import annotations

from ha_client import DOMAIN, HOME_KEEPER_ENTRY, MEDIA_ENTRY, Client


def test_both_entries_load_at_start(ha: Client) -> None:
    entries = ha.entries()
    assert entries[HOME_KEEPER_ENTRY]["state"] == "loaded"
    assert entries[MEDIA_ENTRY]["state"] == "loaded"
    assert ha.issues() == set()


def test_a_second_entry_is_refused(ha: Client) -> None:
    flow = ha.post("/api/config/config_entries/flow", {"handler": DOMAIN}).json()
    assert flow["type"] == "abort"
    assert flow["reason"] == "single_instance_allowed"


def test_the_repair_issue_follows_home_keeper(ha: Client) -> None:
    ha.ws("config_entries/disable", entry_id=HOME_KEEPER_ENTRY, disabled_by="user")
    try:
        ha.wait_for(lambda: ha.issues() == {"home_keeper_not_set_up"})
    finally:
        ha.ws("config_entries/disable", entry_id=HOME_KEEPER_ENTRY, disabled_by=None)
    ha.wait_for(lambda: ha.issues() == set())
    assert ha.entries()[HOME_KEEPER_ENTRY]["state"] == "loaded"


def test_the_entry_reloads(ha: Client) -> None:
    reply = ha.post(f"/api/config/config_entries/entry/{MEDIA_ENTRY}/reload", {})
    assert reply.json() == {"require_restart": False}
    assert ha.entries()[MEDIA_ENTRY]["state"] == "loaded"


def test_the_user_can_download_the_diagnostics(ha: Client) -> None:
    reply = ha.get(f"/api/diagnostics/config_entry/{MEDIA_ENTRY}")
    assert reply.status_code == 200
    data = reply.json()["data"]
    assert data.pop("counts").keys() >= {"items", "copies", "loans"}
    assert data == {
        "entry": {"version": 1, "minor_version": 1},
        "home_keeper": "ready",
        "library": "own",
        "lookup": {"status": "no_key", "links": 0, "with_content": 0},
        "format": 1,
    }
