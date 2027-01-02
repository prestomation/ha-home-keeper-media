"""Home Keeper Media: the movies and other media of a home, for Home Keeper.

The integration loads from 1 config entry. It follows Home Keeper and shows a repair
issue while Home Keeper is not ready. The services are there from the start of Home
Assistant, and they give a clear error while the entry is not loaded.
"""

from __future__ import annotations

import logging

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import (
    ConfigEntryError,
    ConfigEntryNotReady,
    HomeAssistantError,
)
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from . import card, frontend_assets
from .const import CONF_DOCUMENT, DOMAIN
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
_LOGGER = logging.getLogger(__name__)

PLATFORMS = (Platform.SENSOR, Platform.TODO)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the services and the websocket commands."""
    async_register_services(hass)
    async_register_commands(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: MediaConfigEntry) -> bool:
    """Set up Home Keeper Media from its config entry."""
    store = MediaStore(hass)
    known = CONF_DOCUMENT in entry.data
    try:
        found = await store.async_load(required=known)
    except MediaError as err:
        # Another try reads the same file, so the user must act. The file stays.
        raise ConfigEntryError(
            translation_domain=DOMAIN,
            translation_key=err.key,
            translation_placeholders=err.placeholders,
        ) from err
    if not found:
        try:
            await store.async_save()
        except HomeAssistantError as err:
            raise ConfigEntryNotReady(
                translation_domain=DOMAIN, translation_key="save_failed"
            ) from err
    if not known:
        # From now on, an empty document is no answer to a missing file.
        data = {**entry.data, CONF_DOCUMENT: True}
        hass.config_entries.async_update_entry(entry, data=data)
    home_keeper = HomeKeeperLink(hass, entry)
    library = LibraryLink(hass, entry, store)
    entry.runtime_data = MediaData(store, home_keeper, library)
    await frontend_assets.async_register(hass)
    await home_keeper.async_start()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    library.async_start()
    LoanSync(hass, entry, store).async_start()
    WishlistSync(hass, entry, store).async_start()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: MediaConfigEntry) -> bool:
    """Unload the config entry. Each link stops through ``entry.async_on_unload``."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    await entry.runtime_data.store.async_close()
    return True


async def async_remove_entry(hass: HomeAssistant, entry: MediaConfigEntry) -> None:
    """Delete the document, the card and the tasks of the loans in Home Keeper.

    The data that this version cannot read stays in a file with another name. Its loans
    can come back, so their tasks stay too.
    """
    await card.async_unregister_card(hass)
    if media := getattr(entry, "runtime_data", None):
        # The unload failed, and the store still works.
        await media.store.async_close()
    store = MediaStore(hass)
    try:
        await store.async_load(required=CONF_DOCUMENT in entry.data)
    except MediaError as err:
        if path := await store.async_keep():
            _LOGGER.warning("The stored data cannot be read. It is now in %s", path)
        else:
            _LOGGER.warning("There is no stored data to delete: %r", err)
        return
    await store.async_remove()
    await async_delete_tasks(hass)
