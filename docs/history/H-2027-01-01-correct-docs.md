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

- security: does not apply, only documents change, and no example holds a secret.
- privacy: does not apply, no personal data is in the diff.
- ux-ui-design: does not apply, no screen changes.
- api-design: does not apply, no route, body, or export changes.
- observability: does not apply, no message changes.
- performance: does not apply, no code changes and no gain is claimed.
- rules: no test, no code, and no method changes. The diff holds only Markdown files, as the boundary says.
- gates: `editorconfig`, `format`, `lint`, `test`, and `coverage` passed with `TOOLS=host` after the last edit outside the board. `integration` passed with `Skipped tests: unknown`, because no runner named a result.
- skipped tests: 33 of `test`, and none proves an id of this change. 27 need a local model (`--run-model`), 4 need Tesseract (`--run-ocr`), 1 needs whisper.cpp (`--run-asr`), and 1 finds no flat shape in the prompt example (`tests/test_verify_strict.py`).
- tests of ADRs: [ADR-0015](../adr/ADR-0015.md) and [ADR-0017](../adr/ADR-0017.md) have no test. Both are rules about how to work.
- finding, fixed: the reference of `corpus-pipeline` named index version 17. It now points to `index/schema.py`.
- finding, fixed: README said that `analysis.prompt_dir` in `config.json` works for every run. In the container only the option works.
- finding, fixed: README left out the import folder in the list of what the container sees.
- plan: proven: README agrees with the launcher and the archive layout, `README.md`.
- plan: proven: the index version is 21 and the build runs in `TMPDIR`, `UPDATING_ARCHIVE.md` and `docs/artifacts.md`.
- plan: proven: four ADRs agree with the code, `docs/adr/ADR-0002.md`, `docs/adr/ADR-0003.md`, `docs/adr/ADR-0006.md`, and `docs/adr/ADR-0009.md`.
- plan: proven: the proposal has the size of `query.py` of today, `docs/proposals/P-1.md`.
- plan: proven: four roadmap rows state what is open, `docs/roadmap/W-38.md`, `docs/roadmap/W-2026-12-27-b36.md`, `docs/roadmap/W-2026-12-27-cw4.md`, and `docs/roadmap/W-2026-12-14-sux.md`.
- plan: proven: the reference of the project skill names no outdated version, `.claude/skills/corpus-pipeline/reference.md`.
- same rule: [ADR-0006](../adr/ADR-0006.md): only the text under "Why" changed.
- regression: none, this change fixes no fault.
- left alone: the fix of [W-38](../roadmap/W-38.md), the stop words in code, and the links to the old board.
