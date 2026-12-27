---
id: H-2026-12-27-bench-target
title: The prompt benchmark runs in the tool image
status: open
adrs: [ADR-0001, ADR-0007]
skills: [corpus-measure, corpus-pipeline, r-develop, r-python, r-record, r-review, r-shell]
roadmap: []
proposals: []
---

# The prompt benchmark runs in the tool image

## Plan

`r-plan` was not invoked: the owner has no `uv` on the machine and must measure this change with the model of the archive before the merge. No target ran `scripts/bench_prompt.py`.

## Develop

python and shell: the language skills. `make bench ARGS="--label NAME"` measures the prompts of the checkout in the tool image. `BASE=COMMIT` measures the `src/` of that commit with the fixtures of the checkout, so a second checkout is not necessary. The container gets the same settings of the model server as `make test-model`. The image has no Git, so Make passes the commit that the record names.

Checked in Podman on Linux with Gemma 4 E4B: `BASE=origin/main` over the 12 relation pairs, `--list`, and `--compare`. The extraction started and asked the model, and was then stopped. Podman on a Mac was not available. `r-review` runs the gates.

## Review

`make gates TOOLS=host` passed on the last commit of the change, with no gate skipped. The check agents and `r-reviewer` were not started: the author read the diff alone.

security: `BASE` goes only to Git, which must resolve it to a commit. privacy: the benchmark sends invented messages to the model server that `config.json` names. ux-ui-design: does not apply, no screen. api-design: does not apply, no route. observability: the record names the measured commit. performance: does not apply.
