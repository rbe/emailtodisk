---
id: H-2027-01-02-regelwerk-in-comments
title: Two comments name Regelwerk
adrs: []
skills: [r-plan, r-record, r-develop, r-python, r-review]
roadmap: []
proposals: []
---

# Two comments name Regelwerk

## Plan

No comment in `src/` or `tests/` uses the old name RalfSkills, and the comment on the port names only contract rule 8, because Regelwerk no longer lists the ports of projects. Out of scope: texts about past decisions, which keep the old name.

- size: small, because the change touches 2 comment lines in 2 files.

## Develop

One comment in `src/email_to_disk/serve/subsystem.py` and one in `tests/test_container_settings.py` changed. No code and no behaviour changed, so there is no new test, and the version stays. `r-python` covers both files.

- Decided: nothing without the owner.

## Review

- security: no secret, no listener, and no input changes. The port keeps its value.
- privacy, ux-ui-design, api-design, observability, performance: do not apply, only comments change.
- gates: `editorconfig`, `format`, `lint`, `test`, and `coverage` passed with `TOOLS=host`. `integration` passed with `Skipped tests: unknown`, because its command runs no test here.
- skipped tests: 33 of `test`. None proves an id of this change, because the change has none.
- reviewer: the agent `r-reviewer` was not available in this session, so the author of the change read the diff.
- plan: proven: no comment in `src/` or `tests/` uses the old name, `grep -rni ralfskills src tests` finds nothing.
- plan: proven: the comment on the port names only contract rule 8, `src/email_to_disk/serve/subsystem.py`.
- regression: none, this change fixes no fault.
