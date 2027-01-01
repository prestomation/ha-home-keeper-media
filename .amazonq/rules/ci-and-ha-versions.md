---
title: CI, mutation testing and Home Assistant versions
summary: What each CI workflow gates, the 64-digit commit ids, the mutation and typing gates, vale, and the Home Assistant versions.
---

# CI, mutation testing and Home Assistant versions

## Workflows

| Workflow | What it does |
|---|---|
| `lint.yml` | ruff, mypy, vale, `docs-audit`, `changelog-release-gap` |
| `test.yml` | the unit tier, HACS and hassfest, the component tier on the newest and the oldest Home Assistant |
| `integration.yml` | the Docker tier on stable and oldest, the noise budget, the upgrade test |
| `library.yml` | the contract and the component tier with Home Keeper Library, `main` and the newest release |
| `mutation.yml` | mutmut on the changed code, 80% gate |
| `pytest_coverage.yml` | the coverage comment (`post_coverage_to_pr.yml` posts it) |
| `ha-beta.yml` | each night with the Home Assistant beta; opens and closes 1 issue |
| `preview-release.yml` | an installable `X.Y.Z.dev<pr>` build for a PR with the label |
| `release.yml` | the tag, the release and the issue comments ([RELEASE.md](../../RELEASE.md)) |
| `hacs.yml` | HACS validation each night, for a change of the HACS rules |

- **Each job has `timeout-minutes`, and each workflow has `permissions: contents: read`.** A write
  scope goes on the 1 job that publishes, and that job runs no PR code.
- **Pin each third-party action to a full commit id**, with the tag as a comment. Keep `actions/*`
  on version tags. Dependabot opens the update PRs, and a person reviews them.
- **`fetch-depth: 0` always has `filter: blob:none`.**
- **A pipe hides a failure.** Put `set -o pipefail` at the top of a `run:` block that pipes a test
  runner.
- **A scheduled check shares its scripts with a check that each PR runs**, so it cannot break
  unseen.

## Commit ids

- **This repository uses the SHA-256 object format of git. A commit id has 64 hex digits.** A
  script, a test or a pattern that reads a commit of this repository accepts 64 and 40 digits, and
  has a test for it (`tests/unit/test_commit_ids.py`).
- An action in a workflow, Home Keeper and the style guides are in SHA-1 repositories. Their commit
  ids have 40 digits, and a pin stays at 40.
- Read an id from git (`git rev-parse HEAD`). Never write its length in code.

## Mutation testing

Coverage says that a line ran. Mutation testing says that a test fails if the line is wrong.

- `bash ci/test-mutation-python.sh` scores the functions that the branch changed. Add `--all` for
  the whole core.
- The surface is `only_mutate` in `pyproject.toml`: each module of `core/`. The threshold is
  `[tool.mutation-gate] break`. **Never lower it to get green.**
- Kill a surviving mutant with a real assertion. For an equivalent mutant, add
  `# pragma: no mutate` with a reason.
- **Keep mutmut on 3.10.0 or later.** 3.7.0 fails with pytest 9.2.
- The label `skip-mutation` skips the job.

## Typing

- `mypy custom_components/home_keeper_media` runs in strict mode with Home Assistant installed.
  `requirements-typing.txt` is the only place that names its packages.
- `typings/voluptuous/` makes mypy read `voluptuous` as probatio, as Home Assistant does at run
  time.
- `python_version` under `[tool.mypy]` follows the Python floor of Home Assistant.

## Home Assistant versions

- `requirements-ha-test.txt` pins the newest Home Assistant for the component tier. The Docker tier
  uses the `stable` image. `HA_TAG=beta bash ci/ha.sh up` uses another one.
- `ci/oldest-ha.env` names the oldest version. Change it together with `hacs.json` and the badge in
  `README.md` (`tests/unit/test_oldest_ha.py`).
- **A job that installs Home Assistant with no exact version checks what pip resolved** with
  `ci/check-ha-version.py`. On an old Python, pip goes back to an old Home Assistant. An exact
  version in a requirements file makes pip stop instead.

## Vale

- The job checks the files that `.vale.ini` names. It reports only changed lines, but a rule reads a
  whole paragraph. Check the whole paragraph that you changed.
- `lint.yml` holds the only version of vale. `ci/setup-ci-deps.sh` reads it.
- Run `vale sync && vale <paths>` locally. An accepted false positive gets
  `<!-- vale ai-tells.RuleName = NO -->`.
- No bot updates `ai-tells.zip` in `.vale.ini`. Update it now and then.
