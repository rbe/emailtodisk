# Bugs

Findings from three independent read-only audits of the export/IO layer, the analysis/LLM
layer, and extraction/config/CLI/translator. Every finding was reproduced against synthetic
fixtures or throwaway files — nothing was run against a real mailbox. Probe scripts are under
`probe-export/`, `probe-analysis/`, `probe-extract/` in the audit scratch directory.

This directory splits that original single document into one file per pipeline area, so a
reader can find the part they need without paging through all 38 findings. Grouped by
**status** first, severity second, because "what still bites me" is the first question on a
re-run.

This document was first written while two fix agents were still mid-edit, so it originally
carried 17 entries marked "Fix in flight." Those agents have since finished, and several later
passes have moved entries again. A "Fixed" label means the reproduction was re-run against
current source and produces correct output, or — where the entry's own reproduction is not
mechanically re-runnable — that the current implementation was read and its mechanism described
here. Bug numbers are preserved from the original audits for traceability (into `docs/features/`
and elsewhere), so numbering within a section is no longer strictly sequential — status and
severity govern order, not the number.

## Areas

| area | file | Open | Partially fixed | Fixed | Closed | Total |
|---|---|---|---|---|---|---|
| Export (IMAP fetch, message parsing, attachment writing, `dedupe`; `import-files`, `import-url`) | [`export.md`](export.md) | 0 | 0 | 25 | 1 | **26** |
| Extraction (attachment → Markdown conversion) | [`extraction.md`](extraction.md) | 0 | 0 | 14 | 0 | **14** |
| Analysis (typed fact extraction, verification, rendering) | [`analysis.md`](analysis.md) | 0 | 0 | 30 | 3 | **33** |
| LLM provider layer (Ollama, chunking, local-only gate) | [`llm.md`](llm.md) | 0 | 0 | 13 | 1 | **14** |
| Config & CLI (settings, secrets, command surface) | [`config-cli.md`](config-cli.md) | 0 | 1 | 19 | 0 | **20** |
| Translator | [`translator.md`](translator.md) | 0 | 0 | 5 | 0 | **5** |
| Index & chat acquisition (the derived index, the workshop, the chat importer) | [`index-and-chat.md`](index-and-chat.md) | 1 | 1 | 31 | 0 | **33** |

## Summary

| | Critical | High | Medium | Low | Total |
|---|---|---|---|---|---|
| **Open** | 0 | 0 | 0 | 1 | **1** |
| **Partially fixed** | 0 | 0 | 2 | 0 | **2** |
| **Fixed** | 10 | 40 | 69 | 18 | **137** |
| **Closed, not observed** | 0 | 0 | 1 | 0 | **1** |
| **Closed by decision** | 0 | 0 | 3 | 1 | **4** |
| **Total** | 10 | 40 | 75 | 20 | **145** |

**The dated registers are folded in.** Since
[wave 110](../waves/110-the-tracker-said-open-and-meant-filed-here.md), every finding the three
dated registers ([22 August](../AUDIT-2026-08-22.md), [28 September](../AUDIT-2026-09-28.md),
[2 November](../AUDIT-2026-11-02.md)) still held open or partly closed is an entry here, bugs
100–135, each naming the finding it came from, so "0 open" in an area above no longer means "none
filed here". Smaller limits a wave left on purpose are on that wave's page and, while queued, in
[`DECISIONS.md` → Next](../DECISIONS.md#next), not here. A register
keeps its findings as written, and its status banner maps each folded finding to its bug. One
finding was not folded: the 22 August audit's L15, which does not list its claims, was closed as
superseded on 15 November, and its banner says why. How each entry was found and what closed it is on its area page and in the wave that
closed it; this index does not retell it.

**"Closed" is not "Fixed," and there are two kinds of it.** Both mean the entry is finished
without its reported behaviour having been repaired, and they are kept apart because they say
different things about what a future reader should do:

- **Closed, not observed** — a filed risk refuted by measurement, with **no code change**. The
  mechanism is still present; it does not occur at a rate that matters against real data. What
  would have to be redone if the model, prompt or schema changes is the *measurement*, not a fix,
  because there was none. One entry: [entry 36](analysis.md), the German-date risk.
- **Closed by decision** — the entry's recommended fix was considered on the merits and refused,
  with the reasoning recorded in the code at the point where a future reader would look for it.
  Four entries. [Entry 39](analysis.md) is the newest (26 November 2026): the measurement came back
  with `other` at 23.6% of mail events, and the owner changed the goal instead of the prompt, since
  `other` is meant to be common for human communication of any kind.
  [Entry 31](llm.md) is the stronger case: its recommendation was *implemented*,
  measured in production, found to make a single slow message cost two hours, and withdrawn — the
  entry now records the opposite advice. [Entry 30](analysis.md) is the quieter one: `confidence`
  was deliberately not added to `ActionItem`, because it is the model's opinion of its own output
  where `overlap` is a measurement, and `overlap` is on both record types already.
  [Entry 102](export.md) was partly fixed first (its Subject is read from the arriving bytes); the
  rest was kept on 15 November, because the function that drops the bytes also builds message
  identities. The comment is at the `errors="ignore"` in `decode_header_str`.

The distinction earns its keep in exactly the case entry 31 is: an Open entry is an instruction to
a future reader, and leaving that one Open would have been an instruction to reintroduce a
two-hour stall.

The tables above are recounted mechanically from the `**Severity:**` / `**Status:**` lines in the
seven area files rather than by hand — the previous version of this paragraph claimed 38 entries
against a table showing 39, which is what hand-counting buys. Current tally: **145** entries,
**1** Open, Low ([145](index-and-chat.md): a payment read from the same attachment in several
messages is listed once per message; found on 26 November while checking bug 119, measured the same
day and kept open by the owner's decision, [wave 148](../waves/148-the-repeat-was-an-attachment-not-a-reply.md)),
**2** Partially fixed (both of bugs 99–135:
[122](index-and-chat.md) with prefixes and message bodies built and stemming not
([wave 131](../waves/131-a-search-for-what-anna-said-no-longer-finds-what-was-said-near-her.md)),
and one in [`config-cli.md`](config-cli.md)),
**137** Fixed ([119](index-and-chat.md) on 26 November, [wave 147](../waves/147-the-payment-check-passed-and-found-a-second-question.md)),
**5** Closed, severity totals 10 Critical / 40 High / 75 Medium / 20 Low.

```bash
grep -h '^\*\*Severity:\*\*' docs/bugs/*.md | sed 's/.*Severity:\*\* \([A-Za-z]*\).*/\1/' | sort | uniq -c
```

## Recurring patterns

Two shapes of bug showed up often enough to be worth naming as a class. One is now fully closed;
the other has a single known survivor.

- **Filename-based provenance guessing. Closed for the numbered family.** `is_generated_markdown` ([bug 19](extraction.md))
  no longer misclassifies a genuine sidecar as a translation, and `translator.py`'s complete lack of
  an exclusion filter ([bugs 1 and 2](translator.md)) — the same failure pointing the other way,
  feeding the pipeline's own generated Markdown back into a model as input — is fixed too. The
  translator did not just adopt the heuristic, it stopped needing it for files it writes: every
  translation now carries a front-matter block naming the stage, the source and the language pair,
  and the filename rules are consulted only as a fallback for files written before that block
  existed. [Bug 61](translator.md) was in this class — the `summary_` prefix inversion inside
  `_looks_like_translation` — and is now closed. Extraction now records what it writes in a per-folder `.sidecars.json`
  ([feature 2](../features/02-sidecar-provenance-tracking.md)), and [wave 20](../waves/20-the-repair-paths-were-the-destructive-ones.md)
  reordered the guess so the acquisition record and the manifest precede any filename rule
  (EXT-1 / L11 / L12). What remains is the pre-manifest archive and the unproven
  `report.pdf.md` case in [Suspected](#suspected-but-unproven) — corners, not the mechanism.
  [Bug 64](extraction.md) is the NFC/NFD lookup variant: the manifest key and the `iterdir`
  result for the same file on APFS differed by Unicode decomposition form. Closed at the
  filename boundary by normalising to NFC before any key is formed.
- **Silent, uncounted loss that looks like success. One survivor.** Bugs 17, 18 and 27 on the
  export side ([`export.md`](export.md)), 21 ([`llm.md`](llm.md)) and 28
  ([`analysis.md`](analysis.md)) on the analysis side, and 3, 9 and 11
  ([`extraction.md`](extraction.md)) on the extraction side are all fixed: a forwarded message's
  content is inlined rather than dropped, an unclosed `<head>`/`<style>` no longer erases the
  whole body, a degenerate `text/plain` stub no longer suppresses a real HTML body, an unclosed
  code fence or oversized table no longer bypasses chunking, fuzzy verification no longer silently
  gives up on long documents, a renamed zip is no longer converted into a listing of its own
  filenames and recorded as a success, an attachment named `.pdf` no longer loses the suffix that
  would have dispatched it, and a broken symlink now produces a failed record instead of vanishing
  before any counter sees it. [Bug 14](analysis.md) is adjacent and also fixed — an interrupted
  write no longer leaves a truncated artifact for the next run to read back as corrupt.
  Bug 29 ([`llm.md`](llm.md)) is the survivor and is only partially closed: the one real call site
  (`analyzers/structured.py`) now raises and counts a non-dict model payload as a failure instead
  of discarding it silently, but `generate_structured`'s own interface still hands back an
  unchecked payload, so the silent-loss shape still exists at the provider boundary for any caller
  that doesn't defensively check. This was the same failure mode that let the `<meta>` regression
  return `""` for every HTML email while 285 tests stayed green. See the
  [coverage-accounting idea](../features/04-extraction-coverage-reporting.md).
- **A third shape, named late: a failure that is loud but is then multiplied.** Only one instance,
  and it cost more than most of the silent ones. [Entry 31](llm.md)'s timeout retry did not hide
  anything — it reported honestly, four times, at half an hour each. The lesson it leaves is that
  "retry the transient failure" is a remote-service reflex, and against a local model the same
  prompt on the same machine fails the same way, so a retry multiplies the cost of a failure
  instead of recovering from it.

## Suspected but unproven

Findings the audits flagged but could not reproduce deterministically. Kept separate so they
aren't mistaken for confirmed defects. Not re-investigated since they were filed; none were
reproducible to begin with. One of them is worth a second look now that the numbered entries are
essentially clear — the `report.pdf.md` case below is the last surviving *unproven* corner of
the filename-guessing pattern above. Feature 2's manifest and wave 20's records-first guard
closed the numbered family; this case was never reproduced.

- **Concurrent runs clobber `export_state.json`.** No lock file; `save_export_state` is
  last-writer-wins. Looks self-healing (dropped UIDs re-export on the next run) — no
  deterministic reproduction constructed. (`bugs-export.md`)
- **A `text/plain` body part carrying a `name=` parameter is demoted to an attachment.** No
  content loss — the text still reaches analysis, just misattributed as a document rather than
  the body — judged too marginal to file as a numbered bug. (`bugs-export.md`)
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
gate's hostname check (the 31 crafted bypass attempts were that check; the hop is
[bug 58](llm.md) / [wave 36](../waves/36-the-gate-checked-the-name-not-the-hop.md)), chunking content-preservation (no lost markers
at any overlap setting), the overlap-seed packing rule
([wave 38](../waves/38-the-next-chunk-started-with-more-than-it-could-hold.md): a flush no longer
assembles overlap plus the next segment over budget; `_enforce_budget` remains the backstop),
`reduce_all` termination, JSON round-trip fidelity, rendering
determinism, and Unicode/German casefolding in verification. Full lists are in
`bugs-export.md` and `bugs-analysis.md` under "Probed and found sound" / "What I probed that
turned out fine."

The *implicit-close* class of `html_text` bug ([bug 18](export.md) — an unclosed `<head>`,
`<style>`, `<script>` or `<title>` swallowing the rest of the document) joined this list earlier,
verified general rather than case-specific.

**The *whitespace-normalisation* class in the same file ([bug 12](export.md)) now joins it too,
and it is worth recording how, because an earlier version of this section used it as the
counter-example.** It was called out then as the standing proof that this project fixes reported
instances while leaving the mechanism in place — the `<meta>`-regression pattern. It did not close
that way. The first pass gave it a class-level repair (a marked region that whitespace
normalisation is structurally unable to touch, not a special case for `<pre>`), and a second pass
closed the nested-`<pre>` defect that the first pass's own protection had turned from cosmetic into
durable. Two passes, both at the mechanism, and the second one existed because the first was
mechanical rather than narrow. That is a better outcome than the criticism predicted, and the
sequence — not just the end state — is the part worth remembering.
