---
title: Ideas and open work
summary: The backlog of Home Keeper Media work that is not built, for maintainers and agents.
---

# Ideas and open work

This file is the only list of work that is not built. When an item ships, remove it. The design
docs in `docs/design/` describe what is built.

## Planned for the first version

- **Store, services and events.** Each action of the core as a service, with an event for each
  change.
- **Media tab and card.** The tab at `/home-keeper/media` in the panel of Home Keeper. The
  frontend guardrails come with it. [DEVELOPING.md](docs/DEVELOPING.md#with-the-frontend) lists
  them.
- **Movie lookup.** A search on TMDB with the token of the user.
- **Camera scanner.** A photo of a cover gives the title. It comes from a separate change.

## Later kinds

- **Video games.** The kind `game`, with the platform, the publisher and its own lookup.
- **Music.** The kind `music` for CD and vinyl, with the artist, the track list and its own
  lookup.
- **Move from "other".** When a kind arrives, offer to move the items with a label that fits, such
  as "Vinyl" to `music`.
- **TV series.** A series with its seasons, and the status of each season.

## Shared with Home Keeper Library

- **Shared frontend package.** The tab and the card of both integrations have the same rooms,
  shelves, loans and covers. Put these parts in 1 package that both use.
- **Shared guardrails.** The scripts in `ci/` are copies from Home Keeper. Move them to 1 place
  that each repository calls.

## Tests

- **Upgrade from the last release.** After the first release, start the upgrade test with the
  code of that release.
