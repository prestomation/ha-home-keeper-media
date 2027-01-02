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
- **Movie lookup.** A search on TMDB with the token of the user.
- **Scan screens.** The camera, the queue and the settings of the scanner in the tab. They come from
  Home Keeper Scanner too.
- **Releases of the scanner.** A weekly job that opens a PR for each new release.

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

- **Media in the Home Keeper export.** Register at Home Keeper as a companion, so its export and
  import have the media too.
- **Overdue event.** An event on the day after the due date of a loan. The task in Home Keeper and
  the sensor show it now.
- **New name in the other lists.** A new title of an item changes its task and its to-do item.
- **Finish dates.** Keep each finish date of a person and an item, so that the count of a year stays
  right after a second view. Use the same design in Home Keeper Library.

## Tests

- **1 pass for the code and the models.** Move the order of the calls of a pass to the core, so that
  `loan_sync.py`, `wishlist_sync.py` and the 2 models run the same code.
- **Upgrade from the last release.** After the first release, start the upgrade test with the
  code of that release.
