---
title: Store and services
summary: The 1 document in the storage, the services with their websocket twins, who can call them, and what each reply shows.
implements:
  - custom_components/home_keeper_media/store.py
  - custom_components/home_keeper_media/runtime.py
  - custom_components/home_keeper_media/people.py
  - custom_components/home_keeper_media/services.py
  - custom_components/home_keeper_media/websocket_api.py
  - custom_components/home_keeper_media/texts.py
  - custom_components/home_keeper_media/core/projections.py
related: [core, architecture, shared-places, cover-scan]
source_hash: 95dea0b31f5c
---

# Store and services

The store keeps the document and saves it. The services are the way in for the tab, for
automations and for other integrations. The tables of the services and the events for users are in
[SECURITY.md](../SECURITY.md) and [EVENTS.md](../EVENTS.md).

## Goals

- **G1. A change is complete or not there.** A refused call or a failed save leaves the document,
  the file and the events as they were.
- **G2. A file that cannot be read stays.** The setup shows an error with the reason.
- **G3. 1 gate for both paths.** A service and its websocket twin have the same fields, the same
  access and the same reply.
- **G4. A reply shows only what the caller can read.** The private notes of a person go only to that
  person.
- **G5. A list of some thousand items is quick.** A read goes through the copies and the loans 1
  time.

## Non-goals

- A store file for each section. 1 file is always complete.
- The rules of the data. They are in the [core](core.md).

## Design

**Store.** `store.py` has `MediaStore`. `async_apply` takes a step: a function that gets the
document and a `Context`, and gives a `Change` of the core. It does the steps 1 at a time. For each
one it saves the new document, keeps it, fires the events and sends `SIGNAL_CHANGED`. With the same
sections as before, it saves nothing. The entities, the links and the open tabs listen to the
signal. These steps are 1 task that goes on when the caller is cancelled. A step with `quiet` sends
no signal. Only the [queue of the scans](cover-scan.md) uses it.

Home Assistant logs a failed write, and `Store.async_save` then returns as usual. So the file is a
`CheckedStore` of the scanner kit, which sees the failure. The call then fails with `save_failed`.
It also fails while Home Assistant stops, because the file is then written later.

**Setup.** `document.load` checks the file. Damage or a newer version gives a setup error with a
translated reason. The first setup saves an empty document and then sets `has_document` in the data
of the config entry. If the file is missing after that, the setup stops with `document_missing`.
Home Assistant moves a file away when it is not JSON, so that case ends here too. A JSON file that
is no storage file gives `document_damaged`.

**Unload and removal.** The unload closes the store: it waits for the change that runs, and a later
one fails with `not_loaded`. The removal of the config entry deletes the file, the posters and the
loan tasks. A file that cannot be read gets the end `.kept.<time>` in its name, and the log has its
path. The loan tasks then stay for a later restore.

**Services.** `api_surface.SERVICES` is the table. `services.py` has the fields and the handler for
each name, and `websocket_api.py` makes the twin from the same row. `services.async_run` does each
call of both: it checks the access, runs the handler and makes a translated error of a `MediaError`
or of a `QueueError` of the scanner.
The services are there from the start of Home Assistant. Without a loaded entry they fail with
`not_loaded`.

**Input.** The schemas check the type of a field, and the core checks its value. So an automation
can send a number as text, and each wrong value gives a translated error with the name of the field.

**Caller.** `people.py` finds the person of the user. A call with no user comes from an automation,
and Home Assistant trusts it. A call for a person without `person_id` is for the person of the
caller. An admin can clear the status and change the settings of a person who is gone.

**Replies.** `projections.View` has the document, the viewer and the date. Each reply goes through
it, also the reply of a change. The reply of `lookup` has only public data of the source. The view
makes an index of the copies and the loans 1 time. The list runs in the executor.

**Websocket.** `get_state` gives the whole view in 1 reply. `subscribe` sends only the word
`changed`, so an event never has data that the user must not read. It also sends the word at
midnight, because the days to a due date then change, and when the Media tab comes or goes. An admin
also gets `scans_changed`. `get_state` has the kinds, the statuses, and the limits of the texts and
the numbers too, so a client needs no copy of them. Its `tab` says if a link to the Media tab works.

**Import.** The plan of an import runs in the executor, and other changes wait for it. `dry_run`
gives the same counts and problems, and changes nothing. The list `problems` in the reply also names
each setting that stays as it is: a to-do list that is not there, and the status of a person who
does not share it.

## Trade-offs

- **Each change writes the full file.** For 5000 items this is about 4 MB, and the work is outside
  the event loop. In return, the file is never half new.
- **The call waits for the disk.** In return, the caller knows that the change is safe.
- **An admin does not see the private notes of another person**, also not in an export. The reply of
  the export says how many notes it lacks.

## One-way doors

- The storage key `home_keeper_media`, its version 1, and the removal of the file with the entry.
- `has_document` in the data of the config entry, and the name of a file that is kept.
- The names, the fields and the replies of the services and of the websocket commands.
- The list of the services that a user who is not an admin can call.
