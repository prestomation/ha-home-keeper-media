---
title: Entities
summary: The sensors of the home, and the sensors and the to-do list of each person.
implements:
  - custom_components/home_keeper_media/entity.py
  - custom_components/home_keeper_media/sensor.py
  - custom_components/home_keeper_media/todo.py
related: [store-and-services, wishlist]
source_hash: 60f64a9561f7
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

| Entity | Unique id | State |
|---|---|---|
| `sensor` | `items` | The items with 1 copy or more |
| `sensor` | `loans_out` | The open loans of own copies |
| `sensor` | `loans_overdue` | The open loans past their due date |
| `sensor` | `<person>_finished_this_year` | The items that the person finished this year |
| `sensor` | `<person>_in_progress` | The items with the status `started` |
| `todo` | `<person>_up_next` | The items with the status `want` |

**Up next.** A done to-do item sets the status `done`. A new to-do item finds the item by its title,
or adds the item. A deleted to-do item removes the status. An item that the person finished before
gets the status `done` again, with the date and the count from before.

Each user can call the `todo` services on each list. So `todo.py` takes a change only from the
person or from an admin. A call with no user is an automation, and it can change each list.

## Trade-offs

- A user who is not an admin can add an item to the library with their own to-do list. The to-do
  list would be of no use to them without it.
- A new text for a to-do item does nothing, because the title belongs to the item.
- The list of titles in `in_progress` ends after 10, because it is in each state change.

## One-way doors

- The unique ids, the attributes `goal`, `year` and `titles`, and the meaning of each state.
