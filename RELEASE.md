---
title: Release process
summary: How a maintainer cuts a stable, beta or preview release, and how CI ships it.
---

# Release process

A release starts when a PR with a new version merges to `main`. CI then makes the tag, the zip and
the GitHub release. Nobody runs `git tag` by hand.

## Steps

1. Open a PR with these changes:
   - `custom_components/home_keeper_media/manifest.json`: the new `version`.
   - `custom_components/home_keeper_media/const.py`: the same `PANEL_VERSION`.
   - `CHANGELOG.md`: a `## [X.Y.Z] - YYYY-MM-DD` section.
2. Merge the PR. On `main`, `release.yml` does this:
   1. It stops without a release if the tag `vX.Y.Z` is there.
   2. It looks for the CHANGELOG section, and compares the 2 versions.
   3. It builds `home_keeper_media.zip` (`ci/build-zip.sh`).
   4. The `publish` job pushes the tag and makes the release, with the CHANGELOG section as its
      text.
   5. The `notify-issues` job writes a comment on each issue that the section fixes. A stable also
      closes the issue.
3. HACS and Marketplace find the release through `hacs.json`.

## Beta

A version with the suffix `bN` ships as a pre-release, for example `0.2.0b1`. Only a user who turns
on **Include pre-releases** gets it. The rules for the numbers are in
[changelog-and-release.md](.amazonq/rules/changelog-and-release.md#versions-and-betas).

## Patch of an old release

The branch `release/X.Y` can publish `X.Y.Z` with Z above 0. Each PR check also runs for a PR to
that branch.

## Issues

- An issue closes when its fix ships. Turn off "Auto-close issues with merged linked pull requests"
  in the settings of the repository. `Fixes #N` in a PR then only links the issue.
- Only `(Fixes #N)` in the CHANGELOG notifies an issue. The job lists each issue that a commit
  names and the section does not.
- A second run is safe. The job skips an issue that has its comment for this version.
- To see the plan first, run the workflow by hand with **notify_dry_run** and a
  **notify_version**. It posts nothing and publishes nothing.

`ci/release-issues.py` does the work. Run it locally:

```bash
python3 ci/release-issues.py --version 0.1.0b1 --json    # the issues of a version
python3 ci/release-issues.py --version 0.1.0b1 --notes   # the text of the release
python3 ci/release-issues.py --check-docs                # the Docs lines of the top section
```

## Preview build of a PR

- Add the label `preview-release` to a PR of this repository. `preview-release.yml` then publishes
  `X.Y.Z.dev<pr>` as a pre-release, and writes the install steps in a comment.
- The version is only in the zip. It sorts below `X.Y.Z`, so no user gets it as an update.
- The job runs in the environment `preview-release`. Add required reviewers there to approve each
  build.
- A new push replaces the build, and the end of the PR deletes it.

## Problems

| Problem | Fix |
|---|---|
| CHANGELOG.md has no section for the version | Add the section in a PR |
| `manifest.json` and `PANEL_VERSION` differ | Use the same version in both |
| The merge made no release | The tag was there. Use a new version |
