"""Home Keeper Media: the movies and other media of a home, for Home Keeper.

The integration loads from 1 config entry. It follows Home Keeper and shows a repair
issue while Home Keeper is not ready. The services are there from the start of Home
Assistant, and they give a clear error while the entry is not loaded.
"""

from __future__ import annotations

import logging

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import (
    ConfigEntryError,
    ConfigEntryNotReady,
    HomeAssistantError,
)
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.storage import STORAGE_DIR
from homeassistant.helpers.typing import ConfigType
from homeassistant.util import dt as dt_util

from . import card, frontend_assets
from .const import CONF_DOCUMENT, DOMAIN, PHOTO_FOLDER
from .core.fields import MediaError
from .home_keeper import HomeKeeperLink
from .library import LibraryLink
from .loan_sync import LoanSync, async_delete_tasks, async_forget
from .lookups import Lookups
from .poster_view import PosterView, ScanPhotoView
from .posters import PosterFiles
from .runtime import MediaConfigEntry, MediaData
from .scan_kit.files import PhotoFiles
from .scans import Scans, read_queue
from .services import async_register_services
from .store import MediaStore, async_keep
from .websocket_api import async_register_commands
from .wishlist_sync import WishlistSync

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
_LOGGER = logging.getLogger(__name__)

PLATFORMS = (Platform.SENSOR, Platform.TODO)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the services, the commands, and the addresses of the pictures."""
    async_register_services(hass)
    async_register_commands(hass)
    hass.http.register_view(PosterView(hass))

    @callback
    def scans() -> Scans | None:
        entries: list[MediaConfigEntry] = hass.config_entries.async_loaded_entries(
            DOMAIN
        )
        return entries[0].runtime_data.scans if entries else None

    hass.http.register_view(
        ScanPhotoView(
            DOMAIN,
            lambda: found.files if (found := scans()) else None,
            lambda user, file: bool((found := scans()) and found.may_read(user, file)),
        )
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: MediaConfigEntry) -> bool:
    """Set up Home Keeper Media from its config entry."""
    store = MediaStore(hass)
    known = CONF_DOCUMENT in entry.data
    try:
        found = await store.async_load(required=known)
        scans = Scans(hass, entry, store)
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
    posters = PosterFiles(hass, store)
    lookups = Lookups(hass, entry, store, posters)
    entry.runtime_data = MediaData(store, home_keeper, library, posters, lookups, scans)
    await frontend_assets.async_register(hass)
    await home_keeper.async_start()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    library.async_start()
    LoanSync(hass, entry, store).async_start()
    WishlistSync(hass, entry, store).async_start()
    posters.async_start(entry)
    lookups.async_start()
    scans.async_start()
    return True


async def async_unload_entry(hass: HomeAssistant, entry: MediaConfigEntry) -> bool:
    """Unload the config entry. Each link stops through ``entry.async_on_unload``."""
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    await _async_close(entry.runtime_data)
    return True


async def _async_close(media: MediaData) -> None:
    """Wait for what is in progress. A later change and a later poster are refused."""
    # A scan that ends writes to the store.
    await media.scans.async_close()
    await media.store.async_close()
    await media.posters.async_close()


async def async_remove_entry(hass: HomeAssistant, entry: MediaConfigEntry) -> None:
    """Delete the document, the pictures, the card, and the tasks in Home Keeper.

    The data that this version cannot read stays in a file with another name. Its loans
    can come back, so their tasks stay too. The scan photos and the posters of the user
    get the same end in their name. The posters of a lookup go away, because nobody
    would renew them.
    """
    async_forget(hass)
    await card.async_unregister_card(hass)
    if media := getattr(entry, "runtime_data", None):
        # The unload failed, and the store still works.
        await _async_close(media)
    store = MediaStore(hass)
    posters = PosterFiles(hass, store)
    photos = PhotoFiles(hass, PHOTO_FOLDER)
    try:
        await store.async_load(required=CONF_DOCUMENT in entry.data)
        read_queue(store.state)
    except MediaError as err:
        end = f".kept.{dt_util.utcnow():%Y%m%dT%H%M%S}"
        if folder := await posters.async_keep(end):
            _LOGGER.warning("The own posters are now in %s", folder)
        if path := await store.async_keep(end):
            _LOGGER.warning("The stored data cannot be read. It is now in %s", path)
        else:
            _LOGGER.warning("There is no stored data to delete: %r", err)
        # A new installation deletes each photo that it does not know.
        pictures = hass.config.path(STORAGE_DIR, PHOTO_FOLDER)
        if path := await async_keep(hass, pictures, end):
            _LOGGER.warning("The scan photos are now in %s", path)
        return
    await store.async_remove()
    await posters.async_remove()
    await photos.async_remove()
    await async_delete_tasks(hass)
