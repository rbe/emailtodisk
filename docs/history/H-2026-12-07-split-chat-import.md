---
id: H-2026-12-07-split-chat-import
title: run_chat_import split into named steps
status: closed
adrs: []
skills: [r-develop, r-review, r-python]
roadmap: [W-50]
proposals: []
---

# run_chat_import split into named steps

## Plan

`r-plan` was not invoked. The owner wrote "Continue" on 7 December 2026 after the merge of W-41. That starts the medium refactors of the simplify review of 6 December 2026. Refactor 5 splits large modules and functions in four pull requests. This is the third: `run_chat_import` in `acquire/chat/importer.py` had 491 lines.

## Develop

`run_chat_import` now calls fourteen named helpers in `acquire/chat/importer.py`, and its body is 145 lines where it was 491 including the docstring. The read steps are `_load_source_zone`, `_read_importable_conversation`, `_read_named_bursts`, `_resolve_threshold`, `_announce_segmentation` and `_pair_segments`, which returns a small `_Pairing` record. The guard steps are `_refresh_refused`, `_reparse_stops_import` and `_print_dry_run_plan`. The write steps are `_import_segments`, `_move_aside_unclaimed` and `_record_conversation_state`. The closing steps are `_print_import_summary` and `_print_media_notes`. Every printed message, its order, every early return and the order of side effects stay as before. Ruff format and ruff check pass, and the chat test files and the full suite pass.

## Review

See the pull request.

## Release

Not invoked yet.
