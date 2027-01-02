---
title: Developing Home Keeper Media
summary: How to run the tests of Home Keeper Media, and the automated checks that guard each pull request.
---

# Develop Home Keeper Media

The branch rules are in [AGENTS.md](../AGENTS.md) and the release steps are in
[RELEASE.md](../RELEASE.md). The detail of each topic is in `.amazonq/rules/`.

## Run the tests

```bash
bash ci/setup-ci-deps.sh && source .venv/bin/activate
bash ci/test-python-unit.sh         # the pure core and the CI scripts
bash ci/test-python-component.sh    # Home Assistant in the test process, fake Home Keeper
bash ci/test-contract.sh main       # the core against the code of Home Keeper Library
bash ci/test-with-library.sh main   # the component tier with Home Keeper Library
bash ci/ha.sh up && bash ci/test-python-integration.sh; bash ci/ha.sh down   # Docker
bash ci/test-noise.sh               # Docker, the noise budget
bash ci/test-upgrade.sh             # Docker, the oldest Home Assistant, then stable
bash ci/test-mutation-python.sh     # the mutation score of the changed code
ruff check . && ruff format --check . && mypy custom_components/home_keeper_media
python3 ci/docs.py check
```

[testing.md](../.amazonq/rules/testing.md) says which tier a test belongs to.

## Commit ids have 64 digits

This repository uses the SHA-256 object format of git. A commit id has 64 hex digits. An action in
a workflow is a commit of another repository, and its id has 40. The rules are in
[ci-and-ha-versions.md](../.amazonq/rules/ci-and-ha-versions.md#commit-ids).
Git 2.29 or later is necessary.

## Guardrails

Each check catches a failure that leaves no trace on its own.

**On every pull request:**

| Guardrail | Where | What it catches |
|---|---|---|
| **ruff** lint and format | `lint.yml` | Style and format drift in the Python code. |
| **mypy**, strict | `lint.yml` | Type errors against the real Home Assistant API. |
| **Stale Home Assistant** | `ci/check-ha-version.py` | pip that goes back to an old Home Assistant while the job stays green. |
| **vale** | `lint.yml` | Signs of AI writing and breaks of the STE rules, in the changed lines. |
| **Docs audit** | `ci/docs.py` in `lint.yml` | A design doc that does not match its code, a source file with no design doc, a doc over its cap, history in a doc, a broken link. |
| **CHANGELOG release gap** | `ci/check-changelog-release-gap.py` | An entry in a section with a tag, and a `manifest.json` and `PANEL_VERSION` that differ. |
| **Docs lines** | `ci/release-issues.py` | A `Fixes #N` bullet that does not name its guide pages. |
| **Unit tier** | `test.yml` | A wrong rule in the core, on the oldest and the newest Python. |
| **Component tier** | `test.yml` | A wrong store, service, reply, entity or link to another integration. |
| **Oldest Home Assistant** | `test.yml`, `integration.yml` | A change that breaks the version in `ci/oldest-ha.env`. |
| **Docker tier** | `integration.yml` | A problem that only a full Home Assistant with the real Home Keeper shows. |
| **Upgrade** | `tests/upgrade` | An entry that does not load after an update of Home Assistant. |
| **Home Keeper Library** | `library.yml` | A change here or in the library that breaks the shared places, with its `main` and its newest release. |
| **Mutation score of 80%** | `mutation.yml` | A test that runs a line and asserts nothing about it. |
| **Unit tier in the mutmut copy** | `ci/mutation_copy_check.py` | A test that reads a file that `also_copy` does not name. |
| **Coverage comment** | `pytest_coverage.yml` | New code with no test. |
| **Core imports** | `tests/unit/test_architecture.py` | An import of Home Assistant or of a package in the core. |
| **Clock in the core** | `tests/unit/test_architecture.py` | A function of the core that reads the time. |
| **Reload on a data change** | `tests/unit/test_architecture.py` | A new place that reloads the config entry. |
| **API surface** | `tests/unit/test_api_surface.py`, `tests/integration` | A service, command or event that `api_surface.py` does not declare. |
| **Reference docs** | `tests/unit/test_reference_docs.py` | An event, a service or an access that the docs show in another way. |
| **Service fields** | `tests/component/test_services.py` | A field that `services.yaml` lacks, or a choice that the core does not know. |
| **Admin gates** | `tests/unit/test_admin_gates.py`, `tests/component/test_privilege.py` | An admin-only operation that a command or a service leaves open. |
| **Copy of the scanner** | `tests/unit/test_scanner_copy.py` | A change of `scan_kit/` in this repository. |
| **Reads of a list** | `tests/unit/core/test_core_projections.py` | A list that reads all copies or loans again for each item. |
| **Translations** | `tests/unit/test_translations_parity.py` | A missing key, a different placeholder, or English text in another locale. |
| **Localized exceptions** | `tests/unit/test_exception_translations.py` | An error that a user can see with no `translation_key`, and an error key with no text or other placeholders. |
| **Blocking calls** | `tests/component/conftest.py` | Code that blocks the event loop, such as a file read. |
| **Loop-step budget** | `tests/component/conftest.py` | 1 step of the event loop that takes too long. |
| **Log gate** | `ci/check_ha_log.py`, `tests/component/conftest.py` | A warning, an error, a deprecation or a coroutine that nobody awaited. |
| **Opt-outs** | `tests/component/test_opt_outs.py` | A test that leaves a gate without a reason in the list. |
| **Noise budget** | `tests/noise` | An action that writes more logbook rows, events, store files, reloads or repair issues than its budget. |
| **Seeded fixture** | `tests/unit/test_integration_fixture_clean.py` | The state of a local Docker run in git. |
| **Commit ids** | `tests/unit/test_commit_ids.py` | A script that reads only the 40-digit commit ids of other repositories. |
| **Pinned actions** | `tests/unit/test_ci_action_pins.py` | A third-party action with no commit id in a job with a write token. |
| **Workflow limits** | `tests/unit/test_ci_workflow_limits.py` | A job with no time limit, and a fetch of the full history with all files. |
| **HACS and hassfest** | `test.yml`, `hacs.yml` | A manifest or brand problem that blocks an install. |
| **Release gate** | `release.yml` | A release from another branch or from a dry run, and versions that differ. |

**Each night:** `ha-beta.yml` runs the Docker tiers and mypy against the beta of Home Assistant, and
opens or closes 1 issue. Its job `models` runs `ci/test-models.sh`: the model and property tests
with random inputs, 20 times as many as on a PR. A failure prints the sequence and the seed.
`library.yml` runs with the newest library.

**Each week:** `integration.yml` runs with the newest `main` of Home Keeper.

**With a label:** `preview-release` publishes an installable build of the PR.

## With the frontend

These guardrails of Home Keeper need the tab and the card. They come with PR 3:

- vitest, and Stryker in the mutation gate.
- The scan for user text that does not go through `escapeHTML`.
- The scan for a delete that does not ask first.
- The browser tier at desktop and phone width, with the outline audit.
- The walkthrough video.
- The image manifest, and the links to images with a commit id.
- Translation parity of the frontend, and the parity registry of the rules that are in Python and
  in TypeScript.
- The docs site with its preview and its generated API reference.
- The npm rows of Dependabot.
