---
name: develop
description: >-
  Build one module of agreed work — code and the tests that prove it — inside
  this pipeline's invariants, then record it. Use when implementing a planned
  module, fixing a filed bug, or writing or changing tests under tests/; for
  anything under src/email_to_disk/, the Makefile or scripts/.
---

One module at a time, each landing green with its record. If the module was
not planned and the change is more than a local fix, go back to
[`plan`](../plan/SKILL.md) first.

## Before you edit

1. The hard rules in `CLAUDE.md` bind you whether or not the task repeats
   them — above all the do-not-run list and the local-only gate. Before
   touching anything under `llm/`, read
   [the local-only constraint](../../memory/local-only-processing-constraint.md).
2. Read the [reference](reference.md) section for the area: staleness,
   index/query semantics, time, people, prompts.
3. Read the `docs/waves/` entry and `docs/bugs/<area>.md` for the area, so a
   known defect is not "found" again and a deliberate choice is not undone.
4. Adding, renaming or retiring a file the pipeline reads or writes:
   [`docs/artifacts.md`](../../../docs/artifacts.md) first.
5. Changing a prompt, the extraction schema, the model or decoding settings:
   stop and use [`bench-a-change`](../bench-a-change/SKILL.md) — the baseline is
   taken before the edit or never.

## Invariants that are easy to break

- Stages take one **frozen** `PipelineSettings`. Do not thread ad-hoc
  parameters past it.
- Commands come from the single `cli.COMMANDS` registry in `cli.py`. A new
  command is a registry entry, not a new entry point — and a flag that parses
  but does nothing is the defect that produced `--only`.
- Acquisition writes **analysis units**: a folder plus `unit_metadata.json`.
  All four acquisition commands (`import-imap`, `import-files`, `import-chat`,
  `import-url`) must agree on that shape.
- There are exactly **four staleness axes**: `--redo-before`,
  `--redo-changed-sources`, `--redo-changed-prompt`, `--redo-changed-model`.
  `--only-kind` is not a fifth — it narrows what `--force` may touch.
- Editing a file under `src/email_to_disk/prompts/` changes `prompt_id`, which
  stale-marks **every** stored analysis.
- **What writes `analysis.json` reads it raw; what shows records reads it
  reviewed.** A new reader picks a side in `tests/test_review.py`.
- Days belong to the declared `time_zone`, never the machine's.
- No `urllib.request.urlopen` on a provider call site; the gate checks the host
  *and* the hop. A local failure never retries hosted.
- A path printed for the operator goes through `archive.display.shown_path`; a
  stored path through `ArchiveStorage.relative_to_root` (`CLAUDE.md`, Style).
- Domain-neutral vocabulary in names, docstrings and defaults.

## Writing the tests

The suite is the project's guarantee that nothing leaves the machine and
nothing touches real mail. A test that weakens either is a defect, however
green.

- **Hermetic, unconditionally.** No network, IMAP, model, Keychain or real
  config. Use `settings_for(root, **overrides)` from `tests/conftest.py` — it
  resolves with `config_file=None` and an empty `env` — and the
  `synthetic_mailbox` fixture, or the generators in `tests/fixtures/`
  (`mailbox.py`, `chat.py`, `directory.py`, `documents.py`, …). A fetch is
  injected, or served on 127.0.0.1 behind a resolver table and a guard that
  refuses any other connection (see `tests/test_import_url_hosts.py`).
- **Write the test first, and watch it fail** without the fix. A test that
  passes on the old code proves nothing; say in the report that you saw it
  fail.
- **Test the behaviour the owner needs, not the unit you wrote.** The
  `<meta>` case — every HTML fixture omitted the element that broke the
  feature — is why: add the fixture shape the real input has.
- **No machine-zone dependence.** The suite does not pin `TZ`; a test that
  depends on the machine's zone is a bug. Pin a zone explicitly where the test
  is about zones.
- **Model and OCR tests are opt-in**, marked `extraction_facts`,
  `relation_facts` or `ocr` and skipped without `--run-model` / `--run-ocr`.
  The fact corpus (`tests/fixtures/corpus.py`, `expectations.py`) and the
  tests over it belong to the verify-agent.
- **A docs count is a test.** `tests/test_bugs_tally.py` recounts the bug
  tracker; `tests/test_cli.py` holds the command surface to `cli.COMMANDS`.
- Commands: [`README.md` → Development](../../../README.md#development) and
  `make help`. Run `make test` on its own, never chained with a probe.

## Editing and committing

- Edit `src/` and `docs/` with Edit or Write. A `PreToolUse` hook refuses a
  Python heredoc that rewrites them.
- Develop against `.bench/mailbox/` or the fixtures — `CLAUDE.md`'s first hard
  rule.
- Stage the paths you changed, by name —
  [why](../../memory/never-stage-the-whole-working-copy.md); a hook refuses the
  bare forms.

## Done means

1. `make test` green, run by you, and the new test seen failing without the
   change.
2. The record updated in the same change, with [`wave-doc`](../wave-doc/SKILL.md).
3. A report that says what you changed and what you did **not** verify —
   then [`review`](../review/SKILL.md), by someone other than the author when
   the work was delegated.
