"""Every import refuses until ``corpus nest`` has run, a dry run included.

The owner chose one migration and imports that wait for it: an archive that
still holds a chat, file or web unit in a dated folder at its root would
otherwise get new units in their trees beside old ones at the root, one
source in two places. ``import-imap`` has refused since wave 52; these are
the other three. Each refuses after its arguments are checked and before it
reads its source, fetches, or writes. No socket, no model.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from email_to_disk.acquire.chat.importer import run_chat_import
from email_to_disk.acquire.imap import RelocationRefused
from email_to_disk.acquire.import_url import Fetched, run_url_import
from email_to_disk.acquire.importer import run_import
from email_to_disk.archive.units import UNIT_METADATA_FILENAME
from tests.fixtures.chat import ios_one_to_one, write_chat_export

LETTER = "2024-03-01/2024-03-01_1200_Letter_doc1"
PAGE_URL = "https://www.example.org/regeln"
PAGE = b"<!doctype html><html><head><title>Hausordnung</title></head><body>Ruhe.</body></html>"


def waiting_archive(root: Path) -> Path:
    """An archive whose root still holds an imported document: nest has a move pending."""
    unit = root / LETTER
    unit.mkdir(parents=True)
    (unit / UNIT_METADATA_FILENAME).write_text(
        json.dumps(
            {
                "kind": "document",
                "title": "Letter",
                "source_path": "/home/someone/Scans/Letter",
            }
        ),
        encoding="utf-8",
    )
    return root


def listing(root: Path) -> list[Path]:
    return sorted(path.relative_to(root) for path in root.rglob("*"))


def a_source_folder(tmp_path: Path) -> Path:
    source = tmp_path / "Steuer"
    source.mkdir()
    (source / "bescheid.txt").write_text("Bescheid 2023", encoding="utf-8")
    return source


def nest(settings) -> None:
    from email_to_disk.archive.nest import nest_archive

    nest_archive(settings)


@pytest.mark.parametrize("dry_run", [False, True], ids=["import", "dry-run"])
def test_import_files_refuses_until_nested(tmp_path, settings_for, capsys, dry_run):
    """id: ADR-0005"""
    settings = settings_for(waiting_archive(tmp_path / "archive"))
    source = a_source_folder(tmp_path)
    before = listing(tmp_path)

    with pytest.raises(RelocationRefused) as refused:
        run_import(settings, source, dry_run=dry_run)

    assert refused.value.code == 1
    assert "    files/Scans/: 1 unit(s)" in refused.value.message
    assert "corpus nest --dry-run" in refused.value.message
    assert listing(tmp_path) == before

    nest(settings)
    plan = run_import(settings, source)

    assert [Path(unit).parts[:2] for unit in plan.created] == [("files", "Steuer")]


@pytest.mark.parametrize(
    "flags",
    [{}, {"dry_run": True}, {"refresh": True}],
    ids=["import", "dry-run", "refresh"],
)
def test_import_chat_refuses_before_reading_the_export(
    tmp_path, settings_for, monkeypatch, flags
):
    """id: ADR-0005"""
    settings = settings_for(waiting_archive(tmp_path / "archive"))
    export = write_chat_export(tmp_path / "export", ios_one_to_one())
    before = listing(tmp_path)

    def unread(*args, **kwargs):
        raise AssertionError("the export is not read before the refusal")

    with monkeypatch.context() as patched:
        patched.setattr("email_to_disk.acquire.chat.importer.read_conversation", unread)
        with pytest.raises(RelocationRefused) as refused:
            run_chat_import(settings, export, **flags)

    assert "    files/Scans/: 1 unit(s)" in refused.value.message
    assert listing(tmp_path) == before, "no chat_state.json, no unit"

    nest(settings)
    report = run_chat_import(settings, export)

    assert report.created
    assert all(Path(unit).parts[0] == "whatsapp" for unit in report.created)


@pytest.mark.parametrize("dry_run", [False, True], ids=["import", "dry-run"])
def test_import_url_refuses_before_fetching(tmp_path, settings_for, dry_run):
    """id: ADR-0005"""
    settings = settings_for(waiting_archive(tmp_path / "archive"))
    fetched: list[str] = []

    def fetcher(url: str) -> Fetched:
        fetched.append(url)
        return Fetched(url=url, body=PAGE, content_type="text/html; charset=utf-8")

    before = listing(tmp_path)

    with pytest.raises(RelocationRefused) as refused:
        run_url_import(settings, PAGE_URL, dry_run=dry_run, fetcher=fetcher)

    assert "    files/Scans/: 1 unit(s)" in refused.value.message
    assert fetched == [], "nothing is fetched for an import that cannot be written"
    assert listing(tmp_path) == before

    nest(settings)
    unit_dir = run_url_import(settings, PAGE_URL, fetcher=fetcher)

    assert unit_dir is not None
    assert unit_dir.relative_to(settings.output_dir.resolve()).parts[:2] == (
        "web",
        "www.example.org",
    )


def test_a_unit_nest_only_names_does_not_block_an_import(tmp_path, settings_for):
    """A chat that records no conversation has no tree; nest names it and the
    import goes ahead, or it would refuse forever.

    id: ADR-0005
    """
    archive = tmp_path / "archive"
    unnamed = archive / "2024-03-01" / "2024-03-01_1400_Chat_1"
    unnamed.mkdir(parents=True)
    (unnamed / UNIT_METADATA_FILENAME).write_text(
        json.dumps({"kind": "chat"}), encoding="utf-8"
    )
    settings = settings_for(archive)

    plan = run_import(settings, a_source_folder(tmp_path))

    assert len(plan.created) == 1
    assert unnamed.is_dir()


def test_a_missing_source_is_still_reported_as_one(tmp_path, settings_for, capsys):
    """Argument checks come first: the refusal is for an import that could run.

    id: ADR-0005
    """
    settings = settings_for(waiting_archive(tmp_path / "archive"))

    run_import(settings, tmp_path / "no-such-folder")

    assert "is not a directory" in capsys.readouterr().out
