"""``import-* --process`` converts and summarises only the units this run wrote.

``convert`` and ``summarize`` without ``--unit`` still walk the archive. This
flag is the import-side way to name those folders, so a new document does not
pay for last year's letters.
"""

from __future__ import annotations

from email_to_disk.analysis import store
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.cli import (
    build_parser,
    run_export,
    run_import,
    run_import_chat,
    run_import_url,
)
from email_to_disk.acquire.process import process_new_units
from tests.test_index_query import event, unit as mail_unit


OTHER = "2024-02-15_0930_b_1002"


def test_process_parses_on_every_import_command():
    """id: ADR-0005"""
    parser = build_parser()
    for command, extra in (
        ("import-imap", []),
        ("import-files", ["--from", "/tmp/docs"]),
        ("import-chat", ["--from", "/tmp/chat"]),
        ("import-url", ["https://example.com/page"]),
    ):
        args = parser.parse_args([command, "--process", *extra])
        assert args.process is True, command


def test_process_and_dry_run_are_refused_before_any_write(
    tmp_path, settings_for, capsys
):
    """id: ADR-0005"""
    source = tmp_path / "docs"
    source.mkdir()
    (source / "hours.txt").write_text("hours", encoding="utf-8")
    archive = tmp_path / "archive"
    args = build_parser().parse_args(
        ["import-files", "--from", str(source), "--process", "--dry-run"]
    )
    run_import(settings_for(archive), args)
    assert "--process and --dry-run cannot be combined" in capsys.readouterr().out
    assert not archive.exists() or not any(archive.rglob("unit_metadata.json"))


def test_process_and_fingerprint_backfill_are_refused(tmp_path, settings_for, capsys):
    """id: ADR-0005"""
    args = build_parser().parse_args(
        ["import-chat", "--backfill-fingerprints", "--process"]
    )
    run_import_chat(settings_for(tmp_path / "archive"), args)
    assert (
        "--process and --backfill-fingerprints cannot be combined"
        in capsys.readouterr().out
    )


def test_nothing_new_does_not_walk_the_archive(
    tmp_path, settings_for, monkeypatch, capsys
):
    """id: ADR-0005"""
    calls: list[str] = []
    monkeypatch.setattr(
        "email_to_disk.acquire.process.run_extraction",
        lambda *a, **k: calls.append("convert"),
    )
    monkeypatch.setattr(
        "email_to_disk.acquire.process.process_mailbox_timeline",
        lambda *a, **k: calls.append("summarize"),
    )
    process_new_units(settings_for(tmp_path), [])
    assert calls == []
    assert "No new units" in capsys.readouterr().out


def test_import_files_process_leaves_a_sibling_untouched(
    tmp_path, settings_for, monkeypatch
):
    """id: ADR-0005"""
    archive = tmp_path / "archive"
    other = mail_unit(archive, OTHER, events=[event()])
    (other / "scan.txt").write_text("old sibling", encoding="utf-8")
    before = (other / "analysis.json").read_bytes()
    scan = (other / "scan.txt").read_bytes()

    source = tmp_path / "docs"
    source.mkdir()
    (source / "hours.txt").write_text(
        "Opening hours eight to sixteen.", encoding="utf-8"
    )

    def boom(*_a, **_k):
        raise AssertionError("knowledge must not create a provider")

    monkeypatch.setattr("email_to_disk.analysis.pipeline.create_provider", boom)
    args = build_parser().parse_args(
        ["import-files", "--from", str(source), "--knowledge", "--process"]
    )
    run_import(settings_for(archive), args)

    new_dirs = [p for p in ArchiveStorage(archive).list_unit_dirs() if p != other]
    assert len(new_dirs) == 1
    new = new_dirs[0]
    assert (new / "hours.txt.md").exists()
    analysis = store.load(new)
    assert analysis is not None
    assert "eight to sixteen" in analysis.gist
    assert not (other / "scan.txt.md").exists()
    assert (other / "scan.txt").read_bytes() == scan
    assert (other / "analysis.json").read_bytes() == before


def test_import_files_without_process_does_not_convert(
    tmp_path, settings_for, monkeypatch
):
    """id: ADR-0005"""
    source = tmp_path / "docs"
    source.mkdir()
    (source / "hours.txt").write_text("hours", encoding="utf-8")
    archive = tmp_path / "archive"
    called: list[str] = []
    monkeypatch.setattr(
        "email_to_disk.cli.process_new_units",
        lambda *a, **k: called.append("process"),
    )
    args = build_parser().parse_args(["import-files", "--from", str(source)])
    run_import(settings_for(archive), args)
    assert called == []
    dirs = ArchiveStorage(archive).list_unit_dirs()
    assert len(dirs) == 1
    assert not (dirs[0] / "hours.txt.md").exists()
    assert store.load(dirs[0]) is None


def test_import_imap_process_forwards_only_the_new_paths(
    tmp_path, settings_for, monkeypatch
):
    """id: ADR-0005"""
    seen: dict[str, object] = {}
    monkeypatch.setattr(
        "email_to_disk.cli.export_emails",
        lambda _settings: ["acct/folder/2024-01-15_0930_a_1001"],
    )
    monkeypatch.setattr(
        "email_to_disk.cli.process_new_units",
        lambda _settings, unit_dirs: seen.setdefault("dirs", list(unit_dirs)),
    )
    args = build_parser().parse_args(["import-imap", "--process"])
    run_export(settings_for(tmp_path), args)
    assert seen["dirs"] == ["acct/folder/2024-01-15_0930_a_1001"]


def test_import_url_process_forwards_the_new_unit(tmp_path, settings_for, monkeypatch):
    """id: ADR-0005"""
    archive = tmp_path / "archive"
    new = archive / "2024-01-15_page"
    new.mkdir(parents=True)
    seen: dict[str, object] = {}
    monkeypatch.setattr(
        "email_to_disk.acquire.import_url.run_url_import",
        lambda *_a, **_k: new,
    )
    monkeypatch.setattr(
        "email_to_disk.cli.process_new_units",
        lambda _settings, unit_dirs: seen.setdefault("dirs", list(unit_dirs)),
    )
    args = build_parser().parse_args(
        ["import-url", "https://example.com/page", "--process"]
    )
    run_import_url(settings_for(archive), args)
    assert seen["dirs"] == [new]


def test_import_chat_process_forwards_created_paths(
    tmp_path, settings_for, monkeypatch
):
    """id: ADR-0005"""
    from datetime import datetime, timedelta

    source = tmp_path / "chat"
    source.mkdir()
    stamp = datetime(2024, 3, 12, 9, 0)
    lines = []
    for i in range(4):
        lines.append(f"[{stamp:%d.%m.%Y, %H:%M:%S}] Anna: hello {i}")
        stamp += timedelta(minutes=4)
    (source / "_chat.txt").write_text("\n".join(lines), encoding="utf-8")

    seen: dict[str, object] = {}
    monkeypatch.setattr(
        "email_to_disk.cli.process_new_units",
        lambda _settings, unit_dirs: seen.setdefault("dirs", list(unit_dirs)),
    )
    args = build_parser().parse_args(
        ["import-chat", "--from", str(source), "--process"]
    )
    run_import_chat(settings_for(tmp_path / "archive"), args)
    assert len(seen["dirs"]) >= 1
    assert all(isinstance(path, str) and path for path in seen["dirs"])
