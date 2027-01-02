"""A translation is recognised by its own record, not by the languages configured today.

Review RV3. The translator marks every file
it writes with front matter naming itself, but the loader that decides what the
model reads, the index and the report recognised a translation by its name and
the *currently configured* languages only. Translate a unit's summary into
French, change the configured languages, and ``unit_summary_French.md`` became
an analysis source: the model extracted from its own translation, and those
quotes verified against it.
"""

from __future__ import annotations

from pathlib import Path

from argos.analysis import translator
from argos.analysis.report import has_analysable_text
from argos.archive import translation_record
from argos.archive.storage import BODY_FILENAME, ArchiveStorage
from argos.archive.translation_record import Provenance, format_front_matter
from argos.index.build import ROLE_GENERATED, ROLE_INPUT, ROLE_SIDECAR
from tests.test_index import indexed, metadata, unit

#: What `translation_languages` is after the operator switched from French.
CONFIGURED_NOW = ("German", "English")


def translation_of(source: str, text: str, language: str = "French") -> str:
    """A file exactly as the translate stage writes it."""
    return (
        format_front_matter(
            Provenance(
                source_file=source,
                source_language="German",
                target_language=language,
                generated_at="2026-09-01T10:00:00",
            )
        )
        + text
    )


def summarised_and_translated(root: Path) -> Path:
    """A mail unit with its summary, and that summary's French translation."""
    folder = unit(root, "2024-01-15_0930_a_1001", body="Bitte zahlen Sie bis Freitag.")
    metadata(folder)
    (folder / "unit_summary.md").write_text(
        "# Zusammenfassung\n\nZahlung bis Freitag.", encoding="utf-8"
    )
    (folder / "unit_summary_French.md").write_text(
        translation_of("unit_summary.md", "# Résumé\n\nPaiement avant vendredi."),
        encoding="utf-8",
    )
    return folder


def test_a_translation_into_a_language_no_longer_configured_is_not_read(tmp_path):
    """id: ADR-0012"""
    folder = summarised_and_translated(tmp_path)

    loaded = ArchiveStorage(tmp_path).load_unit(
        folder, translation_languages=CONFIGURED_NOW
    )

    assert "unit_summary_French.md" not in loaded.source_documents()
    assert "Paiement" not in "".join(loaded.source_documents().values())


def test_the_translation_of_an_imported_document_is_not_read_either(tmp_path):
    """``notes.md`` was brought in by ``import-files`` and is the user's; its
    translation has no sidecar for the name rules to anchor on.

    id: ADR-0012
    """
    folder = unit(tmp_path, "2024-02-15_0930_b_i1234", body="")
    (folder / BODY_FILENAME).unlink()
    (folder / "notes.md").write_text("Termin am Freitag", encoding="utf-8")
    (folder / "notes_French.md").write_text(
        translation_of("notes.md", "Rendez-vous vendredi"), encoding="utf-8"
    )
    metadata(folder, kind="document", documents=["notes.md"])

    loaded = ArchiveStorage(tmp_path).load_unit(
        folder, translation_languages=CONFIGURED_NOW
    )

    assert set(loaded.source_documents()) == {"notes.md"}


def test_a_file_acquisition_brought_in_stays_an_input_whoever_wrote_it(tmp_path):
    """Records first, as everywhere: a translation somebody imported on purpose
    is that person's document now.

    id: ADR-0012
    """
    folder = unit(tmp_path, "2024-02-15_0930_b_i1234")
    (folder / "brief_French.md").write_text(
        translation_of("brief.md", "Lettre"), encoding="utf-8"
    )
    metadata(folder, kind="document", documents=["brief_French.md"])

    loaded = ArchiveStorage(tmp_path).load_unit(
        folder, translation_languages=CONFIGURED_NOW
    )

    assert "brief_French.md" in loaded.source_documents()


def test_a_file_without_the_record_is_decided_by_its_name_as_before(tmp_path):
    """id: ADR-0012"""
    folder = unit(tmp_path, "2024-01-15_0930_a_1001")
    metadata(folder)
    (folder / "Angebot_final.md").write_text(
        "---\ntitle: kein Uebersetzer\n---\nAngebot", encoding="utf-8"
    )

    loaded = ArchiveStorage(tmp_path).load_unit(
        folder, translation_languages=CONFIGURED_NOW
    )

    assert "Angebot_final.md" in loaded.source_documents()


def test_the_index_calls_it_generated(tmp_path):
    """id: ADR-0012"""
    summarised_and_translated(tmp_path)

    rows = dict(
        (r["filename"], r["role"])
        for r in indexed(tmp_path).execute("SELECT filename, role FROM documents")
    )

    assert rows["unit_summary_French.md"] == ROLE_GENERATED
    assert rows[BODY_FILENAME] == ROLE_INPUT


def test_the_index_still_reads_a_plain_markdown_as_a_source(tmp_path):
    """id: ADR-0012"""
    folder = unit(tmp_path, "2024-01-15_0930_a_1001")
    metadata(folder)
    (folder / "Notiz.md").write_text("no front matter here", encoding="utf-8")

    rows = dict(
        (r["filename"], r["role"])
        for r in indexed(tmp_path).execute("SELECT filename, role FROM documents")
    )

    assert rows["Notiz.md"] == ROLE_SIDECAR


def test_the_report_does_not_count_a_translation_as_text_to_analyse(tmp_path):
    """id: ADR-0012"""
    folder = tmp_path / "2024-02-15_0930_b_i1234"
    folder.mkdir()
    (folder / "notes_French.md").write_text(
        translation_of("notes.md", "Rendez-vous"), encoding="utf-8"
    )

    assert has_analysable_text(folder, CONFIGURED_NOW) is False


def test_the_translator_writes_the_record_every_reader_reads():
    """One definition, imported by the stage that writes it.

    id: ADR-0012
    """
    assert translator.parse_front_matter is translation_record.parse_front_matter
    assert translator.format_front_matter is translation_record.format_front_matter
    assert translator.GENERATOR == translation_record.GENERATOR == "argos.translate"


def test_a_translation_with_the_former_program_name_is_still_ours():
    """An archive from before 0.18.0 keeps its translations as translations.

    id: ADR-0012
    """
    text = translation_of("notes.md", "Rendez-vous")
    former = text.replace("argos.translate", "email-to-disk.translate")
    assert former != text

    record = translation_record.parse_front_matter(former)
    assert record is not None
    assert record.source_file == "notes.md"
