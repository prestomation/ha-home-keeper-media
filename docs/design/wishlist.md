---
title: Wishlist and to-do lists
summary: How the things to buy come on the to-do list of a person, and how a bought or a deleted to-do item comes back.
implements:
  - custom_components/home_keeper_media/core/wishlist.py
  - custom_components/home_keeper_media/wishlist_sync.py
related: [store-and-services, entities]
source_hash: 20d4a005955e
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
The service that adds a to-do item gives no id. So the list is read again at once, and the to-do
item is found by its text.

| What happens | Result |
|---|---|
| `buy` is on and the list has the text already | The link uses that to-do item |
| `buy` is on and the text is not there | A new to-do item |
| The linked to-do item is done | The wishlist entry shows `bought` |
| The user deletes the to-do item | `buy` is off after 10 to 20 minutes, and the item stays |
| The item leaves the wishlist, or `buy` is off | An open to-do item goes away |
| The person selects another list | The to-do item moves |
| The list gets another entity id | The setting and the links get it too |

**Remove.** The change that takes an item off the wishlist also writes the list and the id of the
to-do item to `local.todo_remove`. The change to another list does the same. So a stop of Home
Assistant loses nothing, and the pass after the list is back removes the to-do item.

**An item leaves before its to-do item comes.** The list can still be slow then, and the id is not
known. So the row in `local.todo_remove` has the `text` in place of the id. The pass removes the
first open to-do item with that text that no link has, and a link gets its to-do item first. The row
goes away after 10 minutes without a to-do item. If a thing with the same text is wanted in that
time, it takes the row back, and nothing is added. There is no row if the call was not made.

**A deleted to-do item.** Some lists are empty for a moment after the start. So `buy` goes off only
when the to-do item is missing in 2 reads with 10 minutes or more between them. The row in
`local.todo_remove` waits in the same way before it goes away. A list with the
state `unavailable` or `unknown` is not read.

**A slow list.** A call ends after 60 seconds, and a reload stops it. The to-do item can still come
after that. So the link with `is_late` is in the document before the call, and the answer of the
list takes the mark away. These are 2 writes. The second one is for a list that changes the text,
because only the answer says that the to-do item is there. The next try is 10 minutes later, and
only if the to-do item is not there. Each try has its own 10 minutes. The passes run 1 at a time, so
a request during a call adds no second to-do item. With 2 items of the same title, a new to-do item
goes to the link that surely has one before it goes to a late link.

**A new title.** The item can get another title before its to-do item has an id. So the link has the
`text` of the day of the add until the id is known, and each next try uses that text again. A link
of version 0.1.0b4 or earlier has no `text`, and the title of now is used.

**A list that is gone.** 2 minutes after the first miss, 1 repair issue names the lists that should
have a to-do item and are not there. A list counts only for a thing that is not bought yet, and only
if its person is in Home Assistant. The issue goes away with the next pass that finds the lists.

A new link uses only an open to-do item, because a done one is from an earlier purchase. A step that
fails leaves the other steps as they are, and the next pass comes 60 seconds later, with 1 warning
in the log until all steps work. That pass tries a removal again. It does not add again before the
10 minutes of a slow list are over, because the to-do item of a call with an error can still come. A
new entity id of a list that the disk refuses is saved in that pass too.

Our own list "Up next" cannot be the list of the wishlist, because each change would come back. A
list of Home Keeper Library cannot be it either, because each new to-do item there is a book.

## Trade-offs

- **Some lists show a new to-do item only after some minutes**, and its id is not known before. If
  the user completes it in that time, the wishlist does not show `bought`. If the item leaves the
  wishlist and the to-do item comes after more than 10 minutes, it stays.
- **2 to-do items with the same text look the same** until the id is known. If the user writes one
  while ours is on its way, or while the list loads, that one can go away in place of ours.
- **A stop just before the call that adds a to-do item** looks the same as a stop during it. So the
  to-do item comes 10 minutes later.
- **A list that is empty for more than 10 minutes** looks the same as a list whose to-do items the
  user deleted. So the links go away, and the to-do items stay if they come back.
- **The time of a missing to-do item is only in memory.** A restart starts it again.
- **The row in `local.todo_remove` stays** if its list never comes back. It is small, and the pass
  does not read a list that is gone.
- **The text is from the day it was added.** A new title of the item leaves the to-do item as it is.

## One-way doors

- `local.todo` and `local.todo_remove` in the document, and the setting `wishlist_todo` of a person.
- `text` in a row of `local.todo`, only while `uid` is empty. Versions from 0.1.0b2 read such a row.
- `text` in a row of `local.todo_remove`, only while `uid` is empty. Its key is the list and `?`
  with a number. Versions 0.1.0b2 and 0.1.0b4 read such a row too, but they do not follow a new
  entity id of a list while it is there.
