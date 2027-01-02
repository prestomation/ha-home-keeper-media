"""Constants of the Home Assistant side of Home Keeper Media.

This module imports no Home Assistant code, so the unit tier can load it.
"""

from __future__ import annotations

DOMAIN = "home_keeper_media"
NAME = "Home Keeper Media"
ICON = "mdi:movie-open"

# The same string as the version in manifest.json. CI compares them, and the frontend
# bundle will read its version from here.
PANEL_VERSION = "0.1.0b4"

STORAGE_KEY = DOMAIN
# The version of the file of Home Assistant. It stays 1, because the document has its
# own number in `format` (core/document.py).
STORAGE_VERSION = 1

# The key in the data of the config entry that says that there is a document.
CONF_DOCUMENT = "has_document"

# The dispatcher signal after each change of the document, with the `Change`.
SIGNAL_CHANGED = f"{DOMAIN}_changed"
# The signal after a change of the number of books on a shelf. It has no data.
SIGNAL_BOOKS = f"{DOMAIN}_library_books"

# The signal after each change of the scans, or of the reader. It has no data.
SIGNAL_SCANS = f"{DOMAIN}_scans"
# The folder of the scan photos in .storage.
PHOTO_FOLDER = f"{DOMAIN}_photos"

# The integration that this integration requires.
HOME_KEEPER_DOMAIN = "home_keeper"
HOME_KEEPER_INSTALL_URL = "https://github.com/prestomation/ha-home-keeper#installation"

# The reasons why Home Keeper is not ready. Each one is a config flow abort reason and a
# repair issue id with the same translation key.
ISSUE_HOME_KEEPER_MISSING = "home_keeper_missing"
ISSUE_HOME_KEEPER_NOT_SET_UP = "home_keeper_not_set_up"
HOME_KEEPER_REASONS = (ISSUE_HOME_KEEPER_MISSING, ISSUE_HOME_KEEPER_NOT_SET_UP)

# The repair issue while a to-do list for the things to buy is gone.
ISSUE_TODO_LIST_MISSING = "todo_list_missing"

# The integration that owns the rooms and shelves when it is installed.
LIBRARY_DOMAIN = "home_keeper_library"
