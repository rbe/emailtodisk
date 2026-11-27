"""A hand-corrected sidecar is kept by a re-run (feature 41, step 1).

`convert --force` and the workshop's Redo -> convert re-extract and write
whenever the new text differs from the file on disk, and a corrected sidecar
always differs - so the correction was exactly what got overwritten, without a
word. The manifest now records the digest of what `convert` wrote; a file that
no longer has it was edited, and is kept until `--discard-edits` says otherwise.

Plain-text attachments throughout: the default registry reads them with no OCR.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from email_to_disk.archive.provenance import (
    GENERATOR,
    MANIFEST_VERSION,
    SIDECAR_MANIFEST_NAME,
    SidecarRecord,
    hand_edited_sidecars,
    is_hand_edited,
    read_manifest,
    render_manifest,
    sidecar_digest,
)
from email_to_disk.archive.storage import ArchiveStorage, is_pipeline_output
from email_to_disk.convert import sidecar as sidecar_module
from email_to_disk.convert.base import ConversionResult, Converter
from email_to_disk.convert.driver import (
    kept_hand_edited,
    mark_hand_edited,
    run_extraction,
)
from email_to_disk.convert.plain import PlainTextConverter
from email_to_disk.convert.registry import ConverterRegistry
from email_to_disk.convert.sidecar import STATUS_KEPT_EDITED
from email_to_disk.convert.registry import default_registry

#: The suffix set `convert` and `stats` pass: every format a registered extractor reads.
SUFFIXES = default_registry().suffixes()

UNIT = "2024-01-15_0930_a_1001"
ORIGINAL = "Rechnung vom 15.05.2026, zahlbar bis 15.05.2026."
CORRECTED = "Rechnung vom 15.03.2026, zahlbar bis 15.03.2026."


def sha(data: bytes | str) -> str:
    raw = data.encode("utf-8") if isinstance(data, str) else data
    return hashlib.sha256(raw).hexdigest()


def make_unit(root: Path, name: str = UNIT, **metadata) -> Path:
    folder = root / name
    folder.mkdir(parents=True)
    (folder / "message_body.txt").write_text("siehe Anhang", encoding="utf-8")
    (folder / "unit_metadata.json").write_text(
        json.dumps({"kind": "mail", "subject": "Rechnung", **metadata}),
        encoding="utf-8",
    )
    return folder


def converted_unit(root: Path, settings_for, text: str = ORIGINAL) -> Path:
    folder = make_unit(root)
    (folder / "scan.txt").write_text(text, encoding="utf-8")
    run_extraction(settings_for(root))
    assert (folder / "scan.txt.md").read_text(encoding="utf-8") == text
    return folder


def edit(sidecar: Path, text: str = CORRECTED) -> bytes:
    sidecar.write_text(text, encoding="utf-8")
    return sidecar.read_bytes()


def row(folder: Path, name: str = "scan.txt.md") -> SidecarRecord:
    return read_manifest(folder)[name]


def strip_digests(folder: Path) -> None:
    """What a manifest written before the digest existed looks like."""
    payload = json.loads((folder / SIDECAR_MANIFEST_NAME).read_text(encoding="utf-8"))
    for entry in payload["sidecars"].values():
        entry.pop("sha256", None)
        entry.pop("hand_edited", None)
    (folder / SIDECAR_MANIFEST_NAME).write_text(json.dumps(payload), encoding="utf-8")


def hidden_copies(folder: Path) -> list[Path]:
    return sorted(folder.glob(".scan.txt.md.edited-*"))


# ── The manifest ──────────────────────────────────────────────────────────


def test_the_digest_and_the_mark_round_trip_through_the_manifest(tmp_path):
    """id: ADR-0006"""
    records = {
        "a.pdf.md": SidecarRecord(
            source_file="a.pdf", sha256=sha("a"), hand_edited=True
        ),
        "b.pdf.md": SidecarRecord(source_file="b.pdf", sha256=sha("b")),
    }
    (tmp_path / SIDECAR_MANIFEST_NAME).write_text(
        render_manifest(records), encoding="utf-8"
    )

    assert read_manifest(tmp_path) == records
    payload = json.loads((tmp_path / SIDECAR_MANIFEST_NAME).read_text(encoding="utf-8"))
    assert payload["manifest_version"] == MANIFEST_VERSION == 1
    assert payload["sidecars"]["a.pdf.md"]["hand_edited"] is True


def test_a_manifest_without_the_new_fields_still_reads(tmp_path):
    """id: ADR-0006"""
    (tmp_path / SIDECAR_MANIFEST_NAME).write_text(
        json.dumps(
            {
                "generated_by": GENERATOR,
                "manifest_version": 1,
                "sidecars": {
                    "old.pdf.md": {"source_file": "old.pdf", "status": "converted"},
                    "junk.pdf.md": {
                        "source_file": "junk.pdf",
                        "sha256": "not-a-digest",
                        "hand_edited": "yes",
                    },
                },
            }
        ),
        encoding="utf-8",
    )

    records = read_manifest(tmp_path)
    assert records["old.pdf.md"].sha256 == ""
    assert records["old.pdf.md"].hand_edited is False
    # Neither value can be what convert wrote, and keeping them would make
    # `--force` refuse a file nobody touched.
    assert records["junk.pdf.md"].sha256 == ""
    assert records["junk.pdf.md"].hand_edited is False


def test_is_hand_edited_needs_a_mark_or_a_digest_that_no_longer_matches(tmp_path):
    """id: ADR-0006"""
    path = tmp_path / "a.pdf.md"
    path.write_text("as written", encoding="utf-8")

    assert not is_hand_edited(None, path)
    assert not is_hand_edited(SidecarRecord(source_file="a.pdf"), path)
    assert not is_hand_edited(
        SidecarRecord(source_file="a.pdf", sha256=sha("as written")), path
    )
    assert is_hand_edited(SidecarRecord(source_file="a.pdf", sha256=sha("other")), path)
    assert is_hand_edited(
        SidecarRecord(source_file="a.pdf", sha256=sha("as written"), hand_edited=True),
        path,
    )


def test_sidecar_digest_is_empty_for_a_file_that_cannot_be_read(tmp_path):
    """id: ADR-0006"""
    assert sidecar_digest(tmp_path / "missing.md") == ""
    (tmp_path / "x.md").write_bytes(b"abc")
    assert sidecar_digest(tmp_path / "x.md") == sha(b"abc")


def test_hand_edited_sidecars_returns_exactly_the_edited_names(tmp_path):
    """id: ADR-0006"""
    for name in ("same", "changed", "legacy", "marked"):
        (tmp_path / f"{name}.pdf.md").write_text("on disk", encoding="utf-8")
    records = {
        "same.pdf.md": SidecarRecord(source_file="same.pdf", sha256=sha("on disk")),
        "changed.pdf.md": SidecarRecord(
            source_file="changed.pdf", sha256=sha("as written")
        ),
        "legacy.pdf.md": SidecarRecord(source_file="legacy.pdf"),
        "marked.pdf.md": SidecarRecord(
            source_file="marked.pdf", sha256=sha("on disk"), hand_edited=True
        ),
        # A row for a file since deleted describes nothing to show.
        "gone.pdf.md": SidecarRecord(
            source_file="gone.pdf", sha256=sha("x"), hand_edited=True
        ),
    }
    (tmp_path / SIDECAR_MANIFEST_NAME).write_text(
        render_manifest(records), encoding="utf-8"
    )

    assert hand_edited_sidecars(tmp_path) == {"changed.pdf.md", "marked.pdf.md"}
    assert hand_edited_sidecars(tmp_path / "no-such-folder") == set()


# ── What convert records ──────────────────────────────────────────────────


def test_a_conversion_records_the_digest_of_the_bytes_it_wrote(tmp_path, settings_for):
    """id: ADR-0006"""
    folder = converted_unit(tmp_path, settings_for)

    recorded = row(folder)
    assert recorded.sha256 == sha((folder / "scan.txt.md").read_bytes())
    assert recorded.hand_edited is False


def test_an_unchanged_reextraction_records_the_digest(tmp_path, settings_for, capsys):
    """id: ADR-0006"""
    folder = converted_unit(tmp_path, settings_for)
    strip_digests(folder)
    before = (folder / "scan.txt.md").stat().st_mtime_ns
    capsys.readouterr()

    run_extraction(settings_for(tmp_path, force=True))

    assert (
        f" Unchanged: {UNIT}/scan.txt (re-extracted, same text)\n"
        in capsys.readouterr().out
    )
    assert (folder / "scan.txt.md").stat().st_mtime_ns == before
    assert row(folder).sha256 == sha(ORIGINAL)


def test_a_skip_carries_a_recorded_digest_forward_unchanged(tmp_path, settings_for):
    """id: ADR-0006"""
    folder = converted_unit(tmp_path, settings_for)
    edit(folder / "scan.txt.md")
    # The plain run keeps the edited file; nothing re-baselines it.
    run_extraction(settings_for(tmp_path))
    assert row(folder).sha256 == sha(ORIGINAL)


def test_a_legacy_row_is_baselined_on_a_plain_skip_and_then_force_replaces_it(
    tmp_path, settings_for
):
    """Decision 6(a): no digest is no claim. The bytes found are the baseline.

    id: ADR-0006
    """
    folder = converted_unit(tmp_path, settings_for)
    edit(folder / "scan.txt.md")
    strip_digests(folder)

    history = run_extraction(settings_for(tmp_path))
    assert [r.status for r in history.records] == ["skipped"]
    assert row(folder).sha256 == sha(CORRECTED)

    history = run_extraction(settings_for(tmp_path, force=True))
    assert [r.status for r in history.records] == ["converted"]
    assert (folder / "scan.txt.md").read_text(encoding="utf-8") == ORIGINAL
    assert row(folder).sha256 == sha(ORIGINAL)
    assert hidden_copies(folder) == []


def test_an_archive_with_no_manifest_is_baselined_too(tmp_path, settings_for):
    """id: ADR-0006"""
    folder = make_unit(tmp_path)
    (folder / "scan.txt").write_text(ORIGINAL, encoding="utf-8")
    (folder / "scan.txt.md").write_text(CORRECTED, encoding="utf-8")

    run_extraction(settings_for(tmp_path))

    assert row(folder).sha256 == sha(CORRECTED)
    assert row(folder).status == "skipped"


# ── Kept: plain, --force, --retry-failed, workers, the workshop ───────────


def test_a_hand_edited_sidecar_survives_force_and_the_run_names_it(
    tmp_path, settings_for, capsys
):
    """id: ADR-0006"""
    folder = converted_unit(tmp_path, settings_for)
    human = edit(folder / "scan.txt.md")
    capsys.readouterr()

    history = run_extraction(settings_for(tmp_path, force=True))

    out = capsys.readouterr().out
    assert (folder / "scan.txt.md").read_bytes() == human
    assert (
        f" Kept hand-edited: {UNIT}/scan.txt.md (pass --discard-edits to replace it)\n"
        in out
    )
    assert " Kept (Hand-Edited)       : 1\n" in out
    assert [r.status for r in history.records] == [STATUS_KEPT_EDITED]
    assert kept_hand_edited(history) == [f"{UNIT}/scan.txt.md"]
    assert history.failed == 0
    assert history.converted == 0
    assert row(folder).sha256 == sha(ORIGINAL)
    assert hidden_copies(folder) == []


def test_verbose_lists_each_kept_sidecar_by_path(tmp_path, settings_for, capsys):
    """id: ADR-0006"""
    folder = converted_unit(tmp_path, settings_for)
    edit(folder / "scan.txt.md")
    capsys.readouterr()

    run_extraction(settings_for(tmp_path, verbose=True))

    out = capsys.readouterr().out
    assert "HAND-EDITED SIDECARS KEPT (convert --discard-edits replaces them):" in out
    assert f"  ✎ {UNIT}/scan.txt.md\n" in out


def test_stats_prints_no_kept_line_it_never_checked(tmp_path, settings_for, capsys):
    """id: ADR-0006"""
    from email_to_disk.convert.driver import print_stats_summary

    folder = converted_unit(tmp_path, settings_for)
    edit(folder / "scan.txt.md")
    storage = ArchiveStorage(tmp_path)
    capsys.readouterr()

    print_stats_summary(storage.load_history(SUFFIXES), storage=storage)

    assert "Kept (Hand-Edited)" not in capsys.readouterr().out


def test_a_kept_sidecar_is_checked_before_extraction(tmp_path, settings_for):
    """A long OCR whose result is then not written is wasted minutes.

    id: ADR-0006
    """
    folder = converted_unit(tmp_path, settings_for)
    edit(folder / "scan.txt.md")
    calls: list[Path] = []

    class Counting(PlainTextConverter):
        def to_markdown(self, path, settings):
            calls.append(path)
            return super().to_markdown(path, settings)

    registry = ConverterRegistry()
    registry.register(Counting())
    run_extraction(settings_for(tmp_path, force=True), registry=registry)

    assert calls == []


def test_a_plain_run_counts_an_edited_sidecar_as_kept(tmp_path, settings_for, capsys):
    """id: ADR-0006"""
    folder = converted_unit(tmp_path, settings_for)
    human = edit(folder / "scan.txt.md")
    capsys.readouterr()

    history = run_extraction(settings_for(tmp_path))

    out = capsys.readouterr().out
    assert (folder / "scan.txt.md").read_bytes() == human
    assert [r.status for r in history.records] == [STATUS_KEPT_EDITED]
    assert history.skipped == 0
    assert " Kept (Hand-Edited)       : 1\n" in out
    # Nothing was refused, so there is no per-file line to act on.
    assert "Kept hand-edited:" not in out


def test_retry_failed_never_overwrites_an_edited_sidecar(tmp_path, settings_for):
    """id: ADR-0006"""
    folder = converted_unit(tmp_path, settings_for)
    human = edit(folder / "scan.txt.md")
    (folder / "other.txt").write_text("noch nicht gelesen", encoding="utf-8")

    history = run_extraction(settings_for(tmp_path, retry_failed=True))

    assert (folder / "scan.txt.md").read_bytes() == human
    assert (folder / "other.txt.md").exists()
    by_name = {Path(r.source_path).name: r.status for r in history.records}
    assert by_name == {"other.txt": "converted", "scan.txt": STATUS_KEPT_EDITED}
    assert row(folder).sha256 == sha(ORIGINAL)


def test_workers_keep_the_edited_sidecar_and_redo_the_rest_in_a_stable_order(
    tmp_path, settings_for
):
    """id: ADR-0006"""
    folder = make_unit(tmp_path)
    for name in ("a", "b", "c", "d"):
        (folder / f"{name}.txt").write_text(f"Text {name}", encoding="utf-8")
    run_extraction(settings_for(tmp_path))
    human = edit(folder / "b.txt.md")

    history = run_extraction(
        settings_for(tmp_path, force=True, **{"extraction.workers": 4})
    )

    assert [(Path(r.source_path).name, r.status) for r in history.records] == [
        ("a.txt", "converted"),
        ("b.txt", STATUS_KEPT_EDITED),
        ("c.txt", "converted"),
        ("d.txt", "converted"),
    ]
    assert (folder / "b.txt.md").read_bytes() == human
    assert row(folder, "b.txt.md").sha256 == sha("Text b")
    assert row(folder, "c.txt.md").sha256 == sha("Text c")


def test_the_workshop_redo_convert_keeps_an_edited_sidecar_and_says_so(
    tmp_path, settings_for, capsys
):
    """id: ADR-0006"""
    from email_to_disk.serve.http import ServeRequest, dispatch

    folder = converted_unit(tmp_path, settings_for)
    human = edit(folder / "scan.txt.md")
    capsys.readouterr()

    response = dispatch(
        tmp_path,
        ServeRequest(
            "POST",
            "/api/reanalyze/convert",
            json.dumps({"path": UNIT}).encode("utf-8"),
            {"Host": "127.0.0.1:8765"},
            "127.0.0.1",
            8765,
        ),
        settings=settings_for(tmp_path),
    )

    assert response.status == 200, response.body
    body = json.loads(response.body)
    assert body["kept_hand_edited"] == [f"{UNIT}/scan.txt.md"]
    assert body["message"] == (
        f"Kept 1 hand-edited file; use convert --discard-edits --unit {UNIT} to replace it."
    )
    assert (folder / "scan.txt.md").read_bytes() == human
    assert f"Kept hand-edited: {UNIT}/scan.txt.md" in capsys.readouterr().out
    assert row(folder).sha256 == sha(ORIGINAL)


# ── --discard-edits ───────────────────────────────────────────────────────


def test_discard_edits_sets_the_human_version_aside_and_writes_fresh_text(
    tmp_path, settings_for, capsys
):
    """id: ADR-0006"""
    folder = converted_unit(tmp_path, settings_for)
    human = edit(folder / "scan.txt.md")
    capsys.readouterr()

    history = run_extraction(settings_for(tmp_path, force=True), discard_edits=True)

    out = capsys.readouterr().out
    [copy] = hidden_copies(folder)
    assert copy.read_bytes() == human
    assert copy.name.startswith(".scan.txt.md.edited-")
    assert len(copy.name) == len(".scan.txt.md.edited-") + len("20261017-101200")
    assert f" Set aside hand-edited: {UNIT}/scan.txt.md -> {copy.name}\n" in out
    assert (folder / "scan.txt.md").read_text(encoding="utf-8") == ORIGINAL
    assert [r.status for r in history.records] == ["converted"]
    fresh = row(folder)
    assert fresh.sha256 == sha(ORIGINAL) != sha(human)
    assert fresh.hand_edited is False


def test_the_hidden_copy_is_never_an_input_on_the_next_run(tmp_path, settings_for):
    """id: ADR-0006"""
    folder = converted_unit(tmp_path, settings_for)
    edit(folder / "scan.txt.md")
    run_extraction(settings_for(tmp_path, force=True), discard_edits=True)
    [copy] = hidden_copies(folder)
    storage = ArchiveStorage(tmp_path)

    assert is_pipeline_output(copy)
    assert copy not in storage.find_convertible_attachments(SUFFIXES)
    assert storage.existing_sidecar_for(folder / "scan.txt") == folder / "scan.txt.md"
    loaded = storage.load_unit(folder)
    assert loaded is not None and set(loaded.documents) == {"scan.txt.md"}

    for settings in (settings_for(tmp_path), settings_for(tmp_path, force=True)):
        history = run_extraction(settings)
        assert [Path(r.source_path).name for r in history.records] == ["scan.txt"]
    assert hidden_copies(folder) == [copy]
    assert SIDECAR_MANIFEST_NAME in {p.name for p in folder.iterdir()}
    assert set(read_manifest(folder)) == {"scan.txt.md"}


def test_discard_edits_without_force_redoes_only_the_edited_sidecars(
    tmp_path, settings_for
):
    """id: ADR-0006"""
    folder = make_unit(tmp_path)
    (folder / "a.txt").write_text("Text a", encoding="utf-8")
    (folder / "b.txt").write_text("Text b", encoding="utf-8")
    run_extraction(settings_for(tmp_path))
    edit(folder / "b.txt.md")
    untouched = (folder / "a.txt.md").stat().st_mtime_ns

    history = run_extraction(settings_for(tmp_path), discard_edits=True)

    assert {Path(r.source_path).name: r.status for r in history.records} == {
        "a.txt": "skipped",
        "b.txt": "converted",
    }
    assert (folder / "b.txt.md").read_text(encoding="utf-8") == "Text b"
    assert (folder / "a.txt.md").stat().st_mtime_ns == untouched
    assert len(list(folder.glob(".b.txt.md.edited-*"))) == 1


class Toggle(Converter):
    """Reads plain text until told to fail, as an extractor regression would."""

    name = "toggle"
    suffixes = (".txt",)
    failing = False

    def to_markdown(self, path, settings):
        if self.failing:
            return ConversionResult.failure(self.name, "nothing readable")
        return ConversionResult.success(path.read_text(encoding="utf-8"), self.name)


def test_a_failed_reextraction_puts_the_human_version_back(
    tmp_path, settings_for, capsys
):
    """id: ADR-0006"""
    folder = make_unit(tmp_path)
    (folder / "scan.txt").write_text(ORIGINAL, encoding="utf-8")
    converter = Toggle()
    registry = ConverterRegistry()
    registry.register(converter)
    run_extraction(settings_for(tmp_path), registry=registry)
    human = edit(folder / "scan.txt.md")
    converter.failing = True
    capsys.readouterr()

    history = run_extraction(
        settings_for(tmp_path, force=True), registry=registry, discard_edits=True
    )

    out = capsys.readouterr().out
    assert [r.status for r in history.records] == ["failed"]
    assert (folder / "scan.txt.md").read_bytes() == human
    assert hidden_copies(folder) == []
    assert f" Restored hand-edited: {UNIT}/scan.txt.md (nothing replaced it)\n" in out
    # The sidecar of the earlier success is still on disk, so its row is kept
    # rather than replaced by a failed one (feature 42): a failed row would
    # drop the file from `written_sidecars`. It keeps the digest, so the file
    # is still protected, and says why this attempt failed.
    assert row(folder).status == "converted"
    assert row(folder).last_error
    assert row(folder).sha256 == sha(ORIGINAL)
    converter.failing = False
    history = run_extraction(settings_for(tmp_path, force=True), registry=registry)
    assert [r.status for r in history.records] == [STATUS_KEPT_EDITED]
    assert (folder / "scan.txt.md").read_bytes() == human


def test_setting_aside_never_overwrites_an_earlier_copy(tmp_path, monkeypatch):
    """id: ADR-0006"""
    sidecar = tmp_path / "scan.txt.md"
    sidecar.write_text("second edit", encoding="utf-8")
    earlier = tmp_path / ".scan.txt.md.edited-20261017-101200"
    earlier.write_text("first edit", encoding="utf-8")
    monkeypatch.setattr(
        sidecar_module,
        "edited_copy_name",
        lambda name, moment=None: f".{name}.edited-20261017-101200",
    )

    moved = sidecar_module._set_aside(sidecar)

    assert moved == tmp_path / ".scan.txt.md.edited-20261017-101200-2"
    assert moved.read_text(encoding="utf-8") == "second edit"
    assert earlier.read_text(encoding="utf-8") == "first edit"
    assert not sidecar.exists()


# ── --mark-edited ─────────────────────────────────────────────────────────


def test_mark_edited_protects_a_file_that_matches_its_baseline(tmp_path, settings_for):
    """Edited before digests existed: the baseline is the edit, so only the owner knows.

    id: ADR-0006
    """
    folder = converted_unit(tmp_path, settings_for)
    human = edit(folder / "scan.txt.md")
    strip_digests(folder)
    run_extraction(settings_for(tmp_path))
    assert row(folder).sha256 == sha(human)

    marked = mark_hand_edited(settings_for(tmp_path), [f"{UNIT}/scan.txt.md"])

    assert marked == [folder.resolve() / "scan.txt.md"]
    assert row(folder).hand_edited is True
    assert row(folder).sha256 == sha(human)
    history = run_extraction(settings_for(tmp_path, force=True))
    assert [r.status for r in history.records] == [STATUS_KEPT_EDITED]
    assert (folder / "scan.txt.md").read_bytes() == human
    assert row(folder).hand_edited is True


def test_mark_edited_creates_a_row_naming_the_attachment(tmp_path, settings_for):
    """id: ADR-0006"""
    folder = make_unit(tmp_path)
    (folder / "scan.txt").write_text(ORIGINAL, encoding="utf-8")
    (folder / "scan.txt.md").write_text(CORRECTED, encoding="utf-8")

    mark_hand_edited(settings_for(tmp_path), [str(folder / "scan.txt.md")])

    marked = row(folder)
    assert marked.source_file == "scan.txt"
    assert marked.hand_edited is True
    # The bytes are the owner's, and a digest means what convert wrote.
    assert marked.sha256 == ""


def test_mark_edited_accepts_a_path_relative_to_the_current_directory(
    tmp_path, settings_for, monkeypatch
):
    """id: ADR-0006"""
    folder = converted_unit(tmp_path, settings_for)
    monkeypatch.chdir(folder)

    mark_hand_edited(settings_for(tmp_path), ["scan.txt.md"])

    assert row(folder).hand_edited is True


def test_mark_edited_refuses_what_convert_does_not_write_and_then_marks_nothing(
    tmp_path, settings_for, capsys
):
    """id: ADR-0006"""
    folder = make_unit(tmp_path, documents=["brief.txt.md"])
    (folder / "scan.txt").write_text(ORIGINAL, encoding="utf-8")
    (folder / "brief.txt").write_text("Brief", encoding="utf-8")
    (folder / "brief.txt.md").write_text("the sender's own Markdown", encoding="utf-8")
    (folder / "notes.md").write_text("no attachment converts to this", encoding="utf-8")
    run_extraction(settings_for(tmp_path))
    outside = tmp_path.parent / "outside.md"
    outside.write_text("x", encoding="utf-8")
    capsys.readouterr()

    marked = mark_hand_edited(
        settings_for(tmp_path),
        [
            f"{UNIT}/scan.txt.md",
            f"{UNIT}/brief.txt.md",
            f"{UNIT}/notes.md",
            f"{UNIT}/message_body.txt",
            f"{UNIT}/missing.txt.md",
            str(outside),
        ],
    )

    out = capsys.readouterr().out
    assert marked == []
    assert row(folder).hand_edited is False
    assert f"Refused {UNIT}/brief.txt.md: acquisition recorded it" in out
    assert f"Refused {UNIT}/notes.md: no attachment" in out
    assert f"Refused {UNIT}/message_body.txt: a sidecar is the .md file" in out
    assert f"Refused {UNIT}/missing.txt.md: no such file" in out
    assert f"Refused {outside}: not inside the archive" in out
    assert "Nothing was marked." in out
    assert f"Refused {UNIT}/scan.txt.md" not in out


# ── The command line ──────────────────────────────────────────────────────


def test_convert_mark_edited_marks_and_converts_nothing(tmp_path, settings_for, capsys):
    """id: ADR-0006"""
    from email_to_disk.cli import build_parser, run_convert

    folder = converted_unit(tmp_path, settings_for)
    (folder / "new.txt").write_text("noch nicht gelesen", encoding="utf-8")
    capsys.readouterr()

    args = build_parser().parse_args(
        ["convert", "--mark-edited", f"{UNIT}/scan.txt.md", "--dir", str(tmp_path)]
    )
    assert args.mark_edited == [f"{UNIT}/scan.txt.md"]
    run_convert(settings_for(tmp_path), args)

    out = capsys.readouterr().out
    assert f"Marked hand-edited: {UNIT}/scan.txt.md" in out
    assert row(folder).hand_edited is True
    assert not (folder / "new.txt.md").exists()


@pytest.mark.parametrize(
    ("extra", "overrides", "flag"),
    [
        (["--force"], {"force": True}, "--force"),
        (["--retry-failed"], {"retry_failed": True}, "--retry-failed"),
        (["--discard-edits"], {}, "--discard-edits"),
        (["--only", "pdf"], {}, "--only"),
        (["--unit", UNIT], {}, "--unit"),
    ],
)
def test_convert_mark_edited_is_refused_beside_an_option_that_converts(
    tmp_path, settings_for, capsys, extra, overrides, flag
):
    """id: ADR-0006"""
    from email_to_disk.cli import build_parser, run_convert

    folder = converted_unit(tmp_path, settings_for)
    capsys.readouterr()
    args = build_parser().parse_args(
        [
            "convert",
            "--mark-edited",
            f"{UNIT}/scan.txt.md",
            *extra,
            "--dir",
            str(tmp_path),
        ]
    )
    run_convert(settings_for(tmp_path, **overrides), args)

    out = capsys.readouterr().out
    assert f"--mark-edited converts nothing, so {flag} would be ignored" in out
    assert row(folder).hand_edited is False


def test_convert_discard_edits_is_refused_with_retry_failed(
    tmp_path, settings_for, capsys
):
    """id: ADR-0006"""
    from email_to_disk.cli import build_parser, run_convert

    folder = converted_unit(tmp_path, settings_for)
    human = edit(folder / "scan.txt.md")
    capsys.readouterr()
    args = build_parser().parse_args(
        ["convert", "--discard-edits", "--retry-failed", "--dir", str(tmp_path)]
    )
    run_convert(settings_for(tmp_path, retry_failed=True), args)

    assert "--discard-edits does nothing with --retry-failed" in capsys.readouterr().out
    assert (folder / "scan.txt.md").read_bytes() == human
    assert hidden_copies(folder) == []


def test_convert_discard_edits_reaches_the_driver(tmp_path, settings_for):
    """id: ADR-0006"""
    from email_to_disk.cli import build_parser, run_convert

    folder = converted_unit(tmp_path, settings_for)
    human = edit(folder / "scan.txt.md")
    args = build_parser().parse_args(
        ["convert", "--discard-edits", "--dir", str(tmp_path)]
    )

    run_convert(settings_for(tmp_path), args)

    assert (folder / "scan.txt.md").read_text(encoding="utf-8") == ORIGINAL
    assert [p.read_bytes() for p in hidden_copies(folder)] == [human]


def test_the_edit_options_are_on_convert_and_not_on_all():
    """id: ADR-0006"""
    from email_to_disk.cli import build_parser

    parser = build_parser()
    args = parser.parse_args(
        ["convert", "--mark-edited", "a.md", "--mark-edited", "b.md"]
    )
    assert args.mark_edited == ["a.md", "b.md"]
    assert args.discard_edits is False
    with pytest.raises(SystemExit):
        parser.parse_args(["all", "--discard-edits"])
