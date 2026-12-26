---
id: H-2026-12-26-prompt-dir-everywhere
title: Each prompt text is a file, and relate and translate take --prompt-dir
status: open
adrs: [ADR-0007, ADR-0010]
skills: [corpus-pipeline, r-develop, r-python, r-record, r-review]
roadmap: []
proposals: []
---

# Each prompt text is a file, and relate and translate take --prompt-dir

## Plan

`r-plan` was not invoked: on 2026-12-26 the owner accepted the proposal of the prompt review to move the two texts that Python held into files and to add `--prompt-dir` to `relate` and `translate`. The wording stays the same, so stored analyses stay valid.

## Develop

python: the language skill. `event_kinds.md` holds the definitions of the event kinds, and `analysis/event_kind_text.py` refuses a file that does not define each kind exactly once. `earlier_context.md` holds the wrapper of a carried block. `relate` and `translate` already read `analysis.prompt_dir`, so they only got the flag. `prompt_id` of the packaged prompt is `b2b5ef2251bf` before and after the change. `r-review` runs the gates.

## Review

Not invoked yet.
