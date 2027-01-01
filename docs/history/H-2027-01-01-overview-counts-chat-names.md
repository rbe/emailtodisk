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

- security: does not apply, no listener, command, or secret changes. The values of the filters stay bound parameters.
- privacy: no new data leaves the archive. A person filter shows more records of the same person, which the operator joined.
- ux-ui-design: no control changes. The link of a member now opens a page with the records that the member counts.
- api-design: no route, field, or status changes. The version in `shared/openapi.json` is 0.16.1.
- observability: the note that a name names several people counts a person and its chat people as one.
- performance: 50 members in an index with 2,000 chat people take 0.11 s in a synthetic run of the reviewer. No gain is claimed.
- rules: each new test names [ADR-0008](../adr/ADR-0008.md) or [ADR-0016](../adr/ADR-0016.md). `index/accepted_names.py` is the only place of the join, as the boundary says.
- gates: `editorconfig`, `format`, `lint`, `test`, and `coverage` passed with `TOOLS=host`. `integration` passed with `Skipped tests: unknown`, because no runner named a result.
- skipped tests: 33 of `test`, and none proves an id of this change. 27 need a local model (`--run-model`), 4 need Tesseract (`--run-ocr`), 1 needs whisper.cpp (`--run-asr`), and 1 finds no flat shape in the prompt example (`tests/test_verify_strict.py`).
- tests of ADRs: [ADR-0015](../adr/ADR-0015.md) and [ADR-0017](../adr/ADR-0017.md) have no test. Both are rules about how to work.
- finding, fixed: the first version joined only on the Overview, and `query --person` found other records than the member counts.
- finding, fixed: [ADR-0016](../adr/ADR-0016.md) and the guide for groups did not say what a chat name counts.
- finding, fixed: a test of the group filter ran no query. The tests now ask `/api/query` and `/api/timeline`.
- plan: proven: a member counts its accepted name in each conversation, `test_a_member_counts_the_records_of_its_chat_name_in_each_conversation`.
- plan: proven: an alias counts as the name does, `test_a_member_counts_a_chat_name_that_is_one_of_its_aliases`.
- plan: proven: a name of two people joins neither, `test_a_chat_name_that_two_people_claim_counts_for_neither`.
- plan: proven: a record of two members counts once, `test_a_group_counts_a_record_of_two_chat_members_once`.
- plan: proven: the group and the person filters find the same records, `test_the_query_finds_the_records_of_a_chat_member`, `test_the_sender_filter_finds_an_accepted_name_in_each_chat`, and `test_the_timeline_finds_what_a_chat_member_said`.
- plan: proven: a member that the index does not hold stays `not_indexed`, `test_a_member_states_why_it_has_no_count`.
- regression: test_a_member_counts_the_records_of_its_chat_name_in_each_conversation failed on the old code.
- left alone: the list of the most recorded people shows a chat name once for each conversation, as decided before.
