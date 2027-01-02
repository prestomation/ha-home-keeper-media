---
title: Entities
summary: The sensors of the home, and the sensors and the to-do list of each person.
implements:
  - custom_components/home_keeper_media/entity.py
  - custom_components/home_keeper_media/sensor.py
  - custom_components/home_keeper_media/todo.py
  - custom_components/home_keeper_media/core/up_next.py
related: [store-and-services, wishlist]
source_hash: ebbc362a4783
---

# Entities

The entities show the library on a dashboard and in automations. The list for users is in
[INTEGRATING.md](../INTEGRATING.md#entities).

## Goals

- **G1. A new person needs no restart.** Each `person` of Home Assistant gets the entities while the
  integration runs.
- **G2. Home Assistant shows each entity to each user.** So the entities of a person are empty and
  unavailable if that person does not share their status.
- **G3. No write without a change.** An entity writes its state after a change of the document, at
  midnight, and when its person comes or goes.

## Non-goals

- An entity for each item. The services give the items.

## Design

`entity.MediaEntity` reads the document through the store. All entities are on 1 service device. The
unique id of an entity of a person has the id of the person, so a new name keeps the entity.

`entity.async_add_for_people` follows the `person` entities. The name of an entity has the name of
the person, and Home Assistant reads it only when the entity is added. So after a new name, it
removes the entities of that person and adds them again. A name that the user gave stays.

| Entity | Unique id | State |
|---|---|---|
| `sensor` | `items` | The items with 1 copy or more |
| `sensor` | `loans_out` | The open loans of own copies |
| `sensor` | `loans_overdue` | The open loans past their due date |
| `sensor` | `<person>_finished_this_year` | The items that the person finished this year |
| `sensor` | `<person>_in_progress` | The items with the status `started` |
| `todo` | `<person>_up_next` | The items with the status `want` |

**Up next.** A done to-do item sets the status `done`. A new to-do item finds the item by its title,
or adds the item. `wishlist.Titles` is the index for that search, and after a change it reads only
the changed items. A deleted to-do item removes the status `want`, and the rating, the dates and the
private notes stay. An item that the person finished before gets the status `done` again. 1 call can
delete many to-do items, and they are 1 change of the document.

Each user can call the `todo` services on each list. `up_next.may_change` has the rule for the 3
callers:

| Caller | Can change |
|---|---|
| The service call of a user | Their own list, and an admin each list |
| The service call of an automation, with no user | Each list |
| Not known, because there is no service call, such as Assist | Each list |

**Assist.** Its sentences for to-do lists call the entity directly, and give no user. So `todo.py`
keeps the context only for the service call that runs now, and in the task of that call. 2 calls can
run at the same time, and a read or a failed call leaves its context on the entity. Assist thus
never gets the user of another call, and its events have no user.

## Trade-offs

- A user who is not an admin can add an item to the library with their own to-do list. The to-do
  list would be of no use to them without it.
- An item that goes on "Up next" again leaves the count of the year, because its status is then not
  `done`. The document has only the last finish date.
- After a new name of a person, their entities are unavailable for a moment.
- A new text for a to-do item does nothing, because the title belongs to the item.
- The list of titles in `in_progress` ends after 10, because it is in each state change.

## One-way doors

- The unique ids, the attributes `goal`, `year` and `titles`, and the meaning of each state.
