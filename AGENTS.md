---
title: Agent guide
summary: The hard gates every agent must follow in Home Keeper Media, and an index of the rules and design docs.
---

# AGENTS.md: Home Keeper Media

Home Keeper Media is a Home Assistant integration (domain `home_keeper_media`) for the movies and
other media of a home. It is a companion of Home Keeper and needs it. This page lists the hard
gates. Read the rules file for your topic before you change code or push.

**Read [INTENT.md](docs/INTENT.md) first.** It says what we build and in which shape.

## Where the rules are

| Topic | File |
|---|---|
| Writing style (STE100): project layer and glossary | [writing-style.md](.amazonq/rules/writing-style.md) |
| Branches, reviews, PR bodies | [pr-workflow.md](.amazonq/rules/pr-workflow.md) |
| CHANGELOG, betas, issues | [changelog-and-release.md](.amazonq/rules/changelog-and-release.md) |
| Test tiers, test rules, translations, noise, log gate | [testing.md](.amazonq/rules/testing.md) |
| CI, SHA-256 commits, mutation gate, typing, HA versions, vale | [ci-and-ha-versions.md](.amazonq/rules/ci-and-ha-versions.md) |
| Pure core, privilege, entities, options, localized text | [architecture.md](.amazonq/rules/architecture.md) |
| Services, websocket commands, events, API surface | [services-and-events.md](.amazonq/rules/services-and-events.md) |
| Media tab and card | [frontend.md](.amazonq/rules/frontend.md) |
| Dev docs, design docs, `ci/docs.py` | [dev-docs.md](.amazonq/rules/dev-docs.md) |
| How each subsystem works | [docs/design/](docs/design/architecture.md#design-doc-index) |
| Release steps | [RELEASE.md](RELEASE.md) |
| Ideas that are not built | [IDEAS.md](IDEAS.md) |

## Project in brief

- Backend: `custom_components/home_keeper_media/`. The pure core is `core/`. It imports only
  Python and itself.
- Home Keeper and Home Keeper Library are `after_dependencies`. Without Home Keeper, a repair
  issue shows and the entry stays loaded.
- The general word for a movie, a game or a record is "item".
- Storage: 1 JSON document, `.storage/home_keeper_media`, changed only through `MediaStore`.
- The links to Home Keeper, to Home Keeper Library and to the to-do lists run in the background.
- Frontend: TypeScript in `custom_components/home_keeper_media/frontend/`. The Media tab is for
  the panel of Home Keeper, and the card is for each dashboard. `frontend/dist/` is not in git.
- Docs site: `website/` renders `docs/guide/` and some `docs/*.md`. Edit the sources only.
- [DEVELOPING.md](docs/DEVELOPING.md) lists each automated check.

## Hard gates

### Writing

- **All English text follows ASD-STE100.** Docs, strings, comments, PR text and chat replies.
  `Style: prestomation/style-guides`. Read `base/` and `oss/` on `main` at
  <https://github.com/prestomation/style-guides>, then the project layer in
  [writing-style.md](.amazonq/rules/writing-style.md), before you write prose.

### Branches and merges

- **Never push to `main`.** Use a feature branch and a PR.
- **Every check green, plus approval, before a merge.** Clear a failure that you did not cause
  too. Never merge on a red or running check.
- **Always squash merge.**
- **Run the tests locally before you push**: `bash ci/test-python-unit.sh`,
  `bash ci/test-python-component.sh`, `bash ci/test-frontend.sh`, `ruff check .`,
  `ruff format --check .` and
  `mypy custom_components/home_keeper_media`.
- **Never post on a PR or an issue**: no comment, no review and no thread reply. Findings go in
  the PR body. Before each push, a second reader reviews the diff. Fix what is valid.
- Link the issue with `Fixes #N`. The release closes it.

### Plans and PR bodies

- **A plan lives in the PR body.** It starts with the CHANGELOG bullet it will ship.
- **List one-way doors.** The plan and the PR body name every external contract that the change
  commits to: service fields, event payloads, storage, attributes, user-data keys.
- **Add a Security section.** It says if each surface that the change adds or changes is
  admin-only or open, and why ([architecture.md](.amazonq/rules/architecture.md#how-to-decide)).
- **A subjective UI choice starts with a mock-up** of the options at desktop and phone width.

### Mutation gate

- **`mutation.yml` fails a PR below an 80% mutation score on the code it changed.** Kill a
  surviving mutant with a real assertion, or mark an equivalent one with a reason. Never lower the
  threshold. Each new core module goes in `only_mutate` in `pyproject.toml`.

### CHANGELOG and versions

- **CHANGELOG text follows the shared rules C-01 to C-11.**
- **Each user-facing change gets 1 bullet of at most 3 sentences** (C-01). Its bold lead is a 2 to
  5 word noun phrase (C-02). It says what a user gets (C-05).
- **`(Fixes #N)` goes in the first paragraph of the bullet**, and the bullet ends with a `Docs:`
  line ([changelog-and-release.md](.amazonq/rules/changelog-and-release.md#the-docs-trailer)).
- **Never add an entry to a section whose version is already tagged.** Bump the version.
- **A new feature cuts a beta in the same PR.** Bump `manifest.json` and `PANEL_VERSION` to the
  next `bN`, or fold into the top beta if it has no tag.
- **After `X.Y.0` ships, `main` goes to `X.(Y+1).0b1`.** Never cut `X.Y.0bN` after `X.Y.0`.
- **Label a new-feature PR `preview-release`** as soon as it is open.

### Code contracts

- **The core imports only the standard library and itself, and never reads a clock.** The caller
  gives the time and the ids. `tests/unit/test_architecture.py` enforces it.
- **A data change never reloads the entry.** The same test lists the only places that may reload.
- **Every data action is a `home_keeper_media.*` service.** A websocket command never replaces it
  ([services-and-events.md](.amazonq/rules/services-and-events.md)).
- **Only `services.async_run` runs a service or its websocket twin.** The admin gate is there
  ([architecture.md](.amazonq/rules/architecture.md#privilege-model)).
- **Every state change fires a `home_keeper_media_<noun>_<verb>` event.**
- **Every surface is declared in `api_surface.py`.**
- **Never raise `ConfigEntryNotReady` for Home Keeper.** Show the repair issue.
- **Every user-facing exception has a `translation_key`.**
- **A new service, listener or reload gets a noise scenario** in
  `tests/noise/test_noise_budget.py`.
- **A commit id of this repository has 64 hex digits**
  ([ci-and-ha-versions.md](.amazonq/rules/ci-and-ha-versions.md#commit-ids)).

### Dev docs

- **Before you change code, run `python3 ci/docs.py for <path>`.** It prints the design docs and
  the goals for that file.
- **On design-doc drift, check the goals.** If the change works against a goal, stop and ask the
  maintainer. Else make the doc describe the code as it is now, and run
  `python3 ci/docs.py stamp <id>`.
- **A change to Goals or Non-goals needs a "Goal changes" PR section** that the maintainer agreed
  to.
- **Each new source file goes in the `implements` list of a design doc.**
- **Work that is not built goes in `IDEAS.md`.** There are no plan files.

### Keep the rules current

- **A new or changed convention updates `.amazonq/rules/` in the same change**, and this file if
  it is a hard gate. Keep each fact in 1 place.
