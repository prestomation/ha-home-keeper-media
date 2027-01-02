---
title: Shared places
summary: How Home Keeper Media and Home Keeper Library use 1 set of rooms, bookcases and shelves, and what happens when the library comes or goes.
implements:
  - custom_components/home_keeper_media/core/places.py
  - custom_components/home_keeper_media/library.py
  - custom_components/home_keeper_media/shelf_items.py
related: [architecture, core]
source_hash: c4f8c46bd887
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
| Loaded, the same config entry | `merge` | `mirror`, or `merge` if the library lost its data |
| Loaded, another config entry | `merge` | `merge` |

- **Share.** `places.share` is the merge or the mirror, and gives the places that the library
  lacks. It runs inside the store, so no change comes between the plan and the new document.
- **Merge.** `places.plan_merge` finds each own place in the library, by its id and then by its name
  below the same parent. 1 place of the library stands for 1 own place. The caller sends the
  missing places to the `import_data` service of the library and makes the plan again.
  `places.adopt` then moves the copies to the shelves of the library.
- **Mirror.** `places.mirror` renews the copy after an event of the library. A shelf that an admin
  deleted in the library is gone here too, and its copies have no shelf then.
- **A library that lost its data.** Home Assistant starts the library with no data if its file is
  damaged. `places.is_lost` sees an empty library beside a copy with places. The library also gives
  the new places before it fires the event of a deletion. So the next read is 10 seconds later. If
  the library is still empty and no event told of a removed place, a merge gives the places back.
- **Release.** `places.release` makes the copy the own places.
- **Import of a file.** While the library owns the places, `transfer.plan_import` changes none of
  them. When the file has a place that is not here, the import adds it and clears `shelf_owner`. The
  next step is then a merge, which sends the place to the library. A second import before that
  merge changes each place to the one of the file.
- **Wait.** The copy stays. `transitions.py` refuses a change of a place while `shelf_owner` is set,
  because the library makes that change.
- **Change a place here.** The core checks the call first, because only it knows the copies. Then
  the place service sends the same call to the library, with the user of the caller, and reads the
  places again. An error of the library goes to the caller. While the library loads, the call
  fails with `places_shared`. After 60 seconds with no answer it fails with `library_slow`. The
  change can still come, so 1 more pass reads the places.

`library.LibraryLink` does the steps. It listens to the config entries and to the events of the
library. A pass starts 1 second after a change, and after the setup, so the order of the start
does not matter. The library has 60 seconds for an answer. After a failure the document stays as
it is, the log has 1 warning, and the next pass comes 60 seconds later. The events of our own
import give 1 more read. That read finds equal places, so the loop ends.

**Books and items on 1 shelf.** `shelf_items.py` registers at the library with the number of
different items on each shelf and the page that lists them. It tells the library 1 time about many
changes. The library then shows the number, and it asks before it deletes such a shelf. In the
other direction, `list_locations` has the number of books on each shelf. `LibraryLink.books` keeps
it in memory. The places in a reply have it as `library_books`, and the open tabs read again after
a change. A library without these parts gives no number.

The library joins 2 places with the same name in an import. `places.plan_merge` thus gives a number
to a missing place when its name is in use beside it, such as "Shelf 1 (2)". For the library, all
names with only signs or emoji are 1 name, so such a shelf can get a number too.

The library keeps an id only if it has 32 hexadecimal digits. Each place here has such an id, also
after an import, so the second plan finds each place that the first one sent.

The other entry case protects the shelves after a new install of the library. The new library is
empty, and a mirror of it would take each shelf away. The merge sends the shelves to it.

## Tests

- `tests/unit/core/test_core_model.py` has a library that an admin installs, reloads, disables,
  removes and replaces, in a random sequence with all other changes. An import into it can fail,
  and it can lose its data or its last room.
- `tests/contract/test_library_import.py` does the merge with the real import code of the library.
  CI runs it for the newest `main` and for the newest release of the library.
- `tests/component/test_library_link.py` has a library that is slow, fails or goes away.
- `tests/component/with_library/` has the flows with the real library.

## Trade-offs

- **The library wins.** When a place is in both, its name, its area, its note, its order and its
  parent come from the library. A change of a shared shelf here, while the library is off, goes away
  when the library is back.
- **A shelf that the user deletes on 1 side only** comes back with the next merge, because the merge
  cannot see if it is new or deleted.
- **The last room comes back** if an admin deletes it in the library while this integration is off.
  This looks the same as a library that lost its data.
- **A backup of the library from an earlier day** has the same config entry, so its shelves replace
  the copy. A copy on a shelf that the backup does not have has no shelf then.

## One-way doors

- The field `shelf_owner` in the document.
- The use of `list_locations` and `import_data` of the library, and of its location ids.
- The field `library_books` in a reply, and the page `/home-keeper/media/items;shelf=<id>` that the
  library links to.
