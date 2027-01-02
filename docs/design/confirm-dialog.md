---
title: Questions before data loss
summary: How the Media tab asks before it deletes, removes, replaces or imports, and the test that finds a command with no question.
implements:
  - custom_components/home_keeper_media/frontend/src/confirm-dialog.ts
  - custom_components/home_keeper_media/frontend/src/confirm-specs.ts
related: [tab-and-card, store-and-services]
source_hash: 88d489141dbe
---

# Questions before data loss

The tab asks before each action that loses data. The dialog looks and works as the one of Home
Keeper.

## Goals

- **G1. 1 door.** Each such command starts from the button of 1 dialog. A test finds a command that
  does not.
- **G2. A wrong key loses nothing.** Cancel has the focus. Escape and a tap outside cancel.
- **G3. The user knows what goes.** The dialog has the name of the item and the real counts.

## Non-goals

- Undo.
- A question before an action that the user can reverse, such as a return of a loan, a move or a
  change of the status.

## Design

`tab.ts` `_confirm(content, run)` shows `confirm-dialog.ts` and starts `run` only from its button.
`confirm-specs.ts` has the text of each question. It gives the title of the item, what goes with it,
and the name of the action on the button.

The question is there for an item, a copy, a loan, a room, a bookcase, a shelf, an entry of the
wishlist, a status, a poster, the link to TMDB and an import. Escape or a tap outside asks too if a
form has text that is not saved. A new picture asks only when it
replaces a picture of the user. A poster of the lookup can come back, so it needs no question.

If the page changes or the tab closes, the question closes too. A command that fails shows its
error, and the page stays.

`destructive-scan-parity.test.js` reads the source as text. It finds each command that deletes,
removes, clears, unlinks or imports, and fails if the command is outside `_confirm`. An exception
needs a written reason.

## Trade-offs

- The dialog is a copy of the one in Home Keeper, because the host of the tab gives none. In return,
  the tab works with each Home Keeper that has tabs.
- The test reads text, so it does not see a command name in a variable.
