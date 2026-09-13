# 1. Modernise `translator.py`

**Status: built** (commit `75ef5fb`). The proposal below is kept as written; what shipped, and how
the open question was answered, is at the end under [What shipped](#what-shipped). Part of the set
indexed in [`docs/features/README.md`](README.md).

---

**What it is.** `translator.py` is the one stage that never went through the project's refactor
waves. It predates `is_pipeline_output`/`is_generated_markdown`, has no chunking, has no
structured result type, and runs its own hand-rolled `argparse` instead of the
`PipelineSettings`/`CLI_ARG_MAPPING` pattern every other stage uses. Concretely, it should
become:

1. **File discovery routed through the shared exclusion filter.** `find_markdown_files`'s bare
   `rglob("*.md")` should exclude pipeline-generated output by default, the same way extraction
   and analysis already do.
2. **Chunking through `llm.chunking`**, the way both analyzers already do — with overlap-
   preserving reassembly. Translation chunking needs slightly different semantics than analysis
   chunking (it must preserve exact Markdown structure across a chunk boundary, not just merge
   extracted facts), so this is closer to a sibling implementation than a drop-in reuse of
   `analyzers/structured.py`'s map-reduce.
3. **A structured `TranslationResult`** (`ok`, `error_message`, `status`) analogous to
   `ExtractionResult`, replacing bare `print` plus an integer count, so a caller can distinguish
   "skipped, already exists" from "failed" from "translated."
4. **`main()` moved onto the shared `PipelineSettings`/`CLI_ARG_MAPPING` path**, closing the gap
   where `cli.py`'s `translate` subcommand and `translator.py`'s own standalone `main()` are two
   slightly divergent argument surfaces today.

**Problem it solves.** Three of the open/in-flight bugs — [bug 1](../bugs/translator.md), [bug 2](../bugs/translator.md), [bug 4](../bugs/translator.md) — all trace back to
this one module predating the safety conventions that make every other stage safe against
feeding its own output back into itself and against context-window overrun. This is a design
gap, not three unrelated coding mistakes — a modernisation pass fixes all three at once instead
of patching each symptom, and it's also the module with zero test coverage today
(`tests/test_translator.py` doesn't exist).

**Cost.** Medium. The chunking integration is the largest piece; discovery-filter and
CLI-mapping changes are small and mechanical.

**Open question.** Should translation output default to *never* touching sidecars/analysis
output (opt-in only, via something like `--include-generated`), or should "translate the whole
archive including my summaries" be a first-class, clearly-labelled mode? Right now it does the
latter by accident, with none of the safety the former would need.

---

## What shipped

All four items, plus a fifth the proposal did not ask for. The three bugs closed together, which
is the claim this page made: they were one design gap, not three coding mistakes. Details are in
[`docs/bugs/translator.md`](../bugs/translator.md); the design-level summary is here.

1. **Discovery through the shared filter** — `_looks_like_translation` (`translator.py:169-181`)
   delegates to `storage.is_generated_markdown` rather than re-deriving its rules, inverting
   exactly one branch: analysis output (`email_summary.md`, `MASTER_TIMELINE.md`) *is* generated,
   but by another stage, which makes it a legitimate thing to translate.
2. **Chunking through `llm.chunking`** — and the page was right that this is a sibling rather than
   a reuse. Two divergences from the analyzers' map-reduce, both because a translation reproduces
   its input rather than summarising it: overlap is **zero** (overlapped text would come back twice
   as a duplicated paragraph), and the response reserve **scales with the chunk** rather than being
   a flat 1024 tokens, at `1 : 1.35` (`compute_translation_budget`, `:281-308`).
3. **A structured `TranslationResult`** (`:372-383`) with four statuses —
   `translated`/`skipped`/`refused`/`failed` — so "skipped, already exists" is distinguishable from
   "refused, that file is not ours to write" from "failed".
4. **`main()` on the shared settings path** — it now builds `PipelineSettings.resolve(
   overrides=build_overrides(args))` (`:606`) like every other entry point, so `cli.py`'s
   `translate` subcommand and the standalone `main()` can no longer diverge in meaning. The
   standalone `argparse` block itself remains, as the module's direct-invocation surface.

**The fifth thing, and the most important one: it records provenance instead of inferring it.**
Every translation is written with a front-matter block naming the stage, the source file and the
language pair (`:85-103`, `:530-546`), and authorship is decided by that record first and by
filename shape only as a fallback for files written before the block existed (`:184-193`). That
is the narrow first slice of [feature 2](02-sidecar-provenance-tracking.md), on the write side of
one stage, and it is why the "filename-based provenance guessing" pattern in
[`docs/bugs/README.md`](../bugs/README.md) is now closed rather than merely rebalanced.

**The open question was answered in a third way.** Neither an opt-in flag nor a labelled
whole-archive mode: the two file classes were separated instead. An **attachment sidecar is a
legitimate source and never a destination** — translating `report.pdf.md` produces
`report.pdf_German.md` and leaves the extracted text alone — so "translate the whole archive
including my summaries" is simply the default, and safe, because nothing it reads is anything it
writes. `--inplace`, the flag that made the two overlap, was removed rather than restricted:
restricting it to files translation itself produced would have left it with an empty domain, since
those files are never inputs, and a flag that silently does nothing is worse than one that is gone.

**Coverage**: `tests/test_translator.py` shipped with 37 tests, against zero when this page was
written.

## §7.4 re-attack — wave 39

The 22 August audit marked `translator.py` as §7.4 (unknown, not clean). After feature 1 shipped,
the §7.4 programme probed three other areas (waves 36–38) before returning here. A probe of the
modernised module found two false-negatives:

- **[Bug 61](../bugs/translator.md) (High, Fixed):** `_looks_like_translation` inverted
  `_is_analysis_output`, so a pre-provenance `summary_German.md` was treated as a source.
  `--force` on a folder holding both files retranslated the translation. Fixed by rewriting the
  priority order in `_looks_like_translation` and promoting the pre-provenance allowance above
  the reserved-name refusal in `refusal_reason`.
- **[Bug 62](../bugs/translator.md) (Medium, Fixed):** A UTF-8 BOM before the front-matter
  dashes caused `parse_front_matter` to return None, hiding a file's provenance record. Fixed
  by stripping the BOM with `removeprefix("\ufeff")` before the `startswith("---")` test.

The rest of the known claims held and are now pinned. 19 tests added; coverage is now 56 tests.
Closed as [wave 39](../waves/39-the-prefix-made-a-translation-look-like-a-source.md).
`translator.py` is no longer §7.4 unknown. The rest of §7.4 closed as
[wave 40](../waves/40-a-recorded-no-hid-the-page-that-said-otherwise.md).
