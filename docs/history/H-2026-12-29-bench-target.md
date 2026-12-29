---
id: H-2026-12-29-bench-target
title: The prompt benchmark runs in the tool image
status: open
adrs: [ADR-0001, ADR-0002, ADR-0007]
skills: [corpus-measure, corpus-pipeline, r-develop, r-python, r-record, r-review, r-shell]
roadmap: [W-12]
proposals: [P-2]
---

# The prompt benchmark runs in the tool image

## Plan

`r-plan` was not invoked: the owner has no `uv` on the machine, and no target ran `scripts/bench_prompt.py`. This change takes the benchmark and two fixtures from pull request 136, without its new prompts.

## Develop

python and shell: the language skills. `make bench ARGS="--label NAME"` measures the prompts of the checkout in the tool image. `BASE=COMMIT` measures the `src/` of that commit with the fixtures of the checkout, so a second checkout is not necessary. The container gets the same settings of the model server as `make test-model`. The image has no Git, so Make passes the commit that the record names.

Two fixtures are new: a private chat, and a payment without a signature. No prompt changes, so no stored analysis becomes stale. [P-2](../proposals/P-2.md) holds the result of the measurement.

A promised refund is right as a `payment` or as a `commitment`, by the decision of the owner. As a `payment` it still needs the correct direction and state.

The owner ran `make bench` with and without `BASE` in Podman on a Mac with oMLX. `r-review` runs the gates.

## Review

`make gates TOOLS=host` passed on the last commit of the change, with no gate skipped. The check agents and `r-reviewer` were not started: the author read the diff alone.

security: `BASE` goes only to Git, which must resolve it to a commit. privacy: the benchmark sends invented messages to the model server that `config.json` names. ux-ui-design: does not apply, no screen. api-design: does not apply, no route. observability: the record names the measured commit. performance: does not apply.
