---
title: Testing rules
summary: Which test tier covers what, how to write a test that can fail, and the noise, log and translation gates.
---

# Testing rules

Run the tests locally before you push. CI is not the test runner.

## Tiers

Run the cheapest tier first.

| Tier | Where | Run |
|---|---|---|
| Unit | `tests/unit` | `bash ci/test-python-unit.sh` |
| Contract with the library | `tests/contract` | `bash ci/test-contract.sh main` |
| Component | `tests/component` | `bash ci/test-python-component.sh` |
| Component with the library | `tests/component` | `bash ci/test-with-library.sh main` |
| Integration (Docker) | `tests/integration` | `bash ci/ha.sh up`, then `bash ci/test-python-integration.sh` |
| Frontend | `frontend/test`, `tests/frontend` | `bash ci/test-frontend.sh` |
| Browser (Docker) | `tests/e2e` | `bash ci/e2e-up.sh`, then `bash ci/test-e2e.sh` |
| Noise budget (Docker) | `tests/noise` | `bash ci/test-noise.sh` |
| Upgrade (Docker) | `tests/upgrade` | `bash ci/test-upgrade.sh` |
| Mutation | the changed code | [ci-and-ha-versions.md](ci-and-ha-versions.md#mutation-testing) |

- The unit tier tests the pure core, the CI scripts, the docs tool and the translations.
  `requirements-test.txt` is enough for it.
- The component tier runs a real Home Assistant in the test process, with a fake Home Keeper. Use it
  for the store, entities, services, events and flows. It is about 100 times faster than Docker.
- The Docker tier is for what the harness cannot do: the real Home Keeper, REST, websocket and the
  served files.
- **The tiers never share a pytest run.** `tests/unit/conftest.py` puts stub packages in place of
  the integration. `pytest-homeassistant` blocks the network that the Docker tier needs.
- **No test reads the real TMDB.** `tests/fake_tmdb` has invented records, as a server for Docker
  and as a function for the component tier. A test needs no real token.
- The Docker tiers use the Home Keeper release in `ci/companions.env`.

## Write a test that can fail

- **Test the shipped function, never a copy.**
- **Check that a new test can fail.** Change the line and watch the test go red.
- **Pin a whole error** with `raises_exactly` from `tests/unit/asserts.py`.
- A known defect gets `xfail(strict=True)`, never a weaker assertion.
- **Test a change from both ends**: present before, gone after.
- **A missing test dependency fails the run.** It never skips.
- A unit test that reads a repository file needs that file in `also_copy` under `[tool.mutmut]`
  (`ci/mutation_copy_check.py`).
- Build fixtures from synthetic data. Never commit a real `.storage` file.

## Property tests

- Write a property test when the claim is about a whole domain. Write an ordinary test for 1 case.
- `HKM_HYPOTHESIS_PROFILE` selects `dev` (default), `ci` (the same inputs in each run),
  `nightly` or `mutmut`. Run `bash ci/test-models.sh` after a change of a model: `ci` cannot find a
  new sequence. Pin each sequence that it finds as a test of its own. The scripts set the profile.
- The tests with `fast-check` have `HKM_FC_SEED` and `HKM_FC_RUNS`
  (`frontend/test/fast-check-setup.js`). The scripts use 1 seed. The nightly job `models` uses new
  inputs. Before you push a new model, run it with new inputs many times:
  `HKM_FC_RUNS=20 npx vitest run model property`.
- If a property fails for an input that cannot occur, limit its generator. Never weaken the
  assertion.

## The seeded fixture

- `tests/integration/ha_config` holds the config entries of Home Keeper and of this integration.
  `ci/ha.sh` runs on a copy, so a run never changes it.
- The seed turns Marketplace off with a disabled config entry. Its catalogs cause a long garbage
  collection, which the log gate can report as a slow callback. Keep the entry.

## Noise budget

`tests/noise` counts what each action writes: logbook rows, flips to `unavailable`, events, store
writes, entry reloads and changes of repair issues. `tests/noise/baseline.json` has the budgets.

- **A budget is a maximum.** A `pinned` counter changes only by hand, with a reason in the PR.
- `HKM_NOISE_UPDATE=1 bash ci/test-noise.sh` writes the measured numbers of the other counters.
- **A known defect is a `known` entry** with a `target` and a `now`. Only a count equal to `now` is
  an expected failure. The PR that fixes the defect deletes the entry.
- **A new service, listener or reload gets a scenario** in the same PR. A service also gets a
  second call with the same data, which is pinned at 0.
- **State the loop guard.** Code that listens to a state, a registry or an event and then writes
  says in a comment what stops its own write from coming back.

## Blocking calls and the log gate

- **Each component test runs with 3 gates** (`tests/component/conftest.py`): Blockbuster for a
  blocking call, `LOOP_STEP_BUDGET` for the CPU time of 1 step of the event loop, and the log for a
  warning. An opt-out needs a reason and a row in `tests/component/test_opt_outs.py`.
- **The Docker jobs end with `ci/check_ha_log.py`**, also after a failed test. It fails on a warning
  or an error of this integration, a blocking call, a coroutine that nobody awaited, an unclosed
  resource, a deprecation and a slow callback.
- Fix a real finding. An entry in `ci/ha_log_allowlist.txt` is for a warning that a test causes on
  purpose. It has a reason and a narrow pattern. An entry that hid no line in its lane fails the
  gate.
- **A new surface gets a call in `tests/integration`.** The gate sees only code that ran.

## Translations

`strings.json` is the source, and `translations/en.json` is its copy.
`tests/unit/test_translations_parity.py` enforces for each of the 16 other locales:

- the same keys and the same placeholders as English;
- no value that is identical to English, except the reviewed lists in the test.
