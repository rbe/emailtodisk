"""Which line of a chat burst carried which file: ``media_lines`` in ``unit_metadata.json``.

Feature 42 §3.
A voice note's transcript is someone's words only once the archive knows the
line that carried the file, and the line cannot be found again by its text:
Telegram writes every voice note as ``[t] Anna: <voice message>``. So import
records it::

    {"file": "audio_1.ogg", "source": "voice_messages/audio_1.ogg",
     "message_id": "message102", "ordinal": 2, "minute": "2024-03-12 14:41",
     "speaker": "Anna", "how": "export"}

``ordinal`` is the line's 1-based place among ``chat_spans(body)``'s chat spans
that are not ``reference_only``, counted on the body on disk, so import and
index agree by construction. ``minute`` and ``speaker`` are the line's own
prefix (``CHAT_LINE``'s group 1 and ``who``; for a forward, the forwarder), the
cross-check a reader makes before it believes the link. ``how`` says where the
link came from: ``export`` (an import or ``--refresh``), ``body``
(``--backfill-media-lines`` on WhatsApp) or ``reconstructed`` (Telegram without
the export, decision 4a: only where nothing contradicts it, the file name's
stamp and another speaker's line in the same minute included, see
``reconstructed_telegram_lines``; a refresh keeps it until the export restates
it or the stamp or such a line refuses it, see ``carried_forward``).

**A file two lines could have carried is linked to neither.** Unknown beats a
guess: one ``file`` appears in a map at most once.

The map is metadata, not identity: ``segment_identity`` digests the body only,
and ``unit_metadata.json`` is no source ``--redo-changed-sources`` reads, so
writing it re-analyses nothing.
"""

from __future__ import annotations

import filecmp
import json
import re
import shutil
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from email_to_disk.acquire.attachments import collision_candidates, is_sidecar_shaped
from email_to_disk.acquire.chat import whatsapp
from email_to_disk.acquire.chat.messages import ChatMessage
from email_to_disk.archive import layout
from email_to_disk.archive.carrying_line import LINE_SECONDS, line_seconds
from email_to_disk.archive.chat_spans import CHAT_LINE, chat_spans
from email_to_disk.archive.envelope import Span, SpanKind
from email_to_disk.archive.provenance import is_audio_name
from email_to_disk.archive.storage import (
    BODY_FILENAME,
    UNIT_METADATA_FILENAME,
    ArchiveStorage,
    UnitKind,
)
from email_to_disk.archive.units import (
    PIPELINE_OUTPUT_NAMES,
    atomic_write_text,
    read_unit_kind,
)

#: Where a link came from.
HOW_EXPORT = "export"
HOW_BODY = "body"
HOW_RECONSTRUCTED = "reconstructed"

#: The key in ``unit_metadata.json``.
MEDIA_LINES = "media_lines"


# ---------------------------------------------------------------------------
# Lines and their ordinals
# ---------------------------------------------------------------------------


def own_lines(body: str) -> dict[int, tuple[int, Span]]:
    """Start offset -> ``(ordinal, span)`` for every own chat span of ``body``.

    Own: a ``chat`` span that is not ``reference_only``. A system note counts;
    so does a span an unescaped pasted prefix started in a body written before
    RC22's escape (``archive/chat_spans.py``).
    """
    lines: dict[int, tuple[int, Span]] = {}
    for span in chat_spans(body):
        if span.kind == SpanKind.CHAT.value and not span.reference_only:
            lines[span.start] = (len(lines) + 1, span)
    return lines


def _prefix(span: Span) -> tuple[str, str] | None:
    """``(minute, speaker)`` as the span's first line states them."""
    match = CHAT_LINE.match(span.text.split("\n", 1)[0].rstrip())
    if match is None:
        return None
    return match.group(1), match.group("who")


def _entry(
    file: str, source: str, message_id: str, ordinal: int, span: Span, how: str
) -> dict | None:
    prefix = _prefix(span)
    if prefix is None:
        return None
    minute, speaker = prefix
    return {
        "file": file,
        "source": source,
        "message_id": message_id,
        "ordinal": ordinal,
        "minute": minute,
        "speaker": speaker,
        "how": how,
    }


def _each_file_once(entries: list[dict]) -> list[dict]:
    """The entries whose file no other entry names: which line carried it is otherwise not known."""
    counts = Counter(entry["file"] for entry in entries)
    return [entry for entry in entries if counts[entry["file"]] == 1]


def _found_at(
    body: str, rendered: str, cursor: int, starts: dict[int, tuple[int, Span]]
) -> int | None:
    """Where ``rendered`` stands in ``body`` as a whole message: at a line's start, to its end."""
    position = body.find(rendered, cursor)
    while position != -1:
        end = position + len(rendered)
        if position in starts and (end == len(body) or body[end] == "\n"):
            return position
        position = body.find(rendered, position + 1)
    return None


def _placed(
    messages: Sequence[tuple[ChatMessage, Sequence[str]]], body: str
) -> Iterable[tuple[ChatMessage, int, Span]]:
    """Each own message with the ordinal and span it stands at in ``body``.

    A message is found at the first own span at or after the previous one's
    end that starts with one of its renderings, so two identical lines - every
    Telegram voice note in one minute - are told apart by order.
    """
    starts = own_lines(body)
    cursor = 0
    for message, renderings in messages:
        found = None
        for rendered in renderings:
            position = _found_at(body, rendered, cursor, starts)
            if position is not None:
                found = (position, len(rendered))
                break
        if found is None:
            # ``_line`` always writes ``[time] who:``, so this is defensive.
            continue
        position, length = found
        cursor = position + length
        ordinal, span = starts[position]
        yield message, ordinal, span


def second_lines(
    messages: Sequence[tuple[ChatMessage, Sequence[str]]],
    body: str,
    clock: Callable[[ChatMessage], str],
) -> list[dict]:
    """``line_seconds`` for one burst: ``{"ordinal", "time"}`` for each own message whose export gave a second.

    ``clock`` writes a message's send time as ``YYYY-MM-DD HH:MM:SS`` on the
    declared zone's wall clock, the clock the body's minute is written on. A
    message whose export gave only the minute stores nothing, so a burst of such
    an export has an empty list. The ordinal is the one ``media_lines`` uses.
    """
    return [
        {"ordinal": ordinal, "time": clock(message)}
        for message, ordinal, _ in _placed(messages, body)
        if message.second_stated
    ]


def seconds_carried_forward(
    computed: list[dict], stored: dict, body: str, *, before: str | None = None
) -> list[dict]:
    """``computed`` plus each stored second a refresh's export could not restate.

    A refresh from an export that gives no second for a line (the same chat
    exported again from a phone that shows minutes) says nothing against the
    second an earlier export gave, so a stored entry is kept for an ordinal
    ``computed`` does not name, when the body as it stands still supports it
    (``carrying_line.line_seconds``). ``before`` is the body a refresh has just
    replaced: after a rewrite a stored ordinal counts the old body's lines, so
    it is believed only when no own line was added, removed or moved
    (``_same_lines``). The export's own second always wins.
    """
    if before is not None and not _same_lines(before, body):
        return computed
    named = {entry["ordinal"] for entry in computed}
    believed = line_seconds(stored, chat_spans(body))
    kept = [
        {"ordinal": ordinal, "time": f"{moment:%Y-%m-%d %H:%M:%S}"}
        for ordinal, moment in believed.items()
        if ordinal not in named
    ]
    return (
        sorted([*computed, *kept], key=lambda entry: entry["ordinal"])
        if kept
        else computed
    )


def link_messages(
    messages: Sequence[tuple[ChatMessage, Sequence[str]]],
    body: str,
    destinations: dict[str, str],
) -> list[dict]:
    """The map for one burst: each own message, found by offset, with the files it carried.

    ``messages`` are the burst's own messages in order, each with the ways
    ``_line`` renders it (escaped first, then as a body written before the
    escape held it). A message is found at the first own span at or after the
    previous one's end that starts with one of them, so two identical lines -
    every Telegram voice note in one minute - are told apart by order.
    ``destinations`` maps an attachment as the export wrote it to the unit
    file it is; one missing there is unlinked.
    """
    entries: list[dict] = []
    for message, ordinal, span in _placed(messages, body):
        for name in dict.fromkeys(message.attachments):
            file = destinations.get(name)
            if not file:
                continue
            entry = _entry(file, name, message.message_id, ordinal, span, HOW_EXPORT)
            if entry is not None:
                entries.append(entry)
    return _each_file_once(entries)


def attachments_of(messages: Iterable[ChatMessage]) -> list[str]:
    """Every attachment the burst's own messages name, once per message."""
    return [name for message in messages for name in dict.fromkeys(message.attachments)]


def stated_names(messages: Iterable[ChatMessage]) -> dict[str, str]:
    """``export path -> file name`` for the files whose export states a name of their own."""
    return {
        path: name
        for message in messages
        for path, name in zip(message.attachments, message.attachment_names)
    }


# ---------------------------------------------------------------------------
# Destinations: which unit file an export path is
# ---------------------------------------------------------------------------


def stored_sources(metadata: dict) -> dict[str, str]:
    """``source -> file`` from a stored map, for the links that name their source."""
    found: dict[str, str] = {}
    # A map that is no list (edited by hand, or another writer's) is no map:
    # the refresh then rebuilds it, where a TypeError would stop the whole run.
    entries = metadata.get(MEDIA_LINES)
    for entry in entries if isinstance(entries, list) else []:
        if isinstance(entry, dict) and entry.get("source") and entry.get("file"):
            found.setdefault(str(entry["source"]), str(entry["file"]))
    return found


#: Names that the import or a later step writes into the unit itself. A file of the
#: export never gets one, because it would be written over.
_OWN_NAMES = frozenset(
    name.casefold() for name in (BODY_FILENAME, *PIPELINE_OUTPUT_NAMES)
)


def _written_over(name: str) -> bool:
    """``convert`` also writes ``scan.pdf.md`` beside ``scan.pdf``."""
    return name.casefold() in _OWN_NAMES or is_sidecar_shaped(name)


def _copy_whole(source: Path, target: Path) -> None:
    """Copy a file, and leave no part of it under its name when that fails.

    ``convert`` would read the part, and the next import would take it for
    another file of the same name.
    """
    try:
        shutil.copy2(source, target)
    except BaseException:
        target.unlink(missing_ok=True)
        raise


class Destinations:
    """Where each export path of one burst lands in its unit, decided once per write.

    First the stored map (``source -> file``), when that file is still in the
    unit. Then, for a copy, the collision walk (``place``); for a file the
    export no longer has, its basename when the stored ``documents`` list it
    and no other own line names that basename (``kept``).
    """

    def __init__(
        self,
        unit_dir: Path,
        stored: dict,
        names: Sequence[str],
        file_names: dict[str, str] | None = None,
    ) -> None:
        self.unit_dir = unit_dir
        self.sources = stored_sources(stored)
        #: export path -> the name to store it under, where the export states one.
        self.file_names = file_names or {}
        self.documents = {str(d) for d in (stored.get("documents") or [])}
        self.basenames = Counter(Path(name).name for name in dict.fromkeys(names))
        #: unit file -> the export path it is, so no second path reuses it.
        self.taken: dict[str, str] = {
            file: source for source, file in self.sources.items()
        }

    def _stored(self, name: str) -> str | None:
        file = self.sources.get(name)
        if file and (self.unit_dir / file).is_file():
            self.taken[file] = name
            return file
        return None

    def file_name(self, name: str) -> str:
        """The name that the file of an export path gets when nothing has it yet."""
        return self.file_names.get(name) or Path(name).name

    def _free_for(self, candidate: str, name: str) -> bool:
        return self.taken.get(candidate, name) == name

    def place(self, name: str, resolved: Path) -> tuple[str, bool]:
        """The unit file ``resolved`` is, copying it in when no file there holds its bytes.

        Walks ``NAME``, ``NAME_2``, ... in ``collision_candidates``' order. A
        candidate another export path already is, is passed over; the first
        holding the same bytes is reused, and the first free one is copied to.
        So a refresh never adds a copy, and two different files under one
        basename are two files. ``(file, copied)``.
        """
        stored = self._stored(name)
        if stored is not None:
            return stored, False
        for candidate in collision_candidates(self.file_name(name)):
            if _written_over(candidate) or not self._free_for(candidate, name):
                continue
            path = self.unit_dir / candidate
            if not path.exists():
                # The resolved path, so what is copied is what was checked.
                _copy_whole(resolved, path)
                self.taken[candidate] = name
                return candidate, True
            if path.is_file() and filecmp.cmp(path, resolved, shallow=False):
                self.taken[candidate] = name
                return candidate, False
        raise AssertionError("collision_candidates never ends")  # pragma: no cover

    def kept(self, name: str) -> str | None:
        """The unit file an export path already is, without the export's copy of it."""
        stored = self._stored(name)
        if stored is not None:
            return stored
        base = Path(name).name
        if (
            self.basenames[base] == 1
            and base in self.documents
            and self._free_for(base, name)
            and (self.unit_dir / base).is_file()
        ):
            self.taken[base] = name
            return base
        return None


# ---------------------------------------------------------------------------
# --backfill-media-lines: older units, from the archive alone
# ---------------------------------------------------------------------------


@dataclass
class MediaLinesBackfillReport:
    #: Units given a map (by a dry run: that would be).
    units: int = 0
    #: WhatsApp files linked to a line by their marker (``how: body``).
    linked: int = 0
    #: Telegram voice notes linked where nothing contradicts it (``how: reconstructed``).
    reconstructed: int = 0
    #: WhatsApp files no line of their body can be shown to have carried.
    unlinked: int = 0
    #: Units that already hold a map, left as they are.
    already_had: int = 0
    #: Files of Telegram units still unlinked: their line is found again only from the export.
    awaiting_export: int = 0
    #: Units whose body could not be read.
    unreadable: int = 0


def whatsapp_lines(body: str, files: Sequence[str]) -> list[dict]:
    """The map a WhatsApp body states: each own line's attachment markers, by basename.

    The body keeps every marker as the export wrote it, in all three forms
    ``whatsapp._ATTACHMENT`` reads. ``NAME`` is matched to the unit's file
    ``Path(NAME).name``; a basename two own lines name links neither.
    """
    present = set(files)
    entries: list[dict] = []
    for ordinal, span in own_lines(body).values():
        names = [
            (match.group("name") or match.group("name2") or "").strip()
            for match in whatsapp._ATTACHMENT.finditer(span.text)
        ]
        for base in dict.fromkeys(Path(name).name for name in names if name):
            entry = _entry(base, "", "", ordinal, span, HOW_BODY)
            if entry is not None:
                entries.append(entry)
    return [entry for entry in _each_file_once(entries) if entry["file"] in present]


#: The text Telegram writes for a voice note whose file came with the export
#: (``telegram._placeholder``), and for an audio file sent as a file.
TELEGRAM_VOICE_LINE = "<voice message>"
TELEGRAM_AUDIO_FILE_LINE = "<audio file>"

#: A voice note's file as Telegram names it: ``audio_N@DD-MM-YYYY_HH-MM-SS.ogg``.
#: A name the collision walk suffixed (``..._2.ogg``) is not this form.
TELEGRAM_VOICE_FILE = re.compile(r"audio_\d+@\d{2}-\d{2}-\d{4}_\d{2}-\d{2}-\d{2}\.ogg")


#: The stamp's parts. The minute rule leaves the seconds out (the body's line has
#: none); the second rule reads them against the stored ``line_seconds``.
#: Matched against the whole name, so only Telegram's voice form is read.
_STAMP = re.compile(
    r"audio_\d+@(?P<d>\d{2})-(?P<mo>\d{2})-(?P<y>\d{4})_(?P<h>\d{2})-(?P<mi>\d{2})-(?P<s>\d{2})\.ogg"
)


def _line_text(span: Span) -> str | None:
    """The text of a one-line span after its prefix, or None for any other span."""
    match = CHAT_LINE.match(span.text.rstrip("\n"))
    return None if match is None else (match.group("text") or "")


def _lone_audio_file(unit_dir: Path, metadata: dict) -> str | None:
    """The unit's one audio file, or None when anything leaves a second one possible.

    The file must be listed in ``documents`` and be on disk. A listed audio
    file the folder no longer holds refuses: the one that is left may have
    been that other line's. So does an audio file lying in the folder that
    ``documents`` does not list, which is counted but never the link.
    """
    documents = metadata.get("documents")
    listed = (
        {str(d) for d in documents if is_audio_name(str(d))}
        if isinstance(documents, list)
        else set()
    )
    try:
        in_folder = {
            path.name for path in unit_dir.iterdir() if is_audio_name(path.name)
        }
    except OSError:
        return None
    if len(listed) != 1 or in_folder != listed:
        return None
    [file] = listed
    return file if (unit_dir / file).is_file() else None


def stamp_contradicts(file: str, minute: str) -> bool:
    """Whether the stamp in a voice file's name refuses the line's minute.

    Feature 42 §3, path 3. The owner confirmed on 22 November 2026 that the
    stamp is the local time of sending. The body's minute is the declared
    ``time_zone``'s wall clock (``importer._line`` writes ``_wall(sent_at,
    zone)`` with ``%H:%M``), so both are wall-clock readings of one zone and
    are compared as such: as naive values, never through the machine's zone and
    never through an offset, so a DST change does not enter.

    The line's minute is the send time floored to the minute
    (``importer._line``) and the stamp is that same time to the second, so an
    honest stamp has exactly the line's date and minute: there is no rounding
    to absorb. **No tolerance**: a stamp whose date and minute differ from the
    line's, by one minute or by a day, contradicts.

    A name that is not wholly in Telegram's voice form (a path, junk around it,
    another form), one whose date or time does not exist, or a line minute that
    is no date, contradicts nothing: the link is then decided as it was before
    this check.
    """
    match = _STAMP.fullmatch(file)
    if match is None:
        return False
    try:
        stamped = datetime(
            int(match["y"]),
            int(match["mo"]),
            int(match["d"]),
            int(match["h"]),
            int(match["mi"]),
        )
        line = datetime.strptime(minute, "%Y-%m-%d %H:%M")
    except ValueError:
        return False
    return stamped != line


#: What Telegram writes for a media message with no caption (``telegram._placeholder``),
#: and the kinds whose file is never an audio recording: a picture, a video, an
#: animation, a sticker, a round video. ``file``, ``audio file`` and ``voice
#: message`` are not listed: any of those can be, or be taken for, the voice file.
_NON_AUDIO_KINDS = frozenset(
    {"photo", "video", "animation", "sticker", "video message"}
)
_PLACEHOLDER = re.compile(r"<(?P<kind>[^<>,\n]+)(?:, not included in the export)?>")


def _could_have_carried_a_voice_file(span: Span) -> bool:
    """Whether a line of the body could be the one a lone voice file came with.

    No only for a line that is just the placeholder of a picture, video,
    animation or sticker, which has one media and no caption. Every other line
    stays a candidate: one with words of its own, which may be a caption, and
    every voice or audio placeholder, whether or not the export left its file
    out (a refresh from an export made without media writes that placeholder
    over a line whose file the unit kept). So does a ``(system)`` line: the
    body cannot tell a service message from a message that had no sender (the
    first message of a Telegram page after the first, ``joined`` and so
    nameless, is written ``(system): <caption>``), so a "system note" is never
    taken to carry no file.
    """
    text = _line_text(span)
    if text is not None:
        placeholder = _PLACEHOLDER.fullmatch(text)
        if placeholder is not None:
            return placeholder["kind"] not in _NON_AUDIO_KINDS
    return True


def _another_speaker_in_the_minute(body: str, minute: str, speaker: str) -> bool:
    """Whether another speaker has an own line of any kind at ``minute``.

    The wave 135 rule, unnarrowed. A captioned voice note reads as an ordinary
    text line, so such a line could be the one that carried the file. A line by
    the same speaker is no candidate: the speaker would be the same either way.
    No line is excluded as unable to carry a voice file: with no second stored
    for the voice line, dropping a photo or a note from the candidates would
    link where the rule refused, and the link may be to the wrong line.
    """
    for _, span in own_lines(body).values():
        prefix = _prefix(span)
        if prefix is not None and prefix[0] == minute and prefix[1] != speaker:
            return True
    return False


def _stamp_moment(file: str) -> datetime | None:
    """The stamp in a voice file's name to the second, or None when the name or the moment is unreadable."""
    match = _STAMP.fullmatch(file)
    if match is None:
        return None
    try:
        return datetime(
            int(match["y"]),
            int(match["mo"]),
            int(match["d"]),
            int(match["h"]),
            int(match["mi"]),
            int(match["s"]),
        )
    except ValueError:
        return None


def _another_line_in_the_second(
    body: str,
    ordinal: int,
    minute: str,
    speaker: str,
    moment: datetime,
    seconds: dict[int, datetime],
) -> bool:
    """Whether another line that could have carried the file may have been sent at ``moment``.

    A line with a stored second is a candidate only at exactly that second,
    and only when it could have carried a voice file at all
    (``_could_have_carried_a_voice_file``). One without a stored second is
    judged by the minute as before, of any kind: another speaker's is a
    candidate, the same speaker's is not.
    """
    for other, span in own_lines(body).values():
        prefix = _prefix(span)
        if other == ordinal or prefix is None or prefix[0] != minute:
            continue
        sent = seconds.get(other)
        if sent is None:
            if prefix[1] != speaker:
                return True
        elif sent == moment and _could_have_carried_a_voice_file(span):
            return True
    return False


def reconstruction_refused(
    file: str,
    minute: str,
    speaker: str,
    body: str,
    *,
    ordinal: int | None = None,
    seconds: dict[int, datetime] | None = None,
) -> bool:
    """Whether the stamp, or a second candidate, refuses linking ``file`` to a line.

    The stamp's date and minute contradicting the line's refuses it. When the
    line's own second is stored (``seconds[ordinal]``, from
    ``carrying_line.line_seconds``) and the stamp has a readable second, the
    stamp must equal it exactly, and another line that could have carried the
    file refuses only when it may have been sent at that very second: so a
    reply in the same minute no longer costs the link, and a captioned carrier
    of the same speaker is told from the voice line by the second. A line with
    no stored second of its own is still judged by the minute.

    Without a stored second for the line the minute rule of wave 135 applies,
    unnarrowed: any line of another speaker in the minute refuses, a
    minute-only line cannot tell the two apart. A name whose stamp is
    unreadable is decided as before the stamp was read.
    """
    if stamp_contradicts(file, minute):
        return True
    match = _STAMP.fullmatch(file)
    if match is None:
        return False
    try:
        datetime(
            int(match["y"]),
            int(match["mo"]),
            int(match["d"]),
            int(match["h"]),
            int(match["mi"]),
        )
    except ValueError:
        return False
    moment = _stamp_moment(file)
    own = (seconds or {}).get(ordinal) if ordinal is not None else None
    if (
        moment is not None
        and own is not None
        and seconds is not None
        and ordinal is not None
    ):
        return moment != own or _another_line_in_the_second(
            body, ordinal, minute, speaker, moment, seconds
        )
    return _another_speaker_in_the_minute(body, minute, speaker)


def reconstructed_telegram_lines(
    unit_dir: Path, body: str, metadata: dict
) -> list[dict]:
    """Path 3 of feature 42 §3: a Telegram map rebuilt where nothing contradicts it (decision 4a).

    Telegram's body says only ``<voice message>``, so the line is found again
    only when the burst leaves no choice. All of these must hold:

    - exactly one own line reads ``<voice message>``;
    - no own line reads ``<audio file>``;
    - ``documents`` lists exactly one audio-suffixed file, the folder holds
      that one and no other, and it is in Telegram's voice form
      ``audio_N@DD-MM-YYYY_HH-MM-SS.ogg``.

    A line whose file the export left out (``<voice message, not included in
    the export>``) is not a voice line here, and it is not excluded as another
    speaker's candidate either: a refresh from an export made without media
    writes that placeholder over a line whose file the unit kept. The stamp in
    the file name must not contradict the line's minute either
    (``stamp_contradicts``), and no other speaker may have an own line of any
    kind in that minute (``reconstruction_refused``): a captioned voice note
    beside another speaker's ``<voice message>`` line is refused one way or the
    other. Where the unit stores the line's second (``line_seconds``) the stamp
    must equal it and only a line that could have carried a voice file
    (``_could_have_carried_a_voice_file``; a ``(system)`` line always) and was
    sent in that very second refuses. The one link has
    ``how: reconstructed``, ``source: ""`` and ``message_id: ""``: the export
    path and the message id are what the export alone states.
    """
    voice_lines: list[tuple[int, Span]] = []
    for ordinal, span in own_lines(body).values():
        text = _line_text(span)
        if text == TELEGRAM_AUDIO_FILE_LINE:
            return []
        if text == TELEGRAM_VOICE_LINE:
            voice_lines.append((ordinal, span))
    file = _lone_audio_file(unit_dir, metadata)
    if len(voice_lines) != 1 or file is None:
        return []
    if not TELEGRAM_VOICE_FILE.fullmatch(file):
        return []
    [(ordinal, span)] = voice_lines
    entry = _entry(file, "", "", ordinal, span, HOW_RECONSTRUCTED)
    if entry is None:
        return []
    seconds = line_seconds(metadata, chat_spans(body))
    if reconstruction_refused(
        file, entry["minute"], entry["speaker"], body, ordinal=ordinal, seconds=seconds
    ):
        return []
    return [entry]


#: What a line that carried a Telegram voice note can read on a later body:
#: the export it came from, or one made without media.
_VOICE_NOTE_TEXTS = frozenset(
    {TELEGRAM_VOICE_LINE, "<voice message, not included in the export>"}
)


def _same_lines(before: str, body: str) -> bool:
    """Whether a rewrite left every own line where it was: as many, each by the same speaker at the same minute."""
    old = [_prefix(span) for _, span in own_lines(before).values()]
    new = [_prefix(span) for _, span in own_lines(body).values()]
    return bool(old) and old == new


def carried_forward(
    computed: list[dict],
    stored: dict,
    body: str,
    unit_dir: Path,
    *,
    before: str | None = None,
    seconds: list[dict] | None = None,
) -> list[dict]:
    """``computed`` plus each stored ``reconstructed`` link a refresh could not restate.

    A refresh whose export lost the voice file - its folder deleted, or the
    export made again without media - computes no link for it, and writing
    that map would drop the only one the unit had. So a stored reconstructed
    link is kept when the computed map neither names its file nor links its
    line, the unit still holds the file, and the line at its ordinal in
    ``body`` still states its minute and speaker and reads as a voice note.
    The export's own link always wins: it names the file or claims the line.
    A stored reconstructed link (never one the export stated) is dropped when
    its stamp now contradicts the line or another speaker's line in its minute
    refuses it (``reconstruction_refused``), so a refresh keeps no known wrong
    link; it is then neither in the written map nor counted as carried. That
    check decides by the second where ``seconds`` (the ``line_seconds`` entries
    the unit is being written with; the stored ones when None) has the line's.

    ``before`` is the body a refresh has just replaced with ``body``; None
    says the body was not rewritten. A stored ordinal counts lines of the old
    body, so after a rewrite it is believed only when no own line was added,
    removed or moved (`_same_lines`). Otherwise the link is dropped: the line
    now at that place may be another voice note by the same speaker in the
    same minute, and unknown beats a guess.
    """
    entries = stored.get(MEDIA_LINES)
    if not isinstance(entries, list):
        return computed
    if before is not None and not _same_lines(before, body):
        return computed
    files = {entry["file"] for entry in computed}
    ordinals = {entry["ordinal"] for entry in computed}
    lines = own_lines(body)
    by_ordinal = {ordinal: span for ordinal, span in lines.values()}
    moments = line_seconds(
        {LINE_SECONDS: stored.get(LINE_SECONDS) if seconds is None else seconds},
        chat_spans(body),
    )
    kept: list[dict] = []
    for entry in entries:
        if not isinstance(entry, dict) or entry.get("how") != HOW_RECONSTRUCTED:
            continue
        file, ordinal = entry.get("file"), entry.get("ordinal")
        if not isinstance(file, str) or type(ordinal) is not int:
            continue
        if file in files or ordinal in ordinals or not (unit_dir / file).is_file():
            continue
        span = by_ordinal.get(ordinal)
        if span is None or _line_text(span) not in _VOICE_NOTE_TEXTS:
            continue
        if _prefix(span) != (entry.get("minute"), entry.get("speaker")):
            continue
        # A link made before the stamp was read, or under a body that has since
        # gained another speaker's line in that minute, is a known wrong guess.
        if reconstruction_refused(
            file,
            entry["minute"],
            entry["speaker"],
            body,
            ordinal=ordinal,
            seconds=moments,
        ):
            continue
        kept.append(_entry(file, "", "", ordinal, span, HOW_RECONSTRUCTED))
        files.add(file)
        ordinals.add(ordinal)
    if not kept:
        return computed
    return sorted([*computed, *kept], key=lambda entry: entry["ordinal"])


def _is_telegram(metadata: dict) -> bool:
    """A unit with a stated message id is Telegram's: WhatsApp states none (``unit_message_id``).

    A recorded platform says so too, so a Telegram burst whose messages
    stated no id is never read for WhatsApp's markers.
    """
    return (
        bool(str(metadata.get("message_id") or ""))
        or metadata.get("platform") == layout.TELEGRAM
    )


def run_media_lines_backfill(
    settings, *, dry_run: bool = False
) -> MediaLinesBackfillReport:
    """``import-chat --backfill-media-lines``: give older chat units their map from the archive alone.

    Reads every chat unit that holds media and no ``media_lines``, and writes
    ``unit_metadata.json`` only: no export, no body rewrite, no model. A dry
    run counts and writes nothing.
    """
    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    report = MediaLinesBackfillReport()
    for unit_dir in sorted(storage.list_unit_dirs()):
        metadata = (
            ArchiveStorage.load_unit_metadata(
                unit_dir, archive_root=storage.archive_root
            )
            or {}
        )
        if read_unit_kind(metadata) is not UnitKind.CHAT:
            continue
        if MEDIA_LINES in metadata:
            report.already_had += 1
            continue
        files = [
            str(d)
            for d in dict.fromkeys(metadata.get("documents") or [])
            if str(d) != BODY_FILENAME and (unit_dir / str(d)).is_file()
        ]
        if not files:
            continue
        try:
            body = (unit_dir / BODY_FILENAME).read_text(encoding="utf-8")
        except (OSError, ValueError):
            report.unreadable += 1
            continue
        if _is_telegram(metadata):
            lines = reconstructed_telegram_lines(unit_dir, body, metadata)
            report.awaiting_export += len(files) - len(lines)
            report.reconstructed += len(lines)
        else:
            lines = whatsapp_lines(body, files)
            report.unlinked += len(files) - len(lines)
            report.linked += len(lines)
        if not lines:
            continue
        report.units += 1
        if not dry_run:
            metadata[MEDIA_LINES] = lines
            atomic_write_text(
                unit_dir / UNIT_METADATA_FILENAME, json.dumps(metadata, indent=2)
            )

    action = "Would link" if dry_run else "Linked"
    print(
        f"\n{action} {report.linked + report.reconstructed} file(s) in {report.units} unit(s) "
        f"to the line that carried them, from the bodies alone: unit_metadata.json only, "
        f"nothing to re-analyse."
    )
    if report.unlinked:
        print(
            f"  {report.unlinked} WhatsApp file(s) stay unlinked: no line names them, or two "
            f"lines name the same file."
        )
    if report.reconstructed:
        verb = "Would reconstruct" if dry_run else "Reconstructed"
        print(
            f"  {verb} {report.reconstructed} Telegram voice note(s) among them: the burst's only "
            f"'<voice message>' line and its only audio file, a voice note by name "
            f"(how: reconstructed)."
        )
    if report.awaiting_export:
        print(
            f"  {report.awaiting_export} file(s) of Telegram units stay unlinked: the body alone "
            f"does not settle which line carried each (its lines read only '<voice message>' and "
            f"the like, or the file name's time or another speaker's line in the same minute "
            f"argues against the one line), so the line is found again from the export - "
            f"'import-chat --refresh --from EXPORT'."
        )
    if report.already_had:
        print(
            f"  {report.already_had} chat unit(s) already had a map and were left as they are."
        )
    if report.unreadable:
        print(
            f"  {report.unreadable} unit(s) were skipped: their body could not be read."
        )
    if dry_run:
        print("Dry run: nothing was written.")
    return report
