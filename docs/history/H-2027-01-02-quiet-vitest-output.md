---
id: H-2027-01-02-quiet-vitest-output
title: Quiet output of Vitest
adrs: []
skills: [r-plan, r-develop, r-node, r-shell, r-review]
roadmap: []
proposals: []
---

# Quiet output of Vitest

## Plan

The Vitest runs print only failed tests and the totals, and `build/test-results/vitest.xml` holds every test with its console output. Out of scope: the output of other test tools, and the tests themselves.

- size: small, because the change touches 2 files and fewer than 50 lines.

## Develop

The three Vitest runs of the browser page take `VITEST_ARGS` of `node.mk`, and the run with coverage also takes `VITEST_COVERAGE_ARGS`. `VITEST_REPORT` names a file in the `build/` folder of the repository, because Vitest starts in `ui/`. The coverage report moves from `ui/coverage` to `build/coverage/ui`, which CI uploads.

- Decided: nothing without the owner.

## Review

- security: no secret, no listener, and no new input in the diff.
- privacy: the console output of passed tests goes from the job log to a file that CI keeps for one day.
- ux-ui-design: does not apply, no screen changes.
- api-design: does not apply, no route and no library interface changes.
- observability: a failed test still prints its name, its error, and its console output.
- performance: does not apply, no hot path changes.
- gates: not run on this machine, because its tool image does not build here. CI runs all six gates. The three Vitest commands, Prettier, and ESLint ran here and passed.
- Findings of the reviewer, corrected: CI did not upload the coverage of each file from `ui/coverage`. The report that proved the plan was overwritten by a later run with no test, so the run was repeated.
- plan: proven: only failed tests and the totals are printed, and the report holds every test, the commands above and the files they wrote.
- regression: none, this change fixes no fault.
