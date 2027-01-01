---
title: Services and events rules
summary: How to add a service, a websocket command, an event or another surface that integrators use.
---

# Services and events rules

## Services are the contract

- **Every action that changes or exports data is a `home_keeper_media.*` service.** Automations,
  scripts, voice assistants and other integrations build on services.
- A websocket command is only a faster way for the UI. It calls the same code as the service.
- **A new action is a service first.** Add a row in `api_surface.SERVICES`, the fields and the
  handler in `services.py`, the fields in `services.yaml`, the text in `strings.json` and in each
  translation, a row in [SECURITY.md](../../docs/SECURITY.md), and a noise scenario. The websocket
  twin comes from the row.
- Set `admin_only` on the row, and give the reason in the Security section of the PR
  ([architecture.md](architecture.md#how-to-decide)).
- A report service uses `SupportsResponse.ONLY`.

## Events

- **Every state change fires a `home_keeper_media_<noun>_<verb>` event.** The core builds the
  event, and the store fires it, so each way to make the change gives the same event.
- An update that changes no field fires no event.
- A list in a payload is a copy.
- Write the event in [EVENTS.md](../../docs/EVENTS.md) with its data.
  `tests/unit/test_reference_docs.py` compares it with `api_surface.EVENTS`.
- An event has ids, never a title, a name or a note.

## The declared surface

- `api_surface.py` declares each service, websocket command and event, with the keys of its data.
  `tests/unit/test_api_surface.py` reads the source and fails on a difference. The Docker tier
  compares the services that Home Assistant has.
- The file holds names and structure only. Labels and descriptions come from `strings.json`.
- It imports nothing from Home Assistant, so a script can read it.
