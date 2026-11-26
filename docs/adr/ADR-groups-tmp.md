---
id: ADR-0015
title: Groups of people are the key groups of people.json
status: Accepted
adrs: [ADR-0008, ADR-0009, ADR-0014]
skills: [r-python, r-node, r-api-design, r-ux-ui-design, r-privacy, r-develop, r-review]
roadmap: [W-23]
proposals: [P-9]
supersedes: []
---

# Groups of people are the key groups of people.json

A group is a name that the operator chooses, with the people that the operator puts into it. The reader sees the sides of a dispute and their supporters as groups.

## Rule

File format:

- `people.json` holds the key `groups`. Its value is a list. Each item is an object with the key `name`, a string, and the key `members`, a list of strings.
- A member is the `name` of an entry of the key `people`. The server compares two names with `normalise` of `index/people.py`.
- A group name is unique. The server refuses an empty name and a second group of the same name.
- A person can be in several groups, and in none.
- The order of the list `groups` is the order in which the browser shows the groups. A new group goes to the end.
- `corpus people --draft` keeps the key `groups` when it writes the file.

Writes:

- The browser puts a person into a group only when `people` holds the person and the entry is not an unedited stub, as `is_unedited_stub` of `index/people_draft.py` says.
- A write of the browser that renames or merges a person renames the member in each group in the same write. A write that removes a person from `people` removes the member from each group.
- The routes `POST /api/groups/create`, `/api/groups/rename`, `/api/groups/delete`, and `/api/groups/member` each change one thing. Each answers with the groups and with an undo of `index/people_undo.py`. `POST /api/groups/undo` takes that undo back.
- A write that the server refuses answers 400 with a message that names the reason, and changes no file.

Reads:

- The index does not hold the groups. The server reads them from `people.json` for each request. A change of a group needs no run of `corpus index`.
- A change of a group does not make the server say that `people.json` changed after the index was built. The digest of `index/freshness.py` covers the file with no key `groups`, as `write_people_document` writes it. A file with no key `groups` is covered by its bytes.
- `GET /api/groups` returns the groups and the people that can be members. It reads no index.
- `GET /api/overview` returns `groups`, `people_in_no_group`, and `groups_problem`. `people_in_no_group` holds at most 10 people, none of them a member. `groups_problem` is empty, or it is the message for a `people.json` that is not readable JSON. A group counts a record once, also when the record mentions two members. A person counts the records as `people` of that route counts them.
- A member that names no entry of `people` stays in the file. The server returns it with the state `unknown` and counts nothing for it. A member that the index does not hold yet has the state `not_indexed`.

Page:

- The page Groups is at `/groups`. The server serves the React page of [ADR-0014](ADR-0014.md) there.
- The page asks the reader to confirm before it deletes a group.

## Why

The owner answered these questions on 26 November 2026:

- The groups are a key of `people.json`. Not chosen: a file `groups.json`, and a field `groups` on each person. One file means that a rename of a person and the change of the group are one write, and the undo of `people.json` covers both.
- The operator edits the groups with controls on the React page. Not chosen: the operator writes the key in an editor only, and options of `corpus people`.
- A person can be in several groups. Not chosen: one group at most.
- Only a person of `people.json` can be a member. Not chosen: each person of the index. A chat display name in `people.json` joins the people of that name in each conversation, so a click for a group must not add a person to `people.json`.
- The controls are on a page of their own. Not chosen: controls on the page Overview.

A group is the choice of the operator and not a result of the analysis, so the index, which is derived, does not hold it.

Out of scope: a colour for a group, a position that the operator chooses, groups on the timeline and in the query, and options for groups in `corpus people`.
