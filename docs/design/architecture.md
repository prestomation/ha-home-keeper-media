---
title: Architecture
summary: The layers of Home Keeper Media, how it follows Home Keeper, and where each module belongs.
implements:
  - custom_components/home_keeper_media/__init__.py
  - custom_components/home_keeper_media/api_surface.py
  - custom_components/home_keeper_media/config_flow.py
  - custom_components/home_keeper_media/const.py
  - custom_components/home_keeper_media/diagnostics.py
  - custom_components/home_keeper_media/home_keeper.py
  - custom_components/home_keeper_media/runner.py
  - custom_components/home_keeper_media/core/schedule.py
  - custom_components/home_keeper_media/alone.py
related: [core, shared-places, store-and-services, tab-and-card, movie-lookup, cover-scan]
source_hash: d3cda00c624a
---

# Architecture

Home Keeper Media is a companion of Home Keeper. It has its own config entry and its own code.
Home Keeper gives it a place in the panel.

## Goals

- **G1. The user sees the next step.** If Home Keeper is missing or off, a repair issue says what
  to do.
- **G2. The entry loads in each case.** A problem with Home Keeper or Home Keeper Library leaves
  the config entry loaded.
- **G3. The core needs only Python.** Each rule of the library can be tested in milliseconds.
- **G4. 1 list of surfaces.** `api_surface.py` names everything that another program can use.

## Non-goals

- A panel of its own. The screens are a tab in the panel of Home Keeper.
- A second check of Home Keeper in another module. `home_keeper.py` is the only one.

## Design

| Module | Role | Imports Home Assistant |
|---|---|---|
| `core/` | The data and its rules ([core](core.md)) | No |
| `api_surface.py` | The services, commands and events that others can use | No |
| `const.py` | The names that more than 1 module uses | No |
| `home_keeper.py` | The check of Home Keeper, the repair issue and the tab | Yes |
| `frontend_assets.py`, `card.py` | The built screens ([tab and card](tab-and-card.md)) | Yes |
| `config_flow.py` | The step that adds the integration, and the steps for the token | Yes |
| `diagnostics.py` | The file that a user adds to a bug report | Yes |
| `store.py` | The document, its file and its events ([store and services](store-and-services.md)) | Yes |
| `services.py`, `websocket_api.py` | The ways in | Yes |
| `scans.py`, `scan_calls.py`, `scan_form.py`, `scan_rows.py`, `media_source.py` | The [scan of covers](cover-scan.md) | Yes |
| `scan_kit/` | A copy of Home Keeper Scanner, which nobody changes here | In part |
| `library.py`, `shelf_items.py` | The link to Home Keeper Library ([shared places](shared-places.md)) | Yes |
| `loan_sync.py`, `wishlist_sync.py` | The links to the tasks and to the to-do lists | Yes |
| `tmdb_client.py`, `lookups.py` | The title search and its background work ([movie lookup](movie-lookup.md)) | Yes |
| `posters.py`, `poster_view.py` | The files of the posters and their HTTP address | Yes |
| `runner.py` | 1 run of a link for many changes, a new try after a failure, and the time limit of each call | Yes |
| `alone.py` | 1 job at a time and to its end, for the store and for the posters | Yes |
| `sensor.py`, `todo.py` | The [entities](entities.md) | Yes |
| `__init__.py` | Setup, unload and removal of the config entry | Yes |

**Home Keeper.** `manifest.json` names `home_keeper` and `home_keeper_library` in
`after_dependencies`, and also `ai_task` and `media_source` for the scans and `lovelace` for the
card. If they are installed, Home Assistant loads them first. This integration also loads without
them.

**The check.** `home_keeper.async_check` gives the reason why Home Keeper is not ready. The config
flow stops with that reason. `HomeKeeperLink` shows it as a repair issue. With no reason, there is a
Media tab and a companion row in Home Keeper. That row has the switch of the tab.
`HomeKeeperLink.shows_tab` is true while the tab is there and the switch is on. A change of it sends
`SIGNAL_TAB`, and the open screens read it in `get_state`.

**An old Home Keeper.** The check looks for the module `panel_tabs` of Home Keeper, and not for a
version number. So it is also right for a beta.

**Changes of Home Keeper.** The link listens to the config entries of Home Keeper, and runs the
check `RECHECK_DELAY` seconds after the last change. A reload takes less time than that, so a
reload shows no repair issue and keeps the tab. The link adds the tab again after each check,
because Home Keeper forgets the tabs when its entry is removed.
Each check has a number, and only the newest one shows its result. An unload also makes a check old.

**Config entry.** `manifest.json` has `single_config_entry`, so a home has 1 library. The entry
has no options. Its data has the token of the lookup, and a mark that there is a document. Its
`runtime_data` has the store and the links.

**Links.** Each link has a plan in the core and a module that does the steps. The plan compares both
sides, so a lost event costs nothing. `runner.Runner` starts a pass 1 second after a change, and 1
pass sees all changes of that second. A change during a pass gives 1 more pass. No link delays the
setup.

**Pictures.** The setup registers the HTTP views of the posters and of the scan photos 1 time. Each
view asks for the loaded entry at each request.

**Diagnostics.** The file has the version of the entry, the state of Home Keeper, of the library and
of the lookup, and the number of records in each section. It has no title, name or other data of the
home.

## Trade-offs

- The repair issue shows 5 seconds after the user turns Home Keeper off. In return, each reload of
  Home Keeper is quiet.
- A link is up to 1 second late. In return, an import of 1000 rows gives 1 pass.
- `after_dependencies` lets the integration load with no Home Keeper. In return, each part that
  uses Home Keeper must ask for it first.

## One-way doors

- The domain `home_keeper_media`, the version 1.1 of the config entry, and the ids
  `home_keeper_missing`, `home_keeper_not_set_up` and `home_keeper_too_old` of the repair issues.

## Design doc index

| Doc | Topic |
|---|---|
| [core](core.md) | The records, the rules and the changes as pure functions |
| [store-and-services](store-and-services.md) | The storage, the services, who can call them, and the replies |
| [tab-and-card](tab-and-card.md) | The Media tab, the card and the bundles |
| [confirm-dialog](confirm-dialog.md) | The question before a delete or an import |
| [movie-lookup](movie-lookup.md) | The title search, the posters, and the terms of TMDB |
| [entities](entities.md) | The sensors and the to-do list of each person |
| [loan-tasks](loan-tasks.md) | The loans as tasks in Home Keeper |
| [wishlist](wishlist.md) | The things to buy on a to-do list |
| [cover-scan](cover-scan.md) | The queue, the readers and the photos of the scans |
| [shared-places](shared-places.md) | The rooms and shelves that 2 integrations share |
