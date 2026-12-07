"""A fetched web page is the unit kind ``webpage``, and ``corpus upgrade`` rewrites older ones."""

from __future__ import annotations

import json
from pathlib import Path

from email_to_disk.archive.nest_sources import classify_metadata
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.archive.units import (
    UNIT_METADATA_FILENAME,
    UnitKind,
    UnitMetadata,
    read_unit_kind,
)
from email_to_disk.cli import COMMANDS_BY_NAME, build_parser
from email_to_disk.settings import PipelineSettings


def unit(root: Path, name: str, metadata: dict) -> Path:
    folder = root / "2024-05-01" / name
    folder.mkdir(parents=True)
    (folder / UNIT_METADATA_FILENAME).write_text(json.dumps(metadata), encoding="utf-8")
    return folder


def kind_on_disk(folder: Path) -> str:
    return json.loads((folder / UNIT_METADATA_FILENAME).read_text(encoding="utf-8"))[
        "kind"
    ]


def upgrade(root: Path, *flags: str) -> None:
    args = build_parser().parse_args(["upgrade", *flags])
    COMMANDS_BY_NAME["upgrade"].run(PipelineSettings(output_dir=root), args)


def test_unit_metadata_holds_each_shared_default_once():
    """id: ADR-0005"""
    empty = UnitMetadata.from_dict(None)
    assert (empty.kind, empty.kind_recorded, empty.conversation) == (
        UnitKind.MAIL,
        False,
        "",
    )
    unknown = UnitMetadata.from_dict({"kind": "fax", "conversation": None})
    assert (unknown.kind, unknown.kind_recorded, unknown.conversation) == (
        UnitKind.MAIL,
        False,
        "",
    )
    page = UnitMetadata.from_dict(
        {"kind": "webpage", "source_url": "https://example.test/a", "title": "A"}
    )
    assert (page.kind, page.kind_recorded, page.source_url) == (
        UnitKind.WEBPAGE,
        True,
        "https://example.test/a",
    )
    assert page.raw["title"] == "A"
    assert read_unit_kind({"kind": "webpage"}) is UnitKind.WEBPAGE


def test_nest_files_a_webpage_where_it_files_a_document(tmp_path):
    """id: ADR-0005"""
    assert classify_metadata(tmp_path, {"kind": "webpage"}) == "document"
    assert classify_metadata(tmp_path, {"kind": "fax"}) == "not mail"
    assert classify_metadata(tmp_path, {"uid": 7}) == "mail"


def test_read_metadata_returns_none_without_a_metadata_file(tmp_path):
    """id: ADR-0005"""
    assert ArchiveStorage.read_metadata(tmp_path) is None


def test_upgrade_dry_run_names_each_old_page_and_writes_nothing(tmp_path, capsys):
    """id: ADR-0005"""
    page = unit(
        tmp_path,
        "2024-05-01_1200_hinweis_0001",
        {"kind": "document", "source_url": "https://example.test/hinweis"},
    )
    upgrade(tmp_path, "--dry-run")
    out = capsys.readouterr().out
    assert "Would set kind webpage: 2024-05-01/2024-05-01_1200_hinweis_0001" in out
    assert "1 unit(s) would be upgraded. Nothing was written." in out
    assert kind_on_disk(page) == "document"


def test_upgrade_rewrites_only_old_pages_and_then_finds_nothing(tmp_path, capsys):
    """id: ADR-0005"""
    page = unit(
        tmp_path,
        "2024-05-01_1200_hinweis_0001",
        {
            "kind": "document",
            "source_url": "https://example.test/hinweis",
            "title": "Hinweis",
        },
    )
    scan = unit(
        tmp_path,
        "2024-05-01_1300_scan_0002",
        {"kind": "document", "source_path": "/home/someone/Scans/scan"},
    )
    chat = unit(tmp_path, "2024-05-01_1400_Bob-1-1_c1", {"kind": "chat"})

    upgrade(tmp_path)
    out = capsys.readouterr().out
    assert "1 unit(s) upgraded. Run 'corpus index' to rebuild the index." in out
    assert (kind_on_disk(page), kind_on_disk(scan), kind_on_disk(chat)) == (
        "webpage",
        "document",
        "chat",
    )
    stored = json.loads((page / UNIT_METADATA_FILENAME).read_text(encoding="utf-8"))
    assert stored["title"] == "Hinweis"

    upgrade(tmp_path)
    assert "Nothing to upgrade." in capsys.readouterr().out
