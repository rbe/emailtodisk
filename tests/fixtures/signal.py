"""Writes an invented Signal export, in the JSON that Signal's own exporter writes.

The shapes were copied from a run of ``BackupJsonExporter`` of
``@signalapp/libsignal-client`` 0.110.0 with invented data on 1 January 2027: a
64-bit number is a string, bytes are Base64, a field with its default is absent.
"""

from __future__ import annotations

import base64
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path

OWNER, ANNA, BOB, GARDEN = "1", "2", "3", "4"
START = datetime(2025, 1, 1, 10, 0, tzinfo=timezone.utc)


def base64_of(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def sent(minute: float) -> str:
    """The send time of a message ``minute`` minutes after ``START``."""
    return str(int((START + timedelta(minutes=minute)).timestamp() * 1000))


def contact(number: str, **details) -> dict:
    return {
        "recipient": {
            "id": number,
            "contact": {"aci": base64_of(bytes([int(number)] * 16)), **details},
        }
    }


def group(number: str, title: str) -> dict:
    return {
        "recipient": {
            "id": number,
            "group": {
                "masterKey": base64_of(bytes([int(number)] * 32)),
                "snapshot": {"title": {"title": title}},
            },
        }
    }


def item(chat: str, author: str, minute: float, **content) -> dict:
    return {
        "chatItem": {
            "chatId": chat,
            "authorId": author,
            "dateSent": sent(minute),
            **({"outgoing": {}} if author == OWNER else {"incoming": {"read": True}}),
            **content,
        }
    }


def said(chat: str, author: str, minute: float, body: str, **more) -> dict:
    return item(chat, author, minute, standardMessage={"text": {"body": body}, **more})


PEOPLE = (
    {"account": {"givenName": "Example", "familyName": "Owner"}},
    {"recipient": {"id": OWNER, "self": {}}},
    contact(ANNA, profileGivenName="Anna"),
    contact(BOB, profileGivenName="Bob"),
    group(GARDEN, "Garden club"),
    {"chat": {"id": "1", "recipientId": ANNA}},
    {"chat": {"id": "2", "recipientId": GARDEN}},
    {"chat": {"id": "3", "recipientId": OWNER}},
)


class SignalFolder:
    """One export on disk. ``write`` replaces it, as a later export does."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        (folder / "files").mkdir(parents=True)

    def media(
        self, data: bytes, content_type: str, suffix: str, *, name: str = "", **more
    ) -> dict:
        """An attachment whose file is in the export."""
        digest = hashlib.sha256(data)
        target = self.folder / "files" / digest.hexdigest()[:2]
        target.mkdir(exist_ok=True)
        (target / f"{digest.hexdigest()}{suffix}").write_bytes(data)
        return attachment(data, content_type, name=name, **more)

    def write(self, *items: dict, people=PEOPLE, version: str = "1") -> Path:
        frames = [{"version": version, "backupTimeMs": sent(0)}, *people, *items]
        (self.folder / "main.jsonl").write_text(
            "".join(f"{json.dumps(frame, ensure_ascii=False)}\n" for frame in frames),
            encoding="utf-8",
        )
        return self.folder


def attachment(data: bytes, content_type: str, *, name: str = "", **more) -> dict:
    """What a message says about a file, whether or not the export holds it."""
    pointer: dict = {
        "contentType": content_type,
        "locatorInfo": {"plaintextHash": base64_of(hashlib.sha256(data).digest())},
    }
    if name:
        pointer["fileName"] = name
    return {"pointer": pointer, **more}
