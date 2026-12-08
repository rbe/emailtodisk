"""Who said each record, to whom, about whom and when: the rows feature 40 adds to the index.

Feature 40, decision 1:
derived at ``index`` time from the files on disk, never stored in
``analysis.json``. ``build`` cuts each unit's cited files into spans and locates
every record's quote in them (``analysis/attribution.py``); this module writes
what that says, and measures it.

During the unit walk, for each record:

- one ``statements`` row: where its quote lies, the kind and depth of the span
  it is read from, and when it was said, in the three shapes ``units`` keeps a
  time in;
- ``record_roles`` rows for what that span's envelope states: a ``speaker`` per
  author, an ``addressee`` per addressee, ``passed_on_by`` and ``signer``, and,
  for a record read from a document, ``about`` for each person the model named
  there as ``mentioned``. A field the envelope marks as disputed has every one
  of its rows marked.

After the person model is built:

- ``about`` from the quote itself: an exact alias of one person, found by
  `AliasMatcher` (decision 5); then ``about`` from each event's ``actors``
  (evidence ``actors``), computed during the walk and written after;
- every role resolved by the rule mentions are resolved by
  (`people.resolve_record_roles`);
- quoted copies (decision 2): a record read from quoted history whose original
  message is in the archive gets ``quoted_from_unit``, and ``duplicate_of`` when
  that message holds the same statement as a record of its own text. The copy is
  kept and marked, never deleted, so a wrong match can still be found.

`AttributionStats` is the owner's first measurement (decision 6): how each
record was located, how its speaker and addressees are known by kind of source,
and what HTML-only mail costs. Counts only: ``index`` prints no name.
"""

from __future__ import annotations

import sqlite3
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import tzinfo
from email.utils import parseaddr

from email_to_disk.analysis.attribution import (
    ABOUT_IN_QUOTE,
    ABOUT_NAMED,
    LOCATION_NO_SOURCE,
    LOCATION_QUOTE,
    LOCATIONS,
    AliasMatcher,
    Attribution,
    named_in,
    own_texts,
    same_normalised_statement,
)
from email_to_disk.analysis.schema import EmailAnalysis
from email_to_disk.analysis.verify import normalise_for_matching, occurs_normalised
from email_to_disk.archive import time_frame
from email_to_disk.archive.carrying_line import HOWS
from email_to_disk.archive.envelope import (
    EVIDENCE_ORDER,
    Envelope,
    Moment,
    Party,
    SpanKind,
)
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.archive.unit_kinds import traits_of
from email_to_disk.archive.units import BODY_FILENAME, UnitKind
from email_to_disk.index.people import alias_entries, is_address, shared_name_keys

ROLE_SPEAKER = "speaker"
ROLE_ADDRESSEE = "addressee"
ROLE_PASSED_ON_BY = "passed_on_by"
ROLE_SIGNER = "signer"
ROLE_ABOUT = "about"

#: The evidence of an ``about`` row taken from the model's ``actors`` (feature
#: 40, decision 5, which names no value): the field it came from, as ``quote``
#: names where the other source found its alias.
ABOUT_ACTORS = "actors"

#: The kinds of source the coverage is counted by: what the record was read from.
SOURCE_MAIL = "mail"
SOURCE_CHAT = "chat"
SOURCE_DOCUMENT = "document"
SOURCE_PAGE = "page"
SOURCE_VOICE = "voice"

#: A chat voice note no line it agrees with carried, in ``voice_notes``.
UNLINKED = "unlinked"

#: An envelope with no addressee that is addressed to everyone: a web page.
PUBLIC = "public"
UNKNOWN = "unknown"

#: How far up a thread a quoted record's original is looked for. A reply quoting
#: a message further back than this is rare, and the walk must stay bounded.
ANCESTOR_LIMIT = 100

_MAIL_SPANS = {SpanKind.OWN.value, SpanKind.QUOTED.value, SpanKind.FORWARDED.value}
_EVIDENCE_RANK = {evidence: rank for rank, evidence in enumerate(EVIDENCE_ORDER)}


@dataclass
class AttributionStats:
    """What feature 40 found, as counts: the block ``index`` prints under ``records``."""

    records: int = 0
    #: ``quote`` | ``citation`` | ``ambiguous`` | ``unlocated`` | ``no-source``.
    locations: Counter = field(default_factory=Counter)
    #: ``(source, evidence)``: per record, the strongest evidence among its
    #: speakers, or ``unknown`` when it has none.
    speakers: Counter = field(default_factory=Counter)
    #: The same for addressees; ``public`` for a page, addressed to everyone.
    addressees: Counter = field(default_factory=Counter)
    #: ``about`` rows by evidence, and how many records have any.
    about: Counter = field(default_factory=Counter)
    records_with_about: int = 0
    #: Records read from quoted history, by its own author.
    from_quoted: int = 0
    #: Of those, how many have their original message in the archive, and how
    #: many of those repeat a record of the original's own text (hidden copies).
    quoted_from: int = 0
    duplicates: int = 0
    #: Records hidden because an earlier message's record read the same
    #: statement from an attachment with the same bytes (`attachment_copies`).
    attachment_copies: int = 0
    #: Records read from a chat's previous-burst context.
    reference_only: int = 0
    #: Records of HTML-only mail by where their quote lies: the gap decision 6
    #: measures before closing it.
    html_only: Counter = field(default_factory=Counter)
    #: Units whose files could not be attributed; their records count as no-source.
    failed_units: int = 0
    #: Chat voice notes some record cites, each once, by where the link to its
    #: line came from (``export`` | ``body`` | ``reconstructed``), or ``unlinked``.
    voice_notes: Counter = field(default_factory=Counter)

    def merge(self, other: AttributionStats) -> None:
        self.records += other.records
        self.locations.update(other.locations)
        self.speakers.update(other.speakers)
        self.addressees.update(other.addressees)
        self.voice_notes.update(other.voice_notes)
        self.from_quoted += other.from_quoted
        self.reference_only += other.reference_only
        self.html_only.update(other.html_only)


@dataclass(frozen=True)
class Located:
    """One record as ``build`` found it: its row id, the file it cites, and where its quote lies."""

    kind: str  # event | action_item
    record_id: int
    file: str
    attribution: Attribution
    #: The model's ``actors`` on an event, as written: the people the record is
    #: about once the prompt says so (feature 40, decision 5). Empty on an action item.
    actors: tuple[str, ...] = ()


@dataclass
class UnitRows:
    """One unit's ``statements`` and ``record_roles`` rows, computed before any is written."""

    statements: list[tuple] = field(default_factory=list)
    roles: list[tuple] = field(default_factory=list)
    stats: AttributionStats = field(default_factory=AttributionStats)


def rows_for(
    *,
    unit_id: int,
    records: Sequence[Located],
    analysis: EmailAnalysis,
    unit_kind: UnitKind,
    metadata: Mapping | None,
    zone: tzinfo | str,
) -> UnitRows:
    """Every row one unit's records give, with the counts they add.

    Pure: nothing is written, so a unit whose rows cannot be built leaves no
    half of itself in the index (`unattributed` stands in).
    """
    rows = UnitRows()
    html_only = (
        bool((metadata or {}).get("body_from_html")) and traits_of(unit_kind).html_body
    )
    voice_notes: dict[str, str] = {}
    for record in records:
        attribution = record.attribution
        envelope = attribution.envelope
        span = attribution.span
        said_at, instant, as_stated, precision, how = moment_columns(
            envelope.said_at, zone
        )
        rows.statements.append(
            (
                record.kind,
                record.record_id,
                unit_id,
                span.kind if span is not None else "",
                attribution.location,
                span.depth if span is not None else 0,
                int(span.reference_only) if span is not None else 0,
                said_at,
                instant,
                as_stated,
                precision,
                how,
                moment_columns(envelope.passed_on_at, zone)[0],
            )
        )
        roles = _envelope_roles(envelope)
        if span is not None and span.kind == SpanKind.DOCUMENT.value:
            roles += [
                (
                    ROLE_ABOUT,
                    Party(person.name, person.address),
                    ABOUT_NAMED,
                    0,
                    person.quote,
                )
                for person in named_in(analysis, record.file, role="mentioned")
            ]
        for role, party, evidence, disputed, cue in roles:
            if party.value:
                rows.roles.append(
                    (record.kind, record.record_id, unit_id, role, party.value)
                    + (party.name, party.address, evidence, disputed, cue)
                )
        _count(rows.stats, record, unit_kind, html_only)
        if (
            traits_of(unit_kind).speaks
            and span is not None
            and span.kind == SpanKind.VOICE.value
        ):
            voice_notes[span.file] = span.voice_link or UNLINKED
    rows.stats.voice_notes.update(voice_notes.values())
    return rows


def unattributed(
    *, unit_id: int, records: Sequence[Located], unit_kind: UnitKind
) -> UnitRows:
    """Rows for a unit whose files could not be attributed: each record ``no-source``, nobody named."""
    rows = UnitRows()
    for record in records:
        rows.statements.append(
            (record.kind, record.record_id, unit_id, "", LOCATION_NO_SOURCE, 0, 0)
            + (None, None, "", "", "", None)
        )
        unknown = Located(record.kind, record.record_id, record.file, _NO_SOURCE)
        _count(rows.stats, unknown, unit_kind, False)
    return rows


def write(conn: sqlite3.Connection, rows: UnitRows, stats: AttributionStats) -> None:
    conn.executemany(
        """
        INSERT INTO statements (
            record_kind, record_id, unit_id, span_kind, location, depth, reference_only,
            said_at, said_at_instant, said_at_original, said_at_precision, said_at_evidence,
            passed_on_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows.statements,
    )
    _insert_roles(conn, rows.roles)
    stats.merge(rows.stats)


def moment_columns(
    moment: Moment | None, zone: tzinfo | str
) -> tuple[str | None, str | None, str, str, str]:
    """``(wall clock, UTC key, as stated, precision, evidence)`` for one stated time.

    The wall clock is the declared zone's, naive, the shape ``units.date`` has;
    the key is what orders by time. An empty or unreadable stamp leaves both
    NULL - unknown, never a guess - and keeps what was written: the stamp, or
    the text when there is no stamp.
    """
    if moment is None:
        return None, None, "", "", ""
    stamp = (moment.stamp or "").strip()
    wall = instant = None
    if stamp:
        try:
            filed = time_frame.filed(stamp, zone)
            if filed is not None:
                wall = filed.replace(tzinfo=None).isoformat(timespec="seconds")
                instant = time_frame.instant_key(stamp, zone) or None
        except (ValueError, OverflowError):
            wall = instant = None
    return (
        wall,
        instant,
        stamp or (moment.text or ""),
        moment.precision or "",
        moment.evidence or "",
    )


# ---------------------------------------------------------------------------
# After the person model
# ---------------------------------------------------------------------------


def add_quote_about(conn: sqlite3.Connection) -> None:
    """``about`` rows for the people each record's own quote names by an exact alias.

    Runs once the people and aliases exist, which is after the walk. A chat
    unit's quote is read with its conversation, where its display names are
    aliases; anything else corpus-wide.
    """
    matcher = AliasMatcher(alias_entries(conn), shared=shared_name_keys(conn))
    rows: list[tuple] = []
    for kind, record_id, unit_id, source_kind, conversation, quote in conn.execute(
        _QUOTES
    ).fetchall():
        scope = conversation if source_kind == UnitKind.CHAT.value else ""
        for _person, alias in matcher.people_in(quote or "", conversation=scope or ""):
            # The alias as the person model holds it is the cue; the index
            # resolves the row by its own rule, which names the same person.
            name, address = ("", alias) if is_address(alias) else (alias, "")
            rows.append(
                (
                    kind,
                    record_id,
                    unit_id,
                    ROLE_ABOUT,
                    alias,
                    name,
                    address,
                    ABOUT_IN_QUOTE,
                    0,
                    alias,
                )
            )
    _insert_roles(conn, rows)


def actor_about_rows(*, unit_id: int, records: Sequence[Located]) -> list[tuple]:
    """``about`` rows for each event's ``actors``, evidence ``actors`` (decision 5).

    The third source of ``about``, after the quote's own aliases and a
    document's ``mentioned`` people: the people the model says the record is
    about, which the prompt batch defines and nothing checks against the text.
    Each distinct string once, the string itself the cue. Pure, so ``build``
    computes them during the walk and writes them after the quote's rows
    (`add_actor_about`): a record lists its ``about`` people source by source.
    """
    rows: list[tuple] = []
    for record in records:
        for actor in dict.fromkeys(a.strip() for a in record.actors):
            if not actor:
                continue
            name, address = _actor_party(actor)
            party = Party(name, address)
            rows.append(
                (record.kind, record.record_id, unit_id, ROLE_ABOUT, party.value)
                + (name, address, ABOUT_ACTORS, 0, actor)
            )
    return rows


def add_actor_about(conn: sqlite3.Connection, rows: Iterable[tuple]) -> None:
    """Write `actor_about_rows`, once the quote's own ``about`` rows are in."""
    _insert_roles(conn, rows)


def link_quoted_copies(
    conn: sqlite3.Connection, storage: ArchiveStorage, stats: AttributionStats
) -> None:
    """Decision 2: tie each record read from quoted history to its original, when the archive has it.

    For a record whose quote lies in a quoted span, the unit's thread ancestors
    are walked nearest first. The first one with a record of the same kind,
    read from its own text, that is the same statement (`same_statement`) is the
    original: ``quoted_from_unit`` and ``duplicate_of``. Without one, the first
    ancestor whose own text holds the quote gets ``quoted_from_unit`` alone, and
    the record, the only copy there is, stays shown.

    Forwards and chat context are not deduplicated here.
    """
    copies = conn.execute(_QUOTED_COPIES).fetchall()
    if not copies:
        return
    parents = {
        unit_id: parent
        for unit_id, parent in conn.execute(
            "SELECT unit_id, parent_unit_id FROM threads WHERE parent_unit_id IS NOT NULL"
        )
    }
    # Per ancestor, normalised once however many copies look at it.
    own_records: dict[tuple[int, str], list[tuple[int, str]]] = {}
    own_text: dict[int, tuple[str, ...]] = {}
    updates: list[tuple] = []
    for kind, record_id, unit_id, quote in copies:
        needle = normalise_for_matching(quote or "")
        if not needle:
            continue
        ancestors = thread_ancestors(unit_id, parents)
        original: tuple[int, int | None] | None = None
        for ancestor in ancestors:
            match = next(
                (
                    other
                    for other, other_quote in _own_records(
                        conn, own_records, ancestor, kind
                    )
                    if same_normalised_statement(needle, other_quote)
                ),
                None,
            )
            if match is not None:
                original = (ancestor, match)
                break
        if original is None:
            original = next(
                (
                    (ancestor, None)
                    for ancestor in ancestors
                    if any(
                        occurs_normalised(needle, text)
                        for text in _own_text(conn, storage, own_text, ancestor)
                    )
                ),
                None,
            )
        if original is not None:
            updates.append((original[0], original[1], kind, record_id))
    conn.executemany(
        "UPDATE statements SET quoted_from_unit = ?, duplicate_of = ? "
        "WHERE record_kind = ? AND record_id = ?",
        updates,
    )
    stats.quoted_from += len(updates)
    stats.duplicates += sum(1 for update in updates if update[1] is not None)


def finish(conn: sqlite3.Connection, stats: AttributionStats) -> None:
    """The counts only the finished tables can give: ``about`` rows and the records they reach."""
    stats.about = Counter(
        dict(
            conn.execute(
                "SELECT evidence, count(*) FROM record_roles WHERE role = ? GROUP BY evidence",
                (ROLE_ABOUT,),
            ).fetchall()
        )
    )
    stats.records_with_about = conn.execute(
        "SELECT count(*) FROM (SELECT DISTINCT record_kind, record_id FROM record_roles WHERE role = ?)",
        (ROLE_ABOUT,),
    ).fetchone()[0]


def format_attribution(stats: AttributionStats) -> list[str]:
    """The coverage block ``index`` prints: every number feature 40's first measurement asks for."""
    if not stats.records and not stats.failed_units:
        return []
    lines = [
        f"  records          {stats.records:>6}  (who said each, to whom, about whom, when)",
        f"    located      {_listed(stats.locations, LOCATIONS)}",
    ]
    for label, counts in (("speaker", stats.speakers), ("addressee", stats.addressees)):
        sources = sorted({source for source, _evidence in counts})
        for position, source in enumerate(sources):
            by_evidence = Counter(
                {evidence: n for (s, evidence), n in counts.items() if s == source}
            )
            heading = label if position == 0 else ""
            lines.append(
                f"    {heading:<12} {source}: {_listed(by_evidence, _EVIDENCE_LISTING)}"
            )
    if stats.about:
        lines.append(
            f"    about        {_listed(stats.about, (ABOUT_IN_QUOTE, ABOUT_NAMED, ABOUT_ACTORS))}"
            f"  (on {stats.records_with_about} record(s))"
        )
    if stats.voice_notes:
        linked = {how: stats.voice_notes.get(how, 0) for how in HOWS}
        lines.append(
            f"    voice notes  linked to their line {sum(linked.values())} ("
            + ", ".join(f"{how} {n}" for how, n in linked.items())
            + f"), {UNLINKED} {stats.voice_notes.get(UNLINKED, 0)}  (of those records cite)"
        )
    if stats.from_quoted:
        lines.append(
            f"    quoted       {stats.from_quoted} read from quoted history: "
            f"{stats.quoted_from} with the original here, {stats.duplicates} hidden as copies"
        )
    if stats.attachment_copies:
        lines.append(
            f"    attachment   {stats.attachment_copies} hidden as copies: an earlier "
            "message carried the same file with the same statement"
        )
    if stats.reference_only:
        lines.append(
            f"    context      {stats.reference_only} read from a previous burst's context"
        )
    if stats.html_only:
        lines.append(
            "    HTML-only    "
            + _listed(stats.html_only, ("own text", "quoted history", "elsewhere"))
            + "  (mail with no plain-text part)"
        )
    if stats.failed_units:
        lines.append(
            f"    unattributed {stats.failed_units} unit(s) could not be read; "
            "their records count as no-source"
        )
    return lines


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

#: What a record with no attribution is: the cited file was never cut.
_NO_SOURCE = Attribution(LOCATION_NO_SOURCE, Envelope(), None)

#: Evidence in the order the coverage lists it: strongest first, then the two
#: answers that are not evidence. ``EVIDENCE_ORDER`` ends in ``unknown`` itself.
_EVIDENCE_LISTING = (*(e for e in EVIDENCE_ORDER if e != UNKNOWN), PUBLIC, UNKNOWN)

_QUOTES = """
    SELECT s.record_kind, s.record_id, s.unit_id, u.source_kind, u.conversation,
           COALESCE(e.quote, a.quote, '')
    FROM statements s
    JOIN units u ON u.id = s.unit_id
    LEFT JOIN events e ON s.record_kind = 'event' AND e.id = s.record_id
    LEFT JOIN action_items a ON s.record_kind = 'action_item' AND a.id = s.record_id
    ORDER BY s.unit_id, s.record_kind, s.record_id
"""

_QUOTED_COPIES = f"""
    SELECT s.record_kind, s.record_id, s.unit_id, COALESCE(e.quote, a.quote, '')
    FROM statements s
    LEFT JOIN events e ON s.record_kind = 'event' AND e.id = s.record_id
    LEFT JOIN action_items a ON s.record_kind = 'action_item' AND a.id = s.record_id
    WHERE s.span_kind = '{SpanKind.QUOTED.value}' AND s.location = '{LOCATION_QUOTE}'
    ORDER BY s.unit_id, s.record_kind, s.record_id
"""

_OWN_RECORDS = f"""
    SELECT s.record_id, COALESCE(e.quote, a.quote, '')
    FROM statements s
    LEFT JOIN events e ON s.record_kind = 'event' AND e.id = s.record_id
    LEFT JOIN action_items a ON s.record_kind = 'action_item' AND a.id = s.record_id
    WHERE s.unit_id = ? AND s.record_kind = ? AND s.span_kind = '{SpanKind.OWN.value}'
    ORDER BY s.record_id
"""


def _envelope_roles(envelope: Envelope) -> list[tuple[str, Party, str, int, str]]:
    """``(role, party, evidence, disputed, cue)`` for every party the envelope states."""
    author_disputed = int("author" in envelope.disputed)
    addressees_disputed = int("addressees" in envelope.disputed)
    roles = [
        (ROLE_SPEAKER, p, p.evidence, author_disputed, p.cue) for p in envelope.authors
    ]
    roles += [
        (ROLE_ADDRESSEE, p, p.evidence, addressees_disputed, p.cue)
        for p in envelope.addressees
    ]
    for role, party in (
        (ROLE_PASSED_ON_BY, envelope.passed_on_by),
        (ROLE_SIGNER, envelope.signed_by),
    ):
        if party is not None:
            roles.append((role, party, party.evidence, 0, party.cue))
    return roles


def envelope_roles(envelope: Envelope) -> list[tuple[str, Party, str, int, str]]:
    """``(role, party, evidence, disputed, cue)`` for every party an envelope states.

    The rows a record's span gives, and a passage's (feature 42): one rule for both.
    """
    return _envelope_roles(envelope)


def strongest_evidence(parties: Iterable[Party]) -> str:
    """The strongest evidence among ``parties``, or ``unknown`` when none names anyone."""
    return _strongest(parties)


def _actor_party(actor: str) -> tuple[str, str]:
    """``(name, address)`` of one actor string: ``Name <address>``, an address, or a name."""
    if not is_address(actor):
        return actor, ""
    name, address = parseaddr(actor)
    if address and is_address(address):
        return name.strip(), address.strip()
    return "", actor


def _insert_roles(conn: sqlite3.Connection, rows: Iterable[tuple]) -> None:
    conn.executemany(
        """
        INSERT INTO record_roles (
            record_kind, record_id, unit_id, role, value, name, address, evidence, disputed, cue
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        rows,
    )


def _count(
    stats: AttributionStats, record: Located, unit_kind: UnitKind, html_only: bool
) -> None:
    attribution = record.attribution
    span = attribution.span
    source = _source(record, unit_kind)
    stats.records += 1
    stats.locations[attribution.location] += 1
    stats.speakers[(source, _strongest(attribution.envelope.authors))] += 1
    addressed = _strongest(attribution.envelope.addressees)
    if addressed == UNKNOWN and attribution.envelope.public:
        addressed = PUBLIC
    stats.addressees[(source, addressed)] += 1
    if (
        span is not None
        and span.kind == SpanKind.QUOTED.value
        and attribution.location == LOCATION_QUOTE
    ):
        stats.from_quoted += 1
    if span is not None and span.reference_only:
        stats.reference_only += 1
    if html_only and record.file == BODY_FILENAME:
        place = "elsewhere"
        if span is not None and span.kind == SpanKind.OWN.value:
            place = "own text"
        elif span is not None and span.kind == SpanKind.QUOTED.value:
            place = "quoted history"
        stats.html_only[place] += 1


def _source(record: Located, unit_kind: UnitKind) -> str:
    """What a record was read from: its span's kind of source, else its file's."""
    span = record.attribution.span
    if span is not None:
        if span.kind in _MAIL_SPANS:
            return SOURCE_MAIL
        if span.kind == SpanKind.CHAT.value:
            return SOURCE_CHAT
        if span.kind == SpanKind.PAGE.value:
            return SOURCE_PAGE
        if span.kind == SpanKind.VOICE.value:
            return SOURCE_VOICE
        if span.kind == SpanKind.DOCUMENT.value:
            return SOURCE_DOCUMENT
    if record.file == BODY_FILENAME and traits_of(unit_kind).body_is_own_source:
        return unit_kind.value
    return SOURCE_DOCUMENT


def _strongest(parties: Iterable[Party]) -> str:
    stated = [party.evidence for party in parties if party.name or party.address]
    if not stated:
        return UNKNOWN
    return min(
        stated, key=lambda evidence: _EVIDENCE_RANK.get(evidence, len(_EVIDENCE_RANK))
    )


def _listed(counts: Mapping[str, int], order: Sequence[str]) -> str:
    """``quote 3, citation 1``: in ``order``, then anything else, zeros left out."""
    known = [key for key in order if counts.get(key)]
    rest = sorted(key for key in counts if key not in order and counts.get(key))
    return ", ".join(f"{key} {counts[key]}" for key in (*known, *rest)) or "none"


def thread_ancestors(unit_id, parents: Mapping, limit: int = ANCESTOR_LIMIT) -> list:
    """The unit's thread ancestors, nearest first; bounded, and safe against a cycle.

    One walk for two callers: the index links a quoted copy to its original
    by it, and `summarize` decides which quoted history is context by it
    (`quoted_readings.QuotedOriginals`), so the two cannot disagree on which
    messages a reply descends from. Keys are whatever ``parents`` maps: unit
    ids here, archive-relative paths there.
    """
    found: list[int] = []
    seen = {unit_id}
    current = parents.get(unit_id)
    while current is not None and current not in seen and len(found) < limit:
        found.append(current)
        seen.add(current)
        current = parents.get(current)
    return found


def _own_records(
    conn: sqlite3.Connection,
    cache: dict[tuple[int, str], list[tuple[int, str]]],
    unit_id: int,
    kind: str,
) -> list[tuple[int, str]]:
    """The unit's records of one kind read from its own text, quotes normalised."""
    key = (unit_id, kind)
    if key not in cache:
        cache[key] = [
            (row[0], normalise_for_matching(row[1] or ""))
            for row in conn.execute(_OWN_RECORDS, (unit_id, kind))
        ]
    return cache[key]


def _own_text(
    conn: sqlite3.Connection,
    storage: ArchiveStorage,
    cache: dict[int, tuple[str, ...]],
    unit_id: int,
) -> tuple[str, ...]:
    """The sender's own text of one mail, cut again: its original may never have been analysed."""
    if unit_id not in cache:
        found: tuple[str, ...] = ()
        row = conn.execute(
            "SELECT path, source_kind FROM units WHERE id = ?", (unit_id,)
        ).fetchone()
        if row is not None and traits_of(row[1]).quotes_history:
            try:
                found = own_texts(storage.base_path / row[0], zone=storage.zone)
            except Exception:  # one unreadable original must not stop the index
                found = ()
        cache[unit_id] = found
    return cache[unit_id]
