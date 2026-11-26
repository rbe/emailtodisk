"""``ArchiveStorage.source_documents`` is ``load_unit(...).source_documents()``.

The index cuts every unit's texts into spans, and a span's offsets must be into
exactly the text verification read. It reads them through
``source_documents`` instead of the whole ``load_unit``, so the two must give
the same texts in the same order on every shape of unit there is.
"""

from __future__ import annotations

from email_to_disk.archive.storage import BODY_FILENAME, ArchiveStorage
from email_to_disk.archive.translation_record import Provenance, format_front_matter
from tests.fixtures.gate_archive import build_gate_archive

LANGUAGES = ("German",)


def _same(
    storage: ArchiveStorage, unit_dir, languages=LANGUAGES
) -> list[tuple[str, str]]:
    unit = storage.load_unit(unit_dir, translation_languages=languages)
    expected = list(unit.source_documents().items()) if unit is not None else []
    metadata = ArchiveStorage.load_unit_metadata(
        unit_dir, archive_root=storage.archive_root
    )
    got = list(storage.source_documents(unit_dir, languages, metadata=metadata).items())
    assert got == expected, unit_dir
    return got


def test_every_unit_of_the_gate_archive_reads_the_same(tmp_path):
    """id: ADR-0012"""
    built = build_gate_archive(tmp_path / "gate", chat_units=18, knowledge_units=3)
    storage = ArchiveStorage(built.root)

    read = [_same(storage, unit_dir) for unit_dir in storage.list_unit_dirs()]

    assert (
        sum(len(texts) > 1 for texts in read) > 0
    )  # sidecars beside a body were compared


def test_the_shapes_load_unit_treats_apart_read_the_same(tmp_path):
    """id: ADR-0012"""
    storage = ArchiveStorage(tmp_path, zone="UTC")
    empty = tmp_path / "2024-01-15" / "2024-01-15_0930_empty_1001"
    empty.mkdir(parents=True)
    (empty / BODY_FILENAME).write_text("", encoding="utf-8")
    only_md = tmp_path / "2024-01-15" / "2024-01-15_0930_md_1002"
    only_md.mkdir(parents=True)
    (only_md / "b.md").write_text("second", encoding="utf-8")
    (only_md / "a.md").write_text("first", encoding="utf-8")
    translated = tmp_path / "2024-01-15" / "2024-01-15_0930_tr_1003"
    translated.mkdir(parents=True)
    (translated / BODY_FILENAME).write_text("the body", encoding="utf-8")
    (translated / "report.pdf.md").write_text("a sidecar", encoding="utf-8")
    (translated / "report.pdf_German.md").write_text(
        "eine Übersetzung", encoding="utf-8"
    )
    (translated / "notes_French.md").write_text(
        format_front_matter(
            Provenance(
                source_file="notes.md",
                source_language="German",
                target_language="French",
            )
        )
        + "une traduction",
        encoding="utf-8",
    )

    assert _same(storage, empty) == []
    assert _same(storage, tmp_path / "missing") == []
    assert [name for name, _ in _same(storage, only_md)] == ["a.md", "b.md"]
    assert [name for name, _ in _same(storage, translated)][0] == BODY_FILENAME
    assert [name for name, _ in _same(storage, translated, languages=())]
