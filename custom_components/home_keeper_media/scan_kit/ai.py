"""Ask an AI entity of Home Assistant to fill in the form for a scanned item.

The call goes through the service ``ai_task.generate_data`` with the context of the
user. Home Assistant thus checks that this user may use the AI entity. The call gives
the AI no tools: it never sets ``llm_api``.

Home Assistant takes a picture only from a media source with a local file.
:class:`ScanPictures` is that source. It knows a picture only during the call, under
a random name, and it never gives a web address for it.
"""

from __future__ import annotations

import asyncio
import secrets
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from homeassistant.components.media_player import MediaClass
from homeassistant.components.media_source import (
    BrowseMediaSource,
    MediaSource,
    MediaSourceItem,
    PlayMedia,
    Unresolvable,
)
from homeassistant.const import ATTR_SUPPORTED_FEATURES, STATE_UNAVAILABLE
from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, Unauthorized

from .extract import Form, ScanError, clean, instructions, structure

AI_TIMEOUT_S = 90
MAX_PICTURES = 3
_MIME = "image/jpeg"


class ScanPictures(MediaSource):
    """The pictures of the scans that run now."""

    def __init__(self, domain: str, name: str) -> None:
        super().__init__(domain)
        self.name = name
        self._open: dict[str, Path] = {}

    @contextmanager
    def lend(self, paths: Sequence[Path]) -> Iterator[list[dict[str, str]]]:
        """Give the pictures as attachments, until the block ends."""
        names = {secrets.token_hex(16): path for path in paths}
        self._open |= names
        try:
            yield [
                {
                    "media_content_id": f"media-source://{self.domain}/{name}",
                    "media_content_type": _MIME,
                }
                for name in names
            ]
        finally:
            for name in names:
                del self._open[name]

    async def async_resolve_media(self, item: MediaSourceItem) -> PlayMedia:
        """The file of a picture, for the AI only. It has no web address."""
        if (path := self._open.get(item.identifier)) is None:
            raise Unresolvable("The picture is not there")
        return PlayMedia("", _MIME, path=path)

    async def async_browse_media(self, item: MediaSourceItem) -> BrowseMediaSource:
        """An empty folder. The pictures of a scan are not for the media browser."""
        return BrowseMediaSource(
            domain=self.domain,
            identifier=None,
            media_class=MediaClass.DIRECTORY,
            media_content_type="",
            title=self.name,
            can_play=False,
            can_expand=True,
            children=[],
        )


@callback
def ways(hass: HomeAssistant, entity_id: str | None) -> dict[str, bool]:
    """Whether the AI entity can use text and pictures now."""
    state = hass.states.get(entity_id) if entity_id else None
    if state is None or state.state == STATE_UNAVAILABLE:
        return {"text": False, "picture": False}
    # The entity is there, so its integration is loaded. Without an AI, a home does
    # not need the packages of ``ai_task``.
    from homeassistant.components.ai_task import AITaskEntityFeature as Feature

    features = int(state.attributes.get(ATTR_SUPPORTED_FEATURES, 0))
    text = bool(features & Feature.GENERATE_DATA)
    return {
        "text": text,
        "picture": text and bool(features & Feature.SUPPORT_ATTACHMENTS),
    }


async def async_read(
    hass: HomeAssistant,
    *,
    entity_id: str | None,
    task_name: str,
    form: Form,
    texts: Mapping[str, str],
    pictures: Sequence[Path],
    source: ScanPictures,
    context: Context,
) -> dict[str, Any]:
    """Ask the AI for the fields of 1 item. The caller deletes the picture files."""
    can = ways(hass, entity_id)
    if not entity_id or not can["text"]:
        raise ScanError("scan_ai_not_set")
    if pictures and not can["picture"]:
        raise ScanError("scan_ai_no_pictures")
    if not pictures and not any(t.strip() for t in texts.values()):
        raise ScanError("scan_no_text")
    if len(pictures) > MAX_PICTURES:
        raise ScanError("scan_too_many_pictures")
    with source.lend(pictures) as attachments:
        data: dict[str, Any] = {
            "entity_id": entity_id,
            "task_name": task_name,
            "instructions": instructions(texts, len(pictures)),
            "structure": structure(form),
        }
        if attachments:
            data["attachments"] = attachments
        try:
            async with asyncio.timeout(AI_TIMEOUT_S):
                reply = await hass.services.async_call(
                    "ai_task",
                    "generate_data",
                    data,
                    blocking=True,
                    context=context,
                    return_response=True,
                )
        except Unauthorized:
            raise
        except TimeoutError as err:
            raise ScanError("scan_ai_timeout") from err
        except HomeAssistantError as err:
            raise ScanError("scan_ai_failed") from err
    return clean(form, (reply or {}).get("data"))
