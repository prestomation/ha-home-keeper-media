---
title: Ideas and open work
summary: The backlog of Home Keeper Media work that is not built, for maintainers and agents.
---

# Ideas and open work

This file is the only list of work that is not built. When an item ships, remove it. The design
docs in `docs/design/` describe what is built.

## Planned for the first version

- **Media tab and card.** The tab at `/home-keeper/media` in the panel of Home Keeper. The
  frontend guardrails come with it. [DEVELOPING.md](docs/DEVELOPING.md#with-the-frontend) lists
  them.
- **Camera scanner.** A photo of a cover gives the title. It comes from a separate change. Its
  class `CheckedStore` then replaces `_File` in `store.py`.

## Later kinds

- **Video games.** The kind `game`, with the platform, the publisher and its own lookup.
- **Music.** The kind `music` for CD and vinyl, with the artist, the track list and its own
  lookup.
- **Move from "other".** When a kind arrives, offer to move the items with a label that fits, such
  as "Vinyl" to `music`.
- **TV series.** A series with its seasons, and the status of each season.

## Shared with Home Keeper Library

- **Titles on a shared shelf.** The shelf list shows the titles of the other integration too, in the
  order on the shelf.
- **Shared frontend package.** The tab and the card of both integrations have the same rooms,
  shelves, loans and covers. Put these parts in 1 package that both use.
- **Shared guardrails.** The scripts in `ci/` are copies from Home Keeper. Move them to 1 place
  that each repository calls.

## Services and links

- **Own posters in the export.** The document has no pictures. An archive with the document and the
  pictures could have them.
- **Media in the Home Keeper export.** Register at Home Keeper as a companion, so its export and
  import have the media too.
- **Overdue event.** An event on the day after the due date of a loan. The task in Home Keeper and
  the sensor show it now.
- **New name in the other lists.** A new title of an item changes its task and its to-do item.
- **Finish dates.** Keep each finish date of a person and an item, so that the count of a year stays
  right after a second view. Use the same design in Home Keeper Library.

## Tests

- **Upgrade from the last release.** After the first release, start the upgrade test with the
  code of that release.
