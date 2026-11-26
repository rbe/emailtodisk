"""The passages a text query found, shown under their unit in the record's role shape.

Feature 42 §5, *What is shown*: up to ``--passages N`` matching passages per
unit, in file order, each with the who-line a record has (`query._who_line`)
and a snippet cut around its first hit. A chat line that names no addressee
is addressed to the rest of its conversation (`conversation_members`), shown
as records show it: ``to … [conversation]``. JSON gives a passage the record's
role shape, with no ``about``: passages carry none.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from email_to_disk.archive.envelope import Evidence
from email_to_disk.index import trigram
from email_to_disk.index.conversation_members import LINE_KINDS, members_of
from email_to_disk.index.text_query import TextQuery, snippet

if TYPE_CHECKING:
    from email_to_disk.index.query import PartyHit

#: The roles a passage carries, in the order a reader is shown them.
PASSAGE_ROLES: tuple[str, ...] = ("speaker", "signer", "addressee", "passed_on_by")


@dataclass
class PassageHit:
    file: str
    source: str
    ordinal: int
    start: int
    end: int
    snippet: str
    #: ``(start, end)`` of each hit within ``snippet``.
    highlights: list[tuple[int, int]] = field(default_factory=list)
    span_kind: str = ""
    roles: dict[str, list[PartyHit]] = field(default_factory=dict)
    said_at: str = ""
    said_at_shown: str = ""
    said_at_original: str = ""
    said_at_precision: str = ""
    said_at_evidence: str = ""
    passed_on_at: str = ""
    #: The unit holding the original, for a quoted copy shown on request.
    copy_of: str = ""
    voice_link: str = ""
    from_ocr: bool = False
    from_transcript: bool = False
    #: The file is a ZIP's sidecar that mixes machine-heard members with written text.
    may_be_transcript: bool = False
    from_edited_text: bool = False
    suspect: bool = False
    #: What `_who_line` reads on a record and a passage does not have.
    location: str = ""
    quoted_from: str = ""
    #: Found only by the trigram pass: the word lies inside a longer one (a weaker match).
    inside_word: bool = False
    #: With a word list (feature 43): ``part`` (a compound the list explains) or
    #: ``letters_only``; empty where no list sorted the second pass.
    inside_kind: str = ""
    #: With ``--synonyms`` (feature 43): found by a synonym of a typed word, not by the word.
    #: ``synonyms`` names each ``(typed word, synonym)`` the passage holds.
    by_synonym: bool = False
    synonyms: list[tuple[str, str]] = field(default_factory=list)
    #: With ``--forms`` (feature 43, module 5): found by another form of a typed word, not by the word.
    #: ``forms`` names each ``(form, its lemmas, whether it is a lemma itself)`` the passage holds.
    by_form: bool = False
    forms: list[tuple[str, tuple[str, ...], bool]] = field(default_factory=list)

    def party(self, role: str) -> list[PartyHit]:
        return self.roles.get(role, [])


def shown_passages(
    conn: sqlite3.Connection,
    unit_ids: Sequence[int],
    where: str,
    params: list,
    *,
    most: int,
    query: TextQuery,
    zone: str,
    inside_words: bool = False,
    inside: bool = False,
    inside_kind: str = "",
    named: Callable[[str], list[tuple[str, str]]] | None = None,
    named_forms: Callable[[str], list[tuple[str, tuple[str, ...], bool]]] | None = None,
) -> dict[int, list[PassageHit]]:
    """Up to ``most`` passages ``where`` keeps in each unit, in file order.

    ``inside``: they are the trigram pass's (words inside longer words): marked
    so, and only the words the second pass searched are shown where they lie
    inside words (the others as in the first pass).

    ``named``: they are the synonym list's. It reads a passage's whole text and
    answers the ``(typed word, synonym)`` pairs the passage holds. ``named_forms``: they are
    the other-forms list's, and it answers the forms (with their lemmas) the passage holds.
    """
    from email_to_disk.index.query import said_at_shown

    if not unit_ids or most <= 0:
        return {}
    inside_terms = frozenset(trigram.words(query)) if inside else frozenset()
    rows = conn.execute(
        f"""
        SELECT * FROM (
            SELECT p.*, cu.path AS copy_path, u.source_kind AS unit_kind,
                   (SELECT d.transcribed FROM documents d
                     WHERE d.unit_id = p.unit_id AND d.filename = p.file) AS doc_transcribed,
                   row_number() OVER (PARTITION BY p.unit_id ORDER BY p.file, p.ordinal) AS shown_rank
            FROM passages p
            JOIN units u ON u.id = p.unit_id
            LEFT JOIN units cu ON cu.id = p.copy_of_unit
            WHERE p.unit_id IN (SELECT value FROM json_each(?)) AND {where}
        ) WHERE shown_rank <= ? ORDER BY unit_id, shown_rank
        """,
        [json.dumps(list(unit_ids)), *params, most],
    ).fetchall()
    hits: dict[int, PassageHit] = {}
    by_unit: dict[int, list[PassageHit]] = {}
    chat_lines: list[tuple[int, int]] = []
    for row in rows:
        shown, marks = snippet(
            row["text"], query, inside_words=inside_words, inside_terms=inside_terms
        )
        said_at = row["said_at"] or ""
        original = row["said_at_original"] or ""
        precision = row["said_at_precision"] or ""
        hit = PassageHit(
            file=row["file"],
            source=row["source"],
            ordinal=int(row["ordinal"]),
            start=int(row["start_offset"]),
            end=int(row["end_offset"]),
            snippet=shown,
            highlights=marks,
            span_kind=row["span_kind"],
            said_at=said_at,
            said_at_shown=said_at_shown(said_at, original, precision, zone),
            said_at_original=original,
            said_at_precision=precision,
            said_at_evidence=row["said_at_evidence"] or "",
            passed_on_at=row["passed_on_at"] or "",
            copy_of=row["copy_path"] or "",
            voice_link=row["voice_link"] or "",
            from_ocr=bool(row["from_ocr"]),
            from_transcript=bool(row["from_transcript"]),
            may_be_transcript=not row["from_transcript"]
            and row["doc_transcribed"] == 2,
            from_edited_text=bool(row["from_edited_text"]),
            suspect=bool(row["suspect"]),
            inside_word=inside,
            inside_kind=inside_kind,
            by_synonym=named is not None,
            synonyms=named(row["text"] or "") if named is not None else [],
            by_form=named_forms is not None,
            forms=named_forms(row["text"] or "") if named_forms is not None else [],
        )
        hits[int(row["id"])] = hit
        by_unit.setdefault(int(row["unit_id"]), []).append(hit)
        if row["unit_kind"] == "chat" and row["span_kind"] in LINE_KINDS:
            chat_lines.append((int(row["id"]), int(row["unit_id"])))
    _attach_roles(conn, hits)
    _address_the_conversation(conn, hits, chat_lines)
    return by_unit


def _attach_roles(conn: sqlite3.Connection, hits: dict[int, PassageHit]) -> None:
    from email_to_disk.index.query import PartyHit

    if not hits:
        return
    for row in conn.execute(
        """
        SELECT r.passage_id, r.role, r.value, r.name, r.address, r.person_id, r.resolution,
               r.evidence, r.disputed, r.cue, pe.display_name, pe.address AS person_address
        FROM passage_roles r LEFT JOIN people pe ON pe.id = r.person_id
        WHERE r.passage_id IN (SELECT value FROM json_each(?))
        ORDER BY r.id
        """,
        (json.dumps(list(hits)),),
    ):
        resolved = row["person_id"] is not None
        hits[int(row["passage_id"])].roles.setdefault(row["role"], []).append(
            PartyHit(
                role=row["role"],
                value=row["value"] or row["name"] or row["address"] or "",
                person=(row["display_name"] or row["person_address"] or "")
                if resolved
                else "",
                resolved=resolved,
                evidence=row["evidence"] or "",
                resolution=row["resolution"] or "",
                disputed=bool(row["disputed"]),
                cue=row["cue"] or "",
            )
        )


def _address_the_conversation(
    conn: sqlite3.Connection,
    hits: dict[int, PassageHit],
    chat_lines: list[tuple[int, int]],
) -> None:
    """A chat line that names no one is addressed to everyone else in its conversation.

    Not a forward (whom its author wrote to is not stated) and not a notice
    the export inserted (nobody wrote it): those keep no addressee.
    """
    from email_to_disk.index.query import PartyHit

    open_lines = [
        (passage_id, unit_id)
        for passage_id, unit_id in chat_lines
        if hits[passage_id].party("speaker")
        and not hits[passage_id].party("addressee")
        and not hits[passage_id].party("passed_on_by")
    ]
    if not open_lines:
        return
    members = members_of(conn, {unit_id for _, unit_id in open_lines})
    conversation = Evidence.CONVERSATION.value
    for passage_id, unit_id in open_lines:
        hit = hits[passage_id]
        speakers = hit.party("speaker")
        names = {party.value for party in speakers}
        people = {party.person for party in speakers if party.resolved}
        hit.roles["addressee"] = [
            PartyHit(
                role="addressee",
                value=member.name,
                person=member.person,
                resolved=member.resolved,
                evidence=conversation,
                resolution=member.resolution,
            )
            for member in members.get(unit_id, [])
            if member.name not in names
            and not (member.resolved and member.person in people)
        ]


def passage_json(hit: PassageHit) -> dict:
    """A passage in the record's role shape: the four roles a passage has, always present."""
    shape = {
        "file": hit.file,
        "source": hit.source,
        "ordinal": hit.ordinal,
        "start": hit.start,
        "end": hit.end,
        "snippet": hit.snippet,
        "highlights": [list(mark) for mark in hit.highlights],
        "span_kind": hit.span_kind,
        "roles": {
            role: [
                {
                    "value": party.value,
                    "person": party.person,
                    "resolved": party.resolved,
                    "evidence": party.evidence,
                    "resolution": party.resolution,
                    "disputed": party.disputed,
                    "cue": party.cue,
                }
                for party in hit.party(role)
            ]
            for role in PASSAGE_ROLES
        },
        "said_at": hit.said_at,
        "said_at_shown": hit.said_at_shown,
        "said_at_original": hit.said_at_original,
        "said_at_precision": hit.said_at_precision,
        "said_at_evidence": hit.said_at_evidence,
        "passed_on_at": hit.passed_on_at,
        "copy_of": hit.copy_of,
        "voice_link": hit.voice_link,
        "from_ocr": hit.from_ocr,
        "from_transcript": hit.from_transcript,
        "may_be_transcript": hit.may_be_transcript,
        "from_hand_corrected_text": hit.from_edited_text,
        "suspect": hit.suspect,
        "inside_a_longer_word": hit.inside_word,
    }
    if hit.inside_kind:
        shape["inside_kind"] = hit.inside_kind
    if hit.by_synonym:
        shape["synonyms"] = [
            {"of": of, "synonym": written} for of, written in hit.synonyms
        ]
    if hit.by_form:
        shape["forms"] = [
            {"form": written, "lemmas": list(lemmas), "is_lemma": is_lemma}
            for written, lemmas, is_lemma in hit.forms
        ]
    return shape


@dataclass
class PassageCounts:
    matched: int = 0
    speaker_unknown: int = 0
    #: From a transcript, holding a segment the manifest flags as possibly not speech.
    suspect: int = 0


def count_passages(
    conn: sqlite3.Connection, unit_ids: Sequence[int], where: str, params: list
) -> PassageCounts:
    """How many passages ``where`` keeps in these units, and their honesty counts."""
    if not unit_ids:
        return PassageCounts()
    row = conn.execute(
        f"""
        SELECT count(*),
               sum(NOT EXISTS (SELECT 1 FROM passage_roles r WHERE r.passage_id = p.id
                               AND r.role IN ('speaker', 'signer'))),
               sum(p.from_transcript = 1 AND p.suspect = 1)
        FROM passages p
        WHERE p.unit_id IN (SELECT value FROM json_each(?)) AND {where}
        """,
        [json.dumps(list(unit_ids)), *params],
    ).fetchone()
    return PassageCounts(*(int(value or 0) for value in row))


def count_in(
    conn: sqlite3.Connection, unit_ids: Sequence[int] | None, where: str, params: list
) -> int:
    """Passages ``where`` keeps, in these units (None: anywhere)."""
    scope = ""
    head: list = []
    if unit_ids is not None:
        if not unit_ids:
            return 0
        scope = "p.unit_id IN (SELECT value FROM json_each(?)) AND "
        head = [json.dumps(list(unit_ids))]
    return int(
        conn.execute(
            f"SELECT count(*) FROM passages p WHERE {scope}{where}", [*head, *params]
        ).fetchone()[0]
    )
