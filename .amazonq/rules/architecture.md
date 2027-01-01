---
title: Architecture rules
summary: The pure core, the privilege gate, the reload rule, Home Keeper, options and localized text.
---

# Architecture rules

How the integration is built is in the
[architecture design doc](../../docs/design/architecture.md). This file gives the rules for code
that changes it.

## Pure core

- `core/` imports only the standard library and itself (`tests/unit/test_architecture.py`). Its
  tests run with no Home Assistant.
- The caller gives the time, the date and the ids. A core function never reads a clock.
- All datetimes have a time zone. Use `homeassistant.util.dt` in the layers on top.
- The core raises `MediaError` with a key and placeholders. The service handler makes a
  localized `ServiceValidationError` of it.
- A new core module goes in `only_mutate` in `pyproject.toml`, and in a design doc.

## Layers on top

- All writes go through 1 store. It applies a transition of the core, saves the document and
  fires the events.
- **A data change never reloads the entry.** Only an options change can. `RELOAD_ALLOWED` in
  `tests/unit/test_architecture.py` lists each allowed place with its reason. Entities
  are added and removed while the entry runs.
- A `unique_id` of an entity comes from the id of its record, so it stays after a rename.
- Link an entity to a device of another integration through `device_entry`. Never make a second
  device for that hardware.

## Home Keeper and Home Keeper Library

- `home_keeper.async_check` is the only check of Home Keeper.
- **Never raise `ConfigEntryNotReady` for Home Keeper.** A retry cannot install it. Show the
  repair issue.
- Use only the public surfaces of the other integrations: their services, events and documented
  functions. Never read their storage files.

## Privilege model

- **Gate both halves of an admin-only operation.** Register the service with
  `async_register_admin_service`, and put `@websocket_api.require_admin` on the command. A gate on
  the command alone is no gate, because `call_service` goes around it.
- Set `admin_only=True` on the entry in `api_surface.py`. `tests/unit/test_admin_gates.py`
  compares it with the code.
- Raise the bare `Unauthorized`. It is the 1 exception to localized exceptions.
- Serve only built assets as a static path. Home Assistant serves them before the login.

### How to decide

Use this list for each new service, websocket command, HTTP method and event. Write the result in
the Security section of the PR.

- **Open: the data that a user works with every day**, such as an item, a loan or their own
  status.
- **Open: a read that the card or a native entity needs.**
- **Admin-only: settings**, and each operation that sends text to a place the caller cannot
  reach.
- **Admin-only: bulk operations**, such as an import, an export or a delete of many records.
- **Admin-only: each operation that shows what Home Assistant hides from a user.**
- **A reply never leaks.** The private notes of a person go only to that person. Test a reply as an
  admin and as a user who is not an admin.
- **If no rule fits, ask the maintainer**, and add the rule here.

## Options and credentials

- **An options flow merges.** Return a merge of `entry.options` and the input. Home Assistant
  stores the result as the whole options object, so a raw `user_input` deletes each other key.
- **A credential, such as the token for a lookup, comes in only through a flow step.** It stays in
  the entry data. Never put it in a service field, an event, a reply or diagnostics.

## Localized text

- Construct `ServiceValidationError` and `HomeAssistantError` with `translation_domain=DOMAIN`, a
  `translation_key` in `exceptions` in `strings.json`, and placeholders
  (`tests/unit/test_exception_translations.py`).
- A new key needs its text in each file of `translations/` ([testing.md](testing.md#translations)).
