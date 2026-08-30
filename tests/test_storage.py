"""Sidecar naming, attachment discovery, and conversion-history persistence.

Everything runs against ``tmp_path``. No network, no real mailbox.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest import mock

import pytest

from email_to_disk.convert import run_extraction
from email_to_disk.settings import PipelineSettings
from email_to_disk.archive.provenance import (
    SIDECAR_MANIFEST_NAME,
    SidecarRecord,
    render_manifest,
)
from email_to_disk.archive.storage import (
    LEGACY_UNIT_METADATA_FILENAME,
    UnitKind,
    UNIT_METADATA_FILENAME,
    BODY_FILENAME,
    CONVERSION_HISTORY_SCHEMA_VERSION,
    HISTORY_FILENAME,
    LEGACY_HISTORY_FILENAME,
    ConversionHistory,
    ConversionRecord,
    ArchiveStorage,
    is_generated_markdown,
    is_pipeline_output,
)
import pytest

from tests.fixtures.documents import make_docx, make_text_pdf, make_txt


def make_settings(tmp_path: Path, **overrides) -> PipelineSettings:
    layer = {"output_dir": tmp_path}
    layer.update(overrides)
    return PipelineSettings.resolve(config_file=None, env={}, overrides=layer)


# ---------------------------------------------------------------------------
# Sidecar naming
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "attachment,expected",
    [
        ("report.pdf", "report.pdf.md"),
        ("report.docx", "report.docx.md"),
        ("scan.tiff", "scan.tiff.md"),
        ("no_suffix", "no_suffix.md"),
        ("archive.tar.gz", "archive.tar.gz.md"),
    ],
)
def test_sidecar_path_appends_rather_than_replaces(attachment, expected):
    assert ArchiveStorage.sidecar_path_for(Path("/mailbox") / attachment).name == expected


def test_legacy_sidecar_path_is_the_old_replacing_form():
    assert ArchiveStorage.legacy_sidecar_path_for(Path("/m/report.pdf")).name == "report.md"


def test_get_md_path_for_pdf_alias_uses_the_new_rule():
    assert ArchiveStorage.get_md_path_for_pdf(Path("/m/report.pdf")).name == "report.pdf.md"


def test_same_stem_different_formats_no_longer_collide(tmp_path):
    """The bug this fix exists for: report.pdf and report.docx both became report.md."""
    unit_dir = tmp_path / "2024-01" / "2024-01-05_0900_Subject_7"
    unit_dir.mkdir(parents=True)
    (unit_dir / "report.pdf").write_bytes(make_text_pdf("PDF body MARKER-0001"))
    (unit_dir / "report.docx").write_bytes(make_docx(["DOCX body MARKER-0002"]))

    pdf_sidecar = ArchiveStorage.sidecar_path_for(unit_dir / "report.pdf")
    docx_sidecar = ArchiveStorage.sidecar_path_for(unit_dir / "report.docx")
    assert pdf_sidecar != docx_sidecar

    history = run_extraction(make_settings(tmp_path))

    assert history.converted == 2
    assert pdf_sidecar.exists() and pdf_sidecar.stat().st_size > 0
    assert docx_sidecar.exists() and docx_sidecar.stat().st_size > 0
    assert "MARKER-0001" in pdf_sidecar.read_text(encoding="utf-8")
    assert "MARKER-0002" in docx_sidecar.read_text(encoding="utf-8")
    assert {p.name for p in unit_dir.glob("*.md")} == {"report.pdf.md", "report.docx.md"}


# ---------------------------------------------------------------------------
# Legacy sidecar compatibility
# ---------------------------------------------------------------------------


def test_existing_sidecar_prefers_the_new_name(tmp_path):
    attachment = tmp_path / "report.pdf"
    attachment.write_bytes(make_text_pdf())
    (tmp_path / "report.md").write_text("legacy", encoding="utf-8")
    (tmp_path / "report.pdf.md").write_text("current", encoding="utf-8")

    assert ArchiveStorage.existing_sidecar_for(attachment).name == "report.pdf.md"


def test_existing_sidecar_falls_back_to_the_legacy_name(tmp_path):
    attachment = tmp_path / "report.pdf"
    attachment.write_bytes(make_text_pdf())
    (tmp_path / "report.md").write_text("legacy", encoding="utf-8")

    assert ArchiveStorage.existing_sidecar_for(attachment).name == "report.md"


def test_existing_sidecar_ignores_empty_files(tmp_path):
    attachment = tmp_path / "report.pdf"
    attachment.write_bytes(make_text_pdf())
    (tmp_path / "report.pdf.md").write_text("", encoding="utf-8")
    (tmp_path / "report.md").write_text("", encoding="utf-8")

    assert ArchiveStorage.existing_sidecar_for(attachment) is None


def test_existing_sidecar_is_none_when_nothing_is_converted(tmp_path):
    attachment = tmp_path / "report.pdf"
    attachment.write_bytes(make_text_pdf())
    assert ArchiveStorage.existing_sidecar_for(attachment) is None


def test_legacy_archive_is_not_reconverted_or_renamed(tmp_path, monkeypatch):
    from email_to_disk.convert import pdf as pdf_mod

    def fail(*_args, **_kwargs):
        raise AssertionError("a legacy archive must not be re-OCR'd")

    monkeypatch.setattr(pdf_mod, "convert_from_path", fail)

    unit_dir = tmp_path / "2023-05" / "2023-05-02_1015_Old_1"
    unit_dir.mkdir(parents=True)
    (unit_dir / "scan.pdf").write_bytes(make_text_pdf())
    legacy = unit_dir / "scan.md"
    legacy.write_text("text extracted by an older version", encoding="utf-8")

    history = run_extraction(make_settings(tmp_path))

    assert history.skipped == 1
    assert history.converted == 0
    assert legacy.exists()
    assert legacy.read_text(encoding="utf-8") == "text extracted by an older version"
    assert not (unit_dir / "scan.pdf.md").exists()
    assert history.records[0].sidecar_path.endswith("scan.md")


# ---------------------------------------------------------------------------
# Attachment discovery
# ---------------------------------------------------------------------------


def build_mailbox(tmp_path: Path) -> Path:
    unit_dir = tmp_path / "2024-03" / "2024-03-11_1400_Subject_99"
    unit_dir.mkdir(parents=True)

    # Real attachments.
    (unit_dir / "report.pdf").write_bytes(make_text_pdf())
    (unit_dir / "letter.docx").write_bytes(make_docx(["Body"]))
    (unit_dir / "notes.txt").write_bytes(make_txt("Notes"))
    (unit_dir / "attachment.html").write_bytes(b"<p>hi</p>")
    (unit_dir / "scan.png").write_bytes(b"\x89PNG\r\n\x1a\n")

    # Pipeline outputs, which must never be treated as inputs.
    (unit_dir / "report.pdf.md").write_text("sidecar", encoding="utf-8")
    (unit_dir / "letter.md").write_text("legacy sidecar", encoding="utf-8")
    (unit_dir / "summary.md").write_text("summary", encoding="utf-8")
    (unit_dir / "email.eml").write_text("raw", encoding="utf-8")
    (unit_dir / "message_body.txt").write_text("body", encoding="utf-8")
    (unit_dir / "message_body.html").write_text("<p>body</p>", encoding="utf-8")
    (unit_dir / UNIT_METADATA_FILENAME).write_text("{}", encoding="utf-8")
    (tmp_path / "export_state.json").write_text("{}", encoding="utf-8")
    (tmp_path / HISTORY_FILENAME).write_text("{}", encoding="utf-8")
    (tmp_path / LEGACY_HISTORY_FILENAME).write_text("{}", encoding="utf-8")
    (tmp_path / "MASTER_TIMELINE.md").write_text("timeline", encoding="utf-8")
    (unit_dir / ".DS_Store").write_bytes(b"junk")
    return unit_dir


def test_find_convertible_attachments_includes_every_supported_format(tmp_path):
    build_mailbox(tmp_path)
    found = {p.name for p in ArchiveStorage(tmp_path).find_convertible_attachments()}
    assert found == {"report.pdf", "letter.docx", "notes.txt", "attachment.html", "scan.png"}


def test_find_convertible_attachments_excludes_pipeline_outputs(tmp_path):
    build_mailbox(tmp_path)
    found = {p.name for p in ArchiveStorage(tmp_path).find_convertible_attachments()}
    for excluded in (
        "report.pdf.md",
        "letter.md",
        "summary.md",
        "MASTER_TIMELINE.md",
        "email.eml",
        "message_body.txt",
        "message_body.html",
        UNIT_METADATA_FILENAME,
        "export_state.json",
        HISTORY_FILENAME,
        LEGACY_HISTORY_FILENAME,
        ".DS_Store",
    ):
        assert excluded not in found


def test_find_convertible_attachments_honours_an_explicit_suffix_set(tmp_path):
    build_mailbox(tmp_path)
    found = ArchiveStorage(tmp_path).find_convertible_attachments({".pdf", ".DOCX"})
    assert {p.name for p in found} == {"report.pdf", "letter.docx"}


def test_find_convertible_attachments_skips_directories(tmp_path):
    (tmp_path / "weird.pdf").mkdir()
    assert ArchiveStorage(tmp_path).find_convertible_attachments() == []


def test_find_pdf_attachments_alias_returns_only_pdfs(tmp_path):
    build_mailbox(tmp_path)
    found = ArchiveStorage(tmp_path).find_pdf_attachments()
    assert [p.name for p in found] == ["report.pdf"]


def test_unconverted_attachments_respect_both_sidecar_names(tmp_path):
    unit_dir = build_mailbox(tmp_path)
    storage = ArchiveStorage(tmp_path)
    unconverted = {p.name for p in storage.get_unconverted_or_failed_attachments()}

    # report.pdf has a new-style sidecar, letter.docx a legacy one.
    assert "report.pdf" not in unconverted
    assert "letter.docx" not in unconverted
    assert unconverted == {"notes.txt", "attachment.html", "scan.png"}
    assert (unit_dir / "letter.md").exists()


def test_unconverted_pdfs_alias(tmp_path):
    build_mailbox(tmp_path)
    assert ArchiveStorage(tmp_path).get_unconverted_or_failed_pdfs() == []


@pytest.mark.parametrize(
    "name,expected",
    [
        ("report.pdf", False),
        ("notes.txt", False),
        ("message_body.txt", True),
        ("report.pdf.md", True),
        ("anything.md", True),
        ("state.json", True),
        ("mail.eml", True),
        (".hidden", True),
        ("export_state.json.tmp", True),
    ],
)
def test_is_pipeline_output(name, expected):
    assert is_pipeline_output(Path("/mailbox/2024-01/x") / name) is expected


def test_resolve_full_path_and_alias(tmp_path):
    storage = ArchiveStorage(tmp_path)
    assert storage.resolve_full_path("2024-01/a.pdf") == (tmp_path / "2024-01/a.pdf").resolve()
    absolute = str((tmp_path / "abs.pdf").resolve())
    assert storage.resolve_full_path(absolute) == Path(absolute)
    assert storage.resolve_full_pdf_path("2024-01/a.pdf") == storage.resolve_full_path("2024-01/a.pdf")


# ---------------------------------------------------------------------------
# Conversion history
# ---------------------------------------------------------------------------


LEGACY_HISTORY = {
    "last_run": "2024-02-01T10:00:00",
    "total_found": 2,
    "converted": 1,
    "skipped": 0,
    "failed": 1,
    "records": [
        {
            "pdf_path": "/mailbox/2024-01/a/report.pdf",
            "md_path": "/mailbox/2024-01/a/report.md",
            "status": "converted",
            "timestamp": "2024-02-01T10:00:00",
            "error_message": None,
        },
        {
            "pdf_path": "/mailbox/2024-01/a/broken.pdf",
            "md_path": "/mailbox/2024-01/a/broken.md",
            "status": "failed",
            "timestamp": "2024-02-01T10:00:01",
            "error_message": "OCR Error: boom",
        },
    ],
}


def test_history_migrates_from_the_legacy_file(tmp_path, capsys):
    storage = ArchiveStorage(tmp_path)
    storage.legacy_history_file.write_text(json.dumps(LEGACY_HISTORY), encoding="utf-8")

    history = storage.load_history()

    assert history.total_found == 2
    assert history.converted == 1
    assert history.failed == 1
    assert [r.source_path for r in history.records] == [
        "/mailbox/2024-01/a/report.pdf",
        "/mailbox/2024-01/a/broken.pdf",
    ]
    assert history.records[0].sidecar_path == "/mailbox/2024-01/a/report.md"
    assert history.records[1].error_message == "OCR Error: boom"

    # The new file now exists and the old one is kept as a backup.
    assert storage.history_file.exists()
    assert storage.legacy_history_file.exists()
    written = json.loads(storage.history_file.read_text(encoding="utf-8"))
    assert written["schema_version"] == CONVERSION_HISTORY_SCHEMA_VERSION
    assert [r["source_path"] for r in written["records"]] == [
        "/mailbox/2024-01/a/report.pdf",
        "/mailbox/2024-01/a/broken.pdf",
    ]

    out = capsys.readouterr().out
    assert LEGACY_HISTORY_FILENAME in out and HISTORY_FILENAME in out
    assert "backup" in out


def test_migration_happens_once_and_the_new_file_then_wins(tmp_path):
    storage = ArchiveStorage(tmp_path)
    storage.legacy_history_file.write_text(json.dumps(LEGACY_HISTORY), encoding="utf-8")
    storage.load_history()

    storage.legacy_history_file.write_text(
        json.dumps({**LEGACY_HISTORY, "total_found": 999}), encoding="utf-8"
    )
    assert storage.load_history().total_found == 2


def test_history_round_trips_provenance(tmp_path):
    storage = ArchiveStorage(tmp_path)
    history = ConversionHistory(
        total_found=1,
        converted=1,
        records=[
            ConversionRecord(
                source_path="/m/scan.pdf",
                sidecar_path="/m/scan.pdf.md",
                status="converted",
                timestamp="2024-05-05T00:00:00",
                extractor="pdf",
                used_ocr=True,
                page_count=4,
            )
        ],
    )
    storage.save_history(history)

    reloaded = storage.load_history()
    assert reloaded.schema_version == CONVERSION_HISTORY_SCHEMA_VERSION
    assert reloaded.records[0].extractor == "pdf"
    assert reloaded.records[0].used_ocr is True
    assert reloaded.records[0].page_count == 4
    assert reloaded.counts_by_extractor() == {
        "pdf": {"converted": 1, "skipped": 0, "failed": 0, "ocr": 1}
    }


def test_history_falls_back_to_a_disk_scan(tmp_path):
    unit_dir = tmp_path / "2024-04" / "2024-04-01_0800_S_3"
    unit_dir.mkdir(parents=True)
    (unit_dir / "done.pdf").write_bytes(make_text_pdf())
    (unit_dir / "done.pdf.md").write_text("converted already", encoding="utf-8")
    (unit_dir / "todo.pdf").write_bytes(make_text_pdf())

    history = ArchiveStorage(tmp_path).load_history()

    assert history.last_run == "Dynamic Disk Scan"
    assert history.total_found == 2
    assert history.converted == 1
    assert history.failed == 1


def test_unparseable_history_falls_back_without_raising(tmp_path, capsys):
    storage = ArchiveStorage(tmp_path)
    storage.history_file.write_text("{not json", encoding="utf-8")

    history = storage.load_history()
    assert history.last_run == "Dynamic Disk Scan"
    assert "Failed to parse" in capsys.readouterr().out


def test_save_pdf_history_alias_writes_the_new_file(tmp_path):
    storage = ArchiveStorage(tmp_path)
    storage.save_pdf_history(ConversionHistory(total_found=3))

    assert storage.history_file.name == HISTORY_FILENAME
    assert not storage.legacy_history_file.exists()
    assert storage.load_pdf_history().total_found == 3


def test_conversion_record_legacy_property_reads():
    rec = ConversionRecord(
        source_path="/m/a.pdf",
        sidecar_path="/m/a.pdf.md",
        status="converted",
        timestamp="now",
    )
    assert rec.pdf_path == "/m/a.pdf"
    assert rec.md_path == "/m/a.pdf.md"


def test_conversion_record_from_dict_accepts_both_shapes():
    legacy = ConversionRecord.from_dict(
        {"pdf_path": "/m/a.pdf", "md_path": "/m/a.md", "status": "converted", "timestamp": "t"}
    )
    current = ConversionRecord.from_dict(
        {
            "source_path": "/m/a.pdf",
            "sidecar_path": "/m/a.pdf.md",
            "status": "converted",
            "timestamp": "t",
            "extractor": "pdf",
            "used_ocr": True,
        }
    )
    assert legacy.source_path == "/m/a.pdf" and legacy.sidecar_path == "/m/a.md"
    assert legacy.extractor is None and legacy.used_ocr is False
    assert current.extractor == "pdf" and current.used_ocr is True


def test_run_extraction_writes_the_new_history_file(tmp_path):
    (tmp_path / "report.pdf").write_bytes(make_text_pdf())
    run_extraction(make_settings(tmp_path))

    assert (tmp_path / HISTORY_FILENAME).exists()
    assert not (tmp_path / LEGACY_HISTORY_FILENAME).exists()
    data = json.loads((tmp_path / HISTORY_FILENAME).read_text(encoding="utf-8"))
    assert data["schema_version"] == CONVERSION_HISTORY_SCHEMA_VERSION
    assert data["records"][0]["extractor"] == "pdf"


# ---------------------------------------------------------------------------
# Sidecars that belong to a real attachment are inputs, never derived output
# ---------------------------------------------------------------------------


def email_dir_with(tmp_path: Path, files: dict[str, str]) -> tuple[ArchiveStorage, Path]:
    root = tmp_path / "mailbox"
    unit_dir = root / "2025-03" / "2025-03-03_1000_Betreff_1"
    unit_dir.mkdir(parents=True)
    for name, content in files.items():
        (unit_dir / name).write_text(content, encoding="utf-8")
    return ArchiveStorage(root), unit_dir


def test_both_sidecars_of_a_name_collision_are_analysed(tmp_path):
    # The exporter itself creates this: a second same-named attachment becomes
    # Rechnung_2.pdf, and its sidecar was then read as a "translation" of
    # Rechnung.md and silently dropped - two invoices reduced to one.
    storage, unit_dir = email_dir_with(
        tmp_path,
        {
            "message_body.txt": "Text",
            "Rechnung.pdf": "x",
            "Rechnung.md": "ERSTE RECHNUNG",
            "Rechnung_2.pdf": "y",
            "Rechnung_2.md": "ZWEITE RECHNUNG",
        },
    )

    ctx = storage.load_unit(unit_dir)

    assert sorted(ctx.documents) == ["Rechnung.md", "Rechnung_2.md"]


def test_attachments_whose_names_differ_by_a_suffix_are_both_analysed(tmp_path):
    storage, unit_dir = email_dir_with(
        tmp_path,
        {
            "message_body.txt": "Text",
            "Angebot.pdf": "x",
            "Angebot.md": "ANGEBOT A",
            "Angebot_final.pdf": "y",
            "Angebot_final.md": "ANGEBOT B",
        },
    )

    ctx = storage.load_unit(unit_dir)

    assert sorted(ctx.documents) == ["Angebot.md", "Angebot_final.md"]


def test_an_attachment_named_after_a_language_is_not_taken_for_a_translation(tmp_path):
    storage, unit_dir = email_dir_with(
        tmp_path,
        {
            "message_body.txt": "Text",
            "Vertrag_German.pdf": "x",
            "Vertrag_German.md": "VERTRAGSTEXT",
        },
    )

    ctx = storage.load_unit(unit_dir, translation_languages=("German",))

    assert sorted(ctx.documents) == ["Vertrag_German.md"]


def test_a_real_translation_of_a_legacy_sidecar_is_still_excluded(tmp_path):
    storage, unit_dir = email_dir_with(
        tmp_path,
        {
            "message_body.txt": "Text",
            "Vertrag.pdf": "x",
            "Vertrag.md": "VERTRAGSTEXT",
            "Vertrag_German.md": "UEBERSETZUNG",
        },
    )

    ctx = storage.load_unit(unit_dir)

    assert sorted(ctx.documents) == ["Vertrag.md"]


# ---------------------------------------------------------------------------
# Superseded exports
# ---------------------------------------------------------------------------


def test_superseded_folders_are_moved_out_of_sight_but_not_deleted(tmp_path):
    storage, unit_dir = email_dir_with(
        tmp_path, {"message_body.txt": "Text", "Rechnung.pdf": "x"}
    )
    relative = storage.relative_dir(unit_dir)

    holding = storage.supersede_unit_dirs([relative], "uidvalidity-9000")

    assert holding is not None
    assert not unit_dir.exists()
    assert (holding / relative / "message_body.txt").read_text(encoding="utf-8") == "Text"
    assert storage.list_unit_dirs() == []
    assert storage.find_convertible_attachments(suffixes={".pdf"}) == []


def test_superseded_markdown_is_not_offered_for_translation(tmp_path):
    # The translate stage discovers its work through find_markdown_files, so a
    # superseded folder that still answered there would be translated again -
    # model time spent on duplicates, and new output written into a folder that
    # is meant to be inert. find_convertible_attachments has always excluded
    # hidden paths; this closes the same gap on the Markdown side.
    storage, unit_dir = email_dir_with(
        tmp_path, {"message_body.txt": "Text", "Vertrag.pdf.md": "VERTRAGSTEXT"}
    )
    relative = storage.relative_dir(unit_dir)

    holding = storage.supersede_unit_dirs([relative], "uidvalidity-9000")

    assert (holding / relative / "Vertrag.pdf.md").exists()
    assert storage.find_markdown_files() == []
    assert storage.find_markdown_files(patterns=["*.md"]) == []


def test_superseding_nothing_is_a_no_op(tmp_path):
    storage, _ = email_dir_with(tmp_path, {"message_body.txt": "Text"})

    assert storage.supersede_unit_dirs(["2099-01/does_not_exist_9"], "x") is None


# ---------------------------------------------------------------------------
# Header participants
# ---------------------------------------------------------------------------


def eml_dir(tmp_path: Path, headers: str) -> Path:
    unit_dir = tmp_path / "mailbox" / "2025-03" / "2025-03-03_1000_Betreff_1"
    unit_dir.mkdir(parents=True)
    (unit_dir / "email.eml").write_text(headers, encoding="utf-8")
    (unit_dir / BODY_FILENAME).write_text("Text", encoding="utf-8")
    return unit_dir


def test_a_message_without_a_cc_gains_no_phantom_recipient(tmp_path):
    unit_dir = eml_dir(
        tmp_path,
        "From: Anna Muster <anna@example.invalid>\r\n"
        "To: Bob <bob@example.invalid>\r\n"
        "Subject: Rechnung\r\n\r\nText\r\n",
    )

    ctx = ArchiveStorage(tmp_path / "mailbox").load_unit(unit_dir)

    assert ctx.recipients == ("Bob <bob@example.invalid>",)
    assert [p.address for p in ctx.header_participants()] == [
        "anna@example.invalid",
        "bob@example.invalid",
    ]


def test_a_message_without_a_from_header_has_no_sender_participant(tmp_path):
    unit_dir = eml_dir(
        tmp_path, "To: Bob <bob@example.invalid>\r\nSubject: Rechnung\r\n\r\nText\r\n"
    )

    ctx = ArchiveStorage(tmp_path / "mailbox").load_unit(unit_dir)

    assert ctx.sender == ""
    assert [p.role for p in ctx.header_participants()] == ["recipient"]


def test_chat_speakers_are_header_participants_when_there_is_no_envelope(tmp_path):
    """L1: the export stated who spoke. That is the same class of fact as From:."""
    unit_dir = tmp_path / "mailbox" / "2024-03-12_0900_chat_0001"
    unit_dir.mkdir(parents=True)
    (unit_dir / BODY_FILENAME).write_text(
        "[2024-03-12 09:00] Anna: hi\n", encoding="utf-8"
    )
    (unit_dir / UNIT_METADATA_FILENAME).write_text(
        json.dumps({"kind": "chat", "participants": ["Anna", "Ralf"]}),
        encoding="utf-8",
    )

    ctx = ArchiveStorage(tmp_path / "mailbox").load_unit(unit_dir)
    people = ctx.header_participants()

    assert [p.name for p in people] == ["Anna", "Ralf"]
    assert {p.provenance for p in people} == {"headers"}
    assert {p.role for p in people} == {"sender"}
    assert all(p.address == "" for p in people)


# ---------------------------------------------------------------------------
# Threading headers (Message-ID / In-Reply-To / References)
# ---------------------------------------------------------------------------


def test_threading_headers_are_read_from_export_metadata(tmp_path):
    storage, unit_dir = email_dir_with(
        tmp_path,
        {
            "message_body.txt": "Text",
            UNIT_METADATA_FILENAME: json.dumps(
                {
                    "uid": 1,
                    "message_id": "reply@example.invalid",
                    "in_reply_to": ["parent@example.invalid"],
                    "references": ["root@example.invalid", "parent@example.invalid"],
                }
            ),
        },
    )

    ctx = storage.load_unit(unit_dir)

    assert ctx.message_id == "reply@example.invalid"
    assert ctx.in_reply_to == ("parent@example.invalid",)
    assert ctx.references == ("root@example.invalid", "parent@example.invalid")


def test_a_pre_existing_export_metadata_without_threading_keys_still_loads(tmp_path):
    # Exactly the shape export_metadata.json had before this feature existed:
    # no message_id/in_reply_to/references keys at all.
    storage, unit_dir = email_dir_with(
        tmp_path,
        {
            "message_body.txt": "Text",
            UNIT_METADATA_FILENAME: json.dumps({"uid": 1, "subject": "Old export"}),
        },
    )

    ctx = storage.load_unit(unit_dir)

    assert ctx is not None
    assert ctx.subject == "Old export"
    assert ctx.message_id == ""
    assert ctx.in_reply_to == ()
    assert ctx.references == ()


def test_no_export_metadata_at_all_still_loads_with_empty_threading_fields(tmp_path):
    storage, unit_dir = email_dir_with(tmp_path, {"message_body.txt": "Text"})

    ctx = storage.load_unit(unit_dir)

    assert ctx is not None
    assert ctx.message_id == ""
    assert ctx.in_reply_to == ()
    assert ctx.references == ()


def test_malformed_threading_values_in_export_metadata_do_not_raise(tmp_path):
    storage, unit_dir = email_dir_with(
        tmp_path,
        {
            "message_body.txt": "Text",
            UNIT_METADATA_FILENAME: json.dumps(
                {"uid": 1, "message_id": 12345, "in_reply_to": "not-a-list", "references": None}
            ),
        },
    )

    ctx = storage.load_unit(unit_dir)

    assert ctx is not None
    assert ctx.message_id == ""
    assert ctx.in_reply_to == ()
    assert ctx.references == ()


# --- atomic writes (bug 14) ------------------------------------------------

def test_atomic_write_leaves_the_old_file_intact_when_interrupted(tmp_path, monkeypatch):
    """A run over thousands of messages gets interrupted routinely. A bare
    write_text cut halfway leaves a truncated file that later reads back as
    corrupt; the temp-and-rename must leave either the old content or the new,
    never a blend."""
    from email_to_disk.archive.storage import atomic_write_text

    target = tmp_path / "analysis.json"
    target.write_text('{"old": "intact"}', encoding="utf-8")

    real_write_text = Path.write_text

    def interrupted(self, content, **kwargs):
        if self.name.endswith(".tmp"):
            real_write_text(self, content[: len(content) // 2], **kwargs)
            raise KeyboardInterrupt("interrupted mid-write")
        return real_write_text(self, content, **kwargs)

    monkeypatch.setattr(Path, "write_text", interrupted)
    with pytest.raises(KeyboardInterrupt):
        atomic_write_text(target, '{"new": "a much longer replacement payload"}')
    monkeypatch.undo()

    assert json.loads(target.read_text(encoding="utf-8")) == {"old": "intact"}


def test_atomic_write_replaces_content_on_success(tmp_path):
    from email_to_disk.archive.storage import atomic_write_text

    target = tmp_path / "out.md"
    atomic_write_text(target, "first")
    atomic_write_text(target, "second")
    assert target.read_text(encoding="utf-8") == "second"
    assert not (tmp_path / "out.md.tmp").exists()


def test_every_json_writer_is_atomic(tmp_path):
    """Bug 14: save_export_state was atomic and the other three were not.
    Asserts the property for all of them rather than for the one that had it."""
    from email_to_disk.archive.storage import ArchiveStorage

    storage = ArchiveStorage(tmp_path)
    writes: list[str] = []
    real_replace = Path.replace

    def tracking_replace(self, target):
        writes.append(Path(target).name)
        return real_replace(self, target)

    unit_dir = tmp_path / "2024-01" / "msg"
    unit_dir.mkdir(parents=True)

    with mock.patch.object(Path, "replace", tracking_replace):
        storage.save_export_state(storage.load_export_state())
        storage.save_history(storage.load_history())
        storage.write_master_timeline("# Timeline")
        storage.write_email_summary(unit_dir, "# Summary")

    assert writes == [
        "export_state.json",
        "conversion_history.json",
        "MASTER_TIMELINE.md",
        "email_summary.md",
    ]


# --- broken symlinks (bug 11) ----------------------------------------------

def test_broken_symlink_attachment_is_found_not_silently_dropped(tmp_path):
    """Path.is_file() is False for a dangling symlink, so a bare filter dropped
    it before any extractor saw it: not converted, not counted, and not
    recorded as failed either - the one silent way to lose an attachment."""
    from email_to_disk.archive.storage import ArchiveStorage

    unit_dir = tmp_path / "2024-01" / "msg"
    unit_dir.mkdir(parents=True)
    (unit_dir / "real.pdf").write_bytes(b"%PDF-1.4")
    (unit_dir / "gone.pdf").symlink_to(unit_dir / "never_existed.pdf")

    found = ArchiveStorage(tmp_path).find_convertible_attachments({".pdf"})
    assert sorted(p.name for p in found) == ["gone.pdf", "real.pdf"]


def test_broken_symlink_keeps_its_own_name_not_its_missing_target(tmp_path):
    """resolve() on a dangling link reports the target, which exists nowhere.
    The actionable name is the entry sitting in the mailbox."""
    from email_to_disk.archive.storage import ArchiveStorage

    unit_dir = tmp_path / "2024-01" / "msg"
    unit_dir.mkdir(parents=True)
    (unit_dir / "invoice.pdf").symlink_to(tmp_path / "elsewhere" / "target.pdf")

    found = ArchiveStorage(tmp_path).find_convertible_attachments({".pdf"})
    assert [p.name for p in found] == ["invoice.pdf"]


# --------------------------------------------------------------------------
# Listing messages must not walk what is inside them
# --------------------------------------------------------------------------


def test_listing_messages_does_not_descend_into_them(tmp_path):
    """Every stage starts by listing messages. Descending into each one meant
    enumerating every attachment first - minutes, on a synced volume, before
    any work began."""
    root = tmp_path / "mailbox"
    for relative in (
        "2026-01/2026-01-05_1200_Rechnung_11",
        "2026-01/2026-01-06_0900_Kein_Datum_12",
        "2026-02/2026-02-01_0800_Angebot_13",
    ):
        (root / relative).mkdir(parents=True)
    deep = root / "2026-01/2026-01-05_1200_Rechnung_11/extracted_pages"
    deep.mkdir()

    listed = ArchiveStorage(root).list_unit_dirs()

    assert len(listed) == 3
    assert deep not in listed, "a folder inside a message is not a second message"


def test_a_message_folder_at_the_root_is_still_found(tmp_path):
    """The layout is <root>/<YYYY-MM>/<message> today; finding messages should
    not be what breaks if that changes."""
    root = tmp_path / "mailbox"
    (root / "loose_message_99").mkdir(parents=True)
    (root / "2026-01/2026-01-05_1200_Rechnung_11").mkdir(parents=True)

    listed = {p.name for p in ArchiveStorage(root).list_unit_dirs()}

    assert listed == {"loose_message_99", "2026-01-05_1200_Rechnung_11"}


def test_superseded_folders_are_never_listed(tmp_path):
    root = tmp_path / "mailbox"
    (root / "2026-01/2026-01-05_1200_Rechnung_11").mkdir(parents=True)
    (root / ".superseded-uidvalidity-9000/2026-01/2026-01-05_1200_Old_11").mkdir(parents=True)

    listed = ArchiveStorage(root).list_unit_dirs()

    assert len(listed) == 1
    assert ".superseded" not in str(listed[0])


# ---------------------------------------------------------------------------
# Sidecar provenance reaching the analysis inputs (feature 2)
# ---------------------------------------------------------------------------


def test_a_recorded_sidecar_is_an_input_not_an_output(tmp_path):
    """The correction to how this was first shipped. A sidecar IS the analysable
    text - it is the only form in which its attachment ever reaches the model -
    so recording it must not exclude it. Getting this backwards dropped every
    converted attachment from analysis in any folder that had a manifest, and no
    unit test noticed because the test asserted the wrong thing; an end-to-end
    import -> convert -> read is what caught it."""
    unit_dir = tmp_path / "2024-01" / "2024-01-05_0900_Subject_42"
    unit_dir.mkdir(parents=True)
    (unit_dir / "message_body.txt").write_text("Body text", encoding="utf-8")
    (unit_dir / "report.pdf").write_bytes(b"%PDF-1.4")
    (unit_dir / "report.pdf.md").write_text("Extracted text", encoding="utf-8")
    (unit_dir / SIDECAR_MANIFEST_NAME).write_text(
        render_manifest({"report.pdf.md": SidecarRecord(source_file="report.pdf")}),
        encoding="utf-8",
    )

    unit = ArchiveStorage(tmp_path).load_unit(unit_dir)

    assert set(unit.documents) == {"report.pdf.md"}


def test_a_sidecar_whose_attachment_is_gone_is_still_read_as_input(tmp_path):
    """What the record adds over the name rules: with the attachment deleted,
    nothing in the folder can show that `report.pdf.md` is extracted text, and
    dropping it would lose that document's contents from the analysis."""
    unit_dir = tmp_path / "2024-01" / "2024-01-05_0900_Subject_42"
    unit_dir.mkdir(parents=True)
    (unit_dir / "message_body.txt").write_text("Body text", encoding="utf-8")
    (unit_dir / "report.pdf.md").write_text("Extracted text", encoding="utf-8")
    (unit_dir / SIDECAR_MANIFEST_NAME).write_text(
        render_manifest({"report.pdf.md": SidecarRecord(source_file="report.pdf")}),
        encoding="utf-8",
    )

    unit = ArchiveStorage(tmp_path).load_unit(unit_dir)

    assert set(unit.documents) == {"report.pdf.md"}


def test_a_superseded_legacy_sidecar_is_still_dropped_even_when_recorded(tmp_path):
    """The one exception the record does not overturn: two sidecars of one
    attachment would feed the model the same text twice, and the new name wins."""
    unit_dir = tmp_path / "2024-01" / "2024-01-05_0900_Subject_42"
    unit_dir.mkdir(parents=True)
    (unit_dir / "message_body.txt").write_text("Body text", encoding="utf-8")
    (unit_dir / "report.pdf").write_bytes(b"%PDF-1.4")
    (unit_dir / "report.md").write_text("legacy", encoding="utf-8")
    (unit_dir / "report.pdf.md").write_text("current", encoding="utf-8")
    (unit_dir / SIDECAR_MANIFEST_NAME).write_text(
        render_manifest(
            {
                "report.md": SidecarRecord(source_file="report.pdf"),
                "report.pdf.md": SidecarRecord(source_file="report.pdf"),
            }
        ),
        encoding="utf-8",
    )

    unit = ArchiveStorage(tmp_path).load_unit(unit_dir)

    assert set(unit.documents) == {"report.pdf.md"}


def test_without_a_record_the_same_folder_reads_the_sidecar_as_input(tmp_path):
    """The complement, pinned so the manifest's effect is not confused with some
    other rule: no record, and the name heuristic decides exactly as before."""
    unit_dir = tmp_path / "2024-01" / "2024-01-05_0900_Subject_42"
    unit_dir.mkdir(parents=True)
    (unit_dir / "message_body.txt").write_text("Body text", encoding="utf-8")
    (unit_dir / "report.pdf.md").write_text("Extracted text", encoding="utf-8")

    context = ArchiveStorage(tmp_path).load_unit(unit_dir)

    assert set(context.documents) == {"report.pdf.md"}


def test_a_sidecar_whose_attachment_is_present_is_still_an_input(tmp_path):
    """The record must not invert rule 2: extracted text of an attachment on
    disk is the analysis's whole reason to look at that attachment."""
    unit_dir = tmp_path / "2024-01" / "2024-01-05_0900_Subject_42"
    unit_dir.mkdir(parents=True)
    (unit_dir / "report.pdf").write_bytes(b"%PDF-1.4")
    (unit_dir / "report.pdf.md").write_text("Extracted text", encoding="utf-8")

    context = ArchiveStorage(tmp_path).load_unit(unit_dir)

    assert set(context.documents) == {"report.pdf.md"}


# ---------------------------------------------------------------------------
# The unit record: kinds, and the name the file used to have (feature 9)
# ---------------------------------------------------------------------------


def test_an_archive_written_before_the_rename_is_read_unchanged(tmp_path):
    """The whole point of keeping the legacy name readable: an existing archive
    is hundreds of folders, and renaming files in it would be a migration whose
    only product is a tidier name."""
    unit_dir = tmp_path / "2024-01" / "2024-01-05_0900_Betreff_42"
    unit_dir.mkdir(parents=True)
    (unit_dir / "message_body.txt").write_text("Text", encoding="utf-8")
    (unit_dir / LEGACY_UNIT_METADATA_FILENAME).write_text(
        json.dumps({"uid": 42, "subject": "Betreff", "date": "2024-01-05T09:00:00"}),
        encoding="utf-8",
    )

    unit = ArchiveStorage(tmp_path).load_unit(unit_dir)

    assert unit is not None
    assert unit.uid == "42"
    assert unit.kind is UnitKind.MAIL


def test_the_current_name_wins_when_a_folder_somehow_has_both(tmp_path):
    unit_dir = tmp_path / "2024-01" / "2024-01-05_0900_Betreff_42"
    unit_dir.mkdir(parents=True)
    (unit_dir / LEGACY_UNIT_METADATA_FILENAME).write_text('{"subject": "old"}', encoding="utf-8")
    (unit_dir / UNIT_METADATA_FILENAME).write_text('{"subject": "new"}', encoding="utf-8")

    path = ArchiveStorage.unit_metadata_path(unit_dir)

    assert path.name == UNIT_METADATA_FILENAME


def test_a_folder_with_no_metadata_at_all_names_the_current_file(tmp_path):
    """So a writer creates the current name rather than resurrecting the old
    one, and a reader's exists() check still answers honestly."""
    unit_dir = tmp_path / "2024-01" / "2024-01-05_0900_Betreff_42"
    unit_dir.mkdir(parents=True)

    assert ArchiveStorage.unit_metadata_path(unit_dir).name == UNIT_METADATA_FILENAME


def test_a_unit_with_no_recorded_kind_is_mail(tmp_path):
    """A fact about this codebase's history, not a guess about the folder:
    until the field existed, nothing but the mail exporter could create one."""
    unit_dir = tmp_path / "2024-01" / "2024-01-05_0900_Betreff_42"
    unit_dir.mkdir(parents=True)
    (unit_dir / "message_body.txt").write_text("Text", encoding="utf-8")
    (unit_dir / UNIT_METADATA_FILENAME).write_text('{"uid": 42}', encoding="utf-8")

    assert ArchiveStorage(tmp_path).load_unit(unit_dir).kind is UnitKind.MAIL


def test_a_kind_written_by_a_later_version_does_not_make_the_folder_unreadable(tmp_path):
    """Refusing it would answer 'is this readable?' with 'no' to protect against
    a question that has a safe answer - the mail fields are still the ones this
    version knows how to read."""
    unit_dir = tmp_path / "2024-01" / "2024-01-05_0900_Betreff_42"
    unit_dir.mkdir(parents=True)
    (unit_dir / "message_body.txt").write_text("Text", encoding="utf-8")
    (unit_dir / UNIT_METADATA_FILENAME).write_text(
        '{"uid": 42, "kind": "hologram"}', encoding="utf-8"
    )

    unit = ArchiveStorage(tmp_path).load_unit(unit_dir)

    assert unit is not None
    assert unit.kind is UnitKind.MAIL


# ---------------------------------------------------------------------------
# What acquisition recorded outranks what the name looks like
# ---------------------------------------------------------------------------
#
# Rule 1c is a fact about where a file came from; the name rules are a guess.
# The guess used to be checked first, so the fact could never overturn it - and
# the guess is wrong in both directions: an imported `summary_2021.md` reads as
# ours, and a user's `report.md` beside `report.pdf` reads as that PDF's
# extracted text.


def test_an_imported_document_named_like_a_summary_is_still_an_input():
    """`ANALYSIS_OUTPUT_PREFIXES` claims every `summary_*` name, and import only
    renames a file that collides *exactly* with a pipeline output - so this one
    was copied in, listed in `documents`, and then dropped by load_unit."""
    assert is_generated_markdown("summary_2021.md", input_names=["summary_2021.md"]) is False
    # With no record the name rule still decides, exactly as before.
    assert is_generated_markdown("summary_2021.md") is True


def test_a_recorded_sidecar_stays_an_input_unless_a_newer_one_supersedes_it():
    """Reordering the records ahead of the name rules must not disturb rule 1b's
    one exception: two sidecars of one attachment feed the model the same text
    twice, and the new name wins."""
    siblings = {"report.pdf", "report.md"}
    assert (
        is_generated_markdown("report.md", siblings, recorded_names=["report.md"]) is False
    )
    superseded = siblings | {"report.pdf.md"}
    assert (
        is_generated_markdown("report.md", superseded, recorded_names=["report.md"]) is True
    )


def test_an_imported_document_named_like_a_summary_reaches_the_analysis(tmp_path):
    storage, unit_dir = email_dir_with(
        tmp_path,
        {
            BODY_FILENAME: "Text",
            "summary_2021.md": "JAHRESUEBERSICHT",
            UNIT_METADATA_FILENAME: json.dumps(
                {"kind": "document", "documents": ["summary_2021.md"]}
            ),
        },
    )

    unit = storage.load_unit(unit_dir)

    assert set(unit.documents) == {"summary_2021.md"}


def test_a_recorded_document_is_not_dropped_as_a_superseded_legacy_sidecar(tmp_path):
    """The full chain the two records used to be ranked wrong for. `report.md`
    is the user's own document; a convert that read it as `report.pdf`'s legacy
    sidecar wrote a manifest row saying so, and once `report.pdf.md` existed
    rule 1b - asked before 1c - dropped the user's document as superseded.
    Acquisition wrote down what it copied, so it is asked first."""
    storage, unit_dir = email_dir_with(
        tmp_path,
        {
            BODY_FILENAME: "Text",
            "report.pdf": "x",
            "report.md": "USER DOCUMENT",
            "report.pdf.md": "extracted text",
            UNIT_METADATA_FILENAME: json.dumps(
                {"kind": "document", "documents": ["report.pdf", "report.md"]}
            ),
            SIDECAR_MANIFEST_NAME: render_manifest(
                {
                    "report.md": SidecarRecord(source_file="report.pdf"),
                    "report.pdf.md": SidecarRecord(source_file="report.pdf"),
                }
            ),
        },
    )

    unit = storage.load_unit(unit_dir)

    assert set(unit.documents) == {"report.md", "report.pdf.md"}


def test_existing_sidecar_skips_a_name_acquisition_brought_in(tmp_path):
    """How the false manifest row was written: the legacy name is accepted on
    shape, so a user's `report.md` was reported as `report.pdf`'s extracted
    text and the PDF was never converted at all."""
    unit_dir = tmp_path / "2024-01" / "2024-01-05_0900_Subject_1"
    unit_dir.mkdir(parents=True)
    (unit_dir / UNIT_METADATA_FILENAME).write_text(
        json.dumps({"kind": "document", "documents": ["report.pdf", "report.md"]}),
        encoding="utf-8",
    )
    (unit_dir / "report.pdf").write_bytes(make_text_pdf())
    (unit_dir / "report.md").write_text("USER DOCUMENT", encoding="utf-8")

    assert ArchiveStorage.existing_sidecar_for(unit_dir / "report.pdf") is None


def test_a_mail_folders_recorded_attachments_count_the_same_way(tmp_path):
    """The mail exporter records its file list under `attachments`, not
    `documents`. Reading only one key meant the write path would refuse to
    clobber an *imported* file of a sidecar's name but not an *attached* one."""
    unit_dir = tmp_path / "2024-01" / "2024-01-05_0900_Subject_1"
    unit_dir.mkdir(parents=True)
    (unit_dir / UNIT_METADATA_FILENAME).write_text(
        json.dumps({"uid": 1, "attachments": ["report.pdf", "report.md"]}),
        encoding="utf-8",
    )

    assert ArchiveStorage.recorded_input_names(unit_dir) == frozenset(
        {"report.pdf", "report.md"}
    )
    assert ArchiveStorage.recorded_input_names(tmp_path) == frozenset()


def test_every_pipeline_timestamp_is_written_the_same_way():
    """Decision 24: one shape, seconds, never microseconds.

    The archive held four renderings of the same idea - `isoformat()` with
    microseconds in eight places, `timespec="seconds"` in two, a `strftime` in
    `control.py`, and a display path that dropped seconds entirely. Microseconds
    are noise nobody reads and diff churn in files that are otherwise stable.
    """
    import re
    from datetime import datetime

    from email_to_disk.archive import timestamps

    pattern = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$")
    assert pattern.match(timestamps.now())
    assert timestamps.stamp(datetime(2024, 1, 15, 9, 30, 0, 123456)) == "2024-01-15T09:30:00"
    assert timestamps.readable(datetime(2024, 1, 15, 9, 30, 5)) == "2024-01-15 09:30:05"


def test_no_module_writes_a_timestamp_its_own_way():
    """The rule is enforced by absence, because the drift was the whole problem.

    A new stage reaching for `datetime.now().isoformat()` re-introduces
    microseconds into one artifact and nothing would notice until two files
    disagreed. Extracted *dates* are not covered here: those get the precision
    their text supports, which is `DatePrecision`'s job.
    """
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent / "src" / "email_to_disk"
    offenders = []
    for path in sorted(root.rglob("*.py")):
        if path.name == "timestamps.py":
            continue
        text = path.read_text(encoding="utf-8")
        if "datetime.now().isoformat()" in text:
            offenders.append(path.name)

    assert offenders == []
