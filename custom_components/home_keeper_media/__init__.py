"""Home Keeper Media: the movies and other media of a home, for Home Keeper.

The integration loads from 1 config entry. It follows Home Keeper and shows a repair
issue while Home Keeper is not ready. The services are there from the start of Home
Assistant, and they give a clear error while the entry is not loaded.
"""

from __future__ import annotations

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN
from .core.fields import MediaError
from .home_keeper import HomeKeeperLink
from .library import LibraryLink
from .loan_sync import LoanSync, async_delete_tasks
from .runtime import MediaConfigEntry, MediaData
from .services import async_register_services
from .store import MediaStore
from .websocket_api import async_register_commands
from .wishlist_sync import WishlistSync

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
PLATFORMS = (Platform.SENSOR, Platform.TODO)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the services and the websocket commands."""
    async_register_services(hass)
    async_register_commands(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: MediaConfigEntry) -> bool:
    """Set up Home Keeper Media from its config entry."""
    store = MediaStore(hass)
    try:
        await store.async_load()
    except MediaError as err:
        # Another try reads the same file, so the user must act. The file stays.
        raise ConfigEntryError(
            translation_domain=DOMAIN,
            translation_key=err.key,
            translation_placeholders=err.placeholders,
        ) from err
    home_keeper = HomeKeeperLink(hass, entry)
    library = LibraryLink(hass, entry, store)
    entry.runtime_data = MediaData(store, home_keeper, library)
    await home_keeper.async_start()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    library.async_start()
    LoanSync(hass, entry, store).async_start()
    WishlistSync(hass, entry, store).async_start()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: MediaConfigEntry) -> bool:
    """Unload the config entry. Each link stops through ``entry.async_on_unload``."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: MediaConfigEntry) -> None:
    """Delete the document, and the tasks of the loans in Home Keeper."""
    await MediaStore(hass).async_remove()
    await async_delete_tasks(hass)
