"""The HTTP address of the posters: to show one, and to take one from the user.

``/api/home_keeper_media/posters/<file>`` shows a poster with a GET. It needs a login,
so an ``<img>`` needs a signed path. A POST to ``.../posters/<id of an item>`` gives the
item its own poster. The body of that request is the picture, and only an admin can
send it.
"""

from __future__ import annotations

from http import HTTPStatus

from aiohttp import web
from homeassistant.auth.models import User
from homeassistant.components.http import KEY_HASS_USER, HomeAssistantView
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, Unauthorized

from .api_surface import POSTER_PATH
from .const import DOMAIN
from .core.fields import MediaError
from .posters import TYPES
from .runtime import loaded
from .scan_kit.files import PhotoView
from .services import async_take_poster, error_of
from .texts import async_text

MAX_UPLOAD = 10 * 1024 * 1024
_CONTENT_TYPES = dict(TYPES.values())
_STATUS = {
    "not_loaded": HTTPStatus.SERVICE_UNAVAILABLE,
    "save_failed": HTTPStatus.INTERNAL_SERVER_ERROR,
    "item_not_found": HTTPStatus.NOT_FOUND,
    "poster_too_large": HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
}


def can_send(user: User | None) -> bool:
    """Whether this user can send a picture: an admin who is a person.

    Home Assistant makes a user for each of its own programs, such as the Supervisor.
    """
    return user is not None and not user.system_generated and user.is_admin


class PosterView(HomeAssistantView):
    """Shows the posters, and takes the own poster of an item."""

    url = POSTER_PATH
    name = f"api:{DOMAIN}:posters"
    requires_auth = True

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass

    async def get(self, request: web.Request, name: str) -> web.StreamResponse:
        """The picture. A poster is not private, so each user can see it."""
        try:
            path = loaded(self._hass).posters.path(name)
        except HomeAssistantError:
            path = None
        if path is None:
            return web.Response(status=HTTPStatus.NOT_FOUND)
        return web.FileResponse(
            path,
            headers={
                "Content-Type": _CONTENT_TYPES[name.rpartition(".")[2]],
                "X-Content-Type-Options": "nosniff",
                # Each new picture has a new name, so the browser can keep it.
                "Cache-Control": "private, max-age=31536000, immutable",
            },
        )

    async def post(self, request: web.Request, name: str) -> web.Response:
        """Store the picture in the body as the own poster of the item *name*."""
        if not can_send(request.get(KEY_HASS_USER)):
            raise Unauthorized
        try:
            body = await _body(request)
            reply = await async_take_poster(
                self._hass, name, body, self.context(request)
            )
        except MediaError as err:
            return await self._error(error_of(err))
        except HomeAssistantError as err:
            return await self._error(err)
        return self.json(reply)

    async def _error(self, err: HomeAssistantError) -> web.Response:
        key = str(err.translation_key)
        text = await async_text(
            self._hass,
            f"exceptions.{key}.message",
            **(err.translation_placeholders or {}),
        )
        status = _STATUS.get(key, HTTPStatus.BAD_REQUEST)
        return self.json_message(text, status, message_code=key)


class ScanPhotoView(PhotoView):
    """The address of the scan photos, which takes a photo only from a person."""

    async def post(self, request: web.Request, file: str) -> web.Response:
        """Store the photo, as the view of the kit does."""
        if not can_send(request.get(KEY_HASS_USER)):
            return web.Response(status=HTTPStatus.FORBIDDEN)
        return await super().post(request, file)


async def _body(request: web.Request) -> bytes:
    """The body of a request. It stops to read at the limit."""
    body = bytearray()
    if (request.content_length or 0) <= MAX_UPLOAD:
        async for part in request.content.iter_chunked(64 * 1024):
            body += part
            if len(body) > MAX_UPLOAD:
                break
        else:
            return bytes(body)
    raise MediaError("poster_too_large", mb=MAX_UPLOAD // 1024**2)
