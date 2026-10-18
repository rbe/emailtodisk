"""The workshop's IMAP import when ``import-imap`` refuses. No socket, no IMAP.

Every archive the old layout rule wrote now meets the nest-mail refusal on its
next import, so the workshop has to say so: a conflict naming the trees and
``corpus nest-mail``, not "IMAP is not configured" and not a dead request.
"""

from __future__ import annotations

import json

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
    def no_connection(*args, **kwargs):
        raise AssertionError("the refusal comes before any IMAP connection")

    monkeypatch.setattr("email_to_disk.acquire.imap.connect_and_select_folder", no_connection)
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
    assert "corpus nest-mail --dry-run" in error
    assert "not configured" not in error
    assert (unit / "email.eml").is_file()
    assert not (root / "user-example.invalid").exists()


def test_a_configuration_with_no_folder_is_still_reported_as_one(tmp_path, settings_for):
    root = tmp_path / "archive"
    root.mkdir()
    settings = settings_for(
        root, **{"imap.server": "imap.example.invalid", "imap.username": "user@example.invalid"}
    )

    response = dispatch(root, _req("POST", "/api/import", {"kind": "imap"}), settings=settings)

    assert response.status == 400
    assert "IMAP is not configured" in json.loads(response.body)["error"]
