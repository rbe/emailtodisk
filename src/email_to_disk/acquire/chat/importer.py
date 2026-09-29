"""`import-chat`: a conversation export becomes analysis units.

The third acquisition stage, beside `export` (IMAP) and `import` (a directory),
and the one that finally makes [feature 9](../../../../docs/features/09-source-abstraction.md)'s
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
([feature 33](../../../../docs/features/33-chat-replies-and-repeated-messages.md)).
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
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import json
from pathlib import Path
import re
import shutil

from email_to_disk.acquire.chat import telegram, whatsapp
from email_to_disk.acquire.chat.messages import ChatMessage, ChatConversation
from email_to_disk.acquire.chat.segmentation import Segment, adaptive_threshold, segment
from email_to_disk.archive.identity import digest_text, identity_for_documents
from email_to_disk.archive import timestamps
from email_to_disk.analysis.context_block import CONTEXT_BEGIN, CONTEXT_END
from email_to_disk.archive.storage import (
    BODY_FILENAME,
    UNIT_METADATA_FILENAME,
    ArchiveStorage,
    UnitKind,
)

#: Where frozen per-conversation thresholds live, at the archive root.
CHAT_STATE_FILENAME = "chat_state.json"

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


@dataclass
class ImportReport:
    conversation: str = ""
    segments: int = 0
    imported: int = 0
    already_present: int = 0
    threshold: timedelta = timedelta()
    threshold_was_frozen: bool = False
    media_copied: int = 0
    media_missing: list[str] = field(default_factory=list)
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
    #: Archive-relative paths of units this run wrote or whose body it refreshed.
    created: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Recognising an export
# ---------------------------------------------------------------------------


def read_conversation(source: Path, *, date_order: str | None = None) -> ChatConversation | None:
    """Parse whatever kind of export ``source`` is, or None if it is neither.

    Recognised by structure rather than by being told: a Telegram export is a
    directory of ``messages*.html``, a WhatsApp export is a ``_chat.txt`` (or a
    directory holding one, which is what unzipping the export gives you).

    ``date_order`` is the operator's statement of a WhatsApp file's day/month
    order, for a file that never states it; Telegram writes full dates and
    ignores it. Raises ``whatsapp.DateOrderError`` when a WhatsApp file cannot
    be read in one order.
    """
    source = Path(source)
    if source.is_file() and source.suffix.lower() == ".txt":
        return whatsapp.parse_chat(
            source.read_text(encoding="utf-8", errors="ignore"),
            name=source.parent.name,
            date_order=date_order,
        )
    if not source.is_dir():
        return None
    if any(source.glob("messages*.html")):
        return telegram.parse_export(source)
    chats = sorted(source.glob("*_chat.txt")) or sorted(source.glob("*.txt"))
    if chats:
        return whatsapp.parse_chat(
            chats[0].read_text(encoding="utf-8", errors="ignore"),
            name=source.name,
            date_order=date_order,
        )
    return None


# ---------------------------------------------------------------------------
# Which conversation is this?
# ---------------------------------------------------------------------------


def conversation_fingerprint(messages: list[ChatMessage]) -> str:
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
    """
    triples = [
        f"{m.sent_at.strftime('%Y-%m-%dT%H:%M')}\n{m.sender}\n{m.text}"
        for m in list(messages)[:FINGERPRINT_MESSAGES]
    ]
    return digest_text("\n".join(triples))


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


def messages_from_body(text: str) -> list[ChatMessage]:
    """Parse ``message_body.txt`` back into the fields the fingerprint reads.

    Recovers ``(sent_at, sender, text)`` only — enough to recompute
    ``conversation_fingerprint``. Skips segment headers (lines starting with
    ``#``) and the context block between ``CONTEXT_BEGIN`` and ``CONTEXT_END``.
    Reply and forward markers are stripped, so a forward reconstructs as its
    forwarder, which is the sender the parser records; ``"(system)"`` maps back
    to ``""``. Multi-line text (including blank continuation lines) is joined
    with newlines.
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
        if m:
            stamp_str, who, body = m.group(1), m.group(2), m.group(3)
            sent_at = datetime.strptime(stamp_str, "%Y-%m-%d %H:%M")
            sender = "" if who == "(system)" else who
            messages.append(ChatMessage(sent_at=sent_at, sender=sender, text=body))
        elif messages:
            prev = messages[-1]
            new_text = f"{prev.text}\n{line}" if prev.text else line
            messages[-1] = ChatMessage(
                sent_at=prev.sent_at, sender=prev.sender, text=new_text
            )
    return messages


def opening_messages_from_units(dirs: dict[int, Path]) -> list[ChatMessage] | None:
    """Reconstruct the opening messages from stored unit bodies on disk.

    ``dirs`` maps segment index → unit directory. Walks consecutive indices
    starting at 1; returns ``None`` (fail closed) if segment 1 is missing, a
    later segment exists across a gap, or a body is unreadable. A conversation
    that simply ends before eight messages is fingerprinted over what it has.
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
        except OSError:
            return None
        if not body_text.strip():
            return None
        collected.extend(messages_from_body(body_text))
        index += 1
    return collected if collected else None


# ---------------------------------------------------------------------------
# The frozen threshold
# ---------------------------------------------------------------------------


def _state_path(storage: ArchiveStorage) -> Path:
    return storage.base_path / CHAT_STATE_FILENAME


def load_chat_state(storage: ArchiveStorage) -> dict:
    try:
        payload = json.loads(_state_path(storage).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def frozen_threshold(state: dict, conversation: str) -> timedelta | None:
    entry = state.get(conversation)
    if not isinstance(entry, dict):
        return None
    seconds = entry.get("threshold_seconds")
    return timedelta(seconds=float(seconds)) if isinstance(seconds, (int, float)) else None


def stored_fingerprint(state: dict, conversation: str) -> str:
    entry = state.get(conversation)
    if not isinstance(entry, dict):
        return ""
    return str(entry.get("conversation_fingerprint") or "")


def freeze_threshold(
    storage: ArchiveStorage,
    state: dict,
    conversation: str,
    threshold: timedelta,
    messages: int,
    *,
    fingerprint: str = "",
) -> None:
    state[conversation] = {
        "threshold_seconds": threshold.total_seconds(),
        # Which conversation this name stood for. The threshold is keyed on a
        # folder basename, so without this a second export unzipped under the
        # same name would inherit a threshold derived from someone else's gaps.
        "conversation_fingerprint": fingerprint,
        # Kept for a reader wondering why a conversation segments the way it
        # does. Nothing reads them back: the threshold is the decision, and
        # re-deriving it from these would be the recomputation this avoids.
        "frozen_at": timestamps.now(),
        "messages_at_freeze": messages,
    }
    _write_state(storage, state)


def remember_fingerprint(
    storage: ArchiveStorage, state: dict, conversation: str, fingerprint: str
) -> None:
    """Fill in the fingerprint beside a threshold frozen before it existed.

    Only ever fills a gap. Replacing a stored fingerprint with the incoming one
    would let a colliding export authorise itself on the next run, which is the
    whole thing the guard is for.
    """
    entry = state.get(conversation)
    if not isinstance(entry, dict) or entry.get("conversation_fingerprint"):
        return
    entry["conversation_fingerprint"] = fingerprint
    _write_state(storage, state)


def _write_state(storage: ArchiveStorage, state: dict) -> None:
    storage.base_path.mkdir(parents=True, exist_ok=True)
    _state_path(storage).write_text(json.dumps(state, indent=2), encoding="utf-8")


# ---------------------------------------------------------------------------
# Materialising one segment
# ---------------------------------------------------------------------------


def _line(message: ChatMessage, by_id: dict[str, ChatMessage] | None = None) -> str:
    """One rendered message. A stated reply or forward says so, in the line itself.

    The markers go in the *prefix* rather than around the text, so a quote
    taken from the message is still a literal substring of this line and
    `verify_analysis` keeps working unchanged. "Ich auch nicht" is unreadable
    without knowing which line it answers, and that is the whole point of
    capturing the edge.

    A forward reads ``Bob (forwarded from Carol): ...``: Bob is the speaker
    (``speaker_of_quote`` returns him), because he is who said it in this
    chat, and the reader still sees whose words they were.
    """
    who = message.sender or "(system)"
    if message.forwarded_from:
        who = f"{who} (forwarded from {message.forwarded_from})"
    marker = ""
    if message.reply_to:
        target = (by_id or {}).get(message.reply_to)
        if target is not None:
            answered = target.sender or "(system)"
            marker = f" (reply to {target.sent_at:%Y-%m-%d %H:%M} {answered})"
        else:
            # The export names a message it did not include. Kept and marked,
            # never dropped: the same treatment `threads.py` gives a dangling
            # In-Reply-To, and for the same reason - the gap is data.
            marker = " (reply to a message not in this export)"
    return f"[{message.sent_at:%Y-%m-%d %H:%M}] {who}{marker}: {message.text}".rstrip()


#: Inverse of ``_line``: the prefix that starts a rendered message. Both
#: markers are lazy, so the text is everything after the first ``): `` that
#: closes them - text of its own holding "(siehe oben): " stays text. A
#: message with no text (a voice note) renders as ``[time] Name:``.
_CHAT_LINE = re.compile(
    r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2})\] "
    r"(?P<who>.+?)"
    r"(?: \(forwarded from .+?\))?"
    r"(?: \(reply to .+?\))?"
    r":(?: (?P<text>.*))?$"
)


def _rendered_messages(body: str) -> list[tuple[str, str]]:
    """``(speaker, text)`` for every message rendered in ``body``.

    A line without a ``[time] Name:`` prefix belongs to the message above it:
    that is how ``_line`` wrote a multi-line message. Segment headers come
    before any message and belong to none, and the context markers end the
    message before them rather than continuing it.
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
    return [(who, "\n".join(lines)) for who, lines in messages]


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
        who for who, text in _rendered_messages(body) if needle in _normalise_space(text)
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
    total: int,
    by_id: dict[str, ChatMessage] | None = None,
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
    """
    head = [
        f"# {conversation}",
        f"# Segment {index} of {total}: {part.started_at:%Y-%m-%d %H:%M}"
        f" to {part.ended_at:%Y-%m-%d %H:%M}",
        "",
    ]
    if part.context:
        head += [
            CONTEXT_BEGIN,
            *(_line(m, by_id) for m in part.context),
            CONTEXT_END,
        ]
    return "\n".join([*head, *(_line(m, by_id) for m in part.messages), ""])


def segment_identity(conversation: str, body: str) -> str:
    return identity_for_documents({conversation: digest_text(body)})


def _copy_media(part: Segment, source_root: Path, unit_dir: Path, report: ImportReport) -> list[str]:
    """Bring in the files this segment refers to, if the export included them."""
    copied: list[str] = []
    for message in part.messages:
        for name in message.attachments:
            candidate = source_root / name
            if not candidate.is_file():
                report.media_missing.append(name)
                continue
            destination = unit_dir / Path(name).name
            if not destination.exists():
                shutil.copy2(candidate, destination)
                report.media_copied += 1
            copied.append(destination.name)
    return copied


def _metadata_needs_update(
    unit_dir: Path, unit_id: str, parents: list[str], edges: list[dict[str, str]],
    *, fingerprint: str = "",
) -> bool:
    """Would rewriting this unit's metadata actually say anything new?

    Asked so that a refresh over an unchanged conversation touches nothing and
    reports honestly, rather than rewriting 962 identical files and calling it
    work.
    """
    stored = ArchiveStorage.load_unit_metadata(unit_dir) or {}
    if fingerprint and str(stored.get("conversation_fingerprint") or "") != fingerprint:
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
) -> None:
    """Write `unit_metadata.json`, keeping the document list when not restating it.

    ``documents=None`` means "this is a metadata-only refresh": the body was not
    rewritten and no media were copied, so the stored list is the truth and
    regenerating it from a segment that copied nothing would drop every
    attachment the first import brought in.
    """
    stored = ArchiveStorage.load_unit_metadata(unit_dir) or {}
    if documents is None:
        documents = [str(d) for d in (stored.get("documents") or [BODY_FILENAME])]
    metadata = {
        "kind": UnitKind.CHAT.value,
        "conversation": conversation.name,
        # What `--refresh` checks before it overwrites this body in place: the
        # name above is a folder basename and two conversations can share one.
        "conversation_fingerprint": conversation_fingerprint(conversation.messages),
        "segment": index,
        "segments_total": total,
        "title": f"{conversation.name} {index}/{total}",
        "subject": f"{conversation.name} {part.started_at:%Y-%m-%d}",
        # The export states when each line was sent, so this is a real
        # timestamp - unlike an imported file's mtime, which is not.
        "date": timestamps.stamp(part.started_at),
        "date_synthesised": False,
        "ended_at": timestamps.stamp(part.ended_at),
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
    (unit_dir / UNIT_METADATA_FILENAME).write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )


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
    existing: dict[tuple[str, int], Path] | None = None,
) -> tuple[str, Path | None]:
    body = render_segment(conversation.name, part, index, total, by_id)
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

    # --refresh: this burst already has a folder, and only its rendering
    # changed. Rewriting in place keeps the analysis, the media and the
    # folder name, and moves the body's mtime - which is exactly the signal
    # `summarize --redo-changed-sources` exists to read.
    reused = (existing or {}).get((conversation.name, index))

    if identity in known:
        # The body is unchanged, so there is nothing to re-analyse - but the
        # *metadata* may still be missing a field this import can derive, and
        # `unit_metadata.json` is not a source `--redo-changed-sources` looks
        # at. So under --refresh it is brought up to date for free.
        #
        # This is [bug 57](../../../../docs/bugs/index-and-chat.md): without it a burst is
        # only given its `message_id` when its rendering happens to change, so
        # the *target* of a cross-segment reply - which usually contains no
        # reply itself, and therefore does not change - never gets one, and
        # every edge pointing at it dangles.
        if reused is None or not _metadata_needs_update(
            reused, unit_id, parents, edges,
            fingerprint=conversation_fingerprint(conversation.messages),
        ):
            return "already_present", reused
        _write_metadata(reused, conversation, part, index, total, source_root, identity,
                        unit_id, parents, edges, documents=None)
        return "metadata_refreshed", reused

    status = "imported"
    if reused is not None:
        unit_dir = reused
        status = "refreshed"
    else:
        unit_dir = storage.create_unit_dir(
            part.started_at, f"{conversation.name} {index:04d}", f"c{identity[7:15]}"
        )
    (unit_dir / BODY_FILENAME).write_text(body, encoding="utf-8")
    media = _copy_media(part, source_root, unit_dir, report)

    _write_metadata(
        unit_dir, conversation, part, index, total, source_root, identity,
        unit_id, parents, edges, documents=[BODY_FILENAME, *media],
    )
    known[identity] = storage.relative_dir(unit_dir)
    return status, unit_dir


# ---------------------------------------------------------------------------
# The driver
# ---------------------------------------------------------------------------


def existing_identities(storage: ArchiveStorage) -> dict[str, str]:
    found: dict[str, str] = {}
    for unit_dir in storage.list_unit_dirs():
        metadata = ArchiveStorage.load_unit_metadata(unit_dir) or {}
        identity = str(metadata.get("message_identity", "") or "")
        if identity:
            found.setdefault(identity, storage.relative_dir(unit_dir))
    return found


def existing_segment_dirs(storage: ArchiveStorage, conversation: str) -> dict[tuple[str, int], Path]:
    """Where each already-imported burst of one conversation lives.

    Keyed on ``(conversation, segment)`` rather than on the content digest,
    because the digest is precisely what changes when the rendering does -
    which is the case ``--refresh`` exists for.
    """
    found: dict[tuple[str, int], Path] = {}
    for unit_dir in storage.list_unit_dirs():
        metadata = ArchiveStorage.load_unit_metadata(unit_dir) or {}
        if metadata.get("kind") != UnitKind.CHAT.value:
            continue
        name = str(metadata.get("conversation") or "")
        segment_index = metadata.get("segment")
        if name == conversation and isinstance(segment_index, int):
            found.setdefault((name, segment_index), unit_dir)
    return found


def fingerprints_of_existing_units(existing: dict[tuple[str, int], Path]) -> set[str]:
    """Every fingerprint the units about to be overwritten carry, "" included.

    A set rather than the first hit, and an empty string is a member rather
    than a skipped entry: a unit that states no fingerprint is a unit whose
    conversation cannot be established, and the caller has to see that instead
    of borrowing its neighbour's answer.
    """
    found: set[str] = set()
    for unit_dir in existing.values():
        metadata = ArchiveStorage.load_unit_metadata(unit_dir) or {}
        found.add(str(metadata.get("conversation_fingerprint") or ""))
    return found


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


def run_chat_import(
    settings,
    source: str | Path,
    *,
    dry_run: bool = False,
    overlap: int = DEFAULT_OVERLAP,
    refresh: bool = False,
    date_order: str | None = None,
) -> ImportReport:
    """`corpus import-chat --from DIR`. Writes only inside the archive."""
    source_root = Path(source).expanduser()
    report = ImportReport()
    try:
        conversation = read_conversation(source_root, date_order=date_order)
    except whatsapp.DateOrderError as refused:
        # Refused whole, before anything is written, and the same way on a
        # plain import, a --refresh and a dry run - all three read the file
        # through here. Importing the lines that do parse would misdate or
        # drop the rest without a word.
        report.date_order_refused = True
        print(f"Refusing {source_root}: {refused}")
        print("  Nothing was written.")
        return report
    if conversation is None:
        print(
            f"Nothing to import: {source_root} is neither a WhatsApp _chat.txt nor a "
            f"Telegram export directory."
        )
        return report
    if not conversation.messages:
        print(f"Nothing to import: {source_root} holds no readable messages.")
        return report

    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    state = load_chat_state(storage)
    threshold = frozen_threshold(state, conversation.name)
    report.threshold_was_frozen = threshold is not None
    if threshold is None:
        threshold = adaptive_threshold(conversation.messages)

    parts = segment(conversation.messages, threshold, overlap_messages=overlap)
    report.conversation = conversation.name
    report.segments = len(parts)
    report.threshold = threshold
    report.format_states_replies = conversation.states_replies

    hours = threshold.total_seconds() / 3600
    origin = "frozen on an earlier import" if report.threshold_was_frozen else "derived from this conversation"
    print(
        f"'{conversation.name}': {len(conversation.messages)} message(s), "
        f"{len(parts)} segment(s) at a {hours:.1f}h silence threshold ({origin})."
    )

    if dry_run:
        for index, part in enumerate(parts, 1):
            print(
                f"  would import segment {index:>4}  {part.started_at:%Y-%m-%d %H:%M}"
                f" .. {part.ended_at:%Y-%m-%d %H:%M}  {len(part.messages):>4} message(s)"
            )
        print(f"\nDry run: {len(parts)} unit(s) would be created. Nothing was written.")
        return report

    known = existing_identities(storage)
    existing = existing_segment_dirs(storage, conversation.name) if refresh else {}

    # The guard runs before the first write rather than per segment: a refusal
    # halfway through would leave the archive holding two conversations spliced
    # together, which is worse than the state it was called to prevent.
    fingerprint = conversation_fingerprint(conversation.messages)
    if existing:
        on_disk = fingerprints_of_existing_units(existing)
        in_state = stored_fingerprint(state, conversation.name)
        # Classic: the stored fingerprint matches the incoming export
        agreed = on_disk == {fingerprint} and in_state in ("", fingerprint)
        reconstructed_fp = ""
        # Pre-fingerprint: units have no stored fingerprint (or a mix of empty
        # and matching), but reconstruction from their bodies produces the same
        # digest as the incoming export.
        if not agreed and in_state in ("", fingerprint):
            non_empty = {f for f in on_disk if f}
            if not non_empty or non_empty == {fingerprint}:
                seg_dirs = {
                    seg: d for (name, seg), d in existing.items() if name == conversation.name
                }
                reconstructed = opening_messages_from_units(seg_dirs)
                if reconstructed is not None:
                    reconstructed_fp = conversation_fingerprint(reconstructed)
                    agreed = reconstructed_fp == fingerprint
        if not agreed:
            report.refresh_refused = len(existing)
            stored_shown = sorted(f for f in on_disk | {in_state} if f)
            if not stored_shown and reconstructed_fp:
                stored_shown = [reconstructed_fp]
            refuse_refresh(
                source_root,
                conversation.name,
                len(existing),
                stored_shown,
                fingerprint,
            )
            return report

    by_id = {m.message_id: m for m in conversation.messages if m.message_id}
    owners = owners_by_message_id(conversation.name, parts)
    root_for_media = source_root if source_root.is_dir() else source_root.parent
    for index, part in enumerate(parts, 1):
        status, unit_dir = import_segment(
            storage,
            conversation,
            part,
            index,
            len(parts),
            root_for_media,
            known,
            report,
            by_id=by_id,
            owners=owners,
            existing=existing,
        )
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
        else:
            report.already_present += 1

    if not report.threshold_was_frozen:
        freeze_threshold(
            storage,
            state,
            conversation.name,
            threshold,
            len(conversation.messages),
            fingerprint=fingerprint,
        )
    else:
        remember_fingerprint(storage, state, conversation.name, fingerprint)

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
    if report.media_missing:
        print(
            f"  {len(report.media_missing)} referenced file(s) were not in the export "
            f"and could not be copied."
        )
    print(
        "Next: 'convert' then 'summarize' (walks the archive), "
        "or pass --process on this import for only these new units."
    )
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


def _group_chat_units(storage: ArchiveStorage) -> tuple[dict[str, dict[int, Path]], dict[str, int]]:
    """Group chat units by conversation name, mapping segment → unit dir.

    When two units claim the same segment, the value is set to None as a
    collision sentinel. Returns (groups, unit_counts) where unit_counts tracks
    the total number of chat units per conversation name.
    """
    groups: dict[str, dict[int, Path]] = {}
    counts: dict[str, int] = {}
    for unit_dir in storage.list_unit_dirs():
        metadata = ArchiveStorage.load_unit_metadata(unit_dir) or {}
        if metadata.get("kind") != UnitKind.CHAT.value:
            continue
        name = str(metadata.get("conversation") or "")
        seg = metadata.get("segment")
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
        if _detect_collisions(dirs):
            report.refused_collision += unit_counts.get(conversation_name, 0)
            print(f"  SKIP '{conversation_name}': segment collision (two units claim the same index)")
            continue

        opening = opening_messages_from_units(dirs)
        if opening is None:
            report.refused_unreadable += len(dirs)
            print(f"  SKIP '{conversation_name}': cannot reconstruct opening messages")
            continue

        fp = conversation_fingerprint(opening)

        stored_fps = set()
        for unit_dir in dirs.values():
            metadata = ArchiveStorage.load_unit_metadata(unit_dir) or {}
            stored_fps.add(str(metadata.get("conversation_fingerprint") or ""))

        non_empty_stored = {f for f in stored_fps if f}
        if non_empty_stored and non_empty_stored != {fp}:
            report.refused_disagreement += len(dirs)
            print(
                f"  SKIP '{conversation_name}': stored fingerprint disagrees with reconstruction"
            )
            continue

        units_to_stamp: list[Path] = []
        for unit_dir in dirs.values():
            metadata = ArchiveStorage.load_unit_metadata(unit_dir) or {}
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
            metadata = ArchiveStorage.load_unit_metadata(unit_dir) or {}
            metadata["conversation_fingerprint"] = fp
            (unit_dir / UNIT_METADATA_FILENAME).write_text(
                json.dumps(metadata, indent=2), encoding="utf-8"
            )
            report.stamped += 1

        entry = state.get(conversation_name)
        if isinstance(entry, dict) and not entry.get("conversation_fingerprint"):
            entry["conversation_fingerprint"] = fp
            _write_state(storage, state)

    action = "Would stamp" if dry_run else "Stamped"
    print(
        f"\n{action} {report.stamped}, already had {report.already_had}, "
        f"refused {report.refused_collision} (collision), "
        f"{report.refused_unreadable} (unreadable), "
        f"{report.refused_disagreement} (disagreement)."
    )
    return report


def main(argv: list[str] | None = None) -> int:
    from email_to_disk.settings import build_overrides, resolve_or_exit

    parser = argparse.ArgumentParser(description="Import a chat export.")
    parser.add_argument("--from", dest="source")
    parser.add_argument(
        "--archive-dir",
        "--dir",
        dest="dir",
        help="The archive this pipeline owns: where units are written and analysed",
    )
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--overlap", type=int, default=DEFAULT_OVERLAP)
    parser.add_argument("--refresh", action="store_true")
    parser.add_argument("--date-order", choices=whatsapp.DATE_ORDERS, default=None)
    parser.add_argument(
        "--backfill-fingerprints",
        action="store_true",
        help=(
            "Stamp conversation_fingerprint from stored chat bodies so a later "
            "--refresh can prove sameness. Writes metadata only. No export, no "
            "body rewrite, no model."
        ),
    )
    args = parser.parse_args(argv)

    settings = resolve_or_exit(overrides=build_overrides(args))

    if args.backfill_fingerprints:
        if args.refresh:
            print("--backfill-fingerprints and --refresh cannot be combined.")
            return 1
        if args.source:
            print("--backfill-fingerprints reads the archive, not an export; omit --from.")
            return 1
        run_fingerprint_backfill(settings, dry_run=args.dry_run)
        return 0

    if not args.source:
        print("import-chat needs a source: corpus import-chat --from /path/to/export")
        return 1
    run_chat_import(
        settings,
        args.source,
        dry_run=args.dry_run,
        overlap=args.overlap,
        refresh=args.refresh,
        date_order=args.date_order,
    )
    return 0
