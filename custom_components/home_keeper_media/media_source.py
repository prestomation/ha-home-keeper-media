"""The media source that gives the photos of a scan to the AI, during the call only.

Home Assistant finds this module by its name. The source shows nothing in the media
browser, and no photo has a web address here.
"""

from __future__ import annotations

from homeassistant.core import HomeAssistant, callback
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN, NAME
from .scan_kit.ai import ScanPictures

_PICTURES: HassKey[ScanPictures] = HassKey(f"{DOMAIN}_scan_pictures")


@callback
def scan_pictures(hass: HomeAssistant) -> ScanPictures:
    """The 1 source of this Home Assistant."""
    if _PICTURES not in hass.data:
        hass.data[_PICTURES] = ScanPictures(DOMAIN, NAME)
    return hass.data[_PICTURES]


async def async_get_media_source(hass: HomeAssistant) -> ScanPictures:
    """Called by Home Assistant when it loads the media sources."""
    return scan_pictures(hass)
