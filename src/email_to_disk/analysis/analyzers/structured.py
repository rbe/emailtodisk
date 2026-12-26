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

from email_to_disk.archive import time_frame, timestamps
from email_to_disk.analysis.prompts import (
    load_prompt,
    prompt_id,
    render_prompt,
    wrap_earlier_context,
)
from email_to_disk.analysis.extraction_schema import EXTRACTION_JSON_SCHEMA
from email_to_disk.analysis.schema import (
    ADDED_FROM_ACTION_ITEM,
    SCHEMA_VERSION,
    UNSPECIFIED_SUBTYPE,
    ActionItem,
    EmailAnalysis,
    Event,
    EventKind,
    Participant,
    ParticipantSource,
    SourceRef,
    precision_for,
)
from email_to_disk.analysis.serde import (
    action_item_from_dict,
    event_from_dict,
    participant_from_dict,
)
from email_to_disk.analysis.verify import normalise_for_matching
from email_to_disk.analysis.context_block import split_context
from email_to_disk.analysis.progress import CallProgress
from email_to_disk.llm import (
    compute_chunk_budget,
    estimate_tokens,
    map_reduce,
    reduce_all,
    split_text,
)

if TYPE_CHECKING:
    from email_to_disk.llm import BaseLLMProvider
    from email_to_disk.settings import PipelineSettings
    from email_to_disk.archive.storage import AnalysisUnit


# The prompt itself now lives in src/email_to_disk/prompts/structured_system.md.
# It took twelve recorded --explain iterations to reach a working form, and
# every one of them meant editing a triple-quoted f-string full of JSON with
# each brace doubled. See analysis/prompts.py for why string.Template.
#
# The kind vocabulary (prompts/event_kinds.md) and the capacity limits are
# substituted rather than typed into the file, so they cannot drift from the schema.

#: The packaged prompt, with no override applied. Kept as a module constant
#: because chunk budgeting and a good deal of the test suite reach for it
#: directly; anything that has settings should call system_prompt_for instead.
SYSTEM_PROMPT = load_prompt("structured_system")


def system_prompt_for(settings: "PipelineSettings") -> str:
    """The system prompt this run should use, honouring analysis.prompt_dir."""
    return load_prompt("structured_system", settings.analysis.prompt_dir or None)


@dataclass(frozen=True)
class ChunkRecords:
    """One chunk's typed records, or the merge of several chunks' worth."""

    language: str = ""
    gist: str = ""
    participants: tuple[Participant, ...] = ()
    events: tuple[Event, ...] = ()
    action_items: tuple[ActionItem, ...] = ()


#: Stands for a sender or a recipient that the unit does not have, as in a chat,
#: where each line names its writer.
NOT_STATED = "not stated"

#: Enough to say who is addressed. A mailing to hundreds would fill the prompt.
MAX_SHOWN_RECIPIENTS = 5


def _shown_recipients(recipients: tuple[str, ...]) -> str:
    """The first recipients, and how many more there are."""
    shown = "; ".join(recipients[:MAX_SHOWN_RECIPIENTS])
    more = len(recipients) - MAX_SHOWN_RECIPIENTS
    if more > 0:
        shown += f"; and {more} more"
    return shown or NOT_STATED


def build_extraction_prompt(
    ctx: "AnalysisUnit",
    filename: str,
    chunk: str,
    part: str = "",
    prompt_dir: str | None = None,
    context: str = "",
) -> str:
    """Prompt for one chunk of one source file. Body lives in prompts/.

    A document may open with a marked reference-only block - a chat burst
    carries the previous burst's tail so "wie besprochen" is readable. That
    block is lifted *out* of the BEGIN/END region here rather than left inside
    it: rule 1 restricts extraction to what sits between those markers, so
    anything inside them is fair game, and a record taken from carried context
    appears in two units with nothing to dedupe it across them.

    ``context`` is passed in by ``chunk_prompts``, which splits it off *before*
    chunking and hands it to every chunk. Doing it there rather than here is not
    tidiness: `split_text` would otherwise cut the block in two, so a later
    chunk would arrive holding the tail of the context with no marker on it -
    unextractable text promoted to extractable by a chunk boundary. The chunk is
    still split here as well, so a caller handing over a whole document gets the
    same treatment without having to know the convention.
    """
    found, body = split_context(chunk)
    context = context or found
    return render_prompt(
        "structured_extraction",
        prompt_dir,
        subject=ctx.subject,
        sender=ctx.sender or NOT_STATED,
        recipients=_shown_recipients(ctx.recipients),
        # The writer's own clock, without its offset: the shape this line has
        # always had. It only resolves "morgen" and "diesen Freitag", which mean
        # the sender's day (ADR-0012; `time_frame.as_written`).
        timestamp=time_frame.as_written(ctx.sent_at) or ctx.date_str,
        filename=filename,
        part=part,
        chunk=body,
        context=wrap_earlier_context(context, prompt_dir),
    )


def context_overhead_tokens(context: str, prompt_dir: str | None = None) -> int:
    """Tokens the wrapped context block adds to every chunk of this document.

    ``chunk_prompts`` splits the *body* to the remaining budget and then
    re-attaches this block in full. If the budget did not subtract it, the
    first kilobyte of context was free and everything beyond it overflowed
    the window — silently, because the runtime shifts rather than refuses.
    """
    return estimate_tokens(wrap_earlier_context(context, prompt_dir))


def chunk_prompts(
    ctx: "AnalysisUnit", settings: "PipelineSettings"
) -> list[tuple[str, list[str]]]:
    """``(filename, prompts)`` per source document, exactly as ``analyze`` sends them.

    Shared with the ``--explain`` diagnostic rather than reimplemented there. A
    diagnostic that reads a *reconstruction* of the prompt tells you about the
    reconstruction; this way there is one budget calculation and one prompt
    builder, so what the trace explains is what the pipeline runs.
    """
    analysis_settings = settings.analysis
    built: list[tuple[str, list[str]]] = []
    for filename, text in ctx.source_documents().items():
        # Before chunking, so the block cannot be cut in half by a boundary.
        context, text = split_context(text)
        budget_tokens = compute_chunk_budget(
            settings.llm.num_ctx,
            system_prompt=system_prompt_for(settings),
            prompt_overhead_tokens=analysis_settings.prompt_overhead_tokens,
            response_reserve_tokens=analysis_settings.response_reserve_tokens,
            extra_input_tokens=context_overhead_tokens(
                context, analysis_settings.prompt_dir or None
            ),
        )
        overlap = min(
            analysis_settings.chunk_overlap_tokens, max(0, budget_tokens // 4)
        )
        chunks = split_text(text, budget_tokens, overlap_tokens=overlap)
        if not chunks:
            continue
        built.append(
            (
                filename,
                [
                    build_extraction_prompt(
                        ctx,
                        filename,
                        chunk,
                        part=f" (part {i} of {len(chunks)})" if len(chunks) > 1 else "",
                        prompt_dir=settings.analysis.prompt_dir or None,
                        context=context,
                    )
                    for i, chunk in enumerate(chunks, 1)
                ],
            )
        )
    return built


def chunk_budget_for(settings: "PipelineSettings") -> int:
    """The per-chunk token budget ``analyze`` uses. Exposed for the same reason."""
    return compute_chunk_budget(
        settings.llm.num_ctx,
        system_prompt=system_prompt_for(settings),
        prompt_overhead_tokens=settings.analysis.prompt_overhead_tokens,
        response_reserve_tokens=settings.analysis.response_reserve_tokens,
    )


def parse_extraction(payload: dict, filename: str) -> ChunkRecords:
    """Turn one raw model response into typed records.

    ``SourceRef.file`` is overwritten with the filename we actually sent rather
    than trusting the model's copy of it: we know which file the chunk came
    from, and a wrong filename would make an otherwise good record fail
    verification for the wrong reason.

    Two shapes are read. The schema's is ``source: {file, quote}`` and ``due``.
    Until module 9 the prompt's own ``<output_format>`` example showed a flat
    ``quote`` and ``due_date`` instead (audit RV2, bug 105; the example is the
    schema's shape now, pinned by a test), and wherever constrained decoding is
    off - an Ollama fallback tier, oMLX with ``enable_thinking``, ``--explain``
    - a model that followed it answered in that shape. Read strictly, every
    such record parsed to an empty quote and failed verification. So a record
    with no usable ``source`` takes its flat ``quote``, and an action item with
    no ``due`` takes its ``due_date``. Fallbacks only, kept for an
    unconstrained model that still answers flat: a schema-shaped record parses
    exactly as before.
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

    def sourced(record: object) -> object:
        """The record, given a ``source`` from its flat ``quote`` if it has none usable."""
        if not isinstance(record, dict):
            return record
        source = record.get("source")
        usable = isinstance(source, dict) and str(source.get("quote") or "").strip()
        flat = record.get("quote")
        if usable or not isinstance(flat, str) or not flat.strip():
            return record
        return {**record, "source": {"file": filename, "quote": flat}}

    def dated(record: object) -> object:
        """The action item, given ``due`` from ``due_date`` if it has no ``due``."""
        if not isinstance(record, dict) or record.get("due") not in (None, ""):
            return record
        if record.get("due_date") in (None, ""):
            return record
        return {**record, "due": record["due_date"]}

    # `added_from` is cleared: only the analyzer may say it added a record, and
    # a model answering outside the grammar could otherwise claim it.
    events = tuple(
        _enforce_other_contract(
            replace(event, source=replace(event.source, file=filename), added_from="")
        )
        for event in (event_from_dict(sourced(e)) for e in listed("events"))
    )
    action_items = tuple(
        replace(item, source=replace(item.source, file=filename))
        for item in (
            action_item_from_dict(dated(sourced(a))) for a in listed("action_items")
        )
    )
    return ChunkRecords(
        language=str(payload.get("language", "") or "").strip(),
        gist=str(payload.get("gist", "") or "").strip(),
        participants=tuple(
            _as_document_participant(participant_from_dict(p), filename)
            for p in listed("participants")
        ),
        events=events,
        action_items=action_items,
    )


def _as_document_participant(participant: Participant, filename: str) -> Participant:
    """Stamp a model-reported participant with where it came from and which file.

    The filename is overwritten with the file actually being read, exactly as it
    is for events and action items: the model is told which document it is
    looking at, and it still sometimes cites another one. We know better than it
    does, and a quote checked against the wrong file fails for the wrong reason.
    """
    source = participant.source or SourceRef(file=filename, quote="")
    return replace(
        participant,
        provenance=ParticipantSource.DOCUMENT.value,
        source=replace(source, file=filename),
    )


def _enforce_other_contract(event: Event) -> Event:
    """Make an ``other`` event pay for the escape hatch, or wear that it did not.

    ``other`` is only tolerable because ``subtype`` says what the event actually
    was; an ``other`` with an empty subtype takes the exception and skips the
    price, and on a real corpus 88 of them arrived that way. Neither the
    ``required`` list nor the sampling grammar can express "non-empty when kind
    is 'other'", so it is enforced here, where the record is first typed.

    Kept, never dropped - the same bargain ``verify.py`` strikes: the subtype
    becomes ``UNSPECIFIED_SUBTYPE``, which is visible in the artifact, in the
    rendered line, and in the count ``StructuredAnalyzer.analyze`` prints.
    """
    subtype = event.subtype.strip()
    if event.kind is EventKind.OTHER and not subtype:
        subtype = UNSPECIFIED_SUBTYPE
    return event if subtype == event.subtype else replace(event, subtype=subtype)


def _same_sentence(first: str, second: str) -> bool:
    """Whether two quotes point at the same text: one contains the other, normalised.

    The model quotes one sentence with different spans for an event and for an
    action item, so equality would miss most real pairs.
    """
    a, b = normalise_for_matching(first), normalise_for_matching(second)
    return bool(a and b) and (a in b or b in a)


def requests_for_action_items(
    events: tuple[Event, ...], action_items: tuple[ActionItem, ...]
) -> tuple[Event, ...]:
    """The events, plus a `request` for each action item no event covers (wave 123).

    Rule 5 of the prompt says a request that becomes an action item is still a
    `request` event, and on the owner's runs the model often wrote only the
    action item. An action item takes no part in obligations, so the request
    never reached `--unanswered`. Decided 21 November: the analyzer adds it.

    An event of *any* kind on the same sentence stops it: a payment or a
    deadline asked for by a command is already an obligation, and a second
    record of the sentence as a request would count it twice. The added event
    keeps the action item's quote, so verification checks it like any other;
    ``confidence`` is 1.0 because the action item it stands for has none and is
    never held to ``min_confidence``. Appended after the model's own events, so
    their positions - which corrections and verdicts are keyed on - stay put.
    """
    added: list[Event] = []
    for item in action_items:
        quote = item.source.quote
        if not quote.strip():
            continue
        if any(_same_sentence(quote, e.source.quote) for e in (*events, *added)):
            continue
        added.append(
            Event(
                date=item.due or None,
                precision=precision_for(item.due or None),
                kind=EventKind.REQUEST,
                subtype="",
                description=item.description,
                actors=(item.owner,) if item.owner.strip() else (),
                source=item.source,
                confidence=1.0,
                added_from=ADDED_FROM_ACTION_ITEM,
            )
        )
    return (*events, *added)


def count_unspecified_other(events: tuple[Event, ...]) -> int:
    """How many events took the ``other`` escape hatch without naming a subtype."""
    return sum(
        1
        for e in events
        if e.kind is EventKind.OTHER and e.subtype == UNSPECIFIED_SUBTYPE
    )


# ---------------------------------------------------------------------------
# Merging
# ---------------------------------------------------------------------------


def event_key(event: Event) -> tuple[str, ...]:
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

    ``precision`` is not part of the key (audit RV8). It is a claim about
    ``date``, which is in the key, and verification replaces it with what the
    date supports (`verify._with_corrected_precision`). Keyed on it, one fact
    read from two chunks as ``day`` and ``month`` survived as two records that
    verification then made identical, and the unit stayed an ``--only-repair``
    target that no re-run could clear. ``merge_results`` decides which
    precision the merged record keeps.
    """
    return (
        event.date or "",
        event.kind.value,
        normalise_for_matching(event.subtype),
        normalise_for_matching(event.description),
        event.source.file,
        normalise_for_matching(event.source.quote),
    )


def action_key(item: ActionItem) -> tuple[str, ...]:
    """Same rule as ``event_key``: the cited span is part of the identity."""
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


def _report_repetition(raw_events: int, raw_items: int, merged: ChunkRecords) -> None:
    """Say so when the model repeated itself, rather than only cleaning it up.

    Deduping hides the symptom; it does not recover what the repetition cost.
    A model that spends 19 of its 25 permitted events on one fact has not
    extracted the rest of the message, and no later stage can tell - every
    duplicate verifies, because the quote really is in the source. So the
    collapse is printed for the same reason the drop rate is: it is the user's
    to see.
    """
    lost_events = raw_events - len(merged.events)
    lost_items = raw_items - len(merged.action_items)
    if not lost_events and not lost_items:
        return
    parts = []
    if lost_events:
        parts.append(f"{raw_events} events -> {len(merged.events)}")
    if lost_items:
        parts.append(f"{raw_items} action items -> {len(merged.action_items)}")
    print(
        f"   ⚠️  repetition: {', '.join(parts)} after dedupe. The model repeated "
        f"itself, so facts it did not reach were crowded out."
    )


def merge_results(results: list[ChunkRecords]) -> ChunkRecords:
    """Merge extraction results, deduping records and unioning actors.

    Order is preserved (first occurrence wins its position), so the merge is
    deterministic and re-runnable. The result is the same type as its inputs,
    which is what lets ``reduce_all`` feed it back into itself.
    """
    if not results:
        return ChunkRecords()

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
            key = event_key(event)
            existing = events.get(key)
            if existing is None:
                events[key] = event
                continue
            events[key] = replace(
                existing,
                actors=_union(existing.actors, event.actors),
                confidence=max(existing.confidence, event.confidence),
                precision=_supported_precision(existing, event),
                # Keep the first-seen source: it is as good as any, and keeping
                # it stable is what makes the merge deterministic.
            )
        for item in result.action_items:
            actions.setdefault(action_key(item), item)

    return ChunkRecords(
        language=_dominant(languages),
        gist=gist,
        participants=tuple(participants.values()),
        events=tuple(events.values()),
        action_items=tuple(actions.values()),
    )


def _supported_precision(existing: Event, other: Event) -> str:
    """The precision a merged record keeps: the one its date supports.

    Both records share a date (it is in ``event_key``), so ``precision_for``
    gives one answer for both. A copy that agrees with it wins, whichever came
    first; when neither does, the first-seen one stays and verification
    corrects it. Never "the finer one": a ``day`` on ``2024-07`` is a day no
    text gave, and that is the claim verification exists to strip.
    """
    supported = precision_for(existing.date)
    if existing.precision != supported and other.precision == supported:
        return other.precision
    return existing.precision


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


def _result_size(result: ChunkRecords) -> int:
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
        ctx: "AnalysisUnit",
        llm: "BaseLLMProvider",
        settings: "PipelineSettings",
    ) -> EmailAnalysis:
        budget_tokens = chunk_budget_for(settings)
        system_prompt = system_prompt_for(settings)

        per_source: list[ChunkRecords] = []
        # Prompts are built up front and map_reduce maps over *them*, so the
        # mapped function stays a pure function of its one argument and the
        # part numbering doesn't need a counter smuggled through a closure.
        plan = chunk_prompts(ctx, settings)
        # The progress line's tally is a side channel and nothing more: it is
        # printed, and never reaches a prompt or a record.
        progress = CallProgress(
            sum(len(prompts) for _, prompts in plan), show_output=settings.show_output
        )
        for filename, prompts in plan:

            def extract(prompt: str, _file: str = filename) -> ChunkRecords:
                with progress.call(llm):
                    payload = llm.generate_structured(
                        prompt,
                        system_prompt=system_prompt,
                        schema=EXTRACTION_JSON_SCHEMA,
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

        merged = reduce_all(
            per_source, merge_results, budget=budget_tokens, size_fn=_result_size
        )

        # Deduped unconditionally, and this line is load-bearing. `reduce_all`
        # returns a lone item untouched - a correct shortcut for *merging*,
        # since there is nothing to merge it with, but `merge_results` also
        # DEDUPES, and that is needed whether or not there was a second chunk.
        # A single-chunk message is the common case, so for most of the archive
        # the model's raw output was stored verbatim: one real message came back
        # with 25 events that collapse to 7 and 15 action items that collapse to
        # 1, having hit both schema caps by repeating itself, so its remaining
        # content was never extracted at all.
        raw_events, raw_items = len(merged.events), len(merged.action_items)
        merged = merge_results([merged])
        _report_repetition(raw_events, raw_items, merged)

        # After the dedupe, so a request is added once however many chunks
        # repeated its action item. Printed for the reason `kind:` below is:
        # how often the model skips rule 5 is the user's to see.
        events = requests_for_action_items(merged.events, merged.action_items)
        if len(events) > len(merged.events):
            print(
                f"   request: {len(events) - len(merged.events)} request event(s) added"
                " from action items the model wrote without one"
            )
            merged = replace(merged, events=events)

        # Counted after the merge so duplicates recovered from overlapping chunks
        # are not reported twice. Printed for the same reason verify.py prints its
        # drop rate: a vocabulary the model is not using is the user's problem to
        # see, not a silent property of the artifact.
        unspecified = count_unspecified_other(merged.events)
        if unspecified:
            print(
                f"   kind: {unspecified} 'other' event(s) with no subtype,"
                f" kept as '{UNSPECIFIED_SUBTYPE}'"
            )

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
            generated_at=timestamps.now(),
            strategy=self.name,
            # Which prompt produced this. Lets a later run tell the messages
            # analysed under the current prompt from the ones that are stale,
            # instead of re-running all 434 because one rule changed.
            prompt_hash=prompt_id(
                system_prompt, settings.analysis.prompt_dir or None, settings=settings
            ),
            # Where this ran, as the gate judged it when the provider was
            # built. Read off the provider rather than off settings, so a
            # config edited between the run and the question cannot change the
            # answer an artifact already gave.
            inference_provider=getattr(llm, "inference_provider", ""),
            inference_host=getattr(llm, "inference_host", ""),
            inference_local=getattr(llm, "inference_local", None),
            folder=ctx.unit_name,
        )


def _with_header_participants(
    ctx: "AnalysisUnit", extracted: tuple[Participant, ...]
) -> tuple[Participant, ...]:
    """Header-derived sender/recipients first, then whoever the model found.

    The headers are ground truth and free, so they win every collision: if the
    model reports someone the envelope already named, the header record is kept
    and the quoted one dropped. That is the right way round - a quote is
    evidence about the text, and the envelope is not a claim needing evidence.

    For a unit with no envelope this still starts from what acquisition
    recorded (a chat export's speaker list), then whoever the model found.
    """
    merged: dict[tuple[str, str, str], Participant] = {}
    for participant in (*ctx.header_participants(), *extracted):
        merged.setdefault(_participant_key(participant), participant)
    return tuple(merged.values())
