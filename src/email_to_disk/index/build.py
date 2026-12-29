"""Build the derived query index by reading the archive - and only reading it.

`index` is the first command that produces a database rather than a document,
and the discipline that makes it safe is that it is a pure function of the tree:
it opens every artifact read-only, writes nothing back into any unit folder, and
replaces the database atomically at the end. A build that fails leaves the
previous index exactly where it was.

**Read-only is enforced, not merely intended.** `store.load_quietly` upgrades an
older `analysis.json` in place as a side effect of reading it, which is right for
the stages that then write to the same folder and wrong here - indexing an
archive must not modify it. `_load_read_only` below is the same read with the
upgrade turned off, so pointing `index` at a mailbox never changes a byte of it.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import tempfile
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import tzinfo
from pathlib import Path

from email_to_disk.analysis import review, store
from email_to_disk.analysis.review import (
    STATE_CHANGED,
    STATE_DANGLING,
    Outcome,
    is_hidden,
)
from email_to_disk.archive import corrections as correction_file
from email_to_disk.archive.corrections import ACTION_ADD, Correction
from email_to_disk.analysis.attribution import (
    LOCATION_QUOTE,
    Attribution,
    SpanIndex,
    attribute,
    conversation_members,
    heard_inside,
    source_of,
    source_spans,
)
from email_to_disk.analysis.quoted_readings import marker_free_readings
from email_to_disk.analysis.schema import EmailAnalysis, Participant
from email_to_disk.analysis.verify import normalise_for_matching
from email_to_disk.archive.envelope import SpanKind
from email_to_disk.index import passage_rows, record_roles
from email_to_disk.index.attachment_copies import link_attachment_copies
from email_to_disk.index.passage_copies import mark_copies
from email_to_disk.index.thread_gaps import gap_reason
from email_to_disk.index.passages import PASSAGE_RULES
from email_to_disk.index.raw_inputs import raw_inputs
from email_to_disk.index import trigram
from email_to_disk.index.search_fold import SEARCH_FOLD, search_fold
from email_to_disk.index.dates import CONTRADICTED, UNREADABLE, date_problem, filed_date
from email_to_disk.index.attachment_claim import attachment_claim
from email_to_disk.index.freshness import PEOPLE_DIGEST_KEY, people_digest
from email_to_disk.index.people import (
    PeopleStats,
    read_manual_people,
    resolve_people,
    resolve_record_roles,
)
from email_to_disk.index.adjudicate import read_verdicts
from email_to_disk.index.relations import RelationStats, derive_relations
from email_to_disk.index.stated import stated_columns
from email_to_disk.index.schema import (
    INDEX_VERSION,
    TRANSCRIBED_MIXED,
    create_schema,
    index_path,
)
from email_to_disk.archive.provenance import (
    SIDECAR_MANIFEST_NAME,
    hand_edited_sidecars,
    manifests_read_once,
    written_sidecars,
)
from email_to_disk.settings import PipelineSettings
from email_to_disk.archive.annotations import load as load_annotations
from email_to_disk.archive.display import shown_path
from email_to_disk.archive.storage import (
    ANALYSIS_OUTPUT_NAMES,
    ANALYSIS_OUTPUT_PREFIXES,
    ANNOTATIONS_FILENAME,
    BODY_FILENAME,
    LEGACY_UNIT_METADATA_FILENAME,
    UNIT_METADATA_FILENAME,
    ArchiveStorage,
    UnitKind,
    read_unit_kind,
    is_markdown_input,
    is_markdown_name,
    recorded_header_participants,
    unit_register,
)
from email_to_disk.archive.units import (
    CORRECTIONS_FILENAME,
    recorded_input_names,
    recorded_origin,
)
from email_to_disk.analysis.threads import build_thread_graph, load_thread_messages
from email_to_disk.archive import time_frame, timestamps

#: Files this pipeline writes for its own bookkeeping. They are not evidence and
#: not model input, so they are `generated` even though they carry no `.md`.
_BOOKKEEPING = frozenset(
    {
        UNIT_METADATA_FILENAME,
        LEGACY_UNIT_METADATA_FILENAME,
        SIDECAR_MANIFEST_NAME,
        ANNOTATIONS_FILENAME,
        CORRECTIONS_FILENAME,
    }
)

ROLE_INPUT = "input"
ROLE_SIDECAR = "sidecar"
ROLE_GENERATED = "generated"

STATE_ANALYSED = "analysed"
STATE_NONE = "none"
STATE_UNREADABLE = "unreadable"


@dataclass
class IndexStats:
    """What one build put in the database."""

    units: int = 0
    documents: int = 0
    events: int = 0
    actors: int = 0
    #: Units whose analysis an older prompt wrote, so their ``actors`` were not
    #: read as ``about``: ``summarize --redo-changed-prompt`` re-reads them.
    actors_older_prompt: int = 0
    participants: int = 0
    action_items: int = 0
    annotations: int = 0
    #: One `threads` row per unit - every unit gets one, parent or not. Counted
    #: separately from the edges because printing this as "reply edges" is what
    #: bug 56 was: the number equalled the unit
    #: count exactly, in every run, and so could never move.
    thread_rows: int = 0
    reply_edges: int = 0
    dangling_edges: int = 0
    people: PeopleStats = field(default_factory=PeopleStats)
    #: Feature 40: where each record's quote lies and how its parties are known.
    attribution: record_roles.AttributionStats = field(
        default_factory=record_roles.AttributionStats
    )
    relations: RelationStats = field(default_factory=RelationStats)
    #: Feature 42: every sentence the archive holds, as passages.
    passages: passage_rows.PassageStats = field(
        default_factory=passage_rows.PassageStats
    )
    fts_rows: int = 0
    fts_available: bool = True
    unanalysed: int = 0
    unreadable: int = 0
    by_source: dict[str, int] = field(default_factory=dict)
    #: Feature 41. Records a correction hid (in the index, flagged, and in no
    #: count above); corrections by state, withdrawn ones not counted; the
    #: ``changed`` ones, which a human should look at again; hand-edited sidecars.
    hidden: int = 0
    corrections: Counter = field(default_factory=Counter)
    recheck: list[str] = field(default_factory=list)
    edited_documents: int = 0
    #: Records with a date that files as undated (`index/dates.py`): not a
    #: date this archive reads, or contradicted by the record's own quote.
    dates_unreadable: int = 0
    dates_contradicted: int = 0


def _date_check(event) -> str:
    """The stored date check (bug 107), as it bears on the date the record has now.

    Read with ``getattr`` so an analysis written before the check, and an
    ``Event`` without the field, read as never checked.
    """
    return _current_check(event, str(getattr(event, "date_check", "") or ""))


def _current_check(event, check: str) -> str:
    """A check of a date a correction has since replaced says nothing about the new one."""
    if check and "date" in review.was_values(event):
        return ""
    return check


def _sources_for_additions(
    storage: ArchiveStorage,
    unit_dir: Path,
    written: list[Correction],
    translation_languages: tuple[str, ...],
) -> tuple[dict[str, str] | None, dict[str, tuple[str, ...]]]:
    """The unit's texts when a correction adds a record, so its quote is checked again.

    Read only then: every other correction names a record the model made, and
    reading every unit's files twice to check nothing would double a build.
    Returned with the body's marker-free quoted blocks, which verification
    reads too (`quoted_readings.marker_free_readings`).
    """
    if not any(item.active and item.action == ACTION_ADD for item in written):
        return None, {}
    try:
        unit = storage.load_unit(unit_dir, translation_languages=translation_languages)
    except Exception:  # an unreadable unit checks nothing; the add then dangles
        return {}, {}
    if unit is None:
        return {}, {}
    return unit.source_documents(), marker_free_readings(unit)


@dataclass(frozen=True)
class ReviewedAnalysis:
    """One unit's analysis with the owner's corrections applied (feature 41)."""

    analysis: EmailAnalysis | None
    readable: bool
    written: list[Correction]
    outcomes: tuple[Outcome, ...]


def reviewed_analysis(
    storage: ArchiveStorage, unit_dir: Path, translation_languages: tuple[str, ...]
) -> ReviewedAnalysis:
    """The analysis everything in the index reads; the raw one never leaves here."""
    analysis, readable = _load_read_only(unit_dir)
    written = correction_file.load(unit_dir, archive_root=storage.archive_root)
    outcomes: tuple[Outcome, ...] = ()
    if analysis is not None and written:
        sources, readings = _sources_for_additions(
            storage, unit_dir, written, translation_languages
        )
        result = review.apply(analysis, written, sources=sources, readings=readings)
        analysis, outcomes = result.analysis, result.outcomes
    return ReviewedAnalysis(analysis, readable, written, outcomes)


def _load_read_only(unit_dir: Path) -> tuple[EmailAnalysis | None, bool]:
    """``(analysis, readable)`` without upgrading anything on disk.

    ``readable`` distinguishes "no analysis here" from "an analysis is here and
    could not be read" - the same distinction `report` draws, and for the same
    reason: they are different findings and only one of them is a defect.
    """
    if not store.analysis_path(unit_dir).exists():
        return None, True
    try:
        return store.load(unit_dir, upgrade_in_place=False), True
    except store.AnalysisStoreError:
        return None, False


def _document_role(
    name: str,
    *,
    recorded_sidecars: frozenset[str],
    declared_inputs: frozenset[str],
    sibling_names: list[str],
    translation_languages: tuple[str, ...],
    unit_dir: Path | None = None,
) -> str:
    """Which of the three roles a file in a unit folder plays.

    The order matters and is the order the rest of the pipeline already uses: a
    *record* beats a heuristic, in both directions. A name the sidecar manifest
    claims is a sidecar even if its attachment has since been deleted, and a
    name acquisition recorded as a document it brought in is an input however
    much it looks like something we wrote - which is
    feature 12's
    whole argument, applied to the index.
    """
    if name in recorded_sidecars:
        return ROLE_SIDECAR
    if name in declared_inputs:
        return ROLE_INPUT
    if name.startswith(".") or name in _BOOKKEEPING:
        return ROLE_GENERATED
    if name in ANALYSIS_OUTPUT_NAMES or name.startswith(ANALYSIS_OUTPUT_PREFIXES):
        return ROLE_GENERATED
    if is_markdown_name(name):
        # The rule `analysable_inputs` applies, not a copy of it: Markdown the
        # stages read is a sidecar here, the rest is ours (a translation is
        # known by its front matter when `unit_dir` is given, review RV3).
        read = is_markdown_input(
            name,
            sibling_names=sibling_names,
            translation_languages=translation_languages,
            recorded_names=recorded_sidecars,
            input_names=declared_inputs,
            unit_dir=unit_dir,
        )
        return ROLE_SIDECAR if read else ROLE_GENERATED
    return ROLE_INPUT


def _source_of(metadata: dict | None, kind: UnitKind) -> tuple[str, str]:
    """``(source_kind, source_id)`` - which acquisition produced this unit, and from where.

    Every acquisition stage already writes this, which is why an archive
    exported months ago indexes with its sources separable: mail records the
    account it came from, both importers record the root they copied from.
    """
    data = metadata or {}
    if kind is UnitKind.MAIL:
        return kind.value, str(data.get("account") or "")
    place = data.get("source_url") or recorded_origin(data).get("url")
    return kind.value, str(place or data.get("source_path") or "")


def _attachment_claim_columns(
    unit_dir: Path, metadata: dict | None, subject: str
) -> tuple[int | None, int, str]:
    """``(attachment_count, claims_attachment, claim span)`` for one unit.

    The count is NULL unless acquisition wrote an ``attachments`` *list*: mail
    always does, the importers record ``documents`` instead, and a non-list value
    is a metadata file saying something this cannot read. All three are "cannot
    tell", which is a different answer from "nothing was attached".

    Body first, then the subject, because a body claim carries its own sentence
    and reads better beside the finding than a subject line does.
    """
    recorded = (metadata or {}).get("attachments")
    count = len(recorded) if isinstance(recorded, list) else None

    body = ""
    body_path = unit_dir / BODY_FILENAME
    if body_path.is_file():
        body = body_path.read_text(encoding="utf-8", errors="ignore")
    claim = attachment_claim(body) or attachment_claim(subject)
    return count, 1 if claim else 0, claim


def _date_columns(recorded: str, zone) -> tuple[str | None, str, str | None]:
    """``(date, date_original, instant)`` for one unit's recorded send time.

    ``date`` keeps the shape it always had - a naive ISO wall time - so every
    reader that compares its first ten characters as a day keeps working; the
    wall clock is now the archive's declared zone rather than whatever the
    stamp was written in (ADR-0012). A value that is not a readable stamp
    is kept as written, as before, and orders as unknown.
    """
    filed = time_frame.filed(recorded, zone)
    if filed is None:
        return (recorded or None), recorded, None
    return (
        filed.replace(tzinfo=None).isoformat(timespec="seconds"),
        recorded,
        time_frame.instant_key(recorded, zone),
    )


def _insert_unit(
    conn: sqlite3.Connection,
    *,
    unit_dir: Path,
    relative: str,
    metadata: dict | None,
    analysis: EmailAnalysis | None,
    state: str,
    zone,
    unit_id: int | None = None,
) -> int:
    """The unit's row; ``unit_id`` gives it the id it had before a refresh, None a new one."""
    data = metadata or {}
    kind = read_unit_kind(metadata)
    source_kind, source_id = _source_of(metadata, kind)
    subject = str(data.get("subject") or (analysis.subject if analysis else ""))
    attachment_count, claims_attachment, claim = _attachment_claim_columns(
        unit_dir, metadata, subject
    )
    date, date_original, instant = _date_columns(str(data.get("date") or ""), zone)
    cursor = conn.execute(
        """
        INSERT INTO units (
            id, path, source_kind, source_id, register, conversation, subject, date,
            date_original, instant,
            date_synthesised, identity, message_id, language, gist,
            analysis_state, model, prompt_hash, strategy, generated_at,
            inference_local, attachment_count, claims_attachment, attachment_claim
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            unit_id,
            relative,
            source_kind,
            source_id,
            unit_register(data),
            str(data.get("conversation") or ""),
            subject,
            date,
            date_original,
            instant,
            1 if data.get("date_synthesised") else 0,
            str(data.get("message_identity") or ""),
            str(data.get("message_id") or ""),
            analysis.language if analysis else "",
            analysis.gist if analysis else "",
            state,
            analysis.model if analysis else "",
            analysis.prompt_hash if analysis else "",
            analysis.strategy if analysis else "",
            analysis.generated_at if analysis else "",
            None if analysis is None else _tri_state(analysis.inference_local),
            attachment_count,
            claims_attachment,
            claim,
        ),
    )
    return int(cursor.lastrowid)


def _tri_state(value: bool | None) -> int | None:
    """True/False/None kept as 1/0/NULL. None is not False; see schema.py."""
    return None if value is None else int(value)


def _insert_documents(
    conn: sqlite3.Connection,
    unit_dir: Path,
    unit_id: int,
    metadata: dict | None,
    translation_languages: tuple[str, ...],
) -> dict[str, int]:
    """Every file in the unit folder, with its role. Returns filename -> id.

    ``written_sidecars`` rather than the raw manifest: a *failed* attempt is
    recorded under the name it meant to write, and a row that never became a
    file must not decide the role of one that exists under that name later.
    """
    manifest = written_sidecars(unit_dir)
    recorded = frozenset(manifest)
    edited = hand_edited_sidecars(unit_dir)
    declared = recorded_input_names(metadata)
    names = sorted(p.name for p in unit_dir.iterdir() if p.is_file())

    ids: dict[str, int] = {}
    for name in names:
        role = _document_role(
            name,
            recorded_sidecars=recorded,
            declared_inputs=declared,
            sibling_names=names,
            translation_languages=translation_languages,
            unit_dir=unit_dir,
        )
        record = manifest.get(name)
        cursor = conn.execute(
            """
            INSERT INTO documents (
                unit_id, filename, role, extractor, source_file, used_ocr, edited, transcribed
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                unit_id,
                name,
                role,
                record.extractor if record else "",
                record.source_file if record else "",
                # NULL rather than 0 for a sidecar written before the manifest
                # existed: `report` can still derive it from the OCR markers,
                # and a stored 0 would look like a recorded negative.
                (1 if record.used_ocr else 0) if record else None,
                int(name in edited),
                _transcribed_column(unit_dir, name, role),
            ),
        )
        ids[name] = int(cursor.lastrowid)
    return ids


def _transcribed_column(unit_dir: Path, name: str, role: str) -> int | None:
    """``documents.transcribed``: by feature 42 §3 step 1's rule, so a kept transcript stays marked.

    NULL for anything that is not a sidecar, and for a sidecar whose source
    file is not known. 2 (`TRANSCRIBED_MIXED`) for a ZIP's sidecar whose row
    lists transcribed members.
    """
    if role != ROLE_SIDECAR:
        return None
    source, transcribed = source_of(unit_dir, name)
    if source and not transcribed and heard_inside(unit_dir, name):
        return TRANSCRIBED_MIXED
    return int(transcribed) if source else None


def _insert_analysis(
    conn: sqlite3.Connection,
    unit_id: int,
    analysis: EmailAnalysis,
    document_ids: dict[str, int],
    stats: IndexStats,
    fts: bool,
    *,
    kind: UnitKind,
    metadata: dict | None,
    spans: dict[str, SpanIndex],
    zone: tzinfo | str,
    failed: set[int],
    actor_about: list[tuple] | None = None,
    actors_prompts: frozenset[str] | None = None,
) -> dict[tuple[str, int], int]:
    """The unit's records, its participants, and who said each record (feature 40).

    ``actor_about`` collects the ``about`` rows each event's ``actors`` give,
    which ``build_index`` writes after the quote's own (decision 5). Only
    from an analysis written by ``actors_prompts`` when they are given: before
    module 9's batch nothing told the model what ``actors`` means, so an older
    analysis's actors are not evidence of whom a record is about.

    ``spans`` is every cited file, cut (`unit_spans`); a file missing from it
    leaves its records ``no-source``. Their ``statements`` and ``record_roles``
    rows are computed for the whole unit before any is written, so a unit that
    cannot be attributed is counted in ``failed`` and indexed without them.

    ``analysis`` is the reviewed one (feature 41). A hidden record gets its row,
    flagged, and nothing else: no actors, no full-text rows, no roles, so no
    person or text query can reach it through a side door. Returns the row id
    of each record by ``(record, position)``, for the corrections table.
    """
    ids: dict[tuple[str, int], int] = {}
    located: list[record_roles.Located] = []
    for ordinal, event in enumerate(analysis.events):
        attribution = review.with_said(
            attribute(event.source.quote, spans.get(event.source.file)), event
        )
        check = _date_check(event)
        cursor = conn.execute(
            """
            INSERT INTO all_events (
                unit_id, ordinal, date, date_precision, date_filed, date_check, kind,
                subtype, description, amount, currency, confidence, verified,
                verification_reason, overlap, source_file, document_id, quote, review,
                review_was, payment_direction, payment_state, decision_outcome
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                unit_id,
                ordinal,
                event.date,
                event.precision,
                filed_date(event.date, check),
                check,
                event.kind.value,
                event.subtype,
                event.description,
                event.amount,
                event.currency,
                event.confidence,
                int(event.verified),
                event.verification_reason,
                event.overlap,
                event.source.file,
                document_ids.get(event.source.file),
                event.source.quote,
                event.review,
                event.review_was,
                *stated_columns(event),
            ),
        )
        event_id = int(cursor.lastrowid)
        ids[("event", ordinal)] = event_id
        if is_hidden(event):
            stats.hidden += 1
            continue
        stats.events += 1
        problem = date_problem(event.date, check)
        stats.dates_unreadable += problem == UNREADABLE
        stats.dates_contradicted += problem == CONTRADICTED
        for actor in _actors_for(event, kind=kind, attribution=attribution):
            conn.execute(
                "INSERT INTO event_actors (event_id, actor) VALUES (?, ?)",
                (event_id, actor),
            )
            stats.actors += 1
        if fts:
            stats.fts_rows += _index_text(
                conn, unit_id, event_id, "description", event.description
            )
            stats.fts_rows += _index_text(
                conn, unit_id, event_id, "quote", event.source.quote
            )
        # The model's own actors, not `_actors_for`'s: in a chat that puts the
        # speaker in their place, and the speaker is not who a record is about.
        located.append(
            record_roles.Located(
                "event",
                event_id,
                event.source.file,
                attribution,
                actors=tuple(event.actors),
            )
        )

    participant_ids = _insert_participants(
        conn, unit_id, _participants_for_index(analysis, metadata), stats
    )
    for position, participant in enumerate(analysis.participants):
        if id(participant) in participant_ids:
            ids[("participant", position)] = participant_ids[id(participant)]

    for position, item in enumerate(analysis.action_items):
        cursor = conn.execute(
            """
            INSERT INTO all_action_items (
                unit_id, ordinal, description, owner, due, verified, source_file, quote,
                review, review_was
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                unit_id,
                position,
                item.description,
                item.owner,
                item.due,
                int(item.verified),
                item.source.file,
                item.source.quote,
                item.review,
                item.review_was,
            ),
        )
        ids[("action_item", position)] = int(cursor.lastrowid)
        if is_hidden(item):
            stats.hidden += 1
            continue
        stats.action_items += 1
        attribution = review.with_said(
            attribute(item.source.quote, spans.get(item.source.file)), item
        )
        located.append(
            record_roles.Located(
                "action_item", int(cursor.lastrowid), item.source.file, attribution
            )
        )

    if fts:
        stats.fts_rows += _index_text(conn, unit_id, None, "subject", analysis.subject)
        stats.fts_rows += _index_text(conn, unit_id, None, "gist", analysis.gist)

    try:
        rows = record_roles.rows_for(
            unit_id=unit_id,
            records=located,
            analysis=analysis,
            unit_kind=kind,
            metadata=metadata,
            zone=zone,
        )
    except Exception:  # one odd unit must never stop the index; it is counted
        failed.add(unit_id)
        rows = record_roles.unattributed(
            unit_id=unit_id, records=located, unit_kind=kind
        )
    record_roles.write(conn, rows, stats.attribution)
    if actor_about is not None and located:
        if actors_prompts is None or analysis.prompt_hash in actors_prompts:
            actor_about.extend(
                record_roles.actor_about_rows(unit_id=unit_id, records=located)
            )
        else:
            stats.actors_older_prompt += 1
    return ids


def _participant_key(participant: Participant) -> tuple[str, str, str]:
    return (
        normalise_for_matching(participant.name),
        normalise_for_matching(participant.address),
        participant.role,
    )


def _participants_for_index(
    analysis: EmailAnalysis | None, metadata: dict | None
) -> tuple[Participant, ...]:
    """Header speakers from the acquisition record, then whoever analysis stored.

    Chat writes speakers to ``unit_metadata.json`` and, until L1, nothing put
    them on ``analysis.json``. Merging here means ``index`` over an existing
    archive sees them without a model call. Headers win collisions, same as
    ``_with_header_participants``.
    """
    merged: dict[tuple[str, str, str], Participant] = {}
    extracted = analysis.participants if analysis is not None else ()
    for participant in (*recorded_header_participants(metadata), *extracted):
        merged.setdefault(_participant_key(participant), participant)
    return tuple(merged.values())


def _insert_participants(
    conn: sqlite3.Connection,
    unit_id: int,
    participants: tuple[Participant, ...],
    stats: IndexStats,
) -> dict[int, int]:
    """Returns each inserted participant's row id, keyed by the object's ``id()``."""
    ids: dict[int, int] = {}
    for participant in participants:
        ref = participant.source
        cursor = conn.execute(
            """
            INSERT INTO all_participants (
                unit_id, name, address, role, provenance, verified, source_file, quote,
                review, review_was
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                unit_id,
                participant.name,
                participant.address,
                participant.role,
                participant.provenance,
                int(participant.verified),
                ref.file if ref else "",
                ref.quote if ref else "",
                participant.review,
                participant.review_was,
            ),
        )
        ids[id(participant)] = int(cursor.lastrowid)
        if is_hidden(participant):
            stats.hidden += 1
            continue
        stats.participants += 1
    return ids


def _insert_corrections(
    conn: sqlite3.Connection,
    unit_id: int,
    relative: str,
    written: list[Correction],
    outcomes: tuple[Outcome, ...],
    record_ids: dict[tuple[str, int], int],
    stats: IndexStats,
) -> None:
    """One row per entry in ``corrections.json``, with what became of it.

    A unit with no analysis has corrections nothing can be found for: each is
    ``dangling``, which is true and is what the coverage line should say.
    """
    by_number = {outcome.number: outcome for outcome in outcomes}
    for number, item in enumerate(written, start=1):
        outcome = by_number.get(number)
        if not item.active:
            state, record_id = "withdrawn", None
        elif outcome is None:
            state, record_id = STATE_DANGLING, None
        else:
            state = outcome.state
            record_id = (
                record_ids.get((item.record, outcome.index))
                if outcome.index is not None
                else None
            )
        conn.execute(
            """
            INSERT INTO corrections (
                unit_id, number, record, action, source_file, quote, set_values, was,
                reason, created_at, withdrawn_at, state, record_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                unit_id,
                number,
                item.record,
                item.action,
                item.source_file,
                item.quote,
                json.dumps(dict(item.values), ensure_ascii=False, sort_keys=True),
                json.dumps(dict(item.was), ensure_ascii=False, sort_keys=True),
                item.reason,
                item.created_at,
                item.withdrawn_at,
                state,
                record_id,
            ),
        )
        if state != "withdrawn":
            stats.corrections[state] += 1
        if state == STATE_CHANGED:
            stats.recheck.append(f"{relative} #{number}")


def _cited_pairs(analysis: EmailAnalysis | None) -> set[tuple[str, str]]:
    if analysis is None:
        return set()
    cited = {(event.source.file, event.source.quote) for event in analysis.events}
    cited.update(
        (item.source.file, item.source.quote) for item in analysis.action_items
    )
    return cited


def _insert_annotations(
    conn: sqlite3.Connection,
    unit_dir: Path,
    unit_id: int,
    analysis: EmailAnalysis | None,
    stats: IndexStats,
    archive_root: Path | None = None,
) -> None:
    """Rows from ``annotations.json``. Unreadable files warn and skip."""
    notes = load_annotations(unit_dir, archive_root=archive_root)
    cited = _cited_pairs(analysis)
    for note in notes:
        dangling = (note.source_file, note.quote) not in cited
        conn.execute(
            """
            INSERT INTO annotations (
                unit_id, source_file, quote, on_date, medium, participants,
                note, created_at, dangling, outcome
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                unit_id,
                note.source_file,
                note.quote,
                note.on,
                note.medium,
                json.dumps(list(note.participants), ensure_ascii=False),
                note.note,
                note.created_at,
                int(dangling),
                # "" when the note states none, and then it closes nothing.
                note.outcome,
            ),
        )
        stats.annotations += 1


#: The spans of a chat unit whose author is a line's speaker: a typed message and a voice note.
_SPOKEN_IN_CHAT = frozenset({SpanKind.CHAT.value, SpanKind.VOICE.value})


def _actors_for(event, *, kind: UnitKind, attribution: Attribution) -> tuple[str, ...]:
    """Who this event is attributed to.

    A verified chat quote located in one message (a ``chat`` span) with one
    author: that author is ground truth and replaces whatever the model wrote.
    For a forward it is whom the message was forwarded from, whose words they
    are. The quote is located by the rule every record is
    (``analysis/attribution.py``), which refuses when two people's messages, or
    a person's and a system note, hold it (review RQ5). Mail, unverified
    records, and quotes not located that way keep ``event.actors``.

    A chat voice note's transcript (a ``voice`` span in a chat unit) is its
    line's message, so it is read the same way (feature 42, decision 1a). A
    mail's or an imported file's recording keeps ``event.actors``: its
    speakers come only from what the model named in it.
    """
    span = attribution.span
    authors = attribution.envelope.authors
    if (
        kind is UnitKind.CHAT
        and event.verified
        and attribution.location == LOCATION_QUOTE
        and span is not None
        and span.kind in _SPOKEN_IN_CHAT
        and len(authors) == 1
        and authors[0].name
    ):
        return (authors[0].name,)
    return event.actors


@dataclass
class _UnitCut:
    """One unit's source files as read, each cut into spans, and those a cutter failed on."""

    texts: dict[str, str]
    spans: dict[str, SpanIndex]
    failed: list[str]

    def cited(self, analysis: EmailAnalysis) -> dict[str, SpanIndex]:
        """The spans of the files the analysis's records cite: what `unit_spans` gives."""
        files = {
            record.source.file for record in (*analysis.events, *analysis.action_items)
        }
        return {name: spans for name, spans in self.spans.items() if name in files}


def _cut_unit(
    storage: ArchiveStorage,
    unit_dir: Path,
    *,
    metadata: dict | None,
    analysis: EmailAnalysis | None,
    inputs: list[str],
    translation_languages: tuple[str, ...],
    members: dict[str, tuple[str, ...]],
) -> _UnitCut | None:
    """Every source file of one unit, cut into spans; None when the unit cannot be read at all.

    The texts are what ``load_unit`` reads, which is what verification read, so
    a span's offsets are into the text each quote was verified against; and the
    raw inputs it never reads (`raw_inputs`). Read through
    ``ArchiveStorage.source_documents``, ``load_unit``'s own reading, with the
    metadata the build already holds: the rest of ``load_unit`` (the envelope's
    addresses, the threading headers) cuts nothing. One cut serves the records
    and the passages (feature 42 §4).
    """
    try:
        sources = storage.source_documents(
            unit_dir, translation_languages, metadata=metadata
        )
        raw = raw_inputs(unit_dir, metadata, inputs, sources)
        failed: list[str] = []
        spans = source_spans(
            unit_dir=unit_dir,
            sources=sources,
            metadata=metadata,
            analysis=analysis,
            zone=storage.zone,
            members=members,
            raw_inputs=raw,
            failed=failed,
        )
        return _UnitCut({**raw, **sources}, spans, failed)
    except Exception:  # one odd unit must never stop the index; it is counted
        return None


def _input_names(conn: sqlite3.Connection, unit_id: int) -> list[str]:
    """The unit's files `_insert_documents` gave the role ``input``."""
    return [
        row[0]
        for row in conn.execute(
            "SELECT filename FROM documents WHERE unit_id = ? AND role = ?",
            (unit_id, ROLE_INPUT),
        )
    ]


def _cites_any(analysis: EmailAnalysis, files: list[str]) -> bool:
    """Whether a record cites one of ``files``: a failed cut then costs records, and is counted."""
    cited = {
        record.source.file for record in (*analysis.events, *analysis.action_items)
    }
    return any(name in cited for name in files)


def _index_text(
    conn: sqlite3.Connection,
    unit_id: int,
    ref_id: int | None,
    field_name: str,
    text: str,
) -> int:
    """One searchable row, folded as every query is (`search_fold`); none when there is nothing."""
    if not text.strip():
        return 0
    conn.execute(
        "INSERT INTO fts (text, field, unit_id, ref_id) VALUES (?, ?, ?, ?)",
        (search_fold(text), field_name, unit_id, ref_id),
    )
    return 1


@dataclass
class UnitBuild:
    """What `index_unit` reads for every unit, and what it collects for `derive_across_units`.

    ``actor_about`` and ``copies`` are the rows the archive-wide steps write
    after the walk; ``failed`` the units whose records could not be attributed.
    """

    storage: ArchiveStorage
    stats: IndexStats
    translation_languages: tuple[str, ...]
    members: dict[str, tuple[str, ...]]
    actors_prompts: frozenset[str] | None = None
    trigram_mode: str | None = None
    failed: set[int] = field(default_factory=set)
    actor_about: list[tuple] = field(default_factory=list)
    copies: list[passage_rows.CopyCandidate] = field(default_factory=list)


def index_unit(
    conn: sqlite3.Connection,
    build: UnitBuild,
    unit_dir: Path,
    metadata: dict | None,
    *,
    unit_id: int | None = None,
    kept_passages: Mapping[tuple[str, int], tuple[int, tuple]] | None = None,
) -> tuple[str, int]:
    """Write every row of one unit; returns its archive-relative path and its id.

    ``unit_id`` keeps the id a unit already had, for `refresh.refresh_unit_records`;
    so does ``kept_passages`` for its passages (`passage_rows.write_unit`).
    """
    storage, stats = build.storage, build.stats
    reviewed = reviewed_analysis(storage, unit_dir, build.translation_languages)
    analysis, readable = reviewed.analysis, reviewed.readable
    written, outcomes = reviewed.written, reviewed.outcomes
    if not readable:
        state = STATE_UNREADABLE
        stats.unreadable += 1
    elif analysis is None:
        state = STATE_NONE
        stats.unanalysed += 1
    else:
        state = STATE_ANALYSED

    relative = storage.relative_dir(unit_dir)
    unit_id = _insert_unit(
        conn,
        unit_dir=unit_dir,
        relative=relative,
        metadata=metadata,
        analysis=analysis,
        state=state,
        zone=storage.zone,
        unit_id=unit_id,
    )
    stats.units += 1
    unit_kind = read_unit_kind(metadata)
    stats.by_source[unit_kind.value] = stats.by_source.get(unit_kind.value, 0) + 1

    document_ids = _insert_documents(
        conn, unit_dir, unit_id, metadata, build.translation_languages
    )
    stats.documents += len(document_ids)
    cut = _cut_unit(
        storage,
        unit_dir,
        metadata=metadata,
        analysis=analysis,
        inputs=_input_names(conn, unit_id),
        translation_languages=build.translation_languages,
        members=build.members,
    )
    if cut is None:
        stats.passages.not_cut += 1
    else:
        build.copies += passage_rows.write_unit(
            conn,
            unit_id=unit_id,
            unit_dir=unit_dir,
            unit_kind=unit_kind,
            texts=cut.texts,
            spans=cut.spans,
            failed=cut.failed,
            zone=storage.zone,
            fts=stats.fts_available,
            stats=stats.passages,
            trigram_mode=build.trigram_mode,
            kept=kept_passages,
        )
    record_ids: dict[tuple[str, int], int] = {}
    if analysis is not None:
        spans = cut.cited(analysis) if cut is not None else None
        if cut is None or _cites_any(analysis, cut.failed):
            build.failed.add(unit_id)
        record_ids = _insert_analysis(
            conn,
            unit_id,
            analysis,
            document_ids,
            stats,
            stats.fts_available,
            kind=unit_kind,
            metadata=metadata,
            spans=spans or {},
            zone=storage.zone,
            failed=build.failed,
            actor_about=build.actor_about,
            actors_prompts=build.actors_prompts,
        )
    else:
        _insert_participants(
            conn, unit_id, recorded_header_participants(metadata), stats
        )
    _insert_annotations(conn, unit_dir, unit_id, analysis, stats, storage.archive_root)
    if written:
        _insert_corrections(
            conn, unit_id, relative, written, outcomes, record_ids, stats
        )
    return relative, unit_id


def derive_across_units(
    conn: sqlite3.Connection,
    build: UnitBuild,
    *,
    owner_addresses: tuple[str, ...] = (),
) -> str:
    """The steps that read the whole index: people, roles, copies, relations.

    Run once every unit's rows and the threads are written. Returns the
    digest of ``people.json`` that the people were read from.
    """
    storage, stats = build.storage, build.stats
    # Digest before the read: an edit landing between the two then reads
    # as stale (one rebuild too many), never as fresh (bug 125).
    people_file = people_digest(storage.base_path)
    stats.people = resolve_people(conn, read_manual_people(storage.base_path))
    # Feature 40's second half needs the people and the reply graph: about
    # whom each quote is, every role resolved by the rule mentions are, and
    # each record read from quoted history tied to its original.
    record_roles.add_quote_about(conn)
    record_roles.add_actor_about(conn, build.actor_about)
    resolve_record_roles(conn)
    resolve_record_roles(conn, table="passage_roles")
    record_roles.link_quoted_copies(conn, storage, stats.attribution)
    stats.attribution.attachment_copies = link_attachment_copies(
        conn, storage.base_path
    )
    stats.passages.copies_hidden = mark_copies(conn, storage, build.copies)
    record_roles.finish(conn, stats.attribution)
    stats.attribution.failed_units = len(build.failed)
    stats.relations = derive_relations(
        conn, read_verdicts(storage.base_path), owner_addresses=owner_addresses
    )
    return people_file


def _insert_threads(
    conn: sqlite3.Connection,
    storage: ArchiveStorage,
    unit_ids: dict[str, int],
    metadata_of: Mapping[Path, dict | None],
) -> tuple[int, int, int]:
    """Materialise feature 18's reply graph, recomputed from the same headers.

    Recomputed rather than read from anywhere: `threads` has no store of its
    own, and duplicating its resolution here would be a second implementation
    to keep in step. The index is where the edges become joinable, not where
    they are decided.
    """
    graph = build_thread_graph(load_thread_messages(storage, metadata_of))
    thread_of = {key: thread for thread in graph.threads for key in thread.message_keys}
    rows = edges = dangling = 0
    for key, link in graph.parents.items():
        unit_id = unit_ids.get(key)
        if unit_id is None:
            continue
        thread = thread_of.get(key)
        conn.execute(
            """
            INSERT INTO threads (
                unit_id, parent_unit_id, parent_id, reason, parent_present,
                uncertain_because
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                unit_id,
                unit_ids.get(link.parent_key) if link.parent_key else None,
                link.parent_id,
                link.reason,
                int(link.present),
                gap_reason(
                    dangling_parent=not link.present and bool(link.parent_id),
                    thread_incomplete=bool(thread.missing_ancestors)
                    if thread
                    else False,
                ),
            ),
        )
        rows += 1
        if link.parent_key:
            edges += 1
        elif link.parent_id:
            # A stated reply whose parent this archive does not hold. Counted
            # apart from both: it is not an edge in the graph, and calling it a
            # root would turn "the parent is missing" into "this started a
            # conversation".
            dangling += 1
    return rows, edges, dangling


@manifests_read_once()
def build_index(
    storage: ArchiveStorage,
    *,
    translation_languages: tuple[str, ...] = (),
    destination: Path | None = None,
    owner_addresses: tuple[str, ...] = (),
    actors_prompts: frozenset[str] | None = None,
) -> IndexStats:
    """Rebuild the whole index from the tree, atomically.

    Every command that rebuilds goes through `build_index_for`, which fills
    the keywords below from the settings; called bare, a test's build reads
    ``actors`` from every analysis and knows no owner.

    Built into a temporary file and moved into place with ``os.replace`` at the
    end, so an interrupted build cannot leave a half-populated database behind
    the name everything queries. The temporary file is in the temporary folder
    of the system (``TMPDIR``), not beside the archive: SQLite's one long
    transaction, its journal and its fsyncs fail with "disk I/O error" on a
    shared folder of a virtual machine, such as an archive that Podman on
    macOS mounts over virtiofs (W-2026-12-14-sux). The finished file is then
    copied beside the destination as one plain write. Wholesale rather than
    incremental on purpose: the archive is the source of truth, so there is no
    stale-row problem to solve. The two exceptions are the writes of `corpus serve`, which waits
    for them inside a request: `refresh_unit_notes` below and `index.refresh`.
    Both reuse the steps of this build and fall back to it.

    ``owner_addresses`` is `PipelineSettings.archive_owner_addresses`, passed
    as `translation_languages` is: the archive owner, whom tier 2 does not
    count as a shared person. ``actors_prompts`` are the prompt ids whose
    analyses' ``actors`` count as ``about`` (`current_prompt_ids`); None reads
    them from every analysis.
    """
    destination = destination or index_path(storage.base_path)
    building = destination.with_name(destination.name + ".building")
    building.unlink(missing_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix="corpus-index-"))

    stats = IndexStats()
    conn = sqlite3.connect(scratch / destination.name)
    try:
        stats.fts_available = create_schema(conn)
        trigram_mode = trigram.mode(conn)
        unit_ids: dict[str, int] = {}
        # One walk and one reading of each unit_metadata.json for the whole
        # build (W-63): the members, the main loop and the threads share it.
        metadata_of = {
            unit_dir: ArchiveStorage.load_unit_metadata(
                unit_dir, archive_root=storage.archive_root
            )
            for unit_dir in storage.list_unit_dirs()
        }
        # Everyone in each chat conversation, from every burst, before the
        # loop, because a burst does not hold them all.
        unit_build = UnitBuild(
            storage=storage,
            stats=stats,
            translation_languages=translation_languages,
            members=conversation_members(storage, metadata_of),
            actors_prompts=actors_prompts,
            trigram_mode=trigram_mode,
        )
        for unit_dir, metadata in metadata_of.items():
            relative, unit_id = index_unit(conn, unit_build, unit_dir, metadata)
            unit_ids[relative] = unit_id

        stats.thread_rows, stats.reply_edges, stats.dangling_edges = _insert_threads(
            conn, storage, unit_ids, metadata_of
        )
        people_file = derive_across_units(
            conn, unit_build, owner_addresses=owner_addresses
        )

        conn.executemany(
            "INSERT INTO meta (key, value) VALUES (?, ?)",
            [
                ("index_version", str(INDEX_VERSION)),
                ("built_at", timestamps.now()),
                ("archive", str(storage.base_path)),
                # The zone `units.date` was filed in: a reader of the index
                # shows times in the frame the build used, not in its own.
                ("time_zone", time_frame.zone_name(storage.zone)),
                ("units", str(stats.units)),
                ("events", str(stats.events)),
                ("people", str(stats.people.people)),
                (PEOPLE_DIGEST_KEY, people_file),
                ("relations", str(stats.relations.total)),
                ("fts", "yes" if stats.fts_available else "no"),
                # Feature 42: how the text rows were folded, and which cutting
                # rules made the passages; a change to either is a rebuild.
                ("search_fold", SEARCH_FOLD),
                ("passage_rules", PASSAGE_RULES),
            ],
        )
        stats.edited_documents = int(
            conn.execute("SELECT count(*) FROM documents WHERE edited = 1").fetchone()[
                0
            ]
        )
        conn.commit()
        conn.close()
        _move_into_place(scratch / destination.name, building, destination)
    finally:
        conn.close()
        shutil.rmtree(scratch, ignore_errors=True)
    return stats


def _move_into_place(built: Path, building: Path, destination: Path) -> None:
    """Copy the finished index beside ``destination``, then rename it there.

    The rename stays on the destination's file system, so it is atomic; a
    rename across file systems is not. A failed copy leaves no ``.building``.
    """
    try:
        shutil.copyfile(built, building)
        with open(building, "rb") as copied:
            os.fsync(copied.fileno())
    except OSError:
        building.unlink(missing_ok=True)
        raise
    _remove_journals(destination)
    os.replace(building, destination)


def _remove_journals(destination: Path) -> None:
    """Delete what SQLite left beside the index that is about to be replaced.

    A `corpus serve` that was stopped during a write in place leaves a rollback
    journal. SQLite would play it back into the new file at the next open, and
    the new index would then hold old rows, or be damaged.
    """
    for suffix in ("-journal", "-wal", "-shm"):
        destination.with_name(destination.name + suffix).unlink(missing_ok=True)


#: At most this many corrections are named for re-check; the rest are counted.
RECHECK_SHOWN = 10


def _undated_lines(stats: IndexStats) -> list[str]:
    """Records whose date is shown but files them as undated, and why."""
    total = stats.dates_unreadable + stats.dates_contradicted
    if not total:
        return []
    return [
        f"    filed undated{total:>7}  ({stats.dates_unreadable} date(s) not ISO, "
        f"{stats.dates_contradicted} contradicted by their own quote)"
    ]


def _review_lines(stats: IndexStats) -> list[str]:
    """Feature 41's coverage: what the corrections did, and what to look at again."""
    lines: list[str] = []
    total = sum(stats.corrections.values())
    if total:
        states = ", ".join(
            f"{stats.corrections[state]} {state}"
            for state in review.STATES
            if stats.corrections.get(state)
        )
        lines.append(f"  review: {total} correction(s) — {states}")
    if stats.hidden:
        lines.append(
            f"    hidden       {stats.hidden:>6}  (kept and flagged; in no count above, "
            "query --include-hidden shows them)"
        )
    if stats.recheck:
        shown = ", ".join(stats.recheck[:RECHECK_SHOWN])
        more = len(stats.recheck) - RECHECK_SHOWN
        lines.append(
            f"    re-check: {shown}{f' and {more} more' if more > 0 else ''}"
            " (a re-analysis moved the record; the correction still applies)"
        )
    if stats.corrections.get(STATE_DANGLING) or stats.corrections.get(
        review.STATE_AMBIGUOUS
    ):
        lines.append("    query --corrections lists every correction and its state")
    if stats.edited_documents:
        lines.append(
            f"  hand-edited files{stats.edited_documents:>6}  (convert --force keeps them)"
        )
    return lines


def format_stats(stats: IndexStats, destination: Path | str) -> str:
    lines = [
        f"Index written to {destination}",
        "",
        f"  units            {stats.units:>6}",
    ]
    for kind, count in sorted(stats.by_source.items()):
        lines.append(f"    {kind:<13}{count:>6}")
    lines += [
        f"  documents        {stats.documents:>6}",
        f"  events           {stats.events:>6}",
        *_undated_lines(stats),
        f"  actor mentions   {stats.actors:>6}",
        *(
            [
                f"  {stats.actors_older_prompt} unit(s) were analysed by an older prompt: their "
                "actors are not read as whom a record is about until "
                "`summarize --redo-changed-prompt`."
            ]
            if stats.actors_older_prompt
            else []
        ),
        f"  participants     {stats.participants:>6}",
        f"  action items     {stats.action_items:>6}",
        f"  annotations      {stats.annotations:>6}",
        *_review_lines(stats),
        f"  reply edges      {stats.reply_edges:>6}  (of {stats.thread_rows} unit(s))",
        *(
            [
                f"    dangling       {stats.dangling_edges:>6}  (a stated reply whose parent is not here)"
            ]
            if stats.dangling_edges
            else []
        ),
        f"  people           {stats.people.people:>6}",
        f"  name mentions    {stats.people.mentions:>6}",
    ]
    people = stats.people
    if people.mentions:
        # Printed as a share, and never as "resolution is fine": how much of
        # the corpus a person query cannot reach is the number that decides
        # whether its answers can be trusted.
        share = 100.0 * people.resolved / people.mentions
        lines.append(
            f"    resolved     {people.resolved:>6}  ({share:.1f}%), "
            f"{people.ambiguous} ambiguous, {people.shared} shared, "
            f"{people.unresolved} unresolved"
        )
    if people.shared_names:
        # Reported, not silently applied: this is a threshold, and the count is
        # how you tell whether it is set right for your archive.
        lines.append(
            f"    {people.shared_names} display name(s) name an organisation or role, "
            "not a person"
        )
    if people.manual:
        lines.append(f"    from people.json {people.manual:>2}")
        if people.demotions_overridden:
            lines.append(
                f"    people.json overrode {people.demotions_overridden} demotion(s)"
            )
        if people.manual_unique_lost:
            lines.append(
                f"    people.json made {people.manual_unique_lost} previously unique "
                "name(s) ambiguous"
            )
    lines += record_roles.format_attribution(stats.attribution)

    lines += _relation_lines(stats.relations)
    lines += passage_rows.format_passages(
        stats.passages, records=stats.fts_rows, fts=stats.fts_available
    )
    if stats.unanalysed or stats.unreadable:
        lines.append("")
        lines.append(
            f"  {stats.unanalysed} unit(s) carry no analysis, "
            f"{stats.unreadable} carry one that could not be read - "
            "both are indexed, with analysis_state saying which."
        )
    return "\n".join(lines)


def _relation_line(label: str, count: int, note: str) -> str:
    """One line under ``obligations``, its count in that line's column."""
    return f"    {label:<13}{count:>8}  ({note})"


def _relation_lines(rel: RelationStats) -> list[str]:
    """What answered the obligations, at the floor `query --unanswered` reads.

    Bug 132: this summary counted obligations of every grade while `query
    --unanswered` lists only verified ones, so the two disagreed on any archive
    with an unverified request. The breakdown is now at query's floor and by
    its closing rule (`relations.count_open`), so ``unanswered`` here is the
    count query lists; the all-grade total stays on the first line, so nothing
    leaves the summary in silence.

    Split by evidence, not totalled: a reply edge rests on a header fact, a
    confirmed candidate on a model's verdict, and a reader who sees one
    "answered" number will trust all of it. Not "deterministic" either: the
    reply *edge* is a header fact, but which event in that reply answers which
    obligation is a kind rule, and a kind rule is a guess.
    """
    lines: list[str] = []
    if rel.obligations:
        floor = rel.floor
        below = rel.obligations - floor.verified - floor.quoted_copies
        lines.append(f"  obligations      {rel.obligations:>6}  (every grade)")
        copies = (
            f"; {floor.quoted_copies} quoted copies listed at their original"
            if floor.quoted_copies
            else ""
        )
        lines.append(
            _relation_line(
                "verified",
                floor.verified,
                f"query --unanswered's floor; {below} below it, --grade lowers it{copies}",
            )
        )
        if floor.by_note:
            lines.append(
                _relation_line(
                    "by a note", floor.by_note, "a note that states its outcome"
                )
            )
        if floor.by_itself:
            lines.append(
                _relation_line(
                    "by itself", floor.by_itself, "a payment that reports itself paid"
                )
            )
        lines.append(
            _relation_line(
                "by reply edge", floor.by_reply, "header edge, paired by kind"
            )
        )
        lines.append(
            _relation_line(
                "by relate", floor.by_model, "a candidate the model confirmed"
            )
        )
        lines.append(
            _relation_line(
                "unanswered", floor.unanswered, "what query --unanswered lists"
            )
        )
        if floor.possibly_answered:
            lines.append(
                _relation_line(
                    "  possibly",
                    floor.possibly_answered,
                    "of those, beside a candidate nobody decided: relate asks the model",
                )
            )
    if rel.confirmed_by_model or rel.rejected_by_model:
        lines.append(
            _relation_line(
                "adjudicated",
                rel.confirmed_by_model + rel.rejected_by_model,
                f"{rel.confirmed_by_model} confirmed, {rel.rejected_by_model} rejected",
            )
        )
    if rel.stale_verdicts:
        lines.append(
            _relation_line(
                "stale",
                rel.stale_verdicts,
                "verdict kind/quote no longer match the records under those keys",
            )
        )
    if rel.reported_in_reply:
        lines.append(
            _relation_line(
                "reported",
                rel.reported_in_reply,
                "request(s) reported in a reply as an occurrence or statement: relate decides",
            )
        )
    if rel.same_speaker:
        lines.append(
            _relation_line(
                "same speaker",
                rel.same_speaker,
                "pair(s) not made: the answer's speaker also said the obligation",
            )
        )
    if rel.no_window:
        lines.append(
            _relation_line(
                "no window", rel.no_window, "no candidate sought: the unit has no date"
            )
        )
    if rel.obligations:
        lines.append(_owner_line(rel))
    if rel.owner_payer or rel.owner_payee:
        lines.append(
            f"    payments: {rel.owner_payer} you owe, {rel.owner_payee} owed to you "
            "(of those whose direction is stated, every grade)"
        )
    return lines


def _owner_line(rel: RelationStats) -> str:
    """Whom tier 2 does not count as a shared person, or that it drops no one (RQ3)."""
    if not rel.owner_addresses:
        return (
            '    owner: no address known, so tier 2 drops no one from "shared person" '
            "(IMAP usernames that are addresses count; or set owner_addresses in config.json)"
        )
    if not rel.owner_people:
        return (
            f"    owner: {rel.owner_addresses} address(es) known, none of them in this "
            'archive, so tier 2 drops no one from "shared person"'
        )
    return (
        f"    owner: {rel.owner_people} person(s) from {rel.owner_addresses} address(es), "
        "not counted as a shared person by tier 2"
    )


def current_prompt_ids(settings: PipelineSettings) -> frozenset[str]:
    """The ids of the extraction prompt now in force, as `summarize` stamps them.

    One for each kind of model, because the id names the kind and only the AI
    service knows which one is set up. The index asks no service.
    """
    from email_to_disk.analysis.analyzers.structured import system_prompt_for
    from email_to_disk.analysis.prompts import prompt_ids_of_any_model

    return prompt_ids_of_any_model(
        system_prompt_for(settings),
        settings.analysis.prompt_dir or None,
        settings=settings,
    )


def build_index_for(
    settings: PipelineSettings,
    storage: ArchiveStorage | None = None,
    *,
    destination: Path | None = None,
) -> IndexStats:
    """``corpus index`` as every command runs it: `index`, the workshop, `nest`,
    `reorganize` and `refile` rebuild with the same zone, languages, owner
    addresses and prompt, so no rebuild files the archive differently."""
    storage = storage or ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    return build_index(
        storage,
        translation_languages=(settings.translation.target_language,),
        destination=destination or index_path(storage.base_path),
        owner_addresses=settings.archive_owner_addresses,
        actors_prompts=current_prompt_ids(settings),
    )


def refresh_unit_notes(
    storage: ArchiveStorage,
    unit_dir: Path,
    *,
    translation_languages: tuple[str, ...] = (),
) -> bool:
    """Rewrite one unit's rows of ``annotations`` from its ``annotations.json``, in place.

    An exception to the wholesale rebuild of `build_index`. A note is a
    table of its own and nothing the build derives reads it: a note closes an
    obligation through `relations.closed_by_note_sql`, at query time. So these
    rows are all that a saved note changes, and `_insert_annotations` writes
    them as a full build does. The workshop saved a note and then rebuilt the
    whole index inside the request: 7.9 s on 2,250 units.

    False, with nothing written, when there is no index of this version or it
    holds no row for the unit; the caller then rebuilds.
    """
    destination = index_path(storage.base_path)
    if not destination.exists():
        return False
    conn = sqlite3.connect(destination)
    try:
        version = conn.execute(
            "SELECT value FROM meta WHERE key = 'index_version'"
        ).fetchone()
        unit = conn.execute(
            "SELECT id FROM units WHERE path = ?", (storage.relative_dir(unit_dir),)
        ).fetchone()
        if version is None or version[0] != str(INDEX_VERSION) or unit is None:
            return False
        reviewed = reviewed_analysis(storage, unit_dir, translation_languages)
        with conn:
            conn.execute("DELETE FROM annotations WHERE unit_id = ?", (unit[0],))
            _insert_annotations(
                conn,
                unit_dir,
                unit[0],
                reviewed.analysis,
                IndexStats(),
                storage.archive_root,
            )
        return True
    except sqlite3.Error:
        return False
    finally:
        conn.close()


def run_index(
    settings: PipelineSettings, args: argparse.Namespace | None = None
) -> None:
    """``corpus index``. Reads the archive, writes one database, no model calls."""
    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    destination = index_path(storage.base_path)
    stats = build_index_for(settings, storage, destination=destination)
    print(format_stats(stats, shown_path(destination, storage.archive_root)))
