---
title: Scan of covers and spines
summary: The queue of the scans, who reads them, the stored photos, and how a reading becomes an item or a change of an item.
implements:
  - custom_components/home_keeper_media/core/scan.py
  - custom_components/home_keeper_media/scans.py
  - custom_components/home_keeper_media/scan_calls.py
  - custom_components/home_keeper_media/scan_form.py
  - custom_components/home_keeper_media/scan_rows.py
  - custom_components/home_keeper_media/media_source.py
  - custom_components/home_keeper_media/scan_kit/__init__.py
  - custom_components/home_keeper_media/scan_kit/ai.py
  - custom_components/home_keeper_media/scan_kit/checked_store.py
  - custom_components/home_keeper_media/scan_kit/extract.py
  - custom_components/home_keeper_media/scan_kit/files.py
  - custom_components/home_keeper_media/scan_kit/jpeg.py
  - custom_components/home_keeper_media/scan_kit/photos.py
  - custom_components/home_keeper_media/scan_kit/proposal.py
  - custom_components/home_keeper_media/scan_kit/queue.py
  - custom_components/home_keeper_media/scan_kit/readers.py
  - custom_components/home_keeper_media/scan_kit/runner.py
  - custom_components/home_keeper_media/scan_kit/store.py
  - custom_components/home_keeper_media/scan_kit/view.py
related: [movie-lookup, store-and-services, core]
source_hash: adfdd09c5b0f
---

# Scan of covers and spines

A user takes a photo of a cover or a spine. An AI of Home Assistant or the phone reads it, and the
user confirms the result. The screens for this come with the tab. The services are there now.

## Goals

- **G1. The user confirms each item.** A reading only fills a form.
- **G2. The user knows who reads.** A scan goes only to the AI that the screen named. With the
  setting "On this phone", nothing goes to an AI.
- **G3. No scan is lost.** An AI that is slow or fails, a locked phone and a restart all leave the
  photo and the text of the phone.
- **G4. 1 request at a time, and never the same one again by itself.** An AI can cost money.
- **G5. A new reading never changes what belongs to the user.** The shelf, the copies, the loans,
  the statuses and the notes stay.

## Non-goals

- Changes to `scan_kit/` in this repository. It is a copy of
  [Home Keeper Scanner](https://github.com/prestomation/ha-home-keeper-scanner), which has the rules
  of the queue, of the readers and of the request.
- A time limit for the AI. The user can stop a request.

## Design

**The copy.** `scanner.lock.json` has the version and the hash of each file in `scan_kit/`. A unit
test compares them. `tools/kit.py update` in the repository of the scanner takes a new release in.
`poster_view.ScanPhotoView` is around the view of the kit. It refuses a photo from a user that Home
Assistant made for a program.

**Queue.** `scans.Scans` has the `Runner` of the kit. The queue is in the document, in
`local.scan.queue`, and the settings are in `local.scan.settings`. To confirm a scan is thus 1 save
for the item and the queue. `scan_rows.py` has the pure rules between the 2. A change of only the
queue sends `SIGNAL_SCANS` and not `SIGNAL_CHANGED`, so the entities and the links do no work for
it. An export has no scans.

**Steps of a scan.** The client makes the id, so a second try after a bad connection is the same
scan. It uploads the photo first, and then calls `add_scan` with the file name and the text of the
phone. The runner sends the scans to the AI in order. `list_scans` shows the rows, and
`confirm_scan` adds the item with its copy and photos.

**The reader.** `readers.choose` of the kit gives the reader: the AI that the admin picked, the
preferred AI of Home Assistant, or the phone. It looks at the state at that moment, so a change
needs no reload. With "On this phone", the runner sends nothing: it asks `Scans._may_send`. A call
has `reader_id`, the reader that the user saw. If the reader is another one now, the call fails with
`scan_reader_changed` and sends nothing.

**The request.** `ai.async_read` asks for fixed fields (`scan_form.SCAN_FORM`) and gives the AI no
tools. The text on a cover goes in as data. `lookup.recognized` checks each value of the answer. An
AI that takes pictures gets them through `media_source.py`, which shows only the pictures of the
open request. Another AI gets the text of the phone.

**Photos.** The files are in `.storage/home_keeper_media_photos/`, with 32 hexadecimal digits as the
name. The HTTP view of the kit makes each picture small again and removes its metadata. A photo
stays as long as an item or a scan names it. Each day, a sweep deletes the files that nothing names,
and the scans that nobody confirmed for 30 days.

**Items.** An item has `photos`, each with its side and the text on it, and `read`: who read it,
when, how sure, and the fields that the user typed (`by_hand`). `transitions.update_item` marks
those.

**The event.** `scan_rows.keep` puts the queue in the document. If a scan waited for the AI in the
old document and does not wait now, the change has the event `scan_reading_finished`. A scan that
the user confirmed first has it too, when the AI ends with no answer.

**Read again.** `read_again` makes 1 scan for each item, with the stored photos. If the item has an
open scan, the photos that the user took for it stay. Its row has the
differences, and a field in `by_hand` is not selected. `confirm_scan` changes only the named
fields. An item that the user confirms while the AI still reads gets the answer as such a proposal.
The save of the confirm can wait for another one. So `scan_rows.confirm_and_keep` uses the scan as
it was at the tap, and an answer that came later is still a proposal.

**A scan and a title search.** An item can have both. A value of a scan that the user confirmed
belongs to the user, as a typed one does. So the [movie lookup](movie-lookup.md) fills only the
empty fields of the item, and its renewal changes no such value. A proposal can replace a value
that the lookup filled. The photos of the scan and the poster are in 2 folders, and each folder has
its own clean-up.

**Old screens.** Each row has `seen`, a mark of its values and of the values of the item. The id
of a choice names its reading. `confirm_scan` fails with `scan_changed` if 1 of them is old.

**A stop in the middle.** Each action runs to its end when its caller is cancelled, so the queue in
memory is the same as the queue on the disk. An unload waits for the action that runs.

## Trade-offs

- **The queue in the document.** Each step writes the full file. In return, an item and its scan can
  never disagree.
- **Only an admin scans.** A scan adds items, and it can send a photo to an AI outside the home.
- **The format and the edition are not read again.** They belong to a copy, and the item does not
  know which copy is on the photo.
- **An item keeps its photos.** They use disk space. In return, a better AI can read them later. An
  admin can delete them all.

## One-way doors

- `local.scan`, the fields `photos` and `read` of an item, and `scan_auto` of a person.
- The folder of the photos, and the address `/api/home_keeper_media/scan_photos/<name>.jpg`.
- The services of the scans, their replies, and the events `scan_photos_removed` and
  `scan_reading_finished`.
