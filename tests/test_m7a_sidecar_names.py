"""An attachment named like a sidecar (``brief.txt.md`` beside ``brief.txt``).

Convert writes ``<name>.md`` beside the file it reads. A document that arrives
under that name is recorded as an input, so convert refused to write the
sibling's text onto it: the sibling could never be converted, and its text
never reached the model. All three importers store such a file as
``imported_<name>``, the rule a reserved name already had (wave 102).
"""

from __future__ import annotations

import email
import json

import pytest

from email_to_disk.acquire.attachments import clear_of_pipeline_names, is_sidecar_shaped
from email_to_disk.acquire.import_url import Fetched, run_url_import
from email_to_disk.acquire.importer import run_import
from email_to_disk.acquire.mail_exporter import extract_body_and_attachments
from email_to_disk.archive.storage import UNIT_METADATA_FILENAME, ArchiveStorage
from email_to_disk.convert.driver import run_extraction
from tests.fixtures.mailbox import Attachment, build_eml

LETTER = "Sehr geehrte Damen und Herren, anbei der Bescheid."
NOTES = "Meine Notizen zum Brief."


def unit_of(archive):
    [unit_dir] = ArchiveStorage(archive).list_unit_dirs()
    return unit_dir


def metadata_of(unit_dir):
    return json.loads((unit_dir / UNIT_METADATA_FILENAME).read_text(encoding="utf-8"))


def assert_both_texts_reach_the_model(settings, unit_dir):
    history = run_extraction(settings)
    assert history.failed == 0, [
        r.error_message for r in history.records if r.status == "failed"
    ]
    unit = ArchiveStorage(settings.output_dir).load_unit(unit_dir)
    assert unit.documents["brief.txt.md"].strip() == LETTER
    assert unit.documents["imported_brief.txt.md"] == NOTES


def test_import_files_keeps_a_sidecar_shaped_document_apart(tmp_path, settings_for):
    """id: ADR-0005"""
    root = tmp_path / "documents"
    (root / "Vorgang").mkdir(parents=True)
    (root / "Vorgang" / "brief.txt").write_text(LETTER, encoding="utf-8")
    (root / "Vorgang" / "brief.txt.md").write_text(NOTES, encoding="utf-8")
    configured = settings_for(tmp_path / "archive")

    run_import(configured, root)

    unit_dir = unit_of(tmp_path / "archive")
    assert metadata_of(unit_dir)["documents"] == ["brief.txt", "imported_brief.txt.md"]
    assert_both_texts_reach_the_model(configured, unit_dir)


def test_import_url_keeps_a_sidecar_shaped_document_apart(tmp_path, settings_for):
    """id: ADR-0005"""
    page = "https://example.org/akte/"
    html = (
        '<html><title>Akte</title><a href="brief.txt">B</a><a href="brief.txt.md">N</a>'
    )
    served = {
        page: Fetched(url=page, body=html.encode(), content_type="text/html"),
        page + "brief.txt": Fetched(url=page + "brief.txt", body=LETTER.encode()),
        page + "brief.txt.md": Fetched(url=page + "brief.txt.md", body=NOTES.encode()),
    }
    configured = settings_for(tmp_path / "archive")

    run_url_import(configured, page, fetcher=lambda url: served[url])

    unit_dir = unit_of(tmp_path / "archive")
    # One WARC holds both documents: no file of the unit can meet a sidecar's name.
    assert metadata_of(unit_dir)["documents"] == ["akte.warc"]
    history = run_extraction(configured)
    assert history.failed == 0, [
        r.error_message for r in history.records if r.status == "failed"
    ]
    unit = ArchiveStorage(configured.output_dir).load_unit(unit_dir)
    sidecar = unit.documents["akte.warc.md"]
    assert LETTER in sidecar
    assert NOTES in sidecar


def test_a_mail_attachment_shaped_like_a_sidecar_is_kept_apart(tmp_path, settings_for):
    """id: ADR-0005"""
    raw = build_eml(
        attachments=[
            Attachment("brief.txt", LETTER.encode(), "text/plain"),
            Attachment("brief.txt.md", NOTES.encode(), "text/markdown"),
        ]
    )
    unit_dir = tmp_path / "archive" / "2024-01-01_0900_Brief_u1"
    unit_dir.mkdir(parents=True)
    result = extract_body_and_attachments(email.message_from_bytes(raw), unit_dir)
    # What `imap.write_unit_metadata` records about the files: the names written.
    (unit_dir / UNIT_METADATA_FILENAME).write_text(
        json.dumps(
            {"kind": "mail", "subject": "Brief", "attachments": result.attachments}
        ),
        encoding="utf-8",
    )

    assert result.attachments == ["brief.txt", "imported_brief.txt.md"]
    assert_both_texts_reach_the_model(settings_for(tmp_path / "archive"), unit_dir)


def test_a_re_export_reuses_the_name_an_earlier_export_gave_the_part(tmp_path):
    """A folder exported before the rule holds ``brief.txt.md`` as the
    attachment. Writing a second copy as ``imported_brief.txt.md`` would leave
    the first unrecorded beside ``brief.txt``, where convert takes it for that
    file's text: the loud refusal would become a silent wrong answer.

    id: ADR-0005
    """
    raw = build_eml(
        attachments=[Attachment("brief.txt.md", NOTES.encode(), "text/markdown")]
    )
    target = tmp_path / "msg"
    target.mkdir()
    (target / "brief.txt.md").write_bytes(NOTES.encode())

    result = extract_body_and_attachments(email.message_from_bytes(raw), target)

    assert result.attachments == ["brief.txt.md"]
    assert not (target / "imported_brief.txt.md").exists()


@pytest.mark.parametrize(
    "name, shaped",
    [
        ("scan.pdf.md", True),
        ("Scan.PDF.md", True),
        ("scan.pdf.MD", True),
        ("brief.txt.md", True),
        ("notiz.md.md", True),
        ("notiz.md", False),
        ("scan.pdf", False),
        ("protokoll v1.2.md", False),
        (".md", False),
        ("scan.zip.txt", False),
    ],
)
def test_which_names_are_sidecar_shaped(name, shaped):
    """id: ADR-0005"""
    assert is_sidecar_shaped(name) is shaped
    assert clear_of_pipeline_names(name) == (f"imported_{name}" if shaped else name)
