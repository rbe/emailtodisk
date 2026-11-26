"""The index and the stages agree on which Markdown is read (module 7).

``index/build.py``'s ``_document_role`` kept its own copy of the rule that
``analysable_inputs`` owns since bug 104. It now calls the same rule,
``storage.is_markdown_input``; this file pins that the two give the same answer
over the names that once split them, ``.MD`` and a sidecar included.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from email_to_disk.archive import storage
from email_to_disk.archive.provenance import (
    SIDECAR_MANIFEST_NAME,
    SidecarRecord,
    render_manifest,
    written_sidecars,
)
from email_to_disk.archive.storage import (
    BODY_FILENAME,
    UNIT_METADATA_FILENAME,
    analysable_inputs,
)
from email_to_disk.archive.translation_record import Provenance, format_front_matter
from email_to_disk.index import build
from email_to_disk.index.build import (
    ROLE_GENERATED,
    _document_role,
    recorded_input_names,
)


def test_the_index_asks_the_rule_the_stages_ask():
    """One rule, not two copies: the index imports the stages' predicate.

    id: ADR-0012
    """
    assert build.is_markdown_input is storage.is_markdown_input


def _folds_case(directory: Path) -> bool:
    probe = directory / "case_probe.md"
    probe.write_text("x", encoding="utf-8")
    try:
        return (directory / "CASE_PROBE.MD").exists()
    finally:
        probe.unlink()


def _translation(source: str) -> str:
    record = Provenance(
        source_file=source,
        source_language="English",
        target_language="German",
        generated_at="2024-01-01T00:00:00+00:00",
    )
    return format_front_matter(record) + "übersetzt\n"


def _unit(tmp_path: Path, files: dict[str, str], metadata: dict) -> Path:
    unit = tmp_path / "2024-01-15_0930_a_1001"
    unit.mkdir()
    for name, text in files.items():
        (unit / name).write_text(text, encoding="utf-8")
    (unit / UNIT_METADATA_FILENAME).write_text(json.dumps(metadata), encoding="utf-8")
    return unit


def _agree(
    unit: Path, metadata: dict, translation_languages=("German",)
) -> dict[str, tuple[bool, bool]]:
    """``name -> (read by the stages, read according to the index)`` for every candidate file."""
    read = set(dict(analysable_inputs(unit, translation_languages, metadata)))
    names = sorted(p.name for p in unit.iterdir() if p.is_file())
    recorded = frozenset(written_sidecars(unit))
    # What build.py's two callers and unit_view pass as the declared inputs.
    declared = recorded_input_names(metadata)
    verdicts: dict[str, tuple[bool, bool]] = {}
    for name in names:
        if not (name.lower().endswith(".md") or name == BODY_FILENAME):
            continue
        role = _document_role(
            name,
            recorded_sidecars=recorded,
            declared_inputs=declared,
            sibling_names=names,
            translation_languages=tuple(translation_languages),
            unit_dir=unit,
        )
        verdicts[name] = (name in read, role != ROLE_GENERATED)
    return verdicts


def test_index_and_stages_agree_over_the_table_of_names(tmp_path):
    """id: ADR-0012"""
    if _folds_case(tmp_path):
        pytest.skip(
            "this filesystem folds case: NOTES.md and NOTES.MD cannot both exist"
        )
    files = {
        BODY_FILENAME: "the body",
        "NOTES.md": "notes in lower-case suffix",
        "NOTES.MD": "notes in upper-case suffix",
        "x.pdf.md": "extracted text",
        "x.MD": "an upper-case Markdown input",
        "unit_summary.md": "# ours",
        "summary_2021.md": "an imported document named like ours",
        "NOTES_German.md": _translation("NOTES.md"),
        "letter.md": _translation("elsewhere.md"),
    }
    unit = _unit(
        tmp_path,
        files,
        {
            "kind": "directory",
            "documents": ["NOTES.md", "NOTES.MD", "x.MD", "summary_2021.md"],
        },
    )
    (unit / "x.pdf").write_bytes(b"%PDF-")
    (unit / SIDECAR_MANIFEST_NAME).write_text(
        render_manifest({"x.pdf.md": SidecarRecord(source_file="x.pdf")}),
        encoding="utf-8",
    )

    verdicts = _agree(
        unit,
        {
            "kind": "directory",
            "documents": ["NOTES.md", "NOTES.MD", "x.MD", "summary_2021.md"],
        },
    )

    disagreements = {name: v for name, v in verdicts.items() if v[0] != v[1]}
    assert disagreements == {}
    read = {name for name, (stages, _index) in verdicts.items() if stages}
    assert read == {
        BODY_FILENAME,
        "NOTES.md",
        "NOTES.MD",
        "x.pdf.md",
        "x.MD",
        "summary_2021.md",
    }


def test_a_mail_unit_without_records_agrees_too(tmp_path):
    """No ``documents`` list: the names alone decide, for both.

    id: ADR-0012
    """
    files = {
        BODY_FILENAME: "the body",
        "Bericht.pdf.md": "extracted",
        "README.MD": "an unrecorded Markdown file",
        "email_summary.md": "# an older summary of ours",
        "Bericht.pdf_German.md": _translation("Bericht.pdf.md"),
    }
    unit = _unit(tmp_path, files, {"kind": "mail"})
    (unit / "Bericht.pdf").write_bytes(b"%PDF-")

    verdicts = _agree(unit, {"kind": "mail"})

    assert {name: v for name, v in verdicts.items() if v[0] != v[1]} == {}
    assert not verdicts["email_summary.md"][0]
    assert not verdicts["Bericht.pdf_German.md"][0]


def test_a_mail_attachment_named_like_our_output_agrees(tmp_path):
    """Once the index declared only ``documents``: an attachment named like our output was read
    by the stages and called generated by the index, so search never saw it.

    id: ADR-0012
    """
    files = {BODY_FILENAME: "the body", "summary_2021.md": "an attached document"}
    metadata = {"kind": "mail", "attachments": ["summary_2021.md"]}
    unit = _unit(tmp_path, files, metadata)

    verdicts = _agree(unit, metadata)

    assert verdicts["summary_2021.md"] == (True, True)
