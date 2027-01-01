---
title: Shared places
summary: How Home Keeper Media and Home Keeper Library use 1 set of rooms, bookcases and shelves, and what happens when the library comes or goes.
implements:
  - custom_components/home_keeper_media/core/places.py
related: [architecture, core]
source_hash: 000000000000
---

# Shared places

A home has 1 set of rooms and shelves for its books and its media. Home Keeper Library owns the
places when it is installed. This integration then has a copy of them with the same ids. With no
library, this integration owns its places.

## Goals

- **G1. No shelf is lost.** Each own shelf is in the library after a merge, and each shelf stays
  here when the library goes away.
- **G2. No item loses its shelf in a hand-over.** Copies that were on 1 shelf are on 1 shelf after
  it.
- **G3. No shelf is there 2 times.** A shelf of the library with the same name in the same place
  becomes the shelf of the own copies.

## Non-goals

- 2 owners at the same time, with a merge of changes from both sides.

## Design

`shelf_owner` in the document is the id of the config entry of the library that the copy comes
from, or nothing. `places.next_step` gives the next step:

| Library | The document has own places | The document has a copy |
|---|---|---|
| Not installed, disabled or too old | `own` | `release` |
| Installed, and not loaded yet | `own` | `wait` |
| Loaded, the same config entry | `merge` | `mirror` |
| Loaded, another config entry | `merge` | `merge` |

- **Merge.** `places.plan_merge` finds each own place in the library, by its id and then by its name
  below the same parent. 1 place of the library stands for 1 own place. The caller sends the
  missing places to the `import_data` service of the library and makes the plan again.
  `places.adopt` then moves the copies to the shelves of the library.
- **Mirror.** `places.mirror` renews the copy after an event of the library. A shelf that an admin
  deleted in the library is gone here too, and its copies have no shelf then.
- **Release.** `places.release` makes the copy the own places.
- **Import of a file.** While the library owns the places, `transfer.plan_import` changes none of
  them. When the file has a place that is not here, the import adds it and clears `shelf_owner`. The
  next step is then a merge, which sends the place to the library.
- **Wait.** The copy stays. `transitions.py` refuses a change of a place while `shelf_owner` is set,
  because the library makes that change.

The library joins 2 places with the same name in an import. `places.plan_merge` thus gives a number
to a missing place when its name is in use beside it, such as "Shelf 1 (2)". For the library, all
names with only signs or emoji are 1 name, so such a shelf can get a number too.

The library keeps an id only if it has 32 hexadecimal digits. Each place here has such an id, also
after an import, so the second plan finds each place that the first one sent.

The other entry case protects the shelves after a new install of the library. The new library is
empty, and a mirror of it would take each shelf away. The merge sends the shelves to it.

## Tests

- `tests/unit/core/test_core_model.py` has a library that an admin installs, reloads, disables,
  removes and replaces, in a random sequence with all other changes.
- `tests/contract/test_library_import.py` does the merge with the real import code of the library.
  CI runs it for the newest `main` and for the newest release of the library.

## Trade-offs

- **The library wins.** When a place is in both, its name, its area, its note, its order and its
  parent come from the library. A change of a shared shelf here, while the library is off, goes away
  when the library is back.
- **A shelf that the user deletes on 1 side only** comes back with the next merge, because the merge
  cannot see if it is new or deleted.
- **A backup of the library from an earlier day** has the same config entry, so its shelves replace
  the copy. A copy on a shelf that the backup does not have has no shelf then.

## One-way doors

- The field `shelf_owner` in the document.
- The use of `list_locations` and `import_data` of the library, and of its location ids.
