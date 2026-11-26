"""``summarize --explain N``: read the model's reasoning instead of guessing it.

Why this exists. Prompt rules here have been tuned from output statistics -
``other`` at 10.3% of events, ``statement`` at 47% - which say *that* the
vocabulary is being misused but never *why*. A rule can be rewritten three times
against numbers like those without learning whether the model read it, weighed
it and rejected it, or never considered it at all. The model will say, if asked.

What this observes, and what it does not. Two measurements against a live server
(recorded as bug 40 in ``docs/bugs/llm.md``) decided the design:

- With the schema grammar in force, the model emits **no deliberation at all**:
  the answer is the entire output. A thinking capture on the production path
  returns nothing worth reading.
- Drop the grammar and the model reasons at length - 1196 characters of
  "Thinking Process" for a question that asked for a single word.

So the trace is of the model reasoning about **the prompt**, unconstrained. That
is the right instrument for "is rule 4 doing anything", and the wrong one for
"why did this run produce that record". The distinction is stated in the report
header too, because a diagnostic whose limits live only in its source will be
over-read by whoever runs it.

Nothing here writes an ``analysis.json``, a ``unit_summary.md`` or a timeline.
An explain run cannot damage an analysis. It writes ``EXPLAIN.json`` (the record)
and ``EXPLAIN.md`` (rendered from it) beside each traced unit, and a run report
at the archive root rendered from those records.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path
from typing import Any

from email_to_disk.analysis.analyzers.structured import (
    chunk_budget_for,
    chunk_prompts,
    system_prompt_for,
)
from email_to_disk.analysis.progress import SHOW_OUTPUT_NOTICE, output_block
from email_to_disk.analysis.prompts import extraction_schema_id, prompt_id, prompt_path
from email_to_disk.analysis.pipeline import _translation_languages, select_unit_dirs
from email_to_disk.analysis.quoted_readings import (
    QuotedOriginals,
    archived_quotes_as_context,
)
from email_to_disk.archive import timestamps
from email_to_disk.archive.display import shown_path
from email_to_disk.archive.storage import (
    ANALYSIS_FILENAME,
    EXPLAIN_FILENAME,
    EXPLAIN_RECORD_FILENAME,
    ArchiveStorage,
    atomic_write_text,
)
from email_to_disk.llm import create_provider
from email_to_disk.settings import PipelineSettings

# A ceiling, not a default, and set from a measurement rather than a guess.
# The first real run cost 438 seconds for ONE message on qwen3.5:9b - a
# four-line German email with no attachments - and still hit the 4096-token cap
# mid-thought. Unconstrained deliberation is simply enormous: the model
# enumerated all eight kinds, argued both sides of one marginal `statement`, and
# spent a paragraph on what format the `language` field wants.
#
# At that rate 10 messages is already over an hour. The number is deliberately
# small because every trace here is meant to be read by a person; wanting more
# than this is wanting a measurement, and `report` is the command for that.
MAX_EXPLAIN = 10

# A conservative floor for a local 9B on consumer hardware. Being wrong low
# only costs a warning; being silent costs the whole generation, because a
# read-phase timeout is deliberately never retried.
TOKENS_PER_SECOND_FLOOR = 10.0

EXPLAIN_RECORD_VERSION = 1

GRAMMAR_OFF_CAVEAT = (
    "**Read this as a diagnostic of the prompt, not of a run.** The traces "
    "below were produced with the JSON schema grammar switched OFF, because "
    "with the grammar in force the model emits no deliberation at all - the "
    "answer is its entire output. That makes this the right instrument for "
    "asking whether a rule in the system prompt is being read and weighed, "
    "and the wrong one for asking why a particular `analysis.json` came out as "
    "it did."
)


@dataclass(frozen=True)
class ExplainChunk:
    """One unconstrained call: one source file, or one part of a split file."""

    label: str
    thinking: str
    answer: str
    done_reason: str
    elapsed_s: float


@dataclass(frozen=True)
class ExplainTrace:
    """One unit's explain record. ``EXPLAIN.md`` is rendered from this."""

    unit: str
    subject: str
    sent_at: str
    generated_at: str
    model: str
    prompt_id: str
    prompt_path: str
    prompt_text: str
    schema_id: str
    chunk_budget: int
    num_predict: int | None
    analysis_prompt_hash: str
    chunks: tuple[ExplainChunk, ...]

    @property
    def stale(self) -> bool:
        """True when a stored analysis was asked a different question.

        Empty ``analysis_prompt_hash`` means there is no analysis beside this
        trace, not that the ids match. A missing analysis is not a disagreement.
        """
        return (
            bool(self.analysis_prompt_hash)
            and self.analysis_prompt_hash != self.prompt_id
        )


@dataclass(frozen=True)
class _PromptStamp:
    text: str
    path: str
    prompt_id: str
    schema_id: str
    chunk_budget: int
    model: str
    num_predict: int | None


def explain_mailbox(
    settings: PipelineSettings, limit: int, only_units: Sequence[str] = ()
) -> int:
    """Trace the model's reasoning over ``limit`` units. Returns an exit code.

    Without ``only_units`` that is the first ``limit`` in archive order. With
    it, exactly the units named, in the order given and at most ``limit`` of
    them, resolved - and a missing one refused - by the same code
    ``summarize --unit`` uses, so a name means the same thing to both. The cap
    is checked first: a list of names is not a way past ``MAX_EXPLAIN``.
    """
    if limit < 1:
        print(f"❌ --explain needs a positive number of messages, got {limit}.")
        return 2
    if limit > MAX_EXPLAIN:
        print(
            f"❌ --explain is capped at {MAX_EXPLAIN} messages, got {limit}. It runs the model "
            f"with its thinking channel open, which costs several times an ordinary analysis "
            f"per message, and the output is meant to be read by hand rather than counted. "
            f"For counts over a whole archive, use 'report'."
        )
        return 2

    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    selected = select_unit_dirs(storage, only_units)
    if selected is None:
        return 2
    unit_dirs = selected[:limit]
    if not unit_dirs:
        print(f"No email folders found in {settings.output_dir}.")
        return 1
    if only_units and len(selected) > limit:
        print(
            f"--explain {limit} traces the first {limit} of the {len(selected)} units "
            f"named with --unit; the rest are not traced.\n"
        )

    llm = create_provider(settings.llm)
    try:
        llm.check_health()
    except RuntimeError as e:
        print(f"❌ Preflight check failed, aborting before tracing any email: {e}")
        return 1

    print(
        f"Explaining {len(unit_dirs)} message(s) with {settings.llm.model}, thinking channel ON.\n"
        f"No analysis.json, summary or timeline will be written.\n"
        f"Expect minutes per chunk: unconstrained reasoning is long, and every token "
        f"of it is generated at full price.\n"
    )
    if settings.show_output:
        print(f"{SHOW_OUTPUT_NOTICE}\n")
    _warn_if_budget_exceeds_timeout(settings)

    stamp = _stamp_for(settings)
    traces: list[ExplainTrace] = []
    failed = 0
    languages = _translation_languages(settings)
    # What `summarize` sends, not the file as loaded: a reply's quoted history
    # whose original is in the archive is a context block (bug 106).
    originals = QuotedOriginals.of(storage)

    for idx, unit_dir in enumerate(unit_dirs, 1):
        ctx = storage.load_unit(unit_dir, translation_languages=languages)
        if ctx is None:
            continue
        ctx = archived_quotes_as_context(ctx, originals)

        started = datetime.now()
        print(
            f"[{started:%H:%M:%S}] [{idx}/{len(unit_dirs)}] "
            f"Explaining: {shown_path(unit_dir, storage.archive_root)}..."
        )

        try:
            trace = _explain_one(ctx, llm, settings, stamp)
        except NotImplementedError as e:
            # The provider has no thinking channel. Nothing to salvage, and it
            # will be true for every remaining message, so stop rather than
            # print it N times.
            print(f"❌ {e}")
            return 1
        except Exception as e:
            print(
                f"❌ Error explaining {shown_path(unit_dir, storage.archive_root)}: {e}"
            )
            failed += 1
            continue

        elapsed = (datetime.now() - started).total_seconds()
        print(f"   {elapsed:.1f}s")
        _write_unit_trace(ctx.unit_dir, trace)
        traces.append(trace)

    if not traces:
        print("\nNothing was traced, so no report was written.")
        return 1

    destination = settings.output_dir / EXPLAIN_FILENAME
    atomic_write_text(destination, render_run_markdown(traces, failed=failed))
    print(
        f"\nFinished. {len(traces)} traced, {failed} failed. "
        f"Written beside each unit and to {shown_path(destination, storage.archive_root)}."
    )
    return 0


def _stamp_for(settings: PipelineSettings) -> _PromptStamp:
    text = system_prompt_for(settings)
    try:
        path = str(
            prompt_path("structured_system", settings.analysis.prompt_dir or None)
        )
    except OSError:
        path = "<unavailable>"
    return _PromptStamp(
        text=text,
        path=path,
        prompt_id=prompt_id(
            text, settings.analysis.prompt_dir or None, settings=settings
        ),
        schema_id=extraction_schema_id(),
        chunk_budget=chunk_budget_for(settings),
        model=settings.llm.model,
        num_predict=settings.llm.num_predict,
    )


def _explain_one(
    ctx, llm, settings: PipelineSettings, stamp: _PromptStamp
) -> ExplainTrace:
    chunks: list[ExplainChunk] = []
    plan = chunk_prompts(ctx, settings)
    planned = sum(len(prompts) for _, prompts in plan)
    for filename, prompts in plan:
        for part_no, prompt in enumerate(prompts, 1):
            part = "" if len(prompts) == 1 else f" (part {part_no} of {len(prompts)})"
            label = f"{filename}{part}"
            # Printed BEFORE the call, not after. A single chunk can hold the
            # terminal for ten minutes, and a command that prints nothing for
            # ten minutes is indistinguishable from a hung one. The trace keeps
            # the unit-relative ``label``; the screen names the file in the archive.
            chunk_started = datetime.now()
            source = shown_path(ctx.unit_dir / filename, settings.output_dir)
            print(
                f"   [{chunk_started:%H:%M:%S}] asking about {source}{part}...",
                flush=True,
            )
            completion = llm.generate_explained(prompt, system_prompt=stamp.text)
            elapsed = (datetime.now() - chunk_started).total_seconds()
            print(
                f"   [{datetime.now():%H:%M:%S}] {len(completion.thinking)} chars of reasoning"
                f" in {elapsed:.1f}s",
                flush=True,
            )
            if settings.show_output:
                # What this trace captured, as EXPLAIN.json will hold it: the
                # one place on this code path where reasoning exists to show.
                print(
                    output_block(
                        len(chunks) + 1,
                        planned,
                        response=completion.text,
                        thinking=completion.thinking,
                    ),
                    flush=True,
                )
            chunks.append(
                ExplainChunk(
                    label=label,
                    thinking=completion.thinking,
                    answer=completion.text,
                    done_reason=completion.done_reason,
                    elapsed_s=round(elapsed, 1),
                )
            )
    return ExplainTrace(
        unit=ctx.unit_name,
        subject=ctx.subject or "",
        sent_at=ctx.sent_at or ctx.date_str or "",
        generated_at=timestamps.now(),
        model=stamp.model,
        prompt_id=stamp.prompt_id,
        prompt_path=stamp.path,
        prompt_text=stamp.text,
        schema_id=stamp.schema_id,
        chunk_budget=stamp.chunk_budget,
        num_predict=stamp.num_predict,
        analysis_prompt_hash=_stored_prompt_hash(ctx.unit_dir),
        chunks=tuple(chunks),
    )


def _stored_prompt_hash(unit_dir: Path) -> str:
    """The prompt id ``analysis.json`` carries, if any.

    Reads the file as JSON and nothing else. ``store.load`` can migrate and
    rewrite; an explain run must not touch an analysis.
    """
    path = Path(unit_dir) / ANALYSIS_FILENAME
    if not path.is_file():
        return ""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return ""
    if not isinstance(payload, dict):
        return ""
    return str(payload.get("prompt_hash") or "")


def _write_unit_trace(unit_dir: Path, trace: ExplainTrace) -> None:
    atomic_write_text(
        Path(unit_dir) / EXPLAIN_RECORD_FILENAME,
        json.dumps(trace_to_dict(trace), indent=2, ensure_ascii=False) + "\n",
    )
    atomic_write_text(Path(unit_dir) / EXPLAIN_FILENAME, render_unit_markdown(trace))


def _warn_if_budget_exceeds_timeout(settings: PipelineSettings) -> None:
    """Say so when num_predict cannot physically finish inside llm.timeout.

    Raising num_predict without raising the timeout does not buy a longer
    answer - it moves the failure from truncation to timeout, and costs the
    full wall clock first. Worth one line before the wait, not after it.
    """
    budget = settings.llm.num_predict
    if not budget:
        return
    needed = budget / TOKENS_PER_SECOND_FLOOR
    if needed <= settings.llm.timeout:
        return
    print(
        f"⚠️  llm.num_predict is {budget} tokens but llm.timeout is only "
        f"{settings.llm.timeout}s. At ~{TOKENS_PER_SECOND_FLOOR:.0f} tokens/s that "
        f"budget needs ~{needed:.0f}s, so a long trace will time out rather than "
        f"finish. Raise --timeout to at least {int(needed) + 60}, or lower "
        f"--num-predict.\n"
    )


def trace_to_dict(trace: ExplainTrace) -> dict[str, Any]:
    return {
        "schema_version": EXPLAIN_RECORD_VERSION,
        "unit": trace.unit,
        "subject": trace.subject,
        "sent_at": trace.sent_at,
        "generated_at": trace.generated_at,
        "model": trace.model,
        "prompt_id": trace.prompt_id,
        "prompt_path": trace.prompt_path,
        "prompt_text": trace.prompt_text,
        "schema_id": trace.schema_id,
        "chunk_budget": trace.chunk_budget,
        "num_predict": trace.num_predict,
        "analysis_prompt_hash": trace.analysis_prompt_hash,
        "chunks": [
            {
                "label": chunk.label,
                "thinking": chunk.thinking,
                "answer": chunk.answer,
                "done_reason": chunk.done_reason,
                "elapsed_s": chunk.elapsed_s,
            }
            for chunk in trace.chunks
        ],
    }


def _quote_block(heading: str, body: str) -> str:
    if not body.strip():
        return f"**{heading}:** _(empty)_\n"
    return f"**{heading}:**\n\n```\n{body.strip()}\n```\n"


def _chunk_markdown(chunk: ExplainChunk, *, num_predict: int | None) -> str:
    parts = [f"### {chunk.label}\n"]
    if chunk.done_reason == "length":
        # A trace cut mid-sentence is worse than useless: it invites a
        # conclusion drawn from reasoning the model had not finished.
        parts.append(
            f"> ⚠️ **Truncated at the {num_predict}-token limit.** "
            f"The reasoning below is incomplete - raise `llm.num_predict` before "
            f"drawing anything from it.\n"
        )
    parts.append(_quote_block("Reasoning", chunk.thinking))
    parts.append(_quote_block("Answer", chunk.answer))
    return "\n".join(parts)


def _stale_banner(trace: ExplainTrace) -> str:
    if not trace.stale:
        return ""
    return (
        f"> ⚠️ **This trace and `analysis.json` were produced under different prompts.** "
        f"Trace id `{trace.prompt_id}` · analysis id `{trace.analysis_prompt_hash}`. "
        f"The reasoning below is about the prompt `--explain` ran, not necessarily "
        f"the one that wrote the records in this folder.\n\n"
    )


def render_unit_markdown(trace: ExplainTrace) -> str:
    """The per-folder file a person reads against one `analysis.json`."""
    parts = [
        "# Prompt reasoning trace\n\n",
        f"{GRAMMAR_OFF_CAVEAT}\n\n",
        _stale_banner(trace),
        f"**Unit:** `{trace.unit}`  \n",
        f"**Subject:** {trace.subject or '(none)'}  \n",
        f"**Sent:** {trace.sent_at or '(unknown)'}\n\n",
        f"Prompt `{trace.prompt_path}` · id `{trace.prompt_id}` "
        f"(prompt text, template, context rule, chunking and decoding settings, "
        f"and schema `{trace.schema_id}`)\n\n",
        f"Generated {trace.generated_at} · model `{trace.model}` · "
        f"chunk budget {trace.chunk_budget} tokens, num_predict {trace.num_predict}\n\n",
        "The system prompt this trace responds to:\n\n",
        f"```\n{trace.prompt_text}\n```\n\n",
    ]
    if not trace.chunks:
        parts.append("_No source documents to send._\n")
        return "".join(parts)
    parts.append("---\n\n")
    parts.append(
        "\n".join(
            _chunk_markdown(c, num_predict=trace.num_predict) for c in trace.chunks
        )
    )
    return "".join(parts)


def render_run_markdown(traces: list[ExplainTrace], *, failed: int) -> str:
    """The archive-root report: one run, many units, prompt embedded once."""
    first = traces[0]
    header = [
        "# Prompt reasoning traces\n",
        f"\nPrompt `{first.prompt_path}` · id `{first.prompt_id}` "
        f"(prompt text, template, context rule, chunking and decoding settings, "
        f"and schema `{first.schema_id}`)\n",
        f"Generated {first.generated_at} · model `{first.model}` · ",
        f"{len(traces)} message(s) traced, {failed} failed · ",
        f"chunk budget {first.chunk_budget} tokens, num_predict {first.num_predict}\n",
        f"\n{GRAMMAR_OFF_CAVEAT} The records a real run produces are not shown "
        f"here and were not written.\n",
        "\nThe system prompt these traces respond to:\n",
        f"\n```\n{first.prompt_text}\n```\n",
        "\n---\n",
    ]
    sections = []
    for trace in traces:
        bits = [
            f"## {trace.unit}\n",
            f"**Subject:** {trace.subject or '(none)'}  ",
            f"**Sent:** {trace.sent_at or '(unknown)'}\n",
        ]
        if trace.stale:
            bits.append(_stale_banner(trace))
        if not trace.chunks:
            bits.append("_No source documents to send._\n")
        else:
            bits.extend(
                _chunk_markdown(c, num_predict=trace.num_predict) for c in trace.chunks
            )
        sections.append("\n".join(bits))
    return "".join(header) + "\n".join(sections)
