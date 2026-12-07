---
id: H-2026-12-07-query-spec-fields
title: QuerySpec field lists computed from field metadata
status: closed
adrs: [ADR-0008]
skills: [r-develop, r-review, r-python]
roadmap: [W-46]
proposals: []
---

# QuerySpec field lists computed from field metadata

## Plan

`r-plan` was not invoked. The owner wrote "Continue" on 7 December 2026 after the merge of W-41. That starts the medium refactors of the simplify review of 6 December 2026, in the order of the report. This is the second one: the field list of `QuerySpec` stood in about 10 places.

## Develop

Each field of `QuerySpec` in `index/query.py` now carries its facts in `dataclasses.field(metadata=...)`: its part (question, qualifier or setting), its command-line flag, and whether it is record-only, a row filter, or a date. `QUESTION_FIELDS`, `SAVED_FIELDS`, `LIST_FIELD_NAMES`, `_RECORD_ONLY_FLAGS`, `_DATE_FLAGS`, `_TIME_FLAGS` and the row filters are computed from these facts. `is_empty`, the new `holds_saved_field`, `spec_from_args`, `spec_to_payload`, `spec_from_payload` (`index/saved_queries.py`) and `_LIST_KEYS` (`serve/http.py`) read the computed lists. The argparse block in `cli.py` keeps its options and help texts; `tests/test_query_spec_fields.py` checks that each saved field is an option of `corpus query`. `test_every_command_dest_is_read` in `tests/test_cli.py` reads `getattr(args, "name")` calls in the source; it now also counts the `SAVED_FIELDS` names as read when a command calls `spec_from_args`, because that function reads them from the field list. A comparison script ran old and new code on 5000 random specs: the lists, `is_empty`, the payloads, and the specs from arguments and payloads were the same. Language skill: r-python. `r-review` runs the gates.

## Review

See the pull request.

## Release

Not invoked yet.
