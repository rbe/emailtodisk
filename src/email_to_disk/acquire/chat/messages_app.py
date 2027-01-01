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

A person is here the number that this parser gives an address, and ``0`` is the owner.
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
from email_to_disk.acquire.chat.attributed_text import attributed_text, read_summary
from email_to_disk.acquire.chat.messages import ChatConversation, Speaker
from email_to_disk.acquire.chat.vcard import Contacts, read_contacts
from email_to_disk.archive import layout
from email_to_disk.archive.display import copy_fault
from email_to_disk.archive.identity import digest_text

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

#: How much of the digest of its ``guid`` the id of a message carries.
_MARK_DIGITS = 12
#: Tables that an older macOS does not have.
_NEW_TABLES = ("chat_recoverable_message_join",)

_IN_BIN, _NO_CHAT, _WAITS = "bin", "no chat", "waits"
_NO_FILE, _NO_TEXT = "no file", "no text"
#: What is said, after its number, of messages and files that are not imported.
_LEFT_OUT = {
    _IN_BIN: "message(s) in Recently Deleted of the app are not imported.",
    _NO_CHAT: "message(s) belong to no chat in chat.db and are not imported.",
    _WAITS: "message(s) that wait to be sent are not imported.",
    _NO_FILE: (
        "file(s) are not in the copy, because the app has them only in iCloud or the "
        "folder Attachments was not copied. Their lines say so, and a later import does "
        "not add them."
    ),
    _NO_TEXT: "message(s) have a text that could not be read. Their lines say so.",
}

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
    "message_summary_info",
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
        cause = getattr(error, "sqlite_errorname", type(error).__name__)
        raise ExportRefused(
            f"{DATABASE} cannot be read ({cause}). Quit the app Messages, "
            "copy the whole folder again, and import the new copy."
        ) from error
    except OSError as error:
        raise ExportRefused(
            f"the folder cannot be read: {copy_fault(error)}."
        ) from error
    if not contacts.known:
        export.hints.append(
            "No contact with a number or an address was read from a .vcf file beside "
            "chat.db, so each person has the phone number or the mail address as name. A later import does not change a name."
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
        try:
            for path in (main, wal):
                shutil.copyfile(path, Path(folder) / path.name)
        except OSError as error:
            raise ExportRefused(
                f"{DATABASE} cannot be copied to a temporary folder: {copy_fault(error)}."
            ) from error
        with closing(sqlite3.connect(Path(folder) / DATABASE)) as database:
            yield database


@dataclass
class _Chat:
    """Every row of ``chat`` for one number or one group: SMS and iMessage have a row each."""

    is_group: bool
    address: str
    name: str
    #: What the database knows the chat by, of every row.
    keys: list[str]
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
        self._said: dict[str, tuple[int, str, str]] = {}
        self._left_out: Counter[str] = Counter()

    def export(self) -> AccountExport:
        chats = self._chats()
        files = self._files()
        chat_of = {
            row["message_id"]: chats.get(row["chat_id"])
            for row in self._rows("chat_message_join", ("message_id", "chat_id"))
        }
        in_bin = {
            row["message_id"]
            for row in self._rows("chat_recoverable_message_join", ("message_id",))
        }
        replies: list[tuple[Item, str]] = []
        for row in self._rows("message", _MESSAGE_COLUMNS, "ORDER BY date, ROWID"):
            if (row[_KIND] or 0) in _REACTIONS:
                continue
            if row["item_type"]:
                self._result.notices += 1
                continue
            chat = chat_of.get(row["ROWID"])
            reason = _reason_to_leave_out(row, chat, in_bin)
            if chat is None or reason:
                self._left_out[reason] += 1
                continue
            try:
                item = self._item(row, chat, files.get(row["ROWID"], ()))
            except (ArithmeticError, TypeError, ValueError):
                self._result.unreadable.append(row["ROWID"])
                continue
            chat.items.append(item)
            self._said[row["guid"]] = (item.times[0], item.author, item.mark)
            replies.append((item, row["thread_originator_guid"] or ""))
        for item, answered in replies:
            item.quote = self._said.get(answered)
        for chat in {id(chat): chat for chat in chats.values()}.values():
            if chat.items:
                self._result.conversations.append(self._conversation(chat))
        self._result.hints += [
            f"{count} {_LEFT_OUT[reason]}"
            for reason, count in sorted(self._left_out.items())
            if count
        ]
        return self._result

    def _rows(
        self, table: str, columns: tuple[str, ...], order: str = ""
    ) -> Iterator[sqlite3.Row]:
        """``columns`` of ``table``. One that this version of macOS does not have is NULL.

        A table that it does not have has no rows.
        """
        known = {
            row["name"] for row in self._database.execute(f"PRAGMA table_info({table})")
        }
        if not known and table in _NEW_TABLES:
            return iter(())
        known.add("ROWID")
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
            keys = [party_key("room" if is_group else "address", address)]
            if is_group and row["group_id"]:
                keys.append(party_key("group", row["group_id"]))
            # A group keeps its group_id when the app gives it another identifier.
            chat = next((known[key] for key in keys if key in known), None)
            if chat is None:
                name = safe_name(row["display_name"]) or (
                    self._group_name(members[row["ROWID"]])
                    if is_group
                    else self._name(address)
                )
                chat = _Chat(is_group, address, name, [])
            for key in keys:
                if known.setdefault(key, chat) is chat and key not in chat.keys:
                    chat.keys.append(key)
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
            text="\n".join(lines) or self._without_text(row),
            attachments=tuple(path for path, _name in attachments),
            attachment_names=tuple(name for _path, name in attachments),
            mark=digest_text(row["guid"])[:_MARK_DIGITS],
        )

    def _without_text(self, row: sqlite3.Row) -> str:
        """What stands in the place of a text that is not there."""
        summary = row["message_summary_info"] or b""
        if row["date_retracted"] or read_summary(summary).taken_back:
            return "<deleted message>"
        if row[_KIND] == _STICKER:
            return "<sticker>"
        if row["balloon_bundle_id"]:
            return "<message of an app>"
        if row["date_edited"] or _has_unread_text(row["attributedBody"] or b""):
            self._left_out[_NO_TEXT] += 1
            return "<text that could not be read>"
        return "<empty message>"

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
            if ".." not in below:
                path = PurePosixPath(*below).as_posix()
        included = bool(path) and (self._folder / path).is_file()
        self._left_out[_NO_FILE] += not included
        return placeholder(kind, name, included), (path, name) if included else None

    def _conversation(self, chat: _Chat) -> ChatConversation:
        people = {_OWNER} | {item.author for item in chat.items}
        people |= {item.quote[1] for item in chat.items if item.quote}
        return ChatConversation(
            name=chat.name,
            messages=with_ids(chat.items),
            platform=layout.MESSAGES,
            account_keys=tuple(chat.keys) if chat.address else (),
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


def _reason_to_leave_out(row: sqlite3.Row, chat: _Chat | None, in_bin: set[int]) -> str:
    """The key in ``_LEFT_OUT`` for a message that is not imported, or ""."""
    if chat is None:
        return _IN_BIN if row["ROWID"] in in_bin else _NO_CHAT
    return _WAITS if row["schedule_type"] == _SEND_LATER and not row["is_sent"] else ""


def _time(date: int) -> datetime:
    micros = date // 1000 if abs(date) >= _FIRST_NANOSECONDS else date * 1_000_000
    return _APPLE_EPOCH + timedelta(microseconds=micros)


def _text(row: sqlite3.Row) -> str:
    text = (
        row["text"]
        or attributed_text(row["attributedBody"] or b"")
        or read_summary(row["message_summary_info"] or b"").text
    )
    return text.replace(_FILE_SIGN, "").strip()


def _has_unread_text(body: bytes) -> bool:
    """Whether ``attributedBody`` holds something that is not read as a text."""
    return bool(body) and not attributed_text(body)
