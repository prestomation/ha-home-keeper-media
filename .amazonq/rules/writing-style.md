---
title: Writing style (ASD-STE100)
summary: The shared style guides, the project text rules and the glossary of Home Keeper Media.
---

# Writing style (ASD-STE100)

All English text in this project follows ASD-STE100 Simplified Technical English (STE). The
shared style guides hold the generic rules. This file is the project layer.

```text
Style: prestomation/style-guides
```

## The shared guides

Read the files on the `main` branch of <https://github.com/prestomation/style-guides>.
Do not copy or pin them.

| Layer | File | Covers |
| --- | --- | --- |
| L0 | [base/base.md](https://github.com/prestomation/style-guides/blob/main/base/base.md) | W-, S-, P-, V- and T- rules for all text |
| L0 | [base/checklist.md](https://github.com/prestomation/style-guides/blob/main/base/checklist.md) | The checklist before a commit |
| L1 | [oss/docs.md](https://github.com/prestomation/style-guides/blob/main/oss/docs.md) | D- rules for user docs and strings |
| L1 | [oss/ui-text.md](https://github.com/prestomation/style-guides/blob/main/oss/ui-text.md) | U- rules for text in the UI |
| L1 | [oss/changelog.md](https://github.com/prestomation/style-guides/blob/main/oss/changelog.md) | C- rules for `CHANGELOG.md` |
| L1 | [oss/pull-requests.md](https://github.com/prestomation/style-guides/blob/main/oss/pull-requests.md) | R- rules for PR text and review comments |
| L1 | [oss/issues.md](https://github.com/prestomation/style-guides/blob/main/oss/issues.md) | I- rules for issue text |
| L1 | [oss/replies.md](https://github.com/prestomation/style-guides/blob/main/oss/replies.md) | Y- rules for replies to outside people |

A rule ID is stable. If the shared repo removes a rule, its `removed.md` gives the ID.
The changelog rules of this project are in [changelog-and-release.md](changelog-and-release.md).
The PR body layout and the issue rules are in [pr-workflow.md](pr-workflow.md).

## Overrides

A rule of this project wins over a shared rule.

- **C-02 lead length.** A lead has 2 to 5 words, and 8 words at most
  ([changelog-and-release.md](changelog-and-release.md#entries)).

## Scope

STE applies to user docs (`README.md`, `CHANGELOG.md`, `docs/`), the text in `strings.json`, logs
and exceptions, code comments, PR text and chat replies.

- Other locales are translations (D-10). The key checks are in
  [testing.md](testing.md#translations).
- D-08 applies to the labels in `strings.json`. D-09 applies to the descriptions of the services.

## Extra rules

- **W-02 words.** Write "show", not "expose".
- **W-10 names.** Home Keeper, Home Keeper Library, Home Keeper Media, Home Assistant, HACS, TMDB,
  iPhone and Android take no article.
- **V-03 verbs.** The software does not carry, learn or refuse. It supports, stores, reads, writes,
  adds, removes and marks.
- **T-04 to T-10 are strict** for `CHANGELOG.md` and all user docs.

## Vale

- `.vale.ini` uses the pinned `ai-tells` package, the shared `STE` package and the local `Project`
  style. `styles/Project/` holds only the words of this project.
- If STE and `ai-tells` disagree, STE wins. Turn the rule off for that line with a comment.
- Vale reads a whole list as 1 block. Keep commas out of short list items, and do not start 2
  sentences in a row with the same word.
- How the job runs is in [ci-and-ha-versions.md](ci-and-ha-versions.md#vale).

## Glossary of approved names

W-01 applies these names. Use these names and no others for these things.

| Use this | Not this | Note |
| --- | --- | --- |
| item | title, media, entry | A movie, a game, a record. 1 item can have more than 1 copy. |
| kind | type, category | `movie` or `other`. Later `game` and `music`. |
| label | subtype | What the user types for the kind `other`, such as "Vinyl". |
| copy | disc, file | 1 disc, box or file of an item. |
| format | medium | The form of a copy, such as Blu-ray or digital. |
| room, bookcase, shelf | location | The places. "Place" is the word for all 3. |
| loan | lend, borrow record | A copy that is out, or an item that came in. |
| status | state, progress | What a person did with an item: want, started, done, dropped. |
| lookup | scraper, provider | A search in an outside service. |
| tab | panel page | The Media tab in the panel of Home Keeper. |
| card | dashboard card, Lovelace card | |
| admin | administrator, owner | |
| user | member | A person who can log in to Home Assistant. |
| person | | A `person` of Home Assistant, who has a status for each item. |
| service | action | Home Assistant renamed services to actions. This project keeps "service". |
| event | signal | A Home Assistant bus event. |
| websocket command | ws command | |
| config entry | integration entry | |
| AI agent | assistant, chatbot, LLM | Any tool that reads or writes data for a user. |

`HA` is permitted in code comments and PR text. A name in code keeps its form in a code span. Add a
row when a new name appears.
