"""Two sources with one translation name do not overwrite each other (module 7).

On a case-sensitive filesystem ``NOTES.md`` and ``NOTES.MD`` can sit in one
folder, and both translate to ``NOTES_German.md``. With ``--force`` each run
wrote one over the other, so the folder held whichever came last and its front
matter named that source. The translation's record says which source it is
for (wave 89; wave 103 added where the model ran); a translation recording a
different source that is still there is now refused, ``--force`` or not.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from email_to_disk.analysis import translator
from email_to_disk.analysis.translator import (
    REFUSED,
    TRANSLATED,
    read_provenance,
    translate_files,
)


class EchoProvider:
    is_local = True

    def check_health(self) -> None:
        pass

    def generate(self, prompt: str, system_prompt: str = "") -> str:
        return "UEBERSETZT::" + prompt.split("\n\n", 1)[1]


@pytest.fixture(autouse=True)
def _provider(monkeypatch):
    monkeypatch.setattr(
        translator, "create_provider", lambda llm_settings: EchoProvider()
    )


def _folds_case(directory: Path) -> bool:
    probe = directory / "case_probe.md"
    probe.write_text("x", encoding="utf-8")
    try:
        return (directory / "CASE_PROBE.MD").exists()
    finally:
        probe.unlink()


def _folder(root: Path) -> Path:
    folder = root / "2024-01" / "2024-01-01_1000_notes_1"
    folder.mkdir(parents=True)
    return folder


@pytest.mark.parametrize("force", [False, True])
def test_two_sources_that_share_a_translation_name_do_not_overwrite_each_other(
    tmp_path, settings_for, force
):
    """id: ADR-0007"""
    folder = _folder(tmp_path)
    if _folds_case(folder):
        pytest.skip(
            "this filesystem folds case: NOTES.md and NOTES.MD cannot both exist"
        )
    (folder / "NOTES.md").write_text("lower suffix\n", encoding="utf-8")
    (folder / "NOTES.MD").write_text("upper suffix\n", encoding="utf-8")
    output = folder / "NOTES_German.md"

    first = translate_files(settings_for(tmp_path, force=force))
    second = translate_files(settings_for(tmp_path, force=force))

    record = read_provenance(output)
    assert record is not None
    winner = record.source_file
    assert winner in {"NOTES.md", "NOTES.MD"}
    assert output.read_text(encoding="utf-8").count("UEBERSETZT::") == 1
    assert (folder / winner).read_text(encoding="utf-8").strip() in output.read_text(
        encoding="utf-8"
    )

    loser = "NOTES.MD" if winner == "NOTES.md" else "NOTES.md"
    for results in (first, second):
        by_source = {r.source.name: r for r in results}
        assert by_source[loser].status == REFUSED
        assert winner in by_source[loser].message
    # The second run translates the winner again only when forced, and never the loser.
    assert {r.source.name: r.status for r in second}[winner] == (
        TRANSLATED if force else "skipped"
    )


def test_force_still_replaces_a_translation_of_the_same_source(tmp_path, settings_for):
    """id: ADR-0007"""
    folder = _folder(tmp_path)
    (folder / "notes.md").write_text("first text\n", encoding="utf-8")
    translate_files(settings_for(tmp_path))
    (folder / "notes.md").write_text("second text\n", encoding="utf-8")

    results = translate_files(settings_for(tmp_path, force=True))

    assert [r.status for r in results if r.source.name == "notes.md"] == [TRANSLATED]
    assert "second text" in (folder / "notes_German.md").read_text(encoding="utf-8")


def test_a_translation_whose_source_is_gone_may_be_replaced(tmp_path, settings_for):
    """Its record names a file no longer there: no other source loses its translation.

    id: ADR-0007
    """
    folder = _folder(tmp_path)
    (folder / "NOTES.md").write_text("old source\n", encoding="utf-8")
    translate_files(settings_for(tmp_path))
    (folder / "NOTES.md").unlink()
    (folder / "NOTES.MD").write_text("new source\n", encoding="utf-8")

    results = translate_files(settings_for(tmp_path, force=True))

    assert {r.source.name: r.status for r in results}["NOTES.MD"] == TRANSLATED
    assert read_provenance(folder / "NOTES_German.md").source_file == "NOTES.MD"
