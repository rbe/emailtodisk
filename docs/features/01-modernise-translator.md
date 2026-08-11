# 1. Modernise `translator.py`

One design idea from the audits, part of the set indexed in [`docs/features/README.md`](README.md) — read that first for how these ideas rank against each other and what they have in common.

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
