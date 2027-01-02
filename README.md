# Home Keeper Media

[![License](https://img.shields.io/github/license/prestomation/ha-home-keeper-media.svg)](LICENSE)
[![Marketplace](https://img.shields.io/badge/Marketplace-custom-41BDF5.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=prestomation&repository=ha-home-keeper-media&category=integration)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.1%2B-41BDF5.svg)](https://www.home-assistant.io/)

Home Keeper Media is a Home Assistant integration for the media of a home. The goal is 1
library for all physical and digital media: movies, video games and music.

**It needs [Home Keeper](https://github.com/prestomation/ha-home-keeper). Install and set up
Home Keeper first.**

## State

Version 0.1.0 is in development. You use the **Media** tab in the panel of Home Keeper, the
dashboard card, services, sensors and to-do lists:

![The items in the Media tab of Home Keeper](docs/images/items-desktop.png)

- Movies, and other media where you type what it is, such as "Vinyl" or "Board game".
- A title search for movies on TMDB, with your own token. It fills in the details and the poster.
- Rooms, bookcases and shelves, and the place of each copy.
- Loans, with a task in Home Keeper for each due date.
- The status and the wishlist of each person.

Video games and music come later, each with its own
search.

This product uses TMDB and the TMDB APIs but is not endorsed, certified, or otherwise approved by
TMDB.

The rooms and shelves are shared with
[Home Keeper Library](https://github.com/prestomation/ha-home-keeper-library) when both are
installed.

## Install

1. Install and set up [Home Keeper](https://github.com/prestomation/ha-home-keeper#installation).
2. [Open Home Keeper Media in Marketplace](https://my.home-assistant.io/redirect/hacs_repository/?owner=prestomation&repository=ha-home-keeper-media&category=integration)
   and install it. With Home Assistant before 2026.11, the same link opens HACS.
3. Restart Home Assistant.
4. Go to **Settings → Devices & services → Add integration** and add **Home Keeper Media**.

The [guide](https://prestomation.github.io/ha-home-keeper-media/) has a page for each part.

## Develop

- [Project intent](docs/INTENT.md): what we build, and why.
- [Services and entities](docs/INTEGRATING.md), [events](docs/EVENTS.md) and
  [security](docs/SECURITY.md).
- [Development](docs/DEVELOPING.md): the tests and the automated checks.
- [Ideas](IDEAS.md): what is not built.
- [Release notes](CHANGELOG.md).
