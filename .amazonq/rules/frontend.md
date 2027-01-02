---
title: Frontend rules
summary: Rules for the Media tab and the card, such as addresses, escaping, questions before a delete, texts, layout and screenshots.
---

# Frontend rules

[tab-and-card](../../docs/design/tab-and-card.md) says how the tab and the card work.

## Addresses

- **The address is the page.** Only the setter of `route` changes the page.
- **Navigate only with `host.navigate(path, {replace})`.** The panel of Home Keeper owns the
  history. A new page pushes. A filter, and the way back after a delete, replace.
- The panel gives the tab only the path. Put a parameter in the path as `;name=value`. Never use
  `?` or `#`.
- **Keep old addresses working.** A user can bookmark each one. An unknown path shows the list.
- A dialog has no address.

## Markup

- **Escape each value with `escapeHTML`** before it goes into HTML: a title, a name, an id and an
  error. `tx()` and `txn()` escape a text with its values. `escape-dom.test.js` opens each page and
  dialog with markup in each field.
- Notes go through `ha-markdown`, which removes unsafe HTML.
- Each control has a `data-k` that does not change, so a render keeps the focus. A text area that
  the user can leave half done also has `data-keep`.
- Show a control only to a user who can use it. The backend still checks each command.

## Questions before data loss

- **Each delete, remove, unlink, clear and import goes through `_confirm` in `tab.ts`.** Never start
  it from a click. Build no second dialog for it.
- The text goes in `confirm-specs.ts`. It names the item, gives the real counts and ends with "You
  cannot undo this." The button has the name of the action.
- Ask nothing before an action that the user can reverse.
- An exception in `destructive-scan-parity.test.js` needs a reason.

## Texts

- Each text is a key in all files of `src/locales/`. Use the same words as `translations/`.
- A count has each plural form of `Intl.PluralRules` for its language.
- `i18n-parity.test.js` finds a missing key, an unused key and English text. Put a word that is the
  same in a language in its list.

## Layout

- **Only CSS selects the layout.** The phone layout starts below 700 px.
- A style reads a `--hkm-` name, and each of those reads a variable of the Home Assistant theme.
- Something that a color shows is also in text.
- Use an element of Home Assistant only if the page of the panel has it.

## The bundles

- `frontend/dist/` is not in git. `ci/build-frontend.sh` builds it, and `ci/ha.sh` and
  `ci/build-zip.sh` call that script.
- Deliver the card by 1 path only (`card.py`).
- An unload keeps the card. Only the removal of the integration deletes it.

## Rules in 2 languages

- A list or a limit that is in Python and in TypeScript goes in
  `tests/unit/test_frontend_registry.py`.

## The camera scanner

- Its page is `/scan` in `VIEW_QUERY` of `utils.ts`, its module is `tab-scan.ts`, and its button is
  the first one in `listActions`. Its commands go in `api.ts`, and its deletes through `_confirm`.

## Tests and pictures

- **A change that a user sees gets a screenshot at desktop and at phone width.** Read each picture
  before you commit it. Put its name in `docs/image-manifest.json`.
- A new page or dialog gets a browser test with the tag `@responsive`, and a line in
  `outline-audit.spec.ts`.
- A new feature goes in the walkthrough (`tests/e2e/walkthrough.capture.ts`).
- In a PR body, link a picture by commit id, so it stays right after the next change.
