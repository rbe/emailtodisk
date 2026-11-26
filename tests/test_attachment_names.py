"""Mail attachment names: clear of the pipeline's own files, and stable across re-exports.

Audit [RC13](../docs/AUDIT-2026-09-28.md#rc13): an attachment called
``analysis.json`` or ``unit_metadata.json`` was written under that name, so the
pipeline then wrote over it, or it took the place of the pipeline's file.
Audit [RC15](../docs/AUDIT-2026-09-28.md#rc15): a re-export into the same
folder (``--full``) gave the second of two same-named attachments another
``_N`` copy on every run.

Hermetic: every message is built in process, and the one IMAP call
``process_single_email`` makes is answered by an object, not a socket.
"""

from __future__ import annotations

import email
from email.message import EmailMessage
import json
from pathlib import Path

import pytest

from email_to_disk.acquire.imap import process_single_email
from email_to_disk.acquire.mime import MESSAGE_POLICY, extract_body_and_attachments
from email_to_disk.archive.storage import UNIT_METADATA_FILENAME, ArchiveStorage

DATE = "Mon, 03 Mar 2025 10:00:00 +0100"
UID = 42

# The fixed names a mail unit holds besides its attachments (docs/artifacts.md).
MAIL_UNIT_NAMES = [
    "email.eml",
    "message_body.txt",
    "message_body.html",
    "unit_metadata.json",
    "export_metadata.json",
    "analysis.json",
    "annotations.json",
    "corrections.json",
    "unit_summary.md",
    "email_summary.md",
    "EXPLAIN.json",
    "EXPLAIN.md",
]


def message(attachments: list[tuple[str, bytes]]) -> bytes:
    msg = EmailMessage()
    msg["Subject"] = "Scans attached"
    msg["From"] = "sender@example.invalid"
    msg["Date"] = DATE
    msg["Message-ID"] = "<scans@example.invalid>"
    msg.set_content("See attached.")
    for filename, payload in attachments:
        msg.add_attachment(
            payload, maintype="application", subtype="octet-stream", filename=filename
        )
    return msg.as_bytes()


def parse(raw: bytes):
    return email.message_from_bytes(raw, policy=MESSAGE_POLICY)


def files_in(directory: Path) -> list[str]:
    return sorted(path.name for path in directory.iterdir() if path.is_file())


class OneMessageMailbox:
    """Answers ``UID FETCH`` the way ``fetch_raw_email_bytes`` reads a reply. No socket."""

    def __init__(self, raw: bytes):
        self.raw = raw

    def uid(self, command: str, uid: str, what: str):
        assert command == "FETCH"
        envelope = f"1 (UID {uid} BODY[] {{{len(self.raw)}}}".encode()
        return "OK", [(envelope, self.raw), b")"]


def export_once(
    storage: ArchiveStorage, raw: bytes, reuse_dir: str | None = None
) -> Path:
    unit_dir = process_single_email(
        OneMessageMailbox(raw),
        UID,
        storage,
        folder="INBOX",
        uidvalidity=9000,
        reuse_dir=reuse_dir,
    )
    assert unit_dir is not None
    return unit_dir


def recorded_attachments(unit_dir: Path) -> list[str]:
    metadata = json.loads(
        (unit_dir / UNIT_METADATA_FILENAME).read_text(encoding="utf-8")
    )
    assert metadata["kind"] == "mail"
    return metadata["attachments"]


# --------------------------------------------------------------------------
# RC13: an attachment never takes a pipeline file's name
# --------------------------------------------------------------------------


@pytest.mark.parametrize("name", MAIL_UNIT_NAMES)
def test_an_attachment_named_like_a_pipeline_file_is_stored_as_imported(tmp_path, name):
    """id: ADR-0005"""
    payload = f"the sender's own {name}".encode()
    target = tmp_path / "unit"
    target.mkdir()

    result = extract_body_and_attachments(parse(message([(name, payload)])), target)

    assert result.attachments == [f"imported_{name}"]
    assert (target / f"imported_{name}").read_bytes() == payload
    reserved = target / name
    assert not reserved.exists() or reserved.read_bytes() != payload


def test_a_pipeline_file_already_in_the_folder_is_left_alone(tmp_path):
    """A re-export after summarize: the analysis is there before the attachment is.

    id: ADR-0005
    """
    target = tmp_path / "unit"
    target.mkdir()
    (target / "analysis.json").write_text('{"events": []}', encoding="utf-8")
    (target / "annotations.json").write_text("[]", encoding="utf-8")

    result = extract_body_and_attachments(
        parse(
            message(
                [("analysis.json", b"ATTACHED-A"), ("annotations.json", b"ATTACHED-B")]
            )
        ),
        target,
    )

    assert result.attachments == ["imported_analysis.json", "imported_annotations.json"]
    assert (target / "analysis.json").read_text(encoding="utf-8") == '{"events": []}'
    assert (target / "annotations.json").read_text(encoding="utf-8") == "[]"
    assert (target / "imported_analysis.json").read_bytes() == b"ATTACHED-A"
    assert (target / "imported_annotations.json").read_bytes() == b"ATTACHED-B"
    assert not (target / "analysis_2.json").exists()


def test_the_export_metadata_is_not_overwritten_by_an_attachment_and_lists_it(tmp_path):
    """id: ADR-0005"""
    storage = ArchiveStorage(tmp_path / "archive")
    raw = message(
        [("unit_metadata.json", b'{"kind": "forged"}'), ("analysis.json", b"ATTACHED")]
    )

    unit_dir = export_once(storage, raw)

    assert recorded_attachments(unit_dir) == [
        "imported_unit_metadata.json",
        "imported_analysis.json",
    ]
    assert (
        unit_dir / "imported_unit_metadata.json"
    ).read_bytes() == b'{"kind": "forged"}'
    assert (unit_dir / "imported_analysis.json").read_bytes() == b"ATTACHED"
    assert not (unit_dir / "analysis.json").exists()


def test_a_reserved_name_in_another_case_is_also_renamed(tmp_path):
    """APFS and NTFS are case-insensitive by default: ``Analysis.JSON`` there *is* ``analysis.json``.

    id: ADR-0005
    """
    target = tmp_path / "unit"
    target.mkdir()

    result = extract_body_and_attachments(
        parse(message([("Analysis.JSON", b"ATTACHED")])), target
    )

    assert result.attachments == ["imported_Analysis.JSON"]


@pytest.mark.parametrize(
    "name", ["my_analysis.json", "analysis.json.pdf", "annotations.txt"]
)
def test_a_name_that_only_resembles_a_pipeline_file_is_kept(tmp_path, name):
    """id: ADR-0005"""
    target = tmp_path / "unit"
    target.mkdir()

    result = extract_body_and_attachments(parse(message([(name, b"ATTACHED")])), target)

    assert result.attachments == [name]


# --------------------------------------------------------------------------
# RC15: a re-export into the same folder writes no second copy
# --------------------------------------------------------------------------


def test_a_reexport_adds_no_copy_of_same_named_attachments(tmp_path):
    """id: ADR-0005"""
    raw = message([("scan.pdf", b"PAGE ONE"), ("scan.pdf", b"PAGE TWO")])
    target = tmp_path / "unit"
    target.mkdir()

    runs = [
        extract_body_and_attachments(parse(raw), target).attachments for _ in range(3)
    ]

    assert runs == [["scan.pdf", "scan_2.pdf"]] * 3
    assert files_in(target) == ["message_body.txt", "scan.pdf", "scan_2.pdf"]
    assert (target / "scan.pdf").read_bytes() == b"PAGE ONE"
    assert (target / "scan_2.pdf").read_bytes() == b"PAGE TWO"


def test_a_full_reexport_into_the_units_own_folder_records_the_same_attachments(
    tmp_path,
):
    """``--full`` hands ``process_single_email`` the folder it wrote last time.

    id: ADR-0005
    """
    storage = ArchiveStorage(tmp_path / "archive")
    raw = message(
        [
            ("scan.pdf", b"PAGE ONE"),
            ("scan.pdf", b"PAGE TWO"),
            ("analysis.json", b"ATTACHED"),
        ]
    )

    first = export_once(storage, raw)
    second = export_once(storage, raw, reuse_dir=storage.relative_dir(first))
    third = export_once(storage, raw, reuse_dir=storage.relative_dir(second))

    assert first == second == third
    expected = ["scan.pdf", "scan_2.pdf", "imported_analysis.json"]
    assert recorded_attachments(third) == expected
    assert files_in(third) == sorted(
        ["email.eml", "message_body.txt", UNIT_METADATA_FILENAME, *expected]
    )


def test_a_same_named_attachment_with_different_bytes_still_gets_its_own_file(tmp_path):
    """id: ADR-0005"""
    target = tmp_path / "unit"
    target.mkdir()
    (target / "scan.pdf").write_bytes(b"EARLIER A")
    (target / "scan_2.pdf").write_bytes(b"EARLIER B")

    result = extract_body_and_attachments(
        parse(message([("scan.pdf", b"NEW")])), target
    )

    assert result.attachments == ["scan_3.pdf"]
    assert (target / "scan.pdf").read_bytes() == b"EARLIER A"
    assert (target / "scan_2.pdf").read_bytes() == b"EARLIER B"
    assert (target / "scan_3.pdf").read_bytes() == b"NEW"


def test_an_identical_attachment_is_found_behind_its_collision_suffix(tmp_path):
    """The match can sit at ``_2``; the walk must not stop at the first name that differs.

    id: ADR-0005
    """
    target = tmp_path / "unit"
    target.mkdir()
    (target / "scan.pdf").write_bytes(b"SOMETHING ELSE")
    (target / "scan_2.pdf").write_bytes(b"PAGE TWO")

    result = extract_body_and_attachments(
        parse(message([("scan.pdf", b"PAGE TWO")])), target
    )

    assert result.attachments == ["scan_2.pdf"]
    assert files_in(target) == ["message_body.txt", "scan.pdf", "scan_2.pdf"]
