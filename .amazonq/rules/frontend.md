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
- **A control that saves with no form is in an element with `data-of`**, the mark of its record
  (`markOf` in `flow.ts`). The save reads the mark, and never the page or the person of now.
- **Draw only through `_render`**, which waits for the end of a press (`gate.ts`). A render in a
  press takes the button away, and the browser sends no click.
- An input for a date gets its attributes from `dateInput`. Chrome sends a change for each digit, so
  a date with no form is saved after the user stops to type or leaves the field (`TypedChange`).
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
- **A name is a noun phrase of 1 to 3 words** that names the thing, such as "Completion action" and
  not "Reset or run when done". This applies to a field, a section, a switch, a column and a tab of
  the Media tab, the card and its editor. The help text says what it does.
- Only a button or a confirm dialog starts with a verb. A status is a state, such as "Started".
- The screen, the service, the guide and the CHANGELOG use the same name. Home Keeper Library has
  the same name for the same thing.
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

## Rules

- **A rule of the core stays in the core.** If a page needs a value, such as the days to a due date
  or a limit, `get_state` sends it. Do not calculate it again in TypeScript.
- A name that must be in both languages goes in `tests/unit/test_frontend_registry.py`.
- **A rule of a page goes in a module with no page**, such as `page.ts` or `forms.ts`. `tab.ts` and
  `card.ts` only connect these modules to the page.
- **What a late reply or a second click does goes in `flow.ts`**, and its model test gets the new
  step.
- Each such module is in `mutate` of `stryker.conf.json`. `tab.ts`, `card.ts` and the modules that
  make HTML are not, because each of their tests draws a full page and a run then takes hours. The
  DOM tests cover them.
- A text that `readNumber` cannot read never goes out as an empty field.

## The camera scanner

- Its page is `/scan` in `VIEW_QUERY` of `utils.ts`, its module is `tab-scan.ts`, and its button is
  the first one in `listActions`. Its commands go in `api.ts`, and its deletes through `_confirm`.

## Tests and pictures

- **Something with steps gets a model test** with the commands of `fast-check`, such as
  `live.model.test.js`. A rule for all values gets a property test. Break the code 1 time and see
  the test fail. Put `await` before each `fc.assert`, or its test does not see the error.
- **A change that a user sees gets a screenshot at desktop and at phone width.** Read each picture
  before you commit it. Put its name in `docs/image-manifest.json`.
- A new page or dialog gets a browser test with the tag `@responsive`, and a line in
  `outline-audit.spec.ts`.
- A new feature goes in the walkthrough (`tests/e2e/walkthrough.capture.ts`).
- In a PR body, link a picture by commit id, so it stays right after the next change.
