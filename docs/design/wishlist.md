---
title: Wishlist and to-do lists
summary: How the things to buy come on the to-do list of a person, and how a bought or a deleted to-do item comes back.
implements:
  - custom_components/home_keeper_media/core/wishlist.py
  - custom_components/home_keeper_media/wishlist_sync.py
related: [store-and-services, entities]
source_hash: 7a12fc5543f8
---

# Wishlist and to-do lists

An item on the wishlist can have the mark `buy`. If the person has a to-do list in their settings,
such as a shopping list, the item is on that list too.

## Goals

- **G1. 1 thing to buy, 1 to-do item.** This also holds when the list changes the text or gives no
  id.
- **G2. The list belongs to the user.** Only to-do items that this integration linked are changed.
- **G3. A list that is away loses nothing.** The work waits until the list answers.

## Non-goals

- A new copy when the to-do item is done. The user adds it with the format and the shelf.
- A list of our own for the things to buy.

## Design

`wishlist.plan` compares the wishlist with the to-do lists and gives the next steps.
`wishlist_sync.py` does them with the `todo` services. A pass runs after a change of the document
and after a change of a list in use. It also runs every 10 minutes, because some lists change no
state.

`local.todo` has the link of each item: the list, the id of the to-do item and the mark `bought`.
The service that adds a to-do item gives no id, so the next pass finds the to-do item by its text.

| What happens | Result |
|---|---|
| `buy` is on and the list has the text already | The link uses that to-do item |
| `buy` is on and the text is not there | A new to-do item |
| The to-do item is done | The wishlist entry shows `bought` |
| The user deletes the to-do item | `buy` is off, and the item stays on the wishlist |
| The item leaves the wishlist, or `buy` is off | An open to-do item goes away |
| The person selects another list | The to-do item moves |

When an item leaves the wishlist while its list is away, the link stays in the document under the id
of the to-do item. The pass after the list is back removes the to-do item.

Our own list "Up next" cannot be the list of the wishlist, because each change would come back.

## Trade-offs

- **A to-do item can stay** if the item leaves the wishlist in the second before its id is known.
- **The text is from the day it was added.** A new title of the item leaves the to-do item as it is.

## One-way doors

- `local.todo` in the document, and the setting `wishlist_todo` of a person.
