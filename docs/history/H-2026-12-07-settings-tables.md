---
id: H-2026-12-07-settings-tables
title: Read config.json and the environment from tables
status: closed
adrs: [ADR-0010]
skills: [r-develop, r-review, r-python]
roadmap: [W-43]
proposals: []
---

# Read config.json and the environment from tables

## Plan

`r-plan` was not invoked. The owner wrote "Continue" on 7 December 2026 after the merge of W-41. This is the third medium refactor of the simplify review of 6 December 2026: each setting is written in 5 places in `settings.py`. W-42 is the first refactor; the second waits for it, because both change `index/query.py`.

## Develop

`_config_layer` reads every key of `_default_layer` from its section, plus `imap.folder`, and the flat keys from `_LEGACY_FLAT_CONFIG`. The three keys `imap.folders`, `imap.label` and `imap.accounts` were written twice; now once. `_env_layer` reads `_ENV_SETTINGS`, one row per variable with its layer key and its reader. `_KNOWN_ENV_VARS` and `_LEGACY_FLAT_CONFIG_KEYS` come from those tables. `_default_layer` and `_layer_to_settings` keep their form. A script compared the old and new layers, warnings and known keys on 4 config files and 10 variables: all the same. Language skill: r-python. `r-review` runs the gates.

## Review

`make gates TOOLS=host` passed on 7 December 2026: editorconfig, format, lint, test (6052 passed, 31 skipped, 4 xfailed), integration, and coverage. No gate was skipped. python: the change follows r-python. security: `PASSWORD` and `IMAP_PASS` are still never read, and `allow_remote_providers` still only warns. No finding.

## Release

Not invoked yet.
