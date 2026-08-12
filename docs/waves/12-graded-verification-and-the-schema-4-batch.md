# Graded verification, a production hang, and schema 4

Schema 3 makes a failing record's distance from its source a measured number instead of a verdict; a real 434-message run then stalls for hours on one document and turns out to have been broken twice over by this project's own recent changes; schema 4 adds PDF comments, typed payment amounts, and a way to resume an interrupted run. Part of the development log split described in
[`docs/waves/README.md`](README.md); see that index for the full timeline.

---

## Schema v3 — a failing record is not one thing

Wave 11 made verification *recorded* rather than destructive. What it left was a
boolean: a record either verified or it did not, and both outcomes rendered
identically — hidden by default, all shown together with `--include-unverified`.

The measurement that broke that open, over 191 events from 40 real messages: of
the 45 records that failed verification, 11 were more than 80% present in the
cited source and 18 were under 40%. Those are not the same object. One is a
paraphrase of something the document actually says; the other has essentially no
relationship to it. Hiding both identically buried 11 grounded facts alongside 18
inventions.

Changes:

- `SCHEMA_VERSION = 3`. `Event` and `ActionItem` gain `overlap`: the longest
  contiguous run of the quote found in the cited source, as a fraction of the
  quote. `verify.py` measures it with `quote_overlap` during the pass it already
  makes, so the measurement costs nothing extra.
- **The grade is derived, never stored.** `grade_for(verified, overlap,
  near_miss_threshold)` returns `VERIFIED` exactly when `verified` is true, and
  only partitions the failing set. Two consequences worth the indirection: the
  grade cannot contradict `verified`, because it is computed from it; and
  retuning the threshold is a re-render rather than a rewrite of every file.
- `analysis.near_miss_threshold` (0.8, taken from the measurement above) is a
  presentation cut applied at render time.
- Rendering shows a near-miss with `⚠️ paraphrased, not found verbatim` instead
  of hiding it. Only unsupported records stay hidden.
- Migration 2→3 marks a failing record's overlap *unmeasured* rather than
  inventing one. A migration is handed a dict, not the source documents, so it
  cannot measure anything; unmeasured grades unsupported, which is wrong in the
  safe direction until something measures it properly.
- New `reverify` command: re-runs verification over stored analyses against the
  documents already on disk, **with no LLM calls**, and reports the grade
  movement. Verification is pure, so improving it must not cost another pass of
  the model over the archive — the same argument that keeps rendering pure, one
  layer up. Only verification fields are rewritten; nothing the model produced is
  touched. Idempotent.

The trust boundary is unchanged, and that is the load-bearing property: grading
partitions the already-failing set, so nothing that failed before can pass now. A
property test drives nine quote variants — verbatim, reflowed, case-changed,
digit-altered, word-altered, negated, stitched, unrelated, empty — and asserts
that the set which verifies is exactly what `quote_occurs` returns.

688 tests. `report --json` was brought level with the text output immediately
after (grade counts, with a parity test): `--json` is what gets diffed between
runs, so it must not lag what a human reads.

This delivers [feature 3](../features/03-graded-verification-outcome.md), with
two deliberate divergences from that page recorded there — the boolean/derived
relationship is inverted from what it proposed, and the source offsets it wanted
were not built.

## The run that appeared to hang, and two self-inflicted causes

A real 434-message run stopped producing output at message 166 of 434. Nothing
had crashed and nothing was reported; it simply sat there. Both causes were this
project's own recent work, and both are worth recording in full because neither
was visible to the test suite.

**Cause one: the timeout retry, added three commits earlier as the fix for
[bug 31](../bugs/llm.md).** That entry recommended adding `except (TimeoutError,
OSError)` to `_call`'s retry ladder, reasoning that a read-phase timeout is a
transient failure and transient failures should be retried. It was implemented
exactly as recommended. The effect at the configured settings — `timeout: 1800`,
`max_retries: 3` — is that one slow generation costs 4 × 1800s = **two hours of
silence**, spent four times over on identical work.

The reasoning error is specific and general at once: a timeout against a *local*
model is not a network fault. The same prompt, the same weights and the same
machine will take the same time again. Retrying multiplies the cost of a failure
rather than recovering from it. The entry had reasoned from remote-API habits,
where a timeout usually does mean congestion between two machines, and that habit
does not survive contact with this project's local-only architecture. A
`TimeoutError` now raises immediately with a message naming the three levers that
apply (`llm.timeout`, `llm.num_ctx`, `llm.num_predict`); a connection reset
mid-read is still retried, because that one genuinely is transient. `TimeoutError`
is a subclass of `OSError`, so the two clauses are held apart only by their order
— swapping them silently restores the two-hour behaviour.

**Cause two: generation was never bounded.** No `num_predict` was ever sent to
Ollama. Constrained decoding bounds the *shape* of the output, not its length: a
JSON schema whose arrays carry no upper bound lets a repeating model emit records
until something else stops it, and the only thing that stopped it was the
timeout. This is why message 166 was slow in the first place; the retry is what
turned slow into apparently-hung. `num_predict` now defaults to 8192, is
configurable, and `0` still means uncapped.

**Why neither was caught before a real run.** The suite was green at 690 tests
across both defects, and no probe would have found either. Both are properties of
wall-clock behaviour under production settings against a real model: a stub
provider returns instantly, so a retry ladder wrapped around it is free, and a
stub never generates until it is stopped. This is the second time in this project
that a green suite has coexisted with real breakage — the first was the `<meta>`
regression in [wave 7](07-wave2b-extractor-registry.md), where every HTML fixture
omitted the one tag every real HTML email has — and the shared shape is the same:
the fixture was more convenient than the world.

[Bug 31](../bugs/llm.md) is now **closed by decision** rather than fixed — a
status introduced for exactly this case. Leaving it Open would have left a future
reader an instruction to reintroduce a two-hour stall, since that is precisely
what the entry used to recommend.

## Which facts rest on OCR text

OCR output is noisier than a real text layer, so a record derived from it is
worth less than one derived from clean text — and `decision` and `statement`
already fail verification 25–33% of the time, so knowing which sources are noisy
is directly actionable rather than merely interesting.

The signal turned out to cost nothing: the OCR fallback already writes
`<!-- Page N (OCR) -->` into the sidecar, so provenance is derivable from the
file itself. `report` now separates records by it.

**Deliberately not taken from `conversion_history.json`.** That file clears and
rebuilds its records on every run, so it can describe the most recent extraction
and nothing else — it cannot answer a question about the extraction that produced
the text an analysis on disk was built from. The sidecar can, because the sidecar
*is* that text. Zero schema change and no re-analysis: this applies to analyses
already stored. 692 tests.

## Schema v4 — comments, amounts, and resuming a run

Three things in one schema pass.

**PDF comments are recovered.** A review comment lives in a PDF annotation
object, not in the content stream, so neither extraction path could ever see it:
the text layer reads drawing operators, and OCR rasterises a page onto which the
comment is not drawn. Measured on real correspondence, one three-page document
carried 878 characters across 15 annotations, none of which reached the model —
and comments routinely carry exactly what this pipeline exists to extract,
commitments and deadlines, often more directly than the body they annotate.
Recovered via `pdfplumber`, which was already present transitively through
`markitdown[pdf]`, so this adds **no new dependency**. They are appended under a
heading that keeps their provenance legible rather than interleaved into the body
text, and an unreadable annotation never fails an extraction. This delivers
[feature 16](../features/16-pdf-comment-annotations-not-extracted.md).

**Payment amounts are typed.** `Event` gains `amount: float | None` and
`currency: str`. A payment described only in prose cannot be summed, filtered by
size, or reconciled, so every quantitative question died at the schema. The model
is asked for digits only, and `amount` stays null when the text names no figure —
never estimated.

**The 3→4 migration refuses to scrape an amount out of an older record's
description, and that refusal is the interesting part.** The information often
*is* there in the prose, and a regex would recover much of it. It is still the
wrong thing to do: a figure parsed out of a description after the fact is a
guess, and this pipeline's entire premise is that a fact is worth exactly as much
as the text backing it. A guessed amount is worse than no amount, because it
looks identical to a measured one. An archive analysed before schema 4 therefore
carries null amounts until it is re-analysed, which is a visible gap rather than
a silent fabrication. This is the same instinct as the 2→3 migration's refusal to
invent an overlap, applied to a different field.

**`summarize --redo-before ISO8601`** re-analyses messages whose stored analysis
predates a cutoff and reuses the rest — which is how an interrupted `--force` run
resumes without redoing its work. Keyed on the analysis's own `generated_at`
field, **not** on file mtime: reading a file written under an older schema
migrates and rewrites it in place, so mtime says "touched", not "analysed". An
analysis carrying no timestamp counts as old, on the grounds that a record which
cannot say when it was made cannot vouch for itself.

700 tests.

## What this arc did not do

The two `export.md` entries it did not touch, [bug 7](../bugs/export.md) and
[bug 8](../bugs/export.md), are both about a message being misnamed or duplicated
rather than lost. Bug 8 has since been fixed by a later pass (`adb57ec`, parsing
with `email.policy.default`); bug 7 remains the one Open entry in the tracker.
Nothing here read the `Message-ID` /
`In-Reply-To` / `References` headers now written into `export_metadata.json`, so
[feature 18](../features/18-conversation-graph-from-threading-headers.md) is
still entirely unbuilt. And `generate_structured` still returns whatever
`json.loads` produced without checking it is a dict
([bug 29](../bugs/llm.md), partially fixed at the one caller and not at the
boundary), which is the last surviving instance of the silent-loss pattern.

Two later passes cleared the remaining audit entries — `4f6cf12` (atomic writes,
broken symlinks, extension-only names, nested `<pre>`, the privacy gate's
`urlparse` crash) and `7050224` (deriving a date's precision from the date). See
[`docs/bugs/README.md`](../bugs/README.md) for the current tally.
