"""A rendered chat body, cut into one span per message.

[Feature 40](../../../docs/features/40-who-said-it-and-when.md)'s chat row.
``import-chat`` writes each burst as ``message_body.txt`` (``render_segment``):
two ``#`` header lines and a blank line, then the previous burst's tail between
the two context markers when there is one, then one line per message::

    [YYYY-MM-DD HH:MM] Who (forwarded from X) (reply to YYYY-MM-DD HH:MM Name): text

with either marker left out when the export stated neither. A line without that
prefix continues the message above it: that is how a multi-line message was
written.

**The prefix is the export's own statement**, the class of fact a mail header
is, so everything read from it is ``headers`` evidence:

- **Who wrote it** is the speaker, and nobody for a ``(system)`` note. A
  forward is the text of whoever it was forwarded from, and the speaker is who
  passed it on, at that minute. When it was first written is not stated, so
  ``said_at`` stays empty. Review RC2 made the forwarder the speaker; the
  envelope keeps both instead.
- **To whom** is the reply target when the export names one. Otherwise,
  including a reply whose target the export left out, it is everyone else who
  spoke in the conversation, as ``conversation`` evidence: in a group chat,
  everyone was addressed (decision 4). The caller supplies those names, because
  one burst does not hold them all. A reply to the message's own speaker, or
  to a ``(system)`` note, names nobody new and counts as no target. A forward
  states no addressee: whom its author wrote to is not stated, and the group
  it was passed on to is the forwarder's audience. A ``(system)`` note
  addresses nobody, because nobody wrote it.
- **When** is the line's minute, on the declared zone's clock.

**Headers and markers are nobody's statement.** They belong to no message, as
the importer's ``_rendered_messages`` already decided, and are ``other`` spans.
The previous burst's messages are ``reference_only``: ``split_context`` lifted
them out of the text the model was told to extract from.

**The rendered format cannot tell everything apart, and this module does not
guess.** A line of a message's text that begins like a prefix, or is exactly a
context marker, is written escaped with a leading backslash
(``acquire/chat/body_lines.py``, review RC22), so it matches neither and stays
in its message. Only a body written before that escape can still hold one
unescaped, and there it starts a message, or ends one, until ``import-chat
--refresh --reparse`` rewrites the body. A display name holding ``": "`` is
cut at its first colon. Both are read exactly as the importer reads them.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from datetime import datetime
from functools import lru_cache
import re

from email_to_disk.archive.envelope import (
    UNKNOWN_ENVELOPE,
    Envelope,
    Evidence,
    Moment,
    Party,
    Span,
    SpanKind,
)
from email_to_disk.archive.units import BODY_FILENAME

#: The prefix that starts a rendered message: the inverse of the importer's
#: ``_line``, which imports it from here so it exists once. Both markers are
#: lazy, so the text is everything after the first ``): `` that closes them -
#: text of its own holding "(siehe oben): " stays text. A message with no text
#: (a voice note) renders as ``[time] Name:``.
CHAT_LINE: re.Pattern[str] = re.compile(
    r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2})\] "
    r"(?P<who>.+?)"
    r"(?: \(forwarded from .+?\))?"
    r"(?: \(reply to .+?\))?"
    r":(?: (?P<text>.*))?$"
)

#: The markers ``CHAT_LINE`` let through between the speaker and the colon,
#: read apart. Matched against exactly that stretch, it splits it the way
#: ``CHAT_LINE`` did, because the same alternatives are tried in the same order.
_MARKERS = re.compile(
    r"(?: \(forwarded from (?P<forwarded_from>.+?)\))?"
    r"(?: (?P<reply_marker>\(reply to (?P<reply>.+?)\)))?"
)

#: A reply marker that names its target: the target's minute, then its speaker.
#: The other form ``_line`` writes is "a message not in this export".
_REPLY_TARGET = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2} (?P<name>.+)")

#: What ``_line`` writes in place of a speaker for a notice the export inserted.
_SYSTEM = "(system)"


def chat_spans(
    text: str,
    *,
    members: Sequence[str] = (),
    file: str = BODY_FILENAME,
) -> tuple[Span, ...]:
    """Cut a rendered chat body into one span per message, and nobody's text between.

    ``text`` is a chat unit's ``message_body.txt`` as the pipeline reads it.
    ``members`` is everyone who spoke in this conversation across the archive:
    the addressees of a message that names no reply target.

    Each message - its prefix line, every continuation line, and the newline
    that ends the last one - is a ``chat`` span. Header lines, blank lines
    before the first message and the context markers are ``other`` spans with
    an unknown envelope.

    The spans always cut ``text`` cleanly (``partition_problem`` is empty), and
    nothing here raises: text this cannot read is one ``other`` span.
    """
    # Imported here: the analysis package imports ``archive``. And before the
    # guard below, so a broken install fails loudly instead of reading every
    # body as nobody's text.
    from email_to_disk.analysis.context_block import (
        CONTEXT_BEGIN,
        CONTEXT_END,
        split_context,
    )

    source = text if isinstance(text, str) else ""
    try:
        return _cut(
            source,
            _speakers(members),
            file,
            (CONTEXT_BEGIN, CONTEXT_END),
            split_context,
        )
    except Exception:
        # The promise is a clean cut, never an exception, and text nobody can
        # be shown to have said is nobody's statement.
        if not source:
            return ()
        return (
            Span(
                file=file,
                start=0,
                end=len(source),
                kind=SpanKind.OTHER.value,
                envelope=UNKNOWN_ENVELOPE,
                text=source,
            ),
        )


def _cut(
    text: str,
    members: tuple[str, ...],
    file: str,
    markers: tuple[str, str],
    split_context: Callable[[str], tuple[str, str]],
) -> tuple[Span, ...]:
    lifted = _lifted(text, markers, split_context)
    # Where each span starts. It ends where the next one starts.
    starts: list[tuple[int, str, Envelope]] = []
    continues = False  # whether a line without a prefix belongs to the span above
    for start, line in _lines(text):
        content = line.rstrip()
        if content in markers:
            starts.append((start, SpanKind.OTHER.value, UNKNOWN_ENVELOPE))
            continues = False
            continue
        match = CHAT_LINE.match(content)
        if match is not None:
            starts.append(
                (start, SpanKind.CHAT.value, _envelope(content, match, members))
            )
            continues = True
        elif not continues:
            starts.append((start, SpanKind.OTHER.value, UNKNOWN_ENVELOPE))
            continues = True
    ends = [following for following, _, _ in starts[1:]] + [len(text)]
    return tuple(
        Span(
            file=file,
            start=start,
            end=end,
            kind=kind,
            envelope=envelope,
            text=text[start:end],
            reference_only=start in lifted,
        )
        for (start, kind, envelope), end in zip(starts, ends, strict=True)
    )


def _lines(text: str) -> Iterator[tuple[int, str]]:
    """``(offset, line)`` per line, without its newline.

    Only ``\\n`` ends a line: it is what ``render_segment`` joins with, so any
    other separator inside a message is that message's text.
    """
    start = 0
    while start < len(text):
        newline = text.find("\n", start)
        if newline == -1:
            yield start, text[start:]
            return
        yield start, text[start:newline]
        start = newline + 1


def _lifted(
    text: str,
    markers: tuple[str, str],
    split_context: Callable[[str], tuple[str, str]],
) -> range:
    """The offsets ``split_context`` lifts out of the extraction region, if any.

    Whether there is a block is ``split_context``'s own answer: it hands the
    text back unchanged when it finds none. Where the block lies is
    ``context_bounds``', the locator ``split_context`` itself uses, so a
    marker's words inside a message move neither.
    """
    from email_to_disk.analysis.context_block import context_bounds

    if split_context(text)[1] == text:
        return range(0)
    bounds = context_bounds(text)
    if bounds is None:
        return range(0)
    begin, end = bounds
    return range(begin + len(markers[0]), end)


def _speakers(members: Sequence[str]) -> tuple[str, ...]:
    """The caller's names, once each, without blanks or the system placeholder."""
    if isinstance(members, str):
        members = (members,)
    names: list[str] = []
    for name in members or ():
        if (
            isinstance(name, str)
            and name.strip()
            and name != _SYSTEM
            and name not in names
        ):
            names.append(name)
    return tuple(names)


def _envelope(line: str, match: re.Match[str], members: tuple[str, ...]) -> Envelope:
    """What one prefix states: who wrote the message, to whom, who passed it on, and when."""
    if match.start("text") == -1:  # no text, as a voice note: "[time] Name:"
        colon = match.end() - 1
        cue = line[: colon + 1]
    else:
        colon = match.start("text") - 2
        cue = line[: colon + 2]
    headers = Evidence.HEADERS.value
    who = match.group("who")
    marked = _MARKERS.fullmatch(line, match.end("who"), colon)
    forwarded_from = (marked.group("forwarded_from") if marked else None) or ""
    reply = (marked.group("reply") if marked else None) or ""
    reply_marker = (marked.group("reply_marker") if marked else None) or ""

    minute = _minute(match.group(1))
    speaker = None if who == _SYSTEM else Party(name=who, evidence=headers, cue=cue)
    if forwarded_from:
        # Whom the original author wrote to is not stated. The reply target or
        # the group is whom the forwarder passed it on to, which is not the
        # same field: a mail forward's addressees are its original's To/Cc.
        return Envelope(
            authors=(Party(name=forwarded_from, evidence=headers, cue=cue),),
            passed_on_by=speaker,
            passed_on_at=minute,
        )
    if speaker is None:
        # A notice the export inserted: nobody wrote it, so nobody was addressed.
        return Envelope(said_at=minute)
    return Envelope(
        authors=(speaker,),
        addressees=_addressees(reply, reply_marker, who, members),
        said_at=minute,
    )


def _addressees(
    reply: str, reply_marker: str, who: str, members: tuple[str, ...]
) -> tuple[Party, ...]:
    """The reply target the export names, else everyone else in the conversation."""
    found = _REPLY_TARGET.fullmatch(reply)
    target = found.group("name") if found else ""
    if target.strip() and target != _SYSTEM and target != who:
        return (Party(name=target, evidence=Evidence.HEADERS.value, cue=reply_marker),)
    return _everyone_else(who, members)


@lru_cache(maxsize=1024)
def _everyone_else(who: str, members: tuple[str, ...]) -> tuple[Party, ...]:
    """The members but ``who``, as ``conversation`` parties: one tuple per speaker, not per line.

    ``Party`` is frozen, so the lines of one speaker can share it.
    """
    conversation = Evidence.CONVERSATION.value
    return tuple(
        Party(name=name, evidence=conversation) for name in members if name != who
    )


def _minute(stamp: str) -> Moment | None:
    """The line's minute as a wall time, or None when it names no real minute."""
    try:
        when = datetime.strptime(stamp, "%Y-%m-%d %H:%M")
    except ValueError:
        return None
    return Moment(
        stamp=when.isoformat(timespec="minutes"),
        precision="minute",
        evidence=Evidence.HEADERS.value,
        text=f"[{stamp}]",
    )
