---
id: H-2026-12-27-remove-prose-strategy
title: Remove the free-text strategy "prose" of summarize
status: open
adrs: [ADR-0007, ADR-0010]
skills: [corpus-pipeline, r-develop, r-python, r-record, r-review]
roadmap: []
proposals: []
---

# Remove the free-text strategy "prose" of summarize

## Plan

`r-plan` was not invoked: on 2026-12-27 the owner chose to remove the strategy. It wrote one free text for each unit, with no events, no tasks and no checked quotes, and the last runs did not use it.

## Develop

python: the language skill. `ProseAnalyzer`, its two prompt files, the option `--strategy`, the setting `analysis.strategy` and the registry of analyzers are gone, because one analyzer is left. A `config.json` that still has the key gets the warning about unknown keys, and the run starts.

A stored analysis with the strategy `prose` stays readable: `render`, `correct`, the index and the browser page keep their rule for it. `summarize --redo-changed-prompt` makes typed records from it. `prompt_id` does not change, so no other analysis becomes stale. Tests that used the strategy only as a cheap model answer now use the typed answer. `r-review` runs the gates.

## Review

`make gates TOOLS=host` passed on the commit of the change, with no gate skipped. The check agents and `r-reviewer` were not started: the author read the diff alone. The three changed lines without coverage are in tests that need a running model.

security, privacy: nothing new is stored or sent. ux-ui-design: no screen changed. api-design: the option `--strategy`, the key `analysis.strategy`, and the variable `EMAIL_TO_DISK_ANALYSIS_STRATEGY` are gone. observability: the warning about unknown keys names the old key. performance: no change.
