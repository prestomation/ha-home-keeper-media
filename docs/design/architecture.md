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
related: [core, shared-places]
source_hash: 6006f90fd56b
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
| `home_keeper.py` | The check of Home Keeper and the repair issue | Yes |
| `config_flow.py` | The 1 step that adds the integration | Yes |
| `diagnostics.py` | The file that a user adds to a bug report | Yes |
| `__init__.py` | Setup and unload of the config entry | Yes |

**Home Keeper.** `manifest.json` names `home_keeper` and `home_keeper_library` in
`after_dependencies`. Home Assistant then loads them first if they are installed, and loads this
integration also without them. `home_keeper.async_check` gives the reason why Home Keeper is not
ready. The config flow stops with that reason. `HomeKeeperLink` shows it as a repair issue.

**Changes of Home Keeper.** The link listens to the config entries of Home Keeper, and runs the
check `RECHECK_DELAY` seconds after the last change. A reload takes less time than that, so a
reload shows no repair issue. The handler writes only the repair issue, so it never starts itself.
Each check has a number, and only the newest one shows its result. An unload also makes a check old.

**Config entry.** `manifest.json` has `single_config_entry`, so a home has 1 library. The entry
holds no data and no options.

**Diagnostics.** The file has the version of the entry and the state of Home Keeper. It has no
title, name or other data of the home.

## Trade-offs

- The repair issue shows 5 seconds after the user turns Home Keeper off. In return, each reload of
  Home Keeper is quiet.
- `after_dependencies` lets the integration load with no Home Keeper. In return, each part that
  uses Home Keeper must ask for it first.

## One-way doors

- The domain `home_keeper_media`, the version 1.1 of the config entry, and the ids
  `home_keeper_missing` and `home_keeper_not_set_up` of the repair issues.

## Design doc index

| Doc | Topic |
|---|---|
| [core](core.md) | The records, the rules and the changes as pure functions |
| [shared-places](shared-places.md) | The rooms and shelves that 2 integrations share |
