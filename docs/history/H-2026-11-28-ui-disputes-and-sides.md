---
id: H-2026-11-28-ui-disputes-and-sides
title: The page Overview shows each dispute with its sides
status: closed
adrs: [ADR-0016, ADR-0018]
skills: [r-plan, r-develop, r-review, r-release, r-record, r-python, r-node, r-security, r-privacy, r-ux-ui-design, r-api-design, r-observability, r-performance, corpus-pipeline]
roadmap: [W-24]
proposals: [P-10]
---

# The page Overview shows each dispute with its sides

## Plan

The slice: the operator writes disputes in `disputes.json` on the page Groups, gives each group a dispute, a colour, a description, and a place in the list, and the page Overview shows the sides of each dispute beside each other. Out of scope: disputes on the timeline and in the query, a group with two disputes, dates of a dispute, and institutions (row [W-35](../ROADMAP.md#w-35)).

The owner answered these questions on 28 November 2026:

- Does the field `dispute` of a group hold the id or the name of the dispute? Answer: a fixed id such as `d-1`. Not chosen: the name, because a rename of a dispute would then write `people.json` and `disputes.json` in one change.
- Where does the operator create, rename, and delete a dispute? Answer: on the page Groups. Not chosen: a new page `/disputes`, and an editor only.
- What is the position of a group? Answer: its place in the list `groups`, with the buttons Up and Down. Not chosen: a text for the stance of the group, and both.
- How does the operator pick the colour of a group? Answer: from a fixed set of 8 colours, stored as the name. Not chosen: any colour.
- Build it now as described in the plan? Answer: yes.

The agent chose these details and posted them in the plan, and the owner confirmed the plan: the server refuses to delete a dispute while a group names it; the page shows a group with an unknown dispute among the other groups; a name has at most 200 characters, and a description at most 1,000.

Boundary and pattern: `index/disputes.py` owns `disputes.json`, and `index/people_groups.py` owns the keys of a group. `serve/groups.py` owns the routes under `/api/groups` and `/api/disputes`, and each answers a status and a body that `serve/http.py` turns into a response. `index/overview.py` reads both documents and the index. The page counts nothing itself.

- security: the listener of [ADR-0014](../adr/ADR-0014.md) is unchanged. A body is bounded by `_MAX_BODY` of `serve/http.py`, a name by 200 characters, and a description by 1,000. No secret and no command.
- privacy: `disputes.json` holds names of disputes that the operator writes, in the archive. No log line and no export. The message that refuses a delete names groups, and only the browser of the operator sees it.
- ux-ui-design: the operator sorts groups into sides of a dispute. The empty case shows "No dispute exists." and the Overview as before. The error case shows the message of the server. Each control is a button, a select, or a field with a label. A colour is never the only mark of a group. German and English.
- api-design: eight routes change one thing each, answer 200 with the groups, 400 for a refused change, 404 for an unknown route or a missing `people.json`, and 409 for a file that is not readable JSON or an undo that no longer fits.
- observability: no new start line and no new log line. A failure reaches the page as a message of the server.
- performance: each request reads `people.json` and `disputes.json` once. The Overview counts in the index as before.

## Develop

`index/disputes.py` reads and writes `disputes.json`. `index/people_groups.py` gained the keys `dispute`, `colour`, and `description` of a group, the move of a group, and `COLOURS`. `serve/groups.py` took the routes under `/api/groups` from `serve/http.py` and added the routes under `/api/disputes` and four group routes. `index/overview.py` returns `disputes`, and each group holds its dispute, its colour, and its description. The page Groups gained the section Disputes and the controls of each group, and the page Overview shows each dispute with its sides. [ADR-0018](../adr/ADR-0018.md) is new, and [ADR-0016](../adr/ADR-0016.md) holds the new keys. The language skills were `r-python` and `r-node`. Five tests of `tests/test_serve_groups.py` and one keyboard test of the page Groups changed, because each answer now holds the new keys and the page has new controls. The agent wrote the server and the page before their tests. Row [W-36](../ROADMAP.md#w-36) holds the question that the slice found: a group name is unique across all disputes.

## Review

Six gates passed: 6,043 pytest and 76 Vitest tests. Diff coverage: Python 99%, page 100%. The gates ran in an image with lxml 6.1.1 of `uv.lock`. The image of `make setup` installed lxml 6.2.0, with which 7 tests that read a `.docx` file fail on `main` too: row [W-37](../ROADMAP.md#w-37).

The agent drove both pages in Chromium on a generated archive with 116 units, 4 people, 3 groups, and 2 disputes. It created the disputes, chose the dispute and the colour of each group, moved a group up, and tried to delete a dispute that two groups name; the server refused with the two group names. A phone width of 390 pixels cut the table of a group in "Other groups"; the grid in `ui/src/styles.css` now takes `min(20rem, 100%)`. Not run: host targets.

- security: no new listener, no secret, no command. Each new value has a bound on type and size.
- privacy: no log line and no export. The refusal of a delete names groups to the operator only.
- ux-ui-design: each new control has a label, focus stays visible, and a colour stands beside the name of its group. The colours were chosen for a contrast of at least 3 to 1; the agent did not measure them with a tool.
- api-design: 9 new routes, each with one change, and the status codes of the plan.
- observability: no new start line or log line.
- performance: each request reads `people.json` and `disputes.json` once.

Finding outside this slice: on the generated archive, each member that is a chat display name counts 0 records on the Overview. The agent did not look for the cause.

## Release

Ships with the merge of the pull request by the owner.
