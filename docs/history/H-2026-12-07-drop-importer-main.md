---
id: H-2026-12-07-drop-importer-main
title: Delete the second entry point of the chat importer
status: closed
adrs: [ADR-0010, ADR-0005]
skills: [r-develop, r-review, r-python]
roadmap: [W-55]
proposals: [P-11]
---

# Delete the second entry point of the chat importer

## Plan

The owner planned this row in [P-11](../proposals/P-11.md) and asked on 7 December 2026 to build the rows [W-53](../ROADMAP.md#w-53) to [W-58](../ROADMAP.md#w-58). `acquire/chat/importer.py` `main` built a second parser with both backfill flags, against [ADR-0010](../adr/ADR-0010.md). Only one test called it.

## Develop

`acquire/chat/importer.py` lost `main` and its `argparse` import. `tests/test_chat_media_lines.py` lost `test_the_module_entry_point_refuses_the_same`; `test_the_backfill_flag_is_refused_beside_an_import` checks the same refusals through `corpus import-chat`. Language skill: r-python.

## Review

`make gates TOOLS=host` passed on 7 December 2026: editorconfig, format, lint, test (6045 passed, 31 skipped, 4 xfailed), integration, and coverage. No gate was skipped. The suite has 1 test fewer than on main. python: the change follows r-python. security: no listener, no secret, one entry point fewer. privacy, performance, observability, ux-ui, api-design: no change. No finding.

## Release

Not invoked yet.
