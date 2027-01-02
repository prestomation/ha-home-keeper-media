"""The scans with a fake AI entity: the queue, the photos, the reader and the gates."""

from __future__ import annotations

import asyncio
import io
import json
import os
import re
import shutil
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from conftest import settle
from ha_harness import async_capture_events, async_fire_time_changed
from homeassistant.components import ai_task, conversation
from homeassistant.components.ai_task.const import DATA_PREFERENCES
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.storage import Store
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from homeassistant.util.file import WriteError
from PIL import Image

from custom_components.home_keeper_media import scan_kit, scans
from custom_components.home_keeper_media.const import DOMAIN, PHOTO_FOLDER
from custom_components.home_keeper_media.scan_kit.files import KEEP_SECONDS, PhotoFiles

ENTITY = "ai_task.fake"
Feature = ai_task.AITaskEntityFeature
A, B, C = ("a" * 32, "b" * 32, "c" * 32)
HEAT = {
    "title": "Heat",
    "kind": "movie",
    "label": "DVD",
    "creator": "Michael Mann",
    "year": 1995,
    "format": "bluray",
    "certainty": 0.9,
}


class FakeAI(ai_task.AITaskEntity):
    """An AI entity that waits for a word of the test, and gives a fixed answer."""

    _attr_name = "Fake"
    entity_id = ENTITY
    _attr_supported_features = Feature.GENERATE_DATA | Feature.SUPPORT_ATTACHMENTS

    def __init__(self) -> None:
        self.tasks: list[ai_task.GenDataTask] = []
        self.pictures: list[bytes] = []
        self.answer: Any = HEAT
        self.error: Exception | None = None
        self.go = asyncio.Event()
        self.go.set()

    async def _async_generate_data(
        self, task: ai_task.GenDataTask, chat_log: conversation.ChatLog
    ) -> ai_task.GenDataTaskResult:
        self.tasks.append(task)
        for item in task.attachments or []:
            self.pictures.append(
                await self.hass.async_add_executor_job(item.path.read_bytes)
            )
        await self.go.wait()
        if self.error:
            raise self.error
        return ai_task.GenDataTaskResult(chat_log.conversation_id, self.answer)


@pytest.fixture(autouse=True)
def no_old_photos(hass) -> Iterator[None]:
    """The harness of an old Home Assistant has 1 folder for all tests."""
    folder = hass.config.path(".storage", PHOTO_FOLDER)
    shutil.rmtree(folder, ignore_errors=True)
    yield
    shutil.rmtree(folder, ignore_errors=True)


@pytest.fixture
async def fake(hass, home) -> FakeAI:
    """The AI that the home prefers."""
    for domain in ("homeassistant", "conversation", "media_source", "ai_task"):
        assert await async_setup_component(hass, domain, {})
    entity = FakeAI()
    await hass.data[ai_task.const.DATA_COMPONENT].async_add_entities([entity])
    hass.data[DATA_PREFERENCES].async_set_preferences(gen_data_entity_id=ENTITY)
    await hass.async_block_till_done()
    return entity


def jpeg(shade: int = 100) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (60, 90), shade).save(out, "JPEG")
    return out.getvalue()


@pytest.fixture
def upload(hass_client) -> Any:
    """Store a photo as the scan screen does, and give the name of its file."""

    async def run(photo_id: str, side: str = "cover", shade: int = 100) -> str:
        client = await hass_client()
        url = f"/api/{DOMAIN}/scan_photos/{photo_id}.jpg?side={side}"
        reply = await client.post(url, data=jpeg(shade))
        return (await reply.json())["file"]

    return run


@pytest.fixture
def scan(call, upload, home) -> Any:
    """Scan a cover onto the shelf."""

    async def run(scan_id: str = A, user: Any = None, **data: Any) -> dict[str, Any]:
        file = await upload(scan_id)
        data = {"text": "HEAT", "titles": ["HEAT", "AL PACINO"]} | data
        reply = await call(
            "add_scan", user, scan_id=scan_id, shelf_id=home["shelf"], file=file, **data
        )
        return reply["scan"]

    return run


@pytest.fixture
def rows(call) -> Any:
    async def run() -> list[dict[str, Any]]:
        return (await call("list_scans"))["rows"]

    return run


async def idle(hass) -> None:
    """Let the requests go out and the answers come in. Home Assistant does not know
    the tasks of the scanner, so it does not wait for them."""
    for _ in range(5):
        await asyncio.sleep(0.002)
        await hass.async_block_till_done(wait_background_tasks=True)


def photos(hass) -> set[str]:
    folder = Path(hass.config.path(".storage", PHOTO_FOLDER))
    return {p.name[0] for p in folder.glob("*")} if folder.exists() else set()


def refused(key: str) -> Any:
    class Refused:
        def __enter__(self) -> None:
            self.raises = pytest.raises(ServiceValidationError)
            self.info = self.raises.__enter__()

        def __exit__(self, *args: Any) -> Any:
            done = self.raises.__exit__(*args)
            assert self.info.value.translation_key == key
            return done

    return Refused()


# ── With no AI ───────────────────────────────────────────────────────────────


async def test_the_phone_reads_when_there_is_no_ai(hass, call, scan, home) -> None:
    added = async_capture_events(hass, f"{DOMAIN}_item_added")
    row = await scan()
    assert (row["state"], row["by"]) == ("ready", "phone")
    assert row["fields"]["title"] == "Heat"
    assert [c["title"] for c in row["choices"]] == ["Heat", "Al Pacino"]
    assert row["shelf_id"] == home["shelf"]
    assert "HEAT" not in json.dumps(row)
    reader = (await call("list_scans"))["reader"]
    assert (reader["ai"], reader["problem"], reader["why"]) == (
        False,
        "",
        "ai_not_chosen",
    )
    assert added == []
    item = (await call("confirm_scan", scan_id=A))["item"]
    assert (item["title"], item["kind"]) == ("Heat", "movie")
    assert [c["shelf_id"] for c in item["copies"]] == [home["shelf"]]
    assert item["read"] | {"at": ""} == {
        "by": "phone",
        "name": "",
        "certainty": 0.7,
        "by_hand": [],
        "at": "",
    }
    assert [(p["file"], p["side"]) for p in item["photos"]] == [(f"{A}.jpg", "cover")]
    assert "text" not in item["photos"][0]
    assert len(added) == 1
    assert (await call("list_scans"))["rows"] == []


async def test_another_title_with_1_tap(call, scan) -> None:
    _, other = (await scan())["choices"]
    item = (await call("confirm_scan", scan_id=A, choice=other["id"]))["item"]
    assert item["title"] == other["title"] == "Al Pacino"


async def test_a_typed_title_is_marked(call, scan) -> None:
    row = await scan(titles=[])
    assert (row["state"], row["note"]) == ("failed", "scan_no_title")
    with refused("field_required"):
        await call("confirm_scan", scan_id=A)
    with refused("field_required"):
        await call("update_scan", scan_id=A, title=" ")
    row = (await call("update_scan", scan_id=A, title="Ronin"))["scan"]
    assert (row["state"], row["certainty"]) == ("ready", 1)
    item = (await call("confirm_scan", scan_id=A))["item"]
    assert (item["title"], item["read"]["by_hand"]) == ("Ronin", ["title"])


async def test_a_title_with_no_photo(call, home) -> None:
    with refused("field_required"):
        await call("add_scan", scan_id=A)
    await call("add_scan", scan_id=A, title=" Ronin ")
    item = (await call("confirm_scan", scan_id=A))["item"]
    assert (item["title"], item["photos"]) == ("Ronin", [])
    assert item["copies"][0]["shelf_id"] is None


async def test_what_add_scan_refuses(call, scan, home) -> None:
    with refused("invalid_field"):
        await call("add_scan", scan_id="../x", title="x")
    with refused("shelf_not_found"):
        await call("add_scan", scan_id=A, title="x", shelf_id="no")
    with refused("photo_not_found"):
        await call("add_scan", scan_id=A, file=f"{C}.jpg")
    with refused("photo_not_found"):
        await call("add_scan", scan_id=A, file="", title="x")
    with refused("invalid_choice"):
        await call("add_scan", scan_id=A, file=f"{A}.jpg", side="top")
    await scan()
    with refused("photo_not_found"):
        await call("add_scan_photo", scan_id=A, file="", side="back")
    with refused("invalid_choice"):
        await call("update_scan", scan_id=A, texts={"top": "x"})
    await scan(titles=["OTHER"])
    (row,) = (await call("list_scans"))["rows"]
    assert row["fields"]["title"] == "Heat"


async def test_a_shelf_that_is_gone(call, scan, home) -> None:
    await scan()
    await call("delete_shelf", shelf_id=home["shelf"], force=True)
    item = (await call("confirm_scan", scan_id=A))["item"]
    assert item["copies"][0]["shelf_id"] is None


# ── With an AI ───────────────────────────────────────────────────────────────


async def test_the_preferred_ai_reads_the_picture(
    hass, fake, call, scan, rows, alex
) -> None:
    reader = (await call("list_scans"))["reader"]
    assert (reader["ai"], reader["name"], reader["pictures"]) == (True, "Fake", True)
    row = await scan(user=alex, reader_id=ENTITY)
    await idle(hass)
    (row,) = await rows()
    assert (row["state"], row["by"], row["reader_name"]) == ("ready", "ai", "Fake")
    (task,) = fake.tasks
    assert task.llm_api is None
    assert fake.pictures == [jpeg()]
    item = (await call("confirm_scan", scan_id=A))["item"]
    assert item["movie"]["directors"] == ["Michael Mann"]
    assert (item["year"], item["copies"][0]["format"]) == (1995, "bluray")
    assert (item["read"]["by"], item["read"]["name"]) == ("ai", "Fake")


async def test_on_this_phone_sends_nothing(hass, fake, call, scan, rows) -> None:
    await call("set_scan_settings", scan_with="phone")
    await scan()
    await idle(hass)
    assert fake.tasks == []
    # A scan that waits for a slow AI does not go either.
    await call("set_scan_settings", scan_with="automatic")
    fake.go.clear()
    await scan(B)
    await scan(C)
    await call("set_scan_settings", scan_with="phone")
    fake.go.set()
    await idle(hass)
    assert len(fake.tasks) == 1
    assert (await rows())[2]["note"] == "scan_phone_only"


async def test_a_request_of_another_action_waits_for_the_setting(
    hass, fake, call, scan, rows
) -> None:
    """A scan that comes while On this phone is saved does not go out."""
    write, slow = Store._async_write_data, asyncio.Event()

    async def wait(self, *args: Any) -> None:
        await slow.wait()
        await write(self, *args)

    with patch.object(Store, "_async_write_data", wait):
        setting = hass.async_create_task(call("set_scan_settings", scan_with="phone"))
        await asyncio.sleep(0.05)
        adding = hass.async_create_task(scan())
        await asyncio.sleep(0.05)
        slow.set()
        await asyncio.gather(setting, adding)
    await idle(hass)
    assert fake.tasks == []
    assert (await rows())[0]["state"] == "ready"


async def test_on_this_phone_while_the_photo_is_looked_up(
    hass, fake, call, scan, media, rows
) -> None:
    """The request is open, but the AI has nothing yet."""
    await scan(on_phone=True)
    exists, slow = media.scans.files.async_exists, asyncio.Event()

    async def wait(file: str) -> bool:
        await slow.wait()
        return await exists(file)

    with patch.object(media.scans.files, "async_exists", wait):
        await call("read_scan", scan_id=A)
        await asyncio.sleep(0.05)
        assert (await rows())[0]["state"] == "reading"
        await call("set_scan_settings", scan_with="phone")
        slow.set()
        await idle(hass)
    assert fake.tasks == []
    (row,) = await rows()
    assert (row["state"], row["note"]) == ("ready", "scan_phone_only")


async def test_1_scan_on_the_phone(hass, fake, call, scan, upload) -> None:
    await scan(on_phone=True)
    back = await upload(B, "back")
    await call("add_scan_photo", scan_id=A, file=back, side="back", on_phone=True)
    await idle(hass)
    assert fake.tasks == []


async def test_a_reader_that_the_user_did_not_see(hass, fake, call, scan) -> None:
    for other in ("", "ai_task.other"):
        with refused("scan_reader_changed"):
            await scan(reader_id=other)
    await idle(hass)
    assert fake.tasks == []


async def test_an_ai_that_reads_only_text(hass, fake, call, scan, rows) -> None:
    fake._attr_supported_features = Feature.GENERATE_DATA
    fake.async_write_ha_state()
    await idle(hass)
    await scan()
    # With no text there is nothing to send, so the user types the title.
    await scan(B, text="", titles=[])
    await idle(hass)
    (task,) = fake.tasks
    assert fake.pictures == []
    assert '{"cover": "HEAT"}' in task.instructions
    assert [r["state"] for r in await rows()] == ["ready", "failed"]


@pytest.mark.allowed_log(
    "did not read a scan|^The AI did not read", reason="the AI gives an error"
)
async def test_an_ai_that_fails(hass, fake, call, scan, rows) -> None:
    fake.error = HomeAssistantError("no power")
    await scan()
    await idle(hass)
    (row,) = await rows()
    assert (row["state"], row["note"], row["by"]) == (
        "ready",
        "scan_ai_failed",
        "phone",
    )
    assert row["fields"]["title"] == "Heat"
    fake.error = None
    await call("read_scan", scan_id=A)
    await idle(hass)
    assert len(fake.tasks) == 2
    (row,) = await rows()
    assert row["by"] == "ai"


async def test_an_automatic_picture_waits(hass, fake, call, scan, rows) -> None:
    row = await scan(automatic=True)
    assert (row["state"], 0 < row["hold"] <= 5) == ("waiting", True)
    await call("delete_scan", scan_id=A)
    await idle(hass)
    assert (fake.tasks, photos(hass)) == ([], set())


async def test_the_back_goes_with_the_cover(hass, fake, call, scan, upload) -> None:
    await scan(automatic=True)
    await call("update_scan", scan_id=A, wait_for_back=True)
    back = await upload(B, "back", 200)
    for _ in range(2):
        await call("add_scan_photo", scan_id=A, file=back, side="back", text="BACK")
    await idle(hass)
    assert len(fake.tasks) == 1
    assert len(fake.pictures) == 2


async def test_the_user_goes_on_while_a_slow_ai_reads(
    hass, fake, call, scan, rows
) -> None:
    fake.go.clear()
    await scan()
    await scan(B)
    await idle(hass)
    assert [r["state"] for r in await rows()] == ["reading", "waiting"]
    assert len(fake.tasks) == 1
    await call("update_scan", scan_id=A, titles=["HEAT"], texts={"cover": "HEAT"})
    item = (await call("confirm_scan", scan_id=A))["item"]
    reply = await call("list_scans")
    assert [r["id"] for r in reply["rows"]] == [B]
    assert [(r["id"], r["item_id"]) for r in reply["background"]] == [(A, item["id"])]
    fake.go.set()
    await idle(hass)
    # The answer is now a proposal for the item, and it changes nothing by itself.
    first, second = await rows()
    assert (first["item_id"], first["state"], second["state"]) == (
        item["id"],
        "ready",
        "ready",
    )
    fields = {d["field"]: (d["old"], d["new"]) for d in first["differences"]}
    assert fields == {"creator": ("", "Michael Mann"), "year": (None, 1995)}
    again = (await call("get_item", item_id=item["id"]))["item"]
    assert again["year"] is None
    with refused("scan_changed"):
        await call("confirm_scan", scan_id=A, fields=["title"])
    with refused("scan_changed"):
        await call("confirm_scan", scan_id=A, fields=["year"], seen="old")
    now = await call("confirm_scan", scan_id=A, fields=["year"], seen=first["seen"])
    assert (now["item"]["year"], now["item"]["movie"]["directors"]) == (1995, [])
    assert now["item"]["copies"] == item["copies"]


async def test_stop_and_delete_free_the_line(hass, fake, call, scan, rows) -> None:
    fake.go.clear()
    for scan_id in (A, B, C):
        await scan(scan_id)
    await idle(hass)
    await call("stop_scan", scan_id=A)
    await idle(hass)
    assert [r["state"] for r in await rows()] == ["ready", "reading", "waiting"]
    assert (await rows())[0]["note"] == "scan_stopped"
    await call("delete_scan", scan_id=B)
    await idle(hass)
    assert [(r["id"], r["state"]) for r in await rows()] == [
        (A, "ready"),
        (C, "reading"),
    ]
    assert len(fake.tasks) == 3
    assert photos(hass) == {"a", "c"}
    # A second tap on a request that is over does nothing.
    assert (await call("stop_scan", scan_id=A))["scan"]["state"] == "ready"


async def test_a_new_reader_shows_on_the_open_screen(
    hass, fake, call, hass_ws_client, hass_read_only_access_token
) -> None:
    admin = await hass_ws_client(hass)
    user = await hass_ws_client(hass, hass_read_only_access_token)
    for client in (admin, user):
        await client.send_json_auto_id({"type": f"{DOMAIN}/subscribe"})
        assert (await client.receive_json())["success"]
    fake._attr_available = False
    fake.async_write_ha_state()
    await idle(hass)
    assert (await admin.receive_json())["event"] == {"type": "scans_changed"}
    # Another user gets no message for a scan, only for a change of the library.
    await call("add_item", title="Dusk")
    assert (await user.receive_json())["event"] == {"type": "changed"}


async def test_the_ai_that_an_admin_picks(hass, fake, call) -> None:
    hass.data[DATA_PREFERENCES].async_set_preferences(gen_data_entity_id=None)
    await call("set_scan_settings", scan_with="ai")
    assert (await call("list_scans"))["reader"]["problem"] == "ai_not_chosen"
    for wrong in ("ai_task.gone", "sensor.home_keeper_media_items", "light.x"):
        with refused("ai_entity_not_found"):
            await call("set_scan_settings", ai_entity_id=wrong)
    with refused("invalid_choice"):
        await call("set_scan_settings", scan_with="robot")
    reply = await call("set_scan_settings", ai_entity_id=ENTITY)
    assert reply["settings"] == {"scan_with": "ai", "ai_entity_id": ENTITY}
    assert (await call("list_scans"))["reader"]["name"] == "Fake"
    # An AI that is gone stays in the settings, and the other setting can change.
    hass.states.async_remove(ENTITY)
    await call("set_scan_settings", scan_with="automatic")
    await call("set_scan_settings", ai_entity_id=None)


async def test_a_photo_for_a_scan_that_waits_keeps_to_its_reader(
    hass, fake, call, scan, rows, upload
) -> None:
    fake.go.clear()
    await scan(B)
    await scan()
    await idle(hass)
    back = {"scan_id": A, "file": await upload(C, "back"), "side": "back"}
    with refused("scan_reader_changed"):
        await call("add_scan_photo", **back, reader_id="ai_task.other")
    row = (await call("add_scan_photo", **back, on_phone=True))["scan"]
    assert (row["state"], len(row["photos"])) == ("ready", 2)
    fake.go.set()
    await idle(hass)
    assert len(fake.tasks) == 1


async def test_a_new_photo_while_the_ai_has_the_old_one(
    hass, fake, call, scan, rows, upload
) -> None:
    fake.go.clear()
    await scan()
    await idle(hass)
    await call("add_scan_photo", scan_id=A, file=await upload(B), side="cover")
    await idle(hass)
    assert photos(hass) == {"a", "b"}
    fake.go.set()
    await idle(hass)
    assert (await rows())[0]["note"] == "scan_new_photo"
    assert photos(hass) == {"b"}


async def test_the_same_settings_again_save_nothing(hass, media, fake, call) -> None:
    for data in ({"scan_with": "automatic"}, {"scan_with": "ai"}, {"ai_entity_id": ""}):
        reply = await call("set_scan_settings", **data)
        state = media.store.state
        assert await call("set_scan_settings", **data) == reply
        assert media.store.state is state
    await call("set_scan_settings", scan_with="automatic")
    assert "settings" not in media.store.state["local"]["scan"]
    assert (await call("list_scans"))["reader"]["ai"] is True


async def test_2_changes_of_the_settings_keep_on_this_phone(
    hass, fake, call, scan, rows
) -> None:
    for first in (True, False):
        await call("set_scan_settings", scan_with="automatic", ai_entity_id=None)
        changes = [{"scan_with": "phone"}, {"ai_entity_id": ENTITY}]
        await asyncio.gather(
            *(call("set_scan_settings", **c) for c in changes[:: 1 if first else -1])
        )
        assert (await call("list_scans"))["reader"]["ai"] is False
    await scan()
    await idle(hass)
    assert fake.tasks == []


async def test_on_this_phone_during_a_slow_save(hass, fake, call, scan, rows) -> None:
    write, slow = Store._async_write_data, asyncio.Event()

    async def wait(self, *args: Any) -> None:
        await slow.wait()
        await write(self, *args)

    with patch.object(Store, "_async_write_data", wait):
        adding = hass.async_create_task(scan())
        await asyncio.sleep(0.1)
        assert photos(hass) == {"a"}
        setting = hass.async_create_task(call("set_scan_settings", scan_with="phone"))
        await asyncio.sleep(0.01)
        slow.set()
        await asyncio.gather(adding, setting)
    await idle(hass)
    assert fake.tasks == []
    (row,) = await rows()
    assert (row["state"], row["note"]) == ("ready", "scan_phone_only")


async def test_confirm_only_what_the_screen_showed(
    hass, fake, call, scan, rows
) -> None:
    await scan()
    await idle(hass)
    (row,) = await rows()
    await call("update_scan", scan_id=A, titles=["RONIN"])
    for old in ({"choice": row["choices"][0]["id"]}, {"seen": row["seen"]}):
        with refused("scan_changed"):
            await call("confirm_scan", scan_id=A, **old)
    (row,) = await rows()
    item = (await call("confirm_scan", scan_id=A, seen=row["seen"]))["item"]
    assert item["title"] == "Ronin"


@contextmanager
def ai_ends_during_the_save(fake: FakeAI) -> Iterator[None]:
    """The AI answers while the first save writes, so its own save must wait."""
    write = Store._async_write_data

    async def answer_first(self, *args: Any) -> None:
        if not fake.go.is_set():
            fake.go.set()
            await asyncio.sleep(0.02)
        await write(self, *args)

    with patch.object(Store, "_async_write_data", answer_first):
        yield


@pytest.fixture
def finished(hass) -> Any:
    """The item and the state of each event of an ended request."""
    found = async_capture_events(hass, f"{DOMAIN}_scan_reading_finished")
    return lambda: [(e.data["item_id"], e.data["state"]) for e in found]


@pytest.mark.allowed_log("did not read a scan", reason="the AI gives an error")
@pytest.mark.parametrize("error", [None, HomeAssistantError("no")])
async def test_the_ai_ends_during_the_save_of_a_confirm(
    hass, media_entry, fake, call, scan, rows, finished, error
) -> None:
    fake.go.clear()
    fake.error = error
    await scan()
    await idle(hass)
    await call("update_scan", scan_id=A, titles=["HEAT"])
    with ai_ends_during_the_save(fake):
        item = (await call("confirm_scan", scan_id=A))["item"]
        await idle(hass)
    assert finished() == [(item["id"], "failed" if error else "ready")]
    await hass.config_entries.async_reload(media_entry.entry_id)
    found = await rows()
    assert [(r["item_id"], r["by"]) for r in found] == (
        [] if error else [(item["id"], "ai")]
    )
    for row in found:
        assert {d["field"] for d in row["differences"]} == {"creator", "year"}


@pytest.mark.allowed_log("did not read a scan", reason="the AI gives an error")
@pytest.mark.parametrize("error", [None, HomeAssistantError("no")])
async def test_the_ai_ends_while_a_confirm_waits_for_another_save(
    hass, fake, call, scan, rows, finished, error
) -> None:
    fake.go.clear()
    fake.error = error
    await scan()
    await idle(hass)
    await call("update_scan", scan_id=A, titles=["HEAT"])
    write, held, go_on = Store._async_write_data, asyncio.Event(), asyncio.Event()

    async def hold(self, *args: Any) -> None:
        held.set()
        await go_on.wait()
        await write(self, *args)

    with patch.object(Store, "_async_write_data", hold):
        other = hass.async_create_task(call("add_item", title="Other", kind="movie"))
        await held.wait()
        confirm = hass.async_create_task(call("confirm_scan", scan_id=A))
        await asyncio.sleep(0.02)
        fake.go.set()
        await asyncio.sleep(0.02)
        assert finished() == []
        go_on.set()
        await other
        item = (await confirm)["item"]
        await idle(hass)
    assert finished() == [(item["id"], "failed" if error else "ready")]
    assert [(r["item_id"], r["by"]) for r in await rows()] == (
        [] if error else [(item["id"], "ai")]
    )


@pytest.mark.allowed_log("did not read a scan", reason="the AI gives an error")
@pytest.mark.parametrize("end", ["error", "stop", "reload"])
async def test_the_ai_ends_with_no_answer_after_a_confirm(
    hass, media_entry, fake, call, scan, finished, end
) -> None:
    fake.go.clear()
    await scan()
    await idle(hass)
    await call("update_scan", scan_id=A, title="Heat")
    item = (await call("confirm_scan", scan_id=A))["item"]
    assert finished() == []
    if end == "error":
        fake.error = HomeAssistantError("no")
        fake.go.set()
    elif end == "stop":
        await call("stop_scan", scan_id=A)
    else:
        await hass.config_entries.async_reload(media_entry.entry_id)
    await idle(hass)
    assert finished() == [(item["id"], "failed")]
    assert (await call("list_scans"))["background"] == []


# ── Read again ───────────────────────────────────────────────────────────────


async def test_read_items_again(hass, fake, call, scan, rows, home, alex) -> None:
    await scan(on_phone=True)
    item = (await call("confirm_scan", scan_id=A))["item"]
    item_id = item["id"]
    await call("update_item", item_id=item_id, title="Heat!", notes="My note")
    await call("lend_copy", copy_id=item["copies"][0]["id"], party="Robin")
    await call("set_status", item_id=item_id, person_id="alex", status="done")
    reply = await call("read_again", item_ids=[item_id, home["item"]])
    assert reply["skipped"] == [home["item"]]
    await idle(hass)
    (row,) = await rows()
    assert row["id"] == reply["scans"][0]
    marks = {d["field"]: (d["by_hand"], d["selected"]) for d in row["differences"]}
    assert marks == {
        "title": (True, False),
        "creator": (False, True),
        "year": (False, True),
    }
    before = (await call("get_item", item_id=item_id))["item"]
    await call("confirm_scan", scan_id=row["id"], fields=["title", "creator"])
    after = (await call("get_item", item_id=item_id))["item"]
    assert (after["title"], after["movie"]["directors"]) == ("Heat", ["Michael Mann"])
    for name in ("copies", "statuses", "notes", "year", "photos"):
        assert after[name] == before[name], name
    assert (after["read"]["by"], after["read"]["by_hand"]) == ("ai", [])
    assert await rows() == []


async def test_keep_the_old_values(hass, fake, call, scan, rows) -> None:
    await scan(on_phone=True)
    item = (await call("confirm_scan", scan_id=A))["item"]
    await call("read_again", item_ids=[item["id"]])
    await idle(hass)
    (row,) = await rows()
    assert (await call("confirm_scan", scan_id=row["id"]))["item"] == item
    assert await rows() == []
    with refused("item_not_found"):
        await call("read_again", item_ids=[item["id"], "no"])


async def test_an_import_makes_a_proposal_old(hass, fake, call, scan, rows) -> None:
    await scan(on_phone=True)
    item = (await call("confirm_scan", scan_id=A))["item"]
    await call("read_again", item_ids=[item["id"]])
    await idle(hass)
    (row,) = await rows()
    document = await call("export_data")
    found = next(i for i in document["data"]["items"] if i["id"] == item["id"])
    found["year"] = 1986
    await call("import_data", document=document)
    with refused("scan_changed"):
        await call("confirm_scan", scan_id=row["id"], fields=["year"], seen=row["seen"])
    assert (await call("get_item", item_id=item["id"]))["item"]["year"] == 1986


async def test_a_title_typed_in_a_proposal_is_marked(
    hass, fake, call, scan, rows
) -> None:
    await scan(on_phone=True)
    item = (await call("confirm_scan", scan_id=A))["item"]
    await call("read_again", item_ids=[item["id"]])
    await idle(hass)
    (row,) = await rows()
    await call("update_scan", scan_id=row["id"], title="My Heat")
    now = await call("confirm_scan", scan_id=row["id"], fields=["title", "year"])
    assert (now["item"]["title"], now["item"]["year"]) == ("My Heat", 1995)
    assert now["item"]["read"]["by_hand"] == ["title"]


async def test_an_answer_while_the_photos_go(hass, fake, call, scan, finished) -> None:
    await scan(on_phone=True)
    item = (await call("confirm_scan", scan_id=A))["item"]
    fake.go.clear()
    await scan(B)
    await idle(hass)
    await call("read_again", item_ids=[item["id"]])
    with ai_ends_during_the_save(fake):
        await call("delete_scan_photos")
        await idle(hass)
    assert finished() == [(item["id"], "failed"), (None, "ready")]


async def test_read_again_while_the_photos_go(hass, fake, call, scan, rows) -> None:
    await scan(on_phone=True)
    item = (await call("confirm_scan", scan_id=A))["item"]
    _, again = await asyncio.gather(
        call("delete_scan_photos"), call("read_again", item_ids=[item["id"]])
    )
    assert again == {"scans": [], "skipped": [item["id"]]}
    await idle(hass)
    assert (await rows(), fake.tasks) == ([], [])


async def test_a_new_back_of_an_item(hass, fake, call, scan, rows, upload) -> None:
    await scan(on_phone=True)
    item = (await call("confirm_scan", scan_id=A))["item"]
    await call("read_again", item_ids=[item["id"]], on_phone=True)
    (row,) = await rows()
    back = await upload(B, "back")
    await call("add_scan_photo", scan_id=row["id"], file=back, side="back")
    await idle(hass)
    now = (await call("confirm_scan", scan_id=row["id"]))["item"]
    assert [p["side"] for p in now["photos"]] == ["cover", "back"]
    assert photos(hass) == {"a", "b"}


async def test_read_again_keeps_a_photo_that_the_user_just_took(
    hass, fake, call, scan, rows, upload
) -> None:
    await scan(on_phone=True)
    item = (await call("confirm_scan", scan_id=A))["item"]
    await call("read_again", item_ids=[item["id"]], on_phone=True)
    (row,) = await rows()
    for name, side in ((B, "back"), (C, "cover")):
        file = await upload(name, side)
        await call(
            "add_scan_photo", scan_id=row["id"], file=file, side=side, on_phone=True
        )
    await call("read_again", item_ids=[item["id"]])
    await idle(hass)
    assert len(fake.pictures) == 2
    assert photos(hass) == {"a", "b", "c"}
    now = (await call("confirm_scan", scan_id=row["id"]))["item"]
    assert {p["side"]: p["file"] for p in now["photos"]} == {
        "cover": f"{C}.jpg",
        "back": f"{B}.jpg",
    }
    assert photos(hass) == {"b", "c"}


async def test_an_ai_answer_for_a_book(hass, fake, call, scan, rows) -> None:
    fake.answer = HEAT | {"kind": "book", "label": "", "title": "Salt"}
    await scan()
    await idle(hass)
    (row,) = await rows()
    assert row["other_home"] == "Home Keeper Library"


# ── Photos ───────────────────────────────────────────────────────────────────


async def test_who_sees_a_photo(
    hass, call, scan, hass_client, hass_read_only_access_token, hass_client_no_auth
) -> None:
    await scan()
    url = f"/api/{DOMAIN}/scan_photos/{A}.jpg"
    admin, user = await hass_client(), await hass_client(hass_read_only_access_token)
    nobody = await hass_client_no_auth()
    assert (await admin.get(url)).status == 200
    assert (await user.get(url)).status == 404
    await call("confirm_scan", scan_id=A)
    assert (await user.get(url)).status == 200
    assert (await nobody.get(url)).status == 401
    reply = await user.post(f"/api/{DOMAIN}/scan_photos/{B}.jpg?side=cover")
    assert reply.status == 403


async def test_the_photos_go_with_the_item(hass, fake, call, scan, rows) -> None:
    await scan(on_phone=True)
    item = (await call("confirm_scan", scan_id=A))["item"]
    await call("update_item", item_id=item["id"], kind="other", other={"label": "CD"})
    assert photos(hass) == {"a"}
    fake.go.clear()
    await call("read_again", item_ids=[item["id"]])
    await idle(hass)
    assert (await rows())[0]["state"] == "reading"
    await call("delete_item", item_id=item["id"])
    await idle(hass)
    assert (await rows(), photos(hass)) == ([], set())


async def test_delete_all_scan_photos(hass, call, scan, home, hass_ws_client) -> None:
    gone = async_capture_events(hass, f"{DOMAIN}_scan_photos_removed")
    # It comes before the first upload, because no address can be added after a request.
    client = await hass_ws_client(hass)
    await scan()
    await call("confirm_scan", scan_id=A)
    await scan(B)

    async def settings() -> dict[str, Any]:
        await client.send_json_auto_id({"type": f"{DOMAIN}/get_scan_settings"})
        return (await client.receive_json())["result"]

    got = await settings()
    assert got["photos"] == {"count": 1, "bytes": len(jpeg())}
    assert (got["scan_with"], got["entities"], got["read_on_phone"]) == (
        "automatic",
        [],
        1,
    )
    assert await call("delete_scan_photos") == {"items": 1}
    assert await call("delete_scan_photos") == {"items": 0}
    assert [event.data for event in gone] == [{"items": 1}]
    assert (await settings())["photos"] == {"count": 0, "bytes": 0}
    # The open scan keeps its photo.
    assert photos(hass) == {"b"}


async def test_old_scans_and_lost_photos_go_away(hass, call, scan, upload) -> None:
    await scan()
    lost = await upload(C)
    past = time.time() - KEEP_SECONDS - 9
    os.utime(hass.config.path(".storage", PHOTO_FOLDER, lost), (past, past))
    later = dt_util.utcnow() + timedelta(days=31)
    with patch.object(scans, "_now", lambda: later.timestamp()):
        async_fire_time_changed(hass, later)
        await idle(hass)
    assert (await call("list_scans"))["rows"] == []
    assert photos(hass) == set()


async def test_the_daily_clean_up_keeps_the_photos_of_the_items(
    hass, call, scan
) -> None:
    await scan()
    await scan(B)
    await call("confirm_scan", scan_id=A)
    past = time.time() - KEEP_SECONDS - 9
    for name in (A, B):
        os.utime(
            hass.config.path(".storage", PHOTO_FOLDER, f"{name}.jpg"), (past, past)
        )
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(days=1, minutes=1))
    await idle(hass)
    assert photos(hass) == {"a", "b"}


# ── The event ────────────────────────────────────────────────────────────────


@pytest.mark.allowed_log("did not read a scan", reason="the AI gives an error")
async def test_an_event_when_the_ai_ends(hass, fake, call, scan, media_entry) -> None:
    found = async_capture_events(hass, f"{DOMAIN}_scan_reading_finished")

    def news() -> list[dict[str, Any]]:
        out = [e.data for e in found]
        found.clear()
        return out

    await scan()
    await idle(hass)
    assert news() == [{"id": A, "item_id": None, "state": "ready"}]
    # An error after a good reading shows the good one.
    fake.error = HomeAssistantError("no")
    await call("read_scan", scan_id=A)
    await scan(B, titles=[])
    await idle(hass)
    assert news() == [
        {"id": A, "item_id": None, "state": "ready"},
        {"id": B, "item_id": None, "state": "failed"},
    ]
    # No AI, so the caller knows the result from the reply.
    await scan(C, on_phone=True)
    await call("update_scan", scan_id=C, title="Ronin")
    await call("delete_scan", scan_id=B)
    assert news() == []
    # The item is in the library before the answer.
    fake.error = None
    fake.go.clear()
    await call("read_scan", scan_id=A)
    await idle(hass)
    item = (await call("confirm_scan", scan_id=A))["item"]
    assert news() == []
    fake.go.set()
    await idle(hass)
    assert news() == [{"id": A, "item_id": item["id"], "state": "ready"}]
    # A restart ends a request.
    fake.go.clear()
    await call("read_scan", scan_id=C)
    await idle(hass)
    await hass.config_entries.async_reload(media_entry.entry_id)
    await idle(hass)
    assert news() == [{"id": C, "item_id": None, "state": "ready"}]


# ── Save and restart ─────────────────────────────────────────────────────────


async def test_a_restart_keeps_the_scans(
    hass, fake, call, scan, rows, media_entry, hass_storage
) -> None:
    fake.go.clear()
    await scan()
    await scan(B)
    await idle(hass)
    assert await hass.config_entries.async_unload(media_entry.entry_id)
    # As after a restart: the document comes from the file.
    hass_storage[DOMAIN] = json.loads(json.dumps(hass_storage[DOMAIN]))
    fake.go.set()
    assert await hass.config_entries.async_setup(media_entry.entry_id)
    await idle(hass)
    first, second = await rows()
    # The open request is not sent a second time. The row that waited goes now.
    assert (first["note"], first["by"]) == ("scan_stopped", "phone")
    assert (second["by"], len(fake.tasks)) == ("ai", 2)
    assert photos(hass) == {"a", "b"}


async def test_a_start_with_no_change_writes_nothing(hass, media_entry, scan) -> None:
    async def reload() -> int:
        with patch.object(Store, "async_save", autospec=True) as save:
            assert await hass.config_entries.async_reload(media_entry.entry_id)
            await settle(hass)
        return sum(call.args[0].key == DOMAIN for call in save.call_args_list)

    assert await reload() == 0
    await scan()
    assert await reload() == 0


@pytest.mark.allowed_log("The scan queue is not saved", reason="the disk is full")
async def test_a_full_disk_adds_nothing(hass, call, scan, rows, home) -> None:
    await scan()
    with patch.object(Store, "_async_write_data", side_effect=WriteError("full")):
        with pytest.raises(HomeAssistantError) as caught:
            await call("confirm_scan", scan_id=A)
        assert caught.value.translation_key == "save_failed"
    assert len((await call("list_items"))["items"]) == 1
    assert len(await rows()) == 1
    await call("confirm_scan", scan_id=A)
    assert len((await call("list_items"))["items"]) == 2


@pytest.mark.allowed_log("The scan queue is not saved", reason="the disk is full")
async def test_an_item_and_its_scan_are_1_save(
    hass, hass_storage, media_entry, call, scan, rows
) -> None:
    """The power fails just after the item is on the disk."""
    await scan(on_phone=True)
    write, count = Store._async_write_data, 0

    async def once(self, *args: Any) -> None:
        nonlocal count
        if self.key == DOMAIN:
            count += 1
            if count > 1:
                raise WriteError("no power")
        await write(self, *args)

    with patch.object(Store, "_async_write_data", once):
        await call("confirm_scan", scan_id=A)
        await hass.config_entries.async_unload(media_entry.entry_id)
    assert count
    assert await hass.config_entries.async_setup(media_entry.entry_id)
    await idle(hass)
    assert await rows() == []
    assert len((await call("list_items"))["items"]) == 2
    assert photos(hass) == {"a"}


@pytest.mark.allowed_log("The scan queue is not saved", reason="the disk is full")
async def test_a_full_disk_leaves_no_request(hass, fake, call, scan, rows) -> None:
    fake.go.clear()
    await scan()
    await scan(B)
    await idle(hass)
    with (
        patch.object(Store, "_async_write_data", side_effect=WriteError("full")),
        pytest.raises(HomeAssistantError),
    ):
        await call("delete_scan", scan_id=A)
    await idle(hass)
    # The next scan was not sent, because its state was not saved. It can go now.
    (row,) = await rows()
    assert (row["id"], row["note"]) == (B, "scan_not_saved")
    await call("read_scan", scan_id=B)
    await idle(hass)
    assert ((await rows())[0]["state"], len(fake.tasks)) == ("reading", 2)


@pytest.mark.parametrize("name", ["confirm_scan", "delete_scan_photos"])
async def test_a_cancelled_call_ends_its_work(
    hass, fake, call, scan, rows, name
) -> None:
    """The queue in memory also knows the change, so a second tap adds nothing."""
    await scan(on_phone=True)
    data = {"scan_id": A}
    if name == "delete_scan_photos":
        item = (await call("confirm_scan", **data))["item"]
        await call("read_again", item_ids=[item["id"]])
        await idle(hass)
        data = {}
    write, slow = Store._async_write_data, asyncio.Event()
    entered = asyncio.Event()

    async def wait(self, *args: Any) -> None:
        entered.set()
        await slow.wait()
        await write(self, *args)

    with patch.object(Store, "_async_write_data", wait):
        change = hass.async_create_task(call(name, **data))
        await entered.wait()
        change.cancel()
        with pytest.raises(asyncio.CancelledError):
            await change
        slow.set()
        await idle(hass)
    if name == "confirm_scan":
        with refused("scan_gone"):
            await call(name, **data)
        assert len((await call("list_items"))["items"]) == 2
    else:
        assert photos(hass) == set()
        assert all(row["photos"] == [] for row in await rows())


async def test_an_unload_waits_for_a_confirm(
    hass, hass_storage, media_entry, fake, call, scan
) -> None:
    await scan(on_phone=True)
    write, slow = Store._async_write_data, asyncio.Event()
    entered = asyncio.Event()

    async def wait(self, *args: Any) -> None:
        entered.set()
        await slow.wait()
        await write(self, *args)

    with patch.object(Store, "_async_write_data", wait):
        change = hass.async_create_task(call("confirm_scan", scan_id=A))
        await entered.wait()
        reload = hass.async_create_task(
            hass.config_entries.async_reload(media_entry.entry_id)
        )
        done, _ = await asyncio.wait({reload}, timeout=0.05)
        assert done == set()
        slow.set()
        await asyncio.gather(change, reload)
    await idle(hass)
    assert change.result()["item"]["photos"]
    assert (await call("list_scans"))["rows"] == []
    assert photos(hass) == {"a"}


async def test_an_unload_waits_for_the_end_of_an_action(
    hass, media_entry, fake, call, scan
) -> None:
    """The item is saved, and the action still deletes the photos that are left."""
    await scan(on_phone=True)
    delete, slow, entered = PhotoFiles.async_delete, asyncio.Event(), asyncio.Event()

    async def wait(self, *args: Any) -> None:
        entered.set()
        await slow.wait()
        await delete(self, *args)

    with patch.object(PhotoFiles, "async_delete", wait):
        change = hass.async_create_task(call("confirm_scan", scan_id=A))
        await entered.wait()
        unload = hass.async_create_task(
            hass.config_entries.async_unload(media_entry.entry_id)
        )
        done, _ = await asyncio.wait({unload}, timeout=0.05)
        assert done == set()
        slow.set()
        await asyncio.gather(change, unload)


async def test_a_scan_again_while_it_is_deleted(hass, fake, call, scan, rows) -> None:
    """A client sends it again after a bad connection. Its photo is there or refused."""
    await scan(on_phone=True)
    await asyncio.gather(
        call("delete_scan", scan_id=A),
        call("add_scan", scan_id=A, file=f"{A}.jpg", side="cover", on_phone=True),
        return_exceptions=True,
    )
    await idle(hass)
    assert {p["file"][0] for row in await rows() for p in row["photos"]} == photos(hass)


async def test_a_late_second_try_adds_no_second_scan(call, scan, rows) -> None:
    """The first call came through, but the phone did not get the reply."""
    await scan()
    await scan()
    assert len(await rows()) == 1
    await call("confirm_scan", scan_id=A)
    assert await scan() is None
    assert await rows() == []
    # The photo of an item is not for another scan.
    with refused("scan_already_added"):
        await call("add_scan", scan_id=B, file=f"{A}.jpg", side="cover")
    assert len((await call("list_items"))["items"]) == 2


@pytest.mark.parametrize("end", ["confirm_scan", "delete_scan"])
async def test_a_late_second_try_of_a_typed_title(
    hass, media_entry, call, rows, home, end
) -> None:
    """Also after a restart."""
    await call("add_scan", scan_id=A, title="Heat")
    await call(end, scan_id=A)
    items = (await call("list_items"))["items"]
    await hass.config_entries.async_reload(media_entry.entry_id)
    assert await call("add_scan", scan_id=A, title="Heat") == {"scan": None}
    assert await rows() == []
    assert (await call("list_items"))["items"] == items


async def test_a_late_second_try_of_a_deleted_scan(hass, call, scan, rows) -> None:
    await scan(on_phone=True)
    await call("delete_scan", scan_id=A)
    # The photo is gone too.
    late = {"scan_id": A, "file": f"{A}.jpg", "side": "cover"}
    assert await call("add_scan", **late) == {"scan": None}
    assert await scan() is None
    assert await rows() == []


async def test_a_late_second_try_after_the_shelf_is_gone(call, scan, home) -> None:
    await scan()
    await call("confirm_scan", scan_id=A)
    await call("delete_shelf", shelf_id=home["shelf"], force=True)
    assert await scan() is None


async def test_a_second_try_while_the_ai_still_reads(hass, fake, call, scan) -> None:
    """The item is there, and its answer comes later as a proposal."""
    fake.go.clear()
    await scan()
    await idle(hass)
    await call("update_scan", scan_id=A, titles=["HEAT"])
    await call("confirm_scan", scan_id=A)
    assert await scan() is None
    assert len((await call("list_items"))["items"]) == 2


async def test_a_second_try_after_the_reader_changed(hass, fake, call, scan) -> None:
    """The scan is there already, so the retry is not for another reader."""
    await scan(reader_id=ENTITY)
    await call("set_scan_settings", scan_with="phone")
    assert (await scan(reader_id=ENTITY))["id"] == A
    # A title goes to no AI, so its reader does not matter.
    reply = await call("add_scan", scan_id=B, title="Ronin", reader_id="ai_task.old")
    assert reply["scan"]["state"] == "ready"


async def test_a_photo_with_no_text_for_a_text_ai(
    hass, fake, call, scan, upload, rows
) -> None:
    fake._attr_supported_features = Feature.GENERATE_DATA
    fake.async_write_ha_state()
    await idle(hass)
    await scan(text="", titles=["HEAT"])
    await call("add_scan_photo", scan_id=A, file=await upload(B, "back"), side="back")
    await idle(hass)
    (row,) = await rows()
    assert (row["state"], len(row["photos"]), fake.tasks) == ("ready", 2, [])


async def test_the_ai_gets_the_user_of_the_last_tap(
    hass, fake, call, scan, upload, media, alex
) -> None:
    users: list[str] = []

    async def read(_hass: Any, **data: Any) -> dict[str, Any]:
        users.append(data["user_id"])
        return HEAT

    with patch.object(scans.ai, "async_read", read):
        await scan(user=alex)
        await idle(hass)
        await call("read_scan", scan_id=A)
        await idle(hass)
        file = await upload(B, "back")
        await call("add_scan_photo", alex, scan_id=A, file=file, side="back")
        await idle(hass)
    assert users[0] == users[2] == alex.id
    assert users[1] != alex.id


async def test_2_taps_add_1_item(hass, call, scan) -> None:
    await scan()
    done = await asyncio.gather(
        *(call("confirm_scan", scan_id=A) for _ in range(3)), return_exceptions=True
    )
    assert sum(isinstance(reply, dict) for reply in done) == 1
    assert len((await call("list_items"))["items"]) == 2


async def test_the_entry_takes_its_photos_along(hass, scan, media_entry) -> None:
    await scan()
    assert photos(hass) == {"a"}
    await hass.config_entries.async_remove(media_entry.entry_id)
    await idle(hass)
    assert photos(hass) == set()


async def test_no_scan_is_in_the_diagnostics_or_an_event(
    hass, call, scan, media_entry, hass_client
) -> None:
    from custom_components.home_keeper_media.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    seen: list[Any] = []
    hass.bus.async_listen("*", lambda event: seen.append(event))
    await scan()
    diagnostics = await async_get_config_entry_diagnostics(hass, media_entry)
    await call("confirm_scan", scan_id=A)
    await idle(hass)
    own = [e.data for e in seen if e.event_type.startswith(DOMAIN)]
    text = json.dumps([own, diagnostics])
    assert own
    assert "Heat" not in text
    assert ".jpg" not in text


def test_each_error_of_the_scanner_has_a_text() -> None:
    folder = Path(scan_kit.__file__).parent
    source = (folder / "queue.py").read_text(encoding="utf-8")
    keys = set(re.findall(r'QueueError\("(\w+)"\)', source))
    texts = json.loads((folder.parent / "strings.json").read_text(encoding="utf-8"))
    assert len(keys) >= 5
    assert keys <= set(texts["exceptions"])
