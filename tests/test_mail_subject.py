"""A Subject sent as raw latin-1 is exported as the sender wrote it.

Audit [RC24](../docs/AUDIT-2026-09-28.md#rc24): ``Kündigung`` became
``K�ndigung`` in the folder name and the stored subject. The identity is
deliberately left alone: it reads the header through the email package, and a
changed identity would export every such message a second time.

Hermetic: the message is built as bytes, and the one IMAP call
``process_single_email`` makes is answered by an object, not a socket.
"""

from __future__ import annotations

import json
from pathlib import Path

from email_to_disk.acquire.imap import process_single_email
from email_to_disk.archive.storage import UNIT_METADATA_FILENAME, ArchiveStorage

UID = 7


class OneMessageMailbox:
    """Answers ``UID FETCH`` the way ``fetch_raw_email_bytes`` reads a reply."""

    def __init__(self, raw: bytes):
        self.raw = raw

    def uid(self, command: str, uid: str, what: str):
        assert command == "FETCH"
        envelope = f"1 (UID {uid} BODY[] {{{len(self.raw)}}}".encode()
        return "OK", [(envelope, self.raw), b")"]


def raw_message(subject: bytes) -> bytes:
    return (
        b"From: sender@example.invalid\r\n"
        b"Date: Mon, 03 Mar 2025 10:00:00 +0100\r\n"
        b"Message-ID: <kuendigung@example.invalid>\r\n"
        b"Subject: " + subject + b"\r\n"
        b"Content-Type: text/plain; charset=utf-8\r\n"
        b"\r\n"
        b"Siehe Betreff.\r\n"
    )


def export(storage: ArchiveStorage, raw: bytes, reuse_dir: str | None = None) -> Path:
    unit_dir = process_single_email(
        OneMessageMailbox(raw),
        UID,
        storage,
        folder="INBOX",
        uidvalidity=1,
        reuse_dir=reuse_dir,
    )
    assert unit_dir is not None
    return unit_dir


def stored(unit_dir: Path) -> dict:
    return json.loads((unit_dir / UNIT_METADATA_FILENAME).read_text(encoding="utf-8"))


def test_a_raw_latin1_subject_names_the_folder_and_is_stored_as_written(tmp_path):
    """id: ADR-0005"""
    storage = ArchiveStorage(tmp_path / "archive")

    unit_dir = export(storage, raw_message("Kündigung".encode("latin-1")))

    assert stored(unit_dir)["subject"] == "Kündigung"
    assert "Kündigung" in unit_dir.name
    assert "�" not in unit_dir.name


def test_the_identity_of_such_a_message_is_what_it_was(tmp_path):
    """Re-exporting into the archive finds the folder it wrote: no second copy.

    id: ADR-0005
    """
    storage = ArchiveStorage(tmp_path / "archive")
    raw = raw_message("Kündigung".encode("latin-1"))

    first = export(storage, raw)
    identity = stored(first)["message_identity"]
    second = export(storage, raw, reuse_dir=str(first))

    assert second == first
    assert stored(second)["message_identity"] == identity
    assert identity == "mid:kuendigung@example.invalid"
