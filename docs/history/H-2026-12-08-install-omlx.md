---
id: H-2026-12-08-install-omlx
title: A Make target installs oMLX with xgrammar
status: closed
adrs: [ADR-0013]
skills: [r-plan, r-develop, r-review, r-shell]
roadmap: [W-61]
proposals: []
---

# A Make target installs oMLX with xgrammar

## Plan

The owner asked on 8 December 2026 to document the installation of oMLX and to add the Make target `install-omlx`. The removed script `scripts/fix-omlx-xgrammar.sh` is not restored: the formula of the tap `jundot/omlx` repairs the xgrammar wheel in its `post_install` step. Question: what does the target do when oMLX is installed already? Answer of the owner: it installs nothing, tests xgrammar, and reports the result. Boundary: the target is a host recipe of the Makefile and calls only `brew` and the Python of the oMLX keg. security: no listener, no secret, the target runs `brew` with fixed arguments. privacy: no personal data. ux-ui-design: no screen. api-design: no API. observability: each branch prints one line, and a failed test exits non-zero with the two repair commands. performance: no data path.

## Develop

`install-omlx` in the `Makefile` runs `brew tap` and `brew install jundot/omlx/omlx --with-grammar` only when `brew list --formula omlx` fails. Then it compiles a JSON-schema grammar with the Python of the oMLX keg. [ADR-0013](../adr/ADR-0013.md) names the ninth host target and the tool `brew`. `CLAUDE.md`, `docs/pipeline-rules.md` and `README.md` say nine host targets. `README.md` has the section "Running the model on oMLX". Language skill: r-shell. The recipe ran with a fake `brew` in 3 cases: not installed, installed with a failing test, and no `brew`. It was not run on a Mac.

## Review

`make gates` passed: editorconfig, format, lint, test (6070 passed, 32 skipped), integration and coverage. The diff has no line with coverage data. `make links-check` passed. security: the recipe runs `brew` with fixed arguments and reads no input. privacy, ux-ui-design, api-design, performance: no part of the change. observability: each branch prints one line, and a failed xgrammar test exits non-zero. No test covers the recipe, because the image has no `brew` and [ADR-0013](../adr/ADR-0013.md) keeps host targets out of CI. No finding.

## Release

Not invoked yet.
