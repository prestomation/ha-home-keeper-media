---
title: Cover scan
summary: How a scan reads a cover or a spine, with or without an AI, and how Media and Library share it.
implements:
  - custom_components/home_keeper_media/scan_form.py
  - custom_components/home_keeper_media/scan_kit/__init__.py
  - custom_components/home_keeper_media/scan_kit/extract.py
  - custom_components/home_keeper_media/scan_kit/ai.py
  - custom_components/home_keeper_media/frontend/src/scan-kit/types.ts
  - custom_components/home_keeper_media/frontend/src/scan-kit/geometry.ts
  - custom_components/home_keeper_media/frontend/src/scan-kit/decode.ts
  - custom_components/home_keeper_media/frontend/src/scan-kit/title.ts
  - custom_components/home_keeper_media/frontend/src/scan-kit/frames.ts
  - custom_components/home_keeper_media/frontend/src/scan-kit/picture.ts
  - custom_components/home_keeper_media/frontend/src/scan-kit/ocr.ts
  - custom_components/home_keeper_media/frontend/src/scan-kit/ocr-messages.ts
  - custom_components/home_keeper_media/frontend/src/scan-kit/ocr-worker.ts
  - custom_components/home_keeper_media/frontend/src/scan-kit/ocr-client.ts
  - custom_components/home_keeper_media/frontend/src/scan-kit/start-ocr.ts
  - custom_components/home_keeper_media/frontend/src/scan-kit/camera.ts
  - custom_components/home_keeper_media/frontend/src/scan-kit/barcode.ts
  - custom_components/home_keeper_media/frontend/src/scan-kit/zxing-decoder.ts
  - custom_components/home_keeper_media/frontend/src/scan-kit/scan-kit-files.d.ts
related: [core]
source_hash: 000000000000
---

# Cover scan

A user points the phone at a cover or a spine. The scan reads the text and gives title
candidates. The user confirms 1, and only then the item goes on the shelf.

## Goals

- **G1. It works with no AI.** The browser reads the text, and pure rules find the title.
- **G2. Nothing goes to an AI without a tap.** It is off until an admin picks an AI entity.
- **G3. The text on a cover is data.** An instruction in it does nothing.
- **G4. 1 source of the code.** Media and Library use the same files.
- **G5. No file comes from another server.** Home Assistant serves the reader and its models.
- **G6. A release has only tested files.** A model with a different hash stops the build.

## Non-goals

- To add an item without the user. A reading is a suggestion.
- To read the back of a box with no AI. Its largest text is not the title. Use its barcode.
- A Japanese or Cyrillic cover with no AI. The tiny model does not have these letters.

## Design

**The 3 ways.** An AI entity that takes pictures reads the picture. An AI entity that takes only
text gets the text that the browser read. With no AI entity, the rules in `title.ts` give the
candidates. `ai.ways` tells what the AI entity can do.

**Read the text.** `ocr.ts` runs 2 small models: 1 finds the lines, 1 reads a line.
`geometry.ts` makes rotated boxes from the output of the first model. A spine can read up or
down, so the largest lines are read in both directions, and the better direction counts for all
lines. At most 12 lines are read. `ocr-worker.ts` runs this off the main thread.

**Find the title.** `title.ts` drops lines with only package words, codes and web addresses. It
joins lines that are near each other and have about the same size. The score is the height of
the text, how sure the reading is, and its area.

**Count a reading.** `frames.FrameGate` gives a text when 2 readings agree. The same item does
not count again until it was away for 4 seconds.

**Load.** `start-ocr.ts` is a dynamic import, so the files load only when the scan opens. They are
about 18 MB, or 9 MB with gzip. `rollup-plugin.mjs` takes them from `assets.json`, checks
the SHA-256 and puts a hash in the file name.

**Ask the AI.** `ai.async_read` calls the service `ai_task.generate_data` with the context of the
user, so Home Assistant checks the access of this user to the AI entity. The call never sets
`llm_api`, so the AI has no tools. `extract.structure` is the form. `extract.instructions`
puts the text in the call as 1 JSON value, so the text cannot end its own block. `extract.clean`
takes only known fields of a limited size from the answer.

**Pictures.** Home Assistant takes a picture only from a media source with a local file.
`ai.ScanPictures` knows a picture only during the call, under a random name, and gives no web
address for it. The caller deletes the file after the answer.

**1 source.** The package `scan_kit` and the folder `frontend/src/scan-kit` import nothing from
Media. Library has a copy of the files with a lock file, and a test there fails when a file is not
the same as in the lock file. `scan_form.py` is the part of Media: its kinds and formats.

## Trade-offs

- **A copy with a lock file** over **a module that Home Keeper serves**: an update of Home Keeper
  must not break the scan of a companion that the user did not update.
- **The tiny model** over **the small model**: the small model finds 8 in 100 more titles, but
  needs 4 times the time and a download of about 32 MB, not 9 MB.
- **ONNX Runtime 1.23.2** over **the latest version**: 1.24 to 1.30 fail on iOS before 17.5.
- **A service call** over **the Python function** of `ai_task`: the service exists in each version
  that we support, and it checks the user.

## One-way doors

- The names of the fields in the form. They are also the fields of `lookup.recognized`.
