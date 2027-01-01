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
of the message that it answers, so these two are the id. A person is here the number
that this export gives them, which the next export gives to somebody else:
``account_import`` replaces it in every sender, id, and mention.
"""

from __future__ import annotations

import base64
import binascii
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
from typing import NoReturn

from email_to_disk.acquire.chat.account_export import (
    EPOCH,
    MENTION,
    UNKNOWN,
    AccountExport,
    ExportRefused,
    Item,
    media_kind,
    party_key,
    placeholder,
    safe_file_name,
    safe_name,
    stored_file_name,
    with_ids,
)
from email_to_disk.acquire.chat.messages import (
    ChatConversation,
    Speaker,
)
from email_to_disk.archive import layout
from email_to_disk.archive.display import fault_reason

MAIN_FILE = "main.jsonl"
MEDIA_DIRECTORY = "files"
#: The one version of the format that this module reads.
VERSION = "1"

#: The longest text that Signal moves out of a message and into a file is far below this.
MAX_LONG_TEXT_BYTES = 1_000_000

#: The kinds of a chat item that are something a person sent.
_ONE_LINE_KINDS = {
    "remoteDeletedMessage": "<deleted message>",
    "adminDeletedMessage": "<message deleted by an admin>",
    "viewOnceMessage": "<view-once media>",
    "giftBadge": "<donation badge>",
}


@dataclass(frozen=True)
class _Recipient:
    kind: str
    name: str
    #: What tells this contact or group from every other, each as ``<kind>:<digest>``.
    keys: tuple[str, ...]
    #: The account ids of the members of a group, as Base64.
    members: frozenset[str] = frozenset()


def main_file(source: Path) -> Path | None:
    """The ``main.jsonl`` of a Signal export at ``source``, or None when it is another source."""
    source = Path(source)
    if source.is_dir():
        source = source / MAIN_FILE
        if source.is_symlink():
            return None
    return source if source.name == MAIN_FILE and source.is_file() else None


def read_export(main: Path, zone: tzinfo) -> AccountExport:
    """Every chat in the export. Raises ``ExportRefused`` for another format or version.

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
        raise ExportRefused(
            f"the first line of {MAIN_FILE} does not say which version of Signal's format it is."
        )
    version = str(header["version"])
    if version != VERSION:
        stated = (
            f"version {version}"
            if version.isdecimal() and len(version) < 9
            else "another version"
        )
        raise ExportRefused(
            f"{MAIN_FILE} has {stated} of Signal's format, and this "
            f"program reads only version {VERSION}."
        )


def _json_object(line: bytes) -> dict | None:
    try:
        value = json.loads(line)
        if b"\\ud" in line.lower():
            # Half of a surrogate pair is valid JSON and no text that a file can hold.
            whole = json.dumps(value, ensure_ascii=False).encode("utf-8", "replace")
            value = json.loads(whole)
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
        #: account id, as Base64 -> recipient id
        self._by_account: dict[str, str] = {}
        #: chat id -> recipient id
        self._chats: dict[str, str] = {}
        self._items: dict[str, list[Item]] = {}
        self._result = AccountExport(counted=f"line(s) of {MAIN_FILE}")

    def read_line(self, number: int, line: bytes) -> None:
        frame = _json_object(line)
        try:
            if frame is None:
                raise ValueError("no JSON object")
            self._read_frame(frame)
        except ExportRefused:
            raise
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
            number = _id(recipient, "id")
            self._recipients[number] = _recipient(recipient)
            account = (recipient.get("contact") or {}).get("aci")
            if account:
                self._by_account[str(account)] = number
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
        message = _message(item, self._media, self._zone, self._person)
        if "individualCall" in (item.get("updateMessage") or {}):
            message.author = self._caller(item, self._chats[chat])
        self._items.setdefault(chat, []).append(message)

    def _caller(self, item: dict, contact: str) -> str:
        """Who called. The desktop app names the owner as the author of every call."""
        outgoing = (
            item["updateMessage"]["individualCall"].get("direction") == "OUTGOING"
        )
        return next(iter(self._owners()), "") if outgoing else contact

    def export(self) -> AccountExport:
        for chat, items in self._items.items():
            recipient = self._recipients.get(self._chats[chat])
            if recipient is None or recipient.kind in ("contact", "group", "self"):
                self._result.conversations.append(self._conversation(recipient, items))
            else:
                # The release notes of Signal, a story list, a call link.
                self._result.notices += len(items)
        return self._result

    def _conversation(
        self, recipient: _Recipient | None, items: list[Item]
    ) -> ChatConversation:
        items.sort(key=lambda item: item.sent_at)
        people = self._owners()
        for item in items:
            people |= {item.author, *item.mentioned}
            if item.quote is not None:
                people.add(item.quote[1])
        return ChatConversation(
            name=(recipient.name if recipient else "") or UNKNOWN,
            messages=with_ids(items),
            platform=layout.SIGNAL,
            account_keys=recipient.keys if recipient else (),
            speakers={p: self._speaker(p) for p in sorted(people - {""})},
        )

    def _owners(self) -> set[str]:
        return {i for i, known in self._recipients.items() if known.kind == "self"}

    def _speaker(self, author: str) -> Speaker:
        recipient = self._recipients.get(author)
        if recipient is None:
            return Speaker(UNKNOWN)
        if recipient.kind == "self":
            return Speaker(self._owner or "Me", recipient.keys, is_owner=True)
        return Speaker(recipient.name or UNKNOWN, recipient.keys)

    def _person(self, account: str) -> str:
        """The person with this account id, or "". No frame states the account id of the owner.

        It is the one member of a group that no contact has.
        """
        if account in self._by_account:
            return self._by_account[account]
        for recipient in self._recipients.values():
            if recipient.members - self._by_account.keys() == {account}:
                return next(iter(self._owners()), "")
        return ""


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
        return _Recipient(kind, "Note to Self", (party_key("self", ""),))
    details = value[kind]
    if kind == "group":
        title = ((details.get("snapshot") or {}).get("title") or {}).get("title")
        key = details.get("masterKey")
        return _Recipient(
            kind,
            safe_name(title) or "Group",
            (party_key("group", key),) if key else (),
            frozenset(
                str(member.get("userId") or "")
                for member in (details.get("snapshot") or {}).get("members") or ()
            ),
        )
    keys = tuple(
        party_key(field, details[field])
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


# ---------------------------------------------------------------------------
# One message
# ---------------------------------------------------------------------------


def _is_call(update: dict) -> bool:
    return "individualCall" in update or "groupCall" in update


def _message(
    item: dict, media: _MediaFiles, zone: tzinfo, person_of: Callable[[str], str]
) -> Item:
    times = sorted(
        {int(item["dateSent"])}
        | {int(old["dateSent"]) for old in item.get("revisions") or ()}
    )
    sent_at = (EPOCH + timedelta(milliseconds=times[0])).astimezone(zone)
    author = _id(item, "authorId")
    attachments: list[tuple[str, str]] = []
    quote = None
    if "standardMessage" in item:
        message = item["standardMessage"]
        text = _standard_text(message, sent_at, media, attachments, person_of)
        quote = _quote(message)
    elif "updateMessage" in item:
        text, author = _call(item["updateMessage"], author)
    else:
        text = _other_text(item, person_of)
    return Item(
        sent_at=sent_at,
        times=tuple(times),
        author=author,
        text=text,
        attachments=tuple(path for path, _name in attachments),
        attachment_names=tuple(name for _path, name in attachments),
        quote=quote,
        mentioned=tuple(MENTION.findall(text)),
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
    person_of: Callable[[str], str],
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
            name = stated or stored_file_name(
                layout.SIGNAL,
                kind,
                sent_at,
                path,
                str(pointer.get("contentType") or ""),
            )
            attachments.append((path, name))
        lines.append(placeholder(kind, stated, bool(path)))
    text = message.get("text") or {}
    body, missing = str(text.get("body") or ""), False
    if message.get("longText"):
        whole = _long_text(media.path_of(message["longText"]), media)
        missing = not whole.startswith(body) or not whole
        body = body if missing else whole
    body = _with_mentions(body, text, person_of)
    if body:
        lines.append(body)
    if missing:
        lines.append("<the rest of the text is not included in the export>")
    return "\n".join(lines) or "<empty message>"


def _with_mentions(body: str, text: dict, person_of: Callable[[str], str]) -> str:
    """``body`` with a ``MENTION`` where Signal puts a sign and states the person beside it.

    Its positions count UTF-16 units, where an emoji is two.
    """
    units = body.encode("utf-16-le")
    mentions = [r for r in text.get("bodyRanges") or () if r.get("mentionAci")]
    for mention in sorted(mentions, key=lambda r: int(r.get("start", 0)), reverse=True):
        start = 2 * int(mention.get("start", 0))
        end = start + 2 * int(mention.get("length", 0))
        if end > len(units):
            # It is in the rest of a text that the export does not hold.
            continue
        person = person_of(str(mention["mentionAci"]))
        name = f"\ufffc{person}\ufffc" if person else f"@{UNKNOWN}"
        units = units[:start] + name.encode("utf-16-le") + units[end:]
    return units.decode("utf-16-le", "replace")


def _media_kind(flag: object, content_type: str) -> str:
    if flag == "VOICE_MESSAGE":
        return "voice message"
    if flag == "GIF":
        return "animation"
    return media_kind(content_type)


def _long_text(path: str, media: _MediaFiles) -> str:
    """The whole text of a message that Signal cut and moved into a file, or ""."""
    return media.text_of(path) if path else ""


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


def _other_text(item: dict, person_of: Callable[[str], str]) -> str:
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
        body = _with_mentions(str(words.get("body") or ""), words, person_of)
        said = body or reply.get("emoji") or ""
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
        """The text of a small file of the export, or "" when it is no such text.

        Raises ``ValueError`` when the file cannot be read: the message is then
        left out, so that a later import can bring it whole.
        """
        try:
            with open(self._root / path, "rb") as file:
                data = file.read(MAX_LONG_TEXT_BYTES + 1)
            return "" if len(data) > MAX_LONG_TEXT_BYTES else data.decode("utf-8")
        except OSError as e:
            print(f"  ❌ Could not read {path} of the export: {fault_reason(e)}")
            raise ValueError("a text that cannot be read") from e
        except UnicodeDecodeError:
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
        media = self._root / MEDIA_DIRECTORY
        if media.is_symlink() or not media.exists():
            return
        for folder, folders, files in os.walk(media, onerror=_refuse_unreadable):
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
            except OSError as e:
                _refuse_unreadable(e)


def _refuse_unreadable(error: OSError) -> NoReturn:
    """A stored message never gets its file later, so the import waits until it can read it."""
    raise ExportRefused(
        f"{MEDIA_DIRECTORY}/ of the export cannot be read: {fault_reason(error)}. Make "
        "it readable, then import again."
    ) from error


def _stem(path: str) -> str:
    return PurePosixPath(path).name.split(".", 1)[0].casefold()
