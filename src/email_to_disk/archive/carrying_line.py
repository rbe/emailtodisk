"""Which chat line carried a file, read back from ``media_lines`` and checked before it is believed.

Feature 42 §3,
at index time. ``import-chat`` records each link in ``unit_metadata.json``
(``acquire/chat/media_lines.py``): the file, the line's ``ordinal`` among the
burst's own chat spans, and that line's ``minute`` and ``speaker``. A reader
takes the span at ``ordinal`` from the body as it is now and believes the link
only when the span's prefix states the same minute (``CHAT_LINE``'s group 1,
verbatim) and the same speaker (its group ``who``: for a forward, the
forwarder). A link the line disagrees with is refused, and the file is then
carried by no line: unknown beats a guess.

``line_seconds`` reads the second each line was sent at, stored beside the map
under the same rule (``LINE_SECONDS``). Nothing here raises. A map that is no list, an entry that is no mapping, a
field of the wrong type, a ``how`` no writer writes: each is no link.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Mapping, Sequence
from datetime import datetime

from email_to_disk.archive.chat_spans import CHAT_LINE
from email_to_disk.archive.envelope import Envelope, Moment, Party, Span, SpanKind

#: The key ``acquire/chat/media_lines.py`` writes the map under.
MEDIA_LINES = "media_lines"

#: The key ``acquire/chat/media_lines.py`` writes each line's second under:
#: ``[{"ordinal": 2, "time": "2024-03-12 14:41:20"}, ...]``, the declared zone's
#: wall clock, for the lines whose export gave a second. The body is
#: minute-precise by design (the conversation fingerprint is), so the second
#: lives here.
LINE_SECONDS = "line_seconds"

_SECOND_TIME = re.compile(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}")

#: Every ``how`` a writer writes: an import or ``--refresh``, the WhatsApp
#: backfill, and the Telegram reconstruction (decision 4a).
HOWS: tuple[str, ...] = ("export", "body", "reconstructed")


def carrying_line(
    metadata: Mapping | None, file: str, spans: Sequence[Span]
) -> tuple[Span, str] | None:
    """``(the chat span that carried file, how the link was made)``, or None when no line did.

    ``spans`` is the chat body cut by `chat_spans`. A file two entries name is
    carried by neither, as the writer itself decides.
    """
    try:
        return _carrying_line(metadata, file, spans)
    except Exception:  # an odd map is no link; it must never cost the unit its records
        return None


def _carrying_line(
    metadata: Mapping | None, file: str, spans: Sequence[Span]
) -> tuple[Span, str] | None:
    entries = (metadata or {}).get(MEDIA_LINES)
    if not isinstance(entries, list) or not file:
        return None
    named = [
        entry
        for entry in entries
        if isinstance(entry, Mapping) and entry.get("file") == file
    ]
    if len(named) != 1:
        return None
    entry = named[0]
    ordinal, minute, speaker, how = (
        entry.get(k) for k in ("ordinal", "minute", "speaker", "how")
    )
    if type(ordinal) is not int or ordinal < 1 or how not in HOWS:
        return None
    if not isinstance(minute, str) or not isinstance(speaker, str):
        return None
    own = [
        span
        for span in spans
        if span.kind == SpanKind.CHAT.value and not span.reference_only
    ]
    if ordinal > len(own):
        return None
    span = own[ordinal - 1]
    prefix = CHAT_LINE.match(span.text.split("\n", 1)[0].rstrip())
    if prefix is None or prefix.group(1) != minute or prefix.group("who") != speaker:
        return None
    return span, how


def line_seconds(
    metadata: Mapping | None, spans: Sequence[Span]
) -> dict[int, datetime]:
    """``ordinal -> the line's send time to the second`` for each stored entry the body supports.

    ``spans`` is the chat body cut by `chat_spans`. An entry is believed only
    when its ordinal is a real integer naming an own span, its time is exactly
    ``YYYY-MM-DD HH:MM:SS`` and a real moment, and its date and minute are the
    ones the span's prefix states: a body rewritten since the entry was stored
    then contradicts it. An ordinal two entries name is believed for neither.
    The result is naive wall-clock on the declared zone, as the body is. Nothing
    here raises: a list that is no list, an entry that is no mapping, a field of
    the wrong type, each is no second.
    """
    try:
        return _line_seconds(metadata, spans)
    except (
        Exception
    ):  # an odd list is no seconds; it must never cost the unit its records
        return {}


def _line_seconds(
    metadata: Mapping | None, spans: Sequence[Span]
) -> dict[int, datetime]:
    entries = (metadata or {}).get(LINE_SECONDS)
    if not isinstance(entries, list):
        return {}
    own = [
        span
        for span in spans
        if span.kind == SpanKind.CHAT.value and not span.reference_only
    ]
    counts = Counter(
        entry.get("ordinal") for entry in entries if isinstance(entry, Mapping)
    )
    believed: dict[int, datetime] = {}
    for entry in entries:
        if not isinstance(entry, Mapping):
            continue
        ordinal, text = entry.get("ordinal"), entry.get("time")
        if (
            type(ordinal) is not int
            or not 1 <= ordinal <= len(own)
            or counts[ordinal] != 1
        ):
            continue
        if not isinstance(text, str) or _SECOND_TIME.fullmatch(text) is None:
            continue
        try:
            moment = datetime.strptime(text, "%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
        prefix = CHAT_LINE.match(own[ordinal - 1].text.split("\n", 1)[0].rstrip())
        if prefix is None or prefix.group(1) != text[:16]:
            continue
        believed[ordinal] = moment
    return believed


#: A voice note's file as Telegram names it, with the suffix the collision walk may add.
_TELEGRAM_VOICE_FILE = re.compile(
    r"audio_\d+@\d{2}-\d{2}-\d{4}_\d{2}-\d{2}-\d{2}(_\d+)?\.ogg"
)

#: What Telegram writes for a recording sent as a file (``telegram._placeholder``).
_AUDIO_FILE_LINE = "<audio file>"
#: The same with the name of the file, as an import of Signal writes it.
_NAMED_AUDIO_FILE_LINE = "<audio file: "
#: What both imports write for a recording that the app itself marks as a voice note.
_VOICE_NOTE_LINE = "<voice message>"


def is_voice_note(line: str, file: str) -> bool:
    """Whether ``file``, carried by the chat line ``line``, was recorded in the app by its sender.

    Decision 1a makes a voice note its speaker's own words; a recording sent
    as a file is only passed on, and whose words it holds is not stated. The
    two are told apart by what the export states, never by the audio:

    - a line that reads ``<voice message>`` carried a voice note, whatever the
      name of the file: Telegram and Signal mark one in the export;
    - a line that reads ``<audio file>`` carried a file, whatever its name;
    - a file in Telegram's voice form ``audio_N@DD-MM-YYYY_HH-MM-SS.ogg`` is a voice note;
    - an ``.opus`` file is one: WhatsApp records voice notes in it and its
      export says nothing more. A voice note someone forwarded reads the same
      there, and is taken for the sender's own.

    Anything else is a recording sent as a file.
    """
    match = CHAT_LINE.match(line.split("\n", 1)[0].rstrip())
    said = (match.group("text") or "") if match is not None else ""
    if said == _VOICE_NOTE_LINE:
        return True
    if said == _AUDIO_FILE_LINE or said.startswith(_NAMED_AUDIO_FILE_LINE):
        return False
    return bool(_TELEGRAM_VOICE_FILE.fullmatch(file)) or file.lower().endswith(".opus")


def passer(envelope: Envelope) -> tuple[Party | None, Moment | None]:
    """Who passed on what a line carried, and when: its prefix's name and minute.

    The speaker and the line's minute; for a forward, the forwarder and the
    minute it was passed on. A ``(system)`` note names nobody.
    """
    if envelope.passed_on_by is not None:
        return envelope.passed_on_by, envelope.passed_on_at
    return (envelope.authors[0] if envelope.authors else None), envelope.said_at
