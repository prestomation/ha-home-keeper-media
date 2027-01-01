"""Text that Home Assistant does not translate later, such as the name of a task.

The texts are in ``strings.json``, like all others.
"""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers.translation import async_get_translations

from .const import DOMAIN


async def async_text(hass: HomeAssistant, key: str, **values: str) -> str:
    """The text of *key*, such as ``exceptions.not_loaded.message``.

    It is in the language of Home Assistant.
    """
    category = key.split(".")[0]
    texts = await async_get_translations(hass, hass.config.language, category, [DOMAIN])
    return texts[f"component.{DOMAIN}.{key}"].format(**values)
