---
title: Security model
summary: What an admin and a user who is not an admin can do with Home Keeper Media, and what each reply hides.
---

# Security model

An admin takes care of the library, from the rooms to the loans and the wishlist. Each signed-in
user keeps the status of their own person. The tables below say what that user can read.

## Who calls

The person of a caller is the `person` of Home Assistant with that user. A user with no person can
read the library. A call that is for a person then needs `person_id`, or it fails with `no_person`.

A call with no user comes from an automation. Home Assistant trusts it, and so does this
integration.

## Services

A user without the access gets `Unauthorized`.

| Service | Access | Why |
|---|---|---|
| `add_room`, `update_room`, `delete_room` | Admin | They change the home for all users. |
| `add_bookcase`, `update_bookcase`, `delete_bookcase` | Admin | They change the home for all users. |
| `add_shelf`, `update_shelf`, `delete_shelf` | Admin | They change the home for all users. |
| `add_item`, `update_item`, `delete_item` | Admin | They change the library for all users. |
| `add_copy`, `update_copy`, `move_copy`, `delete_copy` | Admin | They change the library for all users. |
| `lend_copy`, `borrow_item`, `return_loan`, `update_loan`, `delete_loan` | Admin | They write a task in Home Keeper, and have the name of a person outside the home. |
| `add_to_wishlist`, `remove_from_wishlist` | Admin | They can write to the to-do list of a person. |
| `lookup`, `refresh_item` | Admin | They use the token of the home, and send a title or a link to TMDB. |
| `unlink_item`, `remove_poster` | Admin | They change the library for all users. |
| `add_scan`, `add_scan_photo`, `update_scan`, `read_scan`, `stop_scan`, `confirm_scan`, `delete_scan`, `read_again`, `list_scans` | Admin | They change the library, and they can send a photo to an AI. |
| `set_scan_settings`, `delete_scan_photos` | Admin | They select the AI, and they change all items. |
| `export_data`, `import_data` | Admin | They read or write the full library. |
| `set_status`, `clear_status` | Open, for the own person | An admin can name each person. |
| `set_person_settings` | Open, for the own person | Only an admin can set `wishlist_todo`, because titles go to that list. |
| `list_items`, `get_item`, `list_places`, `list_loans`, `list_people` | Open | The reply hides the fields below. |

## Websocket commands

| Command | Access |
|---|---|
| `home_keeper_media/<service>` | The same as the service with that name |
| `home_keeper_media/get_state` | Open. The reply hides the fields below. |
| `home_keeper_media/subscribe` | Open. It sends only the word `changed`, and to an admin also `scans_changed`. |
| `home_keeper_media/list_todo_entities` | Admin, because it shows the to-do lists of the home. |
| `home_keeper_media/get_scan_settings` | Admin, because it shows the AI entities of the home. |

## HTTP address

Each method needs a login. A user without the access gets the status 401 for a poster and 403 for a
scan photo.

| Method | Path | Access |
|---|---|---|
| `GET` | `/api/home_keeper_media/posters/{name}` | Open. A poster is for all users, as the item is. |
| `POST` | `/api/home_keeper_media/posters/{name}` | Admin. `name` is the id of the item that gets the picture. |
| `GET` | `/api/home_keeper_media/scan_photos/{file}` | Open for the photo of an item. Only an admin gets the photo of an open scan. |
| `POST` | `/api/home_keeper_media/scan_photos/{file}` | Admin. `file` is the id of the photo with `.jpg`. |

- The name of a picture is random, and no other file can be read through these addresses.
- An own poster has at most 10 MB.
- The integration makes an own poster and a scan photo new. This removes the place and the camera
  data.
- A removal of the integration deletes the posters and the photos. If the stored data cannot be
  read, the photos and the own posters stay under another name. The log has their path.
- A scan photo is not in the export, in an event or in the diagnostics file.

## What goes to an AI

- Each scan goes to the preferred AI of Home Assistant for data tasks, if there is one.
- The admin-only settings have the name of another AI, if an admin selected one.
- With the setting "On this phone", nothing goes to an AI.
- The AI gets the photos of the scan, or only the text on them if it takes no pictures. It gets no
  other data of the library.
- It gets no tools and no access to Home Assistant. The text on a cover is data for it.
- Its answer fills a form, and an admin confirms each item.

## The token of TMDB

- The token comes in only through the configuration of the integration, as a password field. No form
  shows it again.
- It is in the data of the config entry, in the storage of Home Assistant. As each such token, it
  is in a backup, and a person with access to the files can read it.
- It is in no log, event, reply, diagnostics file, address or error text.
- TMDB gets the titles that an admin searches, the ids of the linked records, and the language. It
  gets no data about the people, the shelves or the loans.
- The list of search results shows small pictures from `image.tmdb.org`. The browser of the admin
  reads them, so TMDB sees the address of that browser. All stored posters come from Home Assistant.

## What a reply hides

| Record | Hidden from a user who is not an admin |
|---|---|
| Copy | `price`, `value`, `acquired_from` |
| Loan | `party` |
| Photo of an item | The text on it, which an admin does not get either |
| Reading of an item | The name of the AI |
| Settings of another person | `wishlist_todo`. Also `yearly_goal` and `scan_auto`, if that person does not share their status |
| Status of another person | All of it, if that person does not share their status |

**`private_notes` go only to their person.** An admin does not get them either, also not in an
export. The notes of an item and of a copy are for all users.

An admin can also call `clear_status` and `set_person_settings` for a person who is not in Home
Assistant now.

An import does not start to share the status of a person who is here. Only that person or an admin
can do this, with `set_person_settings`.

## Entities

Home Assistant shows each entity to each user, and each user can call the `todo` services. So:

- A service call of a user changes the list "Up next" only for their own person, or if the user is
  an admin. Another user gets the error `todo_not_allowed`. An automation can change each list.
- Assist, by voice and by chat, can change the list "Up next" of each person, because Home Assistant
  gives no user with such a change. So a person who speaks to Assist can change the list of another
  person. A new title on a list adds an item to the library.
- From a to-do list, Assist gets only the titles, their ids and if they are done. A list has no
  rating and no note. Assist reads and changes only the lists that are exposed to it. Home Assistant
  exposes a new to-do list by default, and you can turn that off in the settings of the entity.
- If a person does not share their status, the 3 entities of that person are unavailable and have
  no data.
- A user can add a title to their own list "Up next". If the library has no item with that title,
  this adds the item.

## Events

The events have only ids, the kind of an item, the state of a scan and the names of the changed
fields. Home Assistant lets only an admin subscribe to them over the websocket API.

Home Assistant itself fires the event `call_service` for each service call, with all data of the
call. An admin who listens to that event can read the private notes that a person sends with
`home_keeper_media.set_status`. The websocket command `home_keeper_media/set_status` causes no such
event, and the tab uses that command.

## Other programs

- The loan tasks in Home Keeper have the title of the item and the name of the other person. Each
  user who can see the tasks of Home Keeper can read them.
- A user who can complete such a task in Home Keeper ends the loan. A new due date of the task is
  the new due date of the loan.
- Home Keeper Library gets the number of items on each shelf, and no title.
- The diagnostics file has numbers only.
