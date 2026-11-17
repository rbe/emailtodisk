---
name: review
description: >-
  Check a change before it is called done: run the instruments yourself,
  re-check what an agent reported, read the diff against the invariants and
  the record, and say plainly what could not be confirmed. Use after every
  module, on any subagent's "done" or "all tests pass", before a commit, and
  when asked to review a diff or audit the docs against the code.
---

A claim without a run behind it is not a result. "Fixed", "passes", "faster"
and "improved" are hypotheses until measured — and green suites in this
project have twice covered real breakage
([why this skill exists](../../memory/verify-agent-claims-independently.md)).

## 1. Run it yourself

- `make test`, **alone** — never chained with a probe or experiment: a probe
  that crashes behind a green suite reports the whole call as failed. Report
  the counts, not "green".
- Check that each new test **fails without the change** (`git stash` the
  source half, run the test, restore).
- Exercise the behaviour end to end on `make testdata` → `.bench/mailbox/`,
  not just the unit under test, with free commands (`CLAUDE.md` says which are
  free and which of those write; point the writers at `.bench/`).
- Look for the input the fixtures do not cover — the shape the real data has.

## 2. The instruments

| instrument | answers |
|---|---|
| `make test` | the hermetic suite; it must stay hermetic and stay fast |
| `make test-model` | the **fact tests** (`extraction_facts`): does a known-correct fixture still pass — needs a local model |
| `make test-relations` | `relation_facts`: does tier 3 confirm an answer it is known to be looking at — needs a local model |
| `make test-ocr` | real Tesseract over a rendered page — needs Tesseract and its `osd` data |
| `scripts/bench_prompt.py` | *what* the model extracts, as a distribution, over about 22 analysed units — via [`bench-a-change`](../bench-a-change/SKILL.md). Two arms: `--src DIR` measures another checkout's package with this corpus (the recommended route); the diff splits shared fixtures from new ones, auto-diffs against the newest record of the same mode and source, and records response sizes (`responses`). `--relate fixtures` or `--relate FILE` measures `relate`'s adjudicator alone; `--dump-reply-edges ARCHIVE` writes the pairs for it from the index, read-only |
| `corpus budget` | schema, context, token cap, timeout and machine agree — one short model call (`--no-measure` skips it) |
| `corpus report` | coverage and verification over stored analyses; writes nothing |
| `corpus reverify` | re-checks stored records with no model call and **rewrites** each `analysis.json` whose verification changed — `.bench/` only |
| `corpus summarize --explain N --unit FOLDER` | why a unit produced what it did |

Before judging a malformed or slow model result, read
[`docs/backends.md`](../../../docs/backends.md): `enable_thinking` silently
cancels constrained decoding on one backend and looks like a quality problem.

When the question is about measurement: **baseline first**, both arms in the
same session, the distribution rather than pass/fail, and a stated reason for
the sample size.

## 3. Re-check another agent

- Run the thing rather than reading the summary.
- Cross-check agents' reports against each other — a contradiction between
  two agents is the highest-value signal available.
- Confirm the agent stayed inside its **Scope** (`.claude/agents/`) and
  touched no file outside it.

## 4. Read the diff

- The invariants in [`develop`](../develop/SKILL.md#invariants-that-are-easy-to-break),
  one by one, against what changed.
- The local-only gate: no new path opens it; nothing retries hosted; a remote
  computation records where it ran.
- A flag that parses but does nothing; a second copy of a registry, list or
  rule.
- A path printed raw instead of through `shown_path`; vocabulary that is not
  domain-neutral.
- A check weakened to get green — a loosened assertion, a skipped test, a
  removed guard. That is a finding, not a fix.

## 5. Read the record

Run [`wave-doc`](../wave-doc/SKILL.md#before-you-call-it-done)'s
**Before you call it done** against the change. When auditing the docs as a
whole, check each statement a page makes about the code against the code —
commands and flags against `cli.build_parser()`, constants against their
definitions — and treat a page that describes a world the code no longer is
as a defect.

## Report

What you confirmed and how; what you could **not** confirm, as plainly. A
defect goes to the pipeline-agent as a [`defect-report`](../defect-report/SKILL.md);
a measured result goes to the record via `wave-doc`. The reviewer does not fix
what it finds in someone else's change.
