"""Which stretch of a file a record's quote lies in, and so who said it, to whom and when.

Feature 40: each cited file
is cut into spans, each with one envelope (``archive/envelope.py``), and a
record takes the envelope of the span its quote lies in. This module is that
step, for the index and for any reader that shows a record (decision 1: derived
from the files, by the same functions everywhere). `unit_spans` has each file
cut by its source's own module - a mail body, a chat body, a document, a web
page - and `attribute` locates a quote in the result. Nothing here decides an
identity: the names it returns are resolved by the index, by the rules the
person model applies to every other string that names someone.

**A quote from someone else's text is attributed to its own author or to
nobody, never to the person quoting it.** Each location says how a record's
envelope was found, and each is one way of keeping that rule:

- ``quote``: the quote is in the file, by the verifier's own rule
  (`verify.occurs_normalised`), and every span holding it has the same authors.
- ``citation``: it is not there verbatim - a paraphrase, a quote running
  across two messages - but every statement in the file has the same authors,
  so whoever wrote the file wrote it.
- ``ambiguous``: it is in spans whose authors differ: the replier repeating a
  sentence that also sits in the quoted history, or a chat system note holding
  the same words as a person (review RQ5). Choosing one is a guess, so the
  envelope is unknown.
- ``unlocated``: it is not there verbatim, and the file holds more than one
  author's text or none; or it is there only in ``other`` text.
- ``no-source``: the cited file has no spans: missing, unreadable, or not cut.

``other`` spans - a chat's header lines, a context marker - are nobody's
statement. They are never a location and never count as an author, and a quote
found only there was written by the pipeline, not by the file's author, so the
citation rule does not hand it to them: it is attributed to nobody.

**Authors are compared as people, not as objects**, by one rule inside one
file. Two parties are one person when both state an address and the addresses
are equal, or when their names are equal and at least one of them states no
address: "Anna Schmidt <anna@example.test>" from a mail's ``From`` and "Anna
Schmidt" from an attribution line in the same mail are one author. Two
different addresses are two people, under one name or not. Names and addresses
are casefolded and whitespace-collapsed, nothing more. One speaker saying it
twice, at two minutes with two cues, is still one speaker. No author at all (a
system note) is a value of its own, never a match for a named one. The rule is
not transitive - "Anna" matches "Anna <a@x>" and "Anna <b@y>", which do not
match each other - so every pair is compared, and those two stay two.

**Several holding spans merge**, and a citation merges every statement in its
file the same way. The authors are kept. Every other field is kept only where
all of them agree, compared as people and as stated times the same way; a
field they disagree on becomes unknown, because the two copies state two
different things. The record is read from the first holding span that is the
writer's own text - neither quoted history nor reference-only context - so the
replier repeating a sentence that also sits in quoted history is not a copy of
it.
"""

from __future__ import annotations

from collections.abc import Callable, Hashable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import tzinfo
import email.policy
from email.message import Message
from email.parser import BytesParser
import json
from pathlib import Path
import re

from email_to_disk.analysis.review import is_hidden
from email_to_disk.analysis.schema import EmailAnalysis, ParticipantSource
from email_to_disk.analysis.verify import (
    normalise_for_matching,
    normalise_whitespace,
    occurs_normalised,
)
from email_to_disk.archive.carrying_line import carrying_line, is_voice_note, passer
from email_to_disk.archive.chat_seconds import with_seconds
from email_to_disk.archive.chat_spans import chat_spans
from email_to_disk.archive.envelope import (
    UNKNOWN_ENVELOPE,
    Envelope,
    Evidence,
    Moment,
    NamedInText,
    Party,
    Span,
    SpanKind,
)
from email_to_disk.archive.letter_cues import document_envelope, named_envelope
from email_to_disk.archive.page_cues import page_envelope
from email_to_disk.archive.provenance import is_heard_name, written_sidecars
from email_to_disk.archive.quoted_history import mail_spans
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.archive.units import (
    BODY_FILENAME,
    EML_FILENAME,
    UnitKind,
    UnitMetadata,
    _header_addresses,
    _read_recorded_participants,
    recorded_origin,
    read_unit_kind,
    _split_address,
)

LOCATION_QUOTE = "quote"
LOCATION_CITATION = "citation"
LOCATION_AMBIGUOUS = "ambiguous"
LOCATION_UNLOCATED = "unlocated"
LOCATION_NO_SOURCE = "no-source"

#: Every location, in the order the module docstring gives them.
LOCATIONS: tuple[str, ...] = (
    LOCATION_QUOTE,
    LOCATION_CITATION,
    LOCATION_AMBIGUOUS,
    LOCATION_UNLOCATED,
    LOCATION_NO_SOURCE,
)


@dataclass(frozen=True)
class Attribution:
    """Where a record's quote lies, and the envelope it takes from there.

    ``envelope`` is ``UNKNOWN_ENVELOPE`` for ``ambiguous``, ``unlocated`` and
    ``no-source``. ``span`` is the span the record is read from: the chosen
    holding span for a ``quote``, the file's first statement span for a
    ``citation``, and None otherwise, because no one span is it.
    """

    location: str
    envelope: Envelope
    span: Span | None


class SpanIndex:
    """One file's spans, with the texts a quote is looked for in normalised once.

    A file is searched once per record citing it, and a chat burst or a long
    letter is cited by many records; normalising per search would redo the
    same work for each. Normalised on the first search, not when the file is
    cut: the index cuts every file, and only a file some record cites is ever
    searched.
    """

    def __init__(self, spans: Sequence[Span]) -> None:
        self.spans: tuple[Span, ...] = tuple(spans)
        #: Every span that is someone's text: all but ``other``.
        self.statements: tuple[Span, ...] = tuple(
            span for span in self.spans if _is_statement(span)
        )
        self._normalised: tuple[tuple[str, ...], ...] | None = None

    @property
    def _texts(self) -> tuple[tuple[str, ...], ...]:
        if self._normalised is None:
            self._normalised = tuple(
                tuple(normalise_for_matching(text) for text in span.searchable())
                for span in self.spans
            )
        return self._normalised

    def holding(self, quote: str) -> list[Span]:
        """Every span holding ``quote`` verbatim, ``other`` spans included, in text order.

        A span holds the quote when its text or its ``plain`` form does, so a
        quote running across two ``>``-quoted lines is found without the
        markers between its words.
        """
        needle = normalise_for_matching(quote or "")
        if not needle:
            return []
        return [
            span
            for span, texts in zip(self.spans, self._texts)
            if any(occurs_normalised(needle, text) for text in texts)
        ]

    def locate(self, quote: str) -> list[Span]:
        """The statement spans holding ``quote`` verbatim, in text order. Never an ``other`` span."""
        return [span for span in self.holding(quote) if _is_statement(span)]


def attribute(quote: str, spans: SpanIndex | None) -> Attribution:
    """Where ``quote`` lies in the cited file's ``spans``, and the envelope it takes.

    ``spans`` is None when the cited file was never cut. An empty quote is
    located nowhere, so the citation rule decides it. Never raises on any
    quote, None and empty included.
    """
    if spans is None or not spans.spans:
        return Attribution(LOCATION_NO_SOURCE, UNKNOWN_ENVELOPE, None)
    holding = spans.holding(quote)
    located = [span for span in holding if _is_statement(span)]
    if located:
        if not _one_author(located):
            return Attribution(LOCATION_AMBIGUOUS, UNKNOWN_ENVELOPE, None)
        chosen = _read_from(located)
        return Attribution(LOCATION_QUOTE, _merged(chosen, located), chosen)
    if holding:
        # Verbatim, but only in text nobody wrote: a header, a marker.
        return Attribution(LOCATION_UNLOCATED, UNKNOWN_ENVELOPE, None)
    if spans.statements and _one_author(spans.statements):
        chosen = spans.statements[0]
        return Attribution(LOCATION_CITATION, _merged(chosen, spans.statements), chosen)
    return Attribution(LOCATION_UNLOCATED, UNKNOWN_ENVELOPE, None)


def same_statement(a: str, b: str) -> bool:
    """True when two quotes are the same statement: equal once normalised, or one inside the other.

    Inside means on word boundaries, by the verifier's rule: "zahlen" is not
    inside "bezahlen". This is how a record read from quoted history is
    recognised as a copy of one its original's own message holds - the model
    quotes the same sentence a little longer or shorter in each, never
    reworded. An empty quote is no statement and is the same as nothing.
    """
    return same_normalised_statement(
        normalise_for_matching(a or ""), normalise_for_matching(b or "")
    )


def same_normalised_statement(first: str, second: str) -> bool:
    """`same_statement` for two quotes already through `normalise_for_matching`.

    For a caller comparing one quote with many, which pays for each
    normalisation once.
    """
    if not first or not second:
        return False
    return (
        first == second
        or occurs_normalised(first, second)
        or occurs_normalised(second, first)
    )


def _is_statement(span: Span) -> bool:
    return span.kind != SpanKind.OTHER.value


def _read_from(holding: Sequence[Span]) -> Span:
    """The first holding span that is the writer's own text, else the first one."""
    for span in holding:
        if span.kind != SpanKind.QUOTED.value and not span.reference_only:
            return span
    return holding[0]


def _one_author(spans: Sequence[Span]) -> bool:
    return _all_same_people(span.envelope.authors for span in spans)


def _folded(text: str) -> str:
    return normalise_whitespace(text).casefold()


def _stated(parties: Iterable[Party | None]) -> list[Party]:
    """The parties that name someone: a name or an address. An empty party names nobody."""
    return [
        p for p in parties if p is not None and (_folded(p.name) or _folded(p.address))
    ]


def same_party(first: Party, second: Party) -> bool:
    """True when two parties stated inside one file are one person.

    Both addresses stated: equal addresses. Otherwise: equal, non-empty names.
    Symmetric, and deliberately not transitive; see the module docstring.
    """
    first_address, second_address = _folded(first.address), _folded(second.address)
    if first_address and second_address:
        return first_address == second_address
    first_name = _folded(first.name)
    return bool(first_name) and first_name == _folded(second.name)


def _same_people(first: Iterable[Party | None], second: Iterable[Party | None]) -> bool:
    """Every party on each side is one person with some party on the other. None for none."""
    one, other = _stated(first), _stated(second)
    if not one or not other:
        return not one and not other
    return all(any(same_party(a, b) for b in other) for a in one) and all(
        any(same_party(b, a) for a in one) for b in other
    )


def _all_same_people(groups: Iterable[Iterable[Party | None]]) -> bool:
    """Whether every group names the same people as every other, compared pairwise.

    Groups stated identically are compared once, so a chat burst of two hundred
    messages by two speakers costs one comparison, not twenty thousand.
    """
    distinct: dict[tuple[tuple[str, str], ...], list[Party]] = {}
    for group in groups:
        parties = _stated(group)
        key = tuple(sorted((_folded(p.name), _folded(p.address)) for p in parties))
        distinct.setdefault(key, parties)
    kinds = list(distinct.values())
    return all(
        _same_people(one, other)
        for index, one in enumerate(kinds)
        for other in kinds[index + 1 :]
    )


def _alone(party: Party | None) -> tuple[Party, ...]:
    return () if party is None else (party,)


def _moment_key(moment: Moment | None) -> tuple[str, ...] | None:
    """A time as stated: its stamp and precision, or its text when it did not parse."""
    if moment is None:
        return None
    if moment.stamp.strip():
        return ("stamp", moment.stamp.strip(), moment.precision)
    text = normalise_whitespace(moment.text)
    return ("text", text) if text else None


def _agreed_moment(
    own: Moment | None, moments: Sequence[Moment | None]
) -> Moment | None:
    """``own`` when every span states that moment; else the minute they all share, else None.

    Lines of one minute carry different seconds (wave 136), so lines that said
    the same minute no longer agree on the stamp. What they agree on is still
    known: the minute, at precision ``minute``. Different minutes, an offset, a
    day-only or an unparsed time agree on nothing.
    """
    if own is None:
        return None
    if len({_moment_key(m) for m in moments}) == 1:
        return own
    stamps = [m.stamp.strip() if m is not None else "" for m in moments]
    shared_minute = (
        all(
            m is not None
            and m.precision in ("second", "minute")
            and len(stamp) in (16, 19)
            for m, stamp in zip(moments, stamps)
        )
        and len({stamp[:16] for stamp in stamps}) == 1
    )
    if shared_minute:
        return replace(own, stamp=stamps[0][:16], precision="minute")
    return None


def _merged(chosen: Span, spans: Sequence[Span]) -> Envelope:
    """``chosen``'s envelope, keeping each field all of ``spans`` agree on and no other."""
    own = chosen.envelope
    if len(spans) == 1:
        return own
    envelopes = [span.envelope for span in spans]

    def agreed(key: Callable[[Envelope], Hashable]) -> bool:
        return len({key(envelope) for envelope in envelopes}) == 1

    def same(parties: Callable[[Envelope], Iterable[Party | None]]) -> bool:
        return _all_same_people(parties(envelope) for envelope in envelopes)

    return Envelope(
        authors=own.authors,
        addressees=own.addressees if same(lambda e: e.addressees) else (),
        passed_on_by=own.passed_on_by
        if same(lambda e: _alone(e.passed_on_by))
        else None,
        passed_on_at=_agreed_moment(
            own.passed_on_at, [e.passed_on_at for e in envelopes]
        ),
        signed_by=own.signed_by if same(lambda e: _alone(e.signed_by)) else None,
        said_at=_agreed_moment(own.said_at, [e.said_at for e in envelopes]),
        public=own.public if agreed(lambda e: bool(e.public)) else False,
        disputed=own.disputed
        if agreed(lambda e: frozenset(e.disputed))
        else frozenset(),
    )


# ---------------------------------------------------------------------------
# One unit: every file its records cite, cut by its source's own rules
# ---------------------------------------------------------------------------

_HEADERS = Evidence.HEADERS.value
_HTML_SUFFIXES = (".html", ".htm")


def unit_spans(
    *,
    unit_dir: Path,
    sources: Mapping[str, str],
    metadata: Mapping | None,
    analysis: EmailAnalysis,
    zone: tzinfo | str,
    members: Mapping[str, Sequence[str]] | None = None,
) -> dict[str, SpanIndex]:
    """A ``SpanIndex`` for each file ``analysis``'s records cite, cut by its source's rules.

    ``sources`` is the unit's text as verification read it,
    ``AnalysisUnit.source_documents()``, so a span's offsets are into the text
    a quote was verified against. A cited file that is not among them gets no
    entry, and its records are ``no-source``, as verification found them
    ``missing-source``. ``members`` is `conversation_members` for the archive,
    computed once per run; without it a chat message with no reply target is
    addressed to the speakers this unit records.

    - A mail's body: `quoted_history.mail_spans`, under the mail's own
      envelope (`mail_envelope`).
    - A chat's body: `chat_spans.chat_spans`.
    - A page `import-url` fetched, cited through its converted text: one
      ``page`` span, `page_cues.page_envelope` over the page's HTML.
    - Anything else - an attachment, an imported file, a body of any other
      unit: one ``document`` span, `letter_cues.document_envelope` with the
      people the model named in that file. A mail's attachment was passed on by
      the mail's sender, at the mail's time; a chat's, by the speaker of the
      line that carried it (`carrying_line`), at that line's minute.
    - A transcript (feature 42, decision 1a): one ``voice`` span. In a chat,
      the envelope of the line that carried the recording, which is that
      person's message heard by a machine; unknown when no line it agrees
      with carried it. Anywhere else, only whom the model named in it
      (`letter_cues.named_envelope`), passed on as a document is.
    """
    cited = {
        record.source.file for record in (*analysis.events, *analysis.action_items)
    }
    failed: list[str] = []
    found = _cut_files(
        sorted(name for name in cited if name in sources),
        unit_dir=unit_dir,
        sources=sources,
        metadata=metadata,
        analysis=analysis,
        zone=zone,
        members=members,
        failed=failed,
    )
    if failed:
        # A cited file a cutter failed on: the caller counts the unit as one it
        # could not attribute, as it always has, rather than calling its records
        # "no-source" as if the file were missing.
        raise CutError(failed)
    return found


class CutError(RuntimeError):
    """A file some record cites could not be cut. ``files`` names them."""

    def __init__(self, files: Sequence[str]) -> None:
        super().__init__(f"could not cut: {', '.join(files)}")
        self.files = tuple(files)


def source_spans(
    *,
    unit_dir: Path,
    sources: Mapping[str, str],
    metadata: Mapping | None,
    analysis: EmailAnalysis | None,
    zone: tzinfo | str,
    members: Mapping[str, Sequence[str]] | None = None,
    raw_inputs: Mapping[str, str] | None = None,
    failed: list[str] | None = None,
) -> dict[str, SpanIndex]:
    """A ``SpanIndex`` for every source file of the unit, cited or not (feature 42 §4).

    One cut serves records and search: `unit_spans` is this, filtered to the
    files some record cites, so a sentence found by text and a record quoted
    from it are attributed alike. ``analysis`` may be None: a unit nobody
    analysed is cut too, and then nobody is named "in" a file. ``raw_inputs``
    are the inputs `load_unit` never reads (a raw ``.txt``, ``.csv`` or
    ``.html`` with no sidecar), already read as text; each is cut as a
    document or a page. Each file is cut on its own, and one that fails is
    left out and its name appended to ``failed``: a file nobody cites must not
    cost the unit its records.
    """
    texts = {**(raw_inputs or {}), **sources}
    return _cut_files(
        sorted(texts),
        unit_dir=unit_dir,
        sources=texts,
        metadata=metadata,
        analysis=analysis,
        zone=zone,
        members=members,
        failed=failed,
    )


def _cut_files(
    names: Sequence[str],
    *,
    unit_dir: Path,
    sources: Mapping[str, str],
    metadata: Mapping | None,
    analysis: EmailAnalysis | None,
    zone: tzinfo | str,
    members: Mapping[str, Sequence[str]] | None,
    failed: list[str] | None = None,
) -> dict[str, SpanIndex]:
    """``names`` of ``sources``, each cut by its source's rules inside its own ``try``."""
    kind = read_unit_kind(dict(metadata) if metadata else None)
    own: Envelope | None = None
    body: tuple[Span, ...] | None = None

    def mail_own() -> Envelope:
        # Read once, and only when a body or an attachment of a mail needs it.
        nonlocal own
        if own is None:
            own = mail_envelope(unit_dir, metadata, analysis)
        return own

    def chat_body() -> tuple[Span, ...]:
        # Cut once, whether the body itself is cited or only a file a line carried.
        nonlocal body
        if body is None:
            body = with_seconds(
                chat_spans(
                    sources.get(BODY_FILENAME) or "",
                    members=members_for(members, metadata),
                ),
                metadata,
            )
        return body

    def cut(name: str, text: str) -> tuple[Span, ...]:
        if name == BODY_FILENAME and kind is UnitKind.MAIL:
            return mail_spans(text, mail_own(), zone=zone, file=name)
        if name == BODY_FILENAME and kind is UnitKind.CHAT:
            return chat_body()
        source, transcribed = source_of(unit_dir, name)
        line = (
            carrying_line(metadata, source, chat_body())
            if kind is UnitKind.CHAT and source
            else None
        )
        if transcribed and line is not None and not is_voice_note(line[0].text, source):
            # A recording sent as a file: passed on by the line's speaker, said by nobody
            # the line names.
            transcribed = False
        if transcribed:
            sender = mail_own if kind is UnitKind.MAIL else None
            return _voice(name, text, analysis, kind, line, sender)
        if line is not None:
            passed_on = passer(line[0].envelope)
        elif kind is UnitKind.MAIL:
            passed_on = _sent_by(mail_own())
        else:
            passed_on = (None, None)
        return _whole_file(name, text, unit_dir, metadata, analysis, kind, passed_on)

    found: dict[str, SpanIndex] = {}
    for name in names:
        text = sources.get(name)
        if text is None:
            continue
        try:
            found[name] = SpanIndex(cut(name, text))
        except Exception:  # one file must never cost the unit its other files
            if failed is not None:
                failed.append(name)
    return found


def source_of(unit_dir: Path, name: str) -> tuple[str, bool]:
    """``(the file name is the text of, whether it is a transcript)``; ``("", False)`` for none.

    Feature 42 §3 step 1. The manifest's row names the source when it has one
    (`written_sidecars`, which skips a failed row); else the sibling a
    sidecar's name derives from, ``audio_1.ogg.md`` -> ``audio_1.ogg``, when
    that file is there. A transcript is a row that says so, or a source with
    an audio suffix, the rule ``convert`` records ``transcribed`` by. Never
    raises: a raise here would cost every record of the unit its envelope.
    """
    try:
        record = written_sidecars(unit_dir).get(name)
    except Exception:  # an unreadable manifest is no row; the sibling still names it
        record = None
    try:
        source = record.source_file if record is not None else ""
        if not source and name.endswith(".md") and (unit_dir / name[:-3]).is_file():
            source = name[:-3]
        transcribed = bool(record is not None and record.transcribed) or is_heard_name(
            source
        )
        return source, transcribed
    except Exception:  # an odd name or folder: no source, and nothing to link
        return "", False


def heard_inside(unit_dir: Path, name: str) -> bool:
    """Whether the sidecar ``name`` holds machine-heard speech mixed with written text.

    A ZIP's one sidecar whose manifest row lists ``transcribed_members``
    (decision 5a): neither "a transcript" (`source_of` says False) nor plainly
    written, so a record citing it is marked as *possibly* from a transcript.
    Never raises, like `source_of`.
    """
    try:
        record = written_sidecars(unit_dir).get(name)
        return bool(
            record is not None and record.transcribed_members and not record.transcribed
        )
    except Exception:
        return False


def _sent_by(sender: Envelope) -> tuple[Party | None, Moment | None]:
    """Who passed on a mail's attachment, and when: the mail's sender, at the mail's time."""
    return (sender.authors[0] if sender.authors else None), sender.said_at


def _voice(
    name: str,
    text: str,
    analysis: EmailAnalysis,
    kind: UnitKind,
    line: tuple[Span, str] | None,
    mail_own: Callable[[], Envelope] | None,
) -> tuple[Span, ...]:
    """One ``voice`` span over a transcript; none over an empty one.

    Not `_whole_file`'s sender: that reads ``authors[0]`` as the passer, which
    would make a forward's original author its passer. The line's envelope is
    the transcript's own.
    """
    if not text:
        return ()
    if kind is UnitKind.CHAT:
        envelope = line[0].envelope if line is not None else UNKNOWN_ENVELOPE
        link = line[1] if line is not None else ""
    else:
        passed_by, passed_at = (
            _sent_by(mail_own()) if mail_own is not None else (None, None)
        )
        envelope = named_envelope(
            named=named_in(analysis, name),
            passed_on_by=passed_by,
            passed_on_at=passed_at,
        )
        link = ""
    return (
        Span(
            file=name,
            start=0,
            end=len(text),
            kind=SpanKind.VOICE.value,
            envelope=envelope,
            text=text,
            voice_link=link,
        ),
    )


def _whole_file(
    name: str,
    text: str,
    unit_dir: Path,
    metadata: Mapping | None,
    analysis: EmailAnalysis,
    kind: UnitKind,
    passed_on: tuple[Party | None, Moment | None],
) -> tuple[Span, ...]:
    """One span over a document or a page; none over an empty file."""
    if not text:
        return ()
    url = _page_url(metadata) if kind is UnitKind.WEBPAGE else ""
    html = _page_html(unit_dir, name, text) if url else None
    if html is not None:
        envelope = page_envelope(html, url=url)
        span_kind = SpanKind.PAGE.value
    else:
        envelope = document_envelope(
            text,
            named=named_in(analysis, name),
            passed_on_by=passed_on[0],
            passed_on_at=passed_on[1],
        )
        span_kind = SpanKind.DOCUMENT.value
    return (
        Span(
            file=name,
            start=0,
            end=len(text),
            kind=span_kind,
            envelope=envelope,
            text=text,
        ),
    )


def _page_url(metadata: Mapping | None) -> str:
    """Where an ``import-url`` page was fetched from, after redirects; "" for any other unit."""
    data = metadata or {}
    for key in ("source_url_final", "source_url"):
        value = data.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _page_html(unit_dir: Path, name: str, text: str) -> str | None:
    """The HTML a cited file is: itself, or the input its sidecar was converted from.

    A raw HTML input arrives as the text it was read to, so its markup is
    read again from the file, where its metadata is.
    """
    if name.lower().endswith(_HTML_SUFFIXES):
        path = unit_dir / name
        try:
            return (
                path.read_text(encoding="utf-8", errors="ignore")
                if path.is_file()
                else text
            )
        except OSError:
            return text
    record = written_sidecars(unit_dir).get(name)
    source = record.source_file if record is not None else ""
    if not source.lower().endswith(_HTML_SUFFIXES):
        return None
    root = unit_dir.resolve()
    path = (unit_dir / source).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None


def named_in(
    analysis: EmailAnalysis | None, file: str, *, role: str = ""
) -> tuple[NamedInText, ...]:
    """The people the model named in ``file`` with a verified quote, optionally in one role.

    Schema 7's document participants: ``sender``, ``recipient`` and
    ``mentioned``. A header participant is not read here, and neither is one
    whose quote did not verify, nor one a correction hid (feature 41). With
    no analysis, nobody: a unit nobody analysed is still cut for search.
    """
    if analysis is None:
        return ()
    document = ParticipantSource.DOCUMENT.value
    return tuple(
        NamedInText(
            name=participant.name,
            address=participant.address,
            role=participant.role,
            quote=participant.source.quote,
        )
        for participant in analysis.participants
        if participant.provenance == document
        and participant.verified
        and not is_hidden(participant)
        and participant.source is not None
        and participant.source.file == file
        and (not role or participant.role == role)
    )


def mail_envelope(
    unit_dir: Path, metadata: Mapping | None, analysis: EmailAnalysis | None = None
) -> Envelope:
    """The mail itself: who sent it, to whom, and when, as its headers state it.

    ``From`` is the author, ``To`` and ``Cc`` the addressees, read from
    ``email.eml`` with the exporter's own address reading, which keeps a
    "Nachname, Vorname" one person (review RC9); each party's cue is its header
    line. Without ``email.eml``, the analysis's ``headers`` participants stand
    in. The time is the ``date`` acquisition recorded, with the mail's own
    offset; a date the exporter synthesised because the mail stated none is not
    the mail's statement, and is left unknown.
    """
    headers = _read_headers(unit_dir / EML_FILENAME)
    if headers is not None:
        authors = _header_parties(headers, "From")[:1]
        addressees = _distinct(
            [*_header_parties(headers, "To"), *_header_parties(headers, "Cc")]
        )
    else:
        authors, addressees = _participant_parties(analysis)
    return Envelope(
        authors=tuple(authors),
        addressees=tuple(addressees),
        said_at=_sent_at(metadata, analysis),
    )


def _read_headers(path: Path) -> Message | None:
    if not path.is_file():
        return None
    try:
        with path.open("rb") as handle:
            return BytesParser(policy=email.policy.default).parse(
                handle, headersonly=True
            )
    except (OSError, ValueError):
        return None


def _header_parties(headers: Message, field: str) -> list[Party]:
    """Everyone one address header names; its cue is the header as the exporter reads it."""
    try:
        entries = _header_addresses(headers, field)
    except Exception:  # a header the parser cannot render: as if absent
        return []
    # Each address as `format_address` writes it, so a "Nachname, Vorname"
    # stays quoted; parsing the header a second time for its raw text would
    # double the cost of the most expensive step here.
    cue = f"{field}: {', '.join(entries)}" if entries else ""
    parties: list[Party] = []
    for entry in entries:
        name, address = _split_address(entry)
        parties.append(_party(name, address, cue))
    return [party for party in parties if party is not None]


def _party(name: str, address: str, cue: str = "") -> Party | None:
    name, address = " ".join((name or "").split()), (address or "").strip()
    if "@" not in address:
        name, address = name or address, ""
    if name.casefold() == address.casefold():
        name = ""
    if not (name or address):
        return None
    return Party(name=name, address=address, evidence=_HEADERS, cue=cue)


def _participant_parties(
    analysis: EmailAnalysis | None,
) -> tuple[list[Party], list[Party]]:
    """Sender and recipients from the analysis's header participants, for a mail with no ``email.eml``."""
    headers = ParticipantSource.HEADERS.value
    stated = [
        p
        for p in (analysis.participants if analysis else ())
        if p.provenance == headers
    ]
    senders = [_party(p.name, p.address) for p in stated if p.role == "sender"]
    recipients = [_party(p.name, p.address) for p in stated if p.role == "recipient"]
    return (
        [p for p in senders if p is not None][:1],
        _distinct([p for p in recipients if p is not None]),
    )


def _distinct(parties: list[Party]) -> list[Party]:
    found: list[Party] = []
    for party in parties:
        if not any(
            _folded(party.name) == _folded(seen.name)
            and _folded(party.address) == _folded(seen.address)
            for seen in found
        ):
            found.append(party)
    return found


def _sent_at(metadata: Mapping | None, analysis: EmailAnalysis | None) -> Moment | None:
    """The ``Date`` acquisition recorded, as a stamp; the header is not parsed again for it."""
    data = metadata or {}
    if data.get("date_synthesised"):
        return None
    stamp = str(data.get("date") or "").strip() or (
        analysis.sent_at.strip() if analysis else ""
    )
    if not stamp:
        return None
    # A record of another subsystem can name only the day of its post.
    if len(recorded_origin(data).get("published", "")) == len("2026-01-31"):
        return Moment(stamp=stamp[:10], precision="day", evidence=_HEADERS)
    return Moment(stamp=stamp, precision="second", evidence=_HEADERS)


def own_texts(unit_dir: Path, *, zone: tzinfo | str) -> tuple[str, ...]:
    """The sender's own text of a mail body, normalised for matching; () when there is none.

    Where a record read from quoted history first appeared: the original a
    reply quotes may never have been analysed, and its own text has to be told
    from the history it quotes in turn. The body is read as
    `ArchiveStorage.load_unit` reads it. Who the parties are does not move
    where quoted history starts, so the cut is made under the mail's time
    alone, without reading its headers.
    """
    body = unit_dir / BODY_FILENAME
    if not body.is_file():
        return ()
    try:
        text = body.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ()
    timed = Envelope(said_at=_sent_at(_quiet_metadata(unit_dir), None))
    return tuple(
        normalise_for_matching(searchable)
        for span in mail_spans(text, timed, zone=zone)
        if span.kind == SpanKind.OWN.value
        for searchable in span.searchable()
    )


def conversation_members(
    storage: ArchiveStorage, metadata_of: Mapping[Path, dict | None] | None = None
) -> dict[str, tuple[str, ...]]:
    """Everyone who spoke in each chat conversation of the archive, in the order first seen.

    A chat message that names no reply target is addressed to everyone else in
    the conversation (decision 4), and one burst does not hold them all, so the
    index and ``render`` compute this once per run and hand it to `unit_spans`.
    Keyed by the conversation as the person model scopes it: casefolded,
    whitespace collapsed. Reads only ``unit_metadata.json``, quietly - a broken
    one is reported by whatever reads the unit for itself. A caller that has
    read every unit's metadata already passes it as ``metadata_of``.
    """
    if metadata_of is None:
        metadata_of = {d: _quiet_metadata(d) for d in storage.list_unit_dirs()}
    members: dict[str, list[str]] = {}
    for metadata in metadata_of.values():
        unit = UnitMetadata.from_dict(metadata)
        if unit.kind is not UnitKind.CHAT:
            continue
        key = _scope_key(unit.conversation)
        if not key:
            continue
        names = members.setdefault(key, [])
        for name in _read_recorded_participants(metadata):
            if name not in names:
                names.append(name)
    return {key: tuple(names) for key, names in members.items()}


def members_for(
    members: Mapping[str, Sequence[str]] | None, metadata: Mapping | None
) -> tuple[str, ...]:
    """One chat unit's conversation members: the archive's, and the speakers it records itself."""
    data = dict(metadata) if metadata else None
    key = _scope_key(UnitMetadata.from_dict(data).conversation)
    names = list((members or {}).get(key, ())) if key else []
    for name in _read_recorded_participants(data):
        if name not in names:
            names.append(name)
    return tuple(names)


def _quiet_metadata(unit_dir: Path) -> dict | None:
    path = ArchiveStorage.unit_metadata_path(unit_dir)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


# ---------------------------------------------------------------------------
# About whom: the people a quote names
# ---------------------------------------------------------------------------

#: How an ``about`` party was found, in ``record_roles.evidence``: an alias in
#: the record's own quote, or a person the model named as ``mentioned`` in the
#: document the record was read from, with a verified quote of its own.
ABOUT_IN_QUOTE = "quote"
ABOUT_NAMED = Evidence.NAMED_IN_TEXT.value

ALIAS_ADDRESS = "address"
ALIAS_NAME = "name"

#: An address-shaped token in normalised text: one ``@`` with the characters an
#: address is made of on both sides, cut at whitespace, brackets and the
#: punctuation that sits around an address in prose.
_ADDRESS_TOKEN = re.compile(r"[^\s@<>()\[\]{},;:\"'`|]+@[^\s@<>()\[\]{},;:\"'`|]+")
_WORD = re.compile(r"\w+")
_WORD_CHAR = re.compile(r"\w")

#: One alias entry: (alias, person id, kind, conversation scope, from people.json).
AliasEntry = tuple[str, int, str, str, bool]

#: Where an alias is known: (kind, scope, normalised alias). The empty scope is
#: corpus-wide.
_Key = tuple[str, str, str]


class AliasMatcher:
    """The people a quote names, found by exact occurrence of an alias the person model holds.

    Decision 5's first source of ``about``, with no model run. Every rule is a
    refusal; a name it misses is a person query's known gap, a name it matches
    wrongly is a fact the archive asserts:

    - **An address** matches anywhere in the quote, casefolded, but only as a
      whole address: ``anna@example.test`` is not found in
      ``hanna@example.test`` or ``anna@example.test.de``.
    - **A name** matches on word boundaries after the normalisation quotes are
      verified under, so "Anna Schmidt" is not found in "Johanna Schmidtke".
      No fuzzy matching, no stripped honorific, no expanded initial.
    - **A one-word name** matches only when it is scoped to this conversation
      or comes from ``people.json``. A one-word display name from mail
      headers - "Buchhaltung", "Anna" - is too often a role, or a first name
      many people share, for a sentence that mentions it to be about the one
      person whose header happened to carry it.
    - **A conversation's display name** matches only in that conversation, and
      there it is decided before any corpus-wide alias, as ``people.py``
      resolves it.
    - **A string claimed by more than one person, or listed in
      ``shared_names``,** never matches.
    - **The longer occurrence decides.** An alias found inside a longer
      alias's occurrence does not match: "Maria Schmidt" inside "Anna Maria
      Schmidt" is part of a longer name, and when that longer name is
      ambiguous the quote names one of its claimants, not whoever owns the
      shorter string. Nor does a name inside an address-shaped token.

    Aliases are indexed by their first word, so a quote is checked against the
    aliases that start with one of its own words, not against every alias.
    """

    def __init__(
        self, entries: Iterable[AliasEntry], *, shared: Iterable[str] = ()
    ) -> None:
        """``entries`` are ``(alias, person id, kind, scope, manual)``.

        ``kind`` is ``address`` or ``name``; any other entry is ignored.
        ``scope`` is "" for a corpus-wide alias, else the conversation it is a
        display name in. ``manual`` says the alias came from ``people.json``.
        ``shared`` holds the strings ``shared_names`` lists.
        """
        shared_texts = {normalise_for_matching(value) for value in shared} - {""}
        claims: dict[_Key, dict[int, tuple[str, bool]]] = {}
        for alias, person_id, kind, scope, manual in entries:
            if kind not in (ALIAS_ADDRESS, ALIAS_NAME):
                continue
            text = normalise_for_matching(alias)
            if not text:
                continue
            owners = claims.setdefault((kind, _scope_key(scope), text), {})
            given, from_people_json = owners.get(person_id, (alias, False))
            owners[person_id] = (given, from_people_json or bool(manual))

        #: Every known alias, with the person it names or None when it is refused.
        self._known: dict[_Key, tuple[int, str] | None] = {}
        #: First word -> {normalised name alias: where that word starts in it}.
        self._by_first_word: dict[str, dict[str, int]] = {}
        for key, owners in claims.items():
            kind, scope, text = key
            self._known[key] = _winner(kind, scope, text, owners, shared_texts)
            if kind == ALIAS_NAME:
                first = _WORD.search(text)
                if first is not None:
                    self._by_first_word.setdefault(first.group(0), {})[text] = (
                        first.start()
                    )

    def people_in(self, quote: str, *, conversation: str = "") -> list[tuple[int, str]]:
        """``(person id, alias as the entry gave it)`` for each person ``quote`` names, in text order.

        One pair per person, however often or under however many aliases the
        quote names them. ``conversation`` is the unit's conversation, "" for
        anything that is not a chat.
        """
        text = normalise_for_matching(quote or "")
        if not text:
            return []
        scope = _scope_key(conversation)
        found: list[tuple[int, int, tuple[int, str] | None]] = []

        addresses = _address_tokens(text)
        for start, end in addresses:
            known, winner = self._lookup(ALIAS_ADDRESS, text[start:end], scope)
            if known:
                found.append((start, end, winner))

        for word in _WORD.finditer(text):
            for alias, offset in self._by_first_word.get(word.group(0), {}).items():
                start = word.start() - offset
                end = start + len(alias)
                if start < 0 or not text.startswith(alias, start):
                    continue
                if not _on_word_boundaries(text, start, end):
                    continue
                if any(a < end and start < b for a, b in addresses):
                    continue
                known, winner = self._lookup(ALIAS_NAME, alias, scope)
                if known:
                    found.append((start, end, winner))

        people: list[tuple[int, str]] = []
        seen: set[int] = set()
        for _start, _end, winner in sorted(
            _outermost(found), key=lambda hit: (hit[0], hit[1])
        ):
            if winner is None or winner[0] in seen:
                continue
            seen.add(winner[0])
            people.append(winner)
        return people

    def _lookup(
        self, kind: str, text: str, scope: str
    ) -> tuple[bool, tuple[int, str] | None]:
        """Whether ``text`` is an alias here, and whom it names. This conversation's names first."""
        if scope and (kind, scope, text) in self._known:
            return True, self._known[(kind, scope, text)]
        if (kind, "", text) in self._known:
            return True, self._known[(kind, "", text)]
        return False, None


def _scope_key(conversation: str) -> str:
    """A conversation as ``people.normalise`` keys it: casefolded, whitespace collapsed."""
    return normalise_whitespace(conversation or "").casefold()


def _winner(
    kind: str,
    scope: str,
    text: str,
    owners: dict[int, tuple[str, bool]],
    shared: set[str],
) -> tuple[int, str] | None:
    """The one person an alias names, or None when the matcher's rules refuse it."""
    if len(owners) != 1 or text in shared:
        return None
    [(person_id, (given, manual))] = owners.items()
    if kind == ALIAS_NAME and not scope and not manual and len(text.split()) == 1:
        return None
    return person_id, given


def _address_tokens(text: str) -> list[tuple[int, int]]:
    """``(start, end)`` of each address-shaped token, without the punctuation around it.

    Only a leading dot is trimmed (an ellipsis; no address starts with one)
    and trailing characters no domain ends in, so a longer address stays
    longer: ``-anna@example.test`` is not ``anna@example.test``.
    """
    tokens: list[tuple[int, int]] = []
    for match in _ADDRESS_TOKEN.finditer(text):
        start, end = match.span()
        while start < end and text[start] == ".":
            start += 1
        while end > start and not _WORD_CHAR.match(text[end - 1]):
            end -= 1
        if "@" in text[start:end]:
            tokens.append((start, end))
    return tokens


def _on_word_boundaries(text: str, start: int, end: int) -> bool:
    """The verifier's boundary rule at one position: a word is not continued on either side."""
    if (
        _WORD_CHAR.match(text[start])
        and start > 0
        and _WORD_CHAR.match(text[start - 1])
    ):
        return False
    if (
        _WORD_CHAR.match(text[end - 1])
        and end < len(text)
        and _WORD_CHAR.match(text[end])
    ):
        return False
    return True


def _outermost(
    found: list[tuple[int, int, tuple[int, str] | None]],
) -> list[tuple[int, int, tuple[int, str] | None]]:
    """Every occurrence not lying inside a strictly longer one."""
    return [
        hit
        for hit in found
        if not any(
            other[0] <= hit[0]
            and hit[1] <= other[1]
            and other[1] - other[0] > hit[1] - hit[0]
            for other in found
        )
    ]
