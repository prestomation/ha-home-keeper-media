---
title: Tab and card
summary: How the Media tab runs in the panel of Home Keeper, how the card shows the media of a person, and how both read, draw and ship.
implements:
  - custom_components/home_keeper_media/card.py
  - custom_components/home_keeper_media/card_resource.py
  - custom_components/home_keeper_media/frontend_assets.py
  - custom_components/home_keeper_media/frontend/src/access.ts
  - custom_components/home_keeper_media/frontend/src/api.ts
  - custom_components/home_keeper_media/frontend/src/card-index.ts
  - custom_components/home_keeper_media/frontend/src/card.ts
  - custom_components/home_keeper_media/frontend/src/dialog.ts
  - custom_components/home_keeper_media/frontend/src/dom.ts
  - custom_components/home_keeper_media/frontend/src/flow.ts
  - custom_components/home_keeper_media/frontend/src/forms.ts
  - custom_components/home_keeper_media/frontend/src/gate.ts
  - custom_components/home_keeper_media/frontend/src/global.d.ts
  - custom_components/home_keeper_media/frontend/src/i18n.ts
  - custom_components/home_keeper_media/frontend/src/live.ts
  - custom_components/home_keeper_media/frontend/src/locales/index.ts
  - custom_components/home_keeper_media/frontend/src/markdown.ts
  - custom_components/home_keeper_media/frontend/src/markup.ts
  - custom_components/home_keeper_media/frontend/src/page.ts
  - custom_components/home_keeper_media/frontend/src/poster-signer.ts
  - custom_components/home_keeper_media/frontend/src/styles.ts
  - custom_components/home_keeper_media/frontend/src/tab-dialogs.ts
  - custom_components/home_keeper_media/frontend/src/tab-import.ts
  - custom_components/home_keeper_media/frontend/src/tab-index.ts
  - custom_components/home_keeper_media/frontend/src/tab-items.ts
  - custom_components/home_keeper_media/frontend/src/tab-lists.ts
  - custom_components/home_keeper_media/frontend/src/tab-shelves.ts
  - custom_components/home_keeper_media/frontend/src/tab-types.ts
  - custom_components/home_keeper_media/frontend/src/tab.ts
  - custom_components/home_keeper_media/frontend/src/tmdb.ts
  - custom_components/home_keeper_media/frontend/src/types.ts
  - custom_components/home_keeper_media/frontend/src/utils.ts
related: [architecture, store-and-services, shared-places, confirm-dialog]
source_hash: 0fca8ece634c
---

# Tab and card

The frontend is 2 JavaScript modules. The panel of Home Keeper loads the Media tab. Each user can
add the card to a dashboard. The rules for a change are in
[frontend.md](../../.amazonq/rules/frontend.md).

## Goals

- **G1. The address is the page.** Each page of the tab has an address, and Back and Forward move
  between the pages.
- **G2. A user sees only what they can do.** No page shows an action that the backend refuses.
- **G3. Each page follows a change** with no reload, also a change in Home Keeper Library.
- **G4. Each page works on a phone.**
- **G5. Each text is in the language of the user**, with the plural forms of that language.

## Non-goals

- The places when Home Keeper Library owns them. The page links to the library.
- Admin work in the card. The card changes only the status of its person.
- A framework. The tab and the card are plain custom elements.

## Design

**Delivery.** `ci/build-frontend.sh` builds `media-tab.js` and `media-card.js` with the texts in
them. `frontend_assets.py` serves them, and the address of each has the hash of its content. Home
Keeper gets the address of the tab. `card.py` adds the card as a resource of the dashboards. If the
resources are in YAML, or the resource cannot be written, it adds the card to each page of the
frontend. Never both, because the element can then be missing on a dashboard.

**Rules.** These modules know no page and no Home Assistant, and a test runs them alone:

| Module | Rule |
|---|---|
| `flow.ts` | What a late reply and a second click do, and to which record a change goes |
| `gate.ts` | When a render must wait, and when a typed date goes out |
| `live.ts` | When to subscribe, to read and to try again. The tab and the card share it. |
| `page.ts` | What a move to another page keeps and closes |
| `dialog.ts` | The steps of a dialog, and which late reply still counts |
| `forms.ts` | From a form to the commands, also for a new try after an error |
| `access.ts` | What a user can do |
| `utils.ts` | The addresses, the filters, the order, the counts and the card |

**State.** `api.ts` has each websocket command. `get_state` also has the day in the home, the kinds,
the formats, the limits of the texts and the numbers, and the days to each due date. So a rule of
the core has no copy here. 1 read runs at a time, and a change in that time gives 1 more read. A
connection that comes back gives a new read too. `utils.normalizeState` makes flat lists of it.

**Pages of the tab.** The panel gives the element `hass`, `narrow`, `route` and `host`. The setter
of `route` is the only place that changes the page. `utils.parseRoute` reads the path, and
`utils.buildPath` writes it. The panel gives the tab only the path. So the filters are parts of the
path, such as `/items;q=ferry;status=done`.

| Path | Page | Module |
|---|---|---|
| `/items`, `/items/<id>` | The list with its filters, and 1 item | `tab-items.ts` |
| `/shelves`, `/shelves/<room id>` | The rooms with their bookcases and shelves | `tab-shelves.ts` |
| `/loans;tab=in`, `/loans;tab=returned` | The loans | `tab-lists.ts` |
| `/wishlist`, `/settings` | The wishlist, and the settings of each person | `tab-lists.ts` |
| `/import` | The import with its test run | `tab-import.ts` |

The filters are `q`, `kind`, `status`, `format`, `shelf`, `owned`, `sort` and `view`.

**Render.** A page is a function that gives HTML. `dom.renderKeepFocus` puts it on the page, and
the field with the focus stays as it is. Chrome sends `change` when a render removes a field, so
`data-of` names the record for its text and its save (`flow.markOf`). A new button gets no click,
so a render waits for a press, for at most 3 seconds (`dom.watchPress`). The layers behind the top
one, such as the page behind a dialog, are `inert`. The file inputs are outside the page.

**Forms.** Only the changed fields go out, also in a move and the notes, so 2 users can edit 1
record. A number that is not clear, such as `1,234`, stops the form with a text. If an item has the
typed title, the user selects it or a new one. If a selected record goes away, the choice is empty
and says why. If another user deletes the record of a form, the form closes with a message.

**Books on a shelf.** A shelf can have `library_books`. Then the drawing of the shelf and the page
of the shelf show a link such as "12 books" to the library.

**Movie lookup.** If a key is set, the dialog for a new movie has a search. An admin selects a
result, or types the movie by hand. Without it, the dialog tells an admin where the key goes. The
pictures of the results come straight from TMDB, with no referrer. `tmdb.ts` has the logo and the
notice that the terms of TMDB require. They are in the lookup, in the settings, and on each page
with a linked item.

**Posters.** The view of a poster needs a login, and an image cannot send one. `utils.PosterUrls`
gets a signed address for 1 hour, and a new one after 45 minutes. `PosterSigner` has the timer,
because a dashboard can stay for days with no render. An item with no poster gets a colored tile.

**The card.** It shows the person of the user. An admin can select another person. Its parts are the
search, the started items, the items to watch, the goal of the year and the activity of the home.
Each can be off. Without the Media tab the card has no links.

**Camera scanner.** The page `/scan` is free for it. Its module is `tab-scan.ts`, and its button is
the first one in `listActions` of `tab-items.ts`.

**Same as the library.** `confirm-dialog.ts`, `i18n.ts`, `markdown.ts`, `card.py` and
`card_resource.py` are copies from Home Keeper Library. A fix in one of them goes to both
repositories.

## Trade-offs

- Each change reads the full state again. In return, each filter works on data that is here.
- Each render makes the full page. In return, a page is a function that a test can call.
- The texts of all languages are in both modules. In return, the page needs no second request.

## One-way doors

- The element names `home-keeper-media-tab` and `home-keeper-media-card`, and the file names
  `media-tab.js` and `media-card.js` below `/home_keeper_media_static`.
- The paths and the filter names of the tab. A user can bookmark them, and the library uses
  `/items;shelf=<id>`.
- The options of the card: `title`, `person`, `search`, `started`, `want`, `goal` and `household`.
