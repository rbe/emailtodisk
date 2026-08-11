# Bugs

Findings from three independent read-only audits of the export/IO layer, the analysis/LLM
layer, and extraction/config/CLI/translator. Every finding was reproduced against synthetic
fixtures or throwaway files — nothing was run against a real mailbox. Probe scripts are under
`probe-export/`, `probe-analysis/`, `probe-extract/` in the audit scratch directory.

This directory splits that original single document into one file per pipeline area, so a
reader can find the part they need without paging through all 38 findings. Grouped by
**status** first, severity second, because "what still bites me" is the first question on a
re-run. Open criticals are at the top of each file.

This document was first written while two fix agents were still mid-edit, so it originally
carried 17 entries marked "Fix in flight." Those agents have since finished. Every one of those
17 entries, every entry already marked Fixed, and every Open entry living in a file either agent
touched has since been re-verified by executing its reproduction directly against current
source — not by trusting the fix agents' own claims about what they did. A "Fixed" label below
means the reproduction was re-run just now and produces correct output. Bug numbers are
preserved from the original audits for traceability (into `docs/features/` and elsewhere), so
numbering within a section is no longer strictly sequential — status and severity govern order,
not the number.

## Areas

| area | file | Open | Partially fixed | Fixed | Closed | Total |
|---|---|---|---|---|---|---|
| Export (IMAP fetch, message parsing, attachment writing) | [`export.md`](export.md) | 3 | 0 | 7 | 0 | **10** |
| Extraction (attachment → Markdown conversion) | [`extraction.md`](extraction.md) | 3 | 0 | 1 | 0 | **4** |
| Analysis (typed fact extraction, verification, rendering) | [`analysis.md`](analysis.md) | 3 | 0 | 8 | 1 | **12** |
| LLM provider layer (Ollama, chunking, local-only gate) | [`llm.md`](llm.md) | 2 | 1 | 2 | 0 | **5** |
| Config & CLI (settings, secrets, command surface) | [`config-cli.md`](config-cli.md) | 3 | 0 | 1 | 0 | **4** |
| Translator | [`translator.md`](translator.md) | 3 | 0 | 0 | 0 | **3** |

## Summary

| | Critical | High | Medium | Low | Total |
|---|---|---|---|---|---|
| **Open** | 2 | 4 | 7 | 4 | **17** |
| **Partially fixed** | 0 | 1 | 0 | 0 | **1** |
| **Fixed** | 7 | 6 | 4 | 2 | **19** |
| **Closed, not observed** | 0 | 0 | 1 | 0 | **1** |
| **Total** | 9 | 11 | 12 | 6 | **38** |

**"Closed" is a third status, and it is not "Fixed."** It means a filed risk was refuted by
measurement with **no code change** — the mechanism described in the entry is still present, it
just does not occur at a rate that matters against real data. Kept distinct from Fixed so nobody
reads it as a change that was made, and so it is clear what would have to be redone (the
measurement) if the model, prompt or schema changes. One entry currently holds this status:
[entry 36](analysis.md), the German-date risk.

Net over this pass: 16 entries fixed cleanly (14 from the original pass, plus bugs 32 and 33,
re-verified against current `render.py` and moved from Open/Partially-fixed this update), 1 fixed
only in part (the specific reported case is handled, the underlying class is not), 1 entry's
status changed with no behaviour change (bug 30 is now documented as intentional rather than an
oversight, but the functional gap is identical). One entry (bug 15) and four entries in files the
fix agents never touched (bugs 1-4) are unaffected and remain exactly as audited. Two new entries
(36, 37) were opened this update: a risk the entry-33 fix itself creates, and a pre-existing
`schema.py` inconsistency the entry-32/33 fix deliberately left unresolved outside `render.py`.
They were not part of the original three audits, so their numbers are not "preserved from" those
audits the way 1-35 are — they continue the same numbering sequence for traceability going
forward.

**Since then, one completed run over the owner's real data (419 analysed messages, 1025 extracted
events) moved two entries.** [Entry 36](analysis.md) is **Closed, not observed**: it predicted
that German `dd.mm.yyyy` dates would hollow out the timeline, and the run measured 1014 of 1025
dates as parseable ISO, 1 unparseable and 10 missing. Nothing was changed to achieve that — see
the status note under the summary table. [Entry 38](analysis.md) was opened **High**: 921
of those 1025 events (90%) were classified `other` and `statement` was never emitted once, because
the JSON schema exposed `kind` as a bare enum with no per-value descriptions and the only prompt
instruction about the vocabulary explained `other` and nothing else. It was the first entry filed
from production measurement rather than from a probe script.

**Since then, entry 38 moved to Fixed.** A controlled single-month experiment (40 messages, same
model and corpus before/after) measured the effect of giving the model per-value definitions for
the vocabulary: `other` fell from 84% to 2.6% of events, and `statement` — previously never
emitted — became the second most common kind. Two predictions made in advance were wrong (event
count rose rather than fell; verification rate fell rather than held flat), which is recorded in
the entry rather than smoothed over. See [`analysis.md`](analysis.md) for the full before/after
table.

## Recurring patterns

Two shapes of bug showed up often enough to be worth naming as a class. Both are now partially
closed by this pass rather than fully closed:

- **Filename-based provenance guessing.** `is_generated_markdown` ([bug 19](extraction.md)) is now
  fixed — it no longer misclassifies a genuine sidecar as a translation. `translator.py`'s complete
  lack of an exclusion filter ([bugs 1 and 2](translator.md)) is untouched and remains the same
  failure in the opposite direction: it still feeds the pipeline's own generated Markdown back into
  a model as if it were untouched input. Two of the three places that guess "did the pipeline write
  this file?" from a filename are now closed or improved; `translator.py` is the one that still
  isn't. See the [provenance-tracking idea](../features/02-sidecar-provenance-tracking.md).
- **Silent, uncounted loss that looks like success.** Substantially closed. Bugs 17, 18, and 27 on
  the export side ([`export.md`](export.md)), and 21 ([`llm.md`](llm.md)) and 28 ([`analysis.md`](analysis.md))
  on the analysis side, are all fixed: a forwarded message's
  content is inlined rather than dropped, an unclosed `<head>`/`<style>` no longer erases the
  whole body, a degenerate `text/plain` stub no longer suppresses a real HTML body, an unclosed
  code fence or oversized table no longer bypasses chunking, and fuzzy verification no longer
  silently gives up on long documents. Bug 29 ([`llm.md`](llm.md)) is only partially closed: the one
  real call site (`analyzers/structured.py`) now raises and counts a non-dict model payload as a
  failure instead of discarding it silently, but `generate_structured`'s own interface still hands
  back an unchecked payload, so the silent-loss shape still exists at the provider boundary for any
  caller that doesn't defensively check. This was the same failure mode that let the `<meta>`
  regression return `""` for every HTML email while 285 tests stayed green. See the
  [coverage-accounting idea](../features/04-extraction-coverage-reporting.md).

## Suspected but unproven

Findings the audits flagged but could not reproduce deterministically. Kept separate so they
aren't mistaken for confirmed defects. Not re-investigated this pass — none live in a file either
fix agent touched in a way that would plausibly have resolved them, and none were reproducible to
begin with.

- **Concurrent runs clobber `export_state.json`.** No lock file; `save_export_state` is
  last-writer-wins. Looks self-healing (dropped UIDs re-export on the next run) — no
  deterministic reproduction constructed. (`bugs-export.md`)
- **`load_export_state` may crash on a valid-JSON state file with wrong field types.**
  `int(data.get("highest_uid_seen", 0))` and the `failed_uids` list comprehension sit outside
  the `OSError`/`JSONDecodeError` guard; the attempted reproduction was short-circuited by an
  earlier check before reaching that code path. (`bugs-export.md`)
- **A `text/plain` body part carrying a `name=` parameter is demoted to an attachment.** No
  content loss — the text still reaches analysis, just misattributed as a document rather than
  the body — judged too marginal to file as a numbered bug. (`bugs-export.md`)
- **Chunk overlap can exceed the configured budget by up to `overlap_chars`** after a flush
  seeds the next chunk without re-checking the budget. With the default 128-token overlap this
  is ~512 chars against a 26k budget; no real overflow observed. (`bugs-analysis.md`)
- **`merge_results` keeps only the first non-empty `gist`**, so a 20-chunk document is
  summarised by its first chunk alone. Looks deliberate rather than accidental — a design
  question, not a bug. (`bugs-analysis.md`)
- **Keychain non-`_NOT_FOUND` exit codes are treated identically to "no password stored."** A
  locked Keychain or a permission error falls through to env/prompt with no diagnostic. This is
  explicitly asserted as intended by `tests/test_secrets.py::test_other_nonzero_exit_code_yields_none`,
  so it reads as a deliberate simplification rather than an oversight — a diagnosability gap, not
  a defect. (`bugs-extract.md`)
- **An attachment literally named `report.pdf.md`** would be classified as pipeline output by
  `is_pipeline_output`'s blanket `.md`-suffix rule and silently excluded — plausible mechanism,
  no full reproduction attempted (too contrived). (`bugs-extract.md`)

## Note on source-report accuracy

`bugs-export.md`'s own header states "3 critical · 4 high · 4 medium · 3 low" (14), but the
13 individual findings in the body are tagged 3 critical / 4 high / **3** medium / 3 low —
an arithmetic slip in the report's own summary line, not in the per-finding severities used
throughout this document. `bugs-analysis.md` and `bugs-extract.md` headers match their bodies
exactly.

## Cleared

Areas the audits specifically probed and found sound, so they don't need re-checking:
IMAP resume/retry after interrupt, path traversal in attachment names, `unique_path` collision
handling, RFC 2047 decoding, the void-element class of `html_text` bug, the local-only privacy
gate (31 crafted bypass attempts, all blocked), chunking content-preservation (no lost markers
at any overlap setting), `reduce_all` termination, JSON round-trip fidelity, rendering
determinism, and Unicode/German casefolding in verification. Full lists are in
`bugs-export.md` and `bugs-analysis.md` under "Probed and found sound" / "What I probed that
turned out fine."

As of this pass, the *implicit-close* class of `html_text` bug ([bug 18](export.md) — an unclosed
`<head>`, `<style>`, `<script>`, or `<title>` swallowing the rest of the document) joins this list
too, verified general rather than case-specific. The *whitespace-normalisation* class in the same
file ([bug 12](export.md) — `<pre>` losing indentation) does not; it remains Open.
