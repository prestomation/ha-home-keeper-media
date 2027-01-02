"""The title search in a real Home Assistant, with the server in ``tests/fake_tmdb``."""

from __future__ import annotations

import json
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
import requests
from ha_client import HA_URL, MEDIA_ENTRY, Client

FAKE = Path(__file__).resolve().parents[1] / "fake_tmdb"
sys.path.insert(0, str(FAKE))

from server import TOKEN  # noqa: E402

HARBOR = {"source": "tmdb", "id": "900001"}


@pytest.fixture(scope="module", autouse=True)
def token(ha: Client) -> Iterator[None]:
    """The token of the fake TMDB, for the tests of this file."""
    wrong = ha.configure({"tmdb_token": "x" * 50})
    assert wrong["errors"] == {"tmdb_token": "lookup_refused"}
    assert ha.configure({"tmdb_token": TOKEN})["reason"] == "token_saved"
    yield
    done = ha.configure({"next_step_id": "remove_token"}, {})
    assert done["reason"] == "token_removed"


@pytest.fixture
def item(ha: Client) -> Iterator[dict]:
    found = ha.media("lookup", kind="movie", query="glass harbor")["results"][0]
    row = ha.media("add_item", ref=found["ref"], tags=["Sea"])["item"]
    yield row
    ha.media("delete_item", item_id=row["id"])


def test_add_an_item_from_the_title_search(ha: Client, item: dict) -> None:
    assert (item["title"], item["year"], item["ref"]) == (
        "The Glass Harbor",
        1998,
        HARBOR,
    )
    shown = ha.get(item["poster"])
    assert shown.headers["Content-Type"] == "image/jpeg"
    assert shown.content.startswith(b"\xff\xd8\xff")
    assert requests.get(f"{HA_URL}{item['poster']}", timeout=30).status_code == 401
    signed = ha.ws("auth/sign_path", path=item["poster"])["path"]
    assert requests.get(f"{HA_URL}{signed}", timeout=30).status_code == 200


def test_an_own_poster(ha: Client, item: dict) -> None:
    address = f"/api/home_keeper_media/posters/{item['id']}"
    data = (FAKE / "posters" / "fixture900002.jpg").read_bytes()
    own = ha.upload(address, data).json()["item"]
    assert own["poster_source"] == "own"
    assert ha.get(own["poster"]).status_code == 200
    assert ha.upload(address, b"x").json()["code"] == "poster_unreadable"
    back = ha.media("remove_poster", item_id=item["id"])["item"]
    assert back["poster"] == item["poster"]
    ha.wait_for(lambda: ha.get(own["poster"]).status_code == 404)


def test_a_link_gets_its_content_in_the_background(ha: Client) -> None:
    refs = {"tmdb": "900002"}
    item_id = ha.media("add_item", title="A", refs=refs)["item"]["id"]
    ha.wait_for(lambda: ha.media("get_item", item_id=item_id)["item"]["poster"])
    ha.media("delete_item", item_id=item_id)


def test_the_token_is_in_no_reply(ha: Client, item: dict) -> None:
    entry = ha.entries()[MEDIA_ENTRY]
    diagnostics = ha.get(f"/api/diagnostics/config_entry/{MEDIA_ENTRY}").json()
    assert diagnostics["data"]["lookup"] == {
        "status": "ready",
        "links": 1,
        "with_content": 1,
    }
    state = ha.ws("home_keeper_media/get_state")
    assert state["lookup"]["ready"] is True
    assert TOKEN not in json.dumps([entry, diagnostics, state])


def test_the_content_goes_with_the_token(ha: Client, item: dict) -> None:
    ha.configure({"next_step_id": "remove_token"}, {})
    ha.wait_for(
        lambda: not ha.media("get_item", item_id=item["id"])["item"]["description"]
    )
    bare = ha.media("get_item", item_id=item["id"])["item"]
    assert (bare["title"], bare["poster"], bare["ref"]) == (item["title"], None, HARBOR)
    ha.wait_for(lambda: ha.get(item["poster"]).status_code == 404)
    assert ha.configure({"tmdb_token": TOKEN})["reason"] == "token_saved"
    ha.wait_for(lambda: ha.media("get_item", item_id=item["id"])["item"]["description"])
