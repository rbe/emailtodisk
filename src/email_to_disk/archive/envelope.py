"""Who wrote a stretch of text, to whom, who passed it on, and when.

[Feature 40](../../../docs/features/40-who-said-it-and-when.md): every source is
cut into **spans**, stretches of one file's text with one **envelope**, and a
record takes the envelope of the span its quote lies in. A new source only has
to cut its own text this way; the index and the queries are shared.

This module is the vocabulary and nothing else. Each source cuts its own text:

- ``quoted_history.mail_spans``: a mail body, into the sender's own text,
  quoted blocks and forwarded messages;
- ``chat_spans.chat_spans``: a rendered chat body, one span per message;
- ``letter_cues.document_envelope``: an attachment or imported file, whole;
- ``page_cues.page_envelope``: an imported web page, whole;
- a transcript, whole: a chat voice note takes the envelope of the line that
  carried it (``carrying_line``), any other the people the model named in it
  (``letter_cues.named_envelope``).

Nothing here resolves a name to a person. The index does that, by the rules
``index/people.py`` applies to every other string that names someone. A field
nothing states stays empty: unknown is a value, a guess is not.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Evidence(str, Enum):
    """How a field was known. Declared strongest first, and kept per field."""

    # A human correction (feature 41): `corpus correct --set said_by=...`. First,
    # because it is applied over whatever the text gave, never merged with it.
    REVIEW = "review"
    HEADERS = "headers"  # a mail envelope or a chat export: ground truth
    FORWARDED = "forwarded"  # the exporter's forward markers and the headers they carry
    QUOTED_HEADER = (
        "quoted-header"  # an attribution line or header block a mail client wrote
    )
    LETTER = "letter"  # a document's salutation, closing or date line
    PAGE = "page"  # a web page's own metadata, or the site it was fetched from
    NAMED_IN_TEXT = "named-in-text"  # the model named them in this role, quote verified
    CONVERSATION = (
        "conversation"  # a chat's other members, when no reply target narrows it
    )
    UNKNOWN = "unknown"


#: Strongest first, for a reader that ranks or picks.
EVIDENCE_ORDER: tuple[str, ...] = tuple(member.value for member in Evidence)


class SpanKind(str, Enum):
    OWN = "own"  # the mail sender's own text
    QUOTED = "quoted"  # quoted history in a reply
    FORWARDED = "forwarded"  # a forwarded message
    CHAT = "chat"  # one rendered chat message with its continuation lines
    VOICE = "voice"  # a transcript, whole: a chat voice note takes its line's envelope
    DOCUMENT = "document"  # an attachment or an imported file, whole
    PAGE = "page"  # an imported web page, whole
    OTHER = "other"  # nobody's statement: a chat's header lines, a context marker


@dataclass(frozen=True)
class Party:
    """Someone as the source states them: a name, an address, or both.

    ``cue`` is the text that said so, verbatim - the attribution line, the
    salutation, the ``From:`` line - so the claim can be checked the way a
    quote is.
    """

    name: str = ""
    address: str = ""
    evidence: str = Evidence.UNKNOWN.value
    cue: str = ""

    @property
    def value(self) -> str:
        """``Name <address>``, or whichever half is known."""
        if self.name and self.address:
            return f"{self.name} <{self.address}>"
        return self.name or self.address


@dataclass(frozen=True)
class Moment:
    """When something was written, said or passed on, as the source states it.

    ``stamp`` is ISO 8601: with its offset when the source stated one (a mail
    ``Date``); a wall time without offset when it stated none (a chat minute, a
    quoted header), which the index reads in the declared zone; a bare date
    when only the day is stated (a letter's date line). ``text`` is what the
    source wrote when the stamp was read from prose.
    """

    stamp: str = ""
    precision: str = ""  # second | minute | day
    evidence: str = Evidence.UNKNOWN.value
    text: str = ""


@dataclass(frozen=True)
class NamedInText:
    """A person the model named in one document, in one role, with a verified quote.

    The schema 7 document participant, reduced to what an envelope reads, so
    this module does not import the analysis package (which imports ``archive``).
    """

    name: str
    address: str
    role: str  # sender | recipient | mentioned
    quote: str


@dataclass(frozen=True)
class Envelope:
    """Who wrote a span, to whom, who passed it on, and when. Empty means unknown.

    ``authors`` holds several parties when a source states several (a web
    page's author list, the senders the model named in a document), or when
    two sources disagree - a letter's closing and the model's named sender -
    and ``disputed`` then names the field (``author``, ``addressees``). Both
    are shown; neither is chosen.

    ``signed_by`` is the signer of an "i.A."/"i.V." letter, kept beside the
    organisation that is its author. ``passed_on_by``/``passed_on_at`` are the
    forwarder of a forwarded message, or the sender of the mail a document was
    attached to. ``public`` is a web page's audience: addressed to no one in
    particular, which is not the same as unknown.
    """

    authors: tuple[Party, ...] = ()
    addressees: tuple[Party, ...] = ()
    passed_on_by: Party | None = None
    passed_on_at: Moment | None = None
    signed_by: Party | None = None
    said_at: Moment | None = None
    public: bool = False
    disputed: frozenset[str] = frozenset()


UNKNOWN_ENVELOPE = Envelope()


@dataclass(frozen=True)
class Span:
    """A stretch of one file's text with one envelope.

    ``start``/``end`` are character offsets into the file's text as the
    pipeline reads it (UTF-8, undecodable bytes dropped), and
    ``text == source[start:end]``. A source's spans come in text order and
    cover it without gap or overlap; the header that introduces a quoted or
    forwarded block belongs to that block.

    ``plain`` is ``text`` without what a mail client added to it - the ``>``
    markers of a quoted block - so a quote that runs across two quoted lines
    is still found. Empty means the same as ``text``.

    ``depth`` is the quoting level (0 for text that is not quoted).
    ``reference_only`` marks text acquisition carried in as context the model
    was told not to extract from (a chat's previous burst).

    ``voice_link`` is, for a ``voice`` span in a chat, where the link to the
    line it takes its envelope from came from (``media_lines``' ``how``:
    ``export``, ``body`` or ``reconstructed``); "" when no line carries it.

    ``header_end`` is, for a quoted or forwarded block, where the header that
    introduces it ends: an offset into ``text``, at a line's start, 0 when the
    block has no header. ``plain_header_end`` is the same place in ``plain``
    (in ``text`` when ``plain`` is empty). A search passage leaves the header
    out (feature 42 §4): the attribution line is the mail client's, not the
    quoted author's words.
    """

    file: str
    start: int
    end: int
    kind: str
    envelope: Envelope
    text: str
    plain: str = ""
    depth: int = 0
    reference_only: bool = False
    voice_link: str = ""
    header_end: int = 0
    plain_header_end: int = 0

    def searchable(self) -> tuple[str, ...]:
        """The texts a quote is looked for in: the span, and its plain form when that differs."""
        if self.plain and self.plain != self.text:
            return (self.text, self.plain)
        return (self.text,)


def partition_problem(source: str, spans: tuple[Span, ...] | list[Span]) -> str:
    """The first way ``spans`` fail to cut ``source`` cleanly, or "" when they do.

    For tests and for a reader that wants to trust the offsets: in order, no gap,
    no overlap, the whole text covered, and each span's ``text`` the slice it
    claims. An empty source is covered by no spans.
    """
    position = 0
    for index, span in enumerate(spans):
        if span.start != position:
            return f"span {index} starts at {span.start}, expected {position}"
        if span.end < span.start:
            return f"span {index} ends before it starts"
        if source[span.start : span.end] != span.text:
            return f"span {index} text is not source[{span.start}:{span.end}]"
        position = span.end
    if position != len(source):
        return f"spans end at {position}, source is {len(source)} characters"
    return ""
