"""`import-chat`: a conversation export becomes analysis units.

The third acquisition stage, beside `export` (IMAP) and `import` (a directory),
and the one that finally makes feature 9's
seam carry three implementations rather than two. It does exactly what that page
says a Source does - enumerate, segment, identify, materialise - and owns no
extraction: media referenced by the conversation are copied in as files and the
registry converts them, the same as any attachment.

**Each segment is materialised as a real document, and that is a constraint
rather than a detail.** `verify_analysis` checks every quote against a mapping
of filename to text, so a record citing a segment that only ever existed in
memory is unverifiable by construction - every quote in a chat analysis would
fail for the wrong reason. The segment is therefore written as the unit's body
before anything reads it.

**A reply edge is a stated fact, and is carried through as one.** Telegram
records which message a reply answers; WhatsApp's `_chat.txt` flattens the
quote into ordinary text and records nothing. So the edge is read where it
exists and never reconstructed where it does not
(feature 33).
It leaves here in two shapes: `reply_edges` keeps every message-level edge
verbatim, and `message_id`/`in_reply_to` lift the edge to the *unit*, which is
what `threads.py` joins on - so a chat segment enters the same reply graph mail
has had since feature 18, with no change to that module at all.

**The unit-level id is namespaced, not fabricated.** It is
`chat:<conversation digest>:<first stated message id>` - derived entirely from
what the export said, unique across the archive, and impossible to confuse with
an RFC 5322 `Message-ID`. A segment whose messages carry no stated id gets no
unit id and therefore no edges, rather than an invented one; that is the same
rule `threads.py` applies to a missing `Message-ID`.

**The threshold is frozen on first import.** Re-computing it against a larger
gap distribution when new messages arrive would move boundaries in history and
invalidate `analysis.json` files already paid for, so the value derived the
first time is stored and reused. Appending to a conversation still changes the
*last* segment, because it was open when it was written; every earlier one is
stable.

**A conversation is named after its folder, so `--refresh` checks what is in
it.** `read_conversation` takes the name from the directory it was handed, and
a second export unzipped into a working folder called `unzipped`, `chat` or
`WhatsApp Chat` therefore arrives under a name the archive already knows.
`--refresh` overwrites a body in place and *keeps* the analysis, so under that
collision it would replace one conversation's text with another's while
`analysis.json` still described the first. So every unit records a
`conversation_fingerprint` of how its conversation opens, and a refresh that
cannot show the incoming export is the same conversation writes nothing at all.
An archive imported before the field existed proves sameness from the bodies
themselves: ``--backfill-fingerprints`` stamps the digest, and ``--refresh``
will reconstruct it on the fly when the field is still empty. Overwriting on a
maybe is the outcome being avoided.

**Two conversations can share a name, and are told apart** (``this_conversation``).
A burst under the name that records another messenger, or another fingerprint
when this export begins none of the bursts recording it, is another
conversation's: it is not paired, not counted as unmatched and not what
``--refresh`` checks, and ``chat_state.json`` keeps a threshold and fingerprint
per conversation (``state``). A burst recording no fingerprint stays ambiguous.
``--reparse`` states that this export is the conversation under its name, so it
still sees every burst of its messenger, and still refuses to move another
conversation's aside.

**A burst is found by where it begins, not by its position** (review RC6). The
header once said "Segment 3 of 5", so every body - and with it every unit's
identity - changed whenever the conversation grew, and each plain re-import
added a second copy of the whole history. The header now carries no total, a
stored burst is matched to a new one by the minute its first own message was
sent (``burst_anchor``), and two bodies are the same burst when everything
below their headers agrees (``message_lines``), so a body written under the
old header is not new either. A matched burst whose messages changed is
counted and left alone by a plain import, and rewritten in place by
``--refresh``; it is never imported a second time.

**A parser correction is applied explicitly** (bug 86).
It changes the parsed opening messages, so the fingerprint no longer matches
and ``--refresh`` refuses, exactly as it would for another conversation.
``--refresh --reparse`` is the operator saying which of the two it is: it
prints both digests and what happens to each burst, rewrites the matched ones,
moves the ones this parse no longer has aside with their analyses, and is the
one path that replaces the stored digest. It still refuses what can be shown
to be another conversation: nobody who spoke before speaks now, or a stored
parse none of whose bursts this export begins while it begins others.

**A new burst is filed under its platform and conversation**:
``whatsapp/<conversation>/<day>/`` or ``telegram/<chat>/<day>/``
(``archive.layout``), never at the archive root beside mail and documents. A
stored burst is found by its metadata, not its path, so ``--refresh`` rewrites
it wherever it already is, and ``platform`` in its metadata says which tree it
belongs in.

**A re-import settles its conversation's platform, and never splits it**
(``settling``). The export just read names its messenger for certain, so every
stored burst of the conversation - shown to be it by fingerprint, never by
name - that records no platform gains it, on any re-import; one that says the
other messenger refuses the import. Bursts still under ``chat/`` or at the root
stop it before any new burst is written: ``corpus nest`` moves them first, or
the conversation would sit in two trees.

**Every time is written on the archive's clock** (ADR-0012). A WhatsApp
line states no offset and is read in the zone the exporting phone showed -
the archive's ``time_zone``, or ``--zone`` for an export made abroad - and a
Telegram title's stated offset is kept. Bodies, anchors, fingerprints and
folder names then all use the declared zone, so two exports of one
conversation made in different zones render the same bursts.

**A body reads back as the messages that were written into it** (review
RC22). A line of a message's text that begins ``[YYYY-MM-DD HH:MM]``, or is
exactly a context marker, is written with one more leading backslash, and
every reader here removes it (``body_lines`` states the rule). Without it a pasted line read back as a
message of its own, named its own speaker, and gave a fingerprint computed
from bodies that no export had. A body that needed no escape is written byte
for byte as before; one written before the rule is corrected by ``--refresh
--reparse``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, tzinfo
from collections.abc import Callable, Iterator
from contextlib import contextmanager
import json
from pathlib import Path
import re

from email_to_disk.acquire.chat import (
    export_text,
    media_lines,
    messages_app,
    settling,
    signal_app,
    telegram,
    whatsapp,
)
from email_to_disk.acquire.chat.account_export import AccountExport, ExportRefused
from email_to_disk.acquire.chat.body_lines import escape_text, unescape_text
from email_to_disk.acquire.chat.export_text import read_export_text
from email_to_disk.acquire.chat.media_lines import (  # noqa: F401 - re-exported for callers
    MediaLinesBackfillReport,
    run_media_lines_backfill,
)
from email_to_disk.acquire.chat.messages import ChatMessage, ChatConversation
from email_to_disk.acquire.chat.segmentation import Segment, adaptive_threshold, segment
from email_to_disk.acquire.chat.state import (
    CHAT_STATE_FILENAME,  # noqa: F401 - re-exported: callers import it from here
    Entry,
    conversation_entry,
    fill_backfilled,
    freeze_threshold,
    load_chat_state,
    remember_fingerprint,
    replace_fingerprint,
)
from email_to_disk.archive.carrying_line import LINE_SECONDS
from email_to_disk.archive.chat_spans import CHAT_LINE as _CHAT_LINE
from email_to_disk.archive.display import copy_fault, shown_path
from email_to_disk.archive.identity import digest_text, identity_for_documents
from email_to_disk.archive.nest_mail import RelocationRefused, refuse_until_nested
from email_to_disk.archive import layout, time_frame
from email_to_disk.analysis.context_block import CONTEXT_BEGIN, CONTEXT_END
from email_to_disk.archive.storage import (
    ANALYSIS_FILENAME,
    BODY_FILENAME,
    UNIT_METADATA_FILENAME,
    ArchiveStorage,
    UnitKind,
)
from email_to_disk.run_watch import STEP_ACQUIRE, UNWATCHED, RunWatch
from email_to_disk.archive.units import atomic_write_text, whole_or_removed

#: Messages of the previous segment carried into the next one for context.
DEFAULT_OVERLAP = 3

#: Two identical messages this close together, from the same sender, are
#: *reported* as a probable double-send and changed in no way - the rule
#: `dedupe` already settled for mail: an identifier alone is not enough to act
#: on. What it costs is a count, since the model has no way to know the two
#: lines are one event.
REPEAT_WINDOW = timedelta(seconds=90)

#: How many opening messages the conversation fingerprint reads. Enough to tell
#: two conversations apart; few enough to stay cheap.
FINGERPRINT_MESSAGES = 8

#: The key that holds the ids of a unit's own messages, where the export is one
#: of a whole account.
MESSAGE_IDS = "message_ids"
#: The keys that hold every digest such a chat, and each person in the unit, is known by.
CHAT_KEYS = "conversation_keys"
SPEAKER_KEYS = "speaker_keys"
#: The key that keeps the silence, in seconds, that cuts such a chat into bursts.
BURST_SILENCE = "burst_silence_seconds"

#: How many line numbers a warning lists.
SHOWN_LINES = 10

NEXT_STEP = (
    "Next: 'convert' then 'summarize' (walks the archive), "
    "or pass --process on this import for only these new units."
)


@dataclass
class ImportReport:
    conversation: str = ""
    segments: int = 0
    imported: int = 0
    already_present: int = 0
    threshold: timedelta = timedelta()
    threshold_was_frozen: bool = False
    #: Bursts with a file that could not be read or written. A new one left no
    #: folder and a stored one is as it was, so the next import tries them again.
    failed: int = 0
    #: Why the whole export was refused, for an export of an account.
    refusal: str = ""
    media_copied: int = 0
    media_missing: list[str] = field(default_factory=list)
    #: References that resolve outside the export's folder - an absolute path,
    #: a ``..`` escape, a symlink out - as the export wrote them. Never copied
    #: (RC14); counted apart from ``media_missing``, which were simply absent.
    media_refused: list[str] = field(default_factory=list)
    #: Files this run recorded the carrying line of (``media_lines``), and
    #: references it could not link: absent, refused, or named by two lines.
    media_linked: int = 0
    media_unlinked: int = 0
    #: Reconstructed links kept because the export no longer names their file
    #: and the unit still holds it (``media_lines.carried_forward``).
    media_carried: int = 0
    #: Archive-relative files copied under ``NAME_2`` and on, because another
    #: file of their burst already had the name. On a refresh of an older
    #: unit that is a file brought in for the first time, so its burst is
    #: analysed again.
    media_suffixed: list[str] = field(default_factory=list)
    refreshed: int = 0
    #: Bursts whose body was already correct but whose metadata gained the
    #: reply fields. Free: `unit_metadata.json` is not a source
    #: `--redo-changed-sources` reads, so nothing is re-analysed for these.
    metadata_refreshed: int = 0
    #: Reply edges the export stated, and how many of them cross a segment
    #: boundary - the ones overlap alone would have lost.
    reply_edges: int = 0
    reply_edges_across_segments: int = 0
    #: Repeated lines: reported, never removed.
    repeated_messages: int = 0
    #: False when the format cannot express a reply at all, which is a
    #: different statement from "nobody replied".
    format_states_replies: bool = False
    #: Units a refused `--refresh` would have overwritten. Non-zero means
    #: nothing was written at all - it is the opposite of `refreshed`.
    refresh_refused: int = 0
    #: True when the export was refused because its day/month order could not
    #: be settled (RC4). Nothing was read into the archive, and the printed
    #: message names the lines and the flag that would settle it.
    date_order_refused: bool = False
    #: The export files of a folder holding more than one WhatsApp export,
    #: by name (RC18). Non-empty means the folder was refused and nothing was
    #: read into the archive; ``--from`` the file itself imports one.
    several_exports: list[str] = field(default_factory=list)
    #: Bursts already imported whose messages now read differently (the
    #: conversation grew, or the parser changed). A plain import never
    #: overwrites and never adds a second copy: it counts them, and --refresh
    #: rewrites them.
    changed: int = 0
    #: Units already under this conversation's name that no burst of this
    #: export matched: a boundary moved, the export is shorter, or they hold
    #: lines the parser now reads differently. Left alone except by --reparse,
    #: which moves them aside.
    unmatched: int = 0
    #: How many of ``unmatched`` are a second copy of a burst that did match:
    #: what an earlier re-import made when the header's total changed (RC6).
    duplicates: int = 0
    #: True for --refresh --reparse. ``moved_aside`` lists the archive-relative
    #: units it moved into the superseded holding area, analysis included.
    reparsed: bool = False
    moved_aside: list[str] = field(default_factory=list)
    #: Archive-relative paths of units this run wrote or whose body it refreshed.
    created: list[str] = field(default_factory=list)
    #: Archive-relative bursts of this conversation that recorded no platform
    #: and now record this export's: a metadata-only write, whatever the flags.
    platform_recorded: list[str] = field(default_factory=list)
    #: Archive-relative bursts of this conversation that say the other
    #: messenger. Non-empty means nothing at all was written.
    platform_refused: list[str] = field(default_factory=list)
    #: Archive-relative bursts of this conversation under ``chat/`` or at the
    #: root, which ``corpus nest`` has to move before a new burst is written.
    #: A dry run fills it; a real run raises ``RelocationRefused`` instead.
    awaiting_nest: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Recognising an export
# ---------------------------------------------------------------------------


def read_conversation(
    source: Path,
    *,
    date_order: str | None = None,
    zone: tzinfo | str = time_frame.DEFAULT_TIME_ZONE,
) -> ChatConversation | None:
    """Parse whatever kind of export ``source`` is, or None if it is neither.

    Recognised by structure rather than by being told: a Telegram export is a
    directory of ``messages*.html``, a WhatsApp export is a ``_chat.txt`` (or a
    directory holding one, which is what unzipping the export gives you).

    ``date_order`` is the operator's statement of a WhatsApp file's day/month
    order, for a file that never states it; Telegram writes full dates and
    ignores it. Raises ``whatsapp.DateOrderError`` when a WhatsApp file cannot
    be read in one order, and ``SeveralExportsError`` for a directory holding
    more than one WhatsApp export; ``source`` may name one export file.

    Every byte of the export is kept (``export_text``, RC17): a file that is
    not UTF-8 is read with a warning naming it, never with bytes dropped.

    ``zone`` is the zone the export's own clock showed: what a time with no
    stated offset (every WhatsApp time) is read in. It is a property of the
    export, not of the conversation - a phone renders every time in the zone it
    is in when the export is made - so it is never remembered between imports.
    """
    source = Path(source)
    if source.is_file() and source.suffix.lower() == ".txt":
        return whatsapp.parse_chat(
            read_export_text(source),
            name=source.parent.name,
            date_order=date_order,
            zone=zone,
        )
    if not source.is_dir():
        return None
    if any(source.glob("messages*.html")):
        return telegram.parse_export(source, zone=zone)
    text = _the_whatsapp_export(source)
    if text is None:
        return None
    return whatsapp.parse_chat(text, name=source.name, date_order=date_order, zone=zone)


class SeveralExportsError(ValueError):
    """A folder holding more than one WhatsApp export (review RC18).

    Raised rather than resolved: which one the operator meant is not in the
    folder, and importing the first in name order dropped the others without a
    word. ``candidates`` are the export files, in name order.
    """

    def __init__(self, directory: Path, candidates: list[Path]) -> None:
        names = ", ".join(path.name for path in candidates)
        super().__init__(
            f"{directory} holds {len(candidates)} WhatsApp exports: {names}"
        )
        self.directory = directory
        self.candidates = candidates


def _the_whatsapp_export(directory: Path) -> str | None:
    """The text of the one WhatsApp export in ``directory``, or None when there is none.

    Candidates are its ``*_chat.txt`` files, or without one its ``*.txt`` files
    (Android names an export ``WhatsApp Chat mit Anna.txt``). When there are
    several, only those holding a message header are exports: a ``.txt``
    document shared in the chat and exported with it is an attachment. More
    than one export raises ``SeveralExportsError``.
    """
    candidates = sorted(directory.glob("*_chat.txt")) or sorted(directory.glob("*.txt"))
    if not candidates:
        return None
    if len(candidates) == 1:
        return read_export_text(candidates[0])
    texts = {
        path: export_text.decode_export(path.read_bytes())[0] for path in candidates
    }
    exports = [path for path in candidates if whatsapp.holds_a_header(texts[path])]
    if len(exports) != 1:
        raise SeveralExportsError(directory, exports or candidates)
    # Read once more, so a warning about its bytes names the export.
    return read_export_text(exports[0])


# ---------------------------------------------------------------------------
# Which conversation is this?
# ---------------------------------------------------------------------------


def conversation_fingerprint(
    messages: list[ChatMessage], zone: tzinfo | str = time_frame.DEFAULT_TIME_ZONE
) -> str:
    """A digest of how this conversation opens: which chat, not which rendering.

    Deliberately over `(sent_at, sender, text)` and nothing else. Reply and
    forward markers, context blocks and segment headers are rendering, and rewriting the
    rendering is precisely `--refresh`'s legitimate job - folding any of them in
    would make the guard refuse the case it exists to allow. Reading only the
    *opening* messages keeps it stable when a conversation is exported again
    later with more messages appended.

    Uses minute precision (``%Y-%m-%dT%H:%M``) rather than full isoformat so
    the durable record (``message_body.txt``, which renders ``%Y-%m-%d %H:%M``)
    and a later export compute the same digest: seconds are not in the body, so
    a backfill reconstructing from stored text would disagree with a fresh
    export if they were in the fingerprint.

    A conversation shorter than ``FINGERPRINT_MESSAGES`` is fingerprinted over
    everything it has, so appending to one that short does change the value and
    a refresh of it is refused rather than allowed. That direction is the safe
    one: the cost is a re-import, not an overwritten analysis.

    The minute is the declared ``zone``'s, the clock the body is written in, so
    a digest reconstructed from a stored body (naive, read in the zone) and one
    computed from a fresh parse agree, whichever zone the export's clock showed.

    The second is not lost, only stored elsewhere: ``line_seconds`` in
    ``unit_metadata.json`` keeps each line's time to the second where the export
    gave it (``media_lines.second_lines``), because the body and this digest
    must stay minute-precise to agree with each other.
    """
    triples = [
        f"{_wall(m.sent_at, zone):%Y-%m-%dT%H:%M}\n{m.sender}\n{m.text}"
        for m in list(messages)[:FINGERPRINT_MESSAGES]
    ]
    return digest_text("\n".join(triples))


def _wall(moment: datetime, zone: tzinfo | str) -> datetime:
    """``moment`` on the declared zone's clock: how every time in a body is written.

    Not the export's own clock (ADR-0012). Two exports of one conversation -
    one made abroad and read with ``--zone``, one made at home - must render the
    same body, or the second import is a duplicate of the first. For an export
    made in the declared zone this is the time exactly as the export wrote it.
    """
    return time_frame.read_in(moment, zone).astimezone(time_frame.zone_of(zone))


# ---------------------------------------------------------------------------
# Reconstructing messages from stored bodies
# ---------------------------------------------------------------------------

_MESSAGE_LINE_RE = re.compile(
    r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2})\] "
    r"(.+?)"
    r"(?: \(forwarded from .+?\))?"
    r"(?: \(reply to [^)]*\))?"
    r": ?(.*)"
)


def _stamp(text: str) -> datetime | None:
    """A message line's minute, or None when it is no date.

    The renderer only ever writes a real minute, so a stamp that is no date
    (``[2024-02-30 10:00] Bob: ...``) is a continuation line someone pasted
    into a message, written verbatim: it is text.
    """
    try:
        return datetime.strptime(text, "%Y-%m-%d %H:%M")
    except ValueError:
        return None


def messages_from_body(text: str) -> list[ChatMessage]:
    """Parse ``message_body.txt`` back into the fields the fingerprint reads.

    Recovers ``(sent_at, sender, text)`` only — enough to recompute
    ``conversation_fingerprint``. Skips segment headers (lines starting with
    ``#``) and the context block between ``CONTEXT_BEGIN`` and ``CONTEXT_END``.
    Reply and forward markers are stripped, so a forward reconstructs as its
    forwarder, which is the sender the parser records; ``"(system)"`` maps back
    to ``""``. Multi-line text (including blank continuation lines) is joined
    with newlines, and the escape ``_line`` wrote is removed
    (``body_lines.unescape_text``). A line shaped like a message whose stamp is
    no date is joined as text too: a body written before the escape holds one
    unescaped.
    """
    messages: list[ChatMessage] = []
    in_context = False
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines = lines[:-1]
    for line in lines:
        if line == CONTEXT_BEGIN:
            in_context = True
            continue
        if line == CONTEXT_END:
            in_context = False
            continue
        if in_context:
            continue
        # Headers live at the top of the file. A continuation that happens to
        # start with '#' (a pasted heading, a comment) is text, not a header.
        if line.startswith("#") and not messages:
            continue
        m = _MESSAGE_LINE_RE.match(line)
        sent_at = _stamp(m.group(1)) if m else None
        if m and sent_at is not None:
            who, body = m.group(2), m.group(3)
            sender = "" if who == "(system)" else who
            messages.append(ChatMessage(sent_at=sent_at, sender=sender, text=body))
        elif messages:
            prev = messages[-1]
            new_text = f"{prev.text}\n{line}" if prev.text else line
            messages[-1] = ChatMessage(
                sent_at=prev.sent_at, sender=prev.sender, text=new_text
            )
    return [
        ChatMessage(sent_at=m.sent_at, sender=m.sender, text=unescape_text(m.text))
        for m in messages
    ]


def opening_messages_from_units(dirs: dict[int, Path]) -> list[ChatMessage] | None:
    """Reconstruct the opening messages from stored unit bodies on disk.

    ``dirs`` maps segment index → unit directory. Walks consecutive indices
    starting at 1; returns ``None`` (fail closed) if segment 1 is missing, a
    later segment exists across a gap, or a body is unreadable. Unreadable
    includes not UTF-8: the import guard and nest call this for every group
    they read, so an exception here would stop every import. A conversation that simply ends before eight
    messages is fingerprinted over what it has.
    """
    collected: list[ChatMessage] = []
    index = 1
    while len(collected) < FINGERPRINT_MESSAGES:
        unit_dir = dirs.get(index)
        if unit_dir is None:
            if index == 1 or any(i > index for i in dirs):
                return None
            break
        body_path = unit_dir / BODY_FILENAME
        try:
            body_text = body_path.read_text(encoding="utf-8")
            if not body_text.strip():
                return None
            collected.extend(messages_from_body(body_text))
        except (OSError, ValueError):
            return None
        index += 1
    return collected if collected else None


# ---------------------------------------------------------------------------
# Materialising one segment
# ---------------------------------------------------------------------------


def _line(
    message: ChatMessage,
    by_id: dict[str, ChatMessage] | None = None,
    zone: tzinfo | str = time_frame.DEFAULT_TIME_ZONE,
    *,
    escape: bool = True,
) -> str:
    """One rendered message. A stated reply or forward says so, in the line itself.

    The markers go in the *prefix* rather than around the text, so a quote
    taken from the message is still a literal substring of this line and
    `verify_analysis` keeps working unchanged. "Ich auch nicht" is unreadable
    without knowing which line it answers, and that is the whole point of
    capturing the edge.

    A forward reads ``Bob (forwarded from Carol): ...``: the words are Carol's
    and Bob passed them on. ``archive/chat_spans.py`` reads it that way (feature
    40); ``speaker_of_quote``, which has no caller any more, still returns Bob.

    Every time is written on the declared ``zone``'s clock (``_wall``), and a
    line of the text that would read as a message of its own is escaped
    (``body_lines``). ``escape=False`` is the line as a body written before
    that rule held it, which ``media_lines_for`` still has to find.
    """
    who = message.sender or "(system)"
    if message.forwarded_from:
        who = f"{who} (forwarded from {message.forwarded_from})"
    marker = ""
    if message.reply_to:
        target = (by_id or {}).get(message.reply_to)
        if target is not None:
            answered = target.sender or "(system)"
            marker = (
                f" (reply to {_wall(target.sent_at, zone):%Y-%m-%d %H:%M} {answered})"
            )
        else:
            # The export names a message it did not include. Kept and marked,
            # never dropped: the same treatment `threads.py` gives a dangling
            # In-Reply-To, and for the same reason - the gap is data.
            marker = " (reply to a message not in this export)"
    text = escape_text(message.text) if escape else message.text
    return f"[{_wall(message.sent_at, zone):%Y-%m-%d %H:%M}] {who}{marker}: {text}".rstrip()


def media_lines_for(
    part: Segment,
    body: str,
    destinations: dict[str, str],
    *,
    by_id: dict[str, ChatMessage] | None,
    zone: tzinfo | str,
) -> list[dict]:
    """Which line of ``body`` carried each file of ``part``: the burst's ``media_lines``.

    ``destinations`` maps an attachment as the export wrote it to the unit file
    it landed as; nothing is copied here. Each own message is rendered as
    ``_line`` writes it and found by offset in the body on disk, at the start
    of a chat span that is not ``reference_only``; its ordinal among those is
    the key (``acquire/chat/media_lines.py``). A body written before RC22's
    escape is found by the unescaped rendering.
    """
    renderings = []
    for message in part.messages:
        escaped = _line(message, by_id, zone)
        plain = _line(message, by_id, zone, escape=False)
        renderings.append(
            (message, (escaped,) if plain == escaped else (escaped, plain))
        )
    return media_lines.link_messages(renderings, body, destinations)


def second_lines_for(
    part: Segment,
    body: str,
    *,
    by_id: dict[str, ChatMessage] | None,
    zone: tzinfo | str,
) -> list[dict]:
    """``line_seconds`` of ``part`` against ``body`` on disk: each own line the export gave a second for.

    The time is the declared zone's wall clock to the second, written as the
    body writes its minute (``_wall``); the body itself stays minute-precise.
    """
    renderings = []
    for message in part.messages:
        escaped = _line(message, by_id, zone)
        plain = _line(message, by_id, zone, escape=False)
        renderings.append(
            (message, (escaped,) if plain == escaped else (escaped, plain))
        )
    return media_lines.second_lines(
        renderings,
        body,
        lambda message: f"{_wall(message.sent_at, zone):%Y-%m-%d %H:%M:%S}",
    )


def _rendered_messages(body: str) -> list[tuple[str, str]]:
    """``(speaker, text)`` for every message rendered in ``body``.

    A line without a ``[time] Name:`` prefix belongs to the message above it:
    that is how ``_line`` wrote a multi-line message, and an escaped line
    (``body_lines``) has none, so it names nobody (review RC22). Segment
    headers come before any message and belong to none, and the context
    markers end the message before them rather than continuing it.
    """
    messages: list[tuple[str, list[str]]] = []
    current: list[str] | None = None
    for raw in (body or "").splitlines():
        line = raw.rstrip()
        if line in (CONTEXT_BEGIN, CONTEXT_END):
            current = None
            continue
        match = _CHAT_LINE.match(line)
        if match is not None:
            current = [match.group("text") or ""]
            messages.append((match.group("who"), current))
        elif current is not None:
            current.append(line)
    return [(who, unescape_text("\n".join(lines))) for who, lines in messages]


def _normalise_space(text: str) -> str:
    return " ".join(text.split())


def speaker_of_quote(body: str, quote: str) -> str | None:
    """The export-stated speaker of a verified quote, or None when it is not unique.

    The body is this importer's own rendering (``_line``). The quote is matched
    against each *message* - every line of it, whitespace normalised so a quote
    spanning a line break still matches - and the answer is the speaker when
    exactly one distinct speaker's messages contain it. Two speakers, or none,
    is a refusal: the unit is not the attribution granularity, and guessing
    which speaker said it is the thing this project will not do.

    Per message rather than per line, because the common case is people
    quoting each other. Reading only prefixed lines skipped Bob's second line
    repeating Anna's words, found Anna's one line, called that unique, and the
    index then replaced the model's "Bob" with "Anna".

    ``(system)`` is not a person and is never returned - but a system note that
    holds the words too still counts as a second source, and makes the answer
    None rather than the one person who also wrote them.
    """
    needle = _normalise_space(quote or "")
    if not needle:
        return None
    speakers = {
        who
        for who, text in _rendered_messages(body)
        if needle in _normalise_space(text)
    }
    if len(speakers) != 1:
        return None
    [who] = speakers
    return None if who == "(system)" else who


def conversation_key(conversation: str) -> str:
    """The short digest a chat unit id is namespaced under."""
    return digest_text(conversation)[7:15]


def unit_message_id(conversation: str, part: Segment) -> str:
    """This segment's identifier for the reply graph, or "" when it has none.

    Anchored on the first *stated* message id in the burst rather than on the
    segment number, so appending to a conversation - which renumbers nothing
    before the last segment, but does change `segments_total` - cannot move an
    edge onto a different unit.
    """
    anchor = next((m.message_id for m in part.messages if m.message_id), "")
    return f"chat:{conversation_key(conversation)}:{anchor}" if anchor else ""


def owners_by_message_id(conversation: str, parts: list[Segment]) -> dict[str, str]:
    """message id -> the unit id of the segment that owns that message."""
    owners: dict[str, str] = {}
    for part in parts:
        unit_id = unit_message_id(conversation, part)
        if not unit_id:
            continue
        for message_id in part.message_ids:
            owners.setdefault(message_id, unit_id)
    return owners


def reply_edges(part: Segment, owners: dict[str, str]) -> list[dict[str, str]]:
    """Every stated edge leaving this segment's own messages, verbatim.

    Message level, and kept even when the target is absent from the export -
    an edge pointing at nothing is a visible gap rather than a reason to drop
    the fact that a reply was made.
    """
    edges = []
    for message in part.messages:
        if not message.reply_to:
            continue
        edges.append(
            {
                "from": message.message_id,
                "to": message.reply_to,
                "to_unit": owners.get(message.reply_to, ""),
            }
        )
    return edges


def unit_parents(unit_id: str, edges: list[dict[str, str]]) -> list[str]:
    """The other units this one replies to, in first-seen order.

    A self-edge - a reply inside the same burst - is dropped: it is real, and
    it is already visible in the body, but as a unit-level edge it would make
    the segment its own parent and the graph would have to break the cycle it
    just created.
    """
    parents: list[str] = []
    for edge in edges:
        target = edge["to_unit"]
        if target and target != unit_id and target not in parents:
            parents.append(target)
    return parents


def count_repeats(part: Segment) -> int:
    """Identical consecutive lines from one sender, close together.

    Reported, never removed. Whether it is a double-send, a client retry or an
    export artefact cannot be told from the export, and `dedupe` already
    settled what to do when you cannot tell.
    """
    repeats = 0
    for previous, message in zip(part.messages, part.messages[1:]):
        if (
            message.text
            and message.sender
            and message.text == previous.text
            and message.sender == previous.sender
            and message.sent_at - previous.sent_at <= REPEAT_WINDOW
        ):
            repeats += 1
    return repeats


def render_segment(
    conversation: str,
    part: Segment,
    index: int,
    by_id: dict[str, ChatMessage] | None = None,
    zone: tzinfo | str = time_frame.DEFAULT_TIME_ZONE,
) -> str:
    """The unit's body text: what a quote will be checked against.

    Context from the previous segment is included and **marked**, because the
    reference it exists to resolve - "wie besprochen" - is unreadable without
    it. The marking is no longer advisory: ``context_block.split_context``
    lifts the marked block out of the extraction region when the prompt is
    built, so the model is given it as background and told it may not extract
    from it. The block stays in the file either way - removing it would break
    the quote check for anything that legitimately cites it, and throw away
    readable history for a human opening the folder.

    The header no longer says how many segments follow ("Segment 3 of 5"):
    that number changed every time the conversation grew, so every body - and
    with it every unit's identity - changed with it, and a re-import doubled
    the history (review RC6). ``segments_total`` stays in the metadata.
    """
    head = [
        f"# {conversation}",
        f"# Segment {index}: {_wall(part.started_at, zone):%Y-%m-%d %H:%M}"
        f" to {_wall(part.ended_at, zone):%Y-%m-%d %H:%M}",
        "",
    ]
    if part.context:
        head += [
            CONTEXT_BEGIN,
            *(_line(m, by_id, zone) for m in part.context),
            CONTEXT_END,
        ]
    return "\n".join([*head, *(_line(m, by_id, zone) for m in part.messages), ""])


def segment_identity(conversation: str, body: str) -> str:
    return identity_for_documents({conversation: digest_text(body)})


def burst_anchor(
    part: Segment, zone: tzinfo | str = time_frame.DEFAULT_TIME_ZONE
) -> str:
    """Where a burst begins, on the declared zone's clock to the minute.

    What an existing burst is found by. Not its position: the segment number
    moves when a re-parse moves a boundary, and "of N" moved with every import
    of a grown conversation. A silence of at least the threshold (twenty
    minutes or more) separates two bursts, so they begin in the same minute
    only when the size cap split one inside its first minute - a long paste -
    and ``match_bursts`` then tells them apart by their messages, then by order.
    """
    return f"{_wall(part.started_at, zone):%Y-%m-%d %H:%M}"


def message_lines(body: str) -> str:
    """A body without its ``#`` header lines: what the burst says, not its label.

    A body written before the header changed says "Segment 3 of 5" and a new
    render "Segment 3"; the burst is the same when everything below agrees.
    """
    lines = body.split("\n")
    start = 0
    while start < len(lines) and lines[start].startswith("#"):
        start += 1
    return "\n".join(lines[start:])


def reference_outside(export_dir: Path, name: str) -> tuple[bool, Path | None]:
    """RC14's test of one attachment reference against an export's resolved folder.

    ``(outside, resolved)``: resolved with every ``..`` and symlink followed, so
    an absolute path, an escape and a link out all land outside. A name nothing
    can open (a NUL byte, an overlong name) is ``(False, None)``. The importer
    copies by it and ``report`` names what earlier imports copied by it, so the
    two cannot disagree on what "outside" means.
    """
    try:
        resolved = (export_dir / name).resolve()
        return not resolved.is_relative_to(export_dir), resolved
    except (OSError, ValueError):
        return False, None


def _copy_media(
    part: Segment,
    source_root: Path,
    unit_dir: Path,
    report: ImportReport,
    *,
    stored: dict | None = None,
    shown_dir: str = "",
) -> dict[str, str]:
    """Bring in the files this segment refers to: ``destinations``, export path to unit file.

    A reference is a stranger's text, so only a regular file inside the
    export's folder is copied (RC14): resolved, every ``..`` and symlink
    followed, an absolute path, an escape and a link out all land outside and
    are refused. The body keeps the reference as written: it is what the
    conversation fingerprint digests.

    Where each lands is ``media_lines.Destinations``: the stored map first,
    then the collision walk, which reuses a file holding the same bytes and
    copies to the first free ``NAME_2``, ``NAME_3`` ... only when none does.
    So a refresh never adds a copy, and two different files sharing a
    basename are two files, not one listed twice. ``stored`` is the unit's
    metadata when it already exists. A file the export no longer has keeps
    the unit file it already is (``Destinations.kept``): still counted
    missing, still listed and linked.
    """
    export_dir = source_root.resolve()
    names = media_lines.attachments_of(part.messages)
    places = media_lines.Destinations(
        unit_dir, stored or {}, names, media_lines.stated_names(part.messages)
    )
    destinations: dict[str, str] = {}
    for name in names:
        if name in destinations:
            continue
        outside, resolved = reference_outside(export_dir, name)
        try:
            present = resolved is not None and not outside and resolved.is_file()
        except (OSError, ValueError):
            present = False
        if outside:
            report.media_refused.append(name)
            continue
        if not present:
            report.media_missing.append(name)
            kept = places.kept(name)
            if kept is not None:
                destinations[name] = kept
            continue
        file, copied = places.place(name, resolved)
        if copied:
            report.media_copied += 1
            if file != places.file_name(name):
                report.media_suffixed.append(
                    f"{shown_dir}/{file}" if shown_dir else file
                )
        destinations[name] = file
    return destinations


@contextmanager
def _new_files_removed(unit_dir: Path) -> Iterator[None]:
    """Remove the files that the block brought into a stored burst when it fails.

    Neither the body nor the metadata names them yet, and ``convert`` would read
    them as documents of the burst.
    """
    before = set(unit_dir.iterdir())
    try:
        yield
    except BaseException:
        for added in set(unit_dir.iterdir()) - before:
            added.unlink(missing_ok=True)
        raise


def _known_destinations(
    part: Segment, source_root: Path, unit_dir: Path, stored: dict
) -> dict[str, str]:
    """``destinations`` for a metadata-only write, which copies nothing.

    Each attachment is the file the stored map names for it, else the file of
    its basename that the stored ``documents`` list, when no other own line
    names that basename. A reference outside the export is never one.
    """
    export_dir = source_root.resolve()
    names = media_lines.attachments_of(part.messages)
    places = media_lines.Destinations(unit_dir, stored, names)
    destinations: dict[str, str] = {}
    for name in names:
        if name in destinations or reference_outside(export_dir, name)[0]:
            continue
        kept = places.kept(name)
        if kept is not None:
            destinations[name] = kept
    return destinations


def _count_links(
    part: Segment, computed: list[dict], lines: list[dict], report: ImportReport
) -> None:
    """Count what this run linked from the export, and apart from it what it only kept.

    ``lines`` is ``computed`` plus the reconstructed links carried forward; the
    export names no reference for those, so they are neither linked nor unlinked.
    """
    report.media_linked += len(computed)
    report.media_unlinked += len(media_lines.attachments_of(part.messages)) - len(
        computed
    )
    report.media_carried += len(lines) - len(computed)


def _metadata_needs_update(
    unit_dir: Path,
    unit_id: str,
    parents: list[str],
    edges: list[dict[str, str]],
    *,
    fingerprint: str = "",
    segment: int | None = None,
    total: int | None = None,
    platform: str = "",
    archive_root: Path | None = None,
    media_map: list[dict] | None = None,
    seconds: list[dict] | None = None,
) -> bool:
    """Would rewriting this unit's metadata actually say anything new?

    Asked so that a refresh over an unchanged conversation touches nothing and
    reports honestly, rather than rewriting 962 identical files and calling it
    work. The segment number and total count too: a grown conversation moves
    them without touching an earlier burst's messages, and they are free to
    correct because `unit_metadata.json` is not an analysis source. So does a
    missing ``platform``, though a re-import normally records it before any
    burst is compared (``record_platform``): this is for a burst that gains a
    platform no other way. So does ``media_map``, the computed ``media_lines``,
    when it differs from the stored one or none is stored: that is how an
    unchanged export gives an older unit its map for free.
    """
    stored = (
        ArchiveStorage.load_unit_metadata(unit_dir, archive_root=archive_root) or {}
    )
    if media_map is not None and stored.get(media_lines.MEDIA_LINES) != media_map:
        return True
    # Absent and empty say the same: an export that gave no second stores none.
    if seconds is not None and (stored.get(LINE_SECONDS) or []) != seconds:
        return True
    if fingerprint and str(stored.get("conversation_fingerprint") or "") != fingerprint:
        return True
    if platform and stored.get("platform") != platform:
        return True
    if segment is not None and stored.get("segment") != segment:
        return True
    if total is not None and stored.get("segments_total") != total:
        return True
    return (
        str(stored.get("message_id") or "") != unit_id
        or list(stored.get("in_reply_to") or []) != parents
        or list(stored.get("reply_edges") or []) != edges
    )


def _write_metadata(
    unit_dir: Path,
    conversation: ChatConversation,
    part: Segment,
    index: int,
    total: int,
    source_root: Path,
    identity: str,
    unit_id: str,
    parents: list[str],
    edges: list[dict[str, str]],
    *,
    documents: list[str] | None,
    media_map: list[dict] | None,
    zone: tzinfo | str,
    source_zone: tzinfo | str,
    archive_root: Path | None = None,
    seconds: list[dict] | None = None,
) -> None:
    """Write `unit_metadata.json`, keeping the document list when not restating it.

    ``documents=None`` means "this is a metadata-only refresh": the body was not
    rewritten and no media were copied, so the stored list is the truth and
    regenerating it from a segment that copied nothing would drop every
    attachment the first import brought in.

    ``seconds`` is ``line_seconds``: ``None`` keeps the stored list as ``None``
    keeps the map, an empty list stores none.

    ``media_map`` is ``media_lines``, required at every call so no writer
    forgets it. ``None`` means it could not be computed, and the stored map
    is kept as ``documents`` is: this function builds metadata from scratch,
    and dropping the key would lose a map ``--backfill-media-lines`` wrote.

    ``zone`` is the archive's declared zone, which ``date`` and ``ended_at``
    are written in; ``source_zone`` is the one the export's own clock was read
    in, recorded because nothing else in the unit says so.

    ``platform`` is written on every write, a metadata-only one included, so a
    burst imported before it was recorded gains it when it is next touched. A
    conversation that states none keeps what the unit already says.
    """
    stored = (
        ArchiveStorage.load_unit_metadata(unit_dir, archive_root=archive_root) or {}
    )
    if documents is None:
        documents = [str(d) for d in (stored.get("documents") or [BODY_FILENAME])]
    metadata = {
        "kind": UnitKind.CHAT.value,
        # Which app exported it, and so which tree it is filed under
        # (``archive.layout.chat_tree``): the conversation name alone does not say.
        "platform": conversation.platform or str(stored.get("platform") or ""),
        "conversation": conversation.name,
        # What `--refresh` checks before it overwrites this body in place: the
        # name above is a folder basename and two conversations can share one.
        "conversation_fingerprint": conversation.stated_fingerprint
        or conversation_fingerprint(conversation.messages, zone),
        "segment": index,
        "segments_total": total,
        "title": f"{conversation.name} {index}/{total}",
        "subject": f"{conversation.name} {_wall(part.started_at, zone):%Y-%m-%d}",
        # The export states when each line was sent, so this is a real
        # timestamp - unlike an imported file's mtime, which is not. Written in
        # the declared zone with its offset: a chat states no sender's clock.
        "date": time_frame.stamp_in(part.started_at, zone),
        "date_synthesised": False,
        "ended_at": time_frame.stamp_in(part.ended_at, zone),
        "source_zone": time_frame.zone_name(source_zone),
        # Ground truth in the same sense mail headers are: the export says who
        # spoke, so it is never left to the model (schema 7's ParticipantSource).
        "participants": list(part.participants),
        "source_path": str(source_root),
        "documents": documents,
        "message_identity": identity,
        "content_digest": identity[7:] if identity.startswith("sha256:") else "",
        # Read by `threads.py` exactly as a mail unit's are, which is why a
        # chat segment joins feature 18's reply graph without that module
        # learning what a chat is. Empty when the export stated no ids.
        "message_id": unit_id,
        "in_reply_to": parents,
        # Message level, kept verbatim beside the unit-level edge: the lifted
        # one answers "which burst answered which", this one is the evidence.
        "reply_edges": edges,
    }
    if conversation.stated_fingerprint:
        # What a later export of the account is compared with (``account_import``).
        metadata[MESSAGE_IDS] = [m.message_id for m in part.messages]
        metadata[CHAT_KEYS] = list(conversation.account_keys)
        metadata[SPEAKER_KEYS] = {
            name: list(speaker.keys)
            for name, speaker in conversation.speakers.items()
            if any(name == m.sender or f"@{name}" in m.text for m in part.messages)
        }
    if conversation.threshold is not None:
        metadata[BURST_SILENCE] = int(conversation.threshold.total_seconds())
    if media_map is None and media_lines.MEDIA_LINES in stored:
        media_map = stored[media_lines.MEDIA_LINES]
    if media_map is not None:
        # Which line carried each file (feature 42 §3). Metadata, not identity.
        metadata[media_lines.MEDIA_LINES] = media_map
    if seconds is None and LINE_SECONDS in stored:
        seconds = stored[LINE_SECONDS]
    if seconds:
        # Each line's send time to the second, on the declared zone's clock. The
        # body and the fingerprint stay minute-precise (``conversation_fingerprint``),
        # so the second is kept here. An export that gave none stores none.
        metadata[LINE_SECONDS] = seconds
    _store_metadata(unit_dir, metadata)


def _store_metadata(unit_dir: Path, metadata: dict) -> None:
    """Write a chat unit's ``unit_metadata.json``, whole or not at all.

    Atomic because most writes here rewrite the metadata of a unit already
    analysed: one cut off halfway would leave a unit that no longer says it is
    a chat, or which conversation it belongs to.
    """
    atomic_write_text(unit_dir / UNIT_METADATA_FILENAME, json.dumps(metadata, indent=2))


def record_platform(
    unit_dir: Path, platform: str, archive_root: Path | None = None
) -> bool:
    """Add ``platform`` to a stored burst's metadata, and nothing else.

    The settling write (``settling``): every other field stays as the import
    that wrote the unit left it, because a plain re-import has no business
    restating them, and ``unit_metadata.json`` is not a source
    ``--redo-changed-sources`` reads, so nothing is re-analysed for it. Only
    fills a gap: a recorded platform is never replaced. False when there was
    nothing to fill or no metadata to fill it in.
    """
    stored = ArchiveStorage.load_unit_metadata(unit_dir, archive_root=archive_root)
    if stored is None or settling.recorded_platform(stored):
        return False
    stored["platform"] = platform
    _store_metadata(unit_dir, stored)
    return True


def import_segment(
    storage: ArchiveStorage,
    conversation: ChatConversation,
    part: Segment,
    index: int,
    total: int,
    source_root: Path,
    known: dict[str, str],
    report: ImportReport,
    *,
    by_id: dict[str, ChatMessage] | None = None,
    owners: dict[str, str] | None = None,
    stored: "StoredBurst | None" = None,
    refresh: bool = False,
    source_zone: tzinfo | str | None = None,
    tree: Path | None = None,
) -> tuple[str, Path | None]:
    """Write one burst, or say why it was not written.

    ``stored`` is the burst already in the archive that this one continues,
    found by where it begins (``match_bursts``). The status is ``imported``,
    ``refreshed`` (rewritten in place), ``metadata_refreshed``,
    ``already_present``, or ``changed`` - its messages differ from what was
    imported and this is not a --refresh, so nothing was written and no
    second copy was made.

    ``tree`` is where a *new* burst is filed (``layout.chat_tree``); the
    driver works it out once, before anything is written. A stored burst is
    rewritten where it is, whichever tree that is.
    """
    zone = storage.zone
    stamps = dict(zone=zone, source_zone=source_zone or zone)
    body = render_segment(conversation.name, part, index, by_id, zone)
    identity = segment_identity(conversation.name, body)

    # Counted before any decision about writing, because these describe the
    # *export* rather than the run: a re-import that writes nothing still
    # reports how many edges the format stated.
    edges = reply_edges(part, owners or {})
    unit_id = unit_message_id(conversation.name, part)
    parents = unit_parents(unit_id, edges)
    report.reply_edges += len(edges)
    report.reply_edges_across_segments += sum(
        1 for e in edges if e["to_unit"] and e["to_unit"] != unit_id
    )
    report.repeated_messages += count_repeats(part)

    if stored is not None and stored.lines == message_lines(body):
        # The messages are unchanged, whatever the header says ("Segment 3 of
        # 5" on a body written before the header lost its total), so there is
        # nothing to re-analyse - but the *metadata* may still be missing a
        # field this import can derive, and `unit_metadata.json` is not a
        # source `--redo-changed-sources` looks at. So under --refresh it is
        # brought up to date for free.
        #
        # This is bug 57: without it a burst is
        # only given its `message_id` when its rendering happens to change, so
        # the *target* of a cross-segment reply - which usually contains no
        # reply itself, and therefore does not change - never gets one, and
        # every edge pointing at it dangles.
        if not refresh:
            return "already_present", stored.unit_dir
        # The map is computed from the body on disk, whose header may be the
        # older one: headers are nobody's line, so no ordinal moves with it.
        try:
            on_disk = (stored.unit_dir / BODY_FILENAME).read_text(encoding="utf-8")
        except (OSError, ValueError):
            on_disk = body
        computed = media_lines_for(
            part,
            on_disk,
            _known_destinations(part, source_root, stored.unit_dir, stored.metadata),
            by_id=by_id,
            zone=zone,
        )
        seconds = media_lines.seconds_carried_forward(
            second_lines_for(part, on_disk, by_id=by_id, zone=zone),
            stored.metadata,
            on_disk,
        )
        lines = media_lines.carried_forward(
            computed, stored.metadata, on_disk, stored.unit_dir, seconds=seconds
        )
        if not _metadata_needs_update(
            stored.unit_dir,
            unit_id,
            parents,
            edges,
            fingerprint=conversation_fingerprint(conversation.messages, zone),
            segment=index,
            total=total,
            platform=conversation.platform,
            archive_root=storage.archive_root,
            media_map=lines,
            seconds=seconds,
        ):
            return "already_present", stored.unit_dir
        # The identity stays the one of the body on disk, which is not rewritten.
        kept = str(stored.metadata.get("message_identity") or identity)
        _write_metadata(
            stored.unit_dir,
            conversation,
            part,
            index,
            total,
            source_root,
            kept,
            unit_id,
            parents,
            edges,
            documents=None,
            media_map=lines,
            seconds=seconds,
            archive_root=storage.archive_root,
            **stamps,
        )
        _count_links(part, computed, lines, report)
        return "metadata_refreshed", stored.unit_dir

    if stored is None and identity in known:
        return "already_present", None
    if stored is not None and not refresh:
        return "changed", stored.unit_dir

    # --refresh: this burst already has a folder, and its messages changed.
    # Rewriting in place keeps the analysis, the media and the folder name,
    # and moves the body's mtime - which is exactly the signal
    # `summarize --redo-changed-sources` exists to read.
    if stored is not None:
        unit_dir, status = stored.unit_dir, "refreshed"
    else:
        status = "imported"
        unit_dir = storage.create_unit_dir(
            part.started_at,
            f"{conversation.name} {index:04d}",
            f"c{identity[7:15]}",
            tree=tree
            if tree is not None
            else layout.chat_tree(conversation.platform, conversation.name),
        )
    replaced = ""
    if stored is not None:
        # The body about to be replaced: a stored link's ordinal counts its lines.
        try:
            replaced = (unit_dir / BODY_FILENAME).read_text(encoding="utf-8")
        except (OSError, ValueError):
            pass
    with whole_or_removed(unit_dir):
        # Before the body: a file that cannot be read then leaves a stored burst as
        # it was, and the next refresh still sees that its messages changed.
        with _new_files_removed(unit_dir):
            destinations = _copy_media(
                part,
                source_root,
                unit_dir,
                report,
                stored=stored.metadata if stored is not None else None,
                shown_dir=storage.relative_dir(unit_dir),
            )
            atomic_write_text(unit_dir / BODY_FILENAME, body)
        computed = lines = media_lines_for(
            part, body, destinations, by_id=by_id, zone=zone
        )
        seconds = second_lines_for(part, body, by_id=by_id, zone=zone)
        if stored is not None:
            # A second an earlier export gave and this one does not, for a line that stayed.
            seconds = media_lines.seconds_carried_forward(
                seconds, stored.metadata, body, before=replaced
            )
            # A reconstructed link the export no longer restates (feature 42 §3, path 3).
            lines = media_lines.carried_forward(
                computed,
                stored.metadata,
                body,
                unit_dir,
                before=replaced,
                seconds=seconds,
            )
        _count_links(part, computed, lines, report)

        documents = [BODY_FILENAME, *dict.fromkeys(destinations.values())]
        if stored is not None:
            # A document the unit already had and still holds stays one, whether
            # or not this export names it: its bytes changed in the export and
            # came in under a new name, say. Dropped from the list, the old file
            # would no longer be claimed as an input of the unit, with whatever
            # was made from it left behind unowned.
            for name in stored.metadata.get("documents") or []:
                name = str(name)
                if (
                    name == Path(name).name
                    and name not in documents
                    and (unit_dir / name).is_file()
                ):
                    documents.append(name)

        _write_metadata(
            unit_dir,
            conversation,
            part,
            index,
            total,
            source_root,
            identity,
            unit_id,
            parents,
            edges,
            documents=documents,
            media_map=lines,
            seconds=seconds,
            archive_root=storage.archive_root,
            **stamps,
        )
    known[identity] = storage.relative_dir(unit_dir)
    return status, unit_dir


# ---------------------------------------------------------------------------
# The driver
# ---------------------------------------------------------------------------


def existing_identities(storage: ArchiveStorage) -> dict[str, str]:
    found: dict[str, str] = {}
    for unit_dir in storage.list_unit_dirs():
        metadata = (
            ArchiveStorage.load_unit_metadata(
                unit_dir, archive_root=storage.archive_root
            )
            or {}
        )
        identity = str(metadata.get("message_identity", "") or "")
        if identity:
            found.setdefault(identity, storage.relative_dir(unit_dir))
    return found


@dataclass
class StoredBurst:
    """One burst of a conversation already in the archive, as a re-import sees it."""

    unit_dir: Path
    metadata: dict
    #: Where it begins, read from its own body: the minute of its first message
    #: that is not carried context, as ``burst_anchor`` writes a new one.
    anchor: str
    #: Its body without the header (``message_lines``).
    lines: str
    #: How many messages it owns, for the --reparse plan.
    messages: int
    #: Whether an analysis was already paid for, which decides which of two
    #: copies of one burst is kept.
    analysed: bool = False

    @property
    def segment(self) -> int | None:
        value = self.metadata.get("segment")
        return value if isinstance(value, int) else None

    @property
    def fingerprint(self) -> str:
        return str(self.metadata.get("conversation_fingerprint") or "")


class UnreadableBurst(Exception):
    """A stored burst of the conversation whose body cannot be read back."""

    def __init__(self, body_file: Path, error: ValueError) -> None:
        super().__init__(f"{body_file}: {error}")
        self.body_file = body_file
        self.error = error


def stored_bursts(storage: ArchiveStorage, conversation: str) -> list[StoredBurst]:
    """Every burst already imported under this conversation's name, by path.

    Found by name and read by body rather than keyed on the segment number:
    the number is a position, and a position is what a re-parse or a grown
    conversation moves (review RC6). Raises ``UnreadableBurst`` for a body
    that is there but cannot be read back.

    The name is not the conversation: ``this_conversation`` says which of
    these are this export's. What reads every burst under the name - the
    backfill's own check, which groups by name - still gets them all.
    """
    found: list[StoredBurst] = []
    for unit_dir in sorted(storage.list_unit_dirs()):
        unit = ArchiveStorage.read_metadata(unit_dir, archive_root=storage.archive_root)
        if unit is None or unit.kind is not UnitKind.CHAT:
            continue
        if unit.conversation != conversation:
            continue
        body_file = unit_dir / BODY_FILENAME
        try:
            body = body_file.read_text(encoding="utf-8")
            own = messages_from_body(body)
        except OSError:
            body, own = "", []
        except ValueError as error:
            # Not UTF-8. Read as empty it would match nothing, and this
            # import would file a second copy beside it.
            raise UnreadableBurst(body_file, error) from error
        anchor = f"{own[0].sent_at:%Y-%m-%d %H:%M}" if own else ""
        found.append(
            StoredBurst(
                unit_dir,
                unit.raw,
                anchor,
                message_lines(body),
                len(own),
                analysed=(unit_dir / ANALYSIS_FILENAME).exists(),
            )
        )
    return found


def match_bursts(
    parts: list[Segment],
    bodies: list[str],
    bursts: list[StoredBurst],
    zone: tzinfo | str,
) -> tuple[list[StoredBurst | None], list[StoredBurst]]:
    """Pair each new burst with the stored one that begins where it begins.

    Returns one match (or None) per part, and the stored bursts nothing
    claimed. Where the archive holds a burst twice - an earlier re-import made
    a second copy (RC6) - the copy whose messages read the same is preferred,
    then one already analysed, and the other is left unclaimed.
    """
    by_anchor: dict[str, list[StoredBurst]] = {}
    for burst in bursts:
        if burst.anchor:
            by_anchor.setdefault(burst.anchor, []).append(burst)
    claimed: set[int] = set()
    matches: list[StoredBurst | None] = []
    for part, body in zip(parts, bodies):
        candidates = [
            b
            for b in by_anchor.get(burst_anchor(part, zone), [])
            if id(b) not in claimed
        ]
        if not candidates:
            matches.append(None)
            continue
        lines = message_lines(body)
        # Stable, so a tie keeps path order.
        pick = sorted(candidates, key=lambda b: (b.lines != lines, not b.analysed))[0]
        claimed.add(id(pick))
        matches.append(pick)
    return matches, [b for b in bursts if id(b) not in claimed]


def another_messenger(burst: StoredBurst, fingerprint: str, platform: str) -> bool:
    """Whether a burst under the name records another messenger, and not this export's opening.

    A conversation is exported by one messenger, so such a burst is another
    conversation's. One that records this export's fingerprint stays this
    conversation's, and settling refuses the import over the contradiction.
    """
    return burst.fingerprint != fingerprint and settling.recorded_platform(
        burst.metadata
    ) not in ("", platform)


def begins_any(
    parts: list[Segment], bursts: list[StoredBurst], zone: tzinfo | str
) -> bool:
    """Whether one of these new bursts begins where one of the stored ``bursts`` begins."""
    anchors = {burst_anchor(part, zone) for part in parts}
    return any(burst.anchor in anchors for burst in bursts)


def this_conversation(
    bursts: list[StoredBurst],
    parts: list[Segment],
    fingerprint: str,
    zone: tzinfo | str,
    *,
    vouched: bool = False,
) -> list[StoredBurst]:
    """This export's bursts among those under its name not ``another_messenger``'s.

    A burst recording this export's fingerprint is this conversation's, and
    one recording none stays ambiguous, as it always was. One recording
    another fingerprint is this conversation read differently since - a
    parser fix (bug 86), a short conversation that grew - when this export
    begins a burst recording that fingerprint, and the guards below then
    refuse ``--refresh`` as they always did; when it begins none, it is
    another conversation unpacked under the same name, and nothing here pairs
    with it, counts it unmatched or checks it. ``vouched`` is ``--reparse``,
    which states that this export is the conversation under its name: it
    keeps every burst, and ``foreign_fingerprints`` refuses on the others.
    """
    if vouched:
        return list(bursts)
    anchors = {burst_anchor(part, zone) for part in parts}
    begun = {burst.fingerprint for burst in bursts if burst.anchor in anchors}
    return [burst for burst in bursts if burst.fingerprint in ("", fingerprint, *begun)]


def fingerprints_of_bursts(bursts: list[StoredBurst]) -> set[str]:
    """Every fingerprint the units about to be overwritten carry, "" included.

    A set rather than the first hit, and an empty string is a member rather
    than a skipped entry: a unit that states no fingerprint is a unit whose
    conversation cannot be established, and the caller has to see that instead
    of borrowing its neighbour's answer.
    """
    return {burst.fingerprint for burst in bursts}


def foreign_fingerprints(
    matches: list[StoredBurst | None], unclaimed: list[StoredBurst], incoming: str
) -> list[str]:
    """Fingerprints only bursts this parse left unmatched carry, when it matched any.

    What ``--reparse`` refuses on. Two conversations unpacked under one folder
    name share the name and nothing else: a re-parse of one begins some of its
    own bursts and none of the other's, and moving the other aside would be
    the collision the fingerprint exists to catch. A re-parse of *one*
    conversation always begins at least one burst of every stored parse of it,
    unless it moved every anchor (a --zone correction), and then there is
    nothing matched to compare with and nothing is claimed here.
    """
    claimed = {burst.fingerprint for burst in matches if burst is not None}
    if not claimed:
        return []
    return sorted({burst.fingerprint for burst in unclaimed} - claimed - {"", incoming})


def conversation_bursts(
    bursts: list[StoredBurst],
    fingerprint: str,
    in_state: str,
    zone: tzinfo | str,
    *,
    vouched: bool = False,
) -> tuple[list[StoredBurst], list[StoredBurst]]:
    """This conversation's bursts among those under its name, and the rest.

    What settling may write to, so never decided by the name: two exports
    unpacked under one folder name share it and nothing else. A burst is this
    conversation's when it records this export's fingerprint. One that records
    none is when the opening its conversation's bursts were cut from,
    reconstructed from their bodies as ``--refresh`` does, is this export's
    and no segment is claimed by two bursts - the rule
    ``--backfill-fingerprints`` applies, since two bursts claiming one segment
    may be two conversations, and the reconstruction cannot say whose opening
    it read. Anything else is left alone.

    ``vouched`` is a ``--reparse`` whose checks passed: it already treats every
    burst under the name as this conversation and rewrites or moves them as
    such, so settling does too. A ``--refresh`` does not vouch. Its guard
    rebuilds the opening from the first burst it meets per segment, so it can
    pass over a same-named conversation that claims a segment too, and it
    rewrites only the bursts ``match_bursts`` pairs; settling by this rule
    instead keeps the other conversation's bursts unrecorded, and keeps a
    ``--refresh --dry-run`` saying what the real run does.
    """
    if vouched:
        return list(bursts), []
    candidates = [burst for burst in bursts if burst.fingerprint in ("", fingerprint)]
    blank = any(not burst.fingerprint for burst in candidates)
    if (
        blank
        and in_state in ("", fingerprint)
        and _opens_as(candidates, fingerprint, zone)
    ):
        own = candidates
    else:
        own = [burst for burst in bursts if burst.fingerprint == fingerprint]
    mine = {id(burst) for burst in own}
    return own, [burst for burst in bursts if id(burst) not in mine]


def refresh_agrees(
    bursts: list[StoredBurst], fingerprint: str, in_state: str, zone: tzinfo | str
) -> tuple[bool, str]:
    """The ``--refresh`` guard: may this export overwrite these bursts, and what it rebuilt.

    Returns whether it agreed, and the fingerprint it reconstructed from the
    stored bodies ("" when it read none), which the refusal shows. ``bursts``
    are this conversation's (``this_conversation``), and where one recording
    this export's fingerprint and one recording none claim the same segment,
    the opening is read from the first: path order alone could read a
    same-named conversation's burst that happens to sort first.
    """
    on_disk = fingerprints_of_bursts(bursts)
    # Classic: the stored fingerprint matches the incoming export
    if on_disk == {fingerprint} and in_state in ("", fingerprint):
        return True, ""
    if in_state not in ("", fingerprint):
        return False, ""
    # Pre-fingerprint: units have no stored fingerprint (or a mix of empty and
    # matching), but reconstruction from their bodies produces the same digest
    # as the incoming export.
    if {f for f in on_disk if f} - {fingerprint}:
        return False, ""
    seg_dirs: dict[int, Path] = {}
    # Stable: path order among the bursts recording this fingerprint, and among those recording none.
    for burst in sorted(bursts, key=lambda b: b.fingerprint != fingerprint):
        if burst.segment is not None:
            seg_dirs.setdefault(burst.segment, burst.unit_dir)
    reconstructed = opening_messages_from_units(seg_dirs)
    if reconstructed is None:
        return False, ""
    reconstructed_fp = conversation_fingerprint(reconstructed, zone)
    return reconstructed_fp == fingerprint, reconstructed_fp


def _opens_as(bursts: list[StoredBurst], fingerprint: str, zone: tzinfo | str) -> bool:
    """Whether these bursts' stored bodies open the way this export does."""
    by_segment: dict[int, Path] = {}
    for burst in bursts:
        if burst.segment is None:
            continue
        if burst.segment in by_segment:
            return False
        by_segment[burst.segment] = burst.unit_dir
    opening = opening_messages_from_units(by_segment)
    return (
        opening is not None and conversation_fingerprint(opening, zone) == fingerprint
    )


def refuse_refresh(
    source_root: Path, conversation: str, units: int, stored: list[str], incoming: str
) -> None:
    """Say what was refused and why, in the terms the reader has to act on."""
    print(
        f"\nRefusing --refresh for '{conversation}': "
        + (
            f"{source_root} holds a different conversation from the {units} unit(s) "
            f"already imported under that name."
            if stored
            else f"the {units} unit(s) already imported under that name were written "
            f"before conversation fingerprints were recorded, so {source_root} cannot "
            f"be shown to hold the same conversation."
        )
    )
    print(
        f"  A conversation is named after its export folder, so two exports unpacked "
        f"into a folder of the same name collide here. --refresh overwrites a body in "
        f"place and keeps its analysis.json, so it would leave {units} unit(s) whose "
        f"text says one thing and whose analysis says another."
    )
    print(
        "  Nothing was written. Import without --refresh to add these messages as new "
        "units, or unpack the export into a directory with a distinct name."
    )
    if stored:
        known = ", ".join(f[:12] for f in stored)
        print(f"  stored fingerprint(s) {known}, this export {incoming[:12]}.")
        print(
            "  If this is the same conversation and it reads differently because the "
            "parser changed since it was imported, --refresh --reparse replaces what was "
            "imported with this parse. Add --dry-run to see its plan first."
        )


def print_reparse_plan(
    storage: ArchiveStorage,
    conversation: ChatConversation,
    parts: list[Segment],
    bodies: list[str],
    matches: list[StoredBurst | None],
    unclaimed: list[StoredBurst],
    stored: list[str],
    fingerprint: str,
) -> None:
    """What ``--reparse`` does to each burst, before it does it (bug 86)."""
    shown = ", ".join(f[:12] for f in stored) or "none"
    print(
        f"\nRe-parsing '{conversation.name}': stored fingerprint(s) {shown}, "
        f"this export {fingerprint[:12]}."
    )
    before = sum(1 for match in matches if match is not None) + len(unclaimed)
    print(f"  {len(parts)} burst(s) in this parse; {before} imported before.")
    for part, body, match in zip(parts, bodies, matches):
        anchor = burst_anchor(part, storage.zone)
        if match is None:
            print(f"  {anchor}  new, {len(part.messages)} message(s)")
        elif match.lines == message_lines(body):
            print(f"  {anchor}  unchanged, {len(part.messages)} message(s)")
        else:
            print(
                f"  {anchor}  {match.messages} -> {len(part.messages)} message(s), "
                f"rewritten in place"
            )
    moments = [m.sent_at for m in conversation.messages]
    first = f"{_wall(min(moments), storage.zone):%Y-%m-%d %H:%M}"
    last = f"{_wall(max(moments), storage.zone):%Y-%m-%d %H:%M}"
    outside = 0
    for burst in unclaimed:
        analysed = " and its analysis" if burst.analysed else ""
        beyond = bool(burst.anchor) and not first <= burst.anchor <= last
        outside += beyond
        print(
            f"  moved aside: {shown_path(burst.unit_dir, storage.archive_root)} "
            f"({burst.messages} message(s){analysed}"
            f"{', outside this export' if beyond else ''})"
        )
    if outside:
        # Worth saying either way: a burst the old parser made of pasted dates
        # lies outside, and so does every burst of a longer export than this.
        print(
            f"  {outside} of them begin outside this export ({first} to {last}): expected "
            f"for bursts made of misdated lines, but if this export is shorter than the one "
            f"imported, they hold messages it does not have."
        )


def plan_conversation_settlement(
    storage: ArchiveStorage,
    conversation: ChatConversation,
    tree: Path,
    bursts: list[StoredBurst],
    in_state: str,
    *,
    vouched: bool = False,
    paired: list[StoredBurst | None] | None = None,
    filing: int = 0,
    named: list[StoredBurst] | None = None,
) -> settling.Settlement:
    """What settling this conversation's stored bursts takes (``settling``). Reads only.

    ``paired`` are the bursts a ``--refresh`` whose guard passed pairs with
    this export's (``match_bursts``): it rewrites them with this export's
    fingerprint, so they are this conversation's whatever else is under the
    name. ``filing`` is how many new bursts the run files if nothing stops it.
    The dry run and the real run both plan here, so the preview says what the
    run does. ``named`` is every burst under the name, ``bursts`` when not
    given: the backfill the remedy is judged by reads them all.
    """
    fingerprint = conversation_fingerprint(conversation.messages, storage.zone)
    own, others = conversation_bursts(
        bursts, fingerprint, in_state, storage.zone, vouched=vouched
    )
    pairs = {id(burst) for burst in paired or [] if burst is not None}
    stamped = [burst for burst in others if id(burst) in pairs]
    others = [burst for burst in others if id(burst) not in pairs]
    settlement = settling.plan_settlement(
        storage,
        conversation.platform,
        tree,
        own,
        others,
        fingerprint=fingerprint,
        stamped=stamped,
    )
    settlement.filing = filing
    if settlement.unproven:
        note_remedies(storage, settlement, bursts if named is None else named)
    return settlement


def new_bursts(
    name: str,
    bodies: list[str],
    matches: list[StoredBurst | None],
    known: dict[str, str],
) -> int:
    """How many bursts ``import_segment`` files as new: paired with none, and not present."""
    return len(
        {
            segment_identity(name, body)
            for body, match in zip(bodies, matches)
            if match is None and segment_identity(name, body) not in known
        }
    )


def already_filed(
    name: str,
    bodies: list[str],
    matches: list[StoredBurst | None],
    known: dict[str, str],
) -> int:
    """How many segments the archive already holds: paired with a stored burst, or present."""
    return sum(
        1
        for body, match in zip(bodies, matches)
        if match is not None or segment_identity(name, body) in known
    )


def preview_settlement(
    storage: ArchiveStorage,
    name: str,
    settlement: settling.Settlement,
    report: ImportReport,
) -> bool:
    """A dry run's account of the settling. True when the real run would write no burst."""
    if settlement.contradicting:
        report.platform_refused = [
            storage.relative_dir(burst.unit_dir)
            for burst, _why in settlement.contradicting
        ]
    else:
        report.awaiting_nest = [
            storage.relative_dir(b.unit_dir) for b in settlement.unnested
        ]
    for line in settling.preview_lines(settlement, name, storage):
        print(line)
    return bool(settlement.contradicting or settlement.unnested)


def settle_conversation(
    storage: ArchiveStorage,
    name: str,
    settlement: settling.Settlement,
    report: ImportReport,
) -> bool:
    """Record the platform this export settles, before any burst is written.

    False, with nothing written, when a stored burst says the other messenger.
    Raises ``RelocationRefused`` - exit 1 on the command line, 409 in the
    workshop - once the platform is recorded, when bursts of the conversation
    are still under ``chat/`` or at the root: the record is what lets
    ``corpus nest`` move them, and a burst filed now would sit in another tree.
    When some of them are this conversation's only by a ``--refresh`` pairing
    them (``Settlement.refresh_first``) the caller raises instead, once the
    refresh has stamped them and before any new burst.
    """
    if settlement.contradicting:
        report.platform_refused = [
            storage.relative_dir(burst.unit_dir)
            for burst, _why in settlement.contradicting
        ]
        print()
        for line in settling.contradiction_lines(settlement, name, storage):
            print(line)
        return False
    for burst in settlement.unrecorded:
        if record_platform(burst.unit_dir, settlement.platform, storage.archive_root):
            report.platform_recorded.append(storage.relative_dir(burst.unit_dir))
    if settlement.unnested and not settlement.refresh_first:
        refuse_for_nest(storage, name, settlement, report)
    return True


def refuse_for_nest(
    storage: ArchiveStorage,
    name: str,
    settlement: settling.Settlement,
    report: ImportReport,
) -> None:
    """Raise ``RelocationRefused``: bursts of this conversation wait for ``corpus nest``."""
    report.awaiting_nest = [
        storage.relative_dir(b.unit_dir) for b in settlement.unnested
    ]
    message = "\n".join(
        settling.relocation_lines(
            settlement, name, storage, len(report.platform_recorded)
        )
    )
    print()
    print(message)
    raise RelocationRefused(message)


@dataclass
class _Pairing:
    """The export's segments rendered and paired with the bursts already stored."""

    by_id: dict[str, ChatMessage]
    bodies: list[str]
    bursts: list[StoredBurst]
    matches: list[StoredBurst | None]
    unclaimed: list[StoredBurst]
    on_disk: set[str]
    filing_new: int


def _load_source_zone(
    requested: str | None, default: str, source_root: Path
) -> tzinfo | None:
    """The zone the export's clock showed, or None after refusing an unknown name."""
    try:
        return time_frame.load_zone(requested or default)
    except ValueError:
        print(
            f"Refusing {source_root}: --zone {requested!r} is not a time zone this machine "
            f"knows. Use an IANA name such as 'Europe/Berlin' or 'America/New_York'."
        )
        print("  Nothing was written.")
        return None


def _read_importable_conversation(
    source_root: Path,
    date_order: str | None,
    source_zone: tzinfo,
    report: ImportReport,
) -> ChatConversation | None:
    """Read the export, or say why there is nothing to import and return None."""
    try:
        conversation = read_conversation(
            source_root, date_order=date_order, zone=source_zone
        )
    except whatsapp.DateOrderError as refused:
        # Refused whole, before anything is written, and the same way on a
        # plain import, a --refresh and a dry run - all three read the file
        # through here. Importing the lines that do parse would misdate or
        # drop the rest without a word.
        report.date_order_refused = True
        print(f"Refusing {source_root}: {refused}")
        print("  Nothing was written.")
        return None
    except SeveralExportsError as several:
        # Which one was meant is not in the folder, and importing the first
        # by name dropped the rest without a word (RC18).
        report.several_exports = [path.name for path in several.candidates]
        print(
            f"Refusing {source_root}: it holds {len(several.candidates)} WhatsApp export "
            f"files, and which one is meant is not guessed:"
        )
        for path in several.candidates:
            print(f"  {path.name}")
        print(
            f"  Import one at a time by pointing --from at the file itself, e.g. "
            f'corpus import-chat --from "{several.candidates[0]}".'
        )
        print(
            f"  Imported that way, each is named after this folder ('{source_root.name}'). "
            f"To give each conversation its own name, move each export into a folder "
            f"named after it first."
        )
        print("  Nothing was written.")
        return None
    if conversation is None:
        print(
            f"Nothing to import: {source_root} is no WhatsApp _chat.txt, no "
            f"Telegram export directory, no Signal export (a folder with main.jsonl), and "
            f"no copy of the folder Messages of a Mac (with chat.db)."
        )
        return None
    if not conversation.messages:
        print(f"Nothing to import: {source_root} holds no readable messages.")
        return None
    return conversation


def _read_named_bursts(
    storage: ArchiveStorage, conversation_name: str
) -> list[StoredBurst] | None:
    """The bursts stored under the conversation's name, or None if one cannot be read."""
    try:
        return stored_bursts(storage, conversation_name)
    except UnreadableBurst as unreadable:
        print(
            f"Not imported: {shown_path(unreadable.body_file, storage.archive_root)} "
            f"cannot be read back ({unreadable.error}). Without it this import cannot "
            f"tell which bursts of '{conversation_name}' the archive already holds, "
            f"and could file a second copy. Restore or remove that unit, then import again."
        )
        return None


def _resolve_threshold(
    storage: ArchiveStorage,
    conversation: ChatConversation,
    named: list[StoredBurst],
    compatible: list[StoredBurst],
    fingerprint: str,
    overlap: int,
    reparse: bool,
    report: ImportReport,
) -> tuple[dict, Entry, timedelta]:
    """The conversation's state, its entry, and the silence threshold to segment at."""
    filing = storage.zone
    platform = conversation.platform
    state = load_chat_state(storage)
    entry = conversation_entry(
        state,
        conversation.name,
        fingerprint,
        platform,
        named,
        compatible,
        lambda frozen, stored: begins_any(
            segment(conversation.messages, frozen, overlap_messages=overlap),
            stored,
            filing,
        ),
        vouched=reparse,
    )
    threshold = entry.threshold
    report.threshold_was_frozen = threshold is not None
    if threshold is None:
        threshold = adaptive_threshold(conversation.messages)
    return state, entry, threshold


def _announce_segmentation(
    storage: ArchiveStorage,
    conversation: ChatConversation,
    parts: list[Segment],
    threshold: timedelta,
    tree: str,
    source_zone: tzinfo,
    report: ImportReport,
) -> None:
    """Record the segmentation on the report and tell the operator where bursts go."""
    filing = storage.zone
    report.conversation = conversation.name
    report.segments = len(parts)
    report.threshold = threshold
    report.format_states_replies = conversation.states_replies

    hours = threshold.total_seconds() / 3600
    origin = (
        "frozen on an earlier import"
        if report.threshold_was_frozen
        else "derived from this conversation"
    )
    print(
        f"'{conversation.name}': {len(conversation.messages)} message(s), "
        f"{len(parts)} segment(s) at a {hours:.1f}h silence threshold ({origin})."
    )
    filed_under = shown_path(storage.base_path / tree, storage.archive_root)
    print(f"  New bursts are filed under {filed_under}/.")
    if time_frame.zone_name(source_zone) != time_frame.zone_name(filing):
        print(
            f"  Read on the export's clock ({time_frame.zone_name(source_zone)}) and written "
            f"in the archive's ({time_frame.zone_name(filing)})."
        )


def _pair_segments(
    conversation: ChatConversation,
    parts: list[Segment],
    compatible: list[StoredBurst],
    fingerprint: str,
    known: dict[str, str],
    filing: tzinfo,
    reparse: bool,
    report: ImportReport,
) -> _Pairing:
    """Render each segment and pair it with the stored burst it continues."""
    by_id = {m.message_id: m for m in conversation.messages if m.message_id}
    bodies = [
        render_segment(conversation.name, part, index, by_id, filing)
        for index, part in enumerate(parts, 1)
    ]
    bursts = this_conversation(compatible, parts, fingerprint, filing, vouched=reparse)
    matches, unclaimed = match_bursts(parts, bodies, bursts, filing)
    on_disk = fingerprints_of_bursts(bursts)
    filing_new = new_bursts(conversation.name, bodies, matches, known)

    claimed_anchors = {match.anchor for match in matches if match is not None}
    report.unmatched = len(unclaimed)
    report.duplicates = sum(1 for burst in unclaimed if burst.anchor in claimed_anchors)
    return _Pairing(by_id, bodies, bursts, matches, unclaimed, on_disk, filing_new)


def _refresh_refused(
    source_root: Path,
    conversation: ChatConversation,
    fingerprint: str,
    in_state: str,
    pairing: _Pairing,
    named: list[StoredBurst],
    filing: tzinfo,
    dry_run: bool,
    report: ImportReport,
) -> bool:
    """Refuse a --refresh whose stored bursts do not agree with this export."""
    bursts = pairing.bursts
    agreed, reconstructed_fp = (
        refresh_agrees(bursts, fingerprint, in_state, filing) if bursts else (False, "")
    )
    if agreed:
        return False
    refused = bursts or named
    report.refresh_refused = len(refused)
    stored_shown = sorted(f for f in fingerprints_of_bursts(refused) | {in_state} if f)
    if not stored_shown and reconstructed_fp:
        stored_shown = [reconstructed_fp]
    refuse_refresh(
        source_root,
        conversation.name,
        len(refused),
        stored_shown,
        fingerprint,
    )
    if dry_run:
        print("\nDry run: the import would be refused as above.")
    return True


def _print_dry_run_plan(
    storage: ArchiveStorage,
    conversation: ChatConversation,
    parts: list[Segment],
    pairing: _Pairing,
    known: dict[str, str],
    settlement: settling.Settlement,
    filing: tzinfo,
    report: ImportReport,
) -> None:
    """Say what a dry run would import or settle, and write nothing."""
    for index, part in enumerate(parts, 1):
        print(
            f"  would import segment {index:>4}  {_wall(part.started_at, filing):%Y-%m-%d %H:%M}"
            f" .. {_wall(part.ended_at, filing):%Y-%m-%d %H:%M}  {len(part.messages):>4} message(s)"
        )
    if preview_settlement(storage, conversation.name, settlement, report):
        print(
            "\nDry run: nothing was written, and this import would create no unit "
            "until the above is settled."
        )
    else:
        present = already_filed(
            conversation.name, pairing.bodies, pairing.matches, known
        )
        print(
            f"\nDry run: {pairing.filing_new} unit(s) would be created"
            + (f", {present} segment(s) already in the archive" if present else "")
            + ". Nothing was written."
        )


def _reparse_stops_import(
    storage: ArchiveStorage,
    source_root: Path,
    conversation: ChatConversation,
    parts: list[Segment],
    pairing: _Pairing,
    fingerprint: str,
    in_state: str,
    settlement: settling.Settlement,
    dry_run: bool,
    report: ImportReport,
) -> bool:
    """Check and show the --reparse plan; True when the import stops here."""
    bursts = pairing.bursts
    matches = pairing.matches
    unclaimed = pairing.unclaimed
    # The flag is the operator's statement that this export is the
    # conversation already imported under its name; the plan is what makes
    # it an informed one. What can be checked without guessing is checked:
    # a re-parse corrects how one conversation was read, so somebody who
    # spoke in it before must speak in it now.
    before = {str(p) for b in bursts for p in (b.metadata.get("participants") or [])}
    if before and not before & set(conversation.participants):
        report.refresh_refused = len(bursts)
        print(
            f"\nRefusing --reparse for '{conversation.name}': nobody who speaks in the "
            f"{len(bursts)} unit(s) imported under that name ({', '.join(sorted(before))}) "
            f"speaks in {source_root}. A re-parse corrects how one conversation was "
            f"read; this is another conversation under the same folder name."
        )
        print("  Nothing was written.")
        return True
    foreign = foreign_fingerprints(matches, unclaimed, fingerprint)
    if foreign:
        others = [b for b in unclaimed if b.fingerprint in foreign]
        report.refresh_refused = len(bursts)
        print(
            f"\nRefusing --reparse for '{conversation.name}': {len(others)} unit(s) "
            f"imported under that name carry fingerprint(s) "
            f"{', '.join(f[:12] for f in foreign)}, and {source_root} begins none of "
            f"their bursts while it does begin others. They are another conversation "
            f"unpacked under the same folder name, and a re-parse would move them aside."
        )
        print(
            "  Nothing was written. A plain import or --refresh of either export leaves "
            "the other's units alone; a re-parse replaces what was imported under the "
            "name, so it cannot."
        )
        return True
    print_reparse_plan(
        storage,
        conversation,
        parts,
        pairing.bodies,
        matches,
        unclaimed,
        sorted(f for f in pairing.on_disk | {in_state} if f),
        fingerprint,
    )
    if dry_run:
        preview_settlement(storage, conversation.name, settlement, report)
        print("\nDry run: nothing was written.")
        return True
    return False


def _import_segments(
    storage: ArchiveStorage,
    source_root: Path,
    conversation: ChatConversation,
    parts: list[Segment],
    pairing: _Pairing,
    settlement: settling.Settlement,
    known: dict[str, str],
    refresh: bool,
    reparse: bool,
    source_zone: tzinfo,
    tree: str,
    report: ImportReport,
    watch: RunWatch,
) -> None:
    """Write each segment as a unit and count what became of it on the report."""
    owners = owners_by_message_id(conversation.name, parts)
    # Resolved, because it is recorded as ``source_path``: a relative --from
    # names nothing once the import's working directory is gone, and nest
    # looks for the export there only at an absolute path. As import-files.
    root_for_media = (
        source_root if source_root.is_dir() else source_root.parent
    ).resolve()
    for index, (part, match) in enumerate(zip(parts, pairing.matches), 1):
        watch.report(STEP_ACQUIRE, index - 1, len(parts))
        if settlement.refresh_first and match is None:
            # Stopping for nest below: the refresh stamps what it pairs, and
            # files nothing beside bursts still under chat/ or at the root.
            continue
        try:
            status, unit_dir = import_segment(
                storage,
                conversation,
                part,
                index,
                len(parts),
                root_for_media,
                known,
                report,
                by_id=pairing.by_id,
                owners=owners,
                stored=match,
                refresh=refresh,
                source_zone=source_zone,
                tree=tree,
            )
        except OSError as e:
            if reparse:
                # What the re-parse no longer has is moved aside after this, and
                # that must not happen while a part that replaces it is missing.
                raise
            report.failed += 1
            print(f"  ❌ Could not import segment {index}: {copy_fault(e)}")
            continue
        if status == "imported":
            report.imported += 1
            if unit_dir is not None:
                report.created.append(storage.relative_dir(unit_dir))
        elif status == "refreshed":
            report.refreshed += 1
            if unit_dir is not None:
                report.created.append(storage.relative_dir(unit_dir))
        elif status == "metadata_refreshed":
            report.metadata_refreshed += 1
        elif status == "changed":
            report.changed += 1
        else:
            report.already_present += 1


def _move_aside_unclaimed(
    storage: ArchiveStorage,
    conversation_name: str,
    fingerprint: str,
    unclaimed: list[StoredBurst],
    report: ImportReport,
) -> None:
    """Move aside the bursts a re-parse no longer has, and record which left."""
    # Bursts this parse no longer has: a boundary moved, or they were made
    # of lines the parser now reads as text. Moved aside with their
    # analysis rather than deleted, as every superseded unit is.
    leaving = [storage.relative_dir(burst.unit_dir) for burst in unclaimed]
    storage.supersede_unit_dirs(
        leaving,
        label=f"reparse-{conversation_key(conversation_name)}-{fingerprint[:12]}",
    )
    # Only what actually left: a folder that could not be moved was warned
    # about, and is still where it was.
    report.moved_aside = [r for r in leaving if not (storage.base_path / r).exists()]


def _record_conversation_state(
    storage: ArchiveStorage,
    state: dict,
    entry: Entry,
    conversation: ChatConversation,
    threshold: timedelta,
    fingerprint: str,
    reparse: bool,
    report: ImportReport,
) -> None:
    """Freeze the threshold, or store the fingerprint, in ``chat_state.json``."""
    platform = conversation.platform
    if not report.threshold_was_frozen:
        freeze_threshold(
            storage,
            state,
            entry,
            conversation.name,
            threshold,
            len(conversation.messages),
            fingerprint=fingerprint,
            platform=platform,
        )
    elif reparse:
        replace_fingerprint(
            storage, state, entry, conversation.name, fingerprint, platform
        )
    else:
        remember_fingerprint(
            storage, state, entry, conversation.name, fingerprint, platform
        )


def _print_import_summary(
    storage: ArchiveStorage,
    conversation_name: str,
    settlement: settling.Settlement,
    refresh: bool,
    reparse: bool,
    report: ImportReport,
) -> None:
    """Print the Finished line and the notes on what the import left alone."""
    print(
        f"\nFinished. Imported {report.imported}, "
        + (
            f"refreshed {report.refreshed} body/bodies and "
            f"{report.metadata_refreshed} metadata-only, "
            if refresh
            else ""
        )
        + f"skipped {report.already_present} already present, "
        f"copied {report.media_copied} media file(s)."
    )
    if report.failed:
        again = " with --refresh" if refresh else ""
        print(
            f"  {report.failed} burst(s) failed and were not written. Import the "
            f"export again{again} to try them again."
        )
    if report.platform_recorded:
        print(
            f"  Recorded platform {settlement.platform} on {len(report.platform_recorded)} "
            f"burst(s) imported before it was recorded: unit_metadata.json only, nothing "
            f"to re-analyse."
        )
    if settlement.unproven:
        # Judged on the archive this run leaves: a burst it filed is under the
        # name too, and the backfill would read it.
        note_remedies(storage, settlement, stored_bursts(storage, conversation_name))
    for line in settling.unproven_lines(
        settlement, conversation_name, storage, filed=report.imported
    ):
        print(line)
    if report.changed:
        print(
            f"  {report.changed} burst(s) read differently from what was imported and were "
            f"left as they are, with no second copy made. 'import-chat --refresh' rewrites "
            f"them in place."
        )
    if report.unmatched and not reparse:
        copies = (
            f" ({report.duplicates} of them a second copy of one that does)"
            if report.duplicates
            else ""
        )
        print(
            f"  {report.unmatched} unit(s) already under '{conversation_name}' match no "
            f"burst of this export{copies}, and were left as they are. If this export "
            f"holds the whole conversation, 'import-chat --refresh --reparse --dry-run' "
            f"shows what a re-parse would move aside."
        )
    if report.moved_aside:
        print(
            f"  Moved aside {len(report.moved_aside)} unit(s) this parse no longer has, "
            f"analysis included. They are hidden from every later stage but still on disk; "
            f"run 'render' and 'index' to drop them from the timeline and the index."
        )
    if report.format_states_replies:
        print(
            f"  {report.reply_edges} stated reply edge(s), "
            f"{report.reply_edges_across_segments} of them between segments."
        )
    else:
        print(
            "  No reply edges: this export format does not record which message "
            "a reply answers, and one is never inferred."
        )
    if report.repeated_messages:
        print(
            f"  {report.repeated_messages} repeated line(s) from the same sender "
            f"within {int(REPEAT_WINDOW.total_seconds())}s - reported, not removed."
        )
    if report.refreshed or report.metadata_refreshed:
        print(
            f"  Refreshed units keep their analysis. Only the {report.refreshed} whose "
            f"body moved need 'summarize --redo-changed-sources'; the metadata-only "
            f"ones cost nothing and exist so a reply's target can be resolved."
        )


def print_media_notes(report: ImportReport) -> None:
    """Print the notes on referenced files that were missing, refused, linked or renamed."""
    if report.media_missing:
        print(
            f"  {len(report.media_missing)} referenced file(s) were not in the export "
            f"and could not be copied."
        )
    if report.media_refused:
        print(
            f"  {len(report.media_refused)} referenced file(s) point outside the export "
            f"(an absolute path, a '..' or a symlink) and were not copied."
        )
    if report.media_linked or report.media_unlinked:
        print(
            f"  Recorded the line that carried {report.media_linked} file(s) (media_lines)"
            + (
                f"; {report.media_unlinked} reference(s) stay unlinked: not in the export, "
                f"refused, or named by two lines."
                if report.media_unlinked
                else "."
            )
        )
    if report.media_carried:
        print(
            f"  Kept {report.media_carried} reconstructed link(s) (media_lines): the export no "
            f"longer names the file, the unit still holds it, and its line still reads as a "
            f"voice note at the same minute by the same speaker."
        )
    if report.media_suffixed:
        print(
            f"  {len(report.media_suffixed)} file(s) shared a name with another file of their "
            f"burst and were copied under a name of their own, e.g. "
            f"{report.media_suffixed[0]}. Nothing already there was renamed; a unit that "
            f"gained a file is converted and analysed again for it."
        )


@dataclass(frozen=True)
class _AccountSource:
    """An export of a whole account that ``import-chat`` was given."""

    label: str
    main: Path
    read: Callable[[Path, tzinfo], AccountExport]


def _account_source(source: Path) -> _AccountSource | None:
    """The export of an account at ``source``, or None when it is one chat."""
    for label, app in (("Signal", signal_app), ("Messages", messages_app)):
        main = app.main_file(source)
        if main is not None:
            return _AccountSource(label, main, app.read_export)
    return None


def _import_account(
    settings,
    source: _AccountSource,
    *,
    dry_run: bool,
    overlap: int,
    refresh: bool,
    reparse: bool,
    watch: RunWatch,
) -> ImportReport:
    """Every chat of an account (ADR-2027-01-01-wxp), or say why there is nothing to import."""
    # Imported here, not at the top: it imports the burst writer of this module.
    from email_to_disk.acquire.chat.account_import import (
        UnreadableUnit,
        import_account,
    )

    shown = source.main.parent
    if reparse:
        print(
            f"Refusing {shown}: an import of {source.label} never rewrites a stored chat, so "
            "--reparse has nothing to do. Import the export without it."
        )
        return ImportReport()
    try:
        export = source.read(source.main, settings.zone)
    except ExportRefused as refused:
        print(f"Refusing {shown}: {refused}")
        print("  Nothing was written.")
        return ImportReport(failed=1, refusal=str(refused))
    if refresh:
        print(
            f"A stored message of {source.label} is never rewritten, so --refresh changes nothing "
            "here. New messages are imported."
        )
    if export.unreadable:
        numbers = ", ".join(map(str, export.unreadable[:SHOWN_LINES]))
        more = "" if len(export.unreadable) <= SHOWN_LINES else ", ..."
        print(
            f"Warning: {len(export.unreadable)} {export.counted} could not be "
            f"read and are left out. Their numbers: {numbers}{more}."
        )
    if export.notices:
        print(
            f"{export.notices} notice(s) of the app are not imported, such as a changed "
            "name or timer."
        )
    for hint in export.hints:
        print(hint)
    if not export.conversations:
        print(f"Nothing to import: {shown} holds no readable messages.")
        return ImportReport()
    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    try:
        report = import_account(
            storage,
            source.main.parent.resolve(),
            export.conversations,
            overlap=overlap,
            dry_run=dry_run,
            watch=watch,
        )
    except UnreadableUnit as unreadable:
        refusal = (
            f"the unit_metadata.json of {unreadable} cannot be read. Without it this "
            "import cannot tell which messages the archive holds. Restore or remove "
            "that unit, then import again."
        )
        print(f"Not imported: {refusal}")
        return ImportReport(failed=1, refusal=refusal)

    if not dry_run:
        print(NEXT_STEP)
    return report


def run_chat_import(
    settings,
    source: str | Path,
    *,
    dry_run: bool = False,
    overlap: int = DEFAULT_OVERLAP,
    refresh: bool = False,
    date_order: str | None = None,
    zone: str | None = None,
    reparse: bool = False,
    watch: RunWatch = UNWATCHED,
) -> ImportReport:
    """`corpus import-chat --from DIR`. Writes only inside the archive.

    ``zone`` (``--zone``) is the zone the export's own clock showed, for an
    export made outside the archive's ``time_zone``; the archive still files and
    writes every time in ``time_zone``. ``reparse`` (``--refresh --reparse``)
    replaces what was imported from this conversation with this parse, and is
    the one path that may replace a stored fingerprint (bug 86).

    Refused - a dry run, a ``--refresh`` and a ``--reparse`` included - while
    ``corpus nest`` has anything to move (``refuse_until_nested``): checked once
    the flags are known to be usable, and before the export is read or the
    archive written.

    Once the export is read its platform is certain, and before any burst is
    written the conversation's stored bursts are settled (``settling``): a
    burst recording no platform gains it, one saying the other messenger
    refuses the import with nothing written, and any still under ``chat/`` or
    at the root raise ``RelocationRefused`` once the platform is recorded, so
    ``corpus nest`` moves them before a new burst is filed beside them. A
    ``--refresh`` counts the bursts it pairs as the conversation's too, and
    rewrites them before that refusal, since their fingerprint is what nest
    tells them apart by. A dry run plans from the same reads, the same
    ``--refresh`` guard and the same settlement, says what it would record and
    whether it would stop or be refused, and writes nothing.
    """
    source_root = Path(source).expanduser()
    report = ImportReport()
    if reparse and not refresh:
        print(
            "--reparse rewrites what was imported, so it is given with --refresh: "
            "import-chat --from PATH --refresh --reparse (add --dry-run to see the plan)."
        )
        return report
    source_zone = _load_source_zone(zone, settings.time_zone, source_root)
    if source_zone is None:
        return report
    refuse_until_nested(settings)
    account = _account_source(source_root)
    if account is not None:
        return _import_account(
            settings,
            account,
            dry_run=dry_run,
            overlap=overlap,
            refresh=refresh,
            reparse=reparse,
            watch=watch,
        )
    conversation = _read_importable_conversation(
        source_root, date_order, source_zone, report
    )
    if conversation is None:
        return report

    # Before anything is written: a conversation no parser named a platform
    # for has no tree, and finding that out on the first new burst would leave
    # the bursts before it written.
    tree = layout.chat_tree(conversation.platform, conversation.name)
    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    filing = storage.zone
    # Read only, and read the same way by a dry run: the preview is planned
    # from what the real run plans from. Read before the threshold, because
    # which frozen threshold is this conversation's is decided by them.
    known = existing_identities(storage)
    named = _read_named_bursts(storage, conversation.name)
    if named is None:
        return report
    fingerprint = conversation_fingerprint(conversation.messages, filing)
    platform = conversation.platform
    compatible = [b for b in named if not another_messenger(b, fingerprint, platform)]
    state, entry, threshold = _resolve_threshold(
        storage, conversation, named, compatible, fingerprint, overlap, reparse, report
    )

    parts = segment(conversation.messages, threshold, overlap_messages=overlap)
    _announce_segmentation(
        storage, conversation, parts, threshold, tree, source_zone, report
    )
    pairing = _pair_segments(
        conversation, parts, compatible, fingerprint, known, filing, reparse, report
    )
    in_state = entry.fingerprint

    # The guard runs before the first write rather than per segment: a refusal
    # halfway through would leave the archive holding two conversations spliced
    # together, which is worse than the state it was called to prevent. A dry
    # run stops here too, saying the same refusal. A --refresh of an export
    # none of whose bursts are here, under a name another conversation's are,
    # is refused as it always was: there is nothing of its own to refresh, and
    # the collision is what the operator has to hear about.
    if (
        refresh
        and named
        and not reparse
        and _refresh_refused(
            source_root,
            conversation,
            fingerprint,
            in_state,
            pairing,
            named,
            filing,
            dry_run,
            report,
        )
    ):
        return report

    # Read only; written after the re-parse checks, so that a refused re-parse
    # still writes nothing. One plan for the dry run and the real run, so the
    # preview cannot say what the run does not do. Unless re-parsing, a
    # --refresh guard that passed vouches for the bursts it pairs, not for
    # every burst under the name (``conversation_bursts``).
    settlement = plan_conversation_settlement(
        storage,
        conversation,
        tree,
        pairing.bursts,
        in_state,
        vouched=reparse,
        paired=pairing.matches if refresh and not reparse else None,
        filing=pairing.filing_new,
        named=named,
    )

    if dry_run and not reparse:
        _print_dry_run_plan(
            storage, conversation, parts, pairing, known, settlement, filing, report
        )
        return report

    if reparse and _reparse_stops_import(
        storage,
        source_root,
        conversation,
        parts,
        pairing,
        fingerprint,
        in_state,
        settlement,
        dry_run,
        report,
    ):
        return report

    if not settle_conversation(storage, conversation.name, settlement, report):
        return report

    _import_segments(
        storage,
        source_root,
        conversation,
        parts,
        pairing,
        settlement,
        known,
        refresh,
        reparse,
        source_zone,
        tree,
        report,
        watch,
    )
    if settlement.refresh_first:
        refuse_for_nest(storage, conversation.name, settlement, report)

    if reparse and pairing.unclaimed:
        _move_aside_unclaimed(
            storage, conversation.name, fingerprint, pairing.unclaimed, report
        )
    report.reparsed = reparse

    _record_conversation_state(
        storage, state, entry, conversation, threshold, fingerprint, reparse, report
    )
    _print_import_summary(
        storage, conversation.name, settlement, refresh, reparse, report
    )
    print_media_notes(report)
    print(NEXT_STEP)
    return report


# ---------------------------------------------------------------------------
# Fingerprint backfill: stamp from stored bodies, no export needed
# ---------------------------------------------------------------------------


@dataclass
class BackfillReport:
    stamped: int = 0
    already_had: int = 0
    refused_collision: int = 0
    refused_unreadable: int = 0
    refused_disagreement: int = 0


def _group_chat_units(
    storage: ArchiveStorage,
) -> tuple[dict[str, dict[int, Path]], dict[str, int]]:
    """Group chat units by conversation name, mapping segment → unit dir.

    When two units claim the same segment, the value is set to None as a
    collision sentinel. Returns (groups, unit_counts) where unit_counts tracks
    the total number of chat units per conversation name.
    """
    groups: dict[str, dict[int, Path]] = {}
    counts: dict[str, int] = {}
    for unit_dir in storage.list_unit_dirs():
        unit = ArchiveStorage.read_metadata(unit_dir, archive_root=storage.archive_root)
        if unit is None or unit.kind is not UnitKind.CHAT:
            continue
        if MESSAGE_IDS in unit.raw:
            # Known by its account, never by its opening messages.
            continue
        name = unit.conversation
        seg = unit.raw.get("segment")
        if not name or not isinstance(seg, int):
            continue
        counts[name] = counts.get(name, 0) + 1
        groups.setdefault(name, {})
        if seg in groups[name]:
            groups[name][seg] = None  # type: ignore[assignment]
        else:
            groups[name][seg] = unit_dir
    return groups, counts


def _detect_collisions(dirs: dict[int, Path]) -> bool:
    """True if any segment index has more than one unit (sentinel None)."""
    return any(v is None for v in dirs.values())


#: What the backfill prints for each reason it skips a name.
_SKIPPED = {
    settling.COLLISION: "segment collision (two units claim the same index)",
    settling.UNREADABLE: "cannot reconstruct opening messages",
    settling.DISAGREEMENT: "stored fingerprint disagrees with reconstruction",
}


def backfill_verdict(storage: ArchiveStorage, dirs: dict[int, Path]) -> tuple[str, str]:
    """What ``--backfill-fingerprints`` does with one name: ``(fingerprint, "")`` or ``("", why)``.

    ``dirs`` maps segment to unit, None where two units claim it
    (``_group_chat_units``). ``why`` is a ``settling`` reason. One check, so
    that a re-import recommends the backfill exactly where it would act.
    """
    if _detect_collisions(dirs):
        return "", settling.COLLISION
    opening = opening_messages_from_units(dirs)
    if opening is None:
        return "", settling.UNREADABLE
    fp = conversation_fingerprint(opening, storage.zone)
    for unit_dir in dirs.values():
        metadata = (
            ArchiveStorage.load_unit_metadata(
                unit_dir, archive_root=storage.archive_root
            )
            or {}
        )
        if str(metadata.get("conversation_fingerprint") or "") not in ("", fp):
            return "", settling.DISAGREEMENT
    return fp, ""


def segment_dirs(bursts: list[StoredBurst]) -> dict[int, Path]:
    """The bursts under one name as the backfill groups them: segment to unit, None when shared."""
    dirs: dict[int, Path] = {}
    for burst in bursts:
        if burst.segment is not None:
            dirs[burst.segment] = None if burst.segment in dirs else burst.unit_dir  # type: ignore[assignment]
    return dirs


def note_remedies(
    storage: ArchiveStorage, settlement: settling.Settlement, bursts: list[StoredBurst]
) -> None:
    """Judge, by the backfill's own check, whether it would make the unproven bursts this export's."""
    stamped, why = backfill_verdict(storage, segment_dirs(bursts))
    if stamped and stamped != settlement.fingerprint:
        why = settling.ANOTHER
    settling.note_remedies(settlement, storage, bursts, why)


def run_fingerprint_backfill(settings, *, dry_run: bool = False) -> BackfillReport:
    """Stamp ``conversation_fingerprint`` from stored chat bodies.

    Reads the archive, reconstructs fingerprints from what ``render_segment``
    wrote, and fills the field in ``unit_metadata.json`` for units that lack it.
    Writes metadata only — no body rewrite, no model calls, no export needed.
    """
    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    state = load_chat_state(storage)
    report = BackfillReport()

    groups, unit_counts = _group_chat_units(storage)
    if not groups:
        print("No chat units found in the archive.")
        return report

    for conversation_name, dirs in sorted(groups.items()):
        fp, why = backfill_verdict(storage, dirs)
        if why:
            if why == settling.COLLISION:
                report.refused_collision += unit_counts.get(conversation_name, 0)
            elif why == settling.UNREADABLE:
                report.refused_unreadable += len(dirs)
            else:
                report.refused_disagreement += len(dirs)
            print(f"  SKIP '{conversation_name}': {_SKIPPED[why]}")
            continue

        units_to_stamp: list[Path] = []
        for unit_dir in dirs.values():
            metadata = (
                ArchiveStorage.load_unit_metadata(
                    unit_dir, archive_root=storage.archive_root
                )
                or {}
            )
            existing_fp = str(metadata.get("conversation_fingerprint") or "")
            if existing_fp == fp:
                report.already_had += 1
            else:
                units_to_stamp.append(unit_dir)

        if not units_to_stamp:
            continue

        if dry_run:
            report.stamped += len(units_to_stamp)
            continue

        for unit_dir in units_to_stamp:
            metadata = (
                ArchiveStorage.load_unit_metadata(
                    unit_dir, archive_root=storage.archive_root
                )
                or {}
            )
            metadata["conversation_fingerprint"] = fp
            atomic_write_text(
                unit_dir / UNIT_METADATA_FILENAME, json.dumps(metadata, indent=2)
            )
            report.stamped += 1

        fill_backfilled(storage, state, conversation_name, fp)

    action = "Would stamp" if dry_run else "Stamped"
    print(
        f"\n{action} {report.stamped}, already had {report.already_had}, "
        f"refused {report.refused_collision} (collision), "
        f"{report.refused_unreadable} (unreadable), "
        f"{report.refused_disagreement} (disagreement)."
    )
    return report


def refuse_media_lines_backfill(
    *,
    refresh: bool,
    reparse: bool,
    process: bool,
    source: str | None,
    fingerprints: bool,
) -> str:
    """Why ``--backfill-media-lines`` cannot run beside these flags, or "" when it can.

    One check for ``cli`` and ``main``: it reads the archive, not an export,
    as ``--backfill-fingerprints`` does, and is run on its own.
    """
    if refresh or reparse:
        return "--backfill-media-lines cannot be combined with --refresh or --reparse."
    if process:
        return "--process and --backfill-media-lines cannot be combined."
    if source:
        return "--backfill-media-lines reads the archive, not an export; omit --from."
    if fingerprints:
        return (
            "--backfill-media-lines and --backfill-fingerprints are run one at a time."
        )
    return ""
