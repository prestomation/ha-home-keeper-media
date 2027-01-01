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
  - custom_components/home_keeper_media/core/lookup.py
related: [architecture, shared-places]
source_hash: 000000000000
---

# Pure core

The package `core` has the data and the rules of the integration. It imports only Python and
itself. The store, the services and the tab are thin layers on top of it.

## Goals

- **G1. All media, 1 model.** A film, an album and a game are each an item with the same
  general fields. A new kind is 1 more entry in `models.KINDS`.
- **G2. A kind change loses nothing.** The fields of each kind stay with the item, so the
  change back gives the same item.
- **G3. Each rule holds after each change.** `rules.problems` is the list of the rules, and a
  model test checks it after each step of a random sequence of changes.
- **G4. Data of a newer version is safe.** An older version refuses the document and leaves the
  file as it is.
- **G5. Calculate a value.** The place of a copy, the overdue state, the counts and the
  creators are functions in `rules.py`.

## Non-goals

- The storage file, the events on the bus and the texts for the user. They belong to the layers
  on top.
- A model of a box set. A box set is 1 item, and the user decides if it is 1 item or more.

## Design

**Document.** `models.py` lists the sections. Each section is a map by id. `format` is the
version of the data. `document.load` reads the stored form. It refuses a higher `format`, a kind
that it does not know, and a section with the wrong type. It keeps each unknown section and field.

**Item.** The general fields are the title, the creators, the year, the barcode, the description,
the genres, the tags and the notes. `kinds` has 1 section for each kind that the item had:
`kinds.movie` has the original title, the runtime, the directors and the cast, and `kinds.other`
has the label that the user typed, such as "Vinyl". `rules.group_key` gives the group of an item
in a list, with the label in a loose form, so "vinyl" and "Vinyl" are 1 group.

**Copy and loan.** A copy on loan keeps its `shelf_id`. `rules.where_is` looks for an open loan
first, then for the shelf. A return thus gives the place from before the loan. A digital copy has
no shelf and stays at home.

**Transition.** Each function in `transitions.py` takes the document and returns a
`transitions.Change`: a new document, the record and the events. The new document shares each
untouched section with the old one. An error comes before any change, so a refused call leaves the
document as it was. `transitions.Context` gives the time, the date and the ids.

**Export and import.** `transfer.build_export` gives lists of records. It leaves out `local`, which
has the ids of tasks and to-do items of this installation. `transfer.plan_import` checks each
record with the same field checks as a service call. A wrong record gives a problem with its
section and its index, and the other records go on. The same import again changes nothing.

**Lookup and scan.** `lookup.LookupProvider` is the interface of a title search for 1 kind.
`lookup.RecognizedItem` is the result of a scan of a cover. `item_data` and `copy_data` turn it
into the input of `transitions.add_item` and `transitions.add_copy`. A word for a kind that this
version does not know becomes the label of an item of the kind `other`.

## Trade-offs

- **Plain dicts, not classes.** The stored form, the export and the replies have the same shape,
  and an unknown field of a newer version stays. mypy thus checks the functions and not the
  fields. The field checks and the property tests cover that part.
- **The barcode is on the item.** A DVD and a Blu-ray of the same film have different barcodes,
  and the item keeps 1 of them.
- **A new document for each change.** A change copies the sections that it writes. For a home
  with some thousand items this is less than 1 ms, and a failed save can keep the old document.

## One-way doors

- The names of the sections and of the fields, in the storage and in the export.
- The values of `kind`, `format`, `status`, `condition` and `direction`.
- The names and the ids in the events of `transitions.py`.
- The error keys, which are the translation keys of the messages.
