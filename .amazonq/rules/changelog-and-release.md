---
title: CHANGELOG and release rules
summary: How to write a CHANGELOG bullet, when to cut a beta, and how a release notifies and closes issues.
---

# CHANGELOG and release rules

The release steps are in [RELEASE.md](../../RELEASE.md). The text rules are C-01 to C-11 in the
shared [changelog guide](https://github.com/prestomation/style-guides/blob/main/oss/changelog.md).
This file adds the rules of this project.

## Entries

- After the bold lead, write what a user notices. Then a limit or `(Fixes #N)` if one is needed.
  Never write a second paragraph.
- A lead has 2 to 5 words, 8 at most, with no article.
- When the docs site is there, an `### Added` lead links its guide page (C-11).
- **Only `(Fixes #N)` in the section of a version notifies and closes the issue.** A bare `(#N)`
  and `(Related to #N)` do nothing. Put it in the first paragraph of the bullet.
- Put `(Thanks @user!)` after it for an outside contributor (C-09).

### The Docs trailer

- **Each bullet with `Fixes #N` ends with 1 `Docs:` line.** It names the guide pages of the change,
  separated by commas, or `none`:

  ```markdown
  - **Item notes.** An item has a note that the tab and the card show. (Fixes #12)
    Docs: none
  ```

- A page is a path `docs/guide/<group>/<page>.md` that is in git. Put the line before a nested
  bullet.
- `ci/release-issues.py --check-docs` checks the top section in `lint.yml`.

## Breaking changes

- **A change is breaking** if an automation, a script or an integration can act differently with no
  change on its side.
- It gets its own `### Changed` bullet that says what the user must change (C-08), and ships in a
  minor version.

## Versions and betas

- `version` in `manifest.json` is the source of truth. `PANEL_VERSION` in `const.py` must match. A
  `bN` suffix ships as a pre-release.
- **Use the next release number for a beta.** After `X.Y.0` ships, `main` goes to `X.(Y+1).0b1`.
  `X.Y.0bN` sorts below `X.Y.0`, so a beta user never gets it.
- **A new feature cuts a beta in the same PR.** If the top section is a beta with no tag, add the
  feature to it. Else open the next `bN`. A fix or a developer-only PR needs no new beta.
- `release.yml` skips a version that has a tag. So `ci/check-changelog-release-gap.py` fails a PR
  that edits the section of a tag with no new version.
- **A stable section covers everything since the last stable** (C-10). It has a `### Fixed` list of
  each `(Fixes #N)` since then.
- **Label a new-feature PR `preview-release`.** A tester can then install the build of the PR.
