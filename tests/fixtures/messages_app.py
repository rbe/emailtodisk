"""Writes an invented folder of the app Messages, with the columns that the import reads.

The names and the types of the columns were copied from the schema of macOS 15 in
the test data of ``imessage-database`` 2.4.0. Every row is invented.
"""

from __future__ import annotations

from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3

START = datetime(2025, 1, 1, 10, 0, tzinfo=timezone.utc)
APPLE_EPOCH = datetime(2001, 1, 1, tzinfo=timezone.utc)

SCHEMA = """
CREATE TABLE handle (ROWID INTEGER PRIMARY KEY, id TEXT, service TEXT);
CREATE TABLE chat (ROWID INTEGER PRIMARY KEY, guid TEXT, style INTEGER,
    chat_identifier TEXT, service_name TEXT, display_name TEXT, group_id TEXT);
CREATE TABLE chat_handle_join (chat_id INTEGER, handle_id INTEGER);
CREATE TABLE chat_message_join (chat_id INTEGER, message_id INTEGER);
CREATE TABLE message (ROWID INTEGER PRIMARY KEY, guid TEXT UNIQUE, text TEXT,
    attributedBody BLOB, subject TEXT, handle_id INTEGER DEFAULT 0, date INTEGER,
    is_from_me INTEGER DEFAULT 0, is_sent INTEGER DEFAULT 1,
    item_type INTEGER DEFAULT 0, associated_message_type INTEGER DEFAULT 0,
    thread_originator_guid TEXT, destination_caller_id TEXT, balloon_bundle_id TEXT,
    is_audio_message INTEGER DEFAULT 0, date_edited INTEGER DEFAULT 0,
    message_summary_info BLOB, date_retracted INTEGER DEFAULT 0, schedule_type INTEGER DEFAULT 0);
CREATE TABLE attachment (ROWID INTEGER PRIMARY KEY, filename TEXT, transfer_name TEXT,
    mime_type TEXT, is_sticker INTEGER DEFAULT 0);
CREATE TABLE message_attachment_join (message_id INTEGER, attachment_id INTEGER);
"""


def apple_time(minute: float) -> int:
    """Nanoseconds since 2001, ``minute`` minutes after ``START``."""
    return (
        int((START - APPLE_EPOCH + timedelta(minutes=minute)).total_seconds()) * 10**9
    )


def attributed(text: str) -> bytes:
    """``attributedBody`` of a message, as far as the import reads it."""
    data = text.encode("utf-8")
    size = len(data)
    length = bytes([size]) if size < 0x80 else b"\x81" + size.to_bytes(2, "little")
    return (
        b"\x04\x0bstreamtyped\x81\xe8\x03\x84\x01@\x84\x84\x84\x12NSAttributedString\x00"
        b"\x84\x84\x08NSObject\x00\x85\x92\x84\x84\x84\x08NSString\x01\x94\x84\x01+"
        + length
        + data
        + b"\x86\x84\x02iI\x01\x01\x92\x84\x84\x84\x0cNSDictionary\x00"
    )


class MessagesFolder:
    """One copy of ``~/Library/Messages``, to which a test adds rows."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        (folder / "Attachments").mkdir(parents=True)
        self._run(SCHEMA)

    def _run(self, script: str) -> None:
        with closing(sqlite3.connect(self.folder / "chat.db")) as database:
            database.executescript(script)

    def add(self, table: str, **columns) -> int:
        names = ", ".join(columns)
        marks = ", ".join("?" * len(columns))
        with closing(sqlite3.connect(self.folder / "chat.db")) as database:
            row = database.execute(
                f"INSERT INTO {table} ({names}) VALUES ({marks})",
                tuple(columns.values()),
            ).lastrowid
            database.commit()
        return row

    def run(self, statement: str) -> None:
        self._run(statement)

    def person(self, address: str, service: str = "iMessage") -> int:
        return self.add("handle", id=address, service=service)

    def chat(self, *people: int, address: str, group: bool = False, **more) -> int:
        chat = self.add(
            "chat", chat_identifier=address, style=43 if group else 45, **more
        )
        for person in people:
            self.add("chat_handle_join", chat_id=chat, handle_id=person)
        return chat

    def say(
        self, chat: int, person: int, minute: float, text: str | None, **more
    ) -> int:
        """A message of ``person``, or of the owner when that is 0."""
        message = self.add(
            "message",
            **{
                "guid": f"guid-{chat}-{person}-{minute}",
                "text": text,
                "handle_id": person,
                "is_from_me": int(person == 0),
                "date": apple_time(minute),
                **more,
            },
        )
        self.add("chat_message_join", chat_id=chat, message_id=message)
        return message

    def attach(
        self, message: int, name: str, content_type: str, data: bytes | None, **more
    ) -> None:
        """A file of ``message``. ``data`` None: the copy does not hold it."""
        below = f"Attachments/ab/11/{message}/{name}"
        if data is not None:
            (self.folder / below).parent.mkdir(parents=True, exist_ok=True)
            (self.folder / below).write_bytes(data)
        file = self.add(
            "attachment",
            filename=f"~/Library/Messages/{below}",
            transfer_name=name,
            mime_type=content_type,
            **more,
        )
        self.add("message_attachment_join", message_id=message, attachment_id=file)

    def contacts(self, *cards: tuple[str, str]) -> None:
        """``(name, line)`` for each contact, in one file as the app Contacts writes it."""
        text = "".join(
            f"BEGIN:VCARD\r\nVERSION:3.0\r\nFN:{name}\r\n{line}\r\nEND:VCARD\r\n"
            for name, line in cards
        )
        (self.folder / "contacts.vcf").write_text(text, encoding="utf-8")
