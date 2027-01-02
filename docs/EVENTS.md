---
title: Events reference
summary: Each event of Home Keeper Media on the bus of Home Assistant, when it fires, its data, and an example automation.
---

# Events reference

Home Keeper Media fires an event after each change is saved. The event is the same for a change from
a service, from a to-do list or from a task in Home Keeper. A call that changes nothing fires no
event.

An event has ids only. Use `home_keeper_media.get_item` to read the item.

## Events

| Event | Fires when | Data |
|---|---|---|
| `home_keeper_media_room_added` | A room is new. | `id` |
| `home_keeper_media_room_updated` | A room changes. | `id`, `changed` |
| `home_keeper_media_room_removed` | A room is gone. | `id` |
| `home_keeper_media_bookcase_added` | A bookcase is new. | `id` |
| `home_keeper_media_bookcase_updated` | A bookcase changes or is in another room. | `id`, `changed` |
| `home_keeper_media_bookcase_removed` | A bookcase is gone. | `id` |
| `home_keeper_media_shelf_added` | A shelf is new. | `id` |
| `home_keeper_media_shelf_updated` | A shelf changes or is in another bookcase. | `id`, `changed` |
| `home_keeper_media_shelf_removed` | A shelf is gone. | `id` |
| `home_keeper_media_places_owner_changed` | Home Keeper Library starts or stops to own the rooms and shelves. | `shared` |
| `home_keeper_media_item_added` | An item is new. | `id`, `kind` |
| `home_keeper_media_item_updated` | An item changes. | `id`, `kind`, `changed` |
| `home_keeper_media_item_removed` | An item is deleted with its copies, loans and statuses. | `id`, `kind` |
| `home_keeper_media_copy_added` | A copy is new. | `id`, `item_id` |
| `home_keeper_media_copy_moved` | A copy moves to another shelf, or to no shelf. | `id`, `item_id` |
| `home_keeper_media_copy_updated` | Another field of a copy changes. | `id`, `item_id`, `changed` |
| `home_keeper_media_copy_removed` | A copy is deleted. | `id`, `item_id` |
| `home_keeper_media_loan_started` | A copy is lent, or an item is borrowed. | `id`, `item_id`, `copy_id`, `direction` |
| `home_keeper_media_loan_updated` | A loan changes. | `id`, `item_id`, `copy_id`, `direction`, `changed` |
| `home_keeper_media_loan_returned` | A loan is returned. | `id`, `item_id`, `copy_id`, `direction` |
| `home_keeper_media_loan_removed` | A loan is deleted. | `id`, `item_id`, `copy_id`, `direction` |
| `home_keeper_media_status_changed` | The status, the rating or another field of a person changes. | `item_id`, `person_id`, `changed` |
| `home_keeper_media_wishlist_added` | An item goes on the wishlist of a person. | `item_id`, `person_id` |
| `home_keeper_media_wishlist_updated` | The mark `buy` changes. | `item_id`, `person_id`, `changed` |
| `home_keeper_media_wishlist_removed` | An item leaves the wishlist. | `item_id`, `person_id` |
| `home_keeper_media_person_settings_updated` | The settings of a person change. | `person_id`, `changed` |
| `home_keeper_media_lookup_data_removed` | The content of TMDB goes, because the token is gone or the content is too old. | `items` |
| `home_keeper_media_scan_photos_removed` | An admin deletes the scan photos of all items. | `items` |
| `home_keeper_media_scan_reading_finished` | The AI has no more work for a scan, with an answer or with an error. Also if the user stops the request or gives the title first. | `id`, `item_id`, `state` |
| `home_keeper_media_data_imported` | An import is saved. | `created`, `updated`, `problems` |

- `changed` is the list of the changed fields. `poster` is in it if the item shows another picture.
- `items` is the number of items. This 1 event replaces an `item_updated` for each of them.
- `direction` is `out` for a lent copy and `in` for a borrowed item. A borrowed item has no copy, so
  `copy_id` is null.
- `shared` is true while Home Keeper Library owns the places.
- `items` is the number of items that had photos.
- `state` is `ready` or `failed`. `item_id` is the item of the scan, or null if the user did not
  confirm a new scan yet.
- `created` and `updated` have the number of records for each section, such as `{"items": 12}`.
  `problems` is the number of problems. An import fires this 1 event and no event for each record.

## Example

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
