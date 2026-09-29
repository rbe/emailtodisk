"""Translate Markdown produced by this pipeline into another language.

This stage predates the project's safety conventions and used to have none of
them. It now follows the same three rules every other stage does:

1. **It never writes over a file it did not create.** Translation output is
   always a *new* ``<stem>_<Language>.md``; an extracted attachment sidecar, a
   summary, a message body or any other artifact is a legitimate *source* but
   never a destination. Extracted text costs hours of OCR and is not
   recoverable from the translation that replaced it.
2. **It never feeds its own output back in.** Translation output is marked at
   write time with a front-matter block recording the stage, the source file
   and the language pair, so the next run recognises it *by record* rather than
   by guessing at its name - the narrow first slice of
   ``docs/features/02-sidecar-provenance-tracking.md``. Files written before
   that block existed fall back to the shared, conservative filename rules in
   ``storage.is_generated_markdown``, never to "assume it is an input".
3. **It chunks.** A document larger than the model's context window is split
   through ``llm.chunking`` and reassembled in order. Unlike analysis, which
   merges whatever each chunk yielded, translation must account for *every*
   chunk: a dropped one is a silently missing passage in a file that otherwise
   looks complete.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime

from email_to_disk.archive import control
from email_to_disk.analysis.prompts import render_prompt
from pathlib import Path

from email_to_disk.llm import BaseLLMProvider, compute_chunk_budget, create_provider, split_text
from email_to_disk.settings import PipelineSettings, build_overrides, resolve_or_exit
from email_to_disk.archive import timestamps
from email_to_disk.archive.storage import (
    ANALYSIS_OUTPUT_NAMES,
    ANALYSIS_OUTPUT_PREFIXES,
    PIPELINE_OUTPUT_NAMES,
    ArchiveStorage,
    is_attachment_sidecar,
    is_generated_markdown,
)

# Written into every translation's front matter and matched on read. Any other
# value (or none) means the file was not produced by this stage.
GENERATOR = "email-to-disk.translate"

FRONT_MATTER_FENCE = "---"
# A byte-order mark before the opening fence is invisible in an editor but makes
# a startswith test fail, and a translation whose provenance block cannot be
# read is a translation the next run reads back in as a source.
UTF8_BOM = "\ufeff"
# A front-matter block is a handful of short lines; reading more than this to
# decide whether a file is our own output would mean reading every candidate
# document in the mailbox in full.
FRONT_MATTER_SCAN_BYTES = 4096

# Fixed instructional wrapper around each chunk (see build_chunk_prompt),
# matching the analysis stage's default allowance.
PROMPT_OVERHEAD_TOKENS = 400

# Output tokens expected per input token. Translation is the one stage whose
# response is as long as its input - extraction returns a short record set, a
# translation returns the whole document again - and German renders longer than
# English on top of that, so the reserve is sized *above* parity rather than at
# the flat 1024 tokens the analyzers use. See compute_translation_budget.
RESPONSE_EXPANSION = 1.35


class TranslationError(RuntimeError):
    """A file could not be translated completely; nothing is written for it."""


# ---------------------------------------------------------------------------
# Provenance front matter
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Provenance:
    """What a translation records about itself at write time."""

    source_file: str
    source_language: str
    target_language: str
    generated_at: str = ""
    generated_by: str = GENERATOR


def format_front_matter(provenance: Provenance) -> str:
    """Render ``provenance`` as a fenced ``key: value`` block, trailing newline included.

    Deliberately not YAML-the-library: this is five flat string fields, and the
    project takes no parser dependency for them. Values are single-line by
    construction (a filename and two language names), and ``parse_front_matter``
    splits on the first colon only, so a colon inside a filename round-trips.
    """
    lines = [
        FRONT_MATTER_FENCE,
        f"generated_by: {provenance.generated_by}",
        f"source_file: {provenance.source_file}",
        f"source_language: {provenance.source_language}",
        f"target_language: {provenance.target_language}",
        f"generated_at: {provenance.generated_at}",
        FRONT_MATTER_FENCE,
        "",
    ]
    return "\n".join(lines) + "\n"


def parse_front_matter(text: str) -> Provenance | None:
    """Read *our* provenance block from the head of ``text``, or None.

    None means "not a file this stage wrote", which covers a document with no
    front matter, a malformed block, and a block written by something else -
    all three are treated identically on purpose: only a positive, recognised
    record counts as proof of authorship.

    A leading UTF-8 BOM is stripped first. This stage does not write one, but an
    editor or another tool that rewrites a translation may add one, and the
    consequence of not reading past it is not a cosmetic misparse: the file
    stops being recognised as our output and the next run translates it again.
    """
    text = text.removeprefix(UTF8_BOM)
    if not text.startswith(FRONT_MATTER_FENCE):
        return None

    lines = text.splitlines()
    if not lines or lines[0].strip() != FRONT_MATTER_FENCE:
        return None

    fields: dict[str, str] = {}
    for line in lines[1:]:
        if line.strip() == FRONT_MATTER_FENCE:
            break
        key, separator, value = line.partition(":")
        if not separator:
            return None
        fields[key.strip()] = value.strip()
    else:
        return None  # unterminated block

    if fields.get("generated_by") != GENERATOR:
        return None
    return Provenance(
        source_file=fields.get("source_file", ""),
        source_language=fields.get("source_language", ""),
        target_language=fields.get("target_language", ""),
        generated_at=fields.get("generated_at", ""),
        generated_by=GENERATOR,
    )


def read_provenance(path: Path) -> Provenance | None:
    """``parse_front_matter`` applied to the head of a file on disk."""
    try:
        with Path(path).open("r", encoding="utf-8", errors="ignore") as handle:
            head = handle.read(FRONT_MATTER_SCAN_BYTES)
    except OSError:
        return None
    return parse_front_matter(head)


# ---------------------------------------------------------------------------
# Which files may be read, and which may be written
# ---------------------------------------------------------------------------


def _sibling_names(path: Path) -> set[str]:
    try:
        return {p.name for p in Path(path).parent.iterdir()}
    except OSError:
        return set()


def _is_analysis_output(name: str) -> bool:
    return name in ANALYSIS_OUTPUT_NAMES or name.startswith(ANALYSIS_OUTPUT_PREFIXES)


def _looks_like_translation(name: str, sibling_names: set[str], languages: tuple[str, ...]) -> bool:
    """Filename fallback for files written before provenance existed.

    Reuses ``storage.is_generated_markdown`` for the general case rather than
    re-deriving the rules, and keeps the one piece of its precedence that
    matters here ahead of everything else: a file that is demonstrably the
    sidecar of an attachment on disk is an input whatever its name looks like,
    so ``report_German.pdf`` next to ``report_German.md`` stays extracted text
    rather than becoming a translation of ``report.md``.

    What this function adds is an ordering that function cannot have. Analysis
    output is a *source* here - ``unit_summary.md`` is generated, but by a
    different stage, which makes it a perfectly good thing to translate - and
    the legacy ``summary_`` prefix is part of that inversion, because
    ``summary_2024.md`` is a dated summary rather than a translation. But
    ``summary_German.md`` matches that prefix too, so the configured-language
    suffix is tested **before** the prefix. With the prefix first, the
    translation of a legacy ``summary.md`` read as a source and was translated
    a second time into ``summary_German_German.md``.
    """
    if not name.endswith(".md"):
        return False
    if name in ANALYSIS_OUTPUT_NAMES:
        return False
    if is_attachment_sidecar(name, sibling_names):
        return False
    stem = name[:-3]
    if any(language and stem.endswith(f"_{language}") for language in languages):
        return True
    if name.startswith(ANALYSIS_OUTPUT_PREFIXES):
        return False
    return is_generated_markdown(name, sibling_names, languages)


def is_translation_output(path: Path, languages: tuple[str, ...]) -> bool:
    """True when ``path`` is a translation this stage produced.

    Record first, guess second: a recognised front-matter block is proof, and
    the filename rules only decide the pre-provenance case.
    """
    path = Path(path)
    if read_provenance(path) is not None:
        return True
    return _looks_like_translation(path.name, _sibling_names(path), languages)


def output_path_for(source: Path, target_language: str) -> Path:
    """``report.pdf.md`` -> ``report.pdf_German.md``, next to its source."""
    source = Path(source)
    return source.with_name(f"{source.stem}_{target_language}.md")


def refusal_reason(output: Path, languages: tuple[str, ...]) -> str | None:
    """Why ``output`` must not be written, or None when writing it is safe.

    The one destructive thing this stage can do is write onto a file somebody
    else produced, so the checks are ordered by how much they prove: our own
    front matter, then "this is the extracted text of an attachment sitting in
    the same folder", then the filename shape of a translation from before
    provenance existed, then the pipeline's own reserved filenames. Anything
    that reaches the end is refused - unknown authorship is not permission.

    The pre-provenance allowance sits ahead of the reserved names because the
    two overlap on one name: ``summary_German.md`` is the translation of the
    legacy ``summary.md`` and also matches the ``summary_`` analysis prefix.
    Refusing it as an analysis file first was a stuck state - ``--force`` could
    not upgrade the old translation, and its source was refused on the old
    translation's account. ``summary.md`` itself, and a dated
    ``summary_2024.md``, are still refused.
    """
    output = Path(output)
    if not output.exists():
        return None

    if read_provenance(output) is not None:
        return None

    siblings = _sibling_names(output)
    if is_attachment_sidecar(output.name, siblings):
        return "it holds the extracted text of an attachment in the same folder"
    if _looks_like_translation(output.name, siblings, languages):
        return None  # a translation from a run that predates provenance
    if output.name in PIPELINE_OUTPUT_NAMES or _is_analysis_output(output.name):
        return "it is a file the pipeline itself maintains"

    return "it was not written by the translate stage"


def translation_languages(settings: PipelineSettings) -> tuple[str, ...]:
    """Both configured languages, for the filename fallback (see storage.is_generated_markdown)."""
    return tuple(
        lang
        for lang in (settings.translation.target_language, settings.translation.source_language)
        if lang
    )


# ---------------------------------------------------------------------------
# Prompting and chunking
# ---------------------------------------------------------------------------


def build_system_prompt(from_lang: str, to_lang: str, prompt_dir: str | None = None) -> str:
    return render_prompt(
        "translation_system", prompt_dir, from_lang=from_lang, to_lang=to_lang
    )


def build_chunk_prompt(
        chunk: str,
        from_lang: str,
        to_lang: str,
        part: int = 1,
        total: int = 1,
        prompt_dir: str | None = None,
) -> str:
    """The per-chunk instruction wrapper.

    A chunk is announced as an excerpt when there is more than one, so the model
    neither writes a closing paragraph for a document that continues nor tries
    to reconstruct the part it was not shown. The two cases are two prompt
    files rather than one file with a conditional, because a prompt file is
    prose and a branch is not.
    """
    name = "translation_chunk_part" if total > 1 else "translation_chunk"
    extra = {"part": part, "total": total} if total > 1 else {}
    return render_prompt(
        name,
        prompt_dir,
        chunk=chunk,
        from_upper=from_lang.upper(),
        to_upper=to_lang.upper(),
        **extra,
    )


def compute_translation_budget(system_prompt: str, num_ctx: int) -> int:
    """Token budget for one chunk of a *translation* prompt.

    Analysis can reserve a flat 1024 tokens for its answer because the answer is
    a handful of records however long the input was. A translation returns the
    whole input again, so the reserve has to scale with the chunk instead: the
    window left after the system prompt and the instructional wrapper is divided
    between input and output at ``1 : RESPONSE_EXPANSION``. The split is above
    parity because the target text is usually longer than the source - German
    compounds and inflections against an English original, and non-English text
    costs more tokens per character under most tokenizers.

    Both halves go through ``compute_chunk_budget`` so the "num_ctx too small
    for the overhead" error stays that function's to raise.
    """
    available = compute_chunk_budget(
        num_ctx,
        system_prompt=system_prompt,
        prompt_overhead_tokens=PROMPT_OVERHEAD_TOKENS,
        response_reserve_tokens=0,
    )
    budget = max(1, int(available / (1 + RESPONSE_EXPANSION)))
    return compute_chunk_budget(
        num_ctx,
        system_prompt=system_prompt,
        prompt_overhead_tokens=PROMPT_OVERHEAD_TOKENS,
        response_reserve_tokens=available - budget,
    )


def reassemble(parts: list[str], chunk_count: int) -> str:
    """Join translated chunks in order, refusing anything short of all of them.

    The post-condition is the point. Chunks are translated independently and a
    failed or empty one is indistinguishable from a short passage once the text
    is concatenated, so "every chunk produced something" is asserted here rather
    than assumed - a partial translation must fail loudly instead of being
    written out as a complete-looking file.
    """
    if len(parts) != chunk_count:
        raise TranslationError(
            f"reassembly accounts for {len(parts)} of {chunk_count} chunk(s)"
        )
    missing = [i for i, part in enumerate(parts, 1) if not part.strip()]
    if missing:
        raise TranslationError(
            f"chunk(s) {', '.join(str(i) for i in missing)} of {chunk_count} came back empty"
        )
    return "\n\n".join(part.strip() for part in parts)


def translate_markdown_content(
        llm: BaseLLMProvider,
        text_content: str,
        from_lang: str = "English",
        to_lang: str = "German",
        *,
        num_ctx: int,
        prompt_dir: str | None = None,
) -> str:
    """Translate a whole document, chunking it if it exceeds the context window.

    Chunks are reassembled in order with no overlap. Overlap is what analysis
    uses to stop a fact straddling a boundary from being lost by both sides, but
    a translation reproduces its input rather than summarising it, so overlapped
    text would come back twice and appear in the output as a duplicated
    paragraph. ``split_text`` breaks on paragraph boundaries, which is where a
    translation can be cut without losing the thread anyway.
    """
    system_prompt = build_system_prompt(from_lang, to_lang, prompt_dir)
    budget_tokens = compute_translation_budget(system_prompt, num_ctx)
    chunks = split_text(text_content, budget_tokens, overlap_tokens=0)
    if not chunks:
        return ""

    parts: list[str] = []
    for index, chunk in enumerate(chunks, 1):
        prompt = build_chunk_prompt(
            chunk, from_lang, to_lang, part=index, total=len(chunks),
            prompt_dir=prompt_dir,
        )
        parts.append(llm.generate(prompt, system_prompt=system_prompt) or "")
    return reassemble(parts, len(chunks))


# ---------------------------------------------------------------------------
# The stage
# ---------------------------------------------------------------------------

TRANSLATED = "translated"
SKIPPED = "skipped"
REFUSED = "refused"
FAILED = "failed"


@dataclass(frozen=True)
class TranslationResult:
    """One source file's outcome, so a caller can tell the four apart."""

    source: Path
    output: Path | None
    status: str
    message: str = ""

    @property
    def ok(self) -> bool:
        return self.status == TRANSLATED


def collect_sources(settings: PipelineSettings) -> list[Path]:
    """The files to translate: an explicit ``--files`` list, or a mailbox traversal.

    Only Markdown is accepted. A message body, an ``.eml`` or an
    ``analysis.json`` handed over explicitly is dropped here rather than
    silently turned into a prompt: this stage translates Markdown documents, and
    the pipeline's structured artifacts are not documents.
    """
    if settings.files:
        sources: list[Path] = []
        for name in settings.files:
            path = Path(name).resolve()
            if not path.is_file():
                print(f"⚠️  Not found, skipping: {name}")
            elif path.suffix.lower() != ".md":
                print(f"⚠️  Not a Markdown file, skipping: {name}")
            else:
                sources.append(path)
        return sources

    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    return storage.find_markdown_files(
        patterns=list(settings.patterns) or None,
        exclude_patterns=list(settings.exclude_patterns) or None,
    )


def translate_files(settings: PipelineSettings) -> list[TranslationResult]:
    """Translate every selected file, returning one result per file.

    A provider failure is recorded against the file it happened on and the batch
    continues: one unreadable document, or one prompt the model chokes on, is
    not a reason to abandon the other several hundred.
    """
    from_lang = settings.translation.source_language
    to_lang = settings.translation.target_language
    languages = translation_languages(settings)

    if settings.inplace:
        # Removed rather than restricted. In-place only ever meant "write the
        # translation over its source", and a source is by definition a file
        # this stage did not create - the extracted sidecar, summary or body it
        # is translating. Restricting the flag to files translation itself
        # produced would leave it with an empty domain (those files are never
        # inputs), i.e. a flag that silently does nothing, which is worse than
        # one that is gone.
        print(
            "⚠️  --inplace is no longer supported: it overwrote extracted text that"
            " cannot be recovered.\n"
            f"    Writing '<name>_{to_lang}.md' alongside each source instead."
        )

    sources = collect_sources(settings)
    if not sources:
        print("No matching Markdown files found to translate.")
        return []

    print(f"Targeting {len(sources)} Markdown file(s) for translation.")
    print(
        f"Translating: {from_lang} -> {to_lang} using {settings.llm.provider} model"
        f" '{settings.llm.model}'...\n"
    )

    llm = create_provider(settings.llm)
    try:
        llm.check_health()
    except RuntimeError as e:
        print(f"❌ Preflight check failed, aborting before translating any file: {e}")
        return []

    results: list[TranslationResult] = []
    for index, source in enumerate(sources, 1):
        # Between files, which is the only place it can be: one translation is
        # a blocking model call per chunk.
        if control.wait_while_paused(settings.output_dir, model_backed=True).is_stopping:
            # Consumed here, so the re-run this message asks for is not born
            # already stopped.
            control.honor_stop(settings.output_dir)
            print(
                f"\n⏹  Stopped early at file {index} of {len(sources)}. Everything "
                f"written stays; re-run the same command to continue."
            )
            break
        prefix = f"[{index}/{len(sources)}]"
        results.append(_translate_one(llm, source, settings, languages, prefix))

    translated = sum(1 for r in results if r.status == TRANSLATED)
    refused = sum(1 for r in results if r.status == REFUSED)
    failed = sum(1 for r in results if r.status == FAILED)
    print(f"\nFinished translating {translated}/{len(sources)} files to {to_lang}.")
    if refused:
        print(f"{refused} file(s) left untouched to avoid overwriting existing content.")
    if failed:
        print(f"{failed} file(s) failed; their previous content was left as it was.")
    return results


def _translate_one(
        llm: BaseLLMProvider,
        source: Path,
        settings: PipelineSettings,
        languages: tuple[str, ...],
        prefix: str,
) -> TranslationResult:
    to_lang = settings.translation.target_language

    if is_translation_output(source, languages):
        # Unconditional, and deliberately not subject to --force: --force says
        # whether a *new* translation may replace an old one, never whether the
        # stage may read its own output back in and re-translate it.
        print(f"{prefix} Skipped (already a translation): {source.name}")
        return TranslationResult(source, None, SKIPPED, "source is translation output")

    output = output_path_for(source, to_lang)
    reason = refusal_reason(output, languages)
    if reason is not None:
        print(f"{prefix} Refused: would overwrite {output.name} - {reason}.")
        return TranslationResult(source, output, REFUSED, reason)

    if output.exists() and not settings.force:
        print(f"{prefix} Skipped (already exists): {output.name}")
        return TranslationResult(source, output, SKIPPED, "output already exists")

    try:
        content = source.read_text(encoding="utf-8", errors="ignore")
    except OSError as e:
        print(f"❌ Error reading {source.name}: {e}")
        return TranslationResult(source, output, FAILED, str(e))

    if not content.strip():
        print(f"{prefix} Skipped (empty): {source.name}")
        return TranslationResult(source, output, SKIPPED, "source is empty")

    print(f"{prefix} Translating: {source.name} -> {output.name}")
    try:
        translated = translate_markdown_content(
            llm,
            content,
            from_lang=settings.translation.source_language,
            to_lang=to_lang,
            num_ctx=settings.llm.num_ctx,
            prompt_dir=settings.analysis.prompt_dir or None,
        )
        if not translated.strip():
            raise TranslationError("the model returned nothing")
        write_translation(output, translated, source, settings)
    except (TranslationError, ValueError, OSError) as e:
        print(f"❌ Error translating {source.name}: {e}")
        return TranslationResult(source, output, FAILED, str(e))
    except Exception as e:  # a provider is free to raise anything
        print(f"❌ Error translating {source.name}: {e}")
        return TranslationResult(source, output, FAILED, str(e))

    return TranslationResult(source, output, TRANSLATED)


def write_translation(
        output: Path,
        translated: str,
        source: Path,
        settings: PipelineSettings,
) -> Path:
    """Write the translation with its provenance block on top."""
    provenance = Provenance(
        source_file=Path(source).name,
        source_language=settings.translation.source_language,
        target_language=settings.translation.target_language,
        generated_at=timestamps.now(),
    )
    Path(output).write_text(
        format_front_matter(provenance) + translated.lstrip("\n"), encoding="utf-8"
    )
    return Path(output)


def translate_markdown_exports(settings: PipelineSettings) -> int:
    """Translate the selected Markdown files; returns how many were translated."""
    return sum(1 for result in translate_files(settings) if result.ok)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Translate specific Markdown files or search directory using patterns."
    )
    parser.add_argument(
        "--files",
        nargs="+",
        default=None,
        help="Explicit list of concrete Markdown file paths to translate",
    )
    parser.add_argument(
        "--archive-dir",
        "--dir",
        dest="dir",
        type=str,
        default=None,
        help="The archive this pipeline owns: where units are written and analysed",
    )
    parser.add_argument(
        "--patterns",
        nargs="+",
        default=None,
        help="Inclusion glob patterns when traversing directory (e.g. 'summary.md' 'invoice*.md')",
    )
    parser.add_argument(
        "--exclude-patterns",
        nargs="+",
        default=None,
        help="Exclusion glob patterns when traversing directory (e.g. 'MASTER_TIMELINE.md')",
    )
    parser.add_argument("--from-lang", type=str, default=None)
    parser.add_argument("--to-lang", type=str, default=None)
    parser.add_argument("--model", type=str, default=None)
    parser.add_argument(
        "--host",
        type=str,
        default=None,
        help="LLM server URL. With --remote openai and this unset, https://api.openai.com/v1",
    )
    parser.add_argument(
        "--remote",
        type=str,
        default=None,
        metavar="PROVIDER",
        help="Use this provider off-machine for THIS run only",
    )
    parser.add_argument(
        "--num-ctx",
        type=str,
        default=None,
        help="Model context window; accepts 32768 or the shorthand '32k' (default: 16k)",
    )
    parser.add_argument(
        "--inplace",
        action="store_true",
        default=None,
        help="Deprecated and ignored: translations are always written to a new file",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        default=None,
        help="Re-translate files whose translation already exists",
    )

    args = parser.parse_args()

    settings = resolve_or_exit(overrides=build_overrides(args))
    translate_markdown_exports(settings)


if __name__ == "__main__":
    main()
