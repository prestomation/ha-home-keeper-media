"""The built frontend: the static path and the delivery of the card.

CI builds the 2 bundles of ``frontend/dist/``, and git ignores them. Home Assistant
serves that directory at ``/home_keeper_media_static`` before the login, so only built
bundles are there.

The ``?v=`` of each URL is the hash of the bundle, so a browser never uses an old one.
The card needs no Home Keeper and no admin: each user who sees a dashboard can use it.
The admin screens are a tab in the panel of Home Keeper (``home_keeper.py``).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import cast

from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant

from . import card
from .const import CARD_JS_FILENAME, DOMAIN, STATIC_URL

_REGISTERED = f"{DOMAIN}_static_registered"
_HERE = Path(__file__).parent
DIST_DIR = _HERE / "frontend" / "dist"


def _bundle_url(name: str) -> str:
    try:
        digest = hashlib.sha256((DIST_DIR / name).read_bytes()).hexdigest()[:12]
    except OSError:
        digest = "missing"
    return f"{STATIC_URL}/{name}?v={digest}"


async def async_bundle_url(hass: HomeAssistant, name: str) -> str:
    """The URL of a bundle, with the hash of its content."""
    return await hass.async_add_executor_job(_bundle_url, name)


def _texts(key: str) -> dict[str, str]:
    found = {}
    for path in sorted((_HERE / "translations").glob("*.json")):
        strings = json.loads(path.read_text(encoding="utf-8"))
        found[path.stem] = cast(str, strings["selector"]["panel"]["options"][key])
    return found


async def async_panel_texts(hass: HomeAssistant, key: str) -> dict[str, str]:
    """A text of ``selector.panel`` by language.

    Home Keeper selects the language of the user, so it needs all of them.
    """
    return await hass.async_add_executor_job(_texts, key)


async def async_register(hass: HomeAssistant) -> None:
    """Serve the bundles and deliver the card.

    Home Assistant cannot remove a static path, so the path is registered 1 time for
    each run. ``card.async_register_card`` has its own guard.
    """
    if not hass.data.get(_REGISTERED):
        hass.data[_REGISTERED] = True
        await hass.http.async_register_static_paths(
            [StaticPathConfig(STATIC_URL, str(DIST_DIR), False)]
        )
    await card.async_register_card(hass, await async_bundle_url(hass, CARD_JS_FILENAME))
