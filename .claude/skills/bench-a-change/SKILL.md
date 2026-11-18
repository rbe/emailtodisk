---
name: bench-a-change
description: >-
  Measure a prompt, schema or model change against the fact corpus instead of
  asserting it worked: baseline first, both arms in one session, distribution
  rather than pass/fail. Use before editing anything under
  src/email_to_disk/prompts/, before changing the extraction schema, model or
  decoding settings, and whenever a change is about *what the model extracts*
  rather than whether the code runs.
---

You are about to change something whose effect only shows up as a distribution.
Pass/fail is what the fact tests report; *how often, and into which kind* is what
the question is actually about, and reading the first as the second has cost this
project five squinting rounds on one prompt fix.

## Before you change anything

1. **Check whether it needs benching at all.** A change to control flow, I/O or
   rendering does not: run `make test`. This skill is for changes that alter what
   the model is asked or what it is allowed to answer — the prompts under
   `src/email_to_disk/prompts/`, the extraction JSON schema, the model, or
   decoding settings such as temperature, seed or `enable_thinking`.
2. **Take the baseline now, before the edit.** There is no way to reconstruct it
   afterwards, and an "improvement" with no before is a claim, not a result.

   ```
   uv run python scripts/bench_prompt.py --label before-<what-you-are-changing>
   ```

   It costs local inference over the fact corpus: about 22 analysed units at
   20-40 s each, 10-15 minutes a run. That is the price of the answer; do not
   skip it and diff against whatever record happens to be newest.

   **When the change is already made, or the before is another commit: `--src`.**
   `git worktree add ../before <commit>`, then
   `uv run python scripts/bench_prompt.py --src ../before/src --label before-X`.
   This is the recommended route for two arms: the old package is measured
   with *this* checkout's corpus and script, so both arms see the same fixtures
   (including ones written for the change) and record the same things. Without
   `--src` the before is the old commit's own script and corpus, and only
   fixtures both have can be compared. A group of two messages is measured on
   its first, as the fact test reads it; a record written before
   [wave 118](../../../docs/waves/118-the-leftovers-had-answers.md) measured
   `answered_request` on its reply, so compare that group only between records
   from the same side of that wave.
3. **Read `docs/backends.md` first if the change touches decoding.**
   `enable_thinking` silently cancels constrained decoding on one backend, which
   presents as a model-quality problem and is not one.

## After the change

4. Re-measure **in the same session**, with the same server process still up:

   ```
   uv run python scripts/bench_prompt.py --label after-<the-same-name>
   ```

   It diffs against the newest record **of the same mode and source** on its own
   (an extraction record is never diffed against a `relate` one, nor two `relate`
   records over different pairs). Do not pass `--compare` here —
   the script refuses that combination, because "measure then compare" and
   "compare two old records" read identically and the silent one already
   happened: a four-minute run was believed to have taken place while a
   backwards diff of two stale records was read as its result.

5. Read the diff's **first block before its numbers**. If it says *nothing in the
   stamp differs*, then the prompt, schema and settings are identical and every
   difference below is nondeterminism. Reporting that as an effect is how a
   fixture "regression" was blamed on a fix that was working correctly.

## What counts as a result

- **The noise floor is not zero, and it is a function of when.** Two runs two days
  apart under an identical stamp disagreed on one fixture; two runs minutes apart
  in the same server process agreed exactly. Something outside the stamp moves
  between sessions — a reloaded model, a different KV cache state — and the stamp
  cannot see it.
- So: **a one-event difference against an older record is noise** until a
  same-session pair confirms it. Say that plainly rather than reporting the
  event.
- **Read the shared-versus-new split.** The diff prints the distribution twice, over
  each whole record and over the shared fixtures only, where "shared" means the
  same group from byte-identical inputs (fingerprints). Only the second is a
  before/after. A fixture added with the change has no before, so its result is
  a fact-test result, not an improvement. The older groups are pinned
  (`SHARED_WITH_MAIN` in `tests/test_m9d_fixtures.py`): never edit one.
- **`responses`** records every call's completion tokens (max, p95, median,
  truncated, tok/s; bug 99). On short synthetic mail they are a floor, not the
  default to set; the archive run's `summarize` log is the real distribution. When
  the fallback ladder retries inside one call, only the last attempt is recorded.
- Report the **distribution**, and the group-level `FIXED` / `REGRESSED` marks.
  A single number without the distribution behind it is the thing this instrument
  exists to replace.
- **Justify the sample.** An unjustified sample size has produced a wrong turn
  here before. If you bench a subset, say which and why.

## The instrument

```
uv run python scripts/bench_prompt.py                 # measure, save, diff vs newest
uv run python scripts/bench_prompt.py --label NAME    # name the record
uv run python scripts/bench_prompt.py --list          # what is stored
uv run python scripts/bench_prompt.py --compare A B   # diff two stored records; runs nothing
uv run python scripts/bench_prompt.py --src ../before/src --label NAME   # measure another checkout's package
uv run python scripts/bench_prompt.py --relate fixtures --label NAME     # relate's adjudicator alone, 12 known pairs
uv run python scripts/bench_prompt.py --dump-reply-edges ARCHIVE --limit 100 --label NAME  # read-only index; writes .bench/reply-edges-NAME.json
uv run python scripts/bench_prompt.py --relate .bench/reply-edges-NAME.json --label NAME2  # the adjudicator over those pairs
```

`--relate` records are for the adjudicator alone, so the extraction is held fixed
and only the judge varies. On the reply-edge pairs, tier 1 is a header edge paired
by kind, **not ground truth**: it measures the agreement rate, not recall. Recall
comes from the six known positives in `tests/fixtures/relations.py`. At 100 pairs, a
rise from about 0/20 to about 5/100 is significant at about 0.03 (Fisher). The dump
and the records made from it hold real quotes when the archive is real: they stay
on the machine, and only the last two lines of the `--compare` go anywhere.

Records live in `.bench/` and are untracked — measurements of a working tree, not
of a commit. Never `rm -rf .bench`.

The fact tests (`make test-model`) and `make test-relations` answer a different
question — whether a known-correct fixture still passes; the
[`review`](../review/SKILL.md#2-the-instruments) skill lists them with the other
instruments.

## Then

A prompt edit changes `prompt_id`, which stale-marks **every** stored analysis in
the archive. Say so when reporting, and name the axis that will pick the work back
up: `--redo-changed-prompt`, narrowed with `--only-kind` if the change was aimed
at one kind.

Record the measurement where the work is recorded — a wave entry, or the
**What shipped** section of the feature page. A number that lived only in a
terminal is a number nobody can check.
