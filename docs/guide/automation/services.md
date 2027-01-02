# Services and events

Automations, scripts and other integrations use the entities, the services and the events of
Home Keeper Media.

## Entities

| Entity | State | Attributes |
|---|---|---|
| **Items** | The items with 1 copy or more | |
| **Loans out** | The open loans of your copies | |
| **Loans overdue** | The open loans after their due date | |
| *Person* **finished this year** | The items that the person finished this year | `goal`, `year` |
| *Person* **in progress** | The number of items that the person started | `titles`, at most 10 |
| *Person* **up next** | A to-do list of the wanted items | |

Each user can see each entity. The 3 entities of a person are unavailable when that person does
not share their status.

## Services

| Group | Services | Who can call them |
|---|---|---|
| Places | `add_room`, `add_bookcase`, `add_shelf`, with `update` and `delete` | Admin |
| Items | `add_item`, `update_item`, `delete_item` | Admin |
| Copies | `add_copy`, `update_copy`, `move_copy`, `delete_copy` | Admin |
| Loans | `lend_copy`, `borrow_item`, `return_loan`, `update_loan`, `delete_loan` | Admin |
| Wishlist | `add_to_wishlist`, `remove_from_wishlist` | Admin |
| Title search | `lookup`, `refresh_item`, `unlink_item`, `remove_poster` | Admin |
| Files | `export_data`, `import_data` | Admin |
| People | `set_status`, `clear_status`, `set_person_settings` | Each user, for their own person |
| Reads | `list_items`, `get_item`, `list_places`, `list_loans`, `list_people` | Each user |

The name of each service starts with `home_keeper_media.`. An automation can call each
service. A reply hides the fields that the caller cannot read.
**Developer tools → Actions** shows the fields of each service.

The read services also serve AI agents, with details such as the title and the directors of a
movie. Do not use TMDB data to train a model.

Each service is in the
[API reference](https://prestomation.github.io/ha-home-keeper-media/developer/api).

## Events

Home Keeper Media fires an event after each saved change, such as
`home_keeper_media_loan_started`. An event has IDs only. Use `home_keeper_media.get_item` to
read the item.

Each event is in the [events reference](../../EVENTS.md).

## Automation examples

Send a message when a person finishes an item:

```yaml
triggers:
  - trigger: event
    event_type: home_keeper_media_status_changed
conditions:
  - "{{ 'finished' in trigger.event.data.changed }}"
actions:
  - action: home_keeper_media.get_item
    data:
      item_id: "{{ trigger.event.data.item_id }}"
    response_variable: reply
  - action: notify.notify
    data:
      message: "Finished: {{ reply.item.title }}"
```

Send a message when a loan gets overdue. Replace the entity ID with the ID of your sensor:

```yaml
triggers:
  - trigger: numeric_state
    entity_id: sensor.home_keeper_media_loans_overdue
    above: 0
actions:
  - action: notify.notify
    data:
      message: "A media loan is overdue."
```
