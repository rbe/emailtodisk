# 20. Reading the model's reasoning — `summarize --explain N`

**Status:** Built · **Command:** `email-pipeline summarize --explain N` ·
**Writes:** `EXPLAIN.json` and `EXPLAIN.md` beside each traced unit; `EXPLAIN.md` at the archive root; nothing else

## The problem it solves

Every prompt rule in `structured.py` has been tuned against output statistics.
[Bug 39](../bugs/analysis.md) is the clearest case: `other` measured at 10.3% of events and
`statement` at 47%, so rule 4 was rewritten to push back. Those numbers say *that* the vocabulary
is being misused. They never say *why* — whether the model read the rule and rejected it, weighed
it and found it ambiguous, or never got that far. Three rewrites can be argued from the same
histogram, and [entry 38](../bugs/analysis.md)'s undersized experiment shows what it costs to guess
wrong.

The model will simply say, if it is asked in a way that lets it answer.

## What it does

Takes the first N messages, sends **the same system prompt and the same chunk prompts the analyzer
sends** — via `structured.chunk_prompts`, which `analyze` now also calls, so the two cannot drift —
with the thinking channel open, and writes `EXPLAIN.json` plus `EXPLAIN.md` beside each traced unit
and a run report `EXPLAIN.md` at the archive root. Per-folder placement and the JSON record are
[feature 24](24-explain-artifacts-per-message.md).

## What it observes, and what it does not

This is the constraint that shaped the design, and it comes from two probes recorded in
[bug 40](../bugs/llm.md):

| | tokens | `response` | `thinking` |
|---|---|---|---|
| with schema grammar | 40 | empty | the JSON answer |
| with grammar, `think: false` | 40 | the JSON answer | empty |
| no grammar | 300 (capped) | empty | 1196 chars of reasoning |

Under the grammar the model does not deliberate **at all** — the answer is its entire output, and
Ollama's parser merely mislabels which field it arrives in. There is no reasoning to capture on the
production path. Drop the grammar and the reasoning appears, but that is no longer the production
path.

So `--explain` is a diagnostic of **the prompt**, not of a run. It answers "is rule 4 being read
and weighed"; it cannot answer "why did this `analysis.json` come out that way". The report says so
in its own header, because a limit that lives only in the source will be over-read by whoever runs
the command.

## Cost

Measured on the synthetic mailbox, qwen3.5:9b: **438 seconds for one message** — four lines of
German, no attachments — and the trace still hit the 4096-token cap mid-thought. Unconstrained
deliberation is enormous. `MAX_EXPLAIN` is 10 for that reason, and the help text says "start with
1". `--num-predict` was added to the CLI in the same change, because both the truncation error and
the incomplete-trace warning point at a setting that previously could only be reached by editing
`config.json`.

## What the first run found

Against `.testdata`, on a message with nothing extractable in it:

- **Rule 4's vocabulary is read and applied.** The model enumerated all eight kinds explicitly —
  "Is there an appointment? No. Is there a deadline? No." — rather than reaching for a default.
- **The tightened rule 8 works, and works the way it was meant to.** Offered a marginal
  `statement`, the model quoted the new wording back — "Background, explanation and narration are
  not events, however factual" — and used it to reject the record. That is direct evidence for the
  A/B in [bug 39](../bugs/analysis.md), of a kind the histogram could not have produced.
- **`language` is underspecified, and it is expensive.** The model spent a substantial share of its
  budget arguing with itself over whether the field wants `"de"`, `"German"` or `"Deutsch"`,
  reasoning from rule 1 ("work ENTIRELY in the source language") that a language *name* should
  itself be in the source language. The prompt never says. This is a real gap, found in one run,
  and it was invisible to every statistic we have.
- **Whether the subject line is quotable is ambiguous.** The model noticed that the subject is
  supplied in the prompt header while rule 2 demands quotes from "the text below", and resolved it
  by guessing.

The last two are prompt bugs that no amount of output counting would have surfaced, which is the
argument for the feature.

## Safety

An explain run writes `EXPLAIN.json` and `EXPLAIN.md` beside each traced unit,
and `EXPLAIN.md` at the archive root — and touches nothing else: no `analysis.json`,
no `email_summary.md`, no `MASTER_TIMELINE.md`. `test_writes_nothing_else_at_all`
asserts that by hashing the whole tree before and after. Both names are registered
in `ANALYSIS_OUTPUT_NAMES` (`EXPLAIN_FILENAME` from the start;
`EXPLAIN_RECORD_FILENAME` added by
[feature 24](24-explain-artifacts-per-message.md)), so neither is ever treated as
a source document on the next run. The "summarized its own summary" failure
`ANALYSIS_OUTPUT_NAMES` exists to prevent cannot happen. Reading `analysis.json`
for the stale-prompt check uses raw `json.loads`, never `store.load`, which can
migrate and rewrite.

## Later

[Wave 91](../waves/91-the-run-had-no-thinking-to-show.md) let `--unit` choose what is traced.
`summarize --explain N --unit FOLDER` traces exactly the units named, in the order given, at most
N, so the unit whose output puzzled you can be asked about directly. Without `--unit` it still
takes the first N in archive order. With `--show-output`, each trace's reasoning and answer are
also printed as they come back.
