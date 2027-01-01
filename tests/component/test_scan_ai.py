"""The AI reader of the scan kit with a fake AI entity in a real Home Assistant."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest
from homeassistant.components import ai_task, conversation, media_source
from homeassistant.components.media_source import Unresolvable
from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import (
    MockModule,
    mock_integration,
    mock_platform,
)

from custom_components.home_keeper_media.scan_form import SCAN_FORM
from custom_components.home_keeper_media.scan_kit.ai import (
    ScanPictures,
    async_read,
    ways,
)
from custom_components.home_keeper_media.scan_kit.extract import ScanError

DOMAIN = "home_keeper_media"
ENTITY = "ai_task.fake"
Feature = ai_task.AITaskEntityFeature


class FakeAI(ai_task.AITaskEntity):
    """An AI entity that keeps each task and gives a fixed answer."""

    _attr_name = "Fake"
    entity_id = ENTITY
    _attr_supported_features = Feature.GENERATE_DATA | Feature.SUPPORT_ATTACHMENTS

    def __init__(self) -> None:
        self.tasks: list[ai_task.GenDataTask] = []
        self.pictures: list[bytes] = []
        self.answer: Any = {"title": "Heat", "kind": "movie", "certainty": 0.9}
        self.error: Exception | None = None

    async def _async_generate_data(
        self, task: ai_task.GenDataTask, chat_log: conversation.ChatLog
    ) -> ai_task.GenDataTaskResult:
        self.tasks.append(task)
        for item in task.attachments or []:
            self.pictures.append(
                await self.hass.async_add_executor_job(item.path.read_bytes)
            )
        if self.error:
            raise self.error
        return ai_task.GenDataTaskResult(chat_log.conversation_id, self.answer)


@pytest.fixture
def source(hass: HomeAssistant) -> ScanPictures:
    """The source of the pictures, in an integration that is loaded."""
    pictures = ScanPictures(DOMAIN, "Home Keeper Media scans")

    async def async_get_media_source(hass: HomeAssistant) -> ScanPictures:
        return pictures

    mock_integration(hass, MockModule(DOMAIN))
    mock_platform(
        hass,
        f"{DOMAIN}.media_source",
        SimpleNamespace(async_get_media_source=async_get_media_source),
    )
    hass.config.components.add(DOMAIN)
    return pictures


@pytest.fixture
async def fake(hass: HomeAssistant, source: ScanPictures) -> FakeAI:
    for domain in ("homeassistant", "conversation", "media_source", "ai_task"):
        assert await async_setup_component(hass, domain, {})
    entity = FakeAI()
    await hass.data[ai_task.const.DATA_COMPONENT].async_add_entities([entity])
    await hass.async_block_till_done()
    return entity


async def read(
    hass: HomeAssistant, source: ScanPictures, **more: Any
) -> dict[str, Any]:
    args: dict[str, Any] = {
        "entity_id": ENTITY,
        "task_name": "Cover scan",
        "form": SCAN_FORM,
        "texts": {"cover": "HEAT\nAL PACINO"},
        "pictures": [],
        "source": source,
        "context": Context(),
    }
    return await async_read(hass, **(args | more))


async def test_text(hass: HomeAssistant, fake: FakeAI, source: ScanPictures) -> None:
    got = await read(hass, source)
    assert (got["title"], got["kind"], got["certainty"]) == ("Heat", "movie", 0.9)
    [task] = fake.tasks
    assert task.llm_api is None
    assert task.attachments is None
    assert '{"cover": "HEAT\\nAL PACINO"}' in task.instructions
    # Home Assistant made a schema from the form, and it accepts a full answer.
    assert task.structure is not None
    task.structure({"title": "Heat", "kind": "movie", "certainty": 1, "year": 1995})


async def test_picture(
    hass: HomeAssistant, fake: FakeAI, source: ScanPictures, tmp_path: Path
) -> None:
    file = tmp_path / "a.jpg"
    file.write_bytes(b"\xff\xd8\xffpicture")
    await read(hass, source, texts={}, pictures=[file])
    assert fake.pictures == [b"\xff\xd8\xffpicture"]
    [attachment] = fake.tasks[0].attachments or []
    assert attachment.mime_type == "image/jpeg"
    # After the call the name of the picture is not valid.
    with pytest.raises(Unresolvable):
        await media_source.async_resolve_media(hass, attachment.media_content_id, None)


async def test_a_picture_has_no_web_address_and_no_list(
    hass: HomeAssistant, fake: FakeAI, source: ScanPictures, tmp_path: Path
) -> None:
    with source.lend([tmp_path / "a.jpg"]) as [attachment]:
        found = await media_source.async_resolve_media(
            hass, attachment["media_content_id"], None
        )
        assert (found.url, found.path) == ("", tmp_path / "a.jpg")
        folder = await media_source.async_browse_media(hass, f"media-source://{DOMAIN}")
        assert folder.children == []


async def test_the_picture_is_closed_after_an_error(
    hass: HomeAssistant, fake: FakeAI, source: ScanPictures, tmp_path: Path
) -> None:
    (tmp_path / "a.jpg").write_bytes(b"x")
    fake.error = HomeAssistantError("down")
    with pytest.raises(ScanError) as err:
        await read(hass, source, pictures=[tmp_path / "a.jpg"])
    assert err.value.key == "scan_ai_failed"
    assert source._open == {}


@pytest.mark.parametrize(
    ("more", "key"),
    [
        ({"entity_id": None}, "scan_ai_not_set"),
        ({"entity_id": "ai_task.gone"}, "scan_ai_not_set"),
        ({"texts": {"cover": " \n"}}, "scan_no_text"),
        ({"pictures": [Path("a")] * 4}, "scan_too_many_pictures"),
    ],
)
async def test_nothing_goes_to_the_ai(
    hass: HomeAssistant,
    fake: FakeAI,
    source: ScanPictures,
    more: dict[str, Any],
    key: str,
) -> None:
    with pytest.raises(ScanError) as err:
        await read(hass, source, **more)
    assert err.value.key == key
    assert fake.tasks == []


async def test_an_entity_with_no_pictures(
    hass: HomeAssistant, fake: FakeAI, source: ScanPictures
) -> None:
    assert ways(hass, ENTITY) == {"text": True, "picture": True}
    fake._attr_supported_features = Feature.GENERATE_DATA
    fake.async_write_ha_state()
    assert ways(hass, ENTITY) == {"text": True, "picture": False}
    with pytest.raises(ScanError) as err:
        await read(hass, source, pictures=[Path("a")])
    assert err.value.key == "scan_ai_no_pictures"
    hass.states.async_set(ENTITY, "unavailable", {"supported_features": 3})
    assert ways(hass, ENTITY) == {"text": False, "picture": False}
    assert ways(hass, None) == {"text": False, "picture": False}


async def test_a_slow_ai_gives_a_message(
    hass: HomeAssistant, fake: FakeAI, source: ScanPictures
) -> None:
    fake.error = TimeoutError()
    with pytest.raises(ScanError) as err:
        await read(hass, source)
    assert err.value.key == "scan_ai_timeout"


async def test_home_assistant_checks_the_user(
    hass: HomeAssistant, fake: FakeAI, source: ScanPictures
) -> None:
    """The user of the scan is the user of the AI call."""
    context = Context(user_id="someone")
    with (
        patch.object(
            ai_task.task, "async_check_permissions", side_effect=Unauthorized
        ) as check,
        pytest.raises(Unauthorized),
    ):
        await read(hass, source, context=context)
    assert check.call_args.args[3] is context
    assert fake.tasks == []
