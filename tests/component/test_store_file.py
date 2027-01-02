"""The document as a real file, which Home Assistant can move away."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from conftest import settle
from ha_harness import MockConfigEntry

from custom_components.home_keeper_media.const import DOMAIN, PHOTO_FOLDER
from custom_components.home_keeper_media.core.models import empty_state


@pytest.fixture
def hass_storage() -> dict:
    """No mock, so each store writes its file."""
    return {}


async def add_loan_task(hass) -> None:
    await hass.services.async_call(
        "home_keeper",
        "add_task",
        {
            "name": "Get it back",
            "due": "2030-01-01",
            "source": {DOMAIN: {"loan_id": "a" * 32}},
            "managed_by": {"config_entry_id": "before"},
        },
        blocking=True,
        return_response=True,
    )


def task_count(hass) -> int:
    return len(hass.data["home_keeper_fake"]["tasks"])


@pytest.fixture
async def storage(hass, tmp_path) -> Path:
    """The real storage directory of the test. It comes before each config entry."""
    hass.config.config_dir = str(tmp_path)
    path = tmp_path / ".storage"
    await hass.async_add_executor_job(path.mkdir)
    return path


async def files(hass, storage: Path) -> list[str]:
    def read() -> list[str]:
        return sorted(p.name for p in storage.iterdir() if DOMAIN in p.name)

    return await hass.async_add_executor_job(read)


@pytest.mark.allowed_log("Error setting up", reason="a damaged file is the case")
async def test_a_file_that_is_not_json_is_no_new_start(
    hass, storage, hk_entry, media_entry
) -> None:
    await add_loan_task(hass)
    assert await hass.config_entries.async_unload(media_entry.entry_id)
    text = '{"version": 1, "data": {"for'
    await hass.async_add_executor_job((storage / DOMAIN).write_text, text)
    assert not await hass.config_entries.async_setup(media_entry.entry_id)
    assert media_entry.error_reason_translation_key == "document_missing"
    (moved,) = await files(hass, storage)
    assert moved.startswith(f"{DOMAIN}.corrupt.")
    await settle(hass)
    assert task_count(hass) == 1


@pytest.mark.allowed_log(
    "cannot be read|Error setting up", reason="a damaged file is the case"
)
@pytest.mark.parametrize("known", [False, True])
@pytest.mark.parametrize(
    "text",
    [
        "[]",
        "null",
        "5",
        '{"foo": 1}',
        '{"version": 1, "minor_version": 1}',
        '{"version": "x", "data": {}}',
        '{"version": 99, "data": {}}',
        '{"version": 1, "data": []}',
    ],
)
async def test_a_file_that_is_no_storage_file(
    hass, storage, hk_entry, text, known
) -> None:
    await hass.async_add_executor_job((storage / DOMAIN).write_text, text)
    data = {"has_document": True} if known else {}
    entry = MockConfigEntry(domain=DOMAIN, data=data)
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.error_reason_translation_key == "document_damaged"
    await hass.config_entries.async_remove(entry.entry_id)
    (kept,) = await files(hass, storage)
    assert await hass.async_add_executor_job((storage / kept).read_text) == text


@pytest.mark.allowed_log(
    "cannot be read|Error setting up|scan photos are now|no stored data",
    reason="a newer scan queue",
)
@pytest.mark.parametrize(
    ("rows", "key"),
    [
        ({"queue": {"format": 99}}, "document_newer"),
        ({"settings": [1]}, "document_damaged"),
        (None, "document_missing"),
    ],
)
async def test_the_photos_stay_with_data_that_cannot_be_read(
    hass, storage, hk_entry, caplog, rows, key
) -> None:
    """A new installation deletes each photo that it does not know."""
    state = empty_state()
    state["local"] = {"scan": rows}
    text = json.dumps({"version": 1, "data": state})
    photo = storage / PHOTO_FOLDER / f"{'a' * 32}.jpg"

    def prepare() -> None:
        if rows:
            (storage / DOMAIN).write_text(text)
        photo.parent.mkdir()
        photo.write_bytes(b"picture")

    await hass.async_add_executor_job(prepare)
    entry = MockConfigEntry(domain=DOMAIN, data={"has_document": True})
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.error_reason_translation_key == key
    await hass.config_entries.async_remove(entry.entry_id)
    kept = await files(hass, storage)
    assert [name.split(".")[0] for name in kept] == [DOMAIN, PHOTO_FOLDER][not rows :]
    folder = storage / kept[-1]
    assert str(folder) in caplog.text
    assert await hass.async_add_executor_job((folder / photo.name).is_file)


@pytest.mark.allowed_log(
    "cannot be read|Error setting up", reason="a file of a newer version"
)
async def test_a_removal_keeps_a_file_that_cannot_be_read(
    hass, storage, hk_entry, caplog
) -> None:
    await add_loan_task(hass)
    text = json.dumps({"version": 1, "data": empty_state() | {"format": 2}})
    await hass.async_add_executor_job((storage / DOMAIN).write_text, text)
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.config_entries.async_remove(entry.entry_id)
    (kept,) = await files(hass, storage)
    assert kept.startswith(f"{DOMAIN}.kept.2")
    assert str(storage / kept) in caplog.text
    read = await hass.async_add_executor_job((storage / kept).read_text)
    assert read == text
    assert task_count(hass) == 1
    # A new entry starts empty, and leaves the file and the task.
    new = MockConfigEntry(domain=DOMAIN)
    new.add_to_hass(hass)
    assert await hass.config_entries.async_setup(new.entry_id)
    await settle(hass)
    assert await files(hass, storage) == [DOMAIN, kept]
    assert task_count(hass) == 1
