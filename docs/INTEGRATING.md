---
title: Integrating with Home Keeper Media
summary: How automations, scripts, voice assistants and other integrations use the services, the events and the entities.
---

# Integrate with Home Keeper Media

Automations, scripts, voice assistants and other integrations use 3 stable surfaces:

- **Services** change and read the library.
- **Events** fire after each change ([EVENTS.md](EVENTS.md)).
- **Entities** show the current state.

The storage file and the websocket commands can change with each version. The tab uses them.
[SECURITY.md](SECURITY.md) says which user can call each service.

## Services

| Group | Services |
|---|---|
| Places | `add_room`, `update_room`, `delete_room`, and the same 3 for `bookcase` and `shelf` |
| Items | `add_item`, `update_item`, `delete_item` |
| Copies | `add_copy`, `update_copy`, `move_copy`, `delete_copy` |
| Loans | `lend_copy`, `borrow_item`, `return_loan`, `update_loan`, `delete_loan` |
| People | `set_status`, `clear_status`, `set_person_settings` |
| Wishlist | `add_to_wishlist`, `remove_from_wishlist` |
| Title search | `lookup`, `refresh_item`, `unlink_item`, `remove_poster` |
| Scans | `add_scan`, `add_scan_photo`, `update_scan`, `read_scan`, `stop_scan`, `confirm_scan`, `delete_scan`, `read_again`, `list_scans`, `set_scan_settings`, `delete_scan_photos` |
| Files | `export_data`, `import_data` |
| Reads | `list_items`, `get_item`, `list_places`, `list_loans`, `list_people` |

A service that changes a record gives the record back if the call asks for a response. A delete
gives `{"deleted": "<id>"}`. The first copy of an item takes it off the wishlist. With
`off_wishlist: true`, `add_copy` also does this for an item that had a copy. **Developer tools →
Actions** in Home Assistant shows each field.

### Add an item with its copy

`kind` is `movie` or `other`, and a call without it adds a movie. An item of the kind `other` needs
a label, such as "Vinyl". The barcode works for each kind.

```yaml
action: home_keeper_media.add_item
data:
  kind: other
  title: Night Songs
  creators: [The Lanterns]
  barcode: "4006381333931"
  other:
    label: Vinyl
  copy:
    shelf_id: 0a1b2c3d4e5f60718293a4b5c6d7e8f9
response_variable: added
```

`added.item.id` is the id of the item. If the shelf does not exist, the call adds nothing.

### Search for a movie

`lookup` searches TMDB for a title, and `add_item` takes the `ref` of a result. The item then gets
its details and its poster. Each value that the call gives wins.

```yaml
- action: home_keeper_media.lookup
  data:
    kind: movie
    query: glass harbor
  response_variable: found
- action: home_keeper_media.add_item
  data:
    ref: "{{ found.results[0].ref }}"
    copy:
      format: bluray
  response_variable: added
```

- The results have `ref`, `title`, `year`, `overview`, `poster` and `box_set`. Add a box set as 1
  item.
- `refresh_item` reads the details again. With `ref`, it links the item to another record.
- `unlink_item` removes the link and the details that came with it. A new `kind` in `update_item`
  does the same.
- The link is for a movie. For another kind, a call with a link fails with the key `lookup_kind`,
  and an import leaves the link out.
- An item has `ref`, `poster` and `poster_source`. `poster_source` is `tmdb`, `own` or null.
- `poster` is a path that needs a login. For an `<img>`, ask Home Assistant for a signed path.
- To give an item its own poster, send a JPEG, PNG or WebP file as the body of a `POST` to
  `/api/home_keeper_media/posters/<id of the item>`. `remove_poster` removes the poster that shows.

**The token.** The search needs the API read access token of your own TMDB account. Add it in
**Settings → Devices & services → Home Keeper Media → Reconfigure**. Without a token, the
library keeps the links, the titles, the years and your own values, but no details or posters from
TMDB.

**The terms of TMDB.** The [design doc](design/movie-lookup.md#terms-of-tmdb) has their source.

- Your use must not be commercial.
- An AI agent can read the details through the services. Do not train a model with
  them.
- A screen of your own that shows the details also needs the notice below.

*This product uses TMDB and the TMDB APIs but is not endorsed, certified, or otherwise approved by
TMDB.*

### Set a status

```yaml
action: home_keeper_media.set_status
data:
  item_id: "{{ added.item.id }}"
  person_id: person.alex
  status: done
  rating: 4
```

`status` is `want`, `started`, `done` or `dropped`. `person_id` is the entity or the id of a person.
Without it, the call is for the person of the user. `status: null` removes only the status, and
`clear_status` removes the rating, the dates and the notes too.

### End a loan or open it again

`return_loan` ends a loan today. `update_loan` with `returned` sets another day, and
`returned: null` opens the loan again. A copy can have only 1 open loan. The `format` of a loan must
be a format of the kind of the item.

Each date needs a year from 1000 to 2200.

### Find an item

```yaml
action: home_keeper_media.list_items
data:
  query: ferry
  owned: true
response_variable: found
```

Each item has its `copies` with the place, and `statuses` by person. A copy has `where`: `shelf`,
`loan`, `digital` or `none`. With `person_id` and no `status`, the reply has the items with a
status of that person that the caller can read. `made_by` of an item has the directors of a movie
or the creators. A loan has `overdue` and `days_left`, which is below 0 for an overdue loan.

### Scan a cover

An AI of Home Assistant reads the photo of a cover, or the caller gives the text. Each service here
is only for an admin.

1. Make an id of 32 random hexadecimal digits for the scan, and one for the photo.
2. Send the JPEG with `POST` to `/api/home_keeper_media/scan_photos/<photo id>.jpg?side=cover`.
   `side` is `cover`, `spine` or `back`. The reply has the name `file`.
3. Call `add_scan` with `scan_id`, `file`, `side` and `shelf_id`. `text` and `titles` are what the
   caller read on the cover.
4. Wait for the event `home_keeper_media_scan_reading_finished`, if an AI reads the scan. Then call
   `list_scans`. The `state` of a row is `waiting`, `reading`, `ready` or `failed`.
5. Call `confirm_scan`. This adds the item with its copy.

The same `add_scan` again changes nothing, also after `confirm_scan` or `delete_scan`. The reply
then has `scan: null`. A photo that an item of the library has already fails with
`scan_already_added`.

`list_scans` has the `reader` of the next scan. Give its `id` as `reader_id`, and the scan goes
only to that reader. `on_phone: true` sends nothing to an AI.

A row has `seen`, a mark of its values. Give it to `confirm_scan`, and the call fails if the values
changed after that, such as by the answer of an AI.

`read_again` reads the stored photos of up to 500 items again. Its rows have `differences`. Call
`confirm_scan` with the names of the `fields` to change. The fields `kind` and `label` always change
together, because only an item of the kind `other` has a label.

### Import and export

`export_data` gives a document, and `import_data` takes it. `dry_run: true` checks a document
and changes nothing. The reply has the number of new and changed records, and a list of
`problems`. An import never deletes a record. If a person who
is here does not share their status, this setting stays. A `wishlist_todo` that Home Assistant does
not have also stays out. `problems` names both with the level `warning`.

A row can use the id of a record that is already in the library, such as `item_id`. The first copy
of an item takes it off the wishlist, as with `add_copy`. To keep it there, put its `wishlist` in
the document.

An export has the links of the items, but not their details from TMDB. After an import, a home
with a token reads them again. The field `lookup_marks` of an item says which details the user
changed or emptied, so keep it as it is. `skipped` has the number of items without these
details, of own posters and of private notes that the document lacks. The backup of Home
Assistant has all of them.

### Errors

A wrong value gives a `ServiceValidationError` with a `translation_key` and a text in the language
of the user.

## Entities

| Entity | State | Attributes |
|---|---|---|
| `sensor` Items | The items with 1 copy or more | |
| `sensor` Loans out | The open loans of own copies | |
| `sensor` Loans overdue | The open loans past their due date | |
| `sensor` *person* finished this year | The items that the person finished this year | `goal`, `year` |
| `sensor` *person* in progress | The items that the person started | `titles`, at most 10 |
| `todo` *person* up next | The items that the person wants to see, hear or play | |

## Home Keeper

An open loan with a due date is a task in Home Keeper. Its source is
`{"home_keeper_media": {"loan_id": "<id>"}}`. If you complete the task, the loan is returned. A
new due date in Home Keeper goes to the loan too. The loan stays when you delete its task.

## Home Keeper Library

If Home Keeper Library is installed, it owns the rooms, bookcases and shelves. The place services of
this integration still work, and they change the places of the library. `list_places` has `status`:

- `own`: the places are of this integration.
- `shared`: the places are of the library. `library_books` of a shelf is the number of books on it.
  An older library does not give that number.
- `waiting`: the library does not run now, and the places cannot change until it is back.
