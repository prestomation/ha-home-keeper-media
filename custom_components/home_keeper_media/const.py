"""Constants of the Home Assistant side of Home Keeper Media.

This module imports no Home Assistant code, so the unit tier can load it.
"""

from __future__ import annotations

DOMAIN = "home_keeper_media"
NAME = "Home Keeper Media"
ICON = "mdi:movie-open"

# The same string as the version in manifest.json. CI compares them, and the frontend
# bundles read their version from here.
PANEL_VERSION = "0.1.0b6"

STORAGE_KEY = DOMAIN
# The version of the file of Home Assistant. It stays 1, because the document has its
# own number in `format` (core/document.py).
STORAGE_VERSION = 1

# The key in the data of the config entry that says that there is a document.
CONF_DOCUMENT = "has_document"

# The key in the data of the config entry with the read access token of TMDB. Only the
# steps of the config flow write it.
CONF_TMDB_TOKEN = "tmdb_token"
TMDB_TOKEN_URL = "https://www.themoviedb.org/settings/api"

# The folder of the posters, in the folder of the storage files.
POSTER_FOLDER = f"{DOMAIN}_posters"

# The dispatcher signal after each change of the document, with the `Change`.
SIGNAL_CHANGED = f"{DOMAIN}_changed"
# The signal after a change of the number of books on a shelf. It has no data.
SIGNAL_BOOKS = f"{DOMAIN}_library_books"
# The signal when the title search starts or stops to work. It has no data.
SIGNAL_LOOKUP = f"{DOMAIN}_lookup"
# The signal when the Media tab comes or goes. It has no data.
SIGNAL_TAB = f"{DOMAIN}_tab"

# The signal after each change of the scans, or of the reader. It has no data.
SIGNAL_SCANS = f"{DOMAIN}_scans"
# The folder of the scan photos in .storage.
PHOTO_FOLDER = f"{DOMAIN}_photos"

# The integration that this integration requires.
HOME_KEEPER_DOMAIN = "home_keeper"
# The option of Home Keeper with the ids of the tabs that an admin turned off.
HOME_KEEPER_OPTION_HIDDEN_TABS = "hidden_panel_tabs"
HOME_KEEPER_INSTALL_URL = "https://github.com/prestomation/ha-home-keeper#installation"

# The reasons why Home Keeper is not ready. Each one is a config flow abort reason and a
# repair issue id with the same translation key.
ISSUE_HOME_KEEPER_MISSING = "home_keeper_missing"
ISSUE_HOME_KEEPER_NOT_SET_UP = "home_keeper_not_set_up"
ISSUE_HOME_KEEPER_TOO_OLD = "home_keeper_too_old"
HOME_KEEPER_REASONS = (
    ISSUE_HOME_KEEPER_MISSING,
    ISSUE_HOME_KEEPER_NOT_SET_UP,
    ISSUE_HOME_KEEPER_TOO_OLD,
)
# Home Keeper asks for its companions with this event, for example after a restart.
HOME_KEEPER_EVENT_REGISTER_COMPANIONS = "home_keeper_register_companions"

# The built frontend. Home Assistant serves the directory with no login.
STATIC_URL = f"/{DOMAIN}_static"
TAB_JS_FILENAME = "media-tab.js"
CARD_JS_FILENAME = "media-card.js"

# The tab in the panel of Home Keeper, at /home-keeper/media.
TAB_ID = "media"
TAB_ELEMENT = "home-keeper-media-tab"
# The Library tab has 50.
TAB_ORDER = 51
TAB_HOST_API = 1
DOCS_URL = "https://github.com/prestomation/ha-home-keeper-media"

# The repair issue while a to-do list for the things to buy is gone.
ISSUE_TODO_LIST_MISSING = "todo_list_missing"

# The integration that owns the rooms and shelves when it is installed.
LIBRARY_DOMAIN = "home_keeper_library"
