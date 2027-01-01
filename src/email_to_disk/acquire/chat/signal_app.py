"""The folder that Signal writes with "Export chat history".

One folder holds every chat of the account::

    signal-export-2027-01-01/
      main.jsonl        one JSON value for each line
      files/ab/ab12....jpg   the media, each named by the SHA-256 of its content

The first line is ``{"version":"1","backupTimeMs":"..."}``. Each further line is
one frame: ``account``, ``recipient``, ``chat``, ``chatItem``, or a kind that
this import does not need. The names of the fields were taken from Signal's own
exporter, run with invented data (ADR-2027-01-01-wxp). Three things follow from how
it writes JSON: a 64-bit number is a string, bytes are Base64, and a field that
holds its default is absent.

A message has no id of its own there. A quote names the author and the send time
of the message that it answers, so the send time is the id, and the second of two
messages of one chat with the same time gets ``.2``.
"""

from __future__ import annotations

import base64
import binascii
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone, tzinfo
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re

from email_to_disk.acquire.attachments import cap_filename_bytes, extension_for
from email_to_disk.acquire.chat.messages import ChatConversation, ChatMessage
from email_to_disk.archive import layout
from email_to_disk.archive.identity import digest_text

MAIN_FILE = "main.jsonl"
MEDIA_DIRECTORY = "files"
#: The one version of the format that this module reads.
VERSION = "1"

#: The longest text that Signal moves out of a message and into a file is far below this.
MAX_LONG_TEXT_BYTES = 1_000_000

_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)

#: Signs that would let a name change the structure of a line of the body: line
#: breaks and control signs, and the marks that turn the writing direction.
_UNSEEN = re.compile(
    r"[\x00-\x1f\x7f-\x9f\u200e\u200f\u2028\u2029\u202a-\u202e\u2066-\u2069]+"
)
#: A marker that ``importer._line`` writes after a name.
_LINE_MARKER = re.compile(r"\((?=forwarded from |reply to )")

#: The kinds of a chat item that are something a person sent.
_ONE_LINE_KINDS = {
    "remoteDeletedMessage": "<deleted message>",
    "adminDeletedMessage": "<message deleted by an admin>",
    "viewOnceMessage": "<view-once media>",
    "giftBadge": "<donation badge>",
}


class SignalExportRefused(ValueError):
    """The folder is no Signal export that this version can read."""


@dataclass
class SignalExport:
    """Every chat of one export that holds a message, in the order of the file."""

    conversations: list[ChatConversation] = field(default_factory=list)
    #: Line numbers of ``main.jsonl`` that could not be read.
    unreadable: list[int] = field(default_factory=list)
    #: Notices of the app that are no message: a changed name, a timer, a group change.
    notices: int = 0


@dataclass(frozen=True)
class _Recipient:
    kind: str
    name: str
    #: What tells this contact or group from every other, the strongest first.
    keys: tuple[str, ...]


@dataclass
class _Item:
    """One message before the names of its chat are settled."""

    sent_at: datetime
    #: Every send time it had: an edit gives a message a new one.
    times: tuple[int, ...]
    author: str
    text: str
    attachments: tuple[str, ...] = ()
    attachment_names: tuple[str, ...] = ()
    #: ``(send time, author)`` of the message that it answers.
    quote: tuple[int, str] | None = None


def main_file(source: Path) -> Path | None:
    """The ``main.jsonl`` of a Signal export at ``source``, or None when it is another source."""
    source = Path(source)
    if source.is_dir():
        source = source / MAIN_FILE
    return source if source.name == MAIN_FILE and source.is_file() else None


def read_export(main: Path, zone: tzinfo) -> SignalExport:
    """Every chat in the export. Raises ``SignalExportRefused`` for another format or version.

    The export states each time as an instant. ``zone`` is the clock of the archive,
    for the names of the files that have none.
    """
    reader = _Reader(_MediaFiles(main.parent), zone)
    with open(main, "rb") as lines:
        _refuse_other_version(lines.readline())
        for number, line in enumerate(lines, 2):
            if line.strip():
                reader.read_line(number, line)
    return reader.export()


def _refuse_other_version(line: bytes) -> None:
    header = _json_object(line)
    if header is None or "version" not in header:
        raise SignalExportRefused(
            f"the first line of {MAIN_FILE} does not say which version of Signal's format it is."
        )
    version = str(header["version"])
    if version != VERSION:
        raise SignalExportRefused(
            f"{MAIN_FILE} has version {version[:20]!r} of Signal's format, and this "
            f"program reads only version {VERSION}."
        )


def _json_object(line: bytes) -> dict | None:
    try:
        value = json.loads(line)
    except (ValueError, RecursionError):
        return None
    return value if isinstance(value, dict) else None


class _Reader:
    """Collects the frames of one export, line by line."""

    def __init__(self, media: _MediaFiles, zone: tzinfo) -> None:
        self._media = media
        self._zone = zone
        self._owner = ""
        self._recipients: dict[str, _Recipient] = {}
        #: chat id -> recipient id
        self._chats: dict[str, str] = {}
        self._items: dict[str, list[_Item]] = {}
        self._result = SignalExport()

    def read_line(self, number: int, line: bytes) -> None:
        frame = _json_object(line)
        try:
            if frame is None:
                raise ValueError("no JSON object")
            self._read_frame(frame)
        except (ArithmeticError, AttributeError, KeyError, TypeError, ValueError):
            # One odd line costs that line. Its content is not repeated anywhere.
            self._result.unreadable.append(number)

    def _read_frame(self, frame: dict) -> None:
        if "account" in frame:
            self._owner = _full_name(
                frame["account"].get("givenName"), frame["account"].get("familyName")
            )
        elif "recipient" in frame:
            recipient = frame["recipient"]
            self._recipients[_id(recipient, "id")] = _recipient(recipient)
        elif "chat" in frame:
            self._chats[_id(frame["chat"], "id")] = _id(frame["chat"], "recipientId")
        elif "chatItem" in frame:
            self._read_item(frame["chatItem"])

    def _read_item(self, item: dict) -> None:
        chat = _id(item, "chatId")
        if chat not in self._chats:
            raise ValueError("a message of a chat that the export does not name")
        if "updateMessage" in item and not _is_call(item["updateMessage"]):
            self._result.notices += 1
            return
        self._items.setdefault(chat, []).append(_message(item, self._media, self._zone))

    def export(self) -> SignalExport:
        for chat, items in self._items.items():
            recipient = self._recipients.get(self._chats[chat])
            if recipient is None or recipient.kind in ("contact", "group", "self"):
                self._result.conversations.append(self._conversation(recipient, items))
            else:
                # The release notes of Signal, a story list, a call link.
                self._result.notices += len(items)
        return self._result

    def _conversation(
        self, recipient: _Recipient | None, items: list[_Item]
    ) -> ChatConversation:
        items.sort(key=lambda item: item.sent_at)
        name = "Note to Self" if recipient and recipient.kind == "self" else ""
        keys = recipient.keys if recipient else ()
        return ChatConversation(
            name=name or (recipient.name if recipient else "") or "Unknown contact",
            messages=_with_ids(items, self._speakers(items)),
            platform=layout.SIGNAL,
            # A chat with no account id, as one with a deleted contact, is known by its opening.
            account_keys=tuple(
                digest_text(key) for key in keys or (f"first:{items[0].times[0]}",)
            ),
        )

    def _speakers(self, items: list[_Item]) -> dict[str, str]:
        """author id -> the name in this chat. Two people with one name are told apart."""

        def order(author: str) -> tuple[str, str]:
            recipient = self._recipients.get(author)
            return (recipient.keys[0] if recipient and recipient.keys else "~", author)

        names: dict[str, str] = {"": ""}
        taken: set[str] = set()
        for author in sorted({item.author for item in items} - {""}, key=order):
            recipient = self._recipients.get(author)
            if recipient is not None and recipient.kind == "self":
                name = self._owner or "Me"
            else:
                name = (recipient.name if recipient else "") or "Unknown contact"
            names[author] = free_name(name, taken)
            taken.add(names[author].casefold())
        return names


def free_name(name: str, taken: set[str]) -> str:
    """``name``, or ``name (2)`` and on when it is taken. ``taken`` holds casefolded names."""
    candidate, number = name, 2
    while candidate.casefold() in taken:
        candidate, number = f"{name} ({number})", number + 1
    return candidate


def _with_ids(items: list[_Item], speakers: dict[str, str]) -> list[ChatMessage]:
    ids: list[str] = []
    used: set[str] = set()
    sent: dict[tuple[int, str], str] = {}
    for item in items:
        message_id, number = str(item.times[0]), 2
        while message_id in used:
            message_id, number = f"{item.times[0]}.{number}", number + 1
        used.add(message_id)
        ids.append(message_id)
        for time in item.times:
            sent.setdefault((time, item.author), message_id)
    return [
        ChatMessage(
            sent_at=item.sent_at,
            sender=speakers[item.author],
            text=item.text,
            attachments=item.attachments,
            attachment_names=item.attachment_names,
            message_id=message_id,
            reply_to=_answered(item, message_id, sent),
            second_stated=True,
        )
        for item, message_id in zip(items, ids)
    ]


def _answered(item: _Item, own: str, sent: dict[tuple[int, str], str]) -> str:
    """The id of the quoted message. One that the export does not hold keeps its send time."""
    if item.quote is None or not item.quote[0]:
        return ""
    target = sent.get(item.quote, str(item.quote[0]))
    return "" if target == own else target


# ---------------------------------------------------------------------------
# People and groups
# ---------------------------------------------------------------------------


def _id(value: dict, key: str) -> str:
    """An id of the export. The exporter leaves out a field that is 0."""
    return str(value.get(key, "0"))


def _recipient(value: dict) -> _Recipient:
    for kind in ("contact", "group", "self"):
        if kind in value:
            break
    else:
        return _Recipient("other", "", ())
    if kind == "self":
        return _Recipient(kind, "", ("self",))
    details = value[kind]
    if kind == "group":
        title = ((details.get("snapshot") or {}).get("title") or {}).get("title")
        key = details.get("masterKey")
        return _Recipient(
            kind, safe_name(title) or "Group", (f"group:{key}",) if key else ()
        )
    keys = tuple(
        f"{field}:{details[field]}"
        for field in ("aci", "pni", "e164")
        if details.get(field)
    )
    return _Recipient(kind, _contact_name(details), keys)


def _contact_name(contact: dict) -> str:
    """What the owner calls the contact, else what the contact calls itself."""
    nickname, shared = contact.get("nickname") or {}, contact.get("sharedName") or {}
    number = contact.get("e164")
    names = (
        _full_name(nickname.get("given"), nickname.get("family")),
        _full_name(contact.get("systemGivenName"), contact.get("systemFamilyName")),
        safe_name(contact.get("systemNickname")),
        _full_name(contact.get("profileGivenName"), contact.get("profileFamilyName")),
        _full_name(shared.get("given"), shared.get("family")),
        safe_name(contact.get("username")),
        f"+{number}" if number else "",
    )
    return next((name for name in names if name), "")


def _full_name(given: object, family: object) -> str:
    return safe_name(" ".join(str(part) for part in (given, family) if part))


def safe_name(name: object) -> str:
    """A name that cannot be read as the structure of a line.

    A profile name is a stranger's text. ``[time] NAME: text`` is how a body says
    who spoke, so a name with a colon could put words in another person's mouth.
    """
    text = _UNSEEN.sub(" ", str(name or "")).replace(":", " ")
    text = " ".join(_LINE_MARKER.sub("", text).split())
    return "system" if text.casefold() == "(system)" else text


# ---------------------------------------------------------------------------
# One message
# ---------------------------------------------------------------------------


def _is_call(update: dict) -> bool:
    return "individualCall" in update or "groupCall" in update


def _message(item: dict, media: _MediaFiles, zone: tzinfo) -> _Item:
    times = sorted(
        {int(item["dateSent"])}
        | {int(old["dateSent"]) for old in item.get("revisions") or ()}
    )
    sent_at = (_EPOCH + timedelta(milliseconds=times[0])).astimezone(zone)
    author = _id(item, "authorId")
    attachments: list[tuple[str, str]] = []
    quote = None
    if "standardMessage" in item:
        message = item["standardMessage"]
        text = _standard_text(message, sent_at, media, attachments)
        quote = _quote(message)
    elif "updateMessage" in item:
        text, author = _call(item["updateMessage"], author)
    else:
        text = _other_text(item)
    return _Item(
        sent_at=sent_at,
        times=tuple(times),
        author=author,
        text=text,
        attachments=tuple(path for path, _name in attachments),
        attachment_names=tuple(name for _path, name in attachments),
        quote=quote,
    )


def _quote(message: dict) -> tuple[int, str] | None:
    quote = message.get("quote")
    if quote is None:
        return None
    return int(quote.get("targetSentTimestamp", 0)), _id(quote, "authorId")


def _standard_text(
    message: dict,
    sent_at: datetime,
    media: _MediaFiles,
    attachments: list[tuple[str, str]],
) -> str:
    """A line for each file, then the text. Adds each file of the export to ``attachments``."""
    lines = []
    for attachment in message.get("attachments") or ():
        pointer = attachment.get("pointer") or {}
        kind = _media_kind(
            attachment.get("flag"), str(pointer.get("contentType") or "")
        )
        path = media.path_of(pointer)
        stated = safe_file_name(pointer.get("fileName"))
        if path:
            name = stated or _file_name(kind, sent_at, path, pointer)
            attachments.append((path, name))
        lines.append(_placeholder(kind, stated, bool(path)))
    body = str((message.get("text") or {}).get("body") or "")
    if message.get("longText"):
        body = _long_text(body, media.path_of(message["longText"]), media)
    if body:
        lines.append(body)
    return "\n".join(lines) or "<empty message>"


def _media_kind(flag: object, content_type: str) -> str:
    if flag == "VOICE_MESSAGE":
        return "voice message"
    if flag == "GIF":
        return "animation"
    kinds = {"image": "photo", "video": "video", "audio": "audio file"}
    return kinds.get(content_type.split("/", 1)[0].casefold(), "file")


def _placeholder(kind: str, stated: str, included: bool) -> str:
    """``<photo>``, or ``<file: Lease.pdf, not included in the export>``."""
    named = f": {stated}" if stated and kind in ("file", "audio file") else ""
    return f"<{kind}{named}{'' if included else ', not included in the export'}>"


def safe_file_name(name: object) -> str:
    """The name that the sender's file had, as one path component, or ""."""
    text = _UNSEEN.sub(" ", str(name or "")).replace("\\", "/")
    return cap_filename_bytes(" ".join(PurePosixPath(text).name.split()).lstrip("."))


def _file_name(kind: str, sent_at: datetime, path: str, pointer: Mapping) -> str:
    """A name that says what the file is, because the export names it by its digest."""
    suffix = PurePosixPath(path).suffix or extension_for(
        str(pointer.get("contentType") or "")
    )
    return f"signal-{kind.replace(' ', '-')}-{sent_at:%Y%m%d-%H%M%S}{suffix}"


def _long_text(body: str, path: str, media: _MediaFiles) -> str:
    """The whole text of a message that Signal cut and moved into a file."""
    whole = media.text_of(path) if path else ""
    if whole.startswith(body):
        return whole
    return f"{body}\n<the rest of the text is not included in the export>"


def _call(update: dict, author: str) -> tuple[str, str]:
    """``(text, who called)``."""
    if "individualCall" in update:
        call = update["individualCall"]
        kind = "video call" if call.get("type") == "VIDEO_CALL" else "voice call"
        state = str(call.get("state") or "")
        if state.startswith("MISSED"):
            return f"<missed {kind}>", author
        return f"<{'unanswered ' if state == 'NOT_ACCEPTED' else ''}{kind}>", author
    caller = update["groupCall"].get("startedCallRecipientId")
    return "<group call>", str(caller) if caller else ""


def _other_text(item: dict) -> str:
    for kind, text in _ONE_LINE_KINDS.items():
        if kind in item:
            return text
    if "stickerMessage" in item:
        emoji = (item["stickerMessage"].get("sticker") or {}).get("emoji")
        return f"<sticker {emoji}>" if emoji else "<sticker>"
    if "contactMessage" in item:
        return _shared_contact(item["contactMessage"].get("contact") or {})
    if "paymentNotification" in item:
        note = item["paymentNotification"].get("note")
        return f"<payment>\n{note}" if note else "<payment>"
    if "directStoryReplyMessage" in item:
        reply = item["directStoryReplyMessage"]
        words = (reply.get("textReply") or {}).get("text") or {}
        said = words.get("body") or reply.get("emoji") or ""
        return f"<reply to a story>\n{said}" if said else "<reply to a story>"
    if "poll" in item:
        poll = item["poll"]
        options = [f"- {o.get('option', '')}" for o in poll.get("options") or ()]
        return "\n".join(["<poll>", str(poll.get("question") or ""), *options])
    return "<message of a kind that this program does not know>"


def _shared_contact(contact: dict) -> str:
    name = contact.get("name") or {}
    parts = [
        _full_name(name.get("givenName"), name.get("familyName"))
        or safe_name(contact.get("organization")),
        *(str(number.get("value") or "") for number in contact.get("number") or ()),
        *(str(email.get("value") or "") for email in contact.get("email") or ()),
    ]
    said = ", ".join(part for part in parts if part)
    return f"<contact: {said}>" if said else "<contact>"


# ---------------------------------------------------------------------------
# Media
# ---------------------------------------------------------------------------


class _MediaFiles:
    """The files of an export, found by the SHA-256 that a message states."""

    def __init__(self, root: Path) -> None:
        self._root = root
        self._by_digest: dict[str, str] | None = None

    def path_of(self, pointer: Mapping) -> str:
        """The file of ``pointer`` relative to the export, or "" when it is not there."""
        stated = (pointer.get("locatorInfo") or {}).get("plaintextHash")
        if not stated:
            return ""
        try:
            digest = base64.b64decode(str(stated), validate=True).hex()
        except binascii.Error:
            return ""
        return self._files().get(digest, "")

    def text_of(self, path: str) -> str:
        """The text of a small file of the export, or "" when it cannot be read."""
        try:
            with open(self._root / path, "rb") as file:
                data = file.read(MAX_LONG_TEXT_BYTES + 1)
            return "" if len(data) > MAX_LONG_TEXT_BYTES else data.decode("utf-8")
        except (OSError, UnicodeDecodeError):
            return ""

    def _files(self) -> dict[str, str]:
        if self._by_digest is None:
            found = list(self._walk())
            named = {
                stem: path
                for path in found
                if re.fullmatch(r"[0-9a-f]{64}", stem := _stem(path))
            }
            # No such name at all means that Signal changed how it names the files.
            self._by_digest = named or dict(self._digested(found))
        return self._by_digest

    def _walk(self) -> Iterator[str]:
        for folder, folders, files in os.walk(self._root / MEDIA_DIRECTORY):
            folders.sort()
            for name in sorted(files):
                path = Path(folder) / name
                if not path.is_symlink():
                    yield path.relative_to(self._root).as_posix()

    def _digested(self, paths: list[str]) -> Iterator[tuple[str, str]]:
        for path in paths:
            try:
                with open(self._root / path, "rb") as file:
                    yield hashlib.file_digest(file, "sha256").hexdigest(), path
            except OSError:
                print(f"  ❌ Could not read {path} of the export.")


def _stem(path: str) -> str:
    return PurePosixPath(path).name.split(".", 1)[0].casefold()
