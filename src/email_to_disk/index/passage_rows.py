"""One unit's passages written into the index, with the counts ``index`` prints.

Feature 42 §4. `passages.passages_of` cuts each file's spans; this writes a
``passages`` row per passage, a ``passage_roles`` row per party its span's
envelope states (`record_roles.envelope_roles`, the rows a record gets, with
no ``about``), and a folded ``passages_fts`` row. Each passage is labelled by
the kind of file it is in (`source_label`) and marked where its words are a
machine's reading: OCR, a transcript (and a segment flagged as possibly not
speech), or a sidecar corrected by hand.

The coverage counts only: ``index`` prints no name.
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import tzinfo
from pathlib import Path

from email_to_disk.analysis.attribution import SpanIndex, source_of
from email_to_disk.analysis.verify import normalise_for_matching, occurs_normalised
from email_to_disk.archive.carrying_line import HOWS
from email_to_disk.archive.envelope import Evidence, SpanKind
from email_to_disk.archive.provenance import written_sidecars
from email_to_disk.archive.unit_kinds import traits_of
from email_to_disk.archive.units import BODY_FILENAME, UnitKind
from email_to_disk.index import passages as cutting
from email_to_disk.index.record_roles import (
    envelope_roles,
    moment_columns,
    strongest_evidence,
)
from email_to_disk.index import trigram
from email_to_disk.index.search_fold import search_fold

SOURCE_BODY = "body"
SOURCE_ATTACHMENT = "attachment"
SOURCE_TRANSCRIPT = "transcript"
SOURCE_IMPORTED = "imported"
SOURCE_PAGE = "page"

#: In the order the coverage lists them, with the word it lists each under.
SOURCES: tuple[tuple[str, str], ...] = (
    (SOURCE_BODY, "body"),
    (SOURCE_ATTACHMENT, "attachments"),
    (SOURCE_TRANSCRIPT, "transcripts"),
    (SOURCE_IMPORTED, "imported"),
    (SOURCE_PAGE, "pages"),
)

UNLINKED = "unlinked"
_UNKNOWN = "unknown"


@dataclass
class PassageStats:
    """What the passages hold: the block ``index`` prints under ``searchable text``."""

    passages: int = 0
    by_source: Counter = field(default_factory=Counter)
    #: Passages by the strongest evidence among their speakers; ``unknown`` for none.
    speakers: Counter = field(default_factory=Counter)
    copies_hidden: int = 0
    from_ocr: int = 0
    from_transcript: int = 0
    suspect: int = 0
    #: Chat voice notes, each once, by ``how`` their line was linked, or ``unlinked``.
    voice_notes: Counter = field(default_factory=Counter)
    #: Files a cutter failed on (or a unit that could not be read at all).
    not_cut: int = 0
    #: Files indexed only up to `passages.FILE_LIMIT`.
    cut_short: int = 0


@dataclass(frozen=True)
class CopyCandidate:
    """A quoted passage of a mail, with its paragraphs normalised: maybe a copy of an ancestor's text."""

    passage_id: int
    unit_id: int
    paragraphs: tuple[str, ...]


@dataclass(frozen=True)
class _Marks:
    """What the ``documents`` row and the manifest say about one file."""

    ocr: bool = False
    edited: bool = False
    transcribed: bool = False
    suspect: tuple[str, ...] = ()


def source_label(
    name: str, *, unit_kind: UnitKind, span_kind: str, transcribed: bool
) -> str:
    """Which kind of file a passage is in: ``body``, ``attachment``, ``transcript``, ``imported``, ``page``.

    A transcript is one wherever it lies, so its doubt is never lost under
    ``imported``. An ``import-url`` page is ``page``; any other file of an
    imported or knowledge unit, its body included, ``imported``.
    """
    if transcribed and name != BODY_FILENAME:
        return SOURCE_TRANSCRIPT
    if span_kind == SpanKind.PAGE.value:
        return SOURCE_PAGE
    if traits_of(unit_kind).whole_files:
        return SOURCE_IMPORTED
    return SOURCE_BODY if name == BODY_FILENAME else SOURCE_ATTACHMENT


def write_unit(
    conn: sqlite3.Connection,
    *,
    unit_id: int,
    unit_dir: Path,
    unit_kind: UnitKind,
    texts: Mapping[str, str],
    spans: Mapping[str, SpanIndex],
    failed: Sequence[str],
    zone: tzinfo | str,
    fts: bool,
    stats: PassageStats,
    trigram_mode: str | None = None,
    kept: Mapping[tuple[str, int], tuple[int, tuple]] | None = None,
) -> list[CopyCandidate]:
    """Every passage of one unit, written; returns the quoted ones the copy test reads later.

    ``kept`` is the unit's passages as the index holds them, by ``(file,
    ordinal)``: ``(id, kept_values)``. Then no passage and no full-text row is
    written; each passage keeps its row and only its roles are written. A
    passage that is not kept as it is now cut raises `PassagesChanged`.
    """
    stats.not_cut += len(failed)
    placed = 0
    marks = _marks(conn, unit_id, unit_dir)
    candidates: list[CopyCandidate] = []
    voice_notes: dict[str, str] = {}
    for name in sorted(spans):
        text = texts.get(name, "")
        cut = cutting.passages_of(name, text, spans[name].spans)
        stats.cut_short += cut.cut_short
        mark = marks.get(name) or _Marks(transcribed=_transcribed(unit_dir, name))
        for passage in cut.passages:
            span = passage.span
            if traits_of(unit_kind).speaks and span.kind == SpanKind.VOICE.value:
                voice_notes[name] = span.voice_link or UNLINKED
            label = source_label(
                name,
                unit_kind=unit_kind,
                span_kind=span.kind,
                transcribed=mark.transcribed,
            )
            suspect = mark.transcribed and _holds_any(passage.text, mark.suspect)
            values = _passage_values(passage, label, mark, suspect, zone)
            placed += 1
            if kept is not None:
                passage_id = _kept_id(kept, passage, values)
            else:
                passage_id = _insert(conn, unit_id, values)
            if fts and kept is None:
                conn.execute(
                    "INSERT INTO passages_fts (rowid, text) VALUES (?, ?)",
                    (passage_id, search_fold(passage.indexed)),
                )
                if trigram_mode:
                    trigram.insert(conn, passage_id, passage.indexed, trigram_mode)
            roles = [
                (
                    passage_id,
                    unit_id,
                    role,
                    party.value,
                    party.name,
                    party.address,
                    evidence,
                    disputed,
                    cue,
                )
                for role, party, evidence, disputed, cue in envelope_roles(
                    span.envelope
                )
                # A chat line addressed to "everyone else" states no addressee of its own:
                # one row per member on every line tripped the build-time gate (feature 42
                # §4, remedy 1). The members are the unit's participants.
                if party.value and evidence != Evidence.CONVERSATION.value
            ]
            conn.executemany(
                """
                INSERT INTO passage_roles (
                    passage_id, unit_id, role, value, name, address, evidence, disputed, cue
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                roles,
            )
            stats.passages += 1
            stats.by_source[label] += 1
            stats.speakers[strongest_evidence(span.envelope.authors)] += 1
            stats.from_ocr += mark.ocr
            stats.from_transcript += mark.transcribed
            stats.suspect += suspect
            if (
                traits_of(unit_kind).quotes_history
                and span.kind == SpanKind.QUOTED.value
            ):
                candidates.append(
                    CopyCandidate(
                        passage_id,
                        unit_id,
                        tuple(normalise_for_matching(p) for p in passage.paragraphs),
                    )
                )
    stats.voice_notes.update(voice_notes.values())
    if kept is not None and placed != len(kept):
        raise PassagesChanged(f"{len(kept)} passages kept, {placed} cut now")
    return candidates


class PassagesChanged(Exception):
    """A unit's passages, cut again, differ from the rows the index keeps for it."""


#: The ``passages`` columns `_passage_values` gives, in its order.
KEPT_COLUMNS = (
    "file, source, ordinal, start_offset, end_offset, text, span_kind, depth, "
    "said_at, said_at_instant, said_at_original, said_at_precision, said_at_evidence, "
    "passed_on_at, voice_link, from_ocr, from_transcript, from_edited_text, suspect"
)


def kept_passages(
    conn: sqlite3.Connection, unit_id: int
) -> dict[tuple[str, int], tuple[int, tuple]]:
    """The unit's passages as the index holds them, in the shape ``write_unit`` takes as ``kept``."""
    return {
        (row[1], row[3]): (row[0], tuple(row[1:]))
        for row in conn.execute(
            f"SELECT id, {KEPT_COLUMNS} FROM passages WHERE unit_id = ?", (unit_id,)
        )
    }


def _kept_id(
    kept: Mapping[tuple[str, int], tuple[int, tuple]],
    passage: cutting.Passage,
    values: tuple,
) -> int:
    """The id of the kept row that holds ``values``; `PassagesChanged` when none does."""
    row = kept.get((passage.file, passage.ordinal))
    if row is None or row[1] != values:
        raise PassagesChanged(f"{passage.file} passage {passage.ordinal} changed")
    return row[0]


def _insert(conn: sqlite3.Connection, unit_id: int, values: tuple) -> int:
    cursor = conn.execute(
        f"INSERT INTO passages (unit_id, {KEPT_COLUMNS}) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (unit_id, *values),
    )
    return int(cursor.lastrowid)


def _passage_values(
    passage: cutting.Passage,
    label: str,
    mark: _Marks,
    suspect: bool,
    zone: tzinfo | str,
) -> tuple:
    """One passage's columns, in the order of `KEPT_COLUMNS`."""
    span = passage.span
    said_at, instant, as_stated, precision, how = moment_columns(
        span.envelope.said_at, zone
    )
    return (
        passage.file,
        label,
        passage.ordinal,
        passage.start,
        passage.end,
        passage.text,
        span.kind,
        span.depth,
        said_at,
        instant,
        as_stated,
        precision,
        how,
        moment_columns(span.envelope.passed_on_at, zone)[0],
        span.voice_link if span.kind == SpanKind.VOICE.value else "",
        int(mark.ocr),
        int(mark.transcribed),
        int(mark.edited),
        int(suspect),
    )


def _marks(conn: sqlite3.Connection, unit_id: int, unit_dir: Path) -> dict[str, _Marks]:
    """Each file's OCR, hand-edit and transcript marks, as its ``documents`` row records them."""
    rows = conn.execute(
        "SELECT filename, used_ocr, edited, transcribed FROM documents WHERE unit_id = ?",
        (unit_id,),
    ).fetchall()
    suspects: dict[str, tuple[str, ...]] = {}
    if any(row[3] for row in rows):
        try:
            suspects = {
                name: record.suspect
                for name, record in written_sidecars(unit_dir).items()
            }
        except (
            Exception
        ):  # no manifest to read: nothing flagged, the words are still marked
            suspects = {}
    return {
        # 2 is a ZIP's mixed sidecar (`build.TRANSCRIBED_MIXED`): possibly a
        # transcript, read at query time, and not one here.
        name: _Marks(bool(ocr), bool(edited), transcribed == 1, suspects.get(name, ()))
        for name, ocr, edited, transcribed in rows
    }


def _transcribed(unit_dir: Path, name: str) -> bool:
    return name != BODY_FILENAME and source_of(unit_dir, name)[1]


def _holds_any(text: str, segments: Sequence[str]) -> bool:
    haystack = normalise_for_matching(text)
    return any(
        needle and occurs_normalised(needle, haystack)
        for needle in (normalise_for_matching(segment) for segment in segments)
    )


def format_passages(stats: PassageStats, *, records: int, fts: bool) -> list[str]:
    """The coverage block for passages, under the record rows' ``searchable text``."""
    if not fts:
        return [
            "  searchable text       - (this SQLite has no FTS5; the rest is indexed)",
            f"  passages          {stats.passages} (found by LIKE only)",
        ]
    known = sum(n for evidence, n in stats.speakers.items() if evidence != _UNKNOWN)
    by_evidence = " · ".join(
        f"{evidence} {n}"
        for evidence, n in stats.speakers.most_common()
        if evidence != _UNKNOWN
    )
    lines = [
        f"  searchable text   records {records} · passages {stats.passages}",
        "  passages          "
        + " · ".join(f"{word} {stats.by_source.get(key, 0)}" for key, word in SOURCES),
        f"  said by           known {known}"
        + (f" ({by_evidence})" if by_evidence else "")
        + f" · unknown {stats.speakers.get(_UNKNOWN, 0)}",
        f"  quoted copies     {stats.copies_hidden} hidden (original in the archive)",
        f"  from OCR          {stats.from_ocr} · from a transcript {stats.from_transcript}"
        f" (suspect {stats.suspect})",
    ]
    if stats.voice_notes:
        linked = {how: stats.voice_notes.get(how, 0) for how in HOWS}
        lines.append(
            f"  voice notes       linked to their line {sum(linked.values())} ("
            + " · ".join(f"{how} {n}" for how, n in linked.items())
            + f") · {UNLINKED} {stats.voice_notes.get(UNLINKED, 0)}"
        )
    lines.append(
        f"  files             not cut {stats.not_cut} · cut short {stats.cut_short}"
        f" (over {cutting.FILE_LIMIT:,} characters)"
    )
    return lines
