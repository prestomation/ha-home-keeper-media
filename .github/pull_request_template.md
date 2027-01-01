<!--
The plan for the change lives in this body. Start it with the CHANGELOG bullet that the
change ships. See .amazonq/rules/pr-workflow.md.

`Fixes #N` links the issue. The issue stays open until the release that has the fix, and
release.yml then closes it. For that, the CHANGELOG bullet also needs `(Fixes #N)`.
-->

Fixes #

## What changed

## One-way doors

<!-- Each external contract that this change commits to. Write "None" if there is none. -->

Breaking: none

## Security

<!-- 1 row for each surface that this change adds or changes: admin-only or open, and why.
     Write "No surface changed" if there is none. -->

| Surface | Before | After | Rule | What a user who is not an admin can now do |
| --- | --- | --- | --- | --- |

## Checklist

- [ ] Tests run locally (`bash ci/test-python-unit.sh`, `bash ci/test-python-component.sh`),
      and `ruff check`, `ruff format --check` and `mypy` pass
- [ ] `CHANGELOG.md` has a bullet for each change that a user can see, with `(Fixes #N)`, in
      a section with no tag
- [ ] New feature: the next beta in `manifest.json` and `const.py`, and the
      `preview-release` label
- [ ] New surface: a row in `api_surface.py`, and text in `strings.json` and each translation
- [ ] New service, listener or reload: a scenario in `tests/noise/test_noise_budget.py`
- [ ] `python3 ci/docs.py check` is clean. For each design doc with a new stamp, say if its
      text changed
- [ ] The Goals or Non-goals of a design doc changed: a **Goal changes** section that the
      maintainer agreed to
- [ ] New prose follows `.amazonq/rules/writing-style.md` and is clean under vale
