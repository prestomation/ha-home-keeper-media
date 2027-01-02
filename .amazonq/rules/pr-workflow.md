---
title: PR workflow
summary: The branch, review and documentation gates that every Home Keeper Media PR passes.
---

# PR workflow

The text rules for PR titles, PR bodies and commit messages are R-01 to R-11 in the shared
[PR guide](https://github.com/prestomation/style-guides/blob/main/oss/pull-requests.md). This file
sets the process.

## Branches, checks and merges

- Never push to `main`. Work on a feature branch, open a PR, and squash merge it.
- **Every check is green, and the PR has approval, before a merge.** Fix a failure that the change
  did not cause too, or land the fix first. Never merge on a run that is still going.
- **A green check is not proof.** A step with `continue-on-error` is green in each case. Read what
  it produced.
- Run the tests locally before you push ([testing.md](testing.md)).
- **Review the diff before each push.** A second reader looks for errors, most serious first:
  edge cases, time zones, error paths, performance, security and Home Assistant practice.
- **Never post on a PR or an issue.** This includes comments, reviews and replies to review
  threads. Put a finding, a decision or an answer to a review bot in the PR body. A workflow that
  posts from a fixed template is allowed.

## The PR body

- **A plan lives in the PR body**, never in a plan file. It starts with the CHANGELOG bullet that
  it will ship. If the bullet does not fit in 3 sentences, the scope is wrong.
- **One-way doors.** A one-way door is a choice that is hard to reverse after users depend on it:
  the name, shape or format of a service field, an event payload, storage, an entity attribute or
  another external contract. List each one with its format and where it appears.
- **Breaking.** Write a Breaking line for each surface that changes its form: the old form, the
  new form and who is affected. Else write "Breaking: none".
- **Security.** Write 1 table row for each service, websocket command, HTTP method and event that
  the change adds or changes. Name each new limit, such as a file size. If no surface changes, write
  "No surface changed".

## User documentation

- Document a new major feature in `docs/guide/` in the same change, with its images. A new page goes
  in `USER_SECTIONS` of `website/scripts/doc-map.mjs`.
- `README.md` is the front page of the repository. Keep it short (D-06).
- A UI change with a subjective visual choice starts with a mock-up of the options, at desktop and
  phone width. Agree on 1 before you write the plan.
- The rules for screenshots and the walkthrough are in
  [frontend.md](frontend.md#tests-and-pictures).
