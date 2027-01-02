---
title: Developer docs
summary: How the dev docs are typed, capped and checked, and how to keep a design doc true to the code.
---

# Developer docs

## Kinds and the tool

- Each dev doc starts with front matter (`title`, `summary`). Its kind comes from its path, in
  `[tool.docs-audit]` in `pyproject.toml`.
- `python3 ci/docs.py` finds and reads them: `list`, `read <id>`, `outline <id>`, `search <text>`,
  `for <path>`, `check` and `stamp <id>`.
- **Before you change code, run `python3 ci/docs.py for <path>`** and read the goals that it
  prints. A hook in `.claude/settings.json` names the design docs of a file after each edit.

## Design docs

- The docs in `docs/design/` say how each part works and why. Each has Goals, Non-goals, Design,
  Trade-offs and One-way doors. The rules files say only what to do.
- A design doc lists its files in `implements`, and their hash in `source_hash`. The hash skips the
  version of an action in a workflow. When the code changes, `check` fails. Then:
  1. Read the change against the Goals and Non-goals.
  2. If the change works against a goal, stop and ask the maintainer.
  3. Make the doc describe the code as it is now. Write no history.
  4. Run `python3 ci/docs.py stamp <id>`.
- Each source file of the integration is in the `implements` list of a design doc.
- Work that is not built goes in `IDEAS.md`. A plan lives in the PR body.

## Caps and gates

| Kind | Path | Line cap |
|---|---|---|
| design | `docs/design/*.md` | 150 |
| reference | `docs/*.md` | 300 |
| rules | `.amazonq/rules/*.md` | 200 |
| process | `AGENTS.md`, `CLAUDE.md`, `RELEASE.md` | 200 |
| backlog | `IDEAS.md` | 300 |

- `CLAUDE.md` and `AGENTS.md` together have at most 250 lines.
- A prose line has at most 100 characters. Tables and code are exempt.
- At most 2 docs can have a length exception (`max_lines` and `exception: <reason>`).
- `check` also fails on history (`this PR`, `originally`), a broken link, a file or function that
  does not exist, and a sentence of 12 or more words that is in 2 docs.

## Keep the rules current

- When a convention changes, update its file in `.amazonq/rules/` in the same change. Update
  `AGENTS.md` too if it is a hard gate.
- A rule says what to do and, in 1 clause, why. It does not tell the story of a defect.
