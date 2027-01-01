---
id: H-2027-01-01-overview-counts-chat-names
title: A group member counts the records of its chat name in each conversation
adrs: [ADR-0008, ADR-0009, ADR-0016]
skills: [r-plan, r-develop, r-review, r-python]
roadmap: [W-38]
proposals: []
---

# A group member counts the records of its chat name in each conversation

## Plan

A person of `people.json` has the records of its accepted name in each conversation: as a member on the page Overview, in the group filter, and in the person filters of the query and the timeline. Out of scope: the list of the most recorded people, which shows a chat name once for each conversation, and a change of the index.

The owner wrote on 1 January 2027: "Fix-W38." The rule is in [ADR-0008](../adr/ADR-0008.md): `people.json` joins the people of one name across conversations when the operator accepts that name.

- size: normal, because the change touches more than 3 files with the version.
- rule change: [ADR-0016](../adr/ADR-0016.md): "Fix-W38.", 2027-01-01.
- boundary: the new module `index/accepted_names.py` decides which chat people an accepted name joins. `index/overview.py` and `index/query.py` ask it when they read. The index and `people.json` do not change, so the owner needs no new run of `corpus index`.
- Edge cases: an alias counts as the name does. A spelling that `people.json` gives to two people joins neither, because [ADR-0008](../adr/ADR-0008.md) does not apply an ambiguous spelling. A record that mentions two members counts once for the group. A member that the index does not hold yet stays `not_indexed`.
- Declined: a join of the identities in `index/people.py`, because it changes who each mention names in the whole index and needs a new index.
- security: no listener, no secret. privacy: no new personal data is shown, the names are on the page already. ux-ui-design: the numbers change, no control changes. api-design: `GET /api/overview` keeps its form. observability: no message. performance: a person filter reads the people with a conversation once more, and only when `people.json` gives the person a name.

## Develop

- `with_chat_people` adds the chat people to the people that a name finds. The Overview used only the identity of `people.json`, and `query --person` found a chat only by the spelling of the chat. Both now give the same records, as [ADR-0009](../adr/ADR-0009.md) says. The note that a name names several people counts a person and its chat people as one.
- The tests are in `tests/test_serve_groups.py`. `r-python` applied.
- The version is 0.16.1, because the fix changes what the page and the query show. `docs/groups-guide.de.md` has the counting rule.
- Missed check: no test of a group had a member without a mail address. The new tests have one.
- Decided: the join also holds for `--person`, `--sender`, `--recipient`, `--said-by`, `--said-to`, `--about`, the timeline, and the chronology, because [ADR-0009](../adr/ADR-0009.md) says that a person counts the records that `query --person` selects. If wrong: these filters show more chat records than the owner expects.

## Review

Not invoked yet.
