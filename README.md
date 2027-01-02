# Home Keeper Media

[![License](https://img.shields.io/github/license/prestomation/ha-home-keeper-media.svg)](LICENSE)
[![Marketplace](https://img.shields.io/badge/Marketplace-custom-41BDF5.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=prestomation&repository=ha-home-keeper-media&category=integration)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.1%2B-41BDF5.svg)](https://www.home-assistant.io/)

Home Keeper Media is a Home Assistant integration for the media of a home. The goal is 1
library for all physical and digital media: movies, video games and music.

**It needs [Home Keeper](https://github.com/prestomation/ha-home-keeper). Install and set up
Home Keeper first.**

## State

Version 0.1.0 is in development. The integration now connects to Home Keeper. A repair issue shows
the next step if Home Keeper is later removed or disabled. The library comes in the next betas, in
this order:

1. Movies, with their rooms, shelves, loans and the status of each person.
2. Other media, where you type what it is, such as "Vinyl" or "Board game".
3. Video games and music, each with its own search.

The rooms and shelves are shared with
[Home Keeper Library](https://github.com/prestomation/ha-home-keeper-library) when both are
installed.

## Install

1. Install and set up [Home Keeper](https://github.com/prestomation/ha-home-keeper#installation).
2. [Open Home Keeper Media in Marketplace](https://my.home-assistant.io/redirect/hacs_repository/?owner=prestomation&repository=ha-home-keeper-media&category=integration)
   and install it. With Home Assistant before 2026.11, the same link opens HACS.
3. Restart Home Assistant.
4. Go to **Settings → Devices & services → Add integration** and add **Home Keeper Media**.

## Develop

- [Project intent](docs/INTENT.md): what we build, and why.
- [Development](docs/DEVELOPING.md): the tests and the automated checks.
- [Ideas](IDEAS.md): what is not built.
- [Release notes](CHANGELOG.md).
