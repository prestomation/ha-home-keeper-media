"""The parts of the loaded config entry, as its ``runtime_data``."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError

from .const import DOMAIN
from .home_keeper import HomeKeeperLink
from .library import LibraryLink
from .lookups import Lookups
from .posters import PosterFiles
from .scans import Scans
from .store import MediaStore


@dataclass(frozen=True)
class MediaData:
    """What the services, the commands and the entities use."""

    store: MediaStore
    home_keeper: HomeKeeperLink
    library: LibraryLink
    posters: PosterFiles
    lookups: Lookups
    scans: Scans


type MediaConfigEntry = ConfigEntry[MediaData]


def loaded(hass: HomeAssistant) -> MediaData:
    """The data of the loaded entry, or a localized error."""
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        data: MediaData = entry.runtime_data
        return data
    raise ServiceValidationError(
        translation_domain=DOMAIN, translation_key="not_loaded"
    )
