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

Nothing here writes an ``analysis.json``, an ``email_summary.md`` or a timeline.
An explain run cannot damage an archive, which is what makes it safe to point at
one mid-project.
"""

from __future__ import annotations

from datetime import datetime

from email_to_disk.analysis.analyzers.structured import (
    chunk_budget_for,
    chunk_prompts,
    system_prompt_for,
)
from email_to_disk.analysis.prompts import extraction_schema_id, prompt_id, prompt_path
from email_to_disk.analysis.pipeline import _translation_languages
from email_to_disk.llm import create_provider
from email_to_disk.settings import PipelineSettings
from email_to_disk.archive.storage import EXPLAIN_FILENAME, ArchiveStorage, atomic_write_text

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


def explain_mailbox(settings: PipelineSettings, limit: int) -> int:
    """Trace the model's reasoning over the first ``limit`` messages. Returns an exit code."""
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

    storage = ArchiveStorage(settings.output_dir)
    unit_dirs = storage.list_unit_dirs()[:limit]
    if not unit_dirs:
        print(f"No email folders found in {settings.output_dir}.")
        return 1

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
    _warn_if_budget_exceeds_timeout(settings)

    sections: list[str] = []
    traced = failed = 0
    languages = _translation_languages(settings)

    for idx, unit_dir in enumerate(unit_dirs, 1):
        ctx = storage.load_unit(unit_dir, translation_languages=languages)
        if ctx is None:
            continue

        started = datetime.now()
        print(f"[{started:%H:%M:%S}] [{idx}/{len(unit_dirs)}] Explaining: {ctx.unit_name[:60]}...")

        try:
            section = _explain_one(ctx, llm, settings)
        except NotImplementedError as e:
            # The provider has no thinking channel. Nothing to salvage, and it
            # will be true for every remaining message, so stop rather than
            # print it N times.
            print(f"❌ {e}")
            return 1
        except Exception as e:
            print(f"❌ Error explaining {ctx.unit_name}: {e}")
            failed += 1
            continue

        elapsed = (datetime.now() - started).total_seconds()
        print(f"   {elapsed:.1f}s")
        sections.append(section)
        traced += 1

    if not sections:
        print("\nNothing was traced, so no report was written.")
        return 1

    report = _render_report(sections, settings, traced, failed)
    destination = settings.output_dir / EXPLAIN_FILENAME
    atomic_write_text(destination, report)
    print(f"\nFinished. {traced} traced, {failed} failed. Written to {destination}.")
    return 0


def _explain_one(ctx, llm, settings: PipelineSettings) -> str:
    """One message's traces, as a Markdown section."""
    parts: list[str] = [f"## {ctx.unit_name}\n", f"**Subject:** {ctx.subject or '(none)'}  "]
    parts.append(f"**Sent:** {ctx.sent_at or ctx.date_str or '(unknown)'}\n")

    prompt_count = 0
    for filename, prompts in chunk_prompts(ctx, settings):
        for part_no, prompt in enumerate(prompts, 1):
            prompt_count += 1
            label = filename if len(prompts) == 1 else f"{filename} (part {part_no} of {len(prompts)})"
            # Printed BEFORE the call, not after. A single chunk can hold the
            # terminal for ten minutes, and a command that prints nothing for
            # ten minutes is indistinguishable from a hung one.
            chunk_started = datetime.now()
            print(f"   [{chunk_started:%H:%M:%S}] asking about {label}...", flush=True)
            completion = llm.generate_explained(
                prompt, system_prompt=system_prompt_for(settings)
            )
            print(
                f"   [{datetime.now():%H:%M:%S}] {len(completion.thinking)} chars of reasoning"
                f" in {(datetime.now() - chunk_started).total_seconds():.1f}s",
                flush=True,
            )
            parts.append(f"### {label}\n")
            if completion.done_reason == "length":
                # A trace cut mid-sentence is worse than useless: it invites a
                # conclusion drawn from reasoning the model had not finished.
                parts.append(
                    f"> ⚠️ **Truncated at the {settings.llm.num_predict}-token limit.** "
                    f"The reasoning below is incomplete - raise `llm.num_predict` before "
                    f"drawing anything from it.\n"
                )
            parts.append(_quote_block("Reasoning", completion.thinking))
            parts.append(_quote_block("Answer", completion.text))

    if prompt_count == 0:
        parts.append("_No source documents to send._\n")
    return "\n".join(parts)


    # A conservative floor for a local 9B on consumer hardware. Being wrong low
    # only costs a warning; being silent costs the whole generation, because a
    # read-phase timeout is deliberately never retried.
TOKENS_PER_SECOND_FLOOR = 10.0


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


def _quote_block(heading: str, body: str) -> str:
    if not body.strip():
        return f"**{heading}:** _(empty)_\n"
    return f"**{heading}:**\n\n```\n{body.strip()}\n```\n"


def _render_report(
    sections: list[str], settings: PipelineSettings, traced: int, failed: int
) -> str:
    # Which prompt file, and which version of it. A trace that does not name the
    # prompt it explains is unfalsifiable a week later - and after twelve
    # iterations, a week later is exactly when it gets read.
    prompt = system_prompt_for(settings)
    try:
        source = prompt_path("structured_system", settings.analysis.prompt_dir or None)
    except OSError:
        source = "<unavailable>"

    header = [
        "# Prompt reasoning traces\n",
        # The same arguments the analyzer stamps with, or the id printed here
        # names a question no stored analysis was ever asked.
        f"\nPrompt `{source}` · id "
        f"`{prompt_id(prompt, settings.analysis.prompt_dir or None, settings=settings)}` "
        f"(prompt text, template, context rule, chunking and decoding settings, "
        f"and schema `{extraction_schema_id()}`)\n",
        f"Generated {datetime.now():%Y-%m-%d %H:%M} · model `{settings.llm.model}` · ",
        f"{traced} message(s) traced, {failed} failed · ",
        f"chunk budget {chunk_budget_for(settings)} tokens, "
        f"num_predict {settings.llm.num_predict}\n",
        "\n**Read this as a diagnostic of the prompt, not of a run.** The traces below were "
        "produced with the JSON schema grammar switched OFF, because with the grammar in force "
        "the model emits no deliberation at all - the answer is its entire output. That makes "
        "this the right instrument for asking whether a rule in the system prompt is being read "
        "and weighed, and the wrong one for asking why a particular `analysis.json` came out as "
        "it did. The records a real run produces are not shown here and were not written.\n",
        "\nThe system prompt these traces respond to:\n",
        f"\n```\n{prompt}\n```\n",
        "\n---\n",
    ]
    return "".join(header) + "\n".join(sections)
