"""``translate`` finds a ``NOTES.MD`` as ``load_unit`` reads it (bug 104).

``find_markdown_files`` walked ``rglob("*.md")``, case-sensitive on every
POSIX system, so a document ``import-files`` brought in as ``NOTES.MD`` was
analysed but never translated. It now asks ``is_markdown_name``, the rule
``analysable_inputs`` uses, and nothing it found before moves or goes.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from email_to_disk.analysis import translator
from email_to_disk.analysis.translator import (
    SKIPPED,
    TRANSLATED,
    parse_front_matter,
    translate_files,
)
from email_to_disk.archive.storage import ArchiveStorage


class _EchoProvider:
    is_local = True

    def __init__(self) -> None:
        self.prompts: list[str] = []

    def check_health(self) -> None:
        pass

    def generate(self, prompt: str, system_prompt: str = "") -> str:
        self.prompts.append(prompt)
        return "UEBERSETZT::" + prompt.split("\n\n", 1)[1]

    def generate_structured(
        self, prompt: str, system_prompt: str = "", schema=None
    ) -> dict:
        raise AssertionError("translation never asks for structured output")


@pytest.fixture
def provider(monkeypatch) -> _EchoProvider:
    fake = _EchoProvider()
    monkeypatch.setattr(translator, "create_provider", lambda llm_settings: fake)
    return fake


def _unit(root: Path) -> Path:
    folder = root / "2024-01-15" / "2024-01-15_0930_Notizen_i1001"
    folder.mkdir(parents=True)
    return folder


def _archive_with_every_kind_of_markdown(root: Path) -> Path:
    folder = _unit(root)
    (folder / "report.pdf").write_bytes(b"%PDF")
    (folder / "report.pdf.md").write_text("sidecar", encoding="utf-8")
    (folder / "unit_summary.md").write_text("summary", encoding="utf-8")
    (folder / "message_body.txt").write_text("body", encoding="utf-8")
    (folder / "NOTES.MD").write_text("capitals", encoding="utf-8")
    (folder / "Agenda.Md").write_text("mixed", encoding="utf-8")
    (folder / "notes.markdown").write_text("not .md", encoding="utf-8")
    (folder / "dir.md").mkdir()
    hidden = root / ".superseded-x" / "2024-01-15_0930_old_i1"
    hidden.mkdir(parents=True)
    (hidden / "OLD.MD").write_text("superseded", encoding="utf-8")
    (root / "MASTER_TIMELINE.md").write_text("timeline", encoding="utf-8")
    return folder


def test_markdown_in_any_case_is_found_and_the_lowercase_finds_keep_their_order(
    tmp_path,
):
    """id: ADR-0007"""
    _archive_with_every_kind_of_markdown(tmp_path)
    storage = ArchiveStorage(tmp_path, zone="UTC")
    lowercase_as_before = sorted(
        p.resolve()
        for p in storage.base_path.rglob("*.md")
        if p.is_file() and not storage._is_hidden(p)
    )

    found = storage.find_markdown_files()

    assert [p.name for p in found] == [
        "Agenda.Md",
        "NOTES.MD",
        "report.pdf.md",
        "unit_summary.md",
        "MASTER_TIMELINE.md",
    ]
    assert [p for p in found if p.name.endswith(".md")] == lowercase_as_before


def test_patterns_still_match_a_capital_name(tmp_path):
    """id: ADR-0007"""
    _archive_with_every_kind_of_markdown(tmp_path)
    storage = ArchiveStorage(tmp_path, zone="UTC")

    assert [p.name for p in storage.find_markdown_files(patterns=["notes*"])] == [
        "NOTES.MD"
    ]
    assert "NOTES.MD" not in [
        p.name for p in storage.find_markdown_files(exclude_patterns=["*.md"])
    ]


def test_a_capital_document_is_translated_and_its_translation_is_not_read_back(
    tmp_path, provider, settings_for
):
    """id: ADR-0007"""
    folder = _unit(tmp_path)
    (folder / "NOTES.MD").write_text("Termin am Dienstag.\n", encoding="utf-8")

    first = {r.source.name: r for r in translate_files(settings_for(tmp_path))}

    assert first["NOTES.MD"].status == TRANSLATED
    output = folder / "NOTES_German.md"
    assert parse_front_matter(output.read_text(encoding="utf-8")) is not None

    second = {
        r.source.name: r for r in translate_files(settings_for(tmp_path, force=True))
    }

    assert second["NOTES_German.md"].status == SKIPPED
    assert not any("UEBERSETZT::" in p for p in provider.prompts[1:])
    # The stages agree: the document is an input, its translation is not.
    unit = ArchiveStorage(tmp_path, zone="UTC").load_unit(folder)
    assert set(unit.documents) == {"NOTES.MD"}


def test_a_capital_name_shaped_like_a_translation_is_a_document(
    tmp_path, provider, settings_for
):
    """This stage only ever wrote ``.md``, so ``Bericht_German.MD`` without a
    record is somebody's document - a source here, an input to ``load_unit``.

    id: ADR-0007
    """
    folder = _unit(tmp_path)
    (folder / "Bericht_German.MD").write_text("Ein Bericht.\n", encoding="utf-8")

    results = {r.source.name: r for r in translate_files(settings_for(tmp_path))}

    assert results["Bericht_German.MD"].status == TRANSLATED
    unit = ArchiveStorage(tmp_path, zone="UTC").load_unit(folder, ("German",))
    assert "Bericht_German.MD" in unit.documents
