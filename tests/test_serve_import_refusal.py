"""The workshop's imports when an import refuses. No socket, no IMAP.

Every archive the old layout rules wrote now meets the nest refusal on its
next import, so the workshop has to say so: a conflict naming what is still to
move and ``corpus nest``, not "IMAP is not configured" and not a dead request.
"""

from __future__ import annotations

import json

import pytest

from email_to_disk.serve.http import dispatch
from tests.test_serve import _req

IMAP = {
    "imap.server": "imap.example.invalid",
    "imap.username": "user@example.invalid",
    "imap.folders": ["INBOX"],
}


def test_an_archive_nest_mail_has_not_migrated_is_a_conflict_that_names_it(
    tmp_path, settings_for, monkeypatch
):
    """id: ADR-0009"""

    def no_connection(*args, **kwargs):
        raise AssertionError("the refusal comes before any IMAP connection")

    monkeypatch.setattr(
        "email_to_disk.acquire.imap.connect_and_select_folder", no_connection
    )
    root = tmp_path / "archive"
    unit = root / "2024-01-15" / "2024-01-15_0930_Vertrag_7"
    unit.mkdir(parents=True)
    (unit / "email.eml").write_bytes(b"From: a@example.invalid\n\nbody\n")

    response = dispatch(
        root,
        _req("POST", "/api/import", {"kind": "imap", "process": False}),
        settings=settings_for(root, **IMAP),
    )

    assert response.status == 409, response.body
    error = json.loads(response.body)["error"]
    assert "would relocate the mail already exported here" in error
    assert "Its stream's directory is: user-example.invalid/INBOX\n" in error
    assert str(root.resolve()) not in error
    assert "corpus nest --dry-run" in error
    assert "not configured" not in error
    assert (unit / "email.eml").is_file()
    assert not (root / "user-example.invalid").exists()


def test_a_configuration_with_no_folder_is_still_reported_as_one(
    tmp_path, settings_for
):
    """id: ADR-0009"""
    root = tmp_path / "archive"
    root.mkdir()
    settings = settings_for(
        root,
        **{
            "imap.server": "imap.example.invalid",
            "imap.username": "user@example.invalid",
        },
    )

    response = dispatch(
        root, _req("POST", "/api/import", {"kind": "imap"}), settings=settings
    )

    assert response.status == 400
    assert "IMAP is not configured" in json.loads(response.body)["error"]


def test_a_document_waiting_at_the_archive_root_is_a_conflict_too(
    tmp_path, settings_for, monkeypatch
):
    """No mail is pending; an imported document still sits in a dated folder at
    the root. The import refuses until nest has filed it, and says so.

    id: ADR-0009
    """

    def no_connection(*args, **kwargs):
        raise AssertionError("the refusal comes before any IMAP connection")

    monkeypatch.setattr(
        "email_to_disk.acquire.imap.connect_and_select_folder", no_connection
    )
    root = tmp_path / "archive"
    letter = root / "2024-01-15" / "2024-01-15_1200_Letter_d1"
    letter.mkdir(parents=True)
    (letter / "unit_metadata.json").write_text(
        json.dumps({"kind": "document", "source_path": "/home/someone/Scans/Letter"}),
        encoding="utf-8",
    )

    response = dispatch(
        root,
        _req("POST", "/api/import", {"kind": "imap", "process": False}),
        settings=settings_for(root, **IMAP),
    )

    assert response.status == 409, response.body
    error = json.loads(response.body)["error"]
    assert "    files/Scans/: 1 unit(s)" in error
    assert "corpus nest --dry-run" in error
    assert str(root.resolve()) not in error
    assert letter.is_dir()


@pytest.mark.parametrize(
    "kind, target, source",
    [
        ("files", "email_to_disk.acquire.importer.run_import", "/somewhere/Scans"),
        (
            "chat",
            "email_to_disk.acquire.chat.importer.run_chat_import",
            "/somewhere/_chat.txt",
        ),
        (
            "url",
            "email_to_disk.acquire.import_url.run_url_import",
            "https://example.org/",
        ),
    ],
)
def test_every_import_kind_answers_its_refusal_with_a_conflict(
    tmp_path, settings_for, monkeypatch, kind, target, source
):
    """Each importer raises the same refusal once it runs the guard; the
    workshop says 409 and the refusal's own words for every kind, not IMAP's.

    id: ADR-0009
    """
    from email_to_disk.acquire.imap import RelocationRefused

    def refused(*args, **kwargs):
        raise RelocationRefused("ERROR: not nested yet. Run 'corpus nest --dry-run'.")

    monkeypatch.setattr(target, refused)
    root = tmp_path / "archive"
    root.mkdir()

    response = dispatch(
        root,
        _req("POST", "/api/import", {"kind": kind, "source": source}),
        settings=settings_for(root),
    )

    assert response.status == 409, response.body
    assert json.loads(response.body)["error"] == (
        "ERROR: not nested yet. Run 'corpus nest --dry-run'."
    )


def test_a_files_import_in_the_workshop_meets_the_same_refusal(tmp_path, settings_for):
    """The real importer, not a stand-in: import-files runs the guard itself.

    id: ADR-0009
    """
    root = tmp_path / "archive"
    waiting = root / "2024-01-15" / "2024-01-15_1400_Page_w1"
    waiting.mkdir(parents=True)
    (waiting / "unit_metadata.json").write_text(
        json.dumps({"kind": "document", "source_url": "https://www.example.org/a"}),
        encoding="utf-8",
    )
    source = tmp_path / "Steuer"
    source.mkdir()
    (source / "bescheid.txt").write_text("Bescheid", encoding="utf-8")

    response = dispatch(
        root,
        _req("POST", "/api/import", {"kind": "files", "source": str(source)}),
        settings=settings_for(root),
    )

    assert response.status == 409, response.body
    error = json.loads(response.body)["error"]
    assert "    web/www.example.org/: 1 unit(s)" in error
    assert str(root.resolve()) not in error
    assert not (root / "files").exists()


def test_an_import_that_cannot_be_processed_still_gets_an_answer(
    tmp_path, settings_for
):
    """An unknown speech engine stops --process; in a request that is a 400, not a dead socket.

    id: ADR-0009
    """
    root = tmp_path / "archive"
    source = tmp_path / "Steuer"
    source.mkdir()
    (source / "bescheid.txt").write_text("Bescheid", encoding="utf-8")

    response = dispatch(
        root,
        _req(
            "POST",
            "/api/import",
            {"kind": "files", "source": str(source), "process": True},
        ),
        settings=settings_for(root, **{"extraction.asr_engine": "nope"}),
    )

    assert response.status == 400, response.body
    error = json.loads(response.body)["error"]
    assert "Unknown speech engine 'nope'" in error
    assert "1 unit was imported; nothing was converted or summarized." in error
    assert (root / "files").is_dir()
