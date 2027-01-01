"""The folder in which the app Messages of a Mac keeps SMS, iMessage, and RCS.

``~/Library/Messages``, as the owner copied it::

    Messages/
      chat.db            an SQLite database with every chat
      chat.db-wal        what the app has not written into chat.db yet
      Attachments/ab/11/<id>/IMG_0001.heic
      contacts.vcf       optional: the contacts that the owner exported

The database knows a person only by a phone number or a mail address, so the
names come from the contacts (``vcard``). Apple describes no column. The ones
read here come from the schema and the test data of the published reader
``imessage-database`` 2.4.0 (ADR-2027-01-01-8j2).

A person is here the number of a row of ``handle``, and ``0`` is the owner.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone, tzinfo
from pathlib import Path, PurePosixPath
import shutil
import sqlite3
import tempfile

from email_to_disk.acquire.chat.account_export import (
    EPOCH,
    UNKNOWN,
    AccountExport,
    ExportRefused,
    Item,
    media_kind,
    party_key,
    placeholder,
    safe_file_name,
    safe_name,
    with_ids,
)
from email_to_disk.acquire.chat.messages import ChatConversation, Speaker
from email_to_disk.acquire.chat.vcard import Contacts, read_contacts
from email_to_disk.archive import layout
from email_to_disk.archive.display import fault_reason

DATABASE = "chat.db"
#: Beside the database: what SQLite has not written into it yet.
WAL = "chat.db-wal"
MEDIA_DIRECTORY = "Attachments"

_OWNER = "0"
#: ``chat.style`` of a group.
_GROUP = 43
#: The app counts time from here, in nanoseconds, and before macOS 10.13 in seconds.
_APPLE_EPOCH = datetime(2001, 1, 1, tzinfo=timezone.utc)
_FIRST_NANOSECONDS = 10**11
#: ``associated_message_type`` of a reaction that was set (2000) or taken back (3000).
_REACTIONS = range(2000, 4000)
#: A sticker that was put on another message.
_STICKER = 1000
#: ``schedule_type`` of a message that the owner set for later.
_SEND_LATER = 2
#: The picture of a link or of a small app, which is no file that somebody sent.
_PREVIEW_SUFFIX = ".pluginpayloadattachment"
#: The sign that stands for a file in a text.
_FILE_SIGN = "\ufffc"
#: How many people name a group that has no name.
_NAMED_MEMBERS = 3

_KIND = "associated_message_type"

_MESSAGE_COLUMNS = (
    "ROWID",
    "guid",
    "text",
    "attributedBody",
    "subject",
    "handle_id",
    "date",
    "is_from_me",
    "item_type",
    "associated_message_type",
    "thread_originator_guid",
    "destination_caller_id",
    "balloon_bundle_id",
    "is_audio_message",
    "date_edited",
    "date_retracted",
    "schedule_type",
    "is_sent",
)
_CHAT_COLUMNS = ("ROWID", "chat_identifier", "display_name", "style", "group_id")
_FILE_COLUMNS = (
    "ROWID",
    "filename",
    "transfer_name",
    "mime_type",
    "is_sticker",
)


def main_file(source: Path) -> Path | None:
    """The ``chat.db`` at ``source``, or None when it is another source."""
    source = Path(source)
    if source.is_dir():
        source = source / DATABASE
        if source.is_symlink():
            return None
    return source if source.name == DATABASE and source.is_file() else None


def read_export(main: Path, zone: tzinfo) -> AccountExport:
    """Every chat in the database. Raises ``ExportRefused`` when it cannot be read."""
    try:
        contacts = read_contacts(main.parent)
        with _opened(main) as database:
            export = _Reader(database, main.parent, contacts, zone).export()
    except sqlite3.DatabaseError as error:
        raise ExportRefused(
            f"{DATABASE} cannot be read ({type(error).__name__}). Quit the app Messages, "
            "copy the whole folder again, and import the new copy."
        ) from error
    except OSError as error:
        raise ExportRefused(
            f"the folder cannot be read: {fault_reason(error)}."
        ) from error
    if not contacts.known:
        export.hints.append(
            "There is no file with contacts (.vcf) beside chat.db, so each person has the "
            "phone number or the mail address as name. A later import does not change a name."
        )
    return export


@contextmanager
def _opened(main: Path) -> Iterator[sqlite3.Connection]:
    """The database, read only. Nothing is written beside the copy of the owner.

    SQLite writes files beside a database to read its ``-wal`` file. So a database
    that has one is read from a copy in a temporary folder, which is removed.
    """
    wal = main.with_name(WAL)
    if not wal.is_file() or wal.is_symlink() or not wal.stat().st_size:
        uri = f"{main.resolve().as_uri()}?mode=ro&immutable=1"
        with closing(sqlite3.connect(uri, uri=True)) as database:
            yield database
        return
    with tempfile.TemporaryDirectory(prefix="corpus-messages-") as folder:
        for path in (main, wal):
            shutil.copyfile(path, Path(folder) / path.name)
        with closing(sqlite3.connect(Path(folder) / DATABASE)) as database:
            yield database


@dataclass
class _Chat:
    """Every row of ``chat`` for one number or one group: SMS and iMessage have a row each."""

    is_group: bool
    address: str
    name: str
    #: What the database knows the chat by.
    keys: tuple[str, ...]
    items: list[Item] = field(default_factory=list)


class _Reader:
    def __init__(
        self,
        database: sqlite3.Connection,
        folder: Path,
        contacts: Contacts,
        zone: tzinfo,
    ) -> None:
        database.row_factory = sqlite3.Row
        database.text_factory = lambda data: data.decode("utf-8", "replace")
        self._database = database
        self._folder = folder
        self._contacts = contacts
        self._zone = zone
        self._result = AccountExport(counted=f"message(s) of {DATABASE}")
        #: person -> the number or the address
        self._addresses: dict[str, str] = {}
        self._person_of: dict[str, str] = {}
        #: row of ``handle`` -> person. One number has a row for SMS and one for iMessage.
        self._people: dict[int, str] = {}
        for row in self._rows("handle", ("ROWID", "id")):
            self._people[row["ROWID"]] = self._person(row["id"] or "")
        self._owner: Counter[str] = Counter()
        #: guid of a message -> what a reply to it has to name
        self._said: dict[str, tuple[int, str]] = {}

    def export(self) -> AccountExport:
        chats = self._chats()
        files = self._files()
        chat_of = {
            row["message_id"]: chats.get(row["chat_id"])
            for row in self._rows("chat_message_join", ("message_id", "chat_id"))
        }
        replies: list[tuple[Item, str]] = []
        for row in self._rows("message", _MESSAGE_COLUMNS, "ORDER BY date, ROWID"):
            chat = chat_of.get(row["ROWID"])
            if chat is None or not _is_said(row):
                # A notice of the app, or a message in the bin of the app.
                self._result.notices += (row[_KIND] or 0) not in _REACTIONS
                continue
            try:
                item = self._item(row, chat, files.get(row["ROWID"], ()))
            except (ArithmeticError, TypeError, ValueError):
                self._result.unreadable.append(row["ROWID"])
                continue
            chat.items.append(item)
            self._said[row["guid"]] = (item.times[0], item.author)
            replies.append((item, row["thread_originator_guid"] or ""))
        for item, answered in replies:
            item.quote = self._said.get(answered)
        for chat in {id(chat): chat for chat in chats.values()}.values():
            if chat.items:
                self._result.conversations.append(self._conversation(chat))
        return self._result

    def _rows(
        self, table: str, columns: tuple[str, ...], order: str = ""
    ) -> Iterator[sqlite3.Row]:
        """``columns`` of ``table``. One that this version of macOS does not have is NULL."""
        known = {
            row["name"] for row in self._database.execute(f"PRAGMA table_info({table})")
        } | {"ROWID"}
        wanted = ", ".join(
            name if name in known else f"NULL AS {name}" for name in columns
        )
        return self._database.execute(f"SELECT {wanted} FROM {table} {order}")

    def _person(self, address: str) -> str:
        """The number that this import gives the person with ``address``."""
        person = self._person_of.setdefault(address, str(len(self._person_of) + 1))
        self._addresses[person] = address
        return person

    def _chats(self) -> dict[int, _Chat]:
        """row of ``chat`` -> the chat."""
        members: dict[int, list[str]] = defaultdict(list)
        for row in self._rows("chat_handle_join", ("chat_id", "handle_id")):
            if row["handle_id"] in self._people:
                members[row["chat_id"]].append(self._people[row["handle_id"]])
        chats: dict[int, _Chat] = {}
        known: dict[str, _Chat] = {}
        for row in self._rows("chat", _CHAT_COLUMNS):
            address = row["chat_identifier"] or ""
            is_group = row["style"] == _GROUP
            key = party_key("room" if is_group else "address", address)
            chat = known.get(key)
            if chat is None:
                keys = [key] if address else []
                if is_group and row["group_id"]:
                    keys.append(party_key("group", row["group_id"]))
                name = safe_name(row["display_name"]) or (
                    self._group_name(members[row["ROWID"]])
                    if is_group
                    else self._name(address)
                )
                chat = known[key] = _Chat(is_group, address, name, tuple(keys))
            chats[row["ROWID"]] = chat
        return chats

    def _group_name(self, members: list[str]) -> str:
        names = sorted({self._name(self._addresses[member]) for member in members})
        more = " and others" if len(names) > _NAMED_MEMBERS else ""
        return ", ".join(names[:_NAMED_MEMBERS]) + more or "Group"

    def _name(self, address: str) -> str:
        return (
            safe_name(self._contacts.name_of(address)) or safe_name(address) or UNKNOWN
        )

    def _files(self) -> dict[int, list[sqlite3.Row]]:
        """row of ``message`` -> its files."""
        files = {row["ROWID"]: row for row in self._rows("attachment", _FILE_COLUMNS)}
        of_message: dict[int, list[sqlite3.Row]] = defaultdict(list)
        for row in self._rows(
            "message_attachment_join", ("message_id", "attachment_id")
        ):
            if row["attachment_id"] in files:
                of_message[row["message_id"]].append(files[row["attachment_id"]])
        return of_message

    def _item(
        self, row: sqlite3.Row, chat: _Chat, files: Iterable[sqlite3.Row]
    ) -> Item:
        sent_at = _time(row["date"]).astimezone(self._zone)
        if row["is_from_me"]:
            author = _OWNER
            self._owner[row["destination_caller_id"] or ""] += 1
        elif row["handle_id"] in self._people:
            author = self._people[row["handle_id"]]
        else:
            author = "" if chat.is_group else self._person(chat.address)
        lines, attachments = [], []
        for file in files:
            line, attachment = self._file(row, file)
            lines += [line] if line else []
            attachments += [attachment] if attachment else []
        lines += [part for part in (row["subject"], _text(row)) if part]
        return Item(
            sent_at=sent_at,
            times=((sent_at - EPOCH) // timedelta(milliseconds=1),),
            author=author or self._person(""),
            text="\n".join(lines) or _without_text(row),
            attachments=tuple(path for path, _name in attachments),
            attachment_names=tuple(name for _path, name in attachments),
        )

    def _file(
        self, row: sqlite3.Row, file: sqlite3.Row
    ) -> tuple[str, tuple[str, str] | None]:
        """The line for a file, and its path and name when the copy holds it."""
        stored = PurePosixPath(str(file["filename"] or ""))
        if stored.name.casefold().endswith(_PREVIEW_SUFFIX):
            return "", None
        if row["is_audio_message"]:
            kind = "voice message"
        elif file["is_sticker"]:
            kind = "sticker"
        else:
            kind = media_kind(str(file["mime_type"] or ""))
        name = safe_file_name(file["transfer_name"]) or safe_file_name(stored.name)
        path = ""
        if MEDIA_DIRECTORY in stored.parts:
            # The database has the path on the Mac that it comes from.
            below = stored.parts[stored.parts.index(MEDIA_DIRECTORY) :]
            path = PurePosixPath(*below).as_posix()
        included = bool(path) and (self._folder / path).is_file()
        return placeholder(kind, name, included), (path, name) if included else None

    def _conversation(self, chat: _Chat) -> ChatConversation:
        people = {_OWNER} | {item.author for item in chat.items}
        people |= {item.quote[1] for item in chat.items if item.quote}
        return ChatConversation(
            name=chat.name,
            messages=with_ids(chat.items),
            platform=layout.MESSAGES,
            account_keys=chat.keys,
            speakers={person: self._speaker(person) for person in sorted(people)},
        )

    def _speaker(self, person: str) -> Speaker:
        if person == _OWNER:
            names = (
                self._contacts.name_of(known) for known, _ in self._owner.most_common()
            )
            name = next((safe_name(name) for name in names if name), "Me")
            return Speaker(name, (party_key("self", ""),), is_owner=True)
        address = self._addresses[person]
        keys = (party_key("address", address),) if address else ()
        return Speaker(self._name(address), keys)


def _is_said(row: sqlite3.Row) -> bool:
    """Whether somebody sent this, and it is not a reaction, a notice, or a plan to send."""
    if (row[_KIND] or 0) in _REACTIONS or row["item_type"]:
        return False
    return row["schedule_type"] != _SEND_LATER or bool(row["is_sent"])


def _time(date: int) -> datetime:
    micros = date // 1000 if abs(date) >= _FIRST_NANOSECONDS else date * 1_000_000
    return _APPLE_EPOCH + timedelta(microseconds=micros)


def _text(row: sqlite3.Row) -> str:
    text = row["text"] or attributed_text(row["attributedBody"] or b"")
    return text.replace(_FILE_SIGN, "").strip()


def _without_text(row: sqlite3.Row) -> str:
    if row["date_retracted"] or row["date_edited"]:
        # Nothing is left of a message that its sender took back.
        return "<deleted message>"
    if row[_KIND] == _STICKER:
        return "<sticker>"
    if row["balloon_bundle_id"]:
        return "<message of an app>"
    return "<empty message>"


def attributed_text(data: bytes) -> str:
    """The text in ``attributedBody``, where a new macOS keeps what ``text`` lacks.

    It is an ``NSAttributedString`` in Apple's old archive format. Its string comes
    first: a length, in one byte or after ``0x81`` in two and after ``0x82`` in four,
    and then UTF-8.
    """
    start = data.find(b"\x84\x01+", data.find(b"NSString"))
    if start < 0 or b"NSString" not in data:
        return ""
    start += 3
    width = {0x81: 2, 0x82: 4}.get(data[start] if start < len(data) else 0, 0)
    first = start + 1 if width else start
    length = int.from_bytes(data[first : first + (width or 1)], "little")
    begin = first + (width or 1)
    return data[begin : begin + length].decode("utf-8", "replace")
