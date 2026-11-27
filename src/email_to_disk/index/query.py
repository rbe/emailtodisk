"""``query``: the four example queries, answered from the index, with no socket.

[Feature 17](../../../docs/features/17-query-and-navigation-ui.md) is written as
a UI, and its own analysis is the reason this is a command instead: three of the
four example queries are structured joins and only one clause anywhere needs
text matching, so "a search box over the corpus" gets the architecture backwards.
A terminal command answers all four today and opens nothing - no bind address,
no fail-closed gate to get wrong, no first network-facing surface. A UI over the
same tables stays possible and is no longer the cheapest way to ask a question.

**Every person query prints its own blind spot.** Feature 17's warning is that a
person query returning 6 of 11 documents *without saying so* is worse than none,
so any query that goes through the person model reports how many name mentions
in the corpus could not be resolved. The answer is incomplete either way; the
difference is whether the reader knows.

**Unverified records are shown, marked, not hidden — except on an absence
query.** A search reports what is present, and silently dropping records the
model produced would make the corpus look emptier than it is - the exact failure
[bug 39](../../../docs/bugs/analysis.md) was. `--verified-only` is one flag away.
`--unanswered` is the opposite kind of claim: it reports what is *missing*,
where an unconfirmed quote can invent a silence, so it defaults to verified
records only ([feature 19](../../../docs/features/19-absence-queries.md)).
`--grade` lowers that floor; `--as-of` marks the ones already past their date.

**An obligation is closed by an answer, never by a guess, and a refusal is not
an answer** (review Phase 2, decided 9 and 16 November). A reply edge or a
candidate `relate` confirmed closes it; an unadjudicated candidate does not, and
the obligation is listed *possibly answered* with the candidate beside it. The
owner's note closes it only when it states its outcome, and then outranks any
relation; a note that states none is shown beside the obligation, *outcome not
stated*. An obligation closed with ``refused`` is neither listed nor counted as
answered: it is reported under Refused, with what refused it. A payment that
reports itself paid is closed by itself, fulfilled (bug 119); an open payment
says "you owe" or "owed to you" where the owner's side is known. Every count
about them is of obligations inside the query's own filters (RQ8).

**Each absence question is asked alone.** `--unanswered`, `--says-attached` and
`--unresolved-people` are computed against three different denominators, and one
list of units printed under two sets of notes is a report nobody can read. Two of
them together is refused with a sentence saying why.

**Who said it is asked of records, not units.** `--person`, `--from` and `--to`
select whole units, so `--person Anna --kind commitment` lists the owner's own
commitment on a message to Anna (review RQ1). `--said-by`, `--said-to` and
`--about` read each record's own roles instead
([feature 40](../../../docs/features/40-who-said-it-and-when.md)), and each
prints, per role, how many records in scope name nobody it could match. A
quoted copy of a record whose original is in the archive is hidden unless asked
for, and counted: the same sentence filed under every reply that quotes it
would otherwise be counted once per reply.

**A date filter compares the date that files a record** (`index/dates.py`):
a date that is not ISO, or that its own quote contradicts, is undated and
shown as written. A unit holding no dated record is compared by its send
date instead, and says so (bug 133).
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace

from email_to_disk.analysis.schema import (
    VerificationGrade,
    exclusive_after,
    grade_for,
    parse_date,
)
from email_to_disk.archive import time_frame
from email_to_disk.archive.display import shown_path
from email_to_disk.index.conversation_members import LINE_KINDS, member_units
from email_to_disk.index.dates import UNCHECKED, date_problem, date_problem_text
from email_to_disk.index.passage_hits import (
    PassageHit,
    count_in,
    count_passages,
    passage_json,
    shown_passages,
)
from email_to_disk.index.people import normalise
from email_to_disk.index.said_bounds import said_at_bounds
from email_to_disk.index import form_hits, synonym_hits, trigram
from email_to_disk.index.text_match import TextMatch, ranked, text_match
from email_to_disk.index.text_query import marked, parse
from email_to_disk.index.relations import (
    CLOSING_DERIVATIONS,
    DERIVATION_HEURISTIC,
    DERIVATION_MODEL,
    DERIVATION_PAID,
    DERIVATION_REJECTED,
    DERIVATION_REPLY,
    OBLIGATION_KINDS,
    OUTCOME_FULFILLED,
    OUTCOME_REFUSED,
    closed_by_itself_sql,
    closed_by_note_sql,
    closed_by_relation_sql,
    closes_itself,
)
from email_to_disk.index.schema import TRANSCRIBED_MIXED, index_zone, show_hidden
from email_to_disk.index.stated import OWNER_SIDE_WORDS


@dataclass(frozen=True)
class QuerySpec:
    """One question. Every field is a filter; empty means "do not filter"."""

    person: tuple[str, ...] = ()
    sender: tuple[str, ...] = ()
    recipient: tuple[str, ...] = ()
    #: Records, not units: whom a record's own roles name (`record_roles`).
    #: ``said_by`` reads the speaker and the signer.
    said_by: tuple[str, ...] = ()
    said_to: tuple[str, ...] = ()
    about: tuple[str, ...] = ()
    text: str = ""
    kinds: tuple[str, ...] = ()
    since: str = ""
    until: str = ""
    #: When a record was said (`statements.said_at`), not the date it is about.
    said_since: str = ""
    said_until: str = ""
    source_kinds: tuple[str, ...] = ()
    registers: tuple[str, ...] = ()
    #: Records whose date check (bug 107) is one of these: confirmed |
    #: contradicted | absent | unchecked.
    date_checks: tuple[str, ...] = ()
    verified_only: bool = False
    #: Also list records read from quoted history whose original is in the
    #: archive (decision 2). Like ``verified_only``, it is not a question alone.
    with_quoted_copies: bool = False
    unanswered: bool = False
    says_attached: bool = False
    unresolved_people: bool = False
    # Weakest grade an unanswered finding may rest on. Empty means verified —
    # the feature 19 default. Ignored unless `unanswered` is set.
    grade: str = ""
    as_of: str = ""
    near_miss_threshold: float = 0.8
    limit: int = 25
    #: Skip this many matched units before filling ``limit``. Paging, not a
    #: filter: ``matched_units`` is still the full count. Empty means 0.
    offset: int = 0
    #: Also the records a human correction hid (feature 41). Like
    #: ``verified_only``, it widens or narrows a question and is not one alone.
    include_hidden: bool = False
    #: How many matching passages to show under each unit, and whether units
    #: are ordered by their best passage. Invocation settings like ``limit``:
    #: never saved with the question (feature 42 §5).
    passages: int = 3
    by_relevance: bool = False
    #: Feature 43: the word list's path (``search.word_list``, set by the command
    #: from settings, never by a saved question or a request) and whether to list
    #: the passages that hold the word inside a longer one by letters only.
    word_list: str = ""
    letters_only: bool = False
    #: Feature 43, module 4: also search the typed words' synonyms, read from the same list.
    #: Per run, like ``letters_only``: never saved with a question.
    synonyms: bool = False
    #: Feature 43, module 5: the word forms file's path (``search.word_forms``, set by the command
    #: from settings, never by a saved question or a request) and whether to also search the
    #: other forms of the typed words. Per run: never saved with a question.
    word_forms: str = ""
    forms: bool = False

    @property
    def uses_mentions(self) -> bool:
        """Whether a filter goes through name mentions: the unit-level person filters."""
        return bool(self.person or self.sender or self.recipient)

    @property
    def uses_roles(self) -> bool:
        """Whether a filter reads records' own roles: who said it, to whom, about whom."""
        return bool(self.said_by or self.said_to or self.about)

    @property
    def uses_people(self) -> bool:
        return self.uses_mentions or self.uses_roles

    @property
    def uses_said_at(self) -> bool:
        return bool(self.said_since or self.said_until)

    @property
    def uses_dates(self) -> bool:
        return bool(self.since or self.until)

    @property
    def reaches_recordless_units(self) -> bool:
        """Whether a unit with no records can still answer (bug 133).

        Only the date filters (by the unit's send date) and ``verified_only``
        (which narrows records, not the units a filter found) can be met by a
        unit holding no records. Any other record filter asks something only
        a record can answer.
        """
        return bool(self.uses_dates or self.verified_only) and not (
            self.kinds
            or self.unanswered
            or self.uses_roles
            or self.uses_said_at
            or self.date_checks
        )

    @property
    def is_empty(self) -> bool:
        return not (
            self.person
            or self.sender
            or self.recipient
            or self.said_by
            or self.said_to
            or self.about
            or self.text
            or self.kinds
            or self.since
            or self.until
            or self.said_since
            or self.said_until
            or self.source_kinds
            or self.registers
            or self.date_checks
            or self.unanswered
            or self.says_attached
            or self.unresolved_people
        )


#: The `record_roles.role` values each record filter reads. A signer of an
#: "i.A." letter writes for the organisation that is its author, and still said it.
ROLE_FILTERS: dict[str, tuple[str, ...]] = {
    "said_by": ("speaker", "signer"),
    "said_to": ("addressee",),
    "about": ("about",),
}

#: Every role a hit carries, in the order a reader is shown them. A role the
#: index gains later is kept in the JSON under its own name.
HIT_ROLES: tuple[str, ...] = ("speaker", "signer", "addressee", "passed_on_by", "about")

#: The locations at which nothing could be read for a record, each a reason
#: an unknown speaker is unknown (`analysis.attribution`).
_UNLOCATED = ("ambiguous", "unlocated", "no-source")


@dataclass
class PartyHit:
    """One party to a record, in one role, as the index stated and resolved it."""

    role: str
    #: As the source stated it: ``Name <address>``, or either half.
    value: str
    #: The resolved person's display name; empty when the row resolved to no one.
    person: str = ""
    resolved: bool = False
    #: How the party was known (headers ... unknown).
    evidence: str = ""
    #: The `mentions.resolution` vocabulary: address, name, ... ambiguous, unknown.
    resolution: str = ""
    disputed: bool = False
    #: The text that said so, checkable like a quote.
    cue: str = ""


@dataclass
class RecordRef:
    """Another record, named the way a reader can find it: ``<unit path>#<ordinal>``.

    Used for a candidate beside an open obligation and for the record that
    closed one. ``detail`` is the relation's own: what tier 2 saw ("shared
    person, 12d later"), the reply depth, or the reason `relate` gave.
    """

    path: str
    ordinal: int
    kind: str
    subtype: str
    description: str
    date: str
    detail: str = ""

    @property
    def record(self) -> str:
        return f"{self.path}#{self.ordinal}"

    @property
    def label(self) -> str:
        return self.subtype if self.kind == "other" and self.subtype else self.kind


@dataclass
class NoteHit:
    """An off-channel note on a record (`annotations.json`), as the owner wrote it."""

    note: str
    on: str = ""
    medium: str = ""
    #: responded | fulfilled | refused; '' when the note does not say how it
    #: ended, and then it closes nothing (RW5, decided 16 November).
    outcome: str = ""
    created_at: str = ""


@dataclass
class ClosedBy:
    """What closed an obligation, and how it ended.

    ``source`` is ``note`` (the owner's, which outranks any relation),
    ``itself`` (a payment that reports itself paid, derivation
    ``reported-paid``, bug 119) or ``record`` (a relation whose derivation
    closes: a reply edge or a candidate `relate` confirmed). ``outcome`` is ''
    only on a relation an older index wrote without one.
    """

    source: str
    outcome: str
    note: NoteHit | None = None
    record: RecordRef | None = None
    derivation: str = ""


@dataclass
class EventHit:
    #: As the model wrote it; `date_filed` is what compares and groups it.
    date: str
    kind: str
    subtype: str
    description: str
    amount: float | None
    currency: str
    verified: bool
    source_file: str
    grade: str = ""
    uncertain_because: str = ""
    overdue: bool = False
    #: Position in analysis.json: ``<unit path>#<ordinal>`` names the record.
    ordinal: int = 0
    quote: str = ""
    #: Who said it, to whom, about whom, by `record_roles.role`. Empty when the
    #: index holds no roles for this record: an old index, an unanalysed unit.
    roles: dict[str, list[PartyHit]] = field(default_factory=dict)
    #: When it was said: the declared zone's wall clock as the index stores it,
    #: and as a reader is shown it, to the precision the source stated.
    said_at: str = ""
    said_at_shown: str = ""
    said_at_original: str = ""
    said_at_precision: str = ""
    said_at_evidence: str = ""
    passed_on_at: str = ""
    #: How the record's quote was found in its file (`statements.location`);
    #: empty when the index has no statement for it.
    location: str = ""
    span_kind: str = ""
    #: The unit holding the original of a record read from quoted history.
    quoted_from: str = ""
    #: A copy of a record whose original is in the archive (decision 2), and
    #: that original as ``<unit path>#<ordinal>``.
    quoted_copy: bool = False
    copy_of: str = ""
    #: Feature 41: '' | amended | added | hidden, the values a correction
    #: replaced, and whether the quote is in a sidecar corrected by hand.
    review: str = ""
    review_was: dict = field(default_factory=dict)
    from_edited_text: bool = False
    #: The file its quote is in is a machine transcript of audio (`documents.transcribed`).
    from_transcript: bool = False
    #: ... or a ZIP's sidecar that mixes machine-heard members with written text.
    may_be_transcript: bool = False
    #: `index/dates.py`: the date that files it ('' = undated), the stored
    #: date check, and why a date it has files it as undated.
    date_filed: str = ""
    date_check: str = ""
    date_problem: str = ""
    #: `--unanswered` only. An open obligation's unadjudicated candidates (it
    #: is *possibly answered*) and its notes that state no outcome; a refused
    #: one's closure.
    candidates: list[RecordRef] = field(default_factory=list)
    notes: list[NoteHit] = field(default_factory=list)
    closed_by: ClosedBy | None = None
    #: On a payment whose direction is stated: ``payer`` when the archive
    #: owner pays, ``payee`` when the owner is paid, '' when neither is known.
    owner_side: str = ""

    def party(self, role: str) -> list[PartyHit]:
        return self.roles.get(role, [])

    @property
    def possibly_answered(self) -> bool:
        return bool(self.candidates)


@dataclass
class ParticipantHit:
    name: str
    address: str
    role: str


@dataclass
class UnitHit:
    path: str
    #: The declared zone's wall clock (``units.date``): its day is the filing day.
    date: str
    subject: str
    source_kind: str
    gist: str = ""
    conversation: str = ""
    #: The stamp as the unit recorded it, and how a reader is shown it: the
    #: declared zone's clock with the sender's own where it differs.
    date_original: str = ""
    date_shown: str = ""
    #: The sender's own clock, only where it differs (``2024-03-13 23:30 +00:00``).
    sent_as: str = ""
    events: list[EventHit] = field(default_factory=list)
    #: The span that claims a file came with this message. Set by
    #: `--says-attached`, which is a unit-level finding: no event asserts it.
    attachment_claim: str = ""
    participants: list[ParticipantHit] = field(default_factory=list)
    thread_mates: list[str] = field(default_factory=list)
    #: A date filter found it by its send date: no record in it is dated (bug 133).
    matched_by_send_date: bool = False
    #: It holds no record at all: a text hit, a knowledge unit, an unanalysed one.
    no_records: bool = False
    #: With ``--text``: up to ``--passages N`` of its passages that matched, in file order.
    passages: list[PassageHit] = field(default_factory=list)
    #: With a word list (feature 43): the words, as written, that are the only reason this
    #: unit matched, because it holds the typed word only inside them and the list does not
    #: explain them. Empty for any other unit and where no list sorted.
    found_only_by_letters: list[str] = field(default_factory=list)
    #: With ``--synonyms``: the ``(typed word, synonym)`` pairs that are the only reason this
    #: unit matched. Empty for any other unit.
    found_only_by_synonym: list[tuple[str, str]] = field(default_factory=list)
    #: With ``--forms``: the ``(form, lemmas, is a lemma)`` that are the only reason this unit matched.
    found_only_by_form: list[tuple[str, tuple[str, ...], bool]] = field(
        default_factory=list
    )


@dataclass
class Coverage:
    """How much of the corpus a person query cannot reach, and why."""

    mentions: int = 0
    resolved: int = 0
    ambiguous: int = 0
    shared: int = 0
    unresolved: int = 0


@dataclass
class AttachmentAudit:
    """The denominator behind `--says-attached`, so the finding can be weighed.

    `unknown` is the number of units that recorded no attachments list at all.
    They are not findings and not counted as clean: the question cannot be put
    to them.
    """

    recorded: int = 0
    claiming: int = 0
    findings: int = 0
    unknown: int = 0


@dataclass
class RoleCoverage:
    """How many records in scope a role filter cannot match to a person, and why.

    In scope means what the query's other filters select. A record counts as
    resolved when any of its parties in the role is a person; otherwise it
    falls in exactly one reason, the first of ambiguous, unresolved and shared
    that one of its parties has, or ``unknown`` when nothing names anyone in
    the role at all.
    """

    records: int = 0
    resolved: int = 0
    unknown: int = 0
    unresolved: int = 0
    ambiguous: int = 0
    shared: int = 0

    @property
    def unreachable(self) -> int:
        return self.records - self.resolved


@dataclass
class RefusedHit:
    """An obligation closed by a refusal: reported apart, never as answered."""

    path: str
    #: The unit's date (``units.date``), as a listed unit shows it.
    date: str
    source_kind: str
    hit: EventHit


@dataclass
class QueryResult:
    units: list[UnitHit] = field(default_factory=list)
    matched_units: int = 0
    shown_units: int = 0
    matched_events: int = 0
    coverage: Coverage = field(default_factory=Coverage)
    notes: list[str] = field(default_factory=list)
    uncertain: int = 0
    overdue: int = 0
    off_channel: int = 0
    attachments: AttachmentAudit = field(default_factory=AttachmentAudit)
    #: Per record filter used (said_by, said_to, about), in that order.
    role_coverage: dict[str, RoleCoverage] = field(default_factory=dict)
    #: Records in scope with no known `said_at`, when a said-at filter is used.
    said_at_unknown: int = 0
    #: Records this query matched but did not list, as quoted copies.
    quoted_copies_hidden: int = 0
    #: Records in the matched units a human correction hid, left out because
    #: ``include_hidden`` was not asked for (feature 41).
    hidden_left_out: int = 0
    #: Matched units a date filter found by their send date (bug 133).
    matched_by_send_date: int = 0
    #: `--unanswered`, each counted in obligations inside the query's scope.
    #: ``answered``: closed by a relation that answered (responded or
    #: fulfilled); ``off_channel``, above: by a note that did. ``refused``: closed
    #: by a refusal, listed apart. ``possibly_answered``, ``outcome_not_stated``
    #: and ``rejected_open``: open, and carrying a candidate, a note that states
    #: no outcome, or a candidate `relate` rejected.
    answered: int = 0
    #: Payments that report themselves paid: closed, fulfilled, by no answer (bug 119).
    closed_by_itself: int = 0
    refused: list[RefusedHit] = field(default_factory=list)
    possibly_answered: int = 0
    outcome_not_stated: int = 0
    rejected_open: int = 0
    #: ``--text``: passages that matched in the matched units, the quoted
    #: copies among them left out, those naming no speaker, and those from a
    #: transcript holding a segment flagged as possibly not speech.
    matched_passages: int = 0
    #: Further passages the trigram pass found ("inside a longer word"): not in `matched_passages`.
    matched_passages_inside: int = 0
    #: Feature 43, with a usable word list: `matched_passages_inside` split in two that
    #: add up to it. Compounds the list explains; the rest, by letters only.
    matched_passages_as_part: int = 0
    matched_passages_by_letters_only: int = 0
    #: The words behind the letters-only count, each in the spelling of a passage that
    #: holds it with the passages that do, most first; and how many more there are.
    letters_only_words: list[tuple[str, int]] = field(default_factory=list)
    letters_only_more_words: int = 0
    #: True when the words were counted up to a cap: "more words" is then a floor.
    letters_only_more_capped: bool = False
    #: The list that sorted them (path as set, digest, word count); None where none did.
    word_list: dict | None = None
    #: The two clauses over ``passages p`` the listing reads; None where no list sorted.
    inside_split: "_InsideSplit | None" = field(default=None, repr=False)
    #: ``--synonyms`` (feature 43, module 4): the passages found by a synonym of a typed word,
    #: in a list of their own, not in any count above; and how many more holding a synonym an
    #: earlier list already shows.
    matched_passages_by_synonym: int = 0
    matched_passages_synonym_listed_above: int = 0
    synonym_rows: synonym_hits.Rows | None = field(default=None, repr=False)
    synonym_counts: synonym_hits.Counts | None = field(default=None, repr=False)
    #: ``--forms`` (feature 43, module 5): the same, for the other forms of a typed word.
    matched_passages_by_form: int = 0
    #: With both flags: the passages in the synonym list and the forms list alike (each list counts
    #: them, the totals do not add them twice to the honesty counts).
    matched_passages_in_synonym_and_form_lists: int = 0
    matched_passages_form_listed_above: int = 0
    form_rows: synonym_hits.Rows | None = field(default=None, repr=False)
    form_counts: synonym_hits.Counts | None = field(default=None, repr=False)
    passage_copies_hidden: int = 0
    passages_speaker_unknown: int = 0
    passages_suspect: int = 0
    #: ``--text`` with ``--said-since``/``--said-until``: passages that hold the
    #: text and satisfy every other filter, dropped for having no `said_at`.
    passages_said_at_unknown: int = 0


def _people_for(conn: sqlite3.Connection, value: str) -> list[int]:
    rows = conn.execute(
        "SELECT DISTINCT person_id FROM aliases WHERE normalised = ?",
        (normalise(value),),
    ).fetchall()
    return [int(r[0]) for r in rows]


def _topic_kind_for(conn: sqlite3.Connection, value: str) -> str:
    """Collective kind from people.json beside this index, or empty."""
    import json
    from pathlib import Path

    from email_to_disk.index.people import MANUAL_PEOPLE_FILENAME
    from email_to_disk.index.people_edit import topic_kind

    row = conn.execute("PRAGMA database_list").fetchone()
    file = str(row[2] if row else "")
    if not file:
        return ""
    path = Path(file).resolve().parent / MANUAL_PEOPLE_FILENAME
    if not path.is_file():
        return ""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ""
    if not isinstance(data, dict):
        return ""
    return topic_kind(data, value)


def _units_for_person(
    conn: sqlite3.Connection, value: str, notes: list[str]
) -> set[int]:
    """Units where this person is mentioned, resolved if possible, literally if not."""
    from email_to_disk.index.people_edit import TOPIC_LABELS

    topic = _topic_kind_for(conn, value)
    row = conn.execute(
        "SELECT value, owners, domain FROM shared_names WHERE normalised = ?",
        (normalise(value),),
    ).fetchone()
    if row is not None and not topic:
        where = f" all on {row[2]}" if row[2] else ""
        notes.append(
            f"'{value}' is a display name on {row[1]} different addresses{where}. "
            "Units below mention that string; people on those messages are listed "
            "as participants."
        )

    units: set[int] = set()
    people = _people_for(conn, value)
    if people:
        placeholders = ",".join("?" * len(people))
        rows = conn.execute(
            f"SELECT DISTINCT unit_id FROM mentions WHERE person_id IN ({placeholders})",
            people,
        ).fetchall()
        units.update(int(r[0]) for r in rows)
        if not topic and len(people) > 1:
            notes.append(
                f"'{value}' names {len(people)} people in this archive; "
                "all of them are included. Use an address to pick one."
            )
        if not topic:
            return units

    # A collective, or a string that is not a known alias. Mentions of that
    # spelling still name the units; people on those messages are participants.
    rows = conn.execute(
        "SELECT DISTINCT unit_id FROM mentions WHERE normalised = ?",
        (normalise(value),),
    ).fetchall()
    units.update(int(r[0]) for r in rows)
    if topic:
        label = TOPIC_LABELS.get(topic, topic)
        notes.append(
            f"'{value}' is a {label} in people.json, not a person. "
            f"Matched {len(units)} unit(s) that mention it; people on those "
            "messages are listed as participants."
        )
    elif not people and rows:
        notes.append(
            f"'{value}' is not a resolved person; matched {len(rows)} unit(s) "
            "on the literal string only. `people.json` can merge it."
        )
    return units


def _units_for_role(conn: sqlite3.Connection, value: str, role: str) -> set[int]:
    """Units where someone in this role matches, by address, by name, or by person."""
    key = normalise(value)
    rows = conn.execute(
        """
        SELECT DISTINCT p.unit_id
        FROM participants p
        LEFT JOIN mentions m ON m.participant_id = p.id
        LEFT JOIN aliases a ON a.person_id = m.person_id
        WHERE p.role = ?
          AND (lower(p.address) = ? OR lower(p.name) = ? OR a.normalised = ?)
        """,
        (role, key, key, key),
    ).fetchall()
    return {int(r[0]) for r in rows}


#: What a reader is told a record filter reads, in its notes and denominators.
_ROLE_NOUNS = {
    "said_by": "speaker or signer",
    "said_to": "addressee",
    "about": "someone they are about",
}

#: A quoted copy of a record whose original is in the archive (decision 2).
_IS_A_COPY = (
    "EXISTS (SELECT 1 FROM statements s WHERE s.record_kind = 'event' "
    "AND s.record_id = events.id AND s.duplicate_of IS NOT NULL)"
)


@dataclass(frozen=True)
class _RoleFilter:
    """One ``--said-by``/``--said-to``/``--about`` value, resolved to what a role row must hold."""

    flag: str
    people: tuple[int, ...]
    #: The value normalised, matched against a row the person model left unresolved.
    key: str

    def _matches(self) -> tuple[str, list]:
        """Whether a role row ``r`` names this value; '' when nothing could."""
        matches: list[str] = []
        params: list = []
        if self.people:
            matches.append(f"r.person_id IN ({','.join('?' * len(self.people))})")
            params.extend(self.people)
        if self.key:
            # Only an unresolved row is matched by the string itself: a resolved
            # row is its person, whatever it was called on this record.
            matches.append(
                "(r.person_id IS NULL AND (r.normalised = ? OR lower(trim(r.address)) = ?))"
            )
            params.extend([self.key, self.key])
        return " OR ".join(matches), params

    def clause(
        self, target: str = "event", members: Sequence[int] = ()
    ) -> tuple[str, list]:
        """The filter on a record (``events``) or, with ``target='passage'``, on a passage ``p``.

        A passage carries no ``about``, so ``--about`` matches none. ``members``
        is, for ``--said-to`` on passages, the chat units whose conversation has
        this person as a member: a chat line that names no addressee is said
        to everyone else there (feature 42 §4, remedy 1), never to its speaker.
        """
        roles = ROLE_FILTERS[self.flag]
        names, name_params = self._matches()
        if not names or (target == "passage" and self.flag == "about"):
            return "0", []
        if target == "passage":
            row = "passage_roles r WHERE r.passage_id = p.id"
        else:
            row = "record_roles r WHERE r.record_kind = 'event' AND r.record_id = events.id"
        sql = f"EXISTS (SELECT 1 FROM {row} AND r.role IN ({','.join('?' * len(roles))}) AND ({names}))"
        params: list = [*roles, *name_params]
        if target == "passage" and self.flag == "said_to" and members:
            sql = (
                f"({sql} OR (p.span_kind IN ({','.join('?' * len(LINE_KINDS))}) "
                "AND p.unit_id IN (SELECT value FROM json_each(?)) "
                "AND EXISTS (SELECT 1 FROM passage_roles r WHERE r.passage_id = p.id AND r.role = 'speaker') "
                "AND NOT EXISTS (SELECT 1 FROM passage_roles r WHERE r.passage_id = p.id "
                "AND r.role IN ('addressee', 'passed_on_by')) "
                "AND NOT EXISTS (SELECT 1 FROM passage_roles r WHERE r.passage_id = p.id "
                f"AND r.role = 'speaker' AND ({names}))))"
            )
            params.extend([*LINE_KINDS, json.dumps(list(members)), *name_params])
        return sql, params


def _role_filter_for(
    conn: sqlite3.Connection, spec: QuerySpec, flag: str, value: str, notes: list[str]
) -> _RoleFilter:
    """The rows this value matches in ``flag``'s roles, with a note when that is not one person."""
    from email_to_disk.index.people_edit import TOPIC_LABELS

    people = tuple(_people_for(conn, value))
    found = _RoleFilter(flag=flag, people=people, key=normalise(value))
    if len(people) > 1:
        notes.append(
            f"'{value}' names {len(people)} people in this archive; "
            "all of them are included. Use an address to pick one."
        )
    if people:
        return found

    where, params = found.clause()
    if not spec.with_quoted_copies:
        where += f" AND NOT {_IS_A_COPY}"
    matched = conn.execute(
        f"SELECT count(*) FROM events WHERE {where}", params
    ).fetchone()[0]
    # With --text a passage is a match too (feature 42 §5), counted beside the records.
    in_passages = _literal_passages(conn, spec, found)
    counted = f"{matched} record(s)"
    if in_passages is not None:
        counted += f" and {in_passages} passage(s)"
    noun = _ROLE_NOUNS[flag]
    topic = _topic_kind_for(conn, value)
    shared = conn.execute(
        "SELECT owners, domain FROM shared_names WHERE normalised = ?", (found.key,)
    ).fetchone()
    if topic:
        notes.append(
            f"'{value}' is a {TOPIC_LABELS.get(topic, topic)} in people.json, not a person. "
            f"Matched {counted} naming it as {noun} on the literal string."
        )
    elif shared is not None:
        where_on = f" all on {shared[1]}" if shared[1] else ""
        notes.append(
            f"'{value}' is a display name on {shared[0]} different addresses{where_on}, "
            f"so it names no one person. Matched {counted} naming it as {noun} "
            "on the literal string."
        )
    elif matched or in_passages:
        notes.append(
            f"'{value}' is not a resolved person; matched {counted} "
            "on the literal string only. `people.json` can merge it."
        )
    return found


def _literal_passages(
    conn: sqlite3.Connection, spec: QuerySpec, found: _RoleFilter
) -> int | None:
    """With ``--text``, the passages whose own role rows name this string; None without.

    Only the stated rows: a chat line's conversation members are not rows, so
    `--said-to` may reach more lines than this counts.
    """
    if not spec.text or _records_alone(spec):
        # Beside a record-only filter passages are not searched (`_records_alone`).
        return None
    where, params = found.clause("passage")
    if where == "0":
        return 0
    if not spec.with_quoted_copies:
        where += " AND p.copy_of_unit IS NULL"
    try:
        return int(
            conn.execute(
                f"SELECT count(*) FROM passages p WHERE {where}", params
            ).fetchone()[0]
        )
    except sqlite3.OperationalError:
        return None


def _role_filters(
    conn: sqlite3.Connection, spec: QuerySpec, notes: list[str]
) -> dict[str, tuple[_RoleFilter, ...]]:
    return {
        flag: tuple(
            _role_filter_for(conn, spec, flag, value, notes)
            for value in getattr(spec, flag)
        )
        for flag in ROLE_FILTERS
    }


def _said_at_clause(spec: QuerySpec, target: str = "event") -> tuple[str, list]:
    """``--said-since``/``--said-until`` on the declared zone's wall clock, by `said_bounds`' rule.

    A time matches a bound when any instant of the period its precision states
    could (a minute-precise line is not dropped by a bound with seconds). A record with no statement row, or one whose time nothing stated, has no
    `said_at` and so matches neither bound - counted in `search`, not guessed.
    With ``target='passage'`` the bounds apply to the passage ``p``'s own
    `said_at`, the same shape `statements` keeps.
    """
    alias = "p" if target == "passage" else "s"
    bounds, params = said_at_bounds(
        f"{alias}.said_at",
        f"{alias}.said_at_precision",
        spec.said_since,
        spec.said_until,
    )
    if not bounds:
        return "", []
    if target == "passage":
        return bounds, params
    return (
        "EXISTS (SELECT 1 FROM statements s WHERE s.record_kind = 'event' "
        f"AND s.record_id = events.id AND {bounds})",
        params,
    )


def _note_unstated(
    conn: sqlite3.Connection, result: QueryResult, statements: bool
) -> None:
    """Say so when no record in this index can say who said it, or when.

    Every record a finished build indexes has a statement row, so an index
    with records and neither table filled was built before they existed: a
    role or said-at filter there matches nothing because nothing was asked,
    which is a rebuild away from an answer, not an answer.
    """
    stated = (
        statements
        and conn.execute(
            "SELECT EXISTS (SELECT 1 FROM statements) OR EXISTS (SELECT 1 FROM record_roles)"
        ).fetchone()[0]
    )
    if stated:
        return
    if conn.execute("SELECT EXISTS (SELECT 1 FROM events)").fetchone()[0]:
        result.notes.append(
            "No record in this index says who said it, to whom or when: it was built "
            "before records had roles. Rebuild it with `corpus index`."
        )


def _has_record_roles(conn: sqlite3.Connection) -> bool:
    """Whether this index has feature 40's two tables. One built by `index` always has."""
    names = {
        str(row[0])
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' "
            "AND name IN ('statements', 'record_roles')"
        )
    }
    return names == {"statements", "record_roles"}


#: The record-only filters: a passage hit does not satisfy them alone (feature 42 §5).
_RECORD_ONLY_FLAGS = (
    ("kinds", "--kind"),
    ("since", "--since"),
    ("until", "--until"),
    ("date_checks", "--date-check"),
    ("verified_only", "--verified-only"),
    ("unanswered", "--unanswered"),
)


def _asks_rows(spec: QuerySpec) -> bool:
    """Whether ``--text`` must be said by, to, or when the filters name, row by row (decision 3a)."""
    return bool(spec.text) and (spec.uses_roles or spec.uses_said_at)


def _record_only_flags(spec: QuerySpec) -> list[str]:
    return [flag for name, flag in _RECORD_ONLY_FLAGS if getattr(spec, name)]


def _records_alone(spec: QuerySpec) -> bool:
    """Whether only a record can answer ``--text`` here: row filters and a record-only filter together.

    One record must then hold the text and satisfy every filter itself: who
    said it, when, its kind, its dates, its verification. A passage has none
    of the last three, so it selects nothing, and adding ``--text`` never
    finds a unit the same query without it would not.
    """
    return _asks_rows(spec) and bool(_record_only_flags(spec))


def _without_row_filters(spec: QuerySpec) -> QuerySpec:
    """``spec`` with who said it and when left to the text rows, so no unit is asked twice."""
    return replace(spec, said_by=(), said_to=(), about=(), said_since="", said_until="")


def _only_row_filters(spec: QuerySpec) -> QuerySpec:
    return QuerySpec(
        said_by=spec.said_by,
        said_to=spec.said_to,
        about=spec.about,
        said_since=spec.said_since,
        said_until=spec.said_until,
        with_quoted_copies=spec.with_quoted_copies,
    )


@dataclass(frozen=True)
class _TextRows:
    """What ``--text`` selected, row by row, and the clauses that select it again.

    ``records`` is a clause over ``events``: the description or quote holds the
    words (and, when asked, the record's own roles and said-at satisfy the
    filters). ``passages`` and ``copies`` are clauses over ``passages p``: the
    visible matching passages that satisfy the same filters, and the quoted
    copies among the matches that were left out.
    """

    match: TextMatch
    units: frozenset[int]
    records: tuple[str, list]
    #: The records ``records`` selects, by event id: read once, not per unit.
    record_ids: frozenset[int]
    passages: tuple[str, list]
    copies: tuple[str, list] | None
    #: A clause over ``events``: the description or quote holds the words, no
    #: other filter. The denominators add the filters they count beside it.
    holds_text: tuple[str, list] = ("0", [])
    #: Over ``passages p``: the visible passages holding the words that every
    #: filter but ``--said-since``/``--said-until`` keeps, and that have no
    #: `said_at` to compare; None when no said-at filter applies to passages.
    said_at_unknown: tuple[str, list] | None = None
    #: Over ``passages p``: the visible passages the trigram pass finds that the
    #: word pass did not ("inside a longer word"), under the same filters;
    #: None where there is no second pass.
    inside: tuple[str, list] | None = None
    #: The units a record or a unit field (subject, gist) selected, whatever the passages hold.
    not_by_passage: frozenset[int] = frozenset()
    #: ``--synonyms``: the synonym list's rows (None without the flag, or where it could not apply),
    #: and the units that matched by it alone.
    synonyms: "synonym_hits.Rows | None" = None
    synonym_only_units: frozenset[int] = frozenset()
    #: ``--forms``: the other-forms list's rows, and the units that matched by it alone.
    forms: "synonym_hits.Rows | None" = None
    form_only_units: frozenset[int] = frozenset()


def _form_rows(
    conn: sqlite3.Connection,
    spec: QuerySpec,
    match: TextMatch,
    records_alone: bool,
    scope: tuple[list[str], list],
    second: tuple[str, list] | None,
    notes: list[str],
) -> "synonym_hits.Rows | None":
    """The other-forms list for ``--forms``, or None with a note saying why there is none."""
    from email_to_disk.index import word_forms

    if records_alone:
        notes.append(
            "--forms: passages were not searched here, so no other form was added."
        )
        return None
    if not match.fts:
        notes.append(
            "--forms needs FTS5, which this SQLite lacks, so no other form was added."
        )
        return None
    if match.query.empty:
        return None
    loaded = word_forms.load(spec.word_forms)
    shown = shown_path(loaded.path, _archive_root(conn)) if loaded.path else ""
    return form_hits.search(conn, match.query, loaded, shown, scope, second, notes)


def _synonym_rows(
    conn: sqlite3.Connection,
    spec: QuerySpec,
    match: TextMatch,
    records_alone: bool,
    scope: tuple[list[str], list],
    second: tuple[str, list] | None,
    notes: list[str],
) -> "synonym_hits.Rows | None":
    """The synonym list for ``--synonyms``, or None with a note saying why there is none."""
    from email_to_disk.index import word_list

    if records_alone:
        notes.append(
            "--synonyms: passages were not searched here, so no synonym was added."
        )
        return None
    if not match.fts:
        notes.append(
            "--synonyms needs FTS5, which this SQLite lacks, so no synonym was added."
        )
        return None
    if match.query.empty:
        return None
    loaded = word_list.load(spec.word_list)
    shown = shown_path(loaded.path, _archive_root(conn)) if loaded.path else ""
    return synonym_hits.search(conn, match.query, loaded, shown, scope, second, notes)


def _passage_filters(
    conn: sqlite3.Connection,
    spec: QuerySpec,
    roles: Mapping[str, Sequence[_RoleFilter]],
    *,
    said_at: bool = True,
) -> tuple[list[str], list]:
    """The role and said-at clauses on a passage: one per value, as on records."""
    clauses: list[str] = []
    params: list = []
    for flag in ROLE_FILTERS:
        values = getattr(spec, flag)
        if not values:
            continue
        resolved = tuple(roles.get(flag, ()))
        if len(resolved) != len(values):
            clauses.append("0")
            continue
        for role in resolved:
            members = (
                member_units(conn, role.people, role.key) if flag == "said_to" else ()
            )
            sql, role_params = role.clause("passage", members)
            clauses.append(sql)
            params.extend(role_params)
    said_sql, said_params = _said_at_clause(spec, "passage") if said_at else ("", [])
    if said_sql:
        clauses.append(said_sql)
        params.extend(said_params)
    return clauses, params


def _text_rows(
    conn: sqlite3.Connection,
    spec: QuerySpec,
    roles: Mapping[str, Sequence[_RoleFilter]],
    notes: list[str],
    *,
    statements: bool = True,
) -> _TextRows:
    """The rows ``--text`` selects, and the units that hold them (feature 42 §5).

    A record selects its unit when its description or quote holds the words;
    a unit's subject or gist does, unless a role or said-at filter is given
    (they have no speaker); and so does a visible passage that holds them. A
    quoted copy, record or passage, selects nothing unless asked for. With a
    role or said-at filter each row must satisfy it itself: ``--said-by Anna
    --text Miete`` is Anna saying Miete, never Miete in a unit Anna spoke in.
    With a record-only filter beside those (`_records_alone`), one record must
    hold the text and satisfy every filter, and passages select nothing.
    """
    match = text_match(conn, parse(spec.text))
    if any("\ud800" <= c <= "\udfff" for c in spec.text or ""):
        notes.append(
            "--text held a byte that is not text; it was dropped and the words around it "
            "were read as one."
        )
    if match.query.empty:
        notes.append(
            f"--text {spec.text!r} holds no word to search for, so it matched nothing."
        )
    if not match.fts:
        notes.append(
            "No FTS5 in this SQLite: each word of --text was matched as a folded substring, "
            "which matches inside words too and is slower."
        )
    asks_rows = _asks_rows(spec)
    records_alone = _records_alone(spec)

    text_sql, text_params = match.records()
    record_clauses, record_params = [text_sql], list(text_params)
    if asks_rows:
        # With a record-only filter too, the one record carries all of them.
        row_spec = spec if records_alone else _only_row_filters(spec)
        where, params = _event_clauses(row_spec, roles, statements=statements)
        if where:
            record_clauses.append(where)
            record_params.extend(params)
    elif not spec.with_quoted_copies:
        record_clauses.append(f"NOT {_IS_A_COPY}")
    records = (" AND ".join(record_clauses), record_params)
    record_ids: set[int] = set()
    units: set[int] = set()
    for event_id, unit_id in conn.execute(
        f"SELECT id, unit_id FROM events WHERE {records[0]}", records[1]
    ):
        record_ids.add(int(event_id))
        units.add(int(unit_id))
    if not asks_rows:
        sql, params = match.unit_fields()
        units.update(int(row[0]) for row in conn.execute(sql, params))
    not_by_passage = frozenset(units)

    passage_sql, passage_params = ("0", []) if records_alone else match.passages()
    visible = [] if spec.with_quoted_copies else ["p.copy_of_unit IS NULL"]
    filters, filter_params = (
        _passage_filters(conn, spec, roles) if asks_rows else ([], [])
    )
    if asks_rows and not statements:
        filters, filter_params = ["0"], []
    passages = (
        " AND ".join([passage_sql, *visible, *filters]),
        [*passage_params, *filter_params],
    )
    # The second pass (module 8): weaker matches, kept apart from the first pass's rows.
    second = None if records_alone else match.inside_passages()
    if (
        second is None
        and not records_alone
        and match.fts
        and match.trigram is None
        and match.wants_trigram
    ):
        notes.append(
            "No trigram tokenizer in this SQLite: words inside longer words (Zahlung in "
            "Mietzahlung) were not searched."
        )
    skipped = trigram.stopped(match.query)
    if skipped and not records_alone and match.fts and match.trigram is not None:
        notes.append(
            f"Not searched inside longer words, as common function words: {', '.join(skipped)} "
            "(each still has to hold as a word)."
        )
    inside = None
    if second is not None:
        inside = (
            " AND ".join([second[0], *visible, *filters]),
            [*second[1], *filter_params],
        )
    if not records_alone:
        for clause in (passages, inside):
            if clause is not None:
                units.update(
                    int(row[0])
                    for row in conn.execute(
                        f"SELECT DISTINCT p.unit_id FROM passages p WHERE {clause[0]}",
                        clause[1],
                    )
                )
    synonym_rows = form_rows = None
    synonym_only: frozenset[int] = frozenset()
    form_only: frozenset[int] = frozenset()
    found_by_words = frozenset(units)
    if spec.synonyms:
        synonym_rows = _synonym_rows(
            conn,
            spec,
            match,
            records_alone,
            ([*visible, *filters], list(filter_params)),
            second,
            notes,
        )
        if synonym_rows is not None:
            # A unit the list adds says so under itself: it matched by nothing else.
            synonym_only = frozenset(synonym_rows.units - found_by_words)
            units.update(synonym_rows.units)
    if spec.forms:
        form_rows = _form_rows(
            conn,
            spec,
            match,
            records_alone,
            ([*visible, *filters], list(filter_params)),
            second,
            notes,
        )
        if form_rows is not None:
            # The same, apart from the synonyms: neither list changes what the other says.
            form_only = frozenset(form_rows.units - found_by_words)
            units.update(form_rows.units)
    # Either pass's hit: what a hidden copy or a missing said_at is counted over.
    either_sql, either_params = passage_sql, list(passage_params)
    if second is not None:
        either_sql = f"(({passage_sql}) OR ({second[0]}))"
        either_params = [*passage_params, *second[1]]
    copies = None
    if not spec.with_quoted_copies and not records_alone:
        copies = (
            " AND ".join([either_sql, "p.copy_of_unit IS NOT NULL", *filters]),
            [*either_params, *filter_params],
        )
    unplaced = None
    if spec.uses_said_at and statements and not records_alone:
        others, other_params = _passage_filters(conn, spec, roles, said_at=False)
        unplaced = (
            " AND ".join([either_sql, *visible, *others, "p.said_at IS NULL"]),
            [*either_params, *other_params],
        )

    if spec.about:
        notes.append(
            "--about asks about records only: passages carry no about, so the text hits "
            "listed are records."
        )
    record_only = _record_only_flags(spec)
    if records_alone:
        notes.append(
            f"{', '.join(record_only)} ask(s) about records, and a passage has no kind, date, "
            "date check or verification: with --said-by, --said-to, --said-since or "
            "--said-until beside them, passages were not searched. Each unit listed holds "
            "a record that holds the text and satisfies every filter itself."
        )
    elif record_only:
        notes.append(
            f"{', '.join(record_only)} ask(s) about records: a passage hit does not satisfy "
            "them alone, so each unit listed also holds a record that does."
        )
    return _TextRows(
        match=match,
        units=frozenset(units),
        records=records,
        record_ids=frozenset(record_ids),
        passages=passages,
        copies=copies,
        holds_text=(text_sql, list(text_params)),
        said_at_unknown=unplaced,
        inside=inside,
        not_by_passage=not_by_passage,
        synonyms=synonym_rows,
        synonym_only_units=synonym_only,
        forms=form_rows,
        form_only_units=form_only,
    )


#: Whether a record's unit holds a dated record (`events.date_filed`).
_UNIT_HAS_DATED = (
    "EXISTS (SELECT 1 FROM events dated WHERE dated.unit_id = events.unit_id "
    "AND dated.date_filed IS NOT NULL)"
)

#: What ``--since``/``--until`` compare a record by: the date that files it,
#: or, when no record of its unit is dated, the unit's send date (bug 133,
#: decided). ``units.date`` is the declared zone's wall clock, the frame the
#: unit's own day is filed in.
_DATE_KEY = (
    f"COALESCE(date_filed, CASE WHEN NOT {_UNIT_HAS_DATED} THEN "
    "(SELECT u.date FROM units u WHERE u.id = events.unit_id) END)"
)


def _date_bounds(column: str, spec: QuerySpec) -> tuple[str, list]:
    """``--since``/``--until`` against ``column``, which holds ISO text or NULL."""
    bounds: list[str] = []
    params: list = []
    if spec.since:
        bounds.append(f"{column} >= ?")
        params.append(spec.since)
    if spec.until:
        # ``date <= "2024-12"`` excludes December: a full day sorts *after* the
        # prefix. Cut at the start of the next period so the named one is in.
        bound = exclusive_after(spec.until)
        if bound is None:
            bounds.append(f"{column} <= ?")
            params.append(spec.until)
        else:
            bounds.append(f"{column} < ?")
            params.append(bound)
    return " AND ".join(bounds), params


def _recordless_units(conn: sqlite3.Connection, spec: QuerySpec) -> set[int]:
    """Units holding no record that the date filters, by send date, let through."""
    where, params = _date_bounds("date", spec)
    rows = conn.execute(
        "SELECT id FROM units WHERE NOT EXISTS "
        "(SELECT 1 FROM events WHERE events.unit_id = units.id)"
        + (f" AND {where}" if where else ""),
        params,
    ).fetchall()
    return {int(r[0]) for r in rows}


def _note_undated(conn: sqlite3.Connection, result: QueryResult) -> None:
    """How many records count as undated, why, and what a date filter did with them."""
    row = conn.execute(
        f"""
        SELECT
            count(*),
            sum(trim(coalesce(date, '')) = ''),
            sum(trim(coalesce(date, '')) <> '' AND date_check = 'contradicted'),
            sum(NOT {_UNIT_HAS_DATED})
        FROM events WHERE date_filed IS NULL
        """
    ).fetchone()
    undated, absent, contradicted, by_send_date = (int(value or 0) for value in row)
    if not undated:
        return
    unreadable = undated - absent - contradicted
    why = ", ".join(
        part
        for count, part in (
            (absent, f"{absent} with no date"),
            (unreadable, f"{unreadable} with a date this archive cannot read"),
            (contradicted, f"{contradicted} with a date their own quote contradicts"),
        )
        if count
    )
    rest = undated - by_send_date
    if by_send_date and rest:
        fate = (
            f"{by_send_date} of them are in a unit with no dated record and were compared "
            f"by its send date; the other {rest} cannot match a date filter."
        )
    elif by_send_date:
        fate = (
            "Each is in a unit with no dated record and was compared by its send date."
        )
    else:
        fate = "They cannot match a date filter."
    result.notes.append(
        f"{undated} record(s) in the archive count as undated ({why}). {fate}"
    )


def _event_clauses(
    spec: QuerySpec,
    roles: Mapping[str, Sequence[_RoleFilter]] | None = None,
    *,
    open_only: bool = True,
    shown: bool = False,
    statements: bool = True,
) -> tuple[str, list]:
    """The event-level filters, shared by selection and by what gets displayed.

    With ``unanswered``, ``open_only`` keeps the obligations nothing closed;
    False keeps every obligation in scope at the grade floor, which is what
    `_obligations_in_scope` sorts into answered, refused and open.

    ``roles`` holds each record filter's values already resolved
    (`_role_filters`), read only for the flags ``spec`` sets. ``shown`` adds
    the one rule that is not a filter: a quoted copy is hidden unless asked
    for. Selection applies that rule beside a filter only, so a query that
    asks nothing of records never drops a unit for holding nothing but copies.
    ``statements`` is False for an index without feature 40's tables, where
    who said a record, and when, cannot match at all.
    """
    clauses: list[str] = []
    params: list = []
    if spec.kinds:
        clauses.append(f"kind IN ({','.join('?' * len(spec.kinds))})")
        params.extend(spec.kinds)
    date_sql, date_params = _date_bounds(_DATE_KEY, spec)
    if date_sql:
        # A partial date sorts correctly against a full one as text ("2021-08" <
        # "2021-08-11"), which is what ISO 8601 is for, and `_DATE_KEY` is only
        # ever ISO. An undated record in a unit with a dated one has NULL here
        # and is excluded by any date filter - not silently: see `_note_undated`.
        clauses.append(date_sql)
        params.extend(date_params)
    if spec.date_checks:
        checks = ["" if check == UNCHECKED else check for check in spec.date_checks]
        clauses.append(f"date_check IN ({','.join('?' * len(checks))})")
        params.extend(checks)
    if spec.verified_only:
        clauses.append("verified = 1")
    if spec.unanswered:
        # Restricted to the four kinds that create an expectation, for feature
        # 19's reason: nobody owes a reply to a statement.
        kinds = ",".join("?" * len(OBLIGATION_KINDS))
        clauses.append(f"kind IN ({kinds})")
        params.extend(sorted(OBLIGATION_KINDS))
        grade_sql, grade_params = _minimum_grade_clause(spec)
        if grade_sql:
            clauses.append(grade_sql)
            params.extend(grade_params)
        if open_only:
            # Closed by an answer or a refusal: a reply edge or a candidate
            # `relate` confirmed, never an unadjudicated one (RQ3); or the
            # owner's note, only when it says how it ended (RW5). The rule is
            # `relations`'s, so `index`'s count and this list agree (bug 132).
            # A payment that reports itself paid is closed by itself (bug 119).
            clauses.append(f"NOT {closed_by_relation_sql()}")
            clauses.append(f"NOT {closed_by_note_sql()}")
            clauses.append(f"NOT {closed_by_itself_sql()}")
    if not statements:
        if spec.uses_roles or spec.uses_said_at:
            clauses.append("0")
        return (" AND ".join(clauses), params)
    for flag in ROLE_FILTERS:
        values = getattr(spec, flag)
        if not values:
            continue
        resolved = tuple((roles or {}).get(flag, ()))
        if len(resolved) != len(values):
            # A value nobody resolved must narrow to nothing, never to everything.
            clauses.append("0")
            continue
        # One clause per value: repeating a flag narrows, like every filter.
        for role in resolved:
            sql, role_params = role.clause()
            clauses.append(sql)
            params.extend(role_params)
    said_sql, said_params = _said_at_clause(spec)
    if said_sql:
        clauses.append(said_sql)
        params.extend(said_params)
    if (clauses or shown) and not spec.with_quoted_copies:
        clauses.append(f"NOT {_IS_A_COPY}")
    return (" AND ".join(clauses), params)


@dataclass
class _Obligation:
    """One obligation in scope, and what `--unanswered` says about it."""

    event_id: int
    closed_by: ClosedBy | None = None
    candidates: list[RecordRef] = field(default_factory=list)
    #: Notes that state no outcome: shown beside it, closing nothing.
    notes: list[NoteHit] = field(default_factory=list)
    rejected: int = 0


def _obligations_in_scope(
    conn: sqlite3.Connection,
    spec: QuerySpec,
    roles: Mapping[str, Sequence[_RoleFilter]],
    units: set[int] | None,
    *,
    statements: bool = True,
) -> dict[int, _Obligation]:
    """Every obligation the query selects at its grade floor, by event id, and how it stands.

    In scope is what the list itself is drawn from: the same event clauses,
    the same unit filters (``units``), so a count printed beside the list is
    a count of what the list could hold (RQ8). Where the outcome comes from,
    first source that has one (decided 16 November): the owner's note, then a
    payment that reports itself paid (fulfilled, bug 119), then a closing
    relation. A note that states none closes nothing; of several
    that state one, the last written stands. Of several closing relations a
    refusal stands, so a refusal is never filed as an answer; otherwise the
    first, which is the reply edge where there is one.
    """
    where, params = _event_clauses(
        spec, roles, open_only=False, shown=True, statements=statements
    )
    found: dict[int, _Obligation] = {}
    paid: set[int] = set()
    for row in _in_scope(conn, where, params, units, extra=", id, kind, payment_state"):
        found[int(row[1])] = _Obligation(int(row[1]))
        if closes_itself(row[2], row[3] or ""):
            paid.add(int(row[1]))
    relations: dict[int, list[tuple[str, str, RecordRef]]] = {}
    notes: dict[int, list[NoteHit]] = {}
    for chunk in _chunks(sorted(found)):
        marks = ",".join("?" * len(chunk))
        for row in conn.execute(
            f"""
            SELECT r.from_event, r.derivation, r.outcome, r.detail,
                   u.path, e.ordinal, e.kind, e.subtype, e.description, e.date
            FROM relations r
            JOIN main.all_events e ON e.id = r.to_event
            JOIN units u ON u.id = e.unit_id
            WHERE r.from_event IN ({marks})
            ORDER BY r.id
            """,
            chunk,
        ):
            relations.setdefault(int(row[0]), []).append(
                (
                    row[1],
                    row[2] or "",
                    RecordRef(
                        path=row[4],
                        ordinal=int(row[5]),
                        kind=row[6],
                        subtype=row[7] or "",
                        description=row[8] or "",
                        date=row[9] or "",
                        detail=row[3] or "",
                    ),
                )
            )
        for row in conn.execute(
            f"""
            SELECT o.id, a.note, a.on_date, a.medium, a.outcome, a.created_at
            FROM events o
            JOIN annotations a ON a.unit_id = o.unit_id
                AND a.source_file = o.source_file AND a.quote = o.quote
            WHERE o.id IN ({marks})
            ORDER BY a.created_at, a.id
            """,
            chunk,
        ):
            notes.setdefault(int(row[0]), []).append(
                NoteHit(
                    note=row[1] or "",
                    on=row[2] or "",
                    medium=row[3] or "",
                    outcome=row[4] or "",
                    created_at=row[5] or "",
                )
            )
    for event_id, obligation in found.items():
        written = notes.get(event_id, [])
        stated = [note for note in written if note.outcome]
        if stated:
            obligation.closed_by = ClosedBy("note", stated[-1].outcome, note=stated[-1])
            continue
        if event_id in paid:
            obligation.closed_by = ClosedBy(
                "itself", OUTCOME_FULFILLED, derivation=DERIVATION_PAID
            )
            continue
        edges = relations.get(event_id, [])
        closing = [edge for edge in edges if edge[0] in CLOSING_DERIVATIONS]
        if closing:
            refusing = [edge for edge in closing if edge[1] == OUTCOME_REFUSED]
            derivation, outcome, record = (refusing or closing)[0]
            obligation.closed_by = ClosedBy(
                "record", outcome, record=record, derivation=derivation
            )
            continue
        obligation.candidates = [
            ref for kind, _, ref in edges if kind == DERIVATION_HEURISTIC
        ]
        obligation.rejected = sum(
            1 for kind, _, _ in edges if kind == DERIVATION_REJECTED
        )
        obligation.notes = written
    return found


def _tally_obligations(
    result: QueryResult, obligations: Mapping[int, _Obligation]
) -> None:
    """Count the obligations in scope by how they stand, and say so, in obligations."""
    for obligation in obligations.values():
        closed = obligation.closed_by
        if closed is None:
            result.possibly_answered += bool(obligation.candidates)
            result.outcome_not_stated += bool(obligation.notes)
            result.rejected_open += bool(obligation.rejected)
        elif closed.outcome == OUTCOME_REFUSED:
            continue
        elif closed.source == "note":
            result.off_channel += 1
        elif closed.source == "itself":
            result.closed_by_itself += 1
        else:
            result.answered += 1
    if result.closed_by_itself:
        result.notes.append(
            f"{result.closed_by_itself} payment(s) in scope report the money already paid: "
            "each is closed by itself, fulfilled, and is not listed here."
        )
    if result.off_channel:
        result.notes.append(
            f"{result.off_channel} obligation(s) were closed by an off-channel note "
            "that says they were answered, and are therefore not listed here."
        )
    if result.possibly_answered:
        result.notes.append(
            f"{result.possibly_answered} obligation(s) in this answer are possibly "
            "answered: an unadjudicated candidate stands beside each. They are guesses "
            "and close nothing; `relate` asks the model about them (`corpus relate`)."
        )
    if result.rejected_open:
        result.notes.append(
            f"{result.rejected_open} obligation(s) in this answer had a candidate that "
            "`relate` rejected, and nothing else closed them, so they count as unanswered."
        )
    if result.outcome_not_stated:
        result.notes.append(
            f"{result.outcome_not_stated} obligation(s) in this answer carry an "
            "off-channel note that does not say how it ended, and a note closes an "
            "obligation only when it does: "
            "`corpus annotate --outcome responded|fulfilled|refused` sets it."
        )


def _minimum_grade_clause(spec: QuerySpec) -> tuple[str, list]:
    """SQL for feature 19's floor: a finding may not rest on a weaker grade.

    Empty `--grade` is verified. An unrecognised string coerces to verified
    rather than widening the alarm.

    The near-miss floor is `grade_for` written as SQL, and has to stay exactly
    that or the rows admitted here and the grade printed on them disagree: a
    `near-miss` reason grades near-miss at any overlap (audit RV1), and the
    index stores the reason in `events.verification_reason`.
    """
    from email_to_disk.analysis.schema import NEAR_MISS_REASON

    minimum = VerificationGrade.coerce(spec.grade or "verified")
    if minimum is VerificationGrade.VERIFIED:
        return "verified = 1", []
    if minimum is VerificationGrade.NEAR_MISS:
        return (
            "(verified = 1 OR overlap >= ? OR verification_reason = ?)",
            [spec.near_miss_threshold, NEAR_MISS_REASON],
        )
    return "", []


def _is_overdue(date: str, as_of: str) -> bool:
    """True only when both dates are readable and the record's whole period is past.

    Cannot-tell is not overdue: an unparseable `--as-of` marks nothing rather
    than everything, and an unreadable event date is excluded rather than guessed.
    A partial date names a period (bug 108): ``2024-07`` is overdue from 1 August.
    The cut is the analysis side's own, so `query` and `report` agree.
    """
    from email_to_disk.analysis.conversations import period_over

    now = parse_date(as_of)
    return now is not None and period_over(date, now[:3])


def _units_for_events(
    conn: sqlite3.Connection,
    spec: QuerySpec,
    roles: Mapping[str, Sequence[_RoleFilter]] | None = None,
    *,
    statements: bool = True,
) -> set[int] | None:
    where, params = _event_clauses(spec, roles, statements=statements)
    if not where:
        return None
    rows = conn.execute(
        f"SELECT DISTINCT unit_id FROM events WHERE {where}", params
    ).fetchall()
    return {int(r[0]) for r in rows}


def _in_scope(
    conn: sqlite3.Connection,
    where: str,
    params: list,
    units: set[int] | None,
    *,
    extra: str = "",
    extra_params: Sequence = (),
) -> list:
    """``(unit_id, ...)`` rows for the records ``where`` selects in ``units`` (None: all).

    The unit-level filters are sets of ids intersected in Python, so a record
    count "in scope" is taken the same way rather than through a join.
    ``extra`` adds columns to the select list; its parameters precede
    ``where``'s, because its placeholders come first in the statement.
    """
    sql = f"SELECT unit_id{extra} FROM events" + (f" WHERE {where}" if where else "")
    return [
        row
        for row in conn.execute(sql, [*extra_params, *params])
        if units is None or int(row[0]) in units
    ]


def _with_text(
    where: str, params: list, text: tuple[str, list] | None
) -> tuple[str, list]:
    """``where`` and, when given, the clause that a record holds the text."""
    if text is None:
        return where, params
    return " AND ".join(c for c in (where, text[0]) if c), [*params, *text[1]]


def _role_coverage(
    conn: sqlite3.Connection,
    spec: QuerySpec,
    roles: Mapping[str, Sequence[_RoleFilter]],
    flag: str,
    units: set[int] | None,
    text: tuple[str, list] | None = None,
) -> RoleCoverage:
    """What `RoleCoverage` says for one record filter, over the records its siblings select.

    With ``text`` (a clause over ``events``), over the records that hold the text.
    """
    others = replace(spec, **{flag: ()})
    where, params = _with_text(*_event_clauses(others, roles, shown=True), text)
    names = ROLE_FILTERS[flag]
    # 0 resolved, then the reason a record nobody resolved falls in, first wins;
    # NULL when no row names anyone in the role.
    rank = (
        ", (SELECT min(CASE WHEN r.person_id IS NOT NULL THEN 0 "
        "WHEN r.resolution = 'ambiguous' THEN 1 "
        "WHEN r.resolution = 'shared' THEN 3 ELSE 2 END) "
        "FROM record_roles r WHERE r.record_kind = 'event' AND r.record_id = events.id "
        f"AND r.role IN ({','.join('?' * len(names))}))"
    )
    found = RoleCoverage()
    for row in _in_scope(conn, where, params, units, extra=rank, extra_params=names):
        found.records += 1
        reason = row[1]
        if reason is None:
            found.unknown += 1
        elif reason == 0:
            found.resolved += 1
        elif reason == 1:
            found.ambiguous += 1
        elif reason == 3:
            found.shared += 1
        else:
            found.unresolved += 1
    return found


def _count_said_at_unknown(
    conn: sqlite3.Connection,
    spec: QuerySpec,
    roles: Mapping[str, Sequence[_RoleFilter]],
    units: set[int] | None,
    text: tuple[str, list] | None = None,
) -> int:
    """Records the other filters select that have no `said_at` to compare."""
    others = replace(spec, said_since="", said_until="")
    where, params = _with_text(*_event_clauses(others, roles, shown=True), text)
    unknown = (
        "NOT EXISTS (SELECT 1 FROM statements s WHERE s.record_kind = 'event' "
        "AND s.record_id = events.id AND s.said_at IS NOT NULL)"
    )
    return len(
        _in_scope(conn, " AND ".join(c for c in (where, unknown) if c), params, units)
    )


def _count_quoted_copies(
    conn: sqlite3.Connection,
    spec: QuerySpec,
    roles: Mapping[str, Sequence[_RoleFilter]],
    units: set[int] | None,
    text: tuple[str, list] | None = None,
) -> int:
    """Quoted copies this query would list with ``--with-quoted-copies``."""
    if (
        conn.execute(
            "SELECT 1 FROM statements WHERE duplicate_of IS NOT NULL LIMIT 1"
        ).fetchone()
        is None
    ):
        return 0
    where, params = _with_text(
        *_event_clauses(replace(spec, with_quoted_copies=True), roles, shown=True), text
    )
    return len(
        _in_scope(
            conn, " AND ".join(c for c in (where, _IS_A_COPY) if c), params, units
        )
    )


def _units_for_source_kinds(
    conn: sqlite3.Connection, kinds: tuple[str, ...]
) -> set[int]:
    rows = conn.execute(
        f"SELECT id FROM units WHERE source_kind IN ({','.join('?' * len(kinds))})",
        kinds,
    ).fetchall()
    return {int(r[0]) for r in rows}


def _units_for_registers(
    conn: sqlite3.Connection, registers: tuple[str, ...]
) -> set[int]:
    rows = conn.execute(
        f"SELECT id FROM units WHERE register IN ({','.join('?' * len(registers))})",
        registers,
    ).fetchall()
    return {int(r[0]) for r in rows}


def _units_says_attached(conn: sqlite3.Connection) -> set[int]:
    """Units whose text claims a file that acquisition recorded none of.

    Two recorded facts compared, and the comparison is only possible where both
    exist: a NULL `attachment_count` is excluded here and counted in the audit.
    """
    rows = conn.execute(
        "SELECT id FROM units WHERE claims_attachment = 1 AND attachment_count = 0"
    ).fetchall()
    return {int(r[0]) for r in rows}


def _attachment_audit(conn: sqlite3.Connection) -> AttachmentAudit:
    row = conn.execute(
        """
        SELECT
            sum(attachment_count IS NOT NULL),
            sum(attachment_count IS NOT NULL AND claims_attachment = 1),
            sum(attachment_count = 0 AND claims_attachment = 1),
            sum(attachment_count IS NULL)
        FROM units
        """
    ).fetchone()
    return AttachmentAudit(*(int(value or 0) for value in row))


def _note_attachment_denominator(result: QueryResult) -> None:
    """What "says attached, nothing attached" is computed against, every time."""
    audit = result.attachments
    result.notes.append(
        f"{audit.recorded} unit(s) recorded an attachments list; {audit.claiming} of "
        f"those claim an attachment in the body or subject; {audit.findings} of those "
        "recorded no filename at all."
    )
    if audit.unknown:
        result.notes.append(
            f"{audit.unknown} unit(s) record no attachments list, so they cannot answer "
            "the question either way and are excluded - chat units and imported "
            "documents record `documents` instead."
        )
    result.notes.append(
        "The claim is matched lexically, not by a model, and this is the comparison "
        "rather than a judgement: the words may refer to a file sent with an earlier "
        "message in the thread."
    )


def coverage(conn: sqlite3.Connection) -> Coverage:
    rows = dict(
        conn.execute(
            "SELECT resolution, count(*) FROM mentions GROUP BY resolution"
        ).fetchall()
    )
    resolved = sum(
        v for k, v in rows.items() if k in {"address", "name", "manual", "conversation"}
    )
    return Coverage(
        mentions=sum(rows.values()),
        resolved=resolved,
        ambiguous=rows.get("ambiguous", 0),
        shared=rows.get("shared", 0),
        unresolved=rows.get("unknown", 0),
    )


def _note_absence_denominator(conn: sqlite3.Connection, result: QueryResult) -> None:
    """Say what an absence answer is computed *against*, every time.

    A gap in the archive is not silence. An obligation answered in a unit that
    was never analysed is reported here as unanswered, and an answer reached
    only through a person the model could not resolve is invisible to the
    heuristic tier. Both are stated rather than left for the reader to assume
    they do not apply - which is the same refusal
    [feature 19](../../../docs/features/19-absence-queries.md) is built on.
    """
    missing = conn.execute(
        "SELECT count(*) FROM units WHERE analysis_state <> 'analysed'"
    ).fetchone()[0]
    if missing:
        result.notes.append(
            f"{missing} unit(s) carry no analysis. An obligation answered in one of "
            "them is reported here as unanswered."
        )
    coverage_now = result.coverage
    if coverage_now.mentions and coverage_now.resolved < coverage_now.mentions:
        share = 100.0 * coverage_now.resolved / coverage_now.mentions
        result.notes.append(
            f"{share:.0f}% of name mentions resolve to a person; the candidate tier "
            "cannot follow an answer through the rest."
        )


def thread_mates(conn: sqlite3.Connection, unit_path: str) -> list[str]:
    """Other unit paths sharing a reply chain with ``unit_path``.

    Walks only ``threads.parent_unit_id`` / ``threads.unit_id``: the parent,
    the children, and anything reachable through those edges. No subject
    matching and no invented links. Returns [] when the unit is missing from
    the index, when ``threads`` is absent, or when the unit sits alone.
    """
    try:
        row = conn.execute(
            "SELECT id FROM units WHERE path = ?", (unit_path,)
        ).fetchone()
    except sqlite3.OperationalError:
        return []
    if row is None:
        return []
    uid = int(row[0] if not isinstance(row, sqlite3.Row) else row["id"])

    try:
        edges = conn.execute(
            "SELECT unit_id, parent_unit_id FROM threads "
            "WHERE parent_unit_id IS NOT NULL"
        ).fetchall()
    except sqlite3.OperationalError:
        return []

    children: dict[int, list[int]] = {}
    parent_of: dict[int, int] = {}
    for child, parent in edges:
        child_id, parent_id = int(child), int(parent)
        children.setdefault(parent_id, []).append(child_id)
        parent_of[child_id] = parent_id

    seen = {uid}
    cursor = uid
    while cursor in parent_of:
        cursor = parent_of[cursor]
        if cursor in seen:
            break
        seen.add(cursor)

    component = {cursor}
    stack = [cursor]
    while stack:
        node = stack.pop()
        for child in children.get(node, ()):
            if child not in component:
                component.add(child)
                stack.append(child)

    component.discard(uid)
    if not component:
        return []
    placeholders = ",".join("?" * len(component))
    paths = conn.execute(
        f"SELECT path FROM units WHERE id IN ({placeholders}) ORDER BY path",
        sorted(component),
    ).fetchall()
    return [str(r[0] if not isinstance(r, sqlite3.Row) else r["path"]) for r in paths]


def _participants_for_unit(
    conn: sqlite3.Connection, unit_id: int
) -> list[ParticipantHit]:
    rows = conn.execute(
        "SELECT name, address, role FROM participants WHERE unit_id = ? ORDER BY id",
        (unit_id,),
    ).fetchall()
    hits: list[ParticipantHit] = []
    for row in rows:
        if isinstance(row, sqlite3.Row):
            hits.append(
                ParticipantHit(
                    name=row["name"] or "",
                    address=row["address"] or "",
                    role=row["role"] or "",
                )
            )
        else:
            hits.append(
                ParticipantHit(
                    name=row[0] or "",
                    address=row[1] or "",
                    role=row[2] or "",
                )
            )
    return hits


_PRECISION_FORMATS = {
    "second": "%Y-%m-%d %H:%M:%S",
    "minute": "%Y-%m-%d %H:%M",
}


def said_at_shown(said_at: str, original: str, precision: str, zone: str) -> str:
    """When a record was said, for a reader, to the precision the source stated.

    `time_frame.shown`'s rule: the declared zone's clock, and the source's own
    where it stated a different offset. A day is the day the record is filed
    under, never converted and never given a time. ``original`` is used when
    it is a stamp, because it keeps the offset; when it is prose that did not
    parse, the stored wall clock is all there is.
    """
    if not said_at:
        return ""
    if precision == "day":
        return said_at[:10]
    pattern = _PRECISION_FORMATS.get(precision, _PRECISION_FORMATS["second"])
    stated = (
        original
        if original and time_frame.parse(original, zone) is not None
        else said_at
    )
    moment = time_frame.parse(stated, zone)
    if moment is None:
        return said_at
    text = moment.astimezone(time_frame.zone_of(zone)).strftime(pattern)
    if not time_frame.stated_offset_differs(stated, zone):
        return text
    return f"{text} (sent {moment.strftime(pattern)} {time_frame.offset_text(moment)})"


def _chunks(ids: Sequence[int], size: int = 500):
    for start in range(0, len(ids), size):
        yield ids[start : start + size]


def _attach_statements(
    conn: sqlite3.Connection, hits: Sequence[tuple[int, EventHit]], zone: str
) -> None:
    """Fill each shown hit's roles and statement. A record with neither keeps them empty."""
    by_id = {event_id: hit for event_id, hit in hits}
    ids = list(by_id)
    for chunk in _chunks(ids):
        marks = ",".join("?" * len(chunk))
        for row in conn.execute(
            f"""
            SELECT s.record_id, s.location, s.span_kind, s.said_at, s.said_at_original,
                   s.said_at_precision, s.said_at_evidence, s.passed_on_at,
                   s.duplicate_of, q.path AS quoted_from,
                   o.ordinal AS copy_ordinal, ou.path AS copy_path
            FROM statements s
            LEFT JOIN units q ON q.id = s.quoted_from_unit
            LEFT JOIN events o ON o.id = s.duplicate_of
            LEFT JOIN units ou ON ou.id = o.unit_id
            WHERE s.record_kind = 'event' AND s.record_id IN ({marks})
            """,
            chunk,
        ):
            hit = by_id[int(row["record_id"])]
            hit.location = row["location"] or ""
            hit.span_kind = row["span_kind"] or ""
            hit.said_at = row["said_at"] or ""
            hit.said_at_original = row["said_at_original"] or ""
            hit.said_at_precision = row["said_at_precision"] or ""
            hit.said_at_evidence = row["said_at_evidence"] or ""
            hit.said_at_shown = said_at_shown(
                hit.said_at, hit.said_at_original, hit.said_at_precision, zone
            )
            hit.passed_on_at = row["passed_on_at"] or ""
            hit.quoted_from = row["quoted_from"] or ""
            hit.quoted_copy = row["duplicate_of"] is not None
            if row["copy_path"] is not None:
                hit.copy_of = f"{row['copy_path']}#{row['copy_ordinal']}"
        for row in conn.execute(
            f"""
            SELECT r.record_id, r.role, r.value, r.name, r.address, r.person_id,
                   r.resolution, r.evidence, r.disputed, r.cue,
                   p.display_name, p.address AS person_address
            FROM record_roles r LEFT JOIN people p ON p.id = r.person_id
            WHERE r.record_kind = 'event' AND r.record_id IN ({marks})
            ORDER BY r.id
            """,
            chunk,
        ):
            resolved = row["person_id"] is not None
            by_id[int(row["record_id"])].roles.setdefault(row["role"], []).append(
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


def _column(row: sqlite3.Row, name: str, default: object = "") -> object:
    """A column an older index may not have: one built before feature 41 still answers."""
    try:
        value = row[name]
    except (IndexError, KeyError):
        return default
    return default if value is None else value


def _json_object(text: object) -> dict:
    try:
        parsed = json.loads(str(text or "")) if text else {}
    except ValueError:
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _edited_documents(conn: sqlite3.Connection) -> set[int]:
    """Ids of the sidecars corrected by hand (feature 41); empty on an older index."""
    try:
        return {
            int(row[0])
            for row in conn.execute("SELECT id FROM documents WHERE edited = 1")
        }
    except sqlite3.OperationalError:
        return set()


def _transcribed_documents(conn: sqlite3.Connection) -> set[int]:
    """Ids of the files that are a machine transcript of audio (feature 42); empty on an older index."""
    try:
        return {
            int(row[0])
            for row in conn.execute("SELECT id FROM documents WHERE transcribed = 1")
        }
    except sqlite3.OperationalError:
        return set()


def _mixed_documents(conn: sqlite3.Connection) -> set[int]:
    """Ids of the ZIP sidecars that mix machine-heard members with written text; empty on an older index."""
    try:
        return {
            int(row[0])
            for row in conn.execute(
                "SELECT id FROM documents WHERE transcribed = ?", (TRANSCRIBED_MIXED,)
            )
        }
    except sqlite3.OperationalError:
        return set()


@dataclass(frozen=True)
class _InsideSplit:
    """The second pass's clauses over ``passages p``, sorted by a word list (feature 43)."""

    part: tuple[str, list]
    letters_only: tuple[str, list]
    #: The `inside_parts.Split` behind them: its coincidences are the words left over.
    split: object = None
    #: Units whose every match is a letters-only passage.
    only_units: frozenset[int] = frozenset()


#: Said once beside an answer that has second-pass hits and no word list to sort them by.
NO_WORD_LIST = (
    "No word list is set (search.word_list), so a word found inside a longer one cannot be told "
    "from a compound part: every such passage is listed by letters only."
)
#: What each kind of second-pass passage is listed under, by ``PassageHit.inside_kind``.
_INSIDE_HEADINGS = {
    "": "inside a longer word",
    "part": "inside a compound, as a part (by the word list)",
    "letters_only": "inside a longer word, by letters only",
}
NO_VOCABULARY = (
    "The word list could not be applied: this index's vocabulary cannot be read ({error}), "
    "so every word found inside a longer one is listed by letters only."
)


def _archive_root(conn: sqlite3.Connection):
    from pathlib import Path

    row = conn.execute("PRAGMA database_list").fetchone()
    file = str(row[2] if row else "")
    return Path(file).resolve().parent if file else Path(".")


def _split_inside(
    conn: sqlite3.Connection,
    spec: QuerySpec,
    result: QueryResult,
    text_rows: _TextRows,
    matched: set[int],
) -> None:
    """Sort the second pass's passages into compound parts and coincidences, or say why not.

    Only called when the second pass found something: a query without such
    hits costs nothing and carries no note. Without a usable list the answer
    is today's, plus one note, and ``--letters-only`` has nothing to add.
    """
    from email_to_disk.index import inside_parts, word_list

    loaded = word_list.load(spec.word_list)
    root = _archive_root(conn)
    split = None
    problem = ""
    if loaded.usable:
        try:
            split = inside_parts.split(conn, text_rows.match.query, loaded.words)
        except inside_parts.VocabularyError as error:
            problem = NO_VOCABULARY.format(error=error)
    if split is None:
        if not loaded.configured:
            result.notes.append(NO_WORD_LIST)
        elif not loaded.usable:
            result.notes.append(loaded.note_for(shown_path(loaded.path, root)))
        else:
            result.notes.append(problem)
        if spec.letters_only:
            result.notes.append(
                "--letters-only: no word list sorted the passages found inside longer words, "
                "so every one is already listed."
            )
        return
    inside_sql, inside_params = text_rows.inside
    part = (f"{inside_sql} AND ({split.part[0]})", [*inside_params, *split.part[1]])
    letters = (
        f"{inside_sql} AND NOT ({split.part[0]})",
        [*inside_params, *split.part[1]],
    )
    ids = sorted(matched)
    result.matched_passages_as_part = count_passages(conn, ids, *part).matched
    result.matched_passages_by_letters_only = (
        result.matched_passages_inside - result.matched_passages_as_part
    )
    only_units: frozenset[int] = frozenset()
    if result.matched_passages_by_letters_only:
        (
            result.letters_only_words,
            result.letters_only_more_words,
            result.letters_only_more_capped,
        ) = inside_parts.name_coincidences(conn, split, ids, *letters)
        only_units = _found_only_by_letters(conn, text_rows, part, letters) & matched
    result.inside_split = _InsideSplit(
        part=part, letters_only=letters, split=split, only_units=only_units
    )
    result.word_list = {
        "path": shown_path(loaded.path, root),
        "digest": loaded.digest,
        "words": loaded.count,
    }


def _found_only_by_letters(
    conn: sqlite3.Connection,
    text_rows: _TextRows,
    part: tuple[str, list],
    letters: tuple[str, list],
) -> frozenset[int]:
    """The units whose only match is a letters-only passage: no record, no field, no word, no part."""

    def units_of(clause: tuple[str, list]) -> set[int]:
        return {
            int(row[0])
            for row in conn.execute(
                f"SELECT DISTINCT p.unit_id FROM passages p WHERE {clause[0]}",
                clause[1],
            )
        }

    return frozenset(
        units_of(letters)
        - units_of(text_rows.passages)
        - units_of(part)
        - text_rows.not_by_passage
    )


def _name_units_found_only_by_letters(
    conn: sqlite3.Connection, result: QueryResult, shown: list[tuple[int, UnitHit]]
) -> None:
    """Under each shown unit that matched only by letters, the words it holds (feature 43, review F6)."""
    from email_to_disk.index import inside_parts

    split = result.inside_split
    if split is None or not split.only_units:
        return
    wanted = [unit_id for unit_id, _ in shown if unit_id in split.only_units]
    words = inside_parts.unit_words(conn, split.split, wanted, *split.letters_only)
    for unit_id, unit in shown:
        unit.found_only_by_letters = words.get(unit_id, [])


def _shown_inside(
    conn: sqlite3.Connection,
    result: QueryResult,
    spec: QuerySpec,
    text_rows: _TextRows,
    shown_ids: list[int],
    zone: str,
) -> dict[int, list[PassageHit]]:
    """The second pass's passages under each shown unit: parts, then (on request) letters only.

    Without a word list there is one list, as before. Each list is asked for up
    to ``--passages`` per unit and the caller cuts the three lists together.
    """
    if text_rows.inside is None:
        return {}
    split = result.inside_split
    lists = (
        [("", text_rows.inside)]
        if split is None
        else [("part", split.part)]
        + ([("letters_only", split.letters_only)] if spec.letters_only else [])
    )
    merged: dict[int, list[PassageHit]] = {}
    for kind, clause in lists:
        found = shown_passages(
            conn,
            shown_ids,
            *clause,
            most=max(0, spec.passages),
            query=text_rows.match.query,
            zone=zone,
            inside=True,
            inside_kind=kind,
        )
        for unit_id, hits in found.items():
            merged.setdefault(unit_id, []).extend(hits)
    return merged


def _shown_synonyms(
    conn: sqlite3.Connection,
    spec: QuerySpec,
    text_rows: _TextRows,
    shown_ids: list[int],
    zone: str,
) -> dict[int, list[PassageHit]]:
    """The synonym list's passages under each shown unit, grouped by the synonym they hold."""
    rows = text_rows.synonyms
    if rows is None or rows.new is None:
        return {}
    found = shown_passages(
        conn,
        shown_ids,
        *rows.new,
        most=max(0, spec.passages),
        query=rows.expansion.highlight(),
        zone=zone,
        named=rows.expansion.found_in,
    )
    order = {(s.of, s.written): number for number, s in enumerate(rows.expansion.used)}
    for hits in found.values():
        # Stable: file order within a synonym, and one heading per synonym.
        hits.sort(key=lambda hit: tuple(order.get(pair, 0) for pair in hit.synonyms))
    return found


def _name_units_found_only_by_synonym(
    conn: sqlite3.Connection, text_rows: _TextRows, shown: list[tuple[int, UnitHit]]
) -> None:
    """Under each shown unit that matched only by a synonym, the synonyms it holds (every hit says why)."""
    rows = text_rows.synonyms
    if rows is None:
        return
    only = [unit_id for unit_id, _ in shown if unit_id in text_rows.synonym_only_units]
    pairs = synonym_hits.unit_pairs(conn, rows, only)
    for unit_id, unit in shown:
        unit.found_only_by_synonym = pairs.get(unit_id, [])


def _shown_forms(
    conn: sqlite3.Connection,
    spec: QuerySpec,
    text_rows: _TextRows,
    shown_ids: list[int],
    zone: str,
) -> dict[int, list[PassageHit]]:
    """The other-forms list's passages under each shown unit, grouped by the form they hold."""
    rows = text_rows.forms
    if rows is None or rows.new is None:
        return {}
    found = shown_passages(
        conn,
        shown_ids,
        *rows.new,
        most=max(0, spec.passages),
        query=rows.expansion.highlight(),
        zone=zone,
        named_forms=rows.expansion.found_in,
    )
    order = {form.named: number for number, form in enumerate(rows.expansion.used)}
    for hits in found.values():
        # Stable: file order within a form, and one heading per form.
        hits.sort(key=lambda hit: tuple(order.get(one, 0) for one in hit.forms))
    return found


def _name_units_found_only_by_form(
    conn: sqlite3.Connection, text_rows: _TextRows, shown: list[tuple[int, UnitHit]]
) -> None:
    """Under each shown unit that matched only by another form, the forms it holds (every hit says why)."""
    rows = text_rows.forms
    if rows is None:
        return
    only = [unit_id for unit_id, _ in shown if unit_id in text_rows.form_only_units]
    named = synonym_hits.unit_pairs(conn, rows, only)
    for unit_id, unit in shown:
        unit.found_only_by_form = named.get(unit_id, [])


def _count_text_passages(
    conn: sqlite3.Connection,
    result: QueryResult,
    text_rows: _TextRows,
    matched: set[int],
    unit_scope: set[int] | None,
    spec: QuerySpec,
) -> None:
    """The passages ``--text`` found in the matched units, and what each count admits.

    The copies left out are counted where the unit-level filters reach, as the
    records' copies are: a unit whose only hit is a copy is not matched.
    """
    counts = count_passages(conn, sorted(matched), *text_rows.passages)
    result.matched_passages = counts.matched
    result.passages_speaker_unknown = counts.speaker_unknown
    result.passages_suspect = counts.suspect
    if text_rows.inside is not None:
        weaker = count_passages(conn, sorted(matched), *text_rows.inside)
        result.matched_passages_inside = weaker.matched
        result.passages_speaker_unknown += weaker.speaker_unknown
        result.passages_suspect += weaker.suspect
    if text_rows.synonyms is not None:
        result.synonym_rows = text_rows.synonyms
        found = synonym_hits.count(conn, text_rows.synonyms, sorted(matched))
        result.synonym_counts = found
        result.matched_passages_by_synonym = found.passages.matched
        result.matched_passages_synonym_listed_above = found.listed_above
        result.passages_speaker_unknown += found.passages.speaker_unknown
        result.passages_suspect += found.passages.suspect
        if text_rows.synonyms.copies is not None:
            found.copies_hidden = count_in(
                conn,
                None if unit_scope is None else sorted(unit_scope),
                *text_rows.synonyms.copies,
            )
            if found.copies_hidden:
                result.notes.append(
                    f"{found.copies_hidden} passage(s) holding a synonym are quoted copies of "
                    "a message that is in the archive, and are listed there rather than here. "
                    "--with-quoted-copies shows them."
                )
    if text_rows.forms is not None:
        result.form_rows = text_rows.forms
        found = synonym_hits.count(conn, text_rows.forms, sorted(matched))
        result.form_counts = found
        result.matched_passages_by_form = found.passages.matched
        result.matched_passages_form_listed_above = found.listed_above
        result.passages_speaker_unknown += found.passages.speaker_unknown
        result.passages_suspect += found.passages.suspect
        if text_rows.forms.copies is not None:
            found.copies_hidden = count_in(
                conn,
                None if unit_scope is None else sorted(unit_scope),
                *text_rows.forms.copies,
            )
            if found.copies_hidden:
                result.notes.append(
                    f"{found.copies_hidden} passage(s) holding another form are quoted copies of "
                    "a message that is in the archive, and are listed there rather than here. "
                    "--with-quoted-copies shows them."
                )
        if (
            text_rows.synonyms is not None
            and text_rows.synonyms.new is not None
            and text_rows.forms.new is not None
        ):
            # Neither list changes the other's, so a passage holding both a synonym and a form is in
            # both; it is counted in each list but must not be added twice to what is said of it.
            both = count_passages(
                conn,
                sorted(matched),
                f"({text_rows.synonyms.new[0]}) AND ({text_rows.forms.new[0]})",
                [*text_rows.synonyms.new[1], *text_rows.forms.new[1]],
            )
            result.matched_passages_in_synonym_and_form_lists = both.matched
            result.passages_speaker_unknown -= both.speaker_unknown
            result.passages_suspect -= both.suspect
    if text_rows.copies is not None:
        result.passage_copies_hidden = count_in(
            conn, None if unit_scope is None else sorted(unit_scope), *text_rows.copies
        )
    if result.passage_copies_hidden:
        result.notes.append(
            f"{result.passage_copies_hidden} passage(s) holding the text are quoted copies of "
            "a message that is in the archive, and are listed there rather than here. "
            "--with-quoted-copies shows them."
        )
    if result.passages_speaker_unknown:
        result.notes.append(
            f"{result.passages_speaker_unknown} passage(s) found name no speaker: nothing in "
            "their file states who wrote them (an attachment, a document, a page)."
        )
    if result.passages_suspect:
        result.notes.append(
            f"{result.passages_suspect} passage(s) found are from a transcript holding a "
            "segment flagged as possibly not speech."
        )
    if result.matched_passages_inside:
        _split_inside(conn, spec, result, text_rows, matched)


def _by_relevance(
    conn: sqlite3.Connection, result: QueryResult, text_rows: _TextRows, order: list
) -> list:
    """Units by their best (lowest) passage ``bm25``; units matched only through a record follow, newest first.

    A record's ``bm25`` (table ``fts``) is not compared with a passage's: the
    tables differ in rows and lengths.
    """
    if not text_rows.match.fts:
        result.notes.append(
            "--by-relevance needs FTS5, which this SQLite lacks: newest first instead."
        )
        return order
    scores = ranked(conn, text_rows.match, *text_rows.passages)
    position = {int(row["id"]): n for n, row in enumerate(order)}
    return sorted(
        order,
        key=lambda row: (
            0 if int(row["id"]) in scores else 1,
            scores.get(int(row["id"]), 0.0),
            position[int(row["id"])],
        ),
    )


def search(conn: sqlite3.Connection, spec: QuerySpec) -> QueryResult:
    """Every unit matching every filter, with the events that matched inside it.

    Filters intersect rather than union: adding a term narrows. Each predicate
    produces a set of unit ids and they are intersected in Python, because at
    this corpus size the sets are small and a five-way join built by string
    concatenation is the thing that goes subtly wrong in a year.
    """
    conn.row_factory = sqlite3.Row
    if spec.include_hidden:
        show_hidden(conn)
    result = QueryResult(coverage=coverage(conn))
    statements = _has_record_roles(conn)
    edited_documents = _edited_documents(conn)
    transcribed_documents = _transcribed_documents(conn)
    mixed_documents = _mixed_documents(conn)

    # Unit-level filters, kept apart from the record-level ones: what they
    # select is the scope every record denominator below is counted in.
    selections: list[set[int]] = []
    for value in spec.person:
        selections.append(_units_for_person(conn, value, result.notes))
    for value in spec.sender:
        selections.append(_units_for_role(conn, value, "sender"))
    for value in spec.recipient:
        selections.append(_units_for_role(conn, value, "recipient"))
    roles = _role_filters(conn, spec, result.notes) if statements else {}
    if spec.source_kinds:
        selections.append(_units_for_source_kinds(conn, spec.source_kinds))
    if spec.registers:
        selections.append(_units_for_registers(conn, spec.registers))
    if spec.says_attached:
        result.attachments = _attachment_audit(conn)
        _note_attachment_denominator(result)
        selections.append(_units_says_attached(conn))
    unit_scope = set.intersection(*selections) if selections else None
    text_rows = (
        _text_rows(conn, spec, roles, result.notes, statements=statements)
        if spec.text
        else None
    )
    # With --text and a role or said-at filter the text rows answer who said it
    # (decision 3a): the record side asks only what records alone can answer.
    # With a record-only filter too the text rows are records satisfying every
    # filter, and the record side asks the whole question again: never wider.
    record_spec = (
        _without_row_filters(spec)
        if _asks_rows(spec) and not _records_alone(spec)
        else spec
    )
    # Every record denominator below is counted in this scope; when the text
    # rows carry the role filter, over the records that hold the text instead
    # (the text alone: each denominator adds the filters it counts beside it).
    counted_text = (
        text_rows.holds_text if text_rows is not None and _asks_rows(spec) else None
    )
    scope = unit_scope
    if text_rows is not None:
        selections.append(set(text_rows.units))
        if counted_text is None:
            scope = set(text_rows.units) if scope is None else scope & text_rows.units
    from_events = _units_for_events(conn, record_spec, roles, statements=statements)
    if from_events is not None:
        if record_spec.reaches_recordless_units:
            # A unit with no record has no record to fail these filters on.
            from_events |= _recordless_units(conn, record_spec)
        selections.append(from_events)

    if selections:
        matched = set.intersection(*selections)
    else:
        matched = {int(r[0]) for r in conn.execute("SELECT id FROM units").fetchall()}

    if spec.uses_roles or spec.uses_said_at:
        _note_unstated(conn, result, statements)
    if statements:
        for flag in ROLE_FILTERS:
            if getattr(spec, flag):
                result.role_coverage[flag] = _role_coverage(
                    conn, spec, roles, flag, scope, counted_text
                )
        if spec.uses_said_at:
            result.said_at_unknown = _count_said_at_unknown(
                conn, spec, roles, scope, counted_text
            )
            if result.said_at_unknown:
                result.notes.append(
                    f"{result.said_at_unknown} record(s) in scope have no known said_at - "
                    "nothing states when they were said - and cannot match "
                    "--said-since or --said-until."
                )
        if text_rows is not None and text_rows.said_at_unknown is not None:
            result.passages_said_at_unknown = count_in(
                conn,
                None if unit_scope is None else sorted(unit_scope),
                *text_rows.said_at_unknown,
            )
            if result.passages_said_at_unknown:
                result.notes.append(
                    f"{result.passages_said_at_unknown} passage(s) holding the text have no "
                    "known said_at - a forward whose original time is unknown, an attachment's "
                    "or a document's text - and cannot match --said-since or --said-until."
                )
        if not spec.with_quoted_copies:
            result.quoted_copies_hidden = _count_quoted_copies(
                conn, spec, roles, scope, counted_text
            )
            if result.quoted_copies_hidden:
                result.notes.append(
                    f"{result.quoted_copies_hidden} record(s) are copies of a statement "
                    "whose original message is in the archive, quoted or read from the "
                    "same attachment, and are listed there rather than here. "
                    "--with-quoted-copies shows them."
                )

    obligations: dict[int, _Obligation] = {}
    if spec.unanswered:
        _note_absence_denominator(conn, result)
        in_scope = scope
        if text_rows is not None:
            in_scope = (
                set(text_rows.units) if scope is None else scope & text_rows.units
            )
        obligations = _obligations_in_scope(
            conn, spec, roles, in_scope, statements=statements
        )
        _tally_obligations(result, obligations)
        result.refused = _refused_hits(
            conn, spec, obligations, edited_documents, statements=statements
        )
        if result.refused:
            result.notes.append(
                f"{len(result.refused)} obligation(s) were refused: closed, and not "
                "counted as answered. Each is reported under Refused with what refused it."
            )
    elif spec.grade or spec.as_of:
        result.notes.append(
            "--grade and --as-of apply to --unanswered; this query did not filter by them."
        )

    if spec.unanswered and spec.as_of and parse_date(spec.as_of) is None:
        result.notes.append(
            f"--as-of {spec.as_of!r} is not a readable date, so nothing was marked overdue."
        )

    if spec.uses_dates:
        _note_undated(conn, result)

    if text_rows is not None:
        _count_text_passages(conn, result, text_rows, matched, unit_scope, spec)
    elif spec.by_relevance:
        result.notes.append(
            "--by-relevance orders what --text found; without --text it was ignored."
        )
    if text_rows is None and spec.letters_only:
        result.notes.append(
            "--letters-only lists what --text found inside longer words; without --text it was ignored."
        )
    if text_rows is None and spec.synonyms:
        result.notes.append(
            "--synonyms searches the typed words' synonyms; without --text it was ignored."
        )
    if text_rows is None and spec.forms:
        result.notes.append(
            "--forms searches the other forms of the typed words; without --text it was ignored."
        )

    # The same note can come from two flags naming one string (--person Anna
    # --said-by Anna); it is one fact, said once.
    result.notes = list(dict.fromkeys(result.notes))
    result.matched_units = len(matched)
    if not matched:
        return result

    # Newest first by the instant, not by the digits of each sender's clock
    # (DECISIONS #32); a unit with no readable time still comes last.
    order = conn.execute(
        """
        SELECT id, path, date, date_original, subject, source_kind, gist, conversation,
               attachment_claim FROM units
        WHERE id IN (SELECT value FROM json_each(?))
        ORDER BY COALESCE(instant, '') DESC, path DESC
        """,
        (json.dumps(sorted(matched)),),
    ).fetchall()
    zone = index_zone(conn)
    if text_rows is not None and spec.by_relevance:
        order = _by_relevance(conn, result, text_rows, order)
    if text_rows is not None and (
        text_rows.synonym_only_units or text_rows.form_only_units
    ):
        # A unit only a synonym or another form found never pushes one the typed word found off a page.
        added = text_rows.synonym_only_units | text_rows.form_only_units
        order = sorted(order, key=lambda row: int(row["id"]) in added)

    where, params = _event_clauses(spec, roles, shown=True, statements=statements)
    # Under a unit, only the records that hold the text and satisfy the filters
    # themselves; read from the ids found once, not by a full-text match per unit.
    listed_only = text_rows.record_ids if counted_text is not None else None
    # Within a unit by the record's own date; an undated one by when it was
    # said, so it keeps its place in time instead of sorting first.
    order_by = (
        "COALESCE(date_filed, (SELECT s.said_at FROM statements s "
        "WHERE s.record_kind = 'event' AND s.record_id = events.id), ''), ordinal"
        if statements
        else "COALESCE(date_filed, ''), ordinal"
    )
    with_records = {
        int(r[0])
        for r in conn.execute(
            "SELECT DISTINCT unit_id FROM events WHERE unit_id IN (SELECT value FROM json_each(?))",
            (json.dumps(sorted(matched)),),
        )
    }
    uncertain_by_unit: dict[int, str] = {}
    if spec.unanswered:
        uncertain_by_unit = {
            int(uid): reason
            for uid, reason in conn.execute(
                "SELECT unit_id, uncertain_because FROM threads WHERE uncertain_because <> ''"
            )
        }
    offset = spec.offset if spec.offset > 0 else 0
    position = -1
    shown_ids: list[int] = []
    for row in order:
        position += 1
        events = conn.execute(
            "SELECT * FROM events WHERE unit_id = ?"
            + (f" AND {where}" if where else "")
            + f" ORDER BY {order_by}",
            [row["id"], *params],
        ).fetchall()
        shown = position >= offset and len(result.units) < spec.limit
        hits: list[EventHit] = []
        located: list[tuple[int, EventHit]] = []
        if listed_only is not None:
            events = [e for e in events if int(e["id"]) in listed_only]
        for e in events:
            hit = _event_hit(e, spec, edited_documents)
            hit.from_transcript = (
                _column(e, "document_id", None) in transcribed_documents
            )
            hit.may_be_transcript = _column(e, "document_id", None) in mixed_documents
            hit.uncertain_because = uncertain_by_unit.get(int(row["id"]), "")
            hit.overdue = spec.unanswered and _is_overdue(hit.date_filed, spec.as_of)
            obligation = obligations.get(int(e["id"]))
            if obligation is not None:
                hit.candidates = list(obligation.candidates)
                hit.notes = list(obligation.notes)
            if hit.uncertain_because:
                result.uncertain += 1
            if hit.overdue:
                result.overdue += 1
            hits.append(hit)
            located.append((int(e["id"]), hit))
        result.matched_events += len(hits)
        by_send_date = spec.uses_dates and not any(hit.date_filed for hit in hits)
        result.matched_by_send_date += by_send_date
        if shown:
            if statements:
                _attach_statements(conn, located, zone)
            unit_id = int(row["id"])
            original = row["date_original"] or ""
            result.units.append(
                UnitHit(
                    path=row["path"],
                    date=row["date"] or "",
                    subject=row["subject"] or "",
                    source_kind=row["source_kind"],
                    gist=row["gist"] or "",
                    conversation=row["conversation"] or "",
                    date_original=original,
                    date_shown=time_frame.shown(original, zone) if original else "",
                    sent_as=_sent_as(original, zone),
                    events=hits,
                    attachment_claim=(
                        row["attachment_claim"] if spec.says_attached else ""
                    ),
                    participants=_participants_for_unit(conn, unit_id),
                    thread_mates=thread_mates(conn, row["path"]),
                    matched_by_send_date=by_send_date,
                    no_records=unit_id not in with_records,
                )
            )
            shown_ids.append(unit_id)
    result.shown_units = len(result.units)
    if text_rows is not None:
        found = shown_passages(
            conn,
            shown_ids,
            *text_rows.passages,
            most=max(0, spec.passages),
            query=text_rows.match.query,
            zone=zone,
            inside_words=not text_rows.match.fts,
        )
        weaker = _shown_inside(conn, result, spec, text_rows, shown_ids, zone)
        synonymous = _shown_synonyms(conn, spec, text_rows, shown_ids, zone)
        formy = _shown_forms(conn, spec, text_rows, shown_ids, zone)
        _name_units_found_only_by_letters(
            conn, result, list(zip(shown_ids, result.units))
        )
        _name_units_found_only_by_synonym(
            conn, text_rows, list(zip(shown_ids, result.units))
        )
        _name_units_found_only_by_form(
            conn, text_rows, list(zip(shown_ids, result.units))
        )
        for unit_id, unit in zip(shown_ids, result.units):
            # --passages N is the total under a unit: the first pass's rows, then
            # the weaker ones, then the synonyms', then the other forms', while room remains.
            first = found.get(unit_id, [])
            room = max(0, spec.passages) - len(first)
            unit.passages = (
                first
                + (
                    weaker.get(unit_id, [])
                    + synonymous.get(unit_id, [])
                    + formy.get(unit_id, [])
                )[:room]
            )
    if result.matched_by_send_date:
        result.notes.append(
            f"{result.matched_by_send_date} unit(s) hold no dated record and were matched "
            "by their send date, not by a record's own date."
        )
    if not spec.include_hidden:
        result.hidden_left_out = _count_hidden(conn, matched)
        if result.hidden_left_out:
            result.notes.append(
                f"{result.hidden_left_out} record(s) in these units were hidden by a "
                "correction and are left out. --include-hidden shows them."
            )
    return result


def _event_hit(e: sqlite3.Row, spec: QuerySpec, edited_documents: set[int]) -> EventHit:
    """One `events` row as a hit, without what only the listing knows (uncertain, overdue)."""
    return EventHit(
        date=e["date"] or "",
        kind=e["kind"],
        subtype=e["subtype"],
        description=e["description"],
        amount=e["amount"],
        currency=e["currency"],
        verified=bool(e["verified"]),
        source_file=e["source_file"],
        grade=grade_for(
            bool(e["verified"]),
            float(e["overlap"]),
            spec.near_miss_threshold,
            verification_reason=e["verification_reason"],
        ).value,
        ordinal=int(e["ordinal"]),
        quote=e["quote"] or "",
        review=_column(e, "review"),
        review_was=_json_object(_column(e, "review_was")),
        from_edited_text=_column(e, "document_id", None) in edited_documents,
        date_filed=e["date_filed"] or "",
        date_check=e["date_check"] or "",
        date_problem=date_problem(e["date"], e["date_check"] or ""),
        owner_side=str(_column(e, "owner_side") or ""),
    )


def _refused_hits(
    conn: sqlite3.Connection,
    spec: QuerySpec,
    obligations: Mapping[int, _Obligation],
    edited_documents: set[int],
    *,
    statements: bool = True,
) -> list[RefusedHit]:
    """The refused obligations in scope, newest unit first, as the list orders units.

    All of them, not a page: until module 9 a refusal comes only from the
    owner's note or from `relate`, so there are few, and each is a thing to act on.
    """
    refused = {
        event_id: obligation.closed_by
        for event_id, obligation in obligations.items()
        if obligation.closed_by is not None
        and obligation.closed_by.outcome == OUTCOME_REFUSED
    }
    if not refused:
        return []
    found: list[tuple[str, str, int, RefusedHit, int]] = []
    for chunk in _chunks(sorted(refused)):
        for e in conn.execute(
            f"""
            SELECT events.*, u.path AS unit_path, u.date AS unit_date,
                   u.source_kind AS unit_source_kind, COALESCE(u.instant, '') AS unit_instant
            FROM events JOIN units u ON u.id = events.unit_id
            WHERE events.id IN ({",".join("?" * len(chunk))})
            """,
            chunk,
        ):
            hit = _event_hit(e, spec, edited_documents)
            hit.closed_by = refused[int(e["id"])]
            item = RefusedHit(
                path=e["unit_path"],
                date=e["unit_date"] or "",
                source_kind=e["unit_source_kind"],
                hit=hit,
            )
            found.append(
                (e["unit_instant"], e["unit_path"], -hit.ordinal, item, int(e["id"]))
            )
    found.sort(key=lambda entry: entry[:3], reverse=True)
    if statements:
        _attach_statements(
            conn, [(entry[4], entry[3].hit) for entry in found], index_zone(conn)
        )
    return [entry[3] for entry in found]


def _count_hidden(conn: sqlite3.Connection, unit_ids: set[int]) -> int:
    """Events a correction hid in these units; 0 on an index without the table."""
    if not unit_ids:
        return 0
    try:
        return int(
            conn.execute(
                f"SELECT count(*) FROM main.all_events WHERE review = 'hidden' "
                f"AND unit_id IN ({','.join('?' * len(unit_ids))})",
                sorted(unit_ids),
            ).fetchone()[0]
        )
    except sqlite3.OperationalError:
        return 0


def _sent_as(original: str, zone: str) -> str:
    """The sender's own clock, to the minute, only where it differs from the zone's."""
    if not original or not time_frame.stated_offset_differs(original, zone):
        return ""
    moment = time_frame.parse(original, zone)
    if moment is None:
        return ""
    return f"{moment:%Y-%m-%d %H:%M} {time_frame.offset_text(moment)}"


def _amount(hit: EventHit) -> str:
    if hit.amount is None:
        return ""
    return f"{hit.currency} {hit.amount:,.2f}".strip()


#: Why a party names no one person, as a reader is told it.
_UNRESOLVED_WORDS = {"ambiguous": "ambiguous", "shared": "shared name"}


def _parties_text(parties: Sequence[PartyHit], most: int = 4) -> str:
    """``Anna Beispiel, Bob [headers]``: names, each run sharing one bracket of how known.

    A resolved party is shown by its person's name; any other by the string as
    stated, with why it names no one person. Past ``most`` names the rest are
    counted, so a chat with forty members stays one line.
    """
    seen: set[tuple[str, str]] = set()
    groups: list[tuple[str, list[str]]] = []
    for party in parties:
        label = party.person or party.value or "unknown"
        how = [party.evidence or "unknown"]
        if not party.resolved:
            how.append(_UNRESOLVED_WORDS.get(party.resolution, "unresolved"))
        if party.disputed:
            how.append("disputed")
        bracket = ", ".join(how)
        if (label, bracket) in seen:
            continue
        seen.add((label, bracket))
        if groups and groups[-1][0] == bracket:
            groups[-1][1].append(label)
        else:
            groups.append((bracket, [label]))
    total = sum(len(labels) for _, labels in groups)
    parts: list[str] = []
    left = most
    for bracket, labels in groups:
        if left <= 0:
            break
        parts.append(f"{', '.join(labels[:left])} [{bracket}]")
        left -= len(labels)
    text = ", ".join(parts)
    if total > most:
        text += f" and {total - most} more"
    return text


def _who_line(hit: EventHit | PassageHit) -> str:
    """Who said a record or a passage, to whom and when, and how each was known: one line."""
    reason = f" ({hit.location})" if hit.location in _UNLOCATED else ""
    said_by = f"by {_parties_text(hit.party('speaker')) or 'unknown' + reason}"
    if hit.party("signer"):
        said_by += f", signed {_parties_text(hit.party('signer'))}"
    # A web page is addressed to the public, which is not unknown; the
    # workshop and render say the same.
    nobody = "the public" if hit.span_kind == "page" else "unknown"
    segments = [said_by, f"to {_parties_text(hit.party('addressee')) or nobody}"]
    if hit.said_at_shown:
        evidence = f" [{hit.said_at_evidence}]" if hit.said_at_evidence else ""
        segments.append(f"{hit.said_at_shown}{evidence}")
    elif hit.said_at_original:
        # What the source wrote, when it was not a date this archive can read.
        segments.append(f'when unknown ("{hit.said_at_original[:40]}")')
    else:
        segments.append("when unknown")
    if hit.party("passed_on_by"):
        segments.append(f"passed on by {_parties_text(hit.party('passed_on_by'))}")
    if hit.copy_of and hit.span_kind != "quoted":
        segments.append(f"copy of {hit.copy_of}, read from the same attachment")
    elif hit.copy_of:
        segments.append(f"quoted copy of {hit.copy_of}")
    elif hit.quoted_from:
        segments.append(f"quoted from {hit.quoted_from}")
    elif hit.span_kind == "quoted":
        segments.append("from quoted history")
    return " · ".join(segments)


def _role_coverage_line(flag: str, found: RoleCoverage) -> str:
    name = "--" + flag.replace("_", "-")
    return (
        f"{name}: {found.resolved} of {found.records} record(s) in scope name a resolved "
        f"person as {_ROLE_NOUNS[flag]}; {found.unreachable} cannot match a person: "
        f"{found.unknown} unknown (nothing states one), {found.unresolved} unresolved, "
        f"{found.ambiguous} ambiguous, {found.shared} naming an organisation or role."
    )


def _people_line(c: Coverage) -> str:
    """How much of the corpus a person query can reach: printed with every answer, empty too."""
    share = 100.0 * c.resolved / c.mentions if c.mentions else 0.0
    return (
        f"People: {c.resolved} of {c.mentions} name mentions resolved ({share:.1f}%); "
        f"{c.ambiguous} ambiguous, {c.shared} naming an organisation or role, "
        f"{c.unresolved} unresolved and unreachable by this query."
    )


def render_text(result: QueryResult, spec: QuerySpec, width: int = 96) -> str:
    if not result.matched_units:
        if spec.unanswered:
            grade = VerificationGrade.coerce(spec.grade or "verified").value
            lines = [
                f"Nothing matched at grade {grade}.",
                "(Nothing here means nothing at this grade went unanswered - "
                "lower --grade to include records whose quote could not be confirmed.)",
            ]
        elif spec.says_attached:
            lines = [
                "Nothing matched.",
                "(Nothing here means no unit that recorded an attachments list claims "
                "an attachment the list does not hold.)",
            ]
        else:
            lines = ["Nothing matched."]
        # A filter that found nothing says what it could not look at: "no one
        # said this" and "this person was never resolved" read the same
        # otherwise (bug 113).
        if spec.uses_mentions:
            lines.append(_people_line(result.coverage))
        lines += [
            _role_coverage_line(flag, found)
            for flag, found in result.role_coverage.items()
        ]
        if result.refused:
            lines += [""] + _refused_lines(result, width)
        return "\n".join(lines + [""] + [f"note: {n}" for n in result.notes]).rstrip()

    lines: list[str] = []
    for unit in result.units:
        head = f"{unit.date[:10] or '(undated)':<12} {unit.source_kind:<9} {unit.path}"
        lines.append(head)
        if unit.sent_as:
            # The day above is the archive's; this is what the message itself said.
            lines.append(f"             sent {unit.sent_as} by the sender's clock")
        if unit.subject:
            lines.append(f"             {unit.subject[: width - 13]}")
        if unit.attachment_claim:
            lines.append(
                f'             claims: "{unit.attachment_claim}" - nothing recorded'
            )
        if unit.matched_by_send_date:
            lines.append(
                "             matched by its send date: no record in it is dated"
            )
        if unit.found_only_by_letters:
            lines.append(
                "             found only inside a longer word, by letters: "
                + ", ".join(unit.found_only_by_letters)
            )
        if unit.found_only_by_synonym and unit.found_only_by_form:
            # Found by both: neither "only" is true of one alone.
            lines.append(
                "             found only by a synonym and by another form: "
                + synonym_hits.pair_names(unit.found_only_by_synonym)
                + "; "
                + form_hits.pair_names(unit.found_only_by_form)
            )
        elif unit.found_only_by_synonym:
            lines.append(
                "             found only by a synonym: "
                + synonym_hits.pair_names(unit.found_only_by_synonym)
            )
        elif unit.found_only_by_form:
            lines.append(
                "             found only by another form: "
                + form_hits.pair_names(unit.found_only_by_form)
            )
        if spec.verified_only and unit.no_records:
            # Kept: --verified-only narrows records, and this hit has none.
            lines.append("             no records: found by its own text or metadata")
        for hit in unit.events:
            # An unverified record is shown and marked. Dropping it would make
            # the corpus look emptier than it is.
            mark = " " if hit.verified else "~"
            label = hit.subtype if hit.kind == "other" and hit.subtype else hit.kind
            money = _amount(hit)
            body = f"{hit.description} ({money})" if money else hit.description
            extra = ""
            if spec.unanswered:
                if hit.uncertain_because:
                    extra += "  ⚠️ uncertain"
                if hit.overdue:
                    extra += "  ⏰ overdue"
                if hit.owner_side in OWNER_SIDE_WORDS:
                    extra += f"  · {OWNER_SIDE_WORDS[hit.owner_side]}"
                if hit.possibly_answered:
                    extra += "  · possibly answered"
            lines.append(
                f"  {mark} {hit.date[:10] or '?':<10} {label:<11} {body[: width - 28]}{extra}"
            )
            if hit.date_problem:
                lines.append(
                    f"             {date_problem_text(hit.date, hit.date_problem)}"
                )
            # Only where the index states it: an index built before records had
            # roles prints what it always printed.
            if hit.location or hit.roles:
                lines.append(f"             {_who_line(hit)}")
            if hit.party("about"):
                lines.append(f"             about {_parties_text(hit.party('about'))}")
            if spec.uses_roles and hit.quote:
                quote = " ".join(hit.quote.split())
                lines.append(f'             "{quote[: width - 28]}"')
            if spec.unanswered and hit.uncertain_because:
                lines.append(f"             {hit.uncertain_because}")
            for candidate in hit.candidates:
                lines.append(
                    f"             candidate, not adjudicated: {_record_ref_text(candidate, width)}"
                )
            for written in hit.notes:
                lines.append(f"             {_note_text(written)} - outcome not stated")
            marks = _review_marks(hit)
            if marks:
                lines.append(f"             {marks[: width - 13]}")
        weaker_heading: str | None = None
        for passage in unit.passages:
            if passage.by_synonym:
                shown_heading = (
                    synonym_hits.heading(passage.synonyms)
                    if passage.synonyms
                    else "by a synonym"
                )
            elif passage.by_form:
                shown_heading = (
                    form_hits.heading(passage.forms)
                    if passage.forms
                    else "by another form"
                )
            elif passage.inside_word:
                shown_heading = _INSIDE_HEADINGS[passage.inside_kind]
            else:
                shown_heading = None
            if shown_heading is not None and shown_heading != weaker_heading:
                lines.append(f"  {shown_heading}:")
                weaker_heading = shown_heading
            lines.append(
                f"  » {passage.file} · {_who_line(passage)}{_passage_marks(passage)}"
            )
            lines.append(f'    "{marked(passage.snippet, passage.highlights)}"')
        lines.append("")

    if result.refused:
        lines += _refused_lines(result, width) + [""]

    summary = f"{result.matched_units} unit(s) matched"
    if result.shown_units < result.matched_units:
        paging = f"--limit {spec.limit}"
        if spec.offset:
            paging += f", --offset {spec.offset}"
        summary += f", {result.shown_units} shown ({paging})"
    summary += f" · {result.matched_events} record(s)"
    if spec.text:
        summary += f" · {result.matched_passages} passage(s)"
        if result.inside_split is not None:
            for count, words in (
                (result.matched_passages_as_part, "as a compound part"),
                (
                    result.matched_passages_by_letters_only,
                    "inside a longer word by letters only",
                ),
            ):
                if count:
                    summary += f" + {count} {words}"
        elif result.matched_passages_inside:
            summary += f" + {result.matched_passages_inside} inside a longer word"
        if result.matched_passages_by_synonym:
            summary += f" + {result.matched_passages_by_synonym} by a synonym"
        if result.matched_passages_by_form:
            summary += f" + {result.matched_passages_by_form} by another form"
        if result.matched_passages_in_synonym_and_form_lists:
            summary += (
                f" ({result.matched_passages_in_synonym_and_form_lists} of them in both the synonym list "
                "and the forms list, counted in each)"
            )
        honesty = [
            f"{count} {words}"
            for count, words in (
                (result.passage_copies_hidden, "quoted copies hidden"),
                (result.passages_speaker_unknown, "with no known speaker"),
                (
                    result.passages_suspect,
                    "from a transcript flagged as possibly not speech",
                ),
                (result.passages_said_at_unknown, "left out with no known said_at"),
            )
            if count
        ]
        if honesty:
            summary += f" ({'; '.join(honesty)})"
    lines.append(summary)
    if spec.text and result.matched_passages_by_letters_only:
        named = ", ".join(
            f"{word} {count}" for word, count in result.letters_only_words
        )
        if result.letters_only_more_words:
            floor = "at least " if result.letters_only_more_capped else ""
            named += f" and {floor}{result.letters_only_more_words} more word(s)"
        lines.append(
            f"Inside longer words by letters only, {result.matched_passages_by_letters_only} "
            f"passage(s): {named}."
            + ("" if spec.letters_only else " --letters-only lists them.")
        )
    if spec.text and spec.synonyms and result.synonym_counts is not None:
        lines += _synonym_lines(result)
    if spec.text and spec.forms and result.form_counts is not None:
        lines += _form_lines(result)
    if spec.says_attached:
        audit = result.attachments
        lines.append(
            f"Of {audit.recorded} unit(s) that recorded an attachments list, "
            f"{audit.findings} unit(s) claim a file the list does not hold "
            f"({audit.unknown} more recorded no list and cannot say)."
        )
    if spec.unanswered and spec.as_of:
        lines.append(
            f"Of those, already past their own date as of {spec.as_of}: {result.overdue}"
        )
    if spec.unanswered and result.uncertain:
        lines.append(
            f"{result.uncertain} marked uncertain because the thread graph is incomplete."
        )
    if any(not hit.verified for unit in result.units for hit in unit.events) or any(
        not item.hit.verified for item in result.refused
    ):
        lines.append(
            "~ marks a record whose quote did not verify. --verified-only excludes them."
        )

    if spec.uses_mentions:
        lines.append(_people_line(result.coverage))
    for flag, found in result.role_coverage.items():
        lines.append(_role_coverage_line(flag, found))
    for note in result.notes:
        lines.append(f"note: {note}")
    return "\n".join(lines).rstrip()


def _synonym_lines(result: QueryResult) -> list[str]:
    """The synonym list's count, each synonym's share, and what an earlier list already shows."""
    lines: list[str] = []
    counts = result.synonym_counts
    new = result.matched_passages_by_synonym
    above = result.matched_passages_synonym_listed_above
    if new:
        named = ", ".join(
            f"{written} (for {of}) {number}"
            for of, written, number in counts.by_synonym
        )
        overlap = sum(number for _, _, number in counts.by_synonym) > new
        lines.append(
            f"By a synonym, {new} passage(s): {named}."
            + (
                " (a passage holding more than one is counted under each)"
                if overlap
                else ""
            )
        )
    if above:
        lead = "" if new else "By a synonym, none that no earlier list holds. "
        more = "more " if new else ""
        lines.append(
            f"{lead}{above} {more}passage(s) holding a synonym are already listed above, in the list of "
            "words found inside longer words, and not repeated."
        )
    return lines


def _form_lines(result: QueryResult) -> list[str]:
    """The other-forms list's count, each form's share, and what an earlier list already shows."""
    lines: list[str] = []
    counts = result.form_counts
    new = result.matched_passages_by_form
    above = result.matched_passages_form_listed_above
    if new:
        by_name = {
            (form.of, form.written): form for form in result.form_rows.expansion.used
        }
        named = ", ".join(
            f"{by_name[(of, written)].label} {number}"
            for of, written, number in counts.by_synonym
        )
        overlap = sum(number for _, _, number in counts.by_synonym) > new
        lines.append(
            f"By another form, {new} passage(s): {named}."
            + (
                " (a passage holding more than one is counted under each)"
                if overlap
                else ""
            )
        )
    if above:
        lead = "" if new else "By another form, none that no earlier list holds. "
        more = "more " if new else ""
        lines.append(
            f"{lead}{above} {more}passage(s) holding another form are already listed above, in the list of "
            "words found inside longer words, and not repeated."
        )
    return lines


#: Where a refusal was found, by the derivation of the relation that carries it.
_REFUSED_WORDS = {
    DERIVATION_REPLY: "refused in a reply",
    DERIVATION_MODEL: "refused, `relate` judged",
}


def _record_ref_text(ref: RecordRef, width: int) -> str:
    """``<unit path>#<ordinal> kind "description" (detail)``, the description cut to fit."""
    head = f"{ref.record} {ref.label} "
    tail = f" ({ref.detail})" if ref.detail else ""
    room = max(width - 13 - 28 - len(head) - len(tail), 24)
    description = " ".join(ref.description.split())
    if len(description) > room:
        description = description[: room - 3] + "..."
    return f'{head}"{description}"{tail}'


def _note_text(written: NoteHit) -> str:
    """``note (on, medium): "text"``, whole: the owner's words are what an outcome is judged from."""
    when = ", ".join(value for value in (written.on, written.medium) if value)
    head = f"note ({when}): " if when else "note: "
    return f'{head}"{" ".join(written.note.split())}"'


def _closed_by_text(closed: ClosedBy, width: int) -> str:
    """What refused an obligation: the owner's note, or the record a closing relation names."""
    if closed.note is not None:
        return f"refused in an off-channel {_note_text(closed.note)}"
    words = _REFUSED_WORDS.get(closed.derivation, f"refused ({closed.derivation})")
    if closed.record is None:
        return words
    return f"{words}: {_record_ref_text(closed.record, width)}"


def _refused_lines(result: QueryResult, width: int) -> list[str]:
    """Refused obligations, apart from the list: closed, and never answered."""
    lines = [
        f"Refused - closed by a refusal, not answered: {len(result.refused)} obligation(s)"
    ]
    for item in result.refused:
        hit = item.hit
        lines.append(
            f"{item.date[:10] or '(undated)':<12} {item.source_kind:<9} {item.path}"
        )
        mark = " " if hit.verified else "~"
        label = hit.subtype if hit.kind == "other" and hit.subtype else hit.kind
        money = _amount(hit)
        body = f"{hit.description} ({money})" if money else hit.description
        lines.append(
            f"  {mark} {hit.date[:10] or '?':<10} {label:<11} {body[: width - 28]}"
        )
        if hit.location or hit.roles:
            lines.append(f"             {_who_line(hit)}")
        if hit.closed_by is not None:
            lines.append(f"             {_closed_by_text(hit.closed_by, width)}")
    return lines


def _review_marks(hit: EventHit) -> str:
    """What a human did to this record, and whether its text was corrected by hand."""
    marks: list[str] = []
    if hit.review == "hidden":
        marks.append("hidden by review")
    elif hit.review == "added":
        marks.append("added by review")
    elif hit.review == "amended":
        was = "; ".join(
            f"{name} {', '.join(map(str, value)) if isinstance(value, list) else value}"
            for name, value in sorted(hit.review_was.items())
        )
        marks.append(f"amended by review (was: {was})" if was else "amended by review")
    if hit.from_edited_text:
        marks.append("from hand-corrected text")
    if hit.from_transcript:
        marks.append("from a transcript")
    elif hit.may_be_transcript:
        marks.append("may be from a transcript")
    return " · ".join(marks)


def _passage_marks(passage: PassageHit) -> str:
    """`` · from a transcript`` (and `` · possibly not speech``) after a passage's who-line."""
    marks = []
    if passage.from_edited_text:
        marks.append("from hand-corrected text")
    if passage.from_transcript:
        marks.append("from a transcript")
        if passage.suspect:
            marks.append("possibly not speech")
    elif passage.may_be_transcript:
        marks.append("may be from a transcript")
    return "".join(f" · {mark}" for mark in marks)


def _roles_json(hit: EventHit) -> dict[str, list[dict]]:
    """Every role, the five a hit knows always present, any other kept under its own name."""
    names = list(HIT_ROLES) + [role for role in hit.roles if role not in HIT_ROLES]
    return {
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
        for role in names
    }


def _record_ref_json(ref: RecordRef) -> dict:
    return {
        "record": ref.record,
        "path": ref.path,
        "ordinal": ref.ordinal,
        "kind": ref.kind,
        "subtype": ref.subtype,
        "description": ref.description,
        "date": ref.date,
        "detail": ref.detail,
    }


def _note_json(written: NoteHit) -> dict:
    return {
        "note": written.note,
        "on": written.on,
        "medium": written.medium,
        "outcome": written.outcome,
        "created_at": written.created_at,
    }


def _closed_by_json(closed: ClosedBy | None) -> dict | None:
    if closed is None:
        return None
    payload: dict = {"source": closed.source, "outcome": closed.outcome}
    if closed.note is not None:
        payload["note"] = _note_json(closed.note)
    if closed.record is not None:
        payload.update(_record_ref_json(closed.record))
        payload["derivation"] = closed.derivation
    return payload


def _record_json(hit: EventHit, spec: QuerySpec) -> dict:
    record = {
        "date": hit.date,
        "date_filed": hit.date_filed,
        "date_check": hit.date_check,
        "date_problem": hit.date_problem,
        "kind": hit.kind,
        "subtype": hit.subtype,
        "description": hit.description,
        "amount": hit.amount,
        "currency": hit.currency,
        "verified": hit.verified,
        "grade": hit.grade,
        "source": hit.source_file,
        "uncertain_because": hit.uncertain_because,
        "overdue": hit.overdue,
        "ordinal": hit.ordinal,
        "quote": hit.quote,
        "roles": _roles_json(hit),
        "said_at": hit.said_at,
        "said_at_shown": hit.said_at_shown,
        "said_at_original": hit.said_at_original,
        "said_at_precision": hit.said_at_precision,
        "said_at_evidence": hit.said_at_evidence,
        "passed_on_at": hit.passed_on_at,
        "location": hit.location,
        "span_kind": hit.span_kind,
        "quoted_from": hit.quoted_from,
        "quoted_copy": hit.quoted_copy,
        "copy_of": hit.copy_of,
        "review": hit.review,
        "review_was": dict(hit.review_was),
        "from_hand_corrected_text": hit.from_edited_text,
        "from_transcript": hit.from_transcript,
        "may_be_transcript": hit.may_be_transcript,
    }
    if spec.unanswered:
        # Only on an absence answer: elsewhere an empty list would read as
        # "no note, no candidate" for a question that never looked.
        record["possibly_answered"] = hit.possibly_answered
        record["candidates"] = [_record_ref_json(ref) for ref in hit.candidates]
        record["notes"] = [_note_json(written) for written in hit.notes]
        record["outcome"] = hit.closed_by.outcome if hit.closed_by else ""
        record["closed_by"] = _closed_by_json(hit.closed_by)
        # payer | payee | ''; the page says it in the words the text does.
        record["owner_side"] = hit.owner_side
    return record


def render_json(result: QueryResult, spec: QuerySpec) -> dict:
    payload = {
        "matched_units": result.matched_units,
        "shown_units": result.shown_units,
        "matched_records": result.matched_events,
        "offset": spec.offset if spec.offset > 0 else 0,
        "limit": spec.limit,
        "uncertain": result.uncertain,
        "overdue": {"as_of": spec.as_of, "total": result.overdue},
        # Whether a filter went through name mentions, so ``people_coverage``
        # bounds this answer: the text output prints its People line only then.
        "uses_mentions": spec.uses_mentions,
        "people_coverage": {
            "mentions": result.coverage.mentions,
            "resolved": result.coverage.resolved,
            "ambiguous": result.coverage.ambiguous,
            "shared": result.coverage.shared,
            "unresolved": result.coverage.unresolved,
        },
        "notes": list(result.notes),
        "units": [
            {
                "path": unit.path,
                "date": unit.date,
                "date_original": unit.date_original,
                "date_shown": unit.date_shown,
                "subject": unit.subject,
                "source_kind": unit.source_kind,
                "gist": unit.gist,
                "conversation": unit.conversation,
                "attachment_claim": unit.attachment_claim,
                "participants": [
                    {
                        "name": person.name,
                        "address": person.address,
                        "role": person.role,
                    }
                    for person in unit.participants
                ],
                "thread_mates": list(unit.thread_mates),
                "matched_by_send_date": unit.matched_by_send_date,
                "no_records": unit.no_records,
                "records": [_record_json(hit, spec) for hit in unit.events],
                "passages": [passage_json(passage) for passage in unit.passages],
                # Feature 43: only where a word list sorted the second pass.
                **(
                    {"found_only_by_letters": list(unit.found_only_by_letters)}
                    if result.inside_split is not None
                    else {}
                ),
                # Feature 43, module 4: only on a run that asked for synonyms.
                **(
                    {
                        "found_only_by_synonym": [
                            {"of": of, "synonym": written}
                            for of, written in unit.found_only_by_synonym
                        ]
                    }
                    if spec.synonyms and spec.text
                    else {}
                ),
                # Feature 43, module 5: only on a run that asked for other forms.
                **(
                    {
                        "found_only_by_form": [
                            {
                                "form": written,
                                "lemmas": list(lemmas),
                                "is_lemma": is_lemma,
                            }
                            for written, lemmas, is_lemma in unit.found_only_by_form
                        ]
                    }
                    if spec.forms and spec.text
                    else {}
                ),
            }
            for unit in result.units
        ],
        "with_quoted_copies": spec.with_quoted_copies,
        "quoted_copies_hidden": result.quoted_copies_hidden,
        "matched_passages": result.matched_passages,
        "matched_passages_inside_a_longer_word": result.matched_passages_inside,
        "passage_copies_hidden": result.passage_copies_hidden,
        "passages_speaker_unknown": result.passages_speaker_unknown,
        "passages_suspect": result.passages_suspect,
        "passages_said_at_unknown": result.passages_said_at_unknown,
        "include_hidden": spec.include_hidden,
        "hidden_left_out": result.hidden_left_out,
        "matched_by_send_date": result.matched_by_send_date,
    }
    if result.inside_split is not None:
        # Feature 43: only where a word list sorted the second pass; the three keys sum
        # as the first one says.
        payload["matched_passages_inside_a_longer_word_as_a_part"] = (
            result.matched_passages_as_part
        )
        payload["matched_passages_inside_a_longer_word_by_letters_only"] = (
            result.matched_passages_by_letters_only
        )
        payload["inside_by_letters_only_words"] = [
            {"word": word, "passages": count}
            for word, count in result.letters_only_words
        ]
        payload["inside_by_letters_only_more_words"] = result.letters_only_more_words
        payload["inside_by_letters_only_more_words_capped"] = (
            result.letters_only_more_capped
        )
        payload["word_list"] = dict(result.word_list or {})
    if spec.synonyms and spec.text:
        # Module 4: counted apart, never inside the totals above.
        payload["matched_passages_by_synonym"] = result.matched_passages_by_synonym
        payload["matched_passages_by_synonym_listed_above"] = (
            result.matched_passages_synonym_listed_above
        )
        payload["synonyms"] = synonym_hits.report(
            result.synonym_rows, result.synonym_counts
        )
    if spec.forms and spec.text:
        # Module 5: counted apart, never inside the totals above.
        payload["matched_passages_by_form"] = result.matched_passages_by_form
        payload["matched_passages_by_form_listed_above"] = (
            result.matched_passages_form_listed_above
        )
        payload["forms"] = form_hits.report(result.form_rows, result.form_counts)
        if spec.synonyms and result.matched_passages_in_synonym_and_form_lists:
            payload["matched_passages_in_synonym_and_form_lists"] = (
                result.matched_passages_in_synonym_and_form_lists
            )
    if spec.uses_roles:
        payload["role_coverage"] = {
            flag: {
                "records": found.records,
                "resolved": found.resolved,
                "unknown": found.unknown,
                "unresolved": found.unresolved,
                "ambiguous": found.ambiguous,
                "shared": found.shared,
            }
            for flag, found in result.role_coverage.items()
        }
    if spec.uses_said_at:
        payload["said_at_unknown"] = result.said_at_unknown
    if spec.unanswered:
        payload["minimum_grade"] = VerificationGrade.coerce(
            spec.grade or "verified"
        ).value
        payload["off_channel"] = result.off_channel
        payload["answered"] = result.answered
        payload["closed_by_itself"] = result.closed_by_itself
        payload["possibly_answered"] = result.possibly_answered
        payload["outcome_not_stated"] = result.outcome_not_stated
        payload["rejected"] = result.rejected_open
        payload["refused"] = {
            "total": len(result.refused),
            "obligations": [
                {
                    "path": item.path,
                    "date": item.date,
                    "source_kind": item.source_kind,
                    "record": _record_json(item.hit, spec),
                }
                for item in result.refused
            ],
        }
    if spec.says_attached:
        payload["says_attached"] = {
            "units_with_a_recorded_list": result.attachments.recorded,
            "claiming": result.attachments.claiming,
            "findings": result.attachments.findings,
            "unknown": result.attachments.unknown,
        }
    return payload


@dataclass
class UnresolvedGroup:
    """One string the person model could not reach, and why it could not."""

    value: str
    normalised: str
    resolution: str
    mentions: int


@dataclass
class UnresolvedPeople:
    groups: list[UnresolvedGroup] = field(default_factory=list)
    total_groups: int = 0
    shared_mentions: int = 0
    shared_names: int = 0
    notes: list[str] = field(default_factory=list)


def unresolved_people(conn: sqlite3.Connection, spec: QuerySpec) -> UnresolvedPeople:
    """Which strings a person query cannot reach - the names behind the count.

    `index` prints how many mentions went unresolved and never which, because a
    build report is not the place a name belongs. The count alone cannot tell you
    what to do with it: unreachable mentions are either merge-shaped (one actor
    written two ways, which `people.json` can settle by hand) or not people at
    all. So the strings are listed here, where an operator asked for them.

    `shared` is left out on purpose. Those strings name an organisation or a role
    - the demotion `shared_names` records - and merging one into `people.json` as
    a person would write down something untrue. They are counted and explained
    instead of listed as candidates.
    """
    conn.row_factory = sqlite3.Row
    spellings = conn.execute(
        """
        SELECT normalised, resolution, value, count(*) AS mentions
        FROM mentions
        WHERE resolution IN ('unknown', 'ambiguous') AND normalised <> ''
        GROUP BY normalised, resolution, value
        """
    ).fetchall()

    totals: dict[tuple[str, str], int] = {}
    # (count, spelling) per group, so the representative is the commonest
    # spelling with ties broken alphabetically rather than by row order.
    written: dict[tuple[str, str], list[tuple[int, str]]] = {}
    for row in spellings:
        key = (row["normalised"], row["resolution"])
        totals[key] = totals.get(key, 0) + int(row["mentions"])
        written.setdefault(key, []).append((int(row["mentions"]), row["value"]))

    groups = [
        UnresolvedGroup(
            value=sorted(written[key], key=lambda pair: (-pair[0], pair[1]))[0][1],
            normalised=key[0],
            resolution=key[1],
            mentions=count,
        )
        for key, count in totals.items()
    ]
    groups.sort(key=lambda g: (-g.mentions, g.value))

    listing = UnresolvedPeople(total_groups=len(groups))
    listing.groups = groups[: spec.limit] if spec.limit > 0 else groups

    shared = conn.execute(
        "SELECT count(*), count(DISTINCT normalised) FROM mentions WHERE resolution = 'shared'"
    ).fetchone()
    listing.shared_mentions, listing.shared_names = int(shared[0]), int(shared[1])
    if listing.shared_mentions:
        listing.notes.append(
            f"{listing.shared_mentions} mention(s) of {listing.shared_names} further "
            "string(s) resolve to `shared`: they are display names on enough different "
            "addresses to name an organisation or a role. They are not listed, because "
            "merging one as a person would record something untrue - query one of its "
            "addresses instead."
        )
    listing.notes.append(
        "Nothing was written. Draft stubs with `corpus people --draft`, revise, "
        "then rebuild with `corpus index`."
    )
    return listing


def render_unresolved_text(listing: UnresolvedPeople, spec: QuerySpec) -> str:
    if not listing.total_groups:
        lines = ["Every name mention in this index resolves to a person."]
        return "\n".join(lines + [""] + [f"note: {n}" for n in listing.notes]).rstrip()

    lines = [f"{'mentions':>8}  {'reason':<10} string"]
    for group in listing.groups:
        lines.append(f"{group.mentions:>8}  {group.resolution:<10} {group.value}")
    lines.append("")
    summary = f"{listing.total_groups} unresolved string(s)"
    if len(listing.groups) < listing.total_groups:
        summary += f", {len(listing.groups)} shown (--limit {spec.limit})"
    lines.append(summary)
    for note in listing.notes:
        lines.append(f"note: {note}")
    return "\n".join(lines).rstrip()


def render_unresolved_json(listing: UnresolvedPeople) -> dict:
    return {
        "groups": listing.total_groups,
        "shared_excluded": {
            "mentions": listing.shared_mentions,
            "strings": listing.shared_names,
        },
        "unresolved": [
            {
                "value": group.value,
                "normalised": group.normalised,
                "resolution": group.resolution,
                "mentions": group.mentions,
            }
            for group in listing.groups
        ],
        "notes": list(listing.notes),
    }


#: The three flags that each answer a different absence question, with a
#: different denominator. Combining two would print one set of units under both
#: sets of notes, and the reader would have no way to tell which number belonged
#: to which question.
_ABSENCE_FLAGS = ("unanswered", "says_attached", "unresolved_people")


def combination_refusal(spec: QuerySpec) -> str:
    """Why this invocation is two questions, or '' when it is one."""
    asked = [name for name in _ABSENCE_FLAGS if getattr(spec, name)]
    if len(asked) < 2:
        return ""
    flags = " ".join("--" + name.replace("_", "-") for name in asked)
    return (
        f"{flags} are separate questions with separate denominators. "
        "Ask one per invocation."
    )


_QUERY_DATE = re.compile(r"\d{4}(?:-\d{2}(?:-\d{2})?)?")
#: ``--said-since``/``--said-until`` also take a time of day, to the second
#: (``said_bounds``): a chat line is said at a second, not only on a day.
_QUERY_TIME = re.compile(
    r"\d{4}(?:-\d{2}(?:-\d{2}(?:[T ]\d{2}(?::\d{2}(?::\d{2})?)?)?)?)?"
)
_TIME_FLAGS = ("said_since", "said_until")
_DATE_FLAGS = (
    ("since", "--since"),
    ("until", "--until"),
    ("said_since", "--said-since"),
    ("said_until", "--said-until"),
    ("as_of", "--as-of"),
)


def date_refusal(spec: QuerySpec) -> str:
    """Why a date filter is not a date, or '' when each is one (bug 128).

    Dates are compared as text, so ``05.03.2024`` as ``--since`` kept every
    unit and ``2024-02-30`` as ``--until`` kept every unit, without a word.
    ``YYYY``, ``YYYY-MM`` or ``YYYY-MM-DD`` naming a real period is the rule
    ``corpus annotate`` and the Query page (``badQueryDate``) apply.
    """
    for name, flag in _DATE_FLAGS:
        value = str(getattr(spec, name) or "").strip()
        # Second 60 (a leap second, which parse_date allows) is no time a bound can be built from.
        timed = (
            name in _TIME_FLAGS
            and value
            and _QUERY_TIME.fullmatch(value)
            and not value.endswith(":60")
        )
        if timed and parse_date(value) is not None:
            continue
        if name in _TIME_FLAGS and value:
            return (
                f"{flag} {value!r} is not a date or time this archive reads. Write YYYY, "
                "YYYY-MM, YYYY-MM-DD or a time such as 2024-03-05T14:41:30 "
                "(seconds and minutes optional). Nothing was asked."
            )
        if value and (
            _QUERY_DATE.fullmatch(value) is None or parse_date(value) is None
        ):
            return (
                f"{flag} {value!r} is not a date this archive reads. Write YYYY, "
                "YYYY-MM or YYYY-MM-DD (for example 2024-03-05). Nothing was asked."
            )
    return ""


def spec_from_args(args, *, near_miss_threshold: float = 0.8) -> QuerySpec:
    def many(name: str) -> tuple[str, ...]:
        return tuple(getattr(args, name, None) or ())

    return QuerySpec(
        person=many("person"),
        sender=many("sender"),
        recipient=many("recipient"),
        said_by=many("said_by"),
        said_to=many("said_to"),
        about=many("about"),
        text=str(getattr(args, "text", "") or ""),
        kinds=many("kinds"),
        since=str(getattr(args, "since", "") or ""),
        until=str(getattr(args, "until", "") or ""),
        said_since=str(getattr(args, "said_since", "") or ""),
        said_until=str(getattr(args, "said_until", "") or ""),
        source_kinds=many("source_kinds"),
        registers=many("registers"),
        date_checks=many("date_checks"),
        verified_only=bool(getattr(args, "verified_only", False)),
        with_quoted_copies=bool(getattr(args, "with_quoted_copies", False)),
        unanswered=bool(getattr(args, "unanswered", False)),
        says_attached=bool(getattr(args, "says_attached", False)),
        unresolved_people=bool(getattr(args, "unresolved_people", False)),
        grade=str(getattr(args, "grade", "") or ""),
        as_of=str(getattr(args, "as_of", "") or ""),
        near_miss_threshold=float(near_miss_threshold),
        limit=int(getattr(args, "limit", 25) or 25),
        offset=max(0, int(getattr(args, "offset", 0) or 0)),
        include_hidden=bool(getattr(args, "include_hidden", False)),
        passages=_passages_shown(getattr(args, "passages", None)),
        by_relevance=bool(getattr(args, "by_relevance", False)),
        letters_only=bool(getattr(args, "letters_only", False)),
        synonyms=bool(getattr(args, "synonyms", False)),
        forms=bool(getattr(args, "forms", False)),
    )


def _passages_shown(value) -> int:
    """``--passages``: how many to show under a unit; absent is the default, never below 0."""
    return QuerySpec.passages if value is None else max(0, int(value))


def open_index(archive_root, *, quiet: bool = False) -> sqlite3.Connection | None:
    """The index, or None with a printed reason. Never builds one as a side effect.

    Refusing rather than rebuilding is deliberate. `query` is the cheap command;
    silently spending an archive-wide scan because a file was missing would make
    a one-second question occasionally take a minute, and the user would have no
    idea which. The message says exactly what to run. ``quiet`` is for a
    caller that will surface the absence itself (the UI), not for hiding it.
    """
    from email_to_disk.index.schema import INDEX_VERSION, index_path

    path = index_path(archive_root)
    if not path.exists():
        if not quiet:
            print(
                f"No index at {shown_path(path, archive_root)}.\nBuild one first:  corpus index"
            )
        return None
    conn = sqlite3.connect(path)
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version != INDEX_VERSION:
        conn.close()
        if not quiet:
            print(
                f"The index at {shown_path(path, archive_root)} was built by index version {version}, "
                f"this is version {INDEX_VERSION}.\nRebuild it:  corpus index"
            )
        return None
    return conn


def index_unavailable(archive_root) -> str:
    """Why `open_index` returns None, for a caller that says it itself (the workshop).

    A missing index and an outdated one are different findings: feature 42's
    version bump makes every existing index outdated, and "build one first"
    would tell the owner their index is gone.
    """
    from email_to_disk.index.schema import INDEX_VERSION, index_path

    path = index_path(archive_root)
    if not path.exists():
        return "No index. Build one first: corpus index"
    try:
        conn = sqlite3.connect(path)
        try:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
        finally:
            conn.close()
    except sqlite3.Error:
        return "The index could not be read. Rebuild it: corpus index"
    return (
        f"The index is out of date (built by index version {version}, this is version "
        f"{INDEX_VERSION}). Rebuild it: corpus index"
    )


def run_query(settings, args=None) -> None:
    """``corpus query``. Reads the index; ``--save`` writes ``queries.json``."""
    import json as _json

    from email_to_disk.archive.storage import ArchiveStorage
    from email_to_disk.index.saved_queries import (
        SAVED_QUERIES_FILENAME,
        canonical_name,
        get_payload,
        load_queries_document,
        put_query,
        spec_from_payload,
        write_queries_document,
    )

    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    path = storage.base_path / SAVED_QUERIES_FILENAME
    save_as = str(getattr(args, "save_as", "") or "") if args is not None else ""
    load_name = str(getattr(args, "load_name", "") or "") if args is not None else ""
    list_saved = bool(getattr(args, "list_saved", False) if args is not None else False)

    if list_saved and (save_as or load_name):
        print("Choose one: --list, --save, or --load.")
        return
    if save_as and load_name:
        print("Choose one: --save or --load, not both.")
        return

    if list_saved:
        document = load_queries_document(path)
        if document is None:
            print(
                f"{SAVED_QUERIES_FILENAME} exists but is not readable JSON. "
                "Fix it by hand rather than listing a file we could not parse."
            )
            return
        names = sorted(str(name) for name in (document.get("queries") or {}))
        if not names:
            print(f"No saved queries in {shown_path(path, storage.archive_root)}.")
            return
        print("\n".join(names))
        return

    flags = spec_from_args(
        args, near_miss_threshold=settings.analysis.near_miss_threshold
    )
    if load_name:
        key = canonical_name(load_name)
        if key is None:
            print(
                "A saved query name is lowercase letters, digits and hyphens "
                f"(got {load_name!r})."
            )
            return
        extra = (
            not flags.is_empty
            or flags.verified_only
            or flags.with_quoted_copies
            or bool(flags.grade)
            or bool(flags.as_of)
        )
        if extra:
            print(
                "A loaded query already is the question. Drop the other filters, "
                "or --save a new name."
            )
            return
        document = load_queries_document(path)
        if document is None:
            print(
                f"{SAVED_QUERIES_FILENAME} exists but is not readable JSON. "
                "Fix it by hand rather than loading a file we could not parse."
            )
            return
        payload = get_payload(document, key)
        if payload is None:
            known = (
                ", ".join(sorted(str(n) for n in (document.get("queries") or {})))
                or "(none)"
            )
            print(f"No saved query {key!r}. Saved: {known}")
            return
        spec = spec_from_payload(
            payload,
            near_miss_threshold=settings.analysis.near_miss_threshold,
            limit=flags.limit,
            offset=flags.offset,
            passages=flags.passages,
            by_relevance=flags.by_relevance,
        )
        spec = replace(
            spec,
            letters_only=flags.letters_only,
            synonyms=flags.synonyms,
            forms=flags.forms,
        )
    else:
        spec = flags
    # The files are the owner's settings, never a question's: a saved query holds none.
    spec = replace(
        spec, word_list=settings.search.word_list, word_forms=settings.search.word_forms
    )

    # A date that is not one is an error, not an answer (bug 128): nothing is
    # run or saved, and the exit status says so to a script.
    refusal = date_refusal(spec)
    if refusal:
        print(refusal)
        raise SystemExit(1)
    refusal = combination_refusal(spec)
    if refusal:
        print(refusal)
        return

    if save_as:
        key = canonical_name(save_as)
        if key is None:
            print(
                "A saved query name is lowercase letters, digits and hyphens "
                f"(got {save_as!r})."
            )
            return
        if spec.is_empty:
            print("Nothing to save: add a filter, then --save NAME.")
            return
        document = load_queries_document(path)
        if document is None:
            print(
                f"{SAVED_QUERIES_FILENAME} exists but is not readable JSON. "
                "Fix it by hand rather than overwriting a named question."
            )
            return
        write_queries_document(path, put_query(document, key, spec))
        print(f"Saved {key!r} to {shown_path(path, storage.archive_root)}.")

    conn = open_index(storage.base_path)
    if conn is None:
        return

    as_json = bool(getattr(args, "json", False))
    try:
        if bool(getattr(args, "corrections", False)):
            from email_to_disk.index.corrections_view import (
                corrections_listing,
                render_corrections_json,
                render_corrections_text,
            )

            rows = corrections_listing(conn)
            payload = render_corrections_json(rows) if as_json else None
            printed = None if as_json else render_corrections_text(rows)
        elif spec.unresolved_people:
            listing = unresolved_people(conn, spec)
            payload = render_unresolved_json(listing) if as_json else None
            printed = None if as_json else render_unresolved_text(listing, spec)
        else:
            result = search(conn, spec)
            payload = render_json(result, spec) if as_json else None
            printed = None if as_json else render_text(result, spec)
    finally:
        conn.close()

    if as_json:
        print(_json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(printed)
