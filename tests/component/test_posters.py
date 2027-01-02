"""The files of the posters, and the address that shows and takes them."""

from __future__ import annotations

import asyncio
import io
import json
import os
import struct
import threading
import time
from datetime import timedelta
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from conftest import settle
from ha_harness import MockConfigEntry
from homeassistant.auth.const import GROUP_ID_ADMIN
from homeassistant.components.http.auth import async_sign_path
from homeassistant.exceptions import HomeAssistantError
from homeassistant.util.file import WriteError
from PIL import Image

from custom_components.home_keeper_media import posters
from custom_components.home_keeper_media.api_surface import (
    HTTP_CALLS,
    POSTER_PATH,
    SCAN_PHOTO_PATH,
)
from custom_components.home_keeper_media.const import (
    CONF_TMDB_TOKEN,
    DOMAIN,
    PHOTO_FOLDER,
)
from custom_components.home_keeper_media.core import content
from custom_components.home_keeper_media.core.fields import MediaError
from custom_components.home_keeper_media.core.models import empty_state
from custom_components.home_keeper_media.poster_view import MAX_UPLOAD

URL = f"/api/{DOMAIN}/posters/"
HARBOR = {"source": "tmdb", "id": "900001"}


def picture(kind="JPEG", size=(300, 450), mode="RGB", **options) -> bytes:
    file = io.BytesIO()
    Image.new(mode, size, 200 if mode == "L" else None).save(file, kind, **options)
    return file.getvalue()


@pytest.fixture
def folder(hass) -> Path:
    return Path(hass.config.path(".storage", f"{DOMAIN}_posters"))


@pytest.fixture
def names(hass, folder):
    """The names of the files that are there now."""

    async def read(path: Path = folder) -> list[str]:
        return await hass.async_add_executor_job(
            lambda: sorted(file.name for file in path.glob("*"))
        )

    return read


@pytest.fixture
def files(media) -> posters.PosterFiles:
    return media.posters


# ── The pictures ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("kind", "ending"), [("JPEG", "jpg"), ("PNG", "png"), ("WEBP", "webp")]
)
def test_the_ending_of_a_picture(kind, ending) -> None:
    assert posters.ending_of(picture(kind)) == ending


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"<svg xmlns='http://www.w3.org/2000/svg'/>",
        b"<html><script>1</script></html>",
        picture("GIF", mode="P"),
        picture("BMP"),
        picture()[:200],
        picture("PNG")[:60],
    ],
)
def test_other_data_is_no_picture(data) -> None:
    with pytest.raises(MediaError) as caught:
        posters.new_picture(data)
    assert caught.value.key == "poster_unreadable"
    assert posters.ending_of(data[:20]) is None


def test_a_picture_with_too_many_pixels(monkeypatch) -> None:
    monkeypatch.setattr(posters, "MAX_PIXELS", 100)
    assert posters.ending_of(picture(size=(10, 10)))
    assert posters.ending_of(picture(size=(10, 11))) is None
    assert posters.new_picture(picture(size=(10, 10)))
    with pytest.raises(MediaError):
        posters.new_picture(picture(size=(10, 11)))


def test_an_own_picture_is_smaller_and_has_no_metadata() -> None:
    exif = Image.Exif()
    exif[0x010E] = "secret place"
    exif[0x0112] = 6  # The camera was on its side.
    data = picture(size=(2400, 1600), exif=exif)
    assert b"secret place" in data
    new = posters.new_picture(data)
    assert b"secret place" not in new
    with Image.open(io.BytesIO(new)) as image:
        assert (image.format, image.size) == ("JPEG", (800, 1200))
        assert not image.getexif()


def test_a_damaged_picture_is_unreadable() -> None:
    """The picture library raises a TypeError for a resolution that is a text."""
    entries = struct.pack(">HHI4s", 0x011A, 2, 1, b"x") + struct.pack(
        ">HHIHH", 0x0112, 3, 1, 6, 0
    )
    exif = b"Exif\0\0MM\0*" + struct.pack(">IH", 8, 2) + entries + bytes(4)
    data = picture(exif=exif)
    with pytest.raises(MediaError) as caught:
        posters.new_picture(data)
    assert caught.value.key == "poster_unreadable"


def test_an_error_of_the_picture_library_is_no_picture(monkeypatch) -> None:
    data = picture()
    monkeypatch.setattr(posters.Image, "open", Mock(side_effect=TypeError("x")))
    assert posters.ending_of(data) is None


def test_a_grey_picture_with_16_bits_stays_grey() -> None:
    row = struct.pack("<H", 30000) * 1200 + struct.pack("<H", 60000) * 1200
    image = Image.frombytes("I;16", (2400, 1200), row * 1200)
    file = io.BytesIO()
    image.save(file, "PNG")
    with Image.open(io.BytesIO(posters.new_picture(file.getvalue()))) as new:
        assert (new.mode, new.size) == ("RGB", (1200, 600))
        for x, grey in ((100, 30000 // 257), (1100, 60000 // 257)):
            assert all(abs(part - grey) <= 2 for part in new.getpixel((x, 300)))


@pytest.mark.parametrize("mode", ["RGBA", "P", "L", "LA", "1"])
def test_each_kind_of_color_works(mode) -> None:
    image = Image.new("RGBA", (20, 30), (0, 0, 0, 0)).convert(mode)
    file = io.BytesIO()
    image.save(file, "PNG")
    with Image.open(io.BytesIO(posters.new_picture(file.getvalue()))) as new:
        assert (new.mode, new.size) == ("RGB", (20, 30))
        if mode == "RGBA":
            # The part with no color is white, not black.
            assert min(new.getpixel((5, 5))) > 250


# ── The address ──────────────────────────────────────────────────────────────


async def test_give_an_item_its_own_poster(
    hass, home, alex, hass_client, names, call
) -> None:
    client = await hass_client()
    reply = await client.post(URL + home["item"], data=picture("PNG"))
    assert reply.status == 200
    item = (await reply.json())["item"]
    assert item["poster_source"] == "own"
    (file,) = await names()
    assert item["poster"] == URL + file
    assert file.startswith("own-")
    shown = await client.get(item["poster"])
    assert shown.status == 200
    assert shown.headers["Content-Type"] == "image/jpeg"
    assert shown.headers["X-Content-Type-Options"] == "nosniff"
    assert "private" in shown.headers["Cache-Control"]
    assert (await shown.read())[:3] == b"\xff\xd8\xff"
    # A second picture replaces the first one.
    reply = await client.post(URL + home["item"], data=picture("WEBP"))
    await hass.async_block_till_done()
    (new,) = await names()
    assert new != file
    assert (await client.get(item["poster"])).status == 404
    item = (await call("remove_poster", item_id=home["item"]))["item"]
    await hass.async_block_till_done()
    assert item["poster"] is None
    assert await names() == []


async def test_who_can_use_the_address(
    hass, home, sam, hass_client, hass_client_no_auth, hass_read_only_access_token
) -> None:
    """Each row of the table, as a user who is not an admin and with no login."""
    admin = await hass_client()
    user = await hass_client(hass_read_only_access_token)
    nobody = await hass_client_no_auth()
    reply = await admin.post(URL + home["item"], data=picture())
    shown = (await reply.json())["item"]["poster"]
    for call in (c for c in HTTP_CALLS if c.path == POSTER_PATH):
        path = shown if call.method == "GET" else URL + home["item"]
        refused = await user.request(call.method, path, data=picture())
        assert (refused.status == 401) is call.admin_only, call
        assert (await nobody.request(call.method, path)).status == 401
    for method in ("PUT", "DELETE", "PATCH"):
        assert (await admin.request(method, shown)).status == 405
    signed = async_sign_path(hass, shown, timedelta(minutes=1))
    assert (await nobody.get(signed)).status == 200


@pytest.mark.parametrize("path", [POSTER_PATH, SCAN_PHOTO_PATH])
async def test_a_user_of_a_program_sends_no_picture(
    hass, home, hass_client, names, folder, path
) -> None:
    """Such as the Supervisor, which Home Assistant made and which is an admin."""
    program = await hass.auth.async_create_system_user(
        "Program", group_ids=[GROUP_ID_ADMIN]
    )
    assert program.is_admin
    login = await hass.auth.async_create_refresh_token(program)
    client = await hass_client(hass.auth.async_create_access_token(login))
    url = path.format(name=home["item"], file="a" * 32 + ".jpg") + "?side=cover"
    assert (await client.post(url, data=picture())).status in (401, 403)
    assert (await names(), await names(folder.parent / PHOTO_FOLDER)) == ([], [])
    assert (await (await hass_client()).post(url, data=picture())).status == 200


@pytest.mark.allowed_log("cannot be used", reason="a full disk is a case")
async def test_an_error_has_a_key_and_a_text(hass, home, hass_client, names) -> None:
    client = await hass_client()

    async def post(item_id: str, data: bytes) -> tuple[int, str]:
        reply = await client.post(URL + item_id, data=data)
        body = await reply.json()
        assert body["message"]
        return reply.status, body["code"]

    assert await post("nope", picture()) == (404, "item_not_found")
    assert await post(home["item"], b"x") == (400, "poster_unreadable")
    assert await post(home["item"], b"") == (400, "poster_unreadable")
    large = b"x" * (MAX_UPLOAD + 1)
    assert await post(home["item"], large) == (413, "poster_too_large")
    assert await names() == []
    full = WriteError("full")
    with patch.object(posters, "write_utf8_file_atomic", side_effect=full):
        found = await client.post(URL + home["item"], data=picture())
        assert (found.status, (await found.json())["code"]) == (500, "save_failed")


async def test_a_large_body_with_no_length(hass, home, hass_client) -> None:
    async def body():
        for _ in range(MAX_UPLOAD // 1024**2 + 1):
            yield b"x" * 1024**2

    client = await hass_client()
    reply = await client.post(URL + home["item"], data=body())
    assert reply.status == 413


@pytest.mark.parametrize(
    "name",
    [
        "..%2Fhome_keeper_media",
        "%2Fetc%2Fpasswd",
        "own-1.jpg",
        "own-" + "0" * 32 + ".jpg",
        "own-" + "0" * 32 + ".svg",
        "own-" + "0" * 32 + ".jpg.tmp",
    ],
)
async def test_a_name_that_is_no_poster(hass, home, hass_client, name) -> None:
    client = await hass_client()
    # Home Assistant itself refuses a path that leaves its folder.
    assert (await client.get(URL + name)).status in (400, 404)


async def test_the_address_without_a_loaded_entry(
    hass, hk_entry, media_entry, hass_client
) -> None:
    client = await hass_client()
    assert await hass.config_entries.async_unload(media_entry.entry_id)
    name = "own-" + "0" * 32 + ".jpg"
    assert (await client.get(URL + name)).status == 404
    reply = await client.post(URL + "x", data=picture())
    assert (reply.status, (await reply.json())["code"]) == (503, "not_loaded")


# ── The files ────────────────────────────────────────────────────────────────


async def test_a_save_that_fails_leaves_no_file(hass, home, hass_client, names) -> None:
    client = await hass_client()
    error = HomeAssistantError(translation_domain=DOMAIN, translation_key="save_failed")
    with patch(
        "custom_components.home_keeper_media.store.MediaStore._async_write",
        side_effect=error,
    ):
        reply = await client.post(URL + home["item"], data=picture())
    assert reply.status == 500
    assert await names() == []


async def test_a_deleted_item_takes_its_poster_with_it(
    hass, home, hass_client, names, call
) -> None:
    client = await hass_client()
    await client.post(URL + home["item"], data=picture())
    assert len(await names()) == 1
    await call("delete_item", item_id=home["item"])
    await hass.async_block_till_done()
    assert await names() == []


async def test_2_posters_at_the_same_time_leave_1_file(
    hass, home, hass_client, names, call
) -> None:
    client = await hass_client()
    await asyncio.gather(
        *(client.post(URL + home["item"], data=picture()) for _ in range(4))
    )
    await hass.async_block_till_done()
    item = (await call("get_item", item_id=home["item"]))["item"]
    assert await names() == [item["poster"].rpartition("/")[2]]


async def test_a_cancelled_save_goes_to_its_end(hass, files, names) -> None:
    go = threading.Event()

    def slow(data: bytes) -> bytes:
        go.wait(10)
        return data

    with patch.object(posters, "new_picture", slow):
        task = hass.async_create_task(files.async_save_own(picture()))
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        go.set()
        await files.async_close()
    assert len(await names()) == 1


async def test_the_clean_up_deletes_old_files_that_nothing_names(
    hass, home, hass_client, folder, names, files
) -> None:
    client = await hass_client()
    await client.post(URL + home["item"], data=picture())
    (used,) = await names()
    old = time.time() - content.KEEP_SECONDS - 60

    def add() -> None:
        for name in ("tmdb-old.jpg", "own-old.jpg.tmp", "new.jpg"):
            (folder / name).write_bytes(b"x")
            if name != "new.jpg":
                os.utime(folder / name, (old, old))
        os.utime(folder / used, (old, old))

    await hass.async_add_executor_job(add)
    assert await files.async_clean() == set()
    assert await names() == ["new.jpg", used]


async def test_a_lost_poster_of_a_source_comes_back(
    hass, keyed, tmdb, call, folder, names
) -> None:
    item_id = (await call("add_item", ref=HARBOR))["item"]["id"]
    (file,) = await names()
    await hass.async_add_executor_job((folder / file).unlink)
    assert await hass.config_entries.async_reload(keyed.entry_id)
    await settle(hass)
    (new,) = await names()
    assert new != file
    item = (await call("get_item", item_id=item_id))["item"]
    assert item["poster"] == URL + new


async def test_nothing_is_saved_after_the_close(hass, files, names) -> None:
    await files.async_close()
    for job in (
        files.async_save_own(picture()),
        files.async_save("tmdb", picture()),
        files.async_clean(),
    ):
        with pytest.raises(MediaError) as caught:
            await job
        assert caught.value.key == "not_loaded"
    await files.async_delete(["tmdb-" + "a" * 32 + ".jpg"])
    assert await names() == []


async def test_an_unload_closes_the_folder(hass, media_entry, files, names) -> None:
    assert await hass.config_entries.async_unload(media_entry.entry_id)
    with pytest.raises(MediaError) as caught:
        await files.async_save_own(picture())
    assert caught.value.key == "not_loaded"
    assert await names() == []


@pytest.mark.allowed_log("cannot be used", reason="a file that stays is the case")
async def test_a_delete_that_fails_stops_nothing(hass, files, names) -> None:
    file = await files.async_save_own(picture())
    with patch.object(Path, "unlink", side_effect=OSError("busy")):
        await files.async_delete([file])
    assert await names() == [file]


# ── Removal ──────────────────────────────────────────────────────────────────


async def test_a_scan_with_a_title_search_keeps_both_pictures(
    hass, keyed, tmdb, call, hass_client, folder, names
) -> None:
    """The photos of a scan and the posters are in 2 folders with 2 clean-ups."""
    client, scan_id = await hass_client(), "a" * 32
    photo = SCAN_PHOTO_PATH.format(file=f"{scan_id}.jpg")
    photos = folder.parent / PHOTO_FOLDER

    async def files() -> list[str]:
        return await names(photos)

    reply = await client.post(f"{photo}?side=cover", data=picture())
    assert reply.status == 200
    await call("add_scan", scan_id=scan_id, file=f"{scan_id}.jpg", titles=["HARBOUR"])
    item = (await call("confirm_scan", scan_id=scan_id))["item"]
    item = (await call("refresh_item", item_id=item["id"], ref=HARBOR))["item"]
    assert (item["title"], item["year"]) == ("Harbour", 1998)
    assert [p["file"] for p in item["photos"]] == await files()
    (poster,) = await names()

    await keyed.runtime_data.posters.async_clean()
    await keyed.runtime_data.scans._async_clean()
    assert (await names(), await files()) == ([poster], [f"{scan_id}.jpg"])

    exported = json.dumps((await call("export_data"))["data"])
    for hidden in (poster, scan_id, "certainty", "description"):
        assert hidden not in exported
    await call("remove_poster", item_id=item["id"])
    await hass.async_block_till_done()
    assert (await names(), await files()) == ([], [f"{scan_id}.jpg"])

    await call("refresh_item", item_id=item["id"], ref=HARBOR)
    await hass.config_entries.async_remove(keyed.entry_id)
    await hass.async_block_till_done()
    for path in (folder, photos):
        assert not await hass.async_add_executor_job(path.exists)


async def test_the_removal_deletes_all_posters(
    hass, keyed, tmdb, call, hass_client, folder, names
) -> None:
    item_id = (await call("add_item", ref=HARBOR))["item"]["id"]
    client = await hass_client()
    await client.post(URL + item_id, data=picture())
    assert len(await names()) == 2
    await hass.config_entries.async_remove(keyed.entry_id)
    await hass.async_block_till_done()
    assert not await hass.async_add_executor_job(folder.exists)


@pytest.mark.allowed_log(
    "no stored data|Error setting up|are now in", reason="a newer document is the case"
)
@pytest.mark.parametrize("with_own", [True, False])
async def test_a_removal_that_keeps_the_document_keeps_the_own_posters(
    hass, hk_entry, tmdb, hass_storage, folder, names, with_own
) -> None:
    own, other = "own-" + "a" * 32 + ".jpg", "tmdb-" + "b" * 32 + ".jpg"

    def add() -> None:
        folder.mkdir(parents=True)
        for name in (own, other) if with_own else (other,):
            (folder / name).write_bytes(picture())

    await hass.async_add_executor_job(add)
    data = empty_state() | {"format": 99}
    hass_storage[DOMAIN] = {"version": 1, "key": DOMAIN, "data": data}
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_TMDB_TOKEN: tmdb.token})
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert await names() == []
    kept = await hass.async_add_executor_job(
        lambda: list(folder.parent.glob(f"{folder.name}.kept.*"))
    )
    if with_own:
        assert await names(kept[0]) == [own]
    else:
        assert kept == []


async def test_an_export_has_no_file_name(hass, home, hass_client, call) -> None:
    client = await hass_client()
    await client.post(URL + home["item"], data=picture())
    reply = await call("export_data")
    assert reply["skipped"]["own_posters"] == 1
    assert "own-" not in json.dumps(reply["data"])
