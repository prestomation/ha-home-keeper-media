---
title: Pure core
summary: The items, copies, loans and statuses of Home Keeper Media as plain data, and each change as a pure function.
implements:
  - custom_components/home_keeper_media/core/__init__.py
  - custom_components/home_keeper_media/core/fields.py
  - custom_components/home_keeper_media/core/models.py
  - custom_components/home_keeper_media/core/rules.py
  - custom_components/home_keeper_media/core/transitions.py
  - custom_components/home_keeper_media/core/document.py
  - custom_components/home_keeper_media/core/transfer.py
related: [architecture, shared-places, store-and-services, cover-scan]
source_hash: 3a6183ca66a2
---

# Pure core

The package `core` has the data and the rules of the integration. It imports only Python and
itself. The store, the services and the tab are thin layers on top of it.

## Goals

- **G1. All media, 1 model.** A film, an album and a game are each an item with the same
  general fields. A new kind is 1 more entry in `models.KINDS`, with its
  fields, its formats and the field for who made the item.
- **G2. A kind change loses nothing.** The fields of each kind stay with the item, so the
  change back gives the same item.
- **G3. Each rule holds after each change.** `rules.problems` is the list of the rules, and a
  model test checks it after each step of a random sequence of changes.
- **G4. Stored data is safe.** A document from a newer version, or with damage, gives an error, and
  the file stays as it is.
- **G5. Calculate a value.** The place of a copy, the overdue state, the counts and the
  creators are functions in `rules.py`.

## Non-goals

- The storage file, the events on the bus and the texts for the user. They belong to the layers
  on top.
- A model of a box set. A box set is 1 item, and the user decides if it is 1 item or more.

## Design

**Document.** `models.py` lists the sections. Each section is a map by id. `format` is the
version of the data. `document.load` reads the stored form. It refuses a higher `format`, a kind
that it does not know, a field with the wrong type, and a document that breaks a rule. It keeps
each unknown section and field. A missing field gets its default value, so a later version can add
a field with no new `format`. An id is 32 hexadecimal digits, which
[shared places](shared-places.md) needs.

`local` has what only this installation knows, in 1 map for each purpose: `tasks`, `todo`,
`todo_remove`, `lookup` and `scan`. A change that deletes a record also deletes its rows. A change
that takes an item off the wishlist writes its to-do item to `todo_remove`, so the work is saved
with the change. `transitions.remember` writes a row, with no event.

**Item.** The general fields are the title, the creators, the year, the barcode, the description,
the genres, the tags, the notes and `refs`. `refs` has the id of the item at each source of titles.
`kinds` has 1 section for each kind that the item had:
`kinds.movie` has the original title, the runtime, the directors and the cast, and `kinds.other`
has the label that the user typed, such as "Vinyl". `photos` and `read` come from a
[scan](cover-scan.md). `rules.group_key` gives the group of an item
in a list, with the label in a loose form, so "vinyl" and "Vinyl" are 1 group.
A new kind keeps each section, but the link and the content of a lookup go away
([movie-lookup.md](movie-lookup.md)).

**Copy and loan.** A copy on loan keeps its `shelf_id`. `rules.where_is` looks for an open loan
first, then for the shelf. A return thus gives the place from before the loan. A digital copy has
no shelf and stays at home. `update_loan` can end a loan and open it again, and a copy has at most 1
open loan.

**Status.** The status of a person can be null. The row then has only a rating, a date or notes.

**Transition.** Each function in `transitions.py` takes the document and returns a
`transitions.Change`: a new document, the record and the events. The new document shares each
untouched section with the old one. An error comes before any change, so a refused call leaves the
document as it was. `transitions.Context` gives the time, the date and the ids. `Change.then` joins
2 transitions to 1 change, such as a new item with its copy. The first copy of an item takes it off
the wishlist. With `off_wishlist`, `add_copy` does this for each copy, in the same change.

**Lists.** `rules.copies_by_item` and `rules.open_loans` read a section 1 time. A caller that shows
many items gives this index to `rules.where_is`.

**Export and import.** `transfer.build_export` gives lists of records with the fields that this
version knows. It leaves out `local` and `shelf_owner`, which are for 1 installation, the photos
with `read`, the posters and the content of a lookup. `transfer.plan_import` checks each record with
the same field checks as a service call. A wrong record gives a problem with its section and its
index, and the other records go on. The same import again changes nothing.

Only a service call also checks the year of a date (`models.check_input`) and that the kind of the
item has the format of a loan. A document or a file from before these checks still loads.

An import finds a record by its id. A row without a good id gets an id from its text, which is the
same each time. A second row for the same record is a problem.

A row with a new id can also match an item by its title, its kind, its year and who made it, or a
place by its name. The import uses this match only if 1 row and 1 free record fit. A record that
another row finds by its id is not free. In each other case the row is a new record. After such a
match, the import only fills the empty fields of the record, its `refs` and its statuses.

`models.RANGES` has the lowest and the highest value of each number, and `projections.limits` gives
them to the screens.

The checks of a copy and of a loan are the ones of the services. The first copy of an item takes it
off the wishlist, unless the file has the wishlist of that item.

An import leaves 2 settings of a person as they are, and `transfer.ImportPlan.kept` names them. It
does not turn `share_status` on for a person who is here, and it does not set a to-do list that the
caller does not know.

A copy can need its loan first, and a loan its copy. The import thus reads the rows of both
sections again, until no more rows fit.

**Lookup and scan.** The [movie lookup](movie-lookup.md) has the interface of a title search, and
the rules for what it fills in an item. `lookup.RecognizedItem` is the result of a scan of a cover.
`item_data` and `copy_data` turn it into the input of `transitions.add_item` and
`transitions.add_copy`. A word for a kind that this version does not know becomes the label of an
item of the kind `other`.

## Trade-offs

- **Plain dicts, not classes.** The stored form, the export and the replies have the same shape,
  and an unknown field of a newer version stays. mypy thus checks the functions and not the
  fields. The field checks and the property tests cover that part.
- **A loan has the item and the copy.** The copy gives the item too. The history of the loans and
  the events then need no second read, and a rule checks that both agree.
- **The barcode is on the item.** A DVD and a Blu-ray of the same film have different barcodes,
  and the item keeps 1 of them.
- **A new document for each change.** A change copies the sections that it writes. For a home
  with some thousand items this is less than 1 ms, and a failed save can keep the old document.

## One-way doors

- The names of the sections and of the fields, in the storage and in the export.
- The values of `kind`, `format`, `status`, `condition` and `direction`.
- The names and the ids in the events of `transitions.py`.
- The form of an id, and the way to make an id from a row of a file.
- The error keys, which are the translation keys of the messages.
