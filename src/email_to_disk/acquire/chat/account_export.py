"""What the exports of a whole account have in common: Signal, and Messages of the Mac.

A parser returns an ``AccountExport``. A person is there the number that the
export or the parser gives them, and ``account_import`` puts the name of each chat in its place.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import PurePosixPath
import re

from email_to_disk.acquire.attachments import cap_filename_bytes, extension_for
from email_to_disk.acquire.chat.messages import ChatConversation, ChatMessage
from email_to_disk.archive.identity import digest_text

EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
#: A person whom a text mentions, by the number that the export gives them.
MENTION = re.compile(r"\ufffc(\d+)\ufffc")
#: The name of somebody whom the export does not name.
UNKNOWN = "Unknown contact"

#: Signs that would let a name change the structure of a line of the body: line
#: breaks and control signs, and the marks that turn the writing direction.
_UNSEEN = re.compile(
    r"[\x00-\x1f\x7f-\x9f\u200e\u200f\u2028\u2029\u202a-\u202e\u2066-\u2069]+"
)
#: A marker that ``importer._line`` writes after a name.
_LINE_MARKER = re.compile(r"\([\s(]*(?=forwarded from |reply to )")


class ExportRefused(ValueError):
    """The folder is no export that this version can read."""


@dataclass
class AccountExport:
    """Every chat of one export that holds a message."""

    conversations: list[ChatConversation] = field(default_factory=list)
    #: What ``unreadable`` numbers, as a person finds it: ``line(s) of main.jsonl``.
    counted: str = ""
    #: The numbers of what could not be read.
    unreadable: list[int] = field(default_factory=list)
    #: Notices of the app that are no message: a changed name, a timer, a group change.
    notices: int = 0
    #: What the owner should know before the import, a line each.
    hints: list[str] = field(default_factory=list)


@dataclass
class Item:
    """One message before the names of its chat are settled."""

    sent_at: datetime
    #: Every send time it had: an edit gives a message a new one.
    times: tuple[int, ...]
    author: str
    text: str
    attachments: tuple[str, ...] = ()
    attachment_names: tuple[str, ...] = ()
    #: ``(send time, author)`` of the message that it answers.
    #: With the ``mark`` of that message when the app states one.
    quote: tuple[int, str] | tuple[int, str, str] | None = None
    #: The people that its text mentions.
    mentioned: tuple[str, ...] = ()
    #: What tells it from another message of its author at the same time, when the app
    #: states that. Without it the order in the export does.
    mark: str = ""


def party_key(kind: str, value: object) -> str:
    """What the app knows a chat or a person by, without the value itself."""
    return f"{kind}:{digest_text(f'{kind}:{value}')}"


def safe_name(name: object) -> str:
    """A name that cannot be read as the structure of a line.

    A profile name is a stranger's text. ``[time] NAME: text`` is how a body says
    who spoke, so a name with a colon could put words in another person's mouth.
    """
    # One space between words first, or the last step could build a marker.
    text = " ".join(_UNSEEN.sub(" ", str(name or "")).replace(":", " ").split())
    text = " ".join(_LINE_MARKER.sub("", text).split())
    return "system" if text.casefold() == "(system)" else text


def media_kind(content_type: str) -> str:
    kinds = {"image": "photo", "video": "video", "audio": "audio file"}
    return kinds.get(content_type.split("/", 1)[0].casefold(), "file")


def placeholder(kind: str, stated: str, included: bool) -> str:
    """``<photo>``, or ``<file: Lease.pdf, not included in the export>``."""
    named = f": {stated}" if stated and kind in ("file", "audio file") else ""
    return f"<{kind}{named}{'' if included else ', not included in the export'}>"


def safe_file_name(name: object) -> str:
    """The name that the sender's file had, as one path component, or ""."""
    text = _UNSEEN.sub(" ", str(name or "")).replace("\\", "/")
    return cap_filename_bytes(" ".join(PurePosixPath(text).name.split()).lstrip("."))


def stored_file_name(
    platform: str, kind: str, sent_at: datetime, path: str, content_type: str
) -> str:
    """A name that says what the file is, where the export has only a digest for it."""
    suffix = PurePosixPath(path).suffix or extension_for(content_type)
    return f"{platform}-{kind.replace(' ', '-')}-{sent_at:%Y%m%d-%H%M%S}{suffix}"


def with_ids(items: list[Item]) -> list[ChatMessage]:
    """The messages, each with the id ``<send time> <author>``.

    The ``mark`` of the message follows, or without one ``2`` for a second message.
    """
    ids: list[str] = []
    used: Counter[str] = Counter()
    sent: dict[tuple, str] = {}
    for item in items:
        stated = " ".join(filter(None, (str(item.times[0]), item.author, item.mark)))
        used[stated] += 1
        ids.append(stated if used[stated] == 1 else f"{stated} {used[stated]}")
        for time in item.times:
            sent.setdefault((time, item.author), ids[-1])
            sent.setdefault((time, item.author, item.mark), ids[-1])
    return [
        ChatMessage(
            sent_at=item.sent_at,
            sender=item.author,
            text=item.text,
            attachments=item.attachments,
            attachment_names=item.attachment_names,
            message_id=message_id,
            reply_to=_answered(item, message_id, sent),
            second_stated=True,
        )
        for item, message_id in zip(items, ids)
    ]


def _answered(item: Item, own: str, sent: dict[tuple, str]) -> str:
    """The id of the quoted message, also of one that this export does not hold any more."""
    if item.quote is None or not item.quote[0]:
        return ""
    time, author = item.quote[:2]
    target = sent.get(item.quote, f"{time} {author}")
    return "" if target == own else target
