"""``convert --unit`` / ``summarize --unit``: a restriction, not a fifth staleness axis.

Like ``--only-kind``, it names which folders may be touched. A missing folder
is a refusal; the rest of the archive is not walked, and a sibling unit's
files stay exactly as they were.
"""

from __future__ import annotations

from pathlib import Path

from email_to_disk.analysis.pipeline import process_mailbox_timeline
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.convert.driver import run_extraction
from email_to_disk.settings import CLI_ARG_MAPPING
from tests.test_analyzers import FakeProvider, patch_provider
from tests.test_index_query import event, unit


SELECTED = "2024-01-15_0930_a_1001"
OTHER = "2024-02-15_0930_b_1002"


def two_units(root: Path) -> tuple[Path, Path]:
    selected = unit(root, SELECTED, events=[event()])
    other = unit(root, OTHER, events=[event()])
    return selected, other


def test_convert_only_unit_leaves_the_other_attachment(tmp_path, settings_for):
    """id: ADR-0010"""
    selected, other = two_units(tmp_path)
    (selected / "scan.txt").write_text("ocr junk a", encoding="utf-8")
    (other / "scan.txt").write_text("ocr junk b", encoding="utf-8")
    other_text = (other / "scan.txt").read_bytes()

    history = run_extraction(settings_for(tmp_path), only_units=(SELECTED,))

    assert (selected / "scan.txt.md").exists()
    assert not (other / "scan.txt.md").exists()
    assert not (other / ".sidecars.json").exists()
    assert (other / "scan.txt").read_bytes() == other_text
    assert history.total_found == 1
    assert all(SELECTED in rec.source_path for rec in history.records)


def test_convert_only_and_unit_must_both_match(tmp_path, settings_for):
    """id: ADR-0010"""
    selected, other = two_units(tmp_path)
    (selected / "keep.txt").write_text("keep", encoding="utf-8")
    (selected / "skip.pdf").write_bytes(b"%PDF-1.4")
    (other / "keep.txt").write_text("other", encoding="utf-8")

    run_extraction(settings_for(tmp_path), only=["txt"], only_units=(SELECTED,))

    assert (selected / "keep.txt.md").exists()
    assert not (selected / "skip.pdf.md").exists()
    assert not (other / "keep.txt.md").exists()


def test_convert_missing_unit_refuses_and_does_not_walk(
    tmp_path, settings_for, monkeypatch, capsys
):
    """id: ADR-0010"""
    selected, _other = two_units(tmp_path)
    (selected / "scan.txt").write_text("ocr junk", encoding="utf-8")
    calls: list[object] = []
    original = ArchiveStorage.find_convertible_attachments

    def wrapped(self, suffixes, *, unit_dirs=None):
        calls.append(unit_dirs)
        return original(self, suffixes, unit_dirs=unit_dirs)

    monkeypatch.setattr(ArchiveStorage, "find_convertible_attachments", wrapped)

    history = run_extraction(settings_for(tmp_path), only_units=("does_not_exist",))

    assert calls == []
    assert history.total_found == 0
    assert not (selected / "scan.txt.md").exists()
    assert "No unit named" in capsys.readouterr().out


def test_summarize_only_unit_is_the_only_one_in_the_processing_loop(
    tmp_path, settings_for, monkeypatch
):
    """id: ADR-0010"""
    selected, other = two_units(tmp_path)
    before = (other / "analysis.json").read_bytes()
    mtime = (other / "analysis.json").stat().st_mtime
    seen: list[Path] = []
    original = ArchiveStorage.load_unit

    def wrapped(self, unit_dir, translation_languages=()):
        seen.append(Path(unit_dir))
        return original(self, unit_dir, translation_languages)

    monkeypatch.setattr(ArchiveStorage, "load_unit", wrapped)
    patch_provider(monkeypatch, FakeProvider())

    process_mailbox_timeline(
        settings_for(tmp_path, **{"analysis.strategy": "structured"}),
        only_units=(SELECTED,),
    )

    assert seen == [selected]
    assert (other / "analysis.json").read_bytes() == before
    assert (other / "analysis.json").stat().st_mtime == mtime


def test_summarize_missing_unit_refuses_before_the_provider(
    tmp_path, settings_for, monkeypatch, capsys
):
    """id: ADR-0010"""
    two_units(tmp_path)
    called: list[str] = []

    def fake_provider(*_a, **_k):
        called.append("provider")
        return FakeProvider()

    monkeypatch.setattr(
        "email_to_disk.analysis.pipeline.create_provider", fake_provider
    )
    process_mailbox_timeline(settings_for(tmp_path), only_units=("does_not_exist",))

    assert called == []
    assert "No unit named" in capsys.readouterr().out


def test_summarize_only_kind_and_unit_must_both_match(
    tmp_path, settings_for, monkeypatch
):
    """id: ADR-0010"""
    from email_to_disk.analysis.schema import EventKind

    selected = unit(
        tmp_path,
        SELECTED,
        events=[event(kind=EventKind.PAYMENT)],
    )
    other = unit(
        tmp_path,
        OTHER,
        events=[event(kind=EventKind.STATEMENT)],
    )
    before = (other / "analysis.json").read_bytes()
    seen: list[Path] = []
    original = ArchiveStorage.load_unit

    def wrapped(self, unit_dir, translation_languages=()):
        seen.append(Path(unit_dir))
        return original(self, unit_dir, translation_languages)

    monkeypatch.setattr(ArchiveStorage, "load_unit", wrapped)
    patch_provider(monkeypatch, FakeProvider())

    process_mailbox_timeline(
        settings_for(tmp_path, force=True, **{"analysis.strategy": "structured"}),
        only_units=(SELECTED,),
        only_kinds=("statement",),
    )

    assert seen == [selected]
    assert (other / "analysis.json").read_bytes() == before


def test_unit_dest_does_not_clobber_llm_host():
    """`--unit` must not clobber llm.host via CLI_ARG_MAPPING (the --bind trap).

    id: ADR-0010
    """
    from email_to_disk.cli import build_parser

    converted = build_parser().parse_args(
        ["convert", "--unit", SELECTED, "--unit", OTHER]
    )
    assert converted.only_units == [SELECTED, OTHER]
    assert "only_units" not in CLI_ARG_MAPPING
    assert not hasattr(converted, "host")
    assert not hasattr(converted, "unit")

    summarised = build_parser().parse_args(["summarize", "--unit", SELECTED])
    assert summarised.only_units == [SELECTED]
    assert summarised.host is None
    assert not hasattr(summarised, "unit")


def test_convert_and_summarize_pass_unit_through(tmp_path, settings_for, monkeypatch):
    """id: ADR-0010"""
    from email_to_disk.cli import build_parser, run_convert, run_summarize

    converted: dict[str, object] = {}
    monkeypatch.setattr(
        "email_to_disk.cli.run_extraction",
        lambda settings, only=None, only_units=(), **_k: converted.update(
            only_units=only_units
        ),
    )
    args = build_parser().parse_args(["convert", "--unit", SELECTED])
    run_convert(settings_for(tmp_path), args)
    assert converted["only_units"] == (SELECTED,)

    summarised: dict[str, object] = {}
    monkeypatch.setattr(
        "email_to_disk.cli.process_mailbox_timeline",
        lambda settings, **kwargs: summarised.update(kwargs),
    )
    args = build_parser().parse_args(
        ["summarize", "--unit", SELECTED, "--only-kind", "payment"]
    )
    run_summarize(settings_for(tmp_path), args)
    assert summarised["only_units"] == (SELECTED,)
    assert summarised["only_kinds"] == ("payment",)


def test_stats_counts_the_attachments_of_every_format_convert_reads(
    tmp_path, settings_for, capsys
):
    """`corpus stats` passes the registry's suffixes, which storage no longer looks up.

    id: ADR-0003
    """
    from email_to_disk.cli import run_stats

    selected, other = two_units(tmp_path)
    (selected / "scan.txt").write_text("ocr junk a", encoding="utf-8")
    (other / "notes.docx").write_bytes(b"PK")

    run_stats(settings_for(tmp_path))

    assert "Total Attachments Found  : 2" in capsys.readouterr().out
