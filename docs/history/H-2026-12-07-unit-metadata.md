---
id: H-2026-12-07-unit-metadata
title: Typed unit metadata, the unit kind webpage, and corpus upgrade
status: closed
adrs: [ADR-0005, ADR-0010, ADR-0003]
skills: [r-develop, r-review, r-python]
roadmap: [W-53]
proposals: [P-11]
---

# Typed unit metadata, the unit kind webpage, and corpus upgrade

## Plan

[P-11](../proposals/P-11.md) planned the row. The owner decided on 7 December 2026: a fetched page is the kind `webpage` on disk, older pages are rewritten once, and the new command `corpus upgrade` does it. The owner asked the same day to build W-53 to [W-58](../ROADMAP.md#w-58).

## Develop

`archive/units.py`: `UnitKind.WEBPAGE`, `FILE_KINDS`, frozen `UnitMetadata` (kind, whether recorded, conversation, fingerprint, platform, source URL and path, raw dict), public `read_unit_kind`. `ArchiveStorage.read_metadata` returns it. `import-url` writes `kind: webpage`. The 8 private imports of `_read_unit_kind` and 4 string comparisons of `kind` use the reader. Attribution reads a page only for `webpage`; nest files it as a document; `--source-kind` takes every kind. `archive/upgrade.py` is `corpus upgrade [--dry-run]`. `INDEX_VERSION` is 21. Not moved: about 60 other `dict` reads. Language skill: r-python.

## Review

`make gates TOOLS=host` passed on 7 December 2026: editorconfig, format, lint, test (6050 passed, 31 skipped, 4 xfailed), integration, and coverage. No gate was skipped. Seven tests changed only the pinned index version 20 to 21; three fixtures of a fetched page now say `kind: webpage`. python: follows r-python. security: no listener, no secret, no network. privacy: `upgrade` prints archive-relative paths only. performance: `upgrade` reads each `unit_metadata.json` once. observability: `upgrade` names each unit and says when nothing is left. api-design: not HTTP; `archive.units` exports `UnitMetadata`, `read_unit_kind`, `FILE_KINDS`. ux-ui: the classic page labels a web page. No finding.

## Release

Not invoked yet.
