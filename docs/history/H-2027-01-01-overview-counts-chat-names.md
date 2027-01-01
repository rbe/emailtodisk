---
id: H-2027-01-01-overview-counts-chat-names
title: A group member counts the records of its chat name in each conversation
adrs: [ADR-0008, ADR-0016]
skills: [r-plan, r-develop, r-review, r-python]
roadmap: [W-38]
proposals: []
---

# A group member counts the records of its chat name in each conversation

## Plan

A member of a group that is a chat display name counts the records of that name in each conversation, on the page Overview and in the group filter of the query and the timeline. Out of scope: the list of the most recorded people, which shows a chat name once for each conversation, and a change of the index.

The owner wrote on 1 January 2027: "Fix-W38." The rule is in [ADR-0008](../adr/ADR-0008.md): `people.json` joins the people of one name across conversations when the operator accepts that name.

- size: normal, because the change touches more than 3 files with the version.
- boundary: `index/overview.py` decides which people of the index a member joins. `index/group_members.py` asks it. The index and `people.json` do not change, so the owner needs no new run of `corpus index`.
- Edge cases: an alias counts as the name does. A spelling that `people.json` gives to two people joins neither, because [ADR-0008](../adr/ADR-0008.md) does not apply an ambiguous spelling. A record that mentions two members counts once for the group. A member that the index does not hold yet stays `not_indexed`.
- Declined: a join of the identities in `index/people.py`, because it changes who each mention names in the whole index and needs a new index, and `query --person` already joins them when it reads.
- security: no listener, no secret. privacy: no new personal data is shown, the names are on the page already. ux-ui-design: the numbers change, no control changes. api-design: `GET /api/overview` keeps its form. observability: no message. performance: one more read of the people with a conversation for each request.

## Develop

- `chat_people` reads the chat people once for a request, and `group_member` joins them to a member. The group filter of the query and the timeline uses the same function, so it finds the same records.
- Five tests in `tests/test_serve_groups.py`. `r-python` applied.
- The version is 0.15.1, because the fix changes what the page shows. `docs/groups-guide.de.md` already describes this behaviour.
- Missed check: no test of a group had a member without a mail address. The new tests have one.
- Decided: nothing without the owner.

## Review

Not invoked yet.
