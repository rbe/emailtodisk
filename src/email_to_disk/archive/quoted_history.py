"""Who wrote each stretch of a mail body: the sender, someone quoted, or someone forwarded.

[Feature 40](../../../docs/features/40-who-said-it-and-when.md), step 1. A reply
carries the other party's words under the replier's ``From``, so a body read
whole files every quoted sentence under the person who quoted it, and again
under every later reply that quotes it (review
[RV4](../../../docs/AUDIT-2026-09-28.md#rv4)). ``mail_spans`` cuts the text of
``message_body.txt`` into the sender's own text, quoted history and forwarded
messages: ``Span``s whose ``Envelope`` says who wrote each, to whom, who passed
it on, when, and how each of those was known (``archive/envelope.py``).

What it reads, strongest evidence first:

- **The exporter's forward markers.** ``acquire.mime.forwarded_text`` writes a
  forwarded ``message/rfc822`` part between its own opening and closing lines,
  with the part's ``From``, ``To``, ``Cc`` and ``Date``: evidence ``forwarded``.
  The span runs from the opening line through the closing one, and the text
  after it is the enclosing message's again.
- **What a mail client wrote**, evidence ``quoted-header``: an attribution line
  ("Am 07.06.2018 um 10:00 schrieb Anna Schmidt:", "On Mon, Jun 7, 2018 at
  10:00 AM Anna Schmidt <anna@...> wrote:"), wrapped over up to three lines;
  Outlook's ``Von:``/``Gesendet:``/``An:`` block, with or without its separator;
  a client's inline forward ("---------- Forwarded message ---------", "Begin
  forwarded message:"). Outlook writes the same "-----Original Message-----"
  over a reply and a forward, so that one stays quoted.
- **``>`` markers**, which say that a line is quoted and how deep, not by whom.

The owner's rules (feature 40, decisions 4, 6 and 7):

- Quoted text is its author's or nobody's, never the replier's: ``>`` lines no
  attribution names have no author.
- A quoted message names addressees only where its header block states them.
  An attribution line states none, and none are guessed.
- A time stated without a zone is a wall time in the declared zone: a naive
  stamp, which the index reads in that zone. A stated offset or zone name
  (``+0200``, ``GMT+2``, ``MESZ``) is kept. ``07/06/2018`` reads day first or
  month first; of two different readings the one not after the mail's own
  ``Date`` is taken, and when both or neither are, the time is unknown. A date
  that does not parse keeps its text and has no stamp.
- HTML-only mail loses its ``>`` markers in conversion, so an attribution line
  or a header block followed by unmarked text quotes everything after it, to
  the end of its block. That misreads an inline reply in HTML-only mail; the
  owner chose to measure that gap before closing it (decision 6).

Two readings go beyond a single line, and both are conventions of mail rather
than guesses about people:

- **An inline reply.** A ``>`` run with no attribution of its own, after an
  attributed run at the same level of the same block, is the same quoted
  message cut up by the replier's answers, so it has the same author. A run
  that some unread line ending in ``:`` introduces does not inherit.
- **Apple Mail** writes its attribution inside the quote, as the first ``>``
  line. An attribution or header block at the top of a run, followed by text
  at the same depth, names that run.

``depth`` counts quoting levels: one per ``>`` marker, and one per header block
or attribution that quotes without markers, so the older messages of an
Outlook thread are 1, 2, 3 deep. A forward adds none. ``plain`` is the span with
the markers its lines were read under removed, and "" when it had none.

``mail_spans`` never raises: it runs over every mail of a real archive inside
``index``. A body it cannot cut comes back as one ``other`` span with no
envelope: it may hold quoted history, so it is nobody's text rather than the
sender's.

**Not handled**: quoting with anything but ``>`` at the very start of a line
(``|``, indentation, `` >``); Lotus Notes headers; an exporter marker inside
``>`` quoting (the exporter never writes one there); an attribution in another
language, or prose that introduces a quote ("Wie ich Ihnen schrieb:"), whose
quote then has no author; a date with no year ("7. Juni"), which is unknown; a
year written with two digits before 2000 (``07.06.98`` is 2098, by rule); a zone
name outside RFC 2822 and the Central European ones, which is read as no zone,
as ``EmailTools`` reads a ``Date`` header.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone, tzinfo
from email.utils import parsedate_to_datetime
import re
import unicodedata

from email_to_disk.archive import time_frame
from email_to_disk.archive.envelope import (
    UNKNOWN_ENVELOPE,
    Envelope,
    Evidence,
    Moment,
    Party,
    Span,
    SpanKind,
    partition_problem,
)
from email_to_disk.archive.units import BODY_FILENAME

_OWN = SpanKind.OWN.value
_QUOTED = SpanKind.QUOTED.value
_FORWARDED = SpanKind.FORWARDED.value
_EXPORTER = Evidence.FORWARDED.value
_CLIENT = Evidence.QUOTED_HEADER.value

#: Quoting levels followed, and blocks nested, before the rest stays with the
#: deepest one read: a body built to exhaust the recursion is still cut.
_MAX_LEVELS = 32
#: An attribution or a separator longer than this is prose.
_MAX_CUE = 400
#: A header line can carry a long list of recipients.
_MAX_HEADER_LINE = 4000
#: How many lines a client wraps an attribution over, at most.
_ATTRIBUTION_LINES = 3
#: Blank lines tolerated between an attribution and the quote it introduces.
_BLANKS_BEFORE_QUOTE = 2
_MAX_PARTY = 300
_MAX_DATE = 200

# --------------------------------------------------------------------------
# Header blocks and separators
# --------------------------------------------------------------------------

_HEADER_NAMES = {
    "from": "from",
    "von": "from",
    "absender": "from",
    "sent": "date",
    "gesendet": "date",
    "date": "date",
    "datum": "date",
    "to": "to",
    "an": "to",
    "empfänger": "to",
    "empfaenger": "to",
    "cc": "cc",
    "kopie": "cc",
    "bcc": "bcc",
    "blindkopie": "bcc",
    "subject": "subject",
    "betreff": "subject",
    # Kept inside the block so it does not end early; no envelope field reads them.
    "reply-to": "other",
    "antwort an": "other",
    "importance": "other",
    "wichtigkeit": "other",
    "priority": "other",
    "priorität": "other",
    "attachments": "other",
    "anlagen": "other",
    "anhang": "other",
}
_ADDRESS_FIELDS = ("from", "to", "cc", "bcc")

# "*From:*" is how Gmail's text rendering of an HTML quote marks the bold key.
_HEADER_LINE = re.compile(
    r"[ \t]*\*{0,2}(?P<key>"
    + "|".join(re.escape(name) for name in sorted(_HEADER_NAMES, key=len, reverse=True))
    + r")\*{0,2}[ \t]*:(?P<value>.*)",
    re.IGNORECASE,
)
#: What ``forwarded_text`` writes under its opening line, exactly.
_EXPORTED_HEADER = re.compile(r"(From|To|Cc|Date|Subject): (.*)")

_FORWARD_SEPARATOR = re.compile(
    r"\s*(?:-{2,}\s*(?:forwarded message|weitergeleitete nachricht)\s*-{2,}"
    r"|-{6,}\s+original message\s+-{6,}"
    r"|begin forwarded message:|anfang der weitergeleiteten nachricht:)\s*",
    re.IGNORECASE,
)
_QUOTE_SEPARATOR = re.compile(
    r"\s*-{2,}\s*(?:original message|ursprüngliche nachricht|urspruengliche nachricht"
    r"|original-nachricht|originalnachricht)\s*-{2,}\s*",
    re.IGNORECASE,
)
#: Outlook's rule of underscores: a separator only when header lines follow it,
#: because a signature or a disclaimer is ruled off the same way.
_RULE = re.compile(r"\s*_{8,}\s*")

# --------------------------------------------------------------------------
# Attribution lines
# --------------------------------------------------------------------------

_ATTRIBUTION_WORDS = ("schrieb", "wrote", "writes", "geschrieben", "zitat von")
#: Words no author's name is made of: "Wie ich Ihnen am 12.03. schrieb:" quotes
#: the writer's own letter, and naming "ich Ihnen" as its author would be a guess.
_NOT_A_NAME = frozenset(
    {
        "ich",
        "du",
        "er",
        "es",
        "wir",
        "ihr",
        "sie",
        "ihnen",
        "mir",
        "dir",
        "uns",
        "euch",
        "mich",
        "dich",
        "man",
        "wie",
        "als",
        "dass",
        "was",
        "i",
        "you",
        "he",
        "she",
        "we",
        "they",
        "me",
        "us",
        "him",
        "them",
        "as",
        "what",
        "which",
    }
)
_ANGLE_OPEN = re.compile(r"<\s+")
_ANGLE_CLOSE = re.compile(r"\s+>")

#: Zone names a mail writes after a time: RFC 2822's, and Central Europe's.
_ZONE_MINUTES = {
    "z": 0,
    "ut": 0,
    "utc": 0,
    "gmt": 0,
    "wet": 0,
    "west": 60,
    "cet": 60,
    "cest": 120,
    "mez": 60,
    "mesz": 120,
    "eet": 120,
    "eest": 180,
    "est": -300,
    "edt": -240,
    "cst": -360,
    "cdt": -300,
    "mst": -420,
    "mdt": -360,
    "pst": -480,
    "pdt": -420,
}
_ZONE_WORDS = "|".join(sorted(_ZONE_MINUTES, key=len, reverse=True))

_CLOCK_IN_TEXT = re.compile(r"(?<![\d:])\d{1,2}:\d{2}(?::\d{2})?(?![\d:])")
_AFTER_CLOCK = re.compile(
    r"(?:\s*[ap]\.?\s?m\.?(?![a-z]))?"
    r"(?:\s*uhr(?![a-z]))?"
    r"(?:\s*\(?\s*(?:(?:gmt|utc|ut)(?:\s*[+-]\s*\d{1,2}(?::?\d{2})?)?|[+-]\d{2}:?\d{2}|(?:"
    + _ZONE_WORDS
    + r"))\)?(?![a-z]))?",
    re.IGNORECASE,
)
_DATE_IN_TEXT = re.compile(
    r"(?<![\w@.])(?:\d{1,2}[./]\d{1,2}[./]\d{2,4}|\d{4})(?![\w@])"
)

# --------------------------------------------------------------------------
# Dates (decision 7)
# --------------------------------------------------------------------------

_MONTHS = {
    "januar": 1,
    "jänner": 1,
    "jaenner": 1,
    "january": 1,
    "jan": 1,
    "jän": 1,
    "februar": 2,
    "feber": 2,
    "february": 2,
    "feb": 2,
    "märz": 3,
    "maerz": 3,
    "march": 3,
    "mär": 3,
    "mrz": 3,
    "mar": 3,
    "april": 4,
    "apr": 4,
    "mai": 5,
    "may": 5,
    "juni": 6,
    "june": 6,
    "jun": 6,
    "juli": 7,
    "july": 7,
    "jul": 7,
    "august": 8,
    "aug": 8,
    "september": 9,
    "sept": 9,
    "sep": 9,
    "oktober": 10,
    "october": 10,
    "okt": 10,
    "oct": 10,
    "november": 11,
    "nov": 11,
    "dezember": 12,
    "december": 12,
    "dez": 12,
    "dec": 12,
}
_MONTH_WORDS = "|".join(sorted(_MONTHS, key=len, reverse=True))
_LETTER = r"[^\W\d_]"

_ISO_DAY = re.compile(
    r"(?<!\d)(?P<year>\d{4})[-/.](?P<month>\d{1,2})[-/.](?P<day>\d{1,2})(?!\d)"
)
_DOTTED_DAY = re.compile(
    r"(?<![\d.:])(?P<day>\d{1,2})\.\s?(?P<month>\d{1,2})\.\s?(?P<year>\d{4}|\d{2})(?!\d|\.\d)"
)
_DAY_MONTH = re.compile(
    r"(?<![\d:])(?P<day>\d{1,2})(?:\.|st|nd|rd|th)?[\s-]*(?:of\s+)?(?P<month>"
    + _MONTH_WORDS
    + r")(?!"
    + _LETTER
    + r")\.?,?[\s-]*(?P<year>\d{4}|\d{2})(?![\d:])"
)
_MONTH_DAY = re.compile(
    r"(?<!"
    + _LETTER
    + r")(?P<month>"
    + _MONTH_WORDS
    + r")(?!"
    + _LETTER
    + r")\.?[\s-]*(?P<day>\d{1,2})(?:st|nd|rd|th)?(?:,\s*|[\s-]+)(?P<year>\d{4}|\d{2})(?![\d:])"
)
_SLASH_DAY = re.compile(
    r"(?<![\d/])(?P<first>\d{1,2})/(?P<second>\d{1,2})/(?P<year>\d{4}|\d{2})(?![\d/])"
)
_CLOCK = re.compile(
    r"(?<![\d:.+-])(?P<hour>\d{1,2}):(?P<minute>\d{2})(?::(?P<second>\d{2}))?(?![\d:])"
)
_CLOCK_UHR = re.compile(
    r"(?<![\d:.+-])(?P<hour>\d{1,2})(?:[.:](?P<minute>\d{2}))?\s*uhr(?!"
    + _LETTER
    + r")"
)
_MERIDIEM = re.compile(r"\s*(?P<half>[ap])\.?\s?m\.?(?![a-z])")
_UHR = re.compile(r"\s*uhr(?![a-z])")
_ZONE = re.compile(
    r"\s*,?\s*\(?\s*(?:"
    r"(?P<named>gmt|utc|ut)(?:\s*(?P<sign>[+-])\s*(?P<hours>\d{1,2})(?::?(?P<minutes>\d{2}))?)?"
    r"|(?P<osign>[+-])(?P<ohours>\d{2}):?(?P<ominutes>\d{2})"
    r"|(?P<word>[a-z]{1,5})"
    r")(?![a-z\d])"
)
_SECONDS = re.compile(r"\d{1,2}:\d{2}:\d{2}")
_FRACTION = re.compile(r"[.,]\d{1,9}(?!\d)")

# --------------------------------------------------------------------------
# Names and addresses
# --------------------------------------------------------------------------

_ANGLE_ADDRESS = re.compile(
    r"(?P<name>[^<>]*?)\s*<\s*(?:mailto:)?(?P<address>[^<>\s]*)\s*>", re.IGNORECASE
)
_MAILTO_ADDRESS = re.compile(
    r"(?P<name>[^\[\]]*?)\s*\[\s*mailto:\s*(?P<address>[^\[\]\s]*)\s*\]", re.IGNORECASE
)
_PAREN_ADDRESS = re.compile(
    r"(?P<name>[^()]*?)\s*\(\s*(?:mailto:)?(?P<address>[^()\s]+@[^()\s]+)\s*\)",
    re.IGNORECASE,
)
_ADDRESS_THEN_NAME = re.compile(
    r"(?P<address>[^\s()<>\"]+@[^\s()<>\"]+)\s*\((?P<name>[^()]*)\)"
)
_BARE_ADDRESS = re.compile(
    r"(?:mailto:)?(?P<address>[^\s<>()\[\]\"',;:]+@[^\s<>()\[\]\"',;:]+)", re.IGNORECASE
)
#: A text rendering of an HTML link repeats the address: ``anna@x <mailto:anna@x>``.
_LINKED_ADDRESS = re.compile(r"([^\s<>]+@[^\s<>]+)\s*<mailto:\1>", re.IGNORECASE)


# --------------------------------------------------------------------------
# Public
# --------------------------------------------------------------------------


def mail_spans(
    text: str,
    own: Envelope,
    *,
    zone: tzinfo | str,
    file: str = BODY_FILENAME,
) -> tuple[Span, ...]:
    """Cut a mail body into the sender's own text, quoted history and forwards.

    ``text`` is ``message_body.txt`` as the pipeline reads it; ``own`` is the
    envelope of the mail itself, from its headers. ``zone`` is the archive's
    declared zone, used only to tell which day the mail's own ``Date`` falls
    on, which decides a ``07/06/2018``. The spans cut ``text`` without gap or
    overlap (``partition_problem``), in text order; an empty text has none.

    A body this cannot cut is one ``other`` span with no envelope, not the
    sender's: it may hold quoted history, and a quote from someone else's text
    is attributed to its own author or to nobody.
    """
    if not text:
        return ()
    try:
        spans = _Cutter(text, own, zone, file).spans()
    except Exception:  # one body must never stop an index; the fallback is below
        spans = ()
    if spans and not partition_problem(text, spans):
        return spans
    return (
        Span(
            file=file,
            start=0,
            end=len(text),
            kind=SpanKind.OTHER.value,
            envelope=UNKNOWN_ENVELOPE,
            text=text,
        ),
    )


def stated_moment(
    written: str, evidence: str, *, not_after: date | None = None
) -> Moment | None:
    """A date or time as a source wrote it, read by decision 7. None when nothing is written.

    German and English, numeric and with month names, 12- and 24-hour clocks.
    A time with no zone is returned as a naive wall time; a stated offset or
    zone name is kept. ``not_after`` decides a slash date that reads both day
    first and month first: the one reading not after it is taken, and with no
    ``not_after``, or when both or neither qualify, the stamp is unknown. An
    unknown stamp is ``""`` and keeps the text, so a reader sees what was there.
    """
    text = str(written or "").strip()
    if not text:
        return None
    reading = _read_time(text, not_after)
    if reading is None:
        return Moment(stamp="", evidence=evidence, text=text)
    stamp, precision = reading
    return Moment(stamp=stamp, precision=precision, evidence=evidence, text=text)


def party_of(text: str, evidence: str, cue: str = "") -> Party | None:
    """One person as a header or attribution names them, or None when it names no one.

    ``Name <address>``, ``"Nachname, Vorname" <address>``, ``Name
    [mailto:address]``, ``Name (address)``, a bare address or a bare name. A
    name is never split on its comma (review
    [RC9](../../../docs/AUDIT-2026-09-28.md#rc9)); quotes around it go.
    """
    value = " ".join(str(text or "").split())
    if len(value) > _MAX_PARTY:
        return None
    value = _LINKED_ADDRESS.sub(r"\1", value).strip(" ,;")
    if not value or value.endswith(":"):
        return None  # nothing, or an empty group: "undisclosed-recipients:;"
    name, address = _name_and_address(value)
    name = _unquoted(name)
    address = address.strip().strip("<>'\"").strip()
    if address and "@" not in address:
        name, address = name or address, ""
    if name and address and name.casefold() == address.casefold():
        name = ""
    if not (name or address):
        return None
    return Party(name=name, address=address, evidence=evidence, cue=cue)


def parties_of(text: str, evidence: str, cue: str = "") -> tuple[Party, ...]:
    """Everyone a list of addresses names, in order, each once.

    Outlook separates with ``;`` and keeps commas inside names, so a list with
    a ``;`` is split there only. Otherwise commas separate, outside quotes and
    brackets, and a bare word followed by a named address is one
    "Nachname, Vorname" again, the rule ``units._rejoin_split_names`` applies to
    real headers. A list of bare names is split on its commas only when every
    piece is a full name of two words or more: ``Schmidt, Anna`` stays one.
    """
    found: list[Party] = []
    seen: set[tuple[str, str]] = set()
    for piece in _address_pieces(" ".join(str(text or "").split())):
        party = party_of(piece, evidence, cue)
        if party is None:
            continue
        key = (party.name.casefold(), party.address.casefold())
        if key not in seen:
            seen.add(key)
            found.append(party)
    return tuple(found)


# --------------------------------------------------------------------------
# The cut
# --------------------------------------------------------------------------


class _Line:
    """One line: where it starts and ends, where its text stops, and where each ``>`` ends."""

    __slots__ = ("start", "end", "stop", "visible", "marks")

    def __init__(
        self, start: int, end: int, stop: int, visible: int, marks: tuple[int, ...]
    ) -> None:
        self.start = start  # first character
        self.end = end  # after the line break
        self.stop = stop  # before the line break and a "\r"
        self.visible = visible  # after the last character that is not whitespace
        self.marks = (
            marks  # after the first, second, ... ">" and the space it may carry
        )


def _read_lines(text: str) -> list[_Line]:
    lines: list[_Line] = []
    position = 0
    length = len(text)
    while position < length:
        newline = text.find("\n", position)
        stop = length if newline < 0 else newline
        end = length if newline < 0 else newline + 1
        if stop > position and text[stop - 1] == "\r":
            stop -= 1
        visible = position + len(text[position:stop].rstrip())
        marks: list[int] = []
        cursor = position
        while cursor < stop and text[cursor] == ">" and len(marks) < _MAX_LEVELS:
            cursor += 1
            if cursor < stop and text[cursor] == " ":
                cursor += 1
            marks.append(cursor)
        lines.append(_Line(position, end, stop, visible, tuple(marks)))
        position = end
    return lines


@dataclass(frozen=True)
class _Level:
    """How one block's lines are read: markers removed, depth, and whose text it is."""

    strip: int
    depth: int
    kind: str
    envelope: Envelope
    passed_by: Party | None = None
    passed_at: Moment | None = None
    nesting: int = 0


@dataclass(frozen=True)
class _Piece:
    """Lines ``first`` to ``last`` (exclusive) with one envelope, before neighbours merge."""

    first: int
    last: int
    kind: str
    envelope: Envelope
    depth: int
    strip: int
    #: The lines are the header that introduces a block: an attribution, a header block.
    header: bool = False


@dataclass(frozen=True)
class _Found:
    """A header or an attribution: the line after it, and the envelope it states."""

    end: int
    envelope: Envelope
    strong: bool = True


@dataclass(frozen=True)
class _Reading:
    """An attribution read as text: who, when as written, and whether it is unmistakable."""

    who: str
    when: str
    strong: bool


def _inside_markers(level: _Level, envelope: Envelope) -> _Level:
    """The level of a ``>`` run: one more marker removed, one level deeper."""
    return _Level(
        level.strip + 1,
        level.depth + 1,
        _QUOTED,
        envelope,
        level.passed_by,
        level.passed_at,
        level.nesting + 1,
    )


def _unmarked(level: _Level, envelope: Envelope) -> _Level:
    """The level of a quote with no markers: under a header block or attribution."""
    return _Level(
        level.strip,
        level.depth + 1,
        _QUOTED,
        envelope,
        level.passed_by,
        level.passed_at,
        level.nesting + 1,
    )


def _forwarded(level: _Level, envelope: Envelope) -> _Level:
    """The level of a forwarded body: everything in it was passed on by its forwarder."""
    return _Level(
        level.strip,
        level.depth,
        _FORWARDED,
        envelope,
        envelope.passed_on_by,
        envelope.passed_on_at,
        level.nesting + 1,
    )


def _nobody(level: _Level) -> Envelope:
    """A quote no line attributes: no author, but still passed on if it sits in a forward."""
    return Envelope(passed_on_by=level.passed_by, passed_on_at=level.passed_at)


class _Cutter:
    """One body, cut line by line: blocks are found top-down and each is cut by the same rules."""

    def __init__(self, text: str, own: Envelope, zone: tzinfo | str, file: str) -> None:
        # Here, not at the top: the acquire package imports this one.
        from email_to_disk.acquire.mime import FORWARDED_CLOSING, FORWARDED_OPENING

        self.text = text
        self.own = own
        self.file = file
        self.opening = FORWARDED_OPENING
        self.closing = FORWARDED_CLOSING
        self.lines = _read_lines(text)
        self.not_after = _filing_day(own.said_at, zone)

    def spans(self) -> tuple[Span, ...]:
        top = _Level(strip=0, depth=0, kind=_OWN, envelope=self.own)
        return self._merged(self._cut(0, len(self.lines), top))

    # -- reading one line ---------------------------------------------------

    def _begin(self, index: int, strip: int) -> int:
        line = self.lines[index]
        taken = min(strip, len(line.marks))
        return line.marks[taken - 1] if taken else line.start

    def _deeper(self, index: int, strip: int) -> bool:
        return len(self.lines[index].marks) > strip

    def _blank(self, index: int, strip: int) -> bool:
        return not self._deeper(index, strip) and self.lines[
            index
        ].visible <= self._begin(index, strip)

    def _content(self, index: int, strip: int, limit: int = _MAX_CUE) -> str | None:
        """The line read under ``strip`` markers, or None when longer than ``limit``."""
        begin = self._begin(index, strip)
        stop = self.lines[index].stop
        if stop - begin > limit:
            return None
        return self.text[begin:stop]

    def _is(self, index: int, marker: str) -> bool:
        line = self.lines[index]
        if line.marks or line.stop - line.start > len(marker) + 8:
            return False
        return self.text[line.start : line.stop].strip() == marker

    # -- blocks ---------------------------------------------------------------

    def _cut(
        self, first: int, last: int, level: _Level, opened: int | None = None
    ) -> list[_Piece]:
        """Cut lines ``first`` to ``last`` at ``level``; ``opened`` ends a run's own header lines."""
        if first >= last:
            return []
        if level.nesting >= _MAX_LEVELS:
            return [self._piece(first, last, level)]
        if level.strip:
            # The exporter writes its markers unprefixed only.
            return self._scan(first, last, level, opened)
        pieces: list[_Piece] = []
        block = first
        index = first
        while index < last:
            if not self._is(index, self.opening):
                index += 1
                continue
            close = self._closing(index, last)
            end = last if close is None else close + 1
            pieces += self._scan(block, index, level)
            pieces += self._exporter_forward(index, close, end, level)
            block = index = end
        return pieces + self._scan(block, last, level)

    def _closing(self, opening: int, last: int) -> int | None:
        """The closing line that matches ``opening``, counting forwards nested inside it."""
        open_forwards = 1
        for index in range(opening + 1, last):
            if self._is(index, self.opening):
                open_forwards += 1
            elif self._is(index, self.closing):
                open_forwards -= 1
                if not open_forwards:
                    return index
        return None

    def _exporter_forward(
        self, opening: int, close: int | None, end: int, level: _Level
    ) -> list[_Piece]:
        """The exporter's forward: opening line, its headers, the body cut again, closing line."""
        limit = end if close is None else close
        fields: dict[str, list[str]] = {}
        index = opening + 1
        while index < limit:
            line = self._content(index, 0, _MAX_HEADER_LINE)
            match = _EXPORTED_HEADER.fullmatch(line) if line is not None else None
            if match is None:
                break
            fields.setdefault(match.group(1).lower(), [match.group(2).strip(), line])
            index += 1
        if index < limit and self._blank(index, 0):
            index += 1
        envelope = self._forward_envelope(fields, level, _EXPORTER)
        pieces = [
            _Piece(opening, index, _FORWARDED, envelope, level.depth, 0, header=True)
        ]
        pieces += self._cut(index, limit, _forwarded(level, envelope))
        if close is not None:
            pieces.append(
                _Piece(close, close + 1, _FORWARDED, envelope, level.depth, 0)
            )
        return pieces

    def _scan(
        self, first: int, last: int, level: _Level, opened: int | None = None
    ) -> list[_Piece]:
        """Cut one block that holds no exporter forward, at one quoting level."""
        strip = level.strip
        pieces: list[_Piece] = []
        own_from = first
        carried: Envelope | None = None
        index = first if opened is None else opened
        if opened is not None and first < opened <= last:
            # The run's own header lines (a header block or an attribution at its top).
            pieces.append(
                _Piece(
                    first,
                    opened,
                    level.kind,
                    level.envelope,
                    level.depth,
                    strip,
                    header=True,
                )
            )
            own_from = opened
        while index < last:
            if self._deeper(index, strip):
                end = self._run_end(index, last, strip)
                envelope, header_end, headed = self._opening(index, end, level)
                if envelope is not None:
                    carried = envelope
                elif carried is not None and not self._introduced(
                    own_from, index, strip
                ):
                    envelope = carried
                else:
                    envelope = _nobody(level)
                top = self._separator_above(own_from, index, strip, headed)
                pieces += self._own(own_from, index if top is None else top, level)
                if top is not None:
                    pieces.append(
                        _Piece(
                            top,
                            index,
                            _QUOTED,
                            envelope,
                            level.depth + 1,
                            strip,
                            header=True,
                        )
                    )
                pieces += self._cut(
                    index, end, _inside_markers(level, envelope), header_end
                )
                own_from = index = end
                continue
            if self._blank(index, strip):
                index += 1
                continue
            found = self._client_forward(index, last, level)
            if found is not None:
                pieces += self._own(own_from, index, level)
                pieces.append(
                    _Piece(
                        index,
                        found.end,
                        _FORWARDED,
                        found.envelope,
                        level.depth,
                        strip,
                        header=True,
                    )
                )
                return pieces + self._cut(
                    found.end, last, _forwarded(level, found.envelope)
                )
            found = self._header_block(index, last, level)
            if found is not None:
                pieces += self._own(own_from, index, level)
                pieces.append(
                    _Piece(
                        index,
                        found.end,
                        _QUOTED,
                        found.envelope,
                        level.depth + 1,
                        strip,
                        header=True,
                    )
                )
                return pieces + self._cut(
                    found.end, last, _unmarked(level, found.envelope)
                )
            found = self._attribution(index, last, level)
            if found is not None:
                quote = self._quote_after(found.end, last, strip)
                if quote is not None:
                    end = self._run_end(quote, last, strip)
                    pieces += self._own(own_from, index, level)
                    pieces.append(
                        _Piece(
                            index,
                            quote,
                            _QUOTED,
                            found.envelope,
                            level.depth + 1,
                            strip,
                            header=True,
                        )
                    )
                    pieces += self._cut(
                        quote, end, _inside_markers(level, found.envelope)
                    )
                    carried = found.envelope
                    own_from = index = end
                    continue
                if found.strong:
                    # Decision 6: no markers follow, so the rest of the block is the quote.
                    pieces += self._own(own_from, index, level)
                    pieces.append(
                        _Piece(
                            index,
                            found.end,
                            _QUOTED,
                            found.envelope,
                            level.depth + 1,
                            strip,
                            header=True,
                        )
                    )
                    return pieces + self._cut(
                        found.end, last, _unmarked(level, found.envelope)
                    )
            index += 1
        return pieces + self._own(own_from, last, level)

    def _own(self, first: int, last: int, level: _Level) -> list[_Piece]:
        return [self._piece(first, last, level)] if first < last else []

    def _piece(self, first: int, last: int, level: _Level) -> _Piece:
        return _Piece(first, last, level.kind, level.envelope, level.depth, level.strip)

    # -- quoted runs ----------------------------------------------------------

    def _run_end(self, index: int, last: int, strip: int) -> int:
        """The line after a run of quoted lines. Blank lines between two of them belong to it."""
        end = index + 1
        probe = end
        while probe < last:
            if self._deeper(probe, strip):
                probe += 1
                end = probe
            elif self._blank(probe, strip):
                probe += 1
            else:
                break
        return end

    def _quote_after(self, index: int, last: int, strip: int) -> int | None:
        """The first quoted line at ``index``, or past at most two blank lines; else None."""
        for probe in range(index, min(last, index + _BLANKS_BEFORE_QUOTE + 1)):
            if self._deeper(probe, strip):
                return probe
            if not self._blank(probe, strip):
                return None
        return None

    def _opening(
        self, index: int, end: int, level: _Level
    ) -> tuple[Envelope | None, int | None, bool]:
        """What a run states at its own top: a header block, or an attribution (Apple Mail).

        Returns the envelope, the line after that header, and whether it was a
        header block; ``(None, None, False)`` when the run states nothing.
        """
        inner = _inside_markers(level, _nobody(level))
        probe = index
        while probe < end and self._blank(probe, inner.strip):
            probe += 1
        if probe >= end or self._deeper(probe, inner.strip):
            return None, None, False
        found = self._header_block(probe, end, inner)
        if found is not None:
            return found.envelope, found.end, True
        found = self._attribution(probe, end, inner)
        if found is None or not found.strong:
            return None, None, False
        if self._quote_after(found.end, end, inner.strip) is not None:
            return None, None, False  # it introduces a deeper quote, the usual way
        return found.envelope, found.end, False

    def _introduced(self, own_from: int, index: int, strip: int) -> bool:
        """Whether the nearest text above a run ends in ":", an introduction nothing here read."""
        for probe in range(index - 1, own_from - 1, -1):
            if self._blank(probe, strip):
                continue
            line = self._content(probe, strip, _MAX_HEADER_LINE)
            return line is not None and line.rstrip().endswith(":")
        return False

    def _separator_above(
        self, own_from: int, index: int, strip: int, headed: bool
    ) -> int | None:
        """An Outlook separator just above a run whose header is inside it: it opens that quote."""
        probe = index - 1
        if probe >= own_from and self._blank(probe, strip):
            probe -= 1
        if probe < own_from:
            return None
        line = self._content(probe, strip)
        if line is None:
            return None
        if _QUOTE_SEPARATOR.fullmatch(line) or (headed and _RULE.fullmatch(line)):
            return probe
        return None

    # -- headers --------------------------------------------------------------

    def _past_blank(self, index: int, last: int, strip: int) -> int:
        return index + 1 if index < last and self._blank(index, strip) else index

    def _client_forward(self, index: int, last: int, level: _Level) -> _Found | None:
        line = self._content(index, level.strip)
        if line is None or not _FORWARD_SEPARATOR.fullmatch(line):
            return None
        head = self._past_blank(index + 1, last, level.strip)
        end, fields = self._header_fields(head, last, level.strip)
        if not fields:
            end = index + 1
        return _Found(end, self._forward_envelope(fields, level, _CLIENT))

    def _header_block(self, index: int, last: int, level: _Level) -> _Found | None:
        """Outlook's block of ``Von:``/``Gesendet:``/``An:`` lines, with or without a separator."""
        strip = level.strip
        line = self._content(index, strip)
        if line is None:
            return None
        named = _QUOTE_SEPARATOR.fullmatch(line) is not None
        if named or _RULE.fullmatch(line):
            head = self._past_blank(index + 1, last, strip)
            if head < last and self._deeper(head, strip):
                return None  # the quote below carries the header, and the run takes this line
            end, fields = self._header_fields(head, last, strip)
            if fields:
                return _Found(end, self._quoted_envelope(fields, level))
            return _Found(index + 1, _nobody(level)) if named else None
        match = _HEADER_LINE.match(line)
        if match is None or _HEADER_NAMES[match.group("key").lower()] not in (
            "from",
            "date",
        ):
            return None
        end, fields = self._header_fields(index, last, strip)
        keys = list(fields)
        if "from" not in fields or len({"date", "to", "cc", "subject"} & set(keys)) < 2:
            return None
        if keys[0] != "from" and keys[1:2] != ["from"]:
            return None  # GMX writes the date first and the sender second; nothing else is a block
        return _Found(end, self._quoted_envelope(fields, level))

    def _header_fields(
        self, first: int, last: int, strip: int
    ) -> tuple[int, dict[str, list[str]]]:
        """Consecutive header lines from ``first``: the line after them, and key to [value, lines]."""
        fields: dict[str, list[str]] = {}
        current = ""
        index = first
        while index < last and not self._deeper(index, strip):
            line = self._content(index, strip, _MAX_HEADER_LINE)
            if line is None:
                break
            if not line.strip():
                # An HTML conversion that puts each header in a <div> leaves a blank line between.
                following = self._header_key(index + 1, last, strip)
                if (
                    fields
                    and following not in ("", "other")
                    and following not in fields
                ):
                    index += 1
                    continue
                break
            match = _HEADER_LINE.match(line)
            if match is not None:
                key = _HEADER_NAMES[match.group("key").lower()]
                if key in fields and key != "other":
                    break  # a second sender is the next message's header
                fields[key] = [_header_value(match.group("value")), line]
                current = key
                index += 1
                continue
            if current in _ADDRESS_FIELDS and _continues(fields[current][0], line):
                fields[current][0] += " " + line.strip()
                fields[current][1] += "\n" + line
                index += 1
                continue
            break
        fields.pop("other", None)
        return index, fields

    def _header_key(self, index: int, last: int, strip: int) -> str:
        if index >= last or self._deeper(index, strip):
            return ""
        line = self._content(index, strip, _MAX_HEADER_LINE)
        match = _HEADER_LINE.match(line) if line else None
        return _HEADER_NAMES[match.group("key").lower()] if match else ""

    def _forward_envelope(
        self, fields: dict[str, list[str]], level: _Level, evidence: str
    ) -> Envelope:
        """A forwarded message's envelope. Its forwarder is the author of the text around it."""
        enclosing = level.envelope
        return Envelope(
            authors=self._author(fields, evidence),
            addressees=self._addressees(fields, evidence),
            passed_on_by=enclosing.authors[0] if enclosing.authors else None,
            passed_on_at=enclosing.said_at,
            said_at=self._said(fields, evidence),
        )

    def _quoted_envelope(self, fields: dict[str, list[str]], level: _Level) -> Envelope:
        return Envelope(
            authors=self._author(fields, _CLIENT),
            addressees=self._addressees(fields, _CLIENT),
            passed_on_by=level.passed_by,
            passed_on_at=level.passed_at,
            said_at=self._said(fields, _CLIENT),
        )

    def _author(self, fields: dict[str, list[str]], evidence: str) -> tuple[Party, ...]:
        # One author: ``authors`` holds two only where two sources disagree.
        if "from" not in fields:
            return ()
        value, cue = fields["from"]
        return parties_of(value, evidence, cue)[:1]

    def _addressees(
        self, fields: dict[str, list[str]], evidence: str
    ) -> tuple[Party, ...]:
        found: list[Party] = []
        seen: set[tuple[str, str]] = set()
        for key in ("to", "cc", "bcc"):
            if key not in fields:
                continue
            value, cue = fields[key]
            for party in parties_of(value, evidence, cue):
                identity = (party.name.casefold(), party.address.casefold())
                if identity not in seen:
                    seen.add(identity)
                    found.append(party)
        return tuple(found)

    def _said(self, fields: dict[str, list[str]], evidence: str) -> Moment | None:
        if "date" not in fields:
            return None
        value = fields["date"][0]
        if evidence == _EXPORTER:
            return _exported_moment(value, self.not_after)
        return stated_moment(value, evidence, not_after=self.not_after)

    # -- attribution lines ----------------------------------------------------

    def _attribution(self, index: int, last: int, level: _Level) -> _Found | None:
        """An attribution starting at ``index``, wrapped over up to three lines; else None."""
        strip = level.strip
        lines: list[str] = []
        for probe in range(index, min(last, index + _ATTRIBUTION_LINES)):
            if self._deeper(probe, strip) or self._blank(probe, strip):
                break
            line = self._content(probe, strip)
            if line is None:
                break
            lines.append(line)
            if not line.rstrip().endswith(":"):
                continue
            if any(_read_attribution(lines[later:]) for later in range(1, len(lines))):
                return None  # it starts on a later line; the scan gets there
            reading = _read_attribution(lines)
            if reading is not None:
                envelope = self._attributed(reading, "\n".join(lines), level)
                return _Found(probe + 1, envelope, reading.strong)
        return None

    def _attributed(self, reading: _Reading, cue: str, level: _Level) -> Envelope:
        said_at = None
        if reading.when:
            said_at = stated_moment(reading.when, _CLIENT, not_after=self.not_after)
        return Envelope(
            authors=parties_of(reading.who, _CLIENT, cue)[:1],
            passed_on_by=level.passed_by,
            passed_on_at=level.passed_at,
            said_at=said_at,
        )

    # -- spans ----------------------------------------------------------------

    def _merged(self, pieces: list[_Piece]) -> tuple[Span, ...]:
        """Neighbouring pieces with one kind, envelope and depth are one span."""
        spans: list[Span] = []
        group: list[_Piece] = []
        for piece in pieces:
            if piece.first >= piece.last:
                continue
            head = group[0] if group else None
            if head is not None and (head.kind, head.envelope, head.depth) == (
                piece.kind,
                piece.envelope,
                piece.depth,
            ):
                group.append(piece)
                continue
            if group:
                spans.append(self._span(group))
            group = [piece]
        if group:
            spans.append(self._span(group))
        return tuple(spans)

    def _span(self, group: list[_Piece]) -> Span:
        start = self.lines[group[0].first].start
        end = self.lines[group[-1].last - 1].end
        head = group[0]
        plain = self._plain(group)
        header_end = plain_header_end = 0
        for piece in group:
            if not piece.header:
                break
            header_end = self.lines[piece.last - 1].end - start
            plain_header_end += sum(
                self.lines[index].end - self._begin(index, piece.strip)
                if plain
                else self.lines[index].end - self.lines[index].start
                for index in range(piece.first, piece.last)
            )
        return Span(
            file=self.file,
            start=start,
            end=end,
            kind=head.kind,
            envelope=head.envelope,
            text=self.text[start:end],
            plain=plain,
            depth=head.depth,
            header_end=header_end,
            plain_header_end=plain_header_end,
        )

    def _plain(self, group: list[_Piece]) -> str:
        """The span without the markers its lines were read under; "" when it had none."""
        marked = any(
            piece.strip
            and any(self.lines[index].marks for index in range(piece.first, piece.last))
            for piece in group
        )
        if not marked:
            return ""
        parts = [
            self.text[self._begin(index, piece.strip) : self.lines[index].end]
            for piece in group
            for index in range(piece.first, piece.last)
        ]
        return "".join(parts)


# --------------------------------------------------------------------------
# Reading attribution lines, dates, names and addresses
# --------------------------------------------------------------------------


def _read_attribution(lines: list[str]) -> _Reading | None:
    """The author and date an attribution states, from its lines joined; None if it is not one."""
    flat = " ".join(" ".join(lines).split())
    if len(flat) > _MAX_CUE or not flat.endswith(":"):
        return None
    lowered = flat.lower()
    if not any(word in lowered for word in _ATTRIBUTION_WORDS):
        return None
    # Gmail breaks "Anna <" / "anna@x>:" across two lines.
    body = _ANGLE_CLOSE.sub(">", _ANGLE_OPEN.sub("<", flat[:-1])).strip()
    return _german_attribution(body) or _english_attribution(body)


def _german_attribution(body: str) -> _Reading | None:
    if body.startswith("Am "):
        cut = body.find(" schrieb ", 3)
        if cut > 3:
            return _dated(body[cut + 9 :], body[3:cut])
        cut = body.find(" hat ", 3)
        if cut > 3 and body.endswith(" geschrieben"):
            return _dated(body[cut + 5 : -12], body[3:cut])
        return None
    cut = body.find(" schrieb am ")
    if cut > 0:
        return _dated(body[:cut], body[cut + 12 :])
    cut = body.find(" hat am ")
    if cut > 0 and body.endswith(" geschrieben"):
        return _dated(body[:cut], body[cut + 8 : -12])
    if body.endswith(" schrieb"):
        return _undated(body[:-8])
    if body.startswith("Zitat von "):
        return _undated(body[10:])
    return None


def _english_attribution(body: str) -> _Reading | None:
    if body.startswith("On ") and body.endswith(" wrote"):
        when, who = _split_on(body[3:-6])
        return _dated(who, when)
    for verb in (" wrote", " writes"):
        if body.endswith(verb):
            return _undated(body[: -len(verb)])
    return None


def _split_on(rest: str) -> tuple[str, str]:
    """``Mon, Jun 7, 2018 at 10:00 AM Anna <a@x>`` as its date and its author.

    Nothing separates the two in Gmail's form, so the date ends after its time
    (with AM/PM and a zone), or, with no time, after its last date or year.
    """
    clock = _CLOCK_IN_TEXT.search(rest)
    if clock is not None:
        cut = _AFTER_CLOCK.match(rest, clock.end()).end()
    else:
        found = None
        for found in _DATE_IN_TEXT.finditer(rest):
            pass
        if found is None:
            return "", rest
        cut = found.end()
    return rest[:cut], rest[cut:].strip().lstrip(",").strip()


def _dated(who: str, when: str) -> _Reading | None:
    who, when = who.strip(), when.strip().strip(",").strip()
    if not any(character.isdigit() for character in when) or not _plausible_author(
        who, 8
    ):
        return None
    return _Reading(who, when, strong=True)


def _undated(who: str) -> _Reading | None:
    """ "Anna Schmidt schrieb:": an attribution only above ``>`` lines, unless it has an address."""
    who = who.strip()
    if not _plausible_author(who, 5):
        return None
    return _Reading(who, "", strong="@" in who)


def _plausible_author(who: str, most_words: int) -> bool:
    if not who or len(who) > _MAX_PARTY or any(mark in who for mark in "?!;"):
        return False
    words = who.split()
    if any(word.strip(".,:\"'()").casefold() in _NOT_A_NAME for word in words):
        return False
    return "@" in who or len(words) <= most_words


def _filing_day(said_at: Moment | None, zone: tzinfo | str) -> date | None:
    """The day the mail's own ``Date`` falls on in the declared zone, or None when unknown."""
    if said_at is None or not said_at.stamp:
        return None
    try:
        moment = time_frame.filed(said_at.stamp, zone)
    except (ValueError, TypeError, OverflowError):
        return None
    return None if moment is None else moment.date()


def _exported_moment(value: str, not_after: date | None) -> Moment | None:
    """The forwarded ``Date`` the exporter wrote: RFC 2822, its offset kept.

    ``policy.default`` re-renders a ``Date`` that stated no zone as ``-0000``,
    so here ``-0000`` cannot be told from a stated UTC. ``parsedate_to_datetime``
    returns both naive, and they are kept naive: a wall time in the declared
    zone, which is how the archive reads a header that states no zone.
    """
    written = value.strip()
    if not written:
        return None
    try:
        moment = parsedate_to_datetime(written)
    except (TypeError, ValueError, IndexError, OverflowError):
        moment = None
    if moment is None or not _CLOCK.search(written.lower()):
        return stated_moment(written, _EXPORTER, not_after=not_after)
    seconds = _SECONDS.search(written) is not None
    return Moment(
        stamp=moment.isoformat(timespec="seconds" if seconds else "minutes"),
        precision="second" if seconds else "minute",
        evidence=_EXPORTER,
        text=written,
    )


def _read_time(written: str, not_after: date | None) -> tuple[str, str] | None:
    """``(stamp, precision)`` for a written date, or None when it does not say one."""
    text = unicodedata.normalize("NFC", written).lower().replace("\xa0", " ")
    if len(text) > _MAX_DATE:
        return None
    days = _read_days(text)
    if len(days) > 1:
        fitting = [day for day in days if not_after is not None and day <= not_after]
        days = fitting if len(fitting) == 1 else []
    if not days:
        return None
    clock = _read_clock(text)
    if clock is False:
        return None
    day = days[0]
    if clock is None:
        return day.isoformat(), "day"
    hour, minute, second, offset = clock
    zone = None if offset is None else timezone(timedelta(minutes=offset))
    moment = datetime(
        day.year, day.month, day.day, hour, minute, second or 0, tzinfo=zone
    )
    if second is None:
        return moment.isoformat(timespec="minutes"), "minute"
    return moment.isoformat(timespec="seconds"), "second"


def _read_days(text: str) -> list[date]:
    """The calendar day a text states: one reading, two for an ambiguous slash date, or none."""
    for pattern in (_ISO_DAY, _DOTTED_DAY, _DAY_MONTH, _MONTH_DAY):
        for match in pattern.finditer(text):
            month = match.group("month")
            number = int(month) if month.isdigit() else _MONTHS[month]
            day = _calendar_day(
                _year(match.group("year")), number, int(match.group("day"))
            )
            if day is not None:
                return [day]
    for match in _SLASH_DAY.finditer(text):
        year = _year(match.group("year"))
        first, second = int(match.group("first")), int(match.group("second"))
        readings: list[date] = []
        for month, day_number in ((second, first), (first, second)):
            day = _calendar_day(year, month, day_number)
            if day is not None and day not in readings:
                readings.append(day)
        if readings:
            return readings
    return []


def _year(text: str) -> int:
    # Decision 7 as briefed: a two-digit year is this century's.
    return int(text) + (2000 if len(text) == 2 else 0)


def _calendar_day(year: int, month: int, day: int) -> date | None:
    if not 1900 <= year <= 2199:
        return None
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _read_clock(text: str) -> tuple[int, int, int | None, int | None] | bool | None:
    """``(hour, minute, second, offset in minutes)``; None when no time is stated, False when a
    stated one is impossible."""
    match = _CLOCK.search(text)
    if match is not None:
        hour, minute = int(match.group("hour")), int(match.group("minute"))
        second = int(match.group("second")) if match.group("second") else None
    else:
        match = _CLOCK_UHR.search(text)
        if match is None:
            return None
        hour, minute, second = (
            int(match.group("hour")),
            int(match.group("minute") or 0),
            None,
        )
    position = match.end()
    if second is not None:
        # "08:00:00.000Z": the fraction sits between the seconds and the zone.
        fraction = _FRACTION.match(text, position)
        if fraction is not None:
            position = fraction.end()
    meridiem = _MERIDIEM.match(text, position)
    if meridiem is not None and not _german_am(text, meridiem):
        position = meridiem.end()
        if 1 <= hour <= 12:
            hour = hour % 12 + (12 if meridiem.group("half") == "p" else 0)
    uhr = _UHR.match(text, position)
    if uhr is not None:
        position = uhr.end()
    if hour > 23 or minute > 59 or (second is not None and second > 59):
        return False
    return hour, minute, second, _zone_offset(text, position)


def _german_am(text: str, meridiem: re.Match[str]) -> bool:
    """ "10:00 am 7. Juni" is German "on": English AM ends the date or comes before a zone."""
    if meridiem.group("half") != "a":
        return False
    rest = text[meridiem.end() :].lstrip(" ,")
    return bool(rest) and _zone_offset(rest, 0) is None


def _zone_offset(text: str, position: int) -> int | None:
    """Minutes east of UTC a time states right after it, or None when it states no zone."""
    match = _ZONE.match(text, position)
    if match is None:
        return None
    if match.group("named"):
        offset = 0
        if match.group("sign"):
            offset = int(match.group("hours")) * 60 + int(match.group("minutes") or 0)
            offset = -offset if match.group("sign") == "-" else offset
    elif match.group("osign"):
        offset = int(match.group("ohours")) * 60 + int(match.group("ominutes"))
        offset = -offset if match.group("osign") == "-" else offset
    else:
        found = _ZONE_MINUTES.get(match.group("word"))
        if found is None:
            return None
        offset = found
    return offset if abs(offset) < 24 * 60 else None


def _header_value(raw: str) -> str:
    return raw.strip().strip("*").strip()


def _continues(value: str, line: str) -> bool:
    """Whether a line goes on with the address list above it: a wrapped ``To:`` or ``Cc:``."""
    text = line.strip()
    if not text or len(text) > _MAX_PARTY:
        return False
    return value.rstrip().endswith((",", ";")) or "@" in text


def _name_and_address(value: str) -> tuple[str, str]:
    for pattern in (_ANGLE_ADDRESS, _MAILTO_ADDRESS, _PAREN_ADDRESS):
        match = pattern.fullmatch(value)
        if match is not None:
            return match.group("name"), match.group("address")
    match = _ADDRESS_THEN_NAME.fullmatch(value)
    if match is not None:
        return match.group("name"), match.group("address")
    match = _BARE_ADDRESS.fullmatch(_unquoted(value))
    if match is not None:
        return "", match.group("address")
    return value, ""


def _unquoted(text: str) -> str:
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'":
        inner = text[1:-1]
        if text[0] == '"':
            inner = inner.replace('\\"', '"').replace("\\\\", "\\")
        return inner.strip()
    return text


def _address_pieces(value: str) -> list[str]:
    if not value:
        return []
    pieces = _split_outside(value, ";")
    if len(pieces) > 1:
        return [piece.strip() for piece in pieces if piece.strip()]
    pieces = [piece.strip() for piece in _split_outside(value, ",") if piece.strip()]
    if len(pieces) <= 1:
        return pieces
    if any("@" in piece for piece in pieces):
        return _rejoin_surnames(pieces)
    if all(len(piece.split()) >= 2 for piece in pieces):
        return pieces
    return [value]


def _split_outside(text: str, separator: str) -> list[str]:
    """``text`` split on ``separator`` where it is outside quotes and brackets."""
    pieces: list[str] = []
    current: list[str] = []
    depth = 0
    quoted = escaped = False
    for character in text:
        if quoted:
            current.append(character)
            if escaped:
                escaped = False
            elif character == "\\":
                escaped = True
            elif character == '"':
                quoted = False
            continue
        if character == '"':
            quoted = True
        elif character in "<[(":
            depth += 1
        elif character in ">])" and depth:
            depth -= 1
        elif character == separator and not depth:
            pieces.append("".join(current))
            current = []
            continue
        current.append(character)
    pieces.append("".join(current))
    return pieces


def _rejoin_surnames(pieces: list[str]) -> list[str]:
    """A bare word before a named address was the surname of "Nachname, Vorname <address>"."""
    joined: list[str] = []
    index = 0
    while index < len(pieces):
        piece = pieces[index]
        following = pieces[index + 1] if index + 1 < len(pieces) else ""
        if (
            "@" not in piece
            and not any(mark in piece for mark in "<[(\"'")
            and _named_address(following)
        ):
            joined.append(f"{piece}, {following}")
            index += 2
            continue
        joined.append(piece)
        index += 1
    return joined


def _named_address(piece: str) -> bool:
    for pattern in (_ANGLE_ADDRESS, _MAILTO_ADDRESS):
        match = pattern.fullmatch(piece)
        if match is not None:
            return bool(match.group("name").strip()) and "@" in match.group("address")
    return False
