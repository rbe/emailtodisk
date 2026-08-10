"""Typed-record extraction: chunked, schema-constrained, deterministically merged.

The model is asked for records, never for a timeline. Its sampling is
constrained by ``EXTRACTION_JSON_SCHEMA`` so malformed output is not a failure
mode, and every record must carry a verbatim quote so ``verify.py`` can throw
away anything the source does not actually say.

Chunking is mandatory here, not an optimisation. The predecessor fed
``content[:4000]`` to the model and silently lost the rest of every document;
a 100k-character attachment contributed its first page and nothing else. Every
source is split to the model's real context budget, each chunk is extracted
independently, and the typed records are merged in code.

Merging typed records is a real operation rather than string concatenation -
which is precisely why this design beats merging prose:

- events dedupe on date, precision, kind, subtype, normalised description
  **and the cited file and quote**, and union actors;
- action items dedupe on normalised description and owner, due, and likewise
  the cited file and quote;
- participants dedupe on ``(name, address, role)``.

The cited quote is in both record keys deliberately. Dedupe exists for one
fact recovered twice from overlapping chunks - which quote the same span - so
including the quote costs nothing there, while keeping two genuinely distinct
records from collapsing into one when the model describes both with the same
generic phrase. Losing a real record is unacceptable; keeping a near-duplicate
is merely noisy, and the renderer can show noise.

``reduce_all`` handles the recursive case where merged records still exceed the
budget, so an enormous document does not produce an unbounded single merge.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
import json
from typing import TYPE_CHECKING

from email_to_disk.analysis.analyzers.base import utc_timestamp
from email_to_disk.analysis.schema import (
    EXTRACTION_JSON_SCHEMA,
    SCHEMA_VERSION,
    ActionItem,
    EmailAnalysis,
    Event,
    Participant,
    action_item_from_dict,
    event_from_dict,
    participant_from_dict,
)
from email_to_disk.analysis.verify import normalise_for_matching
from email_to_disk.llm import compute_chunk_budget, estimate_tokens, map_reduce, reduce_all, split_text

if TYPE_CHECKING:
    from email_to_disk.llm import BaseLLMProvider
    from email_to_disk.settings import PipelineSettings
    from email_to_disk.storage import EmailContext


SYSTEM_PROMPT = (
    "You are a meticulous communications analyst. You extract structured, verifiable "
    "records from correspondence and attached documents.\n"
    "RULES:\n"
    "1. Work ENTIRELY in the source language of the text. Never translate anything, "
    "least of all quotes.\n"
    "2. Every event and action item MUST include a 'quote' copied VERBATIM, character "
    "for character, from the text you were given. If you cannot quote it, do not "
    "report it.\n"
    "3. Report only what the text states. Do not infer, embellish, or fill gaps.\n"
    "4. Use the fixed 'kind' vocabulary. Use 'other' with a short free-text 'subtype' "
    "only when nothing else fits.\n"
    "5. Give a partial date ('2024-07', '2024') with the matching 'precision' rather "
    "than inventing a day.\n"
    "6. Reply with JSON only."
)


@dataclass(frozen=True)
class ExtractionResult:
    """One chunk's typed records, or the merge of several chunks' worth."""

    language: str = ""
    gist: str = ""
    participants: tuple[Participant, ...] = ()
    events: tuple[Event, ...] = ()
    action_items: tuple[ActionItem, ...] = ()


def build_extraction_prompt(ctx: "EmailContext", filename: str, chunk: str, part: str = "") -> str:
    """Prompt for one chunk of one source file."""
    return f"""EXTRACT STRUCTURED RECORDS FROM THE FOLLOWING TEXT.

Message subject: {ctx.subject}
Message timestamp: {ctx.sent_at or ctx.date_str}
Source file: {filename}{part}

Quotes must be copied verbatim from the text below, and 'file' must be exactly
"{filename}".

--- BEGIN {filename} ---
{chunk}
--- END {filename} ---

Return a JSON object with these keys: language, gist, participants, events, action_items.
'gist' is one or two sentences in the source language. Return empty arrays where
there is nothing to report."""


def parse_extraction(payload: dict, filename: str) -> ExtractionResult:
    """Turn one raw model response into typed records.

    ``SourceRef.file`` is overwritten with the filename we actually sent rather
    than trusting the model's copy of it: we know which file the chunk came
    from, and a wrong filename would make an otherwise good record fail
    verification for the wrong reason.
    """
    if not isinstance(payload, dict):
        # A top-level array, string, number or null parses fine as JSON but
        # carries no records. Silently treating it as an empty extraction lost
        # the chunk with no error and no counter; raising routes it to the
        # per-email handler, which prints and counts it as a failure.
        raise TypeError(
            f"Model returned a JSON {type(payload).__name__} for {filename}, "
            "expected an object with the extraction keys."
        )

    def listed(key: str) -> list:
        value = payload.get(key)
        return value if isinstance(value, list) else []

    events = tuple(
        replace(event, source=replace(event.source, file=filename))
        for event in (event_from_dict(e) for e in listed("events"))
    )
    action_items = tuple(
        replace(item, source=replace(item.source, file=filename))
        for item in (action_item_from_dict(a) for a in listed("action_items"))
    )
    return ExtractionResult(
        language=str(payload.get("language", "") or "").strip(),
        gist=str(payload.get("gist", "") or "").strip(),
        participants=tuple(participant_from_dict(p) for p in listed("participants")),
        events=events,
        action_items=action_items,
    )


# ---------------------------------------------------------------------------
# Merging
# ---------------------------------------------------------------------------


def _event_key(event: Event) -> tuple[str, ...]:
    """What makes two event records the same record.

    The supporting quote is part of the key, and that is the whole point: two
    records citing different spans are by definition about different evidence,
    so they must both survive. The predecessor keyed on
    ``(date, kind, normalised description)`` alone, and a model's description is
    routinely short and generic - "Zahlung geleistet", "Rechnung faellig" - so
    two different payments made on the same day collided and the second record
    was destroyed along with its quote, uncounted.

    Dedupe still does the job it exists for. The case it is for is one fact
    recovered twice from overlapping chunks, and an overlap copies the same
    span verbatim into both chunks, so both records quote it identically. When
    that is not quite true the cost is a duplicate record, which the renderer
    can show and a reader can dismiss - unlike a deleted one.
    """
    return (
        event.date or "",
        event.precision,
        event.kind.value,
        normalise_for_matching(event.subtype),
        normalise_for_matching(event.description),
        event.source.file,
        normalise_for_matching(event.source.quote),
    )


def _action_key(item: ActionItem) -> tuple[str, ...]:
    """Same rule as ``_event_key``: the cited span is part of the identity."""
    return (
        normalise_for_matching(item.description),
        normalise_for_matching(item.owner),
        item.due or "",
        item.source.file,
        normalise_for_matching(item.source.quote),
    )


def _participant_key(participant: Participant) -> tuple[str, str, str]:
    return (
        normalise_for_matching(participant.name),
        normalise_for_matching(participant.address),
        participant.role,
    )


def merge_results(results: list[ExtractionResult]) -> ExtractionResult:
    """Merge extraction results, deduping records and unioning actors.

    Order is preserved (first occurrence wins its position), so the merge is
    deterministic and re-runnable. The result is the same type as its inputs,
    which is what lets ``reduce_all`` feed it back into itself.
    """
    if not results:
        return ExtractionResult()

    events: dict[tuple[str, str, str], Event] = {}
    actions: dict[tuple[str, str, str], ActionItem] = {}
    participants: dict[tuple[str, str, str], Participant] = {}
    gist = ""
    languages: list[str] = []

    for result in results:
        if result.language:
            languages.append(result.language)
        if not gist and result.gist:
            gist = result.gist
        for participant in result.participants:
            participants.setdefault(_participant_key(participant), participant)
        for event in result.events:
            key = _event_key(event)
            existing = events.get(key)
            if existing is None:
                events[key] = event
                continue
            events[key] = replace(
                existing,
                actors=_union(existing.actors, event.actors),
                confidence=max(existing.confidence, event.confidence),
                # Keep the first-seen source: it is as good as any, and keeping
                # it stable is what makes the merge deterministic.
            )
        for item in result.action_items:
            actions.setdefault(_action_key(item), item)

    return ExtractionResult(
        language=_dominant(languages),
        gist=gist,
        participants=tuple(participants.values()),
        events=tuple(events.values()),
        action_items=tuple(actions.values()),
    )


def _union(first: tuple[str, ...], second: tuple[str, ...]) -> tuple[str, ...]:
    seen: dict[str, str] = {}
    for actor in (*first, *second):
        seen.setdefault(normalise_for_matching(actor), actor)
    return tuple(seen.values())


def _dominant(values: list[str]) -> str:
    """Most frequently reported value, ties broken by first appearance."""
    if not values:
        return ""
    counts = Counter(values)
    best = max(counts.values())
    for value in values:
        if counts[value] == best:
            return value
    return values[0]


def _result_size(result: ExtractionResult) -> int:
    """Token-ish size of a merged result, for reduce_all's recursive batching."""
    return estimate_tokens(
        json.dumps(
            {
                "gist": result.gist,
                "events": len(result.events),
                "descriptions": [e.description for e in result.events],
                "quotes": [e.source.quote for e in result.events],
                "actions": [a.description for a in result.action_items],
            },
            ensure_ascii=False,
        )
    )


# ---------------------------------------------------------------------------
# The analyzer
# ---------------------------------------------------------------------------


class StructuredAnalyzer:
    """Chunked, schema-constrained extraction of typed records."""

    name = "structured"

    def analyze(
        self,
        ctx: "EmailContext",
        llm: "BaseLLMProvider",
        settings: "PipelineSettings",
    ) -> EmailAnalysis:
        analysis_settings = settings.analysis
        budget_tokens = compute_chunk_budget(
            settings.llm.num_ctx,
            system_prompt=SYSTEM_PROMPT,
            prompt_overhead_tokens=analysis_settings.prompt_overhead_tokens,
            response_reserve_tokens=analysis_settings.response_reserve_tokens,
        )
        overlap = min(analysis_settings.chunk_overlap_tokens, max(0, budget_tokens // 4))

        per_source: list[ExtractionResult] = []
        for filename, text in ctx.source_documents().items():
            chunks = split_text(text, budget_tokens, overlap_tokens=overlap)
            if not chunks:
                continue
            # Prompts are built up front and map_reduce maps over *them*, so the
            # mapped function stays a pure function of its one argument and the
            # part numbering doesn't need a counter smuggled through a closure.
            prompts = [
                build_extraction_prompt(
                    ctx,
                    filename,
                    chunk,
                    part=f" (part {i} of {len(chunks)})" if len(chunks) > 1 else "",
                )
                for i, chunk in enumerate(chunks, 1)
            ]

            def extract(prompt: str, _file: str = filename) -> ExtractionResult:
                payload = llm.generate_structured(
                    prompt, system_prompt=SYSTEM_PROMPT, schema=EXTRACTION_JSON_SCHEMA
                )
                return parse_extraction(payload, _file)

            per_source.append(
                map_reduce(
                    prompts,
                    extract,
                    merge_results,
                    budget=budget_tokens,
                    size_fn=_result_size,
                )
            )

        merged = reduce_all(per_source, merge_results, budget=budget_tokens, size_fn=_result_size)

        return EmailAnalysis(
            schema_version=SCHEMA_VERSION,
            message_uid=ctx.uid,
            sent_at=ctx.sent_at or ctx.date_str,
            subject=ctx.subject,
            language=merged.language,
            participants=_with_header_participants(ctx, merged.participants),
            gist=merged.gist,
            events=merged.events,
            action_items=merged.action_items,
            model=settings.llm.model,
            generated_at=utc_timestamp(),
            strategy=self.name,
            folder=ctx.folder_name,
        )


def _with_header_participants(
    ctx: "EmailContext", extracted: tuple[Participant, ...]
) -> tuple[Participant, ...]:
    """Header-derived sender/recipients first, then whoever the model found.

    The headers are ground truth and free; the model's participants are only
    interesting for people *mentioned* in the text.
    """
    merged: dict[tuple[str, str, str], Participant] = {}
    for participant in (*ctx.header_participants(), *extracted):
        merged.setdefault(_participant_key(participant), participant)
    return tuple(merged.values())
