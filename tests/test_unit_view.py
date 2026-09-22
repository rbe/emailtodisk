"""``unit_detail``: one archive-relative path, as a dict, with no socket."""

from __future__ import annotations

import json

from email_to_disk.archive.storage import ArchiveStorage, EMAIL_SUMMARY_FILENAME
from email_to_disk.index.build import build_index
from email_to_disk.index.unit_view import EXCERPT_CAP, unit_detail, unit_file
from tests.test_index_query import ANNA, corpus, event, unit


def test_unit_detail_returns_gist_and_events(tmp_path):
    root = corpus(tmp_path)
    payload = unit_detail(root, "2024-01-15_0930_a_1001")

    assert "error" not in payload
    assert payload["path"] == "2024-01-15_0930_a_1001"
    assert payload["gist"] == "a gist"
    assert payload["source_kind"] == "mail"
    assert payload["register"] == "correspondence"
    assert payload["events"][0]["description"] == "Rechnung 4711 ist strittig"
    assert payload["events"][0]["kind"] == "payment"
    assert any(p["address"] == "anna@example.test" for p in payload["participants"])
    assert payload["excerpt"] == "the quoted span"
    assert payload["body"] == "the quoted span"
    assert "summary" in payload
    assert payload["thread_mates"] == []


def test_unit_detail_accepts_archive_storage(tmp_path):
    root = corpus(tmp_path)
    payload = unit_detail(ArchiveStorage(root), "2024-01-15_0930_a_1001")
    assert payload["gist"] == "a gist"


def test_unit_detail_returns_body_and_capped_summary(tmp_path):
    from tests.test_index_query import BODY

    folder = unit(tmp_path, "2024-01-15_0930_a_1001", [ANNA], [event()])
    (folder / EMAIL_SUMMARY_FILENAME).write_text("S" * (EXCERPT_CAP + 50), encoding="utf-8")

    payload = unit_detail(tmp_path, "2024-01-15_0930_a_1001")

    assert payload["body"] == "the quoted span"
    assert payload["summary"] == "S" * EXCERPT_CAP
    assert payload["excerpt"] == "the quoted span"


def test_unit_detail_caps_a_long_body(tmp_path):
    from tests.test_index_query import BODY

    folder = unit(tmp_path, "2024-01-15_0930_a_1001", [ANNA], [event()])
    (folder / BODY).write_text("B" * (EXCERPT_CAP + 20), encoding="utf-8")

    payload = unit_detail(tmp_path, "2024-01-15_0930_a_1001")

    assert payload["body"] == "B" * EXCERPT_CAP
    assert payload["excerpt"] == payload["body"]


def test_unit_detail_refuses_a_path_that_escapes_the_archive(tmp_path):
    root = corpus(tmp_path)
    for bad in (
        "..",
        "../",
        "../../etc/passwd",
        "/etc/passwd",
        "2024-01-15_0930_a_1001/../../tmp",
        "foo/../../../etc",
    ):
        payload = unit_detail(root, bad)
        assert payload["error"] == "Unit path is outside the archive."
        assert payload["status"] == 400
        assert "gist" not in payload


def test_unit_detail_is_404_when_the_unit_is_missing(tmp_path):
    root = corpus(tmp_path)
    payload = unit_detail(root, "2024-01-15_0930_nope")
    assert payload["status"] == 404
    assert "No unit at" in payload["error"]


def test_unit_detail_includes_thread_mates(tmp_path):
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [ANNA],
        [event()],
        message_id="<a@example.test>",
    )
    unit(
        tmp_path,
        "2024-01-16_0930_b_1002",
        [ANNA],
        [event()],
        date="2024-01-16T09:30:00",
        message_id="<b@example.test>",
        in_reply_to=["<a@example.test>"],
    )
    build_index(ArchiveStorage(tmp_path))
    payload = unit_detail(tmp_path, "2024-01-16_0930_b_1002")
    assert payload["thread_mates"] == ["2024-01-15_0930_a_1001"]


def test_unit_detail_lists_an_attachment(tmp_path):
    folder = unit(tmp_path, "2024-01-15_0930_a_1001", [ANNA], [event()])
    (folder / "invoice.pdf").write_bytes(b"%PDF-1.4 test")
    meta = json.loads((folder / "unit_metadata.json").read_text(encoding="utf-8"))
    meta["attachments"] = ["invoice.pdf"]
    (folder / "unit_metadata.json").write_text(json.dumps(meta), encoding="utf-8")

    payload = unit_detail(tmp_path, "2024-01-15_0930_a_1001")
    names = {row["filename"]: row for row in payload["files"]}
    assert "invoice.pdf" in names
    assert names["invoice.pdf"]["role"] == "input"
    assert names["invoice.pdf"]["kind"] == "pdf"
    assert names["invoice.pdf"]["path"] == "2024-01-15_0930_a_1001/invoice.pdf"
    assert names["message_body.txt"]["kind"] == "body"


def test_unit_file_serves_bytes_inside_a_unit(tmp_path):
    folder = unit(tmp_path, "2024-01-15_0930_a_1001", [ANNA], [event()])
    (folder / "invoice.pdf").write_bytes(b"%PDF-1.4 test")

    payload = unit_file(tmp_path, "2024-01-15_0930_a_1001/invoice.pdf")
    assert "error" not in payload
    assert payload["body"] == b"%PDF-1.4 test"
    assert payload["content_type"] == "application/pdf"
    assert "invoice.pdf" in payload["disposition"]


def test_unit_file_refuses_a_path_that_escapes_the_archive(tmp_path):
    unit(tmp_path, "2024-01-15_0930_a_1001", [ANNA], [event()])
    payload = unit_file(tmp_path, "../secret.pdf")
    assert payload["status"] == 400


def test_unit_file_refuses_a_file_that_is_not_in_a_unit(tmp_path):
    unit(tmp_path, "2024-01-15_0930_a_1001", [ANNA], [event()])
    (tmp_path / "people.json").write_text("{}", encoding="utf-8")
    payload = unit_file(tmp_path, "people.json")
    assert payload["status"] == 404
    assert "not inside a unit" in payload["error"]
