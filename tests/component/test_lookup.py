"""The title search, the links of the items, and the work in the background."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import timedelta
from unittest.mock import Mock

import aiohttp
import pytest
from conftest import settle
from ha_harness import MockConfigEntry, async_capture_events, async_fire_time_changed
from homeassistant.config_entries import ConfigEntryState
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.util import dt as dt_util

from custom_components.home_keeper_media import tmdb_client
from custom_components.home_keeper_media.const import CONF_TMDB_TOKEN, DOMAIN
from custom_components.home_keeper_media.core import batch, content
from custom_components.home_keeper_media.core.fields import MediaError
from custom_components.home_keeper_media.core.lookup import Access

HARBOR = {"source": "tmdb", "id": "900001"}
MOSS = {"source": "tmdb", "id": "collection-910001"}


@pytest.fixture
def store(keyed):
    return keyed.runtime_data.store


@pytest.fixture
def work(keyed):
    return keyed.runtime_data.lookups


async def error(call, *args, **kwargs) -> str:
    with pytest.raises(ServiceValidationError) as caught:
        await call(*args, **kwargs)
    return caught.value.translation_key


async def later(hass, store, days: float) -> None:
    """Make each read of a lookup older, and let the work run.

    The clock of the test itself cannot move, so the stored times do.
    """
    rows = {}
    for key, row in store.state["local"]["lookup"].items():
        moved = {}
        for name in ("at", "tried"):
            if row[name]:
                time = dt_util.parse_datetime(row[name]) - timedelta(days=days)
                moved[name] = time.isoformat()
        rows[key] = row | moved
    store.state = store.state | {"local": store.state["local"] | {"lookup": rows}}


async def run(hass, work) -> None:
    """Do 1 pass with no wait after the last one."""
    work._pace.restart()
    await work._runner.async_run()
    await hass.async_block_till_done()


# ── Search ───────────────────────────────────────────────────────────────────


async def test_search_gives_movies_and_box_sets(hass, keyed, tmdb, call) -> None:
    reply = await call("lookup", kind="movie", query="glass harbor")
    assert reply["attribution"] == "tmdb"
    assert reply["results"][0] == {
        "ref": HARBOR,
        "title": "The Glass Harbor",
        "year": 1998,
        "overview": "A harbor pilot finds a message in the ice and follows it along "
        "the coast.",
        "poster": "https://image.tmdb.org/t/p/w154/fixture900001.jpg",
        "box_set": False,
    }
    (found,) = (await call("lookup", kind="movie", query="moss king"))["results"]
    assert (found["ref"], found["box_set"], found["year"]) == (MOSS, True, None)


async def test_search_sends_the_language_and_the_year(hass, keyed, tmdb, call) -> None:
    hass.config.language = "zh-Hans"
    await call("lookup", kind="movie", query="harbor & co", year="1998")
    movies, sets = tmdb.calls
    assert dict(movies.query) == {
        "query": "harbor & co",
        "language": "zh-CN",
        "include_adult": "false",
        "year": "1998",
    }
    assert "year" not in sets.query


async def test_search_refuses_a_wrong_call(hass, keyed, tmdb, call) -> None:
    assert await error(call, "lookup", kind="other", query="x") == "lookup_kind"
    assert await error(call, "lookup", kind="game", query="x") == "unknown_kind"
    assert await error(call, "lookup", kind="movie") == "field_required"
    assert await error(call, "lookup", kind="movie", query=" ") == "field_required"
    year = {"kind": "movie", "query": "x", "year": 3}
    assert await error(call, "lookup", **year) == "out_of_range"
    code = {"kind": "movie", "barcode": "4006381333931"}
    assert await error(call, "lookup", **code) == "lookup_no_barcode"
    assert await error(call, "lookup", **code | {"barcode": "1"}) == "invalid_barcode"
    assert tmdb.calls == []


@pytest.mark.parametrize(
    ("answer", "key"),
    [
        ((200, b"{"), "lookup_bad_reply"),
        ((200, b"\xff\xfe"), "lookup_bad_reply"),
        ((200, b"[" * 100_000), "lookup_bad_reply"),
        ((302, b"", {"Location": "https://evil.example"}), "lookup_bad_reply"),
        ((500, b""), "lookup_bad_reply"),
        ((429, b""), "lookup_busy"),
        (aiohttp.ClientConnectionError("x"), "lookup_offline"),
        (TimeoutError(), "lookup_offline"),
    ],
)
async def test_an_answer_that_is_no_answer(
    hass, keyed, tmdb, call, caplog, answer, key
) -> None:
    caplog.set_level(logging.DEBUG)
    tmdb.answer = {"/3/": answer}
    with pytest.raises(ServiceValidationError) as caught:
        await call("lookup", kind="movie", query="harbor")
    assert caught.value.translation_key == key
    assert keyed.runtime_data.lookups.ready
    assert tmdb.token not in caplog.text + everything(caught.value)


async def test_a_reply_of_another_shape_has_no_results(keyed, tmdb, call) -> None:
    tmdb.answer = {"/3/": (200, b'{"results": [1, {"id": "x"}]}')}
    reply = await call("lookup", kind="movie", query="harbor")
    assert reply["results"] == []


async def test_a_reply_that_is_too_large(keyed, tmdb, call, monkeypatch) -> None:
    monkeypatch.setattr(tmdb_client, "MAX_JSON", 20)
    key = await error(call, "lookup", kind="movie", query="harbor")
    assert key == "lookup_bad_reply"


async def test_a_busy_source_gets_no_request_for_some_time(
    hass, keyed, tmdb, call
) -> None:
    client = keyed.runtime_data.lookups._providers["tmdb"]
    for header, seconds in (("30", 30), ("99999", 600), ("soon", 10), ("", 10)):
        client._busy_until = 0.0
        tmdb.answer = {"/3/": (429, b"", {"Retry-After": header})}
        key = await error(call, "lookup", kind="movie", query="harbor")
        assert key == "lookup_busy"
        left = client._busy_until - hass.loop.time()
        assert seconds - 2 < left <= seconds
    tmdb.paths()
    tmdb.answer = {}
    assert await error(call, "lookup", kind="movie", query="harbor") == "lookup_busy"
    assert tmdb.calls == []
    client._busy_until = 0.0
    assert (await call("lookup", kind="movie", query="harbor"))["results"]


async def test_2_requests_have_some_time_between_them(
    hass, keyed, tmdb, call, monkeypatch
) -> None:
    monkeypatch.setattr(tmdb_client, "INTERVAL", 0.05)
    start = hass.loop.time()
    await asyncio.gather(
        *(call("lookup", kind="movie", query="harbor") for _ in range(3))
    )
    assert hass.loop.time() - start >= 0.25


def everything(err: BaseException | None) -> str:
    """The text of an error, and of each error behind it with its content."""
    text = ""
    while err is not None:
        text += f"{err!r} {err} {vars(err)}"
        assert not isinstance(err, aiohttp.ClientError)
        err = err.__cause__ or err.__context__
    return text


# ── The token ────────────────────────────────────────────────────────────────


async def test_without_a_token_the_search_says_so(
    hass, hk_entry, media_entry, tmdb, call
) -> None:
    assert await error(call, "lookup", kind="movie", query="x") == "lookup_no_key"
    assert await error(call, "add_item", ref=HARBOR) == "lookup_no_key"
    await settle(hass)
    assert tmdb.calls == []


async def test_a_refused_token_asks_the_user_1_time(
    hass, keyed, tmdb, call, hass_ws_client
) -> None:
    client = await hass_ws_client(hass)

    async def ready() -> bool:
        await client.send_json_auto_id({"type": f"{DOMAIN}/get_state"})
        return (await client.receive_json())["result"]["lookup"]["ready"]

    assert await ready()
    tmdb.token, good = "x", tmdb.token
    tmdb.answer = {"/3/": (401, b"")}
    for _ in range(2):
        key = await error(call, "lookup", kind="movie", query="x")
        assert key == "lookup_refused"
    await hass.async_block_till_done()
    (flow,) = hass.config_entries.flow.async_progress()
    assert flow["context"]["source"] == "reauth"
    assert not await ready()
    # The background work does not ask with this token.
    await call("add_item", title="A", refs={"tmdb": "900001"})
    tmdb.paths()
    await settle(hass)
    assert tmdb.calls == []
    # The source can change its mind.
    tmdb.answer, tmdb.token = {}, good
    await call("lookup", kind="movie", query="x")
    assert await ready()


async def test_the_token_is_only_in_the_header(
    hass, keyed, tmdb, call, caplog, hass_ws_client
) -> None:
    caplog.set_level(logging.DEBUG)
    events = []
    hass.bus.async_listen("*", lambda event: events.append(str(event.as_dict())))
    await call("lookup", kind="movie", query="harbor")
    item = await call("add_item", ref=HARBOR)
    for url, headers in zip(tmdb.calls, tmdb.headers, strict=True):
        assert tmdb.token not in str(url)
        sent = headers.get("Authorization")
        if url.host == "api.themoviedb.org":
            assert sent == f"Bearer {tmdb.token}"
        else:
            assert sent is None
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": f"{DOMAIN}/get_state"})
    replies = [item, await client.receive_json(), await call("export_data")]
    from custom_components.home_keeper_media.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    replies.append(await async_get_config_entry_diagnostics(hass, keyed))
    state = keyed.runtime_data.store.state
    for text in (caplog.text, json.dumps(replies), json.dumps(state), *events):
        assert tmdb.token not in text


async def test_the_state_has_the_attribution(hass, keyed, sam, hass_ws_client) -> None:
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": f"{DOMAIN}/get_state"})
    shown = (await client.receive_json())["result"]["lookup"]
    assert shown["ready"] is True
    assert shown["attribution"]["tmdb"]["name"] == "TMDB"
    assert shown["attribution"]["tmdb"]["url"] == "https://www.themoviedb.org"
    assert "not endorsed, certified" in shown["attribution"]["tmdb"]["notice"]


# ── Items ────────────────────────────────────────────────────────────────────


async def test_add_an_item_from_a_result(hass, keyed, tmdb, call) -> None:
    events = async_capture_events(hass, f"{DOMAIN}_item_updated")
    added = await call("add_item", ref=HARBOR, year=None, tags=["Sea"], copy={})
    item = added["item"]
    assert (item["title"], item["year"], item["tags"]) == (
        "The Glass Harbor",
        1998,
        ["Sea"],
    )
    assert item["movie"]["directors"] == ["Mira Okafor"]
    assert item["ref"] == HARBOR
    assert item["poster"].startswith(f"/api/{DOMAIN}/posters/tmdb-")
    assert item["poster_source"] == "tmdb"
    assert len(item["copies"]) == 1
    assert events == []
    assert tmdb.paths() == ["/3/movie/900001", "/t/p/w342/fixture900001.jpg"]
    # All is there, so the work in the background reads nothing.
    await settle(hass)
    assert tmdb.calls == []


async def test_a_box_set_is_1_item(hass, keyed, tmdb, call) -> None:
    item = (await call("add_item", ref=MOSS))["item"]
    assert item["title"] == "The Moss King Trilogy"
    assert "The Moss King Returns (2003)" in item["description"]
    assert len(keyed.runtime_data.store.state["items"]) == 1


async def test_add_an_item_that_is_refused_leaves_no_file(
    hass, keyed, tmdb, call
) -> None:
    other = {"kind": "other", "other": {"label": "Vinyl"}}
    assert await error(call, "add_item", ref=HARBOR, **other) == "lookup_kind"
    assert await error(call, "add_item", ref={"source": "x"}) == "invalid_choice"
    assert tmdb.calls == []
    gone = {"source": "tmdb", "id": "5"}
    assert await error(call, "add_item", ref=gone) == "lookup_not_found"
    bad = {"ref": HARBOR, "copy": {"shelf_id": "nope"}}
    assert await error(call, "add_item", **bad) == "shelf_not_found"
    assert keyed.runtime_data.store.state["items"] == {}
    assert await poster_files(hass) == []


async def poster_files(hass) -> list[str]:
    from pathlib import Path

    folder = Path(hass.config.path(".storage", f"{DOMAIN}_posters"))
    return await hass.async_add_executor_job(
        lambda: sorted(path.name for path in folder.glob("*"))
    )


async def test_an_item_with_no_poster_when_the_poster_does_not_come(
    hass, keyed, tmdb, call, store, work
) -> None:
    tmdb.answer = {"/t/p/": (500, b"")}
    item = (await call("add_item", ref=HARBOR))["item"]
    assert (item["title"], item["poster"]) == ("The Glass Harbor", None)
    tmdb.answer = {}
    await later(hass, store, 1)
    await run(hass, work)
    assert (await call("get_item", item_id=item["id"]))["item"]["poster"]


async def test_a_poster_that_is_no_picture_is_left_out(hass, keyed, tmdb, call) -> None:
    tmdb.answer = {"/t/p/": (200, b"<svg/>")}
    item = (await call("add_item", ref=HARBOR))["item"]
    assert item["poster"] is None
    tmdb.answer = {"/t/p/": (404, b"")}
    item = (await call("add_item", ref=HARBOR))["item"]
    assert item["poster"] is None
    assert await poster_files(hass) == []


@pytest.mark.parametrize("body", [b"<html>Try later</html>", b""])
async def test_a_reply_that_is_no_picture_keeps_the_good_poster(
    hass, keyed, tmdb, call, store, work, body
) -> None:
    item_id = (await call("add_item", ref=HARBOR))["item"]["id"]
    (good,) = await poster_files(hass)
    tmdb.answer = {"/t/p/": (200, body)}
    item = (await call("refresh_item", item_id=item_id))["item"]
    await hass.async_block_till_done()
    assert item["poster"].endswith(good)
    assert await poster_files(hass) == [good]
    # The next try comes soon, and not after 150 days.
    tmdb.answer = {}
    tmdb.paths()
    await later(hass, store, 1)
    await run(hass, work)
    assert [path for path in tmdb.paths() if "/t/p/" in path]
    (row,) = store.state["local"]["lookup"].values()
    assert (row["poster"], row["poster_due"]) == (good, False)
    # An error 404 says that the source has no poster now.
    tmdb.answer = {"/t/p/": (404, b"")}
    assert (await call("refresh_item", item_id=item_id))["item"]["poster"] is None
    (row,) = store.state["local"]["lookup"].values()
    assert row["poster_due"] is False


async def test_refresh_links_an_item_and_keeps_the_work_of_the_user(
    hass, keyed, tmdb, call
) -> None:
    item = await call("add_item", title="glass harbour", description="Mine")
    item_id = item["item"]["id"]
    await settle(hass)
    assert await error(call, "refresh_item", item_id=item_id) == "lookup_no_link"
    assert await error(call, "refresh_item", item_id="x") == "item_not_found"
    item = (await call("refresh_item", item_id=item_id, ref=HARBOR))["item"]
    assert (item["title"], item["description"]) == ("glass harbour", "Mine")
    assert item["year"] == 1998
    (old,) = await poster_files(hass)
    other = {"source": "tmdb", "id": "900002"}
    item = (await call("refresh_item", item_id=item_id, ref=other))["item"]
    await hass.async_block_till_done()
    assert item["ref"] == other
    (new,) = await poster_files(hass)
    assert new != old
    await call("refresh_item", item_id=item_id)
    # The same picture stays in the same file.
    assert await poster_files(hass) == [new]


async def test_refresh_an_item_of_another_kind(hass, keyed, tmdb, call) -> None:
    data = {"kind": "other", "other": {"label": "Vinyl"}, "title": "A"}
    item_id = (await call("add_item", **data))["item"]["id"]
    key = await error(call, "refresh_item", item_id=item_id, ref=HARBOR)
    assert key == "lookup_kind"


async def test_a_link_for_another_kind(hass, keyed, tmdb, call, store) -> None:
    data = {"kind": "other", "other": {"label": "Vinyl"}, "title": "A"}
    for link in ({"ref": HARBOR}, {"refs": {"tmdb": "900001"}}):
        assert await error(call, "add_item", **data, **link) == "lookup_kind"
    assert store.state["items"] == {}


async def test_a_new_kind_removes_the_link_and_the_poster(
    hass, keyed, tmdb, call, store, work
) -> None:
    item_id = (await call("add_item", ref=HARBOR))["item"]["id"]
    assert len(await poster_files(hass)) == 1
    await hass.async_block_till_done()
    events = async_capture_events(hass, f"{DOMAIN}_item_updated")
    data = {"kind": "other", "other": {"label": "Vinyl"}}
    item = (await call("update_item", item_id=item_id, **data))["item"]
    await hass.async_block_till_done()
    assert (item["title"], item["year"], item["ref"], item["poster"]) == (
        "The Glass Harbor",
        None,
        None,
        None,
    )
    assert (item["refs"], item["genres"]) == ({}, [])
    assert await poster_files(hass) == []
    assert store.state["local"]["lookup"] == {}
    tmdb.paths()
    await later(hass, store, 200)
    await run(hass, work)
    assert (len(events), tmdb.paths()) == (1, [])


@pytest.mark.parametrize("has_link", [True, False])
async def test_the_kind_changes_during_a_refresh(
    hass, keyed, tmdb, call, store, has_link
) -> None:
    data = {"ref": HARBOR} if has_link else {"title": "A"}
    item_id = (await call("add_item", **data))["item"]["id"]
    tmdb.hold, tmdb.waiting = asyncio.Event(), asyncio.Event()
    task = hass.async_create_task(
        error(call, "refresh_item", item_id=item_id, ref=HARBOR)
    )
    await tmdb.waiting.wait()
    await call("update_item", item_id=item_id, kind="other", other={"label": "CD"})
    before = store.state
    tmdb.hold.set()
    tmdb.hold = None
    assert await task == ("lookup_changed" if has_link else "lookup_kind")
    await hass.async_block_till_done()
    assert store.state["items"] == before["items"]
    assert await poster_files(hass) == []


async def test_unlink_an_item(hass, keyed, tmdb, call, store) -> None:
    item_id = (await call("add_item", ref=HARBOR))["item"]["id"]
    item = (await call("unlink_item", item_id=item_id))["item"]
    await hass.async_block_till_done()
    assert (item["title"], item["year"], item["ref"], item["poster"]) == (
        "The Glass Harbor",
        None,
        None,
        None,
    )
    assert await poster_files(hass) == []
    assert store.state["local"]["lookup"] == {}


# ── In the background ────────────────────────────────────────────────────────


async def test_a_link_from_an_import_gets_its_content(hass, keyed, tmdb, call) -> None:
    saves = async_capture_events(hass, f"{DOMAIN}_item_updated")
    for number in (1, 2, 3):
        refs = {"tmdb": f"90000{number}"}
        await call("add_item", title=f"Movie {number}", refs=refs)
    await settle(hass)
    items = (await call("list_items"))["items"]
    assert [item["title"] for item in items] == ["Movie 1", "Movie 2", "Movie 3"]
    assert all(item["description"] and item["poster"] for item in items)
    assert len(saves) == 3


async def test_the_background_reads_in_small_batches(
    hass, keyed, tmdb, call, work, store, monkeypatch
) -> None:
    monkeypatch.setattr(batch, "BATCH", 2)
    writes = []
    write = store._async_write

    async def count(state) -> None:
        writes.append(1)
        await write(state)

    for number in range(1, 6):
        await call("add_item", title="A", refs={"tmdb": f"90000{number}"})
    monkeypatch.setattr(store, "_async_write", count)
    await settle(hass)
    movies = [path for path in tmdb.paths() if path.startswith("/3/")]
    assert (len(movies), len(writes)) == (2, 1)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=batch.PACE))
    await hass.async_block_till_done(wait_background_tasks=True)
    # The clock of the event loop did not move, so this pass waits again.
    assert tmdb.calls == []
    for _ in range(2):
        assert batch.QUICK < work._pace.left(hass.loop.time()) <= batch.PACE
        await run(hass, work)
    assert len(writes) == 3
    # The last batch had all items, so the next link waits only some seconds.
    assert 0 < work._pace.left(hass.loop.time()) <= batch.QUICK
    await run(hass, work)
    assert len(writes) == 3


async def test_an_offline_source_stops_the_batch(
    hass, keyed, tmdb, call, work, store
) -> None:
    for number in (1, 2, 3):
        await call("add_item", title="A", refs={"tmdb": f"90000{number}"})
    tmdb.answer = {"/3/": aiohttp.ClientConnectionError("x")}
    await settle(hass)
    assert len(tmdb.paths()) == 1
    assert store.state["local"].get("lookup", {}) == {}
    assert work._pace.left(hass.loop.time()) > batch.PACE
    tmdb.answer = {}
    await run(hass, work)
    assert len(store.state["local"]["lookup"]) == 3


async def test_a_record_that_is_gone_stops_no_other_item(
    hass, keyed, tmdb, call, work, store
) -> None:
    for ref in ("5", "abc", "900001"):
        await call("add_item", title=ref, refs={"tmdb": ref})
    await settle(hass)
    items = {i["title"]: i for i in (await call("list_items"))["items"]}
    assert items["900001"]["description"]
    assert items["5"]["ref"] == {"source": "tmdb", "id": "5"}
    tmdb.paths()
    await run(hass, work)
    assert tmdb.calls == []


async def test_a_record_that_always_fails_stops_no_other_item(
    hass, keyed, tmdb, call, work, store
) -> None:
    for number in (1, 2, 3, 4):
        await call("add_item", title="A", refs={"tmdb": f"90000{number}"})
    tmdb.answer = {
        "/900001": (500, b""),
        "/900002": (200, b'{"id": 900002}'),
        "/900003": (200, b'{"title": "A", "release_date": "2999-01-01"}'),
    }
    await settle(hass)
    assert len(tmdb.paths()) >= 4
    rows = {row["id"]: row for row in store.state["local"]["lookup"].values()}
    assert {key for key, row in rows.items() if row["at"]} == {"900003", "900004"}
    assert rows["900001"]["fails"] == rows["900002"]["fails"] == 1
    await run(hass, work)
    assert tmdb.calls == []
    tmdb.answer = {}
    await later(hass, store, 0.1)
    await run(hass, work)
    assert all(row["at"] for row in store.state["local"]["lookup"].values())


def set_token(hass, keyed, token: str | None) -> None:
    data = {CONF_TMDB_TOKEN: token} if token else {}
    hass.config_entries.async_update_entry(keyed, data=data)
    keyed.runtime_data.lookups.async_token_changed()


async def test_an_old_batch_does_not_delay_a_new_token(
    hass, keyed, tmdb, call, work, store, monkeypatch
) -> None:
    await call("add_item", title="A", refs={"tmdb": "900001"})
    waits = []
    monkeypatch.setattr(work._runner, "async_request", waits.append)
    work._pace.restart()
    tmdb.hold = asyncio.Event()
    due = list(store.state["items"])
    task = hass.async_create_task(work._async_read_due(due))
    await tmdb.waiting.wait()
    set_token(hass, keyed, "y" * 50)
    tmdb.answer = {"/3/": aiohttp.ClientConnectionError("x")}
    tmdb.hold.set()
    await task
    assert waits == [0, 0]
    assert work._pace.left(hass.loop.time()) == 0


@pytest.mark.parametrize("what", ["refresh_item", "add_item"])
async def test_content_does_not_come_in_after_the_token_is_gone(
    hass, keyed, tmdb, call, store, what
) -> None:
    item_id = (await call("add_item", title="A"))["item"]["id"]
    before = store.state
    tmdb.hold = asyncio.Event()
    data = {"item_id": item_id} if what == "refresh_item" else {}
    task = hass.async_create_task(error(call, what, ref=HARBOR, **data))
    await tmdb.waiting.wait()
    set_token(hass, keyed, None)
    tmdb.hold.set()
    assert await task == "lookup_no_key"
    await hass.async_block_till_done()
    assert store.state["items"] == before["items"]
    assert await poster_files(hass) == []


async def test_a_batch_is_not_used_after_the_token_is_gone(
    hass, keyed, tmdb, call, work, store
) -> None:
    await call("add_item", title="A", refs={"tmdb": "900001"})
    before = store.state
    tmdb.hold = asyncio.Event()
    pass_ = hass.async_create_task(run(hass, work))
    await tmdb.waiting.wait()
    set_token(hass, keyed, None)
    tmdb.hold.set()
    await pass_
    assert store.state["items"] == before["items"]
    assert not store.state["local"].get("lookup")
    assert await poster_files(hass) == []


@pytest.mark.parametrize("refs", [{}, {"tmdb": "900002"}])
async def test_a_link_that_changes_during_a_refresh_stays(
    hass, keyed, tmdb, call, store, refs
) -> None:
    item_id = (await call("add_item", ref=HARBOR))["item"]["id"]
    tmdb.hold, tmdb.waiting = asyncio.Event(), asyncio.Event()
    other = {"source": "tmdb", "id": "900003"}
    task = hass.async_create_task(
        error(call, "refresh_item", item_id=item_id, ref=other)
    )
    await tmdb.waiting.wait()
    await call("update_item", item_id=item_id, refs=refs)
    tmdb.hold.set()
    tmdb.hold = None
    assert await task == "lookup_changed"
    assert store.state["items"][item_id]["refs"] == refs


async def test_no_request_follows_a_redirect(hass, keyed, work, monkeypatch) -> None:
    """The token must not go to another address."""
    http = Mock()
    http.get.side_effect = aiohttp.ClientConnectionError("x")
    monkeypatch.setattr(tmdb_client, "async_get_clientsession", lambda _hass: http)
    with pytest.raises(MediaError):
        await work.async_search("movie", "x")
    assert http.get.call_args.kwargs["allow_redirects"] is False


async def test_the_content_is_read_again_before_6_months(
    hass, keyed, tmdb, call, work, store
) -> None:
    item_id = (await call("add_item", ref=HARBOR))["item"]["id"]
    await settle(hass)
    await later(hass, store, 149)
    tmdb.paths()
    await run(hass, work)
    assert tmdb.calls == []
    new = {"id": 900001, "title": "New name", "overview": "New text."}
    tmdb.answer = {"/3/movie/": (200, json.dumps(new).encode())}
    await later(hass, store, 1)
    await run(hass, work)
    item = (await call("get_item", item_id=item_id))["item"]
    assert (item["title"], item["description"]) == ("New name", "New text.")
    await hass.async_block_till_done()
    assert await poster_files(hass) == []


async def test_old_content_goes_when_the_source_gives_no_answer(
    hass, keyed, tmdb, call, work, store
) -> None:
    events = async_capture_events(hass, f"{DOMAIN}_lookup_data_removed")
    item_id = (await call("add_item", ref=HARBOR, notes="Mine"))["item"]["id"]
    tmdb.answer = {"": (500, b"")}
    await later(hass, store, 176)
    await run(hass, work)
    item = (await call("get_item", item_id=item_id))["item"]
    assert (item["description"], item["poster"]) == ("", None)
    assert (item["title"], item["notes"], item["ref"]) == (
        "The Glass Harbor",
        "Mine",
        HARBOR,
    )
    assert [event.data for event in events] == [{"items": 1}]
    assert await poster_files(hass) == []


async def test_another_language_reads_all_again(
    hass, keyed, tmdb, call, work, store
) -> None:
    await call("add_item", ref=HARBOR)
    tmdb.paths()
    hass.config.language = "de"
    await run(hass, work)
    assert tmdb.calls[0].query["language"] == "de"
    (row,) = store.state["local"]["lookup"].values()
    assert row["language"] == "de"


async def test_a_change_during_the_read_wins(
    hass, keyed, tmdb, call, work, store
) -> None:
    ids = [
        (await call("add_item", title=f"{n}", refs={"tmdb": f"90000{n}"}))["item"]["id"]
        for n in (1, 2, 3)
    ]
    tmdb.hold = asyncio.Event()
    pass_ = hass.async_create_task(run(hass, work))
    await tmdb.waiting.wait()
    linked, deleted, kept = sorted(ids)  # The order of the reads.
    await call("update_item", item_id=linked, refs={"tmdb": "900004"})
    await call("delete_item", item_id=deleted)
    tmdb.hold.set()
    tmdb.hold = None
    await pass_
    assert set(store.state["items"]) == {linked, kept}
    assert set(store.state["local"]["lookup"]) == {kept}
    assert len(await poster_files(hass)) == 1
    await run(hass, work)
    item = (await call("get_item", item_id=linked))["item"]
    assert item["ref"]["id"] == "900004"
    assert item["description"]
    rows = store.state["local"]["lookup"].values()
    assert await poster_files(hass) == sorted(row["poster"] for row in rows)


async def test_2_new_links_at_the_same_time_come_1_after_the_other(
    hass, keyed, tmdb, call, store
) -> None:
    item_id = (await call("add_item", title="A"))["item"]["id"]
    other = {"source": "tmdb", "id": "900002"}
    await asyncio.gather(
        call("refresh_item", item_id=item_id, ref=HARBOR),
        call("refresh_item", item_id=item_id, ref=other),
    )
    await hass.async_block_till_done()
    item = (await call("get_item", item_id=item_id))["item"]
    assert item["ref"] == other
    assert await poster_files(hass) == [item["poster"].rpartition("/")[2]]
    assert len(keyed.runtime_data.lookups._locks) == 0


async def test_a_cancelled_call_leaves_no_half_item(
    hass, keyed, tmdb, call, store, work
) -> None:
    tmdb.hold = asyncio.Event()
    task = hass.async_create_task(call("add_item", ref=HARBOR))
    await tmdb.waiting.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    tmdb.hold.set()
    await hass.async_block_till_done()
    assert store.state["items"] == {}
    assert await poster_files(hass) == []


async def test_a_cancelled_read_does_not_clear_a_refusal(hass, keyed, tmdb) -> None:
    work = keyed.runtime_data.lookups
    work._access = Access(tmdb.token)
    tmdb.hold = asyncio.Event()
    task = hass.async_create_task(work.async_search("movie", "x"))
    await tmdb.waiting.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert work.status == "refused"


async def test_a_refusal_after_the_removal_asks_nobody(hass, keyed, tmdb, call) -> None:
    tmdb.hold = asyncio.Event()
    tmdb.token = "x"
    tmdb.answer = {"/3/": (401, b"")}
    task = hass.async_create_task(call("lookup", kind="movie", query="x"))
    await tmdb.waiting.wait()
    await hass.config_entries.async_remove(keyed.entry_id)
    tmdb.hold.set()
    with pytest.raises(ServiceValidationError):
        await task
    await hass.async_block_till_done()
    assert hass.config_entries.flow.async_progress() == []


@pytest.mark.parametrize("how", ["async_unload", "async_remove"])
async def test_an_unload_during_a_read_writes_nothing(
    hass, keyed, tmdb, call, store, how
) -> None:
    item_id = (await call("add_item", title="A"))["item"]["id"]
    tmdb.hold = asyncio.Event()
    refresh = call("refresh_item", item_id=item_id, ref=HARBOR)
    task = hass.async_create_task(refresh)
    await tmdb.waiting.wait()
    await getattr(hass.config_entries, how)(keyed.entry_id)
    tmdb.hold.set()
    with pytest.raises(HomeAssistantError) as caught:
        await task
    assert caught.value.translation_key == "not_loaded"
    await hass.async_block_till_done()
    assert await poster_files(hass) == []
    assert store.state["items"][item_id]["refs"] == {}


async def test_a_reload_during_the_background_work(hass, keyed, tmdb, call) -> None:
    await call("add_item", title="A", refs={"tmdb": "900001"})
    tmdb.hold = asyncio.Event()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=2))
    await tmdb.waiting.wait()
    assert await hass.config_entries.async_reload(keyed.entry_id)
    assert keyed.state is ConfigEntryState.LOADED
    tmdb.hold.set()
    tmdb.hold = None
    await settle(hass)
    (item,) = (await call("list_items"))["items"]
    assert item["description"]


async def test_a_home_with_5000_links_never_holds_the_loop(
    hass, hk_entry, tmdb, hass_storage, loop_steps
) -> None:
    """All content goes after the token is gone, in 1 change with 1 event."""
    from custom_components.home_keeper_media.core.lookup import Content, Ref
    from custom_components.home_keeper_media.core.models import empty_state
    from custom_components.home_keeper_media.core.transitions import Context

    values = {"title": "A", "description": "text " * 50, "genres": ["Drama"]}

    def build() -> dict:
        now, state = dt_util.utcnow().isoformat(), empty_state()
        reading = content.Reading(Ref("tmdb", "7"), Content(values), "en")
        one = content.add_item(state, {}, reading, Context(now, now[:10], lambda: "x"))
        (item,) = one.state["items"].values()
        (row,) = one.state["local"]["lookup"].values()
        ids = [f"{n:032x}" for n in range(5000)]
        state["items"] = {key: item | {"id": key} for key in ids}
        state["local"]["lookup"] = dict.fromkeys(ids, row)
        return state

    state = await hass.async_add_executor_job(build)
    hass_storage[DOMAIN] = {"version": 1, "key": DOMAIN, "data": state}
    events = async_capture_events(hass, f"{DOMAIN}_lookup_data_removed")
    entry = MockConfigEntry(domain=DOMAIN, data={"has_document": True})
    entry.add_to_hass(hass)
    await loop_steps.start_over()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await settle(hass)
    assert [event.data for event in events] == [{"items": 5000}]
    items = entry.runtime_data.store.state["items"].values()
    assert all(item["description"] == "" for item in items)
    assert CONF_TMDB_TOKEN not in entry.data
