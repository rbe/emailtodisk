"""``corpus report`` names what imports before wave 102 left, and changes nothing."""

from __future__ import annotations

import json
from pathlib import Path
import time

from email_to_disk.analysis.report import build_report, render_json, render_text
from email_to_disk.archive.leftovers import Leftovers, scan_unit
from email_to_disk.archive.identity import identity_for_documents
from email_to_disk.archive.storage import UNIT_METADATA_FILENAME, ArchiveStorage

PDF_A = b"%PDF-1.4 first scan"
PDF_B = b"%PDF-1.4 a different scan"


def unit(root: Path, name: str, metadata: dict, files: dict[str, bytes]) -> Path:
    folder = root / "2024-01" / name
    folder.mkdir(parents=True)
    for filename, payload in files.items():
        (folder / filename).write_bytes(
            payload.encode() if isinstance(payload, str) else payload
        )
    (folder / UNIT_METADATA_FILENAME).write_text(json.dumps(metadata), encoding="utf-8")
    return folder


def report(root: Path):
    return build_report(
        ArchiveStorage(root).list_unit_dirs(), archive_root=root
    ).leftovers


def snapshot(root: Path) -> dict[str, bytes]:
    return {str(p): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_reexport_copies_are_named_by_content_and_a_different_file_is_not(tmp_path):
    """id: ADR-0007"""
    unit(
        tmp_path,
        "m_one",
        {"kind": "mail"},
        {
            "scan.pdf": PDF_A,
            "scan_2.pdf": PDF_A,
            "scan_3.pdf": PDF_A,
            "rechnung.pdf": PDF_A,
            "rechnung_2.pdf": PDF_B,
            "message_body.txt": "hello",
        },
    )
    found = report(tmp_path)
    assert sorted(found.reexport_copies) == [
        ("2024-01/m_one/scan_2.pdf", "2024-01/m_one/scan.pdf"),
        ("2024-01/m_one/scan_3.pdf", "2024-01/m_one/scan.pdf"),
    ]
    assert not (found.chat_outside or found.would_fork or found.fork_cannot_tell)


def test_a_number_in_a_file_name_is_not_a_copy_count(tmp_path):
    # A date or timestamp ending a name once made the scan build a list as long as
    # the number (tens of GB for ``x_999999999999``): cost follows the folder, not the name.
    """id: ADR-0007"""
    folder = unit(
        tmp_path,
        "m_dates",
        {"kind": "mail"},
        {
            "Rechnung_20240115.pdf": PDF_A,
            "Rechnung.pdf": PDF_A,
            "x_999999999999.pdf": PDF_A,
            "IMG_20231231_235959.jpg": PDF_A,
            "x.pdf": PDF_B,
            "x_2.pdf": PDF_A,
        },
    )
    started = time.monotonic()
    found = Leftovers()
    scan_unit(folder, {"kind": "mail"}, tmp_path, found)
    assert time.monotonic() - started < 5
    # Those whose earlier file really has the same bytes are still named.
    assert sorted(found.reexport_copies) == [
        ("2024-01/m_dates/Rechnung_20240115.pdf", "2024-01/m_dates/Rechnung.pdf"),
        ("2024-01/m_dates/x_999999999999.pdf", "2024-01/m_dates/x_2.pdf"),
    ]


def test_a_numbered_copy_is_compared_against_the_earlier_numbered_files_only(tmp_path):
    """id: ADR-0007"""
    unit(
        tmp_path,
        "m_chain",
        {"kind": "mail"},
        {
            "a_2.pdf": PDF_A,
            "a_3.pdf": PDF_A,
            "a_02.pdf": PDF_B,
            "a_10.pdf": PDF_B,
            "b.pdf": PDF_A,
            "b_2.pdf": PDF_A,
            "b_3.pdf": PDF_B,
            "b_4.pdf": PDF_B,
            "c_2.pdf": PDF_A,
            "c_1.pdf": PDF_A,
        },
    )
    assert sorted(report(tmp_path).reexport_copies) == [
        ("2024-01/m_chain/a_3.pdf", "2024-01/m_chain/a_2.pdf"),
        ("2024-01/m_chain/b_2.pdf", "2024-01/m_chain/b.pdf"),
        ("2024-01/m_chain/b_4.pdf", "2024-01/m_chain/b_3.pdf"),
    ]


def test_a_clean_mail_unit_reports_nothing(tmp_path):
    """id: ADR-0007"""
    unit(tmp_path, "m_clean", {"kind": "mail"}, {"a.pdf": PDF_A, "b_2.pdf": PDF_B})
    found = report(tmp_path)
    assert not found.found
    assert "Left by imports" not in render_text(
        build_report(ArchiveStorage(tmp_path).list_unit_dirs(), archive_root=tmp_path)
    )


def _chat(root: Path, export: Path, name: str, reference: str, copied: str) -> Path:
    return unit(
        root,
        name,
        {
            "kind": "chat",
            "platform": "whatsapp",
            "source_path": str(export),
            "documents": ["message_body.txt", copied],
        },
        {"message_body.txt": f"Anna: look <attached: {reference}>", copied: b"x"},
    )


def test_chat_file_from_outside_the_export_is_named_and_an_inside_one_is_not(tmp_path):
    """id: ADR-0007"""
    export = tmp_path / "export"
    export.mkdir()
    (export / "IMG-1.jpg").write_bytes(b"x")
    archive = tmp_path / "archive"
    _chat(archive, export, "c_out", "../secret/passwd.txt", "passwd.txt")
    _chat(archive, export, "c_abs", "/etc/hosts", "hosts")
    _chat(archive, export, "c_in", "IMG-1.jpg", "IMG-1.jpg")
    found = report(archive)
    assert sorted(found.chat_outside) == [
        ("2024-01/c_abs", "2024-01/c_abs/hosts"),
        ("2024-01/c_out", "2024-01/c_out/passwd.txt"),
    ]
    assert found.chat_cannot_tell == []


def test_chat_file_no_body_reference_accounts_for_is_cannot_tell(tmp_path):
    """id: ADR-0007"""
    unit(
        tmp_path,
        "c_tg",
        {
            "kind": "chat",
            "platform": "telegram",
            "source_path": str(tmp_path / "gone"),
            "documents": ["message_body.txt", "photo_1.jpg"],
        },
        {"message_body.txt": "Anna: [photo]", "photo_1.jpg": b"x"},
    )
    found = report(tmp_path)
    assert found.chat_cannot_tell == ["2024-01/c_tg"]
    assert found.chat_outside == []


def _document(
    root: Path, name: str, source: Path | None, documents: list[str], digests: dict
) -> None:
    unit(
        root,
        name,
        {
            "kind": "document",
            "source_path": str(source) if source else "",
            "documents": documents,
            "document_digests": digests,
            "message_identity": identity_for_documents(digests),
        },
        {d: b"x" for d in documents},
    )


def test_document_units_a_reimport_would_fork(tmp_path):
    """id: ADR-0007"""
    archive = tmp_path / "archive"
    clean = tmp_path / "src" / "clean"
    clean.mkdir(parents=True)
    (clean / "a.pdf").write_bytes(b"a")
    hidden = tmp_path / "src" / "hidden"
    (hidden / ".git").mkdir(parents=True)
    (hidden / "a.pdf").write_bytes(b"a")
    (hidden / ".git" / "config").write_bytes(b"c")
    _document(archive, "d_clean", clean, ["a.pdf"], {"a.pdf": "d1"})
    _document(
        archive,
        "d_hidden",
        hidden,
        ["a.pdf", "config"],
        {"a.pdf": "d1", "config": "d2"},
    )
    # Two files of one name were collapsed into one digest entry.
    _document(
        archive,
        "d_twice",
        tmp_path / "src" / "gone",
        ["x.pdf", "x_2.pdf"],
        {"x.pdf": "d3"},
    )
    # A single-file import, and one whose source is gone and which cannot be judged.
    single = tmp_path / "src" / "one.pdf"
    single.write_bytes(b"a")
    _document(archive, "d_single", single, ["one.pdf"], {"one.pdf": "d4"})
    _document(
        archive,
        "d_gone",
        tmp_path / "src" / "missing",
        ["p.pdf", "q.pdf"],
        {"p.pdf": "d5", "q.pdf": "d6"},
    )
    found = report(archive)
    assert sorted(unit_ for unit_, _ in found.would_fork) == [
        "2024-01/d_hidden",
        "2024-01/d_twice",
    ]
    assert found.fork_cannot_tell == ["2024-01/d_gone"]


def test_report_text_and_json_name_the_leftovers_and_write_nothing(tmp_path):
    """id: ADR-0007"""
    unit(tmp_path, "m_one", {"kind": "mail"}, {"scan.pdf": PDF_A, "scan_2.pdf": PDF_A})
    before = snapshot(tmp_path)
    data = build_report(
        ArchiveStorage(tmp_path).list_unit_dirs(), archive_root=tmp_path
    )
    text = render_text(data)
    assert "2024-01/m_one/scan_2.pdf  (same bytes as 2024-01/m_one/scan.pdf)" in text
    assert "deleting them is your call" in text
    assert str(tmp_path) not in text
    payload = render_json(data)["leftovers"]
    assert payload["reexport_copies"] == [
        {"copy": "2024-01/m_one/scan_2.pdf", "equals": "2024-01/m_one/scan.pdf"}
    ]
    assert snapshot(tmp_path) == before


def test_a_long_cannot_tell_list_names_ten_and_counts_the_rest():
    """An archive whose sources moved can hold thousands; the text names a few, --json all.

    id: ADR-0007
    """
    from email_to_disk.analysis.report import CANNOT_TELL_SHOWN, _first_few

    units = [f"files/2024/unit_{i:02d}" for i in range(CANNOT_TELL_SHOWN + 2)]
    lines = _first_few(units)
    assert lines[:CANNOT_TELL_SHOWN] == [f"  {u}" for u in units[:CANNOT_TELL_SHOWN]]
    assert lines[-1] == "  … and 2 more (all of them in report --json)"
    assert _first_few(units[:3]) == [f"  {u}" for u in units[:3]]
