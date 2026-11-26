"""``report`` and ``load_unit`` give one answer to "is there text here" (bug 104).

``report.has_analysable_text`` used to make its own copy of ``load_unit``'s
test, by name and by file size, and the copy drifted: a document named
``NOTES.MD`` counted for ``report`` and was never read by ``load_unit``, whose
``glob("*.md")`` is case-sensitive; a body whose bytes are not UTF-8 counted
by its size and read as nothing; a directory named ``notes.md`` counted
although ``load_unit`` skips it. Both now ask ``storage.analysable_inputs``.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from email_to_disk.analysis.report import build_report, has_analysable_text
from email_to_disk.archive.storage import (
    BODY_FILENAME,
    UNIT_METADATA_FILENAME,
    ArchiveStorage,
)
from email_to_disk.archive.translation_record import Provenance, format_front_matter

LANGUAGES = ("German",)


def _unit(tmp_path: Path, name: str = "2024-01-15_0930_a_1001") -> Path:
    folder = tmp_path / "2024-01-15" / name
    folder.mkdir(parents=True)
    return folder


def _load(unit_dir: Path):
    return ArchiveStorage(unit_dir.parent, zone="UTC").load_unit(unit_dir, LANGUAGES)


def _translation(source: str, text: str) -> str:
    return (
        format_front_matter(
            Provenance(
                source_file=source,
                source_language="German",
                target_language="French",
                generated_at="2026-09-01T10:00:00",
            )
        )
        + text
    )


def _imported(folder: Path, *documents: str) -> None:
    (folder / UNIT_METADATA_FILENAME).write_text(
        json.dumps({"kind": "document", "documents": list(documents)}), encoding="utf-8"
    )


# ── The two cases the bug names ─────────────────────────────────────────────


def test_a_document_named_in_capitals_is_read_as_the_index_and_import_read_it(tmp_path):
    """``import-files`` records ``NOTES.MD`` as a document, ``convert`` leaves
    it alone as Markdown (``is_pipeline_output`` lowers the suffix) and the
    index reads it as a source; only ``load_unit``'s case-sensitive glob
    dropped it, so the model never saw a document the archive holds.

    id: ADR-0007
    """
    folder = _unit(tmp_path)
    (folder / "NOTES.MD").write_text("Termin am 3. Mai", encoding="utf-8")
    _imported(folder, "NOTES.MD")

    unit = _load(folder)

    assert unit is not None
    assert unit.documents == {"NOTES.MD": "Termin am 3. Mai"}
    assert has_analysable_text(folder, LANGUAGES) is True


def test_a_body_with_no_utf8_in_it_is_not_counted_as_text(tmp_path):
    """The pipeline writes ``message_body.txt`` as UTF-8 itself, so it is
    read as UTF-8 and the bytes that are not are dropped. A body made only of
    such bytes gives the model nothing, and ``report`` now says so instead of
    counting the file's size.

    id: ADR-0007
    """
    folder = _unit(tmp_path)
    (folder / BODY_FILENAME).write_bytes(b"\xe4\xf6\xfc\xdf")

    assert _load(folder) is None
    assert has_analysable_text(folder, LANGUAGES) is False


def test_the_report_counts_both_cases_as_load_unit_does(tmp_path):
    """id: ADR-0007"""
    capitals = _unit(tmp_path, "2024-01-15_0930_a_1001")
    (capitals / "NOTES.MD").write_text("Notiz", encoding="utf-8")
    undecodable = _unit(tmp_path, "2024-01-15_1030_b_1002")
    (undecodable / BODY_FILENAME).write_bytes(b"\xff\xfe\xfd")

    data = build_report([capitals, undecodable])

    assert data.messages_no_analysable_text == 1


# ── The two cannot disagree ─────────────────────────────────────────────────


def _shape(folder: Path, shape: str) -> None:
    body = folder / BODY_FILENAME
    if shape == "empty folder":
        return
    if shape == "body":
        body.write_text("Hallo", encoding="utf-8")
    elif shape == "empty body":
        body.write_bytes(b"")
    elif shape == "whitespace body":
        body.write_text("\n  \n", encoding="utf-8")
    elif shape == "undecodable body":
        body.write_bytes(b"\xe4\xf6")
    elif shape == "partly undecodable body":
        body.write_bytes(b"Gr\xfc\xdfe")
    elif shape == "body is a directory":
        body.mkdir()
    elif shape == "only our summary":
        (folder / "unit_summary.md").write_text("ours", encoding="utf-8")
    elif shape == "sidecar beside its attachment":
        (folder / "scan.pdf").write_bytes(b"%PDF")
        (folder / "scan.pdf.md").write_text("converted", encoding="utf-8")
    elif shape == "lowercase markdown":
        (folder / "notes.md").write_text("Notiz", encoding="utf-8")
    elif shape == "capital markdown":
        (folder / "NOTES.MD").write_text("Notiz", encoding="utf-8")
    elif shape == "mixed-case markdown":
        (folder / "Notes.Md").write_text("Notiz", encoding="utf-8")
    elif shape == "hidden markdown":
        (folder / ".notes.md").write_text("Notiz", encoding="utf-8")
    elif shape == "empty markdown":
        (folder / "notes.md").write_bytes(b"")
    elif shape == "undecodable markdown":
        (folder / "notes.md").write_bytes(b"\xe4\xf6")
    elif shape == "directory named like markdown":
        (folder / "notes.md").mkdir()
    elif shape == "translation by configured language":
        (folder / "notes_German.md").write_text("Notiz", encoding="utf-8")
    elif shape == "translation by its record":
        (folder / "notes_French.md").write_text(
            _translation("notes.md", "Note"), encoding="utf-8"
        )
    elif shape == "capital translation by its record":
        (folder / "NOTES_FR.MD").write_text(
            _translation("NOTES.MD", "Note"), encoding="utf-8"
        )
    elif shape == "imported file named like our summary":
        (folder / "unit_summary.md").write_text("theirs", encoding="utf-8")
        _imported(folder, "unit_summary.md")
    elif shape == "imported file carrying a translation record":
        (folder / "notes_French.md").write_text(
            _translation("notes.md", "Note"), encoding="utf-8"
        )
        _imported(folder, "notes_French.md")
    elif shape == "plain text file only":
        (folder / "notes.txt").write_text("Notiz", encoding="utf-8")
    else:  # pragma: no cover - a typo in the list below
        raise AssertionError(shape)


SHAPES = [
    "empty folder",
    "body",
    "empty body",
    "whitespace body",
    "undecodable body",
    "partly undecodable body",
    "body is a directory",
    "only our summary",
    "sidecar beside its attachment",
    "lowercase markdown",
    "capital markdown",
    "mixed-case markdown",
    "hidden markdown",
    "empty markdown",
    "undecodable markdown",
    "directory named like markdown",
    "translation by configured language",
    "translation by its record",
    "capital translation by its record",
    "imported file named like our summary",
    "imported file carrying a translation record",
    "plain text file only",
]


@pytest.mark.parametrize("shape", SHAPES)
def test_report_and_load_unit_agree(tmp_path, shape):
    """id: ADR-0007"""
    folder = _unit(tmp_path)
    _shape(folder, shape)

    assert has_analysable_text(folder, LANGUAGES) is (_load(folder) is not None)


@pytest.mark.parametrize(
    "shape, documents",
    [
        ("lowercase markdown", {"notes.md": "Notiz"}),
        ("hidden markdown", {".notes.md": "Notiz"}),
        ("empty markdown", {"notes.md": ""}),
        # Bug 138 (module 7): read through text_decoding, not stripped to "".
        ("undecodable markdown", {"notes.md": "äö"}),
        ("sidecar beside its attachment", {"scan.pdf.md": "converted"}),
        ("imported file named like our summary", {"unit_summary.md": "theirs"}),
    ],
)
def test_what_load_unit_already_read_is_unchanged(tmp_path, shape, documents):
    """The fix moves the test, not the reading: every shape on which the two
    already agreed loads exactly what it loaded before.

    id: ADR-0007
    """
    folder = _unit(tmp_path)
    _shape(folder, shape)

    unit = _load(folder)

    assert unit is not None
    assert unit.documents == documents
    assert unit.body_text == ""


@pytest.mark.parametrize(
    "shape, body",
    [
        ("body", "Hallo"),
        ("whitespace body", "\n  \n"),
        ("partly undecodable body", "Gre"),
    ],
)
def test_the_body_is_read_as_before(tmp_path, shape, body):
    """id: ADR-0007"""
    folder = _unit(tmp_path)
    _shape(folder, shape)

    unit = _load(folder)

    assert unit is not None
    assert unit.body_text == body


def test_documents_keep_their_order_with_a_capital_name_among_them(tmp_path):
    """id: ADR-0007"""
    folder = _unit(tmp_path)
    for name in ("b.md", "C.MD", "a.md"):
        (folder / name).write_text(name, encoding="utf-8")

    assert list(_load(folder).documents) == ["C.MD", "a.md", "b.md"]
