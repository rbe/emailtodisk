"""Imports an export that holds every chat of one account: Signal, or Messages of the Mac.

``importer`` imports one conversation that its folder names, and finds a stored
burst again by the minute it begins. An account export states more, so this
import needs less. It states an id for each message and each chat. A message
whose id a unit of the chat holds is imported already, whatever the export says
about it now, and only the rest is cut into bursts. So no stored unit is ever
rewritten: a message that somebody edited or deleted after the import, or that
disappeared, stays as it was, and a contact with a new name stays the same chat
(ADR-2027-01-01-wxp).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import timedelta, tzinfo
from pathlib import Path
import re

from email_to_disk.acquire.chat.account_export import MENTION
from email_to_disk.acquire.chat.account_match import matches
from email_to_disk.acquire.chat.importer import (
    BURST_SILENCE,
    CHAT_KEYS,
    MESSAGE_IDS,
    SPEAKER_KEYS,
    ImportReport,
    import_segment,
    owners_by_message_id,
    print_media_notes,
)
from email_to_disk.acquire.chat.messages import (
    ChatConversation,
    ChatMessage,
)
from email_to_disk.acquire.chat.segmentation import (
    Segment,
    adaptive_threshold,
    segment,
    widen_context,
)
from email_to_disk.archive import layout
from email_to_disk.archive.display import copy_fault, shown_path
from email_to_disk.archive.identity import digest_text
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.run_watch import STEP_ACQUIRE, RunWatch

#: How much of the digest of its speaker's name the id of a message carries.
ID_DIGITS = 12


class UnreadableUnit(Exception):
    """A unit of this messenger whose metadata cannot be read, so its messages are unknown."""


@dataclass
class _StoredChat:
    name: str
    #: Every key that the chat was ever known by.
    keys: set[str] = field(default_factory=set)
    units: int = 0
    #: The silence that the first import cut this chat at.
    threshold: timedelta | None = None
    #: message id -> the id of the unit that holds it, for the reply graph.
    owners: dict[str, str] = field(default_factory=dict)
    #: name of a person in this chat -> every key that the person was ever known by.
    speakers: dict[str, set[str]] = field(default_factory=dict)


@dataclass
class _Archive:
    """What the archive holds, read once for all chats of the export."""

    #: fingerprint -> chat, for the units of this messenger.
    chats: dict[str, _StoredChat] = field(default_factory=dict)
    #: The identity of every unit, as ``import_segment`` needs it.
    identities: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class _NewPart:
    """The bursts of one chat that the archive does not hold yet."""

    conversation: ChatConversation
    parts: list[Segment]
    owners: dict[str, str]
    #: Units of the chat in the archive, which the numbers go on from.
    stored_units: int
    stored_messages: int


def import_account(
    storage: ArchiveStorage,
    export_dir: Path,
    conversations: Iterable[ChatConversation],
    *,
    overlap: int,
    dry_run: bool,
    watch: RunWatch,
) -> ImportReport:
    """Import the new messages of every chat. Raises ``UnreadableUnit`` before the first write."""
    conversations = list(conversations)
    report = ImportReport(format_states_replies=True)
    platform = next((c.platform for c in conversations), "")
    archive = _read_archive(storage, platform)
    chats = [
        _new_part(conversation, archive, overlap)
        for conversation in _named(conversations, archive)
    ]
    total = sum(len(chat.parts) for chat in chats)
    for chat in chats:
        _announce(storage, chat)
        if dry_run:
            report.segments += len(chat.parts)
            report.already_present += chat.stored_units
            continue
        if not _import_chat(
            storage, export_dir, chat, archive, report, watch, total=total
        ):
            break
    _print_sums(storage, platform, chats, report, dry_run)
    return report


def _read_archive(storage: ArchiveStorage, platform: str) -> _Archive:
    archive = _Archive()
    tree = storage.base_path / platform
    for unit_dir in storage.list_unit_dirs():
        metadata = ArchiveStorage.load_unit_metadata(
            unit_dir, archive_root=storage.archive_root
        )
        if metadata is None:
            if unit_dir.is_relative_to(tree):
                raise UnreadableUnit(shown_path(unit_dir, storage.archive_root))
            continue
        identity = str(metadata.get("message_identity") or "")
        if identity:
            archive.identities.setdefault(identity, storage.relative_dir(unit_dir))
        if metadata.get("platform") == platform:
            _remember(archive, metadata)
    return archive


def _remember(archive: _Archive, metadata: dict) -> None:
    fingerprint = str(metadata.get("conversation_fingerprint") or "")
    chat = archive.chats.setdefault(
        fingerprint, _StoredChat(str(metadata.get("conversation") or ""))
    )
    chat.units += 1
    silence = metadata.get(BURST_SILENCE)
    if chat.threshold is None and isinstance(silence, int) and silence > 0:
        chat.threshold = timedelta(seconds=silence)
    for message_id in metadata.get(MESSAGE_IDS) or ():
        chat.owners[message_id] = str(metadata.get("message_id") or "")
    chat.keys.update(metadata.get(CHAT_KEYS) or ())
    for name, keys in (metadata.get(SPEAKER_KEYS) or {}).items():
        chat.speakers.setdefault(name, set()).update(keys)


def _named(
    conversations: list[ChatConversation], archive: _Archive
) -> list[ChatConversation]:
    """Each chat under the name the archive knows it by, or under one that no other chat has.

    Two names that give one folder count as one name: ``Anna (2)`` and ``Anna 2``
    would share ``Anna-2/``.
    """
    taken = {chat.name.casefold() for chat in archive.chats.values()}
    folders = {_folder(chat.name) for chat in archive.chats.values()}
    stored = _stored_chats(conversations, archive)
    named = []
    for number, conversation in enumerate(conversations):
        known = stored.get(str(number), "")
        if known:
            name = archive.chats[known].name
        else:
            name = free_name(conversation.name, taken)
            while _folder(name) in folders:
                taken.add(name.casefold())
                name = free_name(conversation.name, taken)
        taken.add(name.casefold())
        folders.add(_folder(name))
        named.append(
            replace(
                conversation,
                name=name,
                stated_fingerprint=known or _new_fingerprint(conversation, name),
            )
        )
    return named


def _new_fingerprint(conversation: ChatConversation, name: str) -> str:
    for key in conversation.account_keys:
        return digest_text(key)
    return digest_text(f"first:{conversation.messages[0].message_id}:{name}")


def _stored_chats(
    conversations: list[ChatConversation], archive: _Archive
) -> dict[str, str]:
    """number of a chat in the export -> fingerprint of the stored chat that it is."""
    chats = {str(number): chat for number, chat in enumerate(conversations)}
    sent = {number: set(map(_time_of, chat.messages)) for number, chat in chats.items()}
    held = {
        fingerprint: {_time(message_id) for message_id in chat.owners}
        for fingerprint, chat in archive.chats.items()
    }

    def shared(number: str, fingerprint: str) -> int:
        """A message that somebody sent to two chats at once is in both, so half must be there."""
        times = held[fingerprint]
        if not times:
            return 0
        first, last = min(times), max(times)
        then = {time for time in sent[number] if first <= time <= last}
        both = len(then & times)
        return both if 2 * both >= len(then) else 0

    return matches(
        {number: chat.account_keys for number, chat in chats.items()},
        {fingerprint: chat.keys for fingerprint, chat in archive.chats.items()},
        shared,
    )


def _time_of(message: ChatMessage) -> int:
    return int(message.message_id.split(" ", 1)[0])


def _time(stored_id: str) -> int:
    return int(stored_id.split("-", 1)[0])


def free_name(name: str, taken: set[str]) -> str:
    """``name``, or ``name (2)`` and on when it is taken. ``taken`` holds casefolded names."""
    candidate, number = name, 2
    while candidate.casefold() in taken:
        candidate, number = f"{name} ({number})", number + 1
    return candidate


def _speaker_names(
    conversation: ChatConversation, stored: _StoredChat
) -> dict[str, str]:
    """person of the export -> the name in this chat, the one that the archive has if any.

    The owner comes first, so that nobody can take their name by choosing it.
    """
    times: dict[str, set[int]] = {}
    for message in conversation.messages:
        times.setdefault(message.sender, set()).add(_time_of(message))
    held = {_time(message_id) for message_id in stored.owners}
    spoken = {message_id.split(".", 1)[0] for message_id in stored.owners}

    def shared(person: str, name: str) -> int:
        then = times.get(person, set()) & held
        both = sum(_stored_id(str(time), name) in spoken for time in then)
        return both if 2 * both >= len(then) else 0

    people = conversation.speakers
    names = matches({p: s.keys for p, s in people.items()}, stored.speakers, shared)
    taken = {name.casefold() for name in stored.speakers}
    for person, speaker in sorted(
        people.items(), key=lambda p: (not p[1].is_owner, p[1].keys or ("~",), p[0])
    ):
        if person in names:
            continue
        if not speaker.keys and not stored.speakers.get(speaker.name, {""}):
            # Nothing tells two such people apart, so they stay one speaker.
            names[person] = speaker.name
            continue
        names[person] = free_name(speaker.name, taken)
        taken.add(names[person].casefold())
    return names | {"": ""}


def _stored_id(time: str, name: str) -> str:
    """The id of a message in the archive: its send time, and a digest of its speaker's name."""
    return f"{time}-{digest_text(name)[:ID_DIGITS]}"


def _with_names(
    conversation: ChatConversation, names: dict[str, str]
) -> ChatConversation:
    """The chat with names where the export has its own number for a person."""

    def stored_id(stated: str) -> str:
        if not stated:
            return ""
        time, person, *number = stated.split(" ")
        return ".".join([_stored_id(time, names[person]), *number])

    def mention(found: re.Match[str]) -> str:
        return f"@{names[found[1]]}" if found[1] in names else found[0]

    return replace(
        conversation,
        messages=[
            replace(
                message,
                sender=names[message.sender],
                text=MENTION.sub(mention, message.text),
                message_id=stored_id(message.message_id),
                reply_to=stored_id(message.reply_to),
            )
            for message in conversation.messages
        ],
        speakers={names[p]: speaker for p, speaker in conversation.speakers.items()},
    )


def _folder(name: str) -> str:
    return layout.source_slug(name, "conversation").casefold()


def _new_part(
    conversation: ChatConversation, archive: _Archive, overlap: int
) -> _NewPart:
    stored = archive.chats.get(conversation.stated_fingerprint, _StoredChat(""))
    conversation = _with_names(conversation, _speaker_names(conversation, stored))
    messages = conversation.messages
    new = [m for m in messages if m.message_id not in stored.owners]
    threshold = stored.threshold or adaptive_threshold(messages)
    cut = segment(new, threshold, overlap_messages=0)
    parts = _with_contexts(cut, messages, overlap)
    return _NewPart(
        replace(conversation, threshold=threshold),
        parts,
        stored.owners | owners_by_message_id(conversation.name, parts),
        stored.units,
        len(messages) - len(new),
    )


def _with_contexts(
    cut: list[Segment], messages: list[ChatMessage], overlap: int
) -> list[Segment]:
    """Each burst after the messages that precede it, stored ones included, and those it answers."""
    place = {m.message_id: number for number, m in enumerate(messages)}
    parts = []
    for part in cut:
        start = place[part.messages[0].message_id]
        before = messages[max(0, start - overlap) : start]
        parts.append(Segment(messages=part.messages, context=tuple(before)))
    return widen_context(parts, {m.message_id: m for m in messages})


def _announce(storage: ArchiveStorage, chat: _NewPart) -> None:
    messages = sum(len(part.messages) for part in chat.parts)
    if not messages:
        print(f"'{chat.conversation.name}': nothing new.")
        return
    stored = (
        f" {chat.stored_messages} message(s) are in the archive already."
        if chat.stored_messages
        else ""
    )
    print(
        f"'{chat.conversation.name}': {messages} new message(s) in "
        f"{len(chat.parts)} burst(s).{stored}"
    )


def _import_chat(
    storage: ArchiveStorage,
    export_dir: Path,
    chat: _NewPart,
    archive: _Archive,
    report: ImportReport,
    watch: RunWatch,
    *,
    total: int,
) -> bool:
    """Write the new bursts of one chat. False when the import was stopped."""
    by_id = {m.message_id: m for m in chat.conversation.messages}
    zone: tzinfo | str = storage.zone
    for index, part in enumerate(chat.parts, chat.stored_units + 1):
        if watch.stopped():
            print("\n⏹  Stopped early. Import the export again to continue.")
            return False
        watch.report(STEP_ACQUIRE, report.segments, total)
        report.segments += 1
        try:
            status, unit_dir = import_segment(
                storage,
                chat.conversation,
                part,
                index,
                chat.stored_units + len(chat.parts),
                export_dir,
                archive.identities,
                report,
                by_id=by_id,
                owners=chat.owners,
                source_zone=zone,
            )
        except OSError as e:
            report.failed += 1
            print(
                f"  ❌ Could not import burst {index} of '{chat.conversation.name}': "
                f"{copy_fault(e)}"
            )
            continue
        if status == "imported" and unit_dir is not None:
            report.imported += 1
            report.created.append(storage.relative_dir(unit_dir))
        else:
            report.already_present += 1
    return True


def _print_sums(
    storage: ArchiveStorage,
    platform: str,
    chats: list[_NewPart],
    report: ImportReport,
    dry_run: bool,
) -> None:
    filed = shown_path(storage.base_path / platform, storage.archive_root)
    if dry_run:
        print(
            f"\nDry run: {report.segments} unit(s) would be created under {filed}/, "
            f"from {len(chats)} chat(s). Nothing was written."
        )
        return
    print(
        f"\nFinished. {len(chats)} chat(s) read, {report.imported} unit(s) imported "
        f"under {filed}/, {report.media_copied} file(s) copied."
    )
    if report.failed:
        print(
            f"  {report.failed} burst(s) failed and were not written. Import the "
            f"export again to try them again."
        )
    print_media_notes(report)
