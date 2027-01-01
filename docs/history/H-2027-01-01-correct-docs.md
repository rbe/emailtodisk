---
id: H-2027-01-01-correct-docs
title: The documents say what the code does
adrs: [ADR-0002, ADR-0003, ADR-0006, ADR-0009]
skills: [r-plan, r-develop, r-review]
roadmap: []
proposals: []
---

# The documents say what the code does

## Plan

README, `UPDATING_ARCHIVE.md`, `docs/artifacts.md`, four ADRs, one proposal, four roadmap rows, and the reference of the project skill `corpus-pipeline` say again what the code of `main` at `0b4b441` does. Out of scope: each change of code or behaviour, the fix of [W-38](../roadmap/W-38.md), and the links of `docs/artifacts.md` and `docs/backends.md` to the old board, which `docs/README.md` explains.

The owner read the report of the differences on 1 January 2027 and answered: "Correct docs".

- size: normal, because the change corrects the words of rules in force.
- boundary: only documents change. The code is the source for each corrected fact, and no test and no module changes.
- rule change: [ADR-0002](../adr/ADR-0002.md), [ADR-0003](../adr/ADR-0003.md), [ADR-0009](../adr/ADR-0009.md): "Correct docs", 2027-01-01.
- security: no listener, no secret. privacy: no personal data. ux-ui-design: no screen. api-design: no route changes. observability: no message. performance: no claim of a gain.

[ADR-0003](../adr/ADR-0003.md) also says that a module holds no word list. The stop words break that rule. The owner set it on 7 December 2026, so this change keeps the rule, and the row [W-2027-01-01-5e9](../roadmap/W-2027-01-01-5e9.md) asks the owner.

## Develop

- README: the first `config.json` no longer names `llm.model`, which `corpus` ignores. The folders `signal/` and `messages/`, the mounts of the container, and the limit for word lists in the container are there. The count of 36 settings is gone, because it was wrong and would be wrong again.
- `UPDATING_ARCHIVE.md` and `docs/artifacts.md`: the index has version 21, and `index` builds it in `TMPDIR`.
- [ADR-0002](../adr/ADR-0002.md) names `upgrade`. [ADR-0003](../adr/ADR-0003.md) names the five modules at the package root. [ADR-0006](../adr/ADR-0006.md) says since when `.mkv` and `.webm` are read. [ADR-0009](../adr/ADR-0009.md) names `APP_PAGES` in place of three paths.
- [W-38](../roadmap/W-38.md) has its cause and a reproduction, which the agent ran. [W-2026-12-27-b36](../roadmap/W-2026-12-27-b36.md) loses item 4, which pull request 142 fixed. [W-2026-12-27-cw4](../roadmap/W-2026-12-27-cw4.md) and [W-2026-12-14-sux](../roadmap/W-2026-12-14-sux.md) state what is left. [P-1](../proposals/P-1.md) has the size of `query.py` of today.
- Decided: nothing without the owner.

## Review

Not invoked yet.
