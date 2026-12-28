"""``unit_detail``: one archive-relative path, as a dict, with no socket."""

from __future__ import annotations

import json

from email_to_disk.archive.storage import ArchiveStorage, EMAIL_SUMMARY_FILENAME
from email_to_disk.index.build import build_index
from email_to_disk.index.unit_view import EXCERPT_CAP, unit_detail, unit_file
from tests.test_index_query import ANNA, corpus, event, unit


def test_unit_detail_returns_gist_and_events(tmp_path):
    """id: ADR-0008"""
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
    """id: ADR-0008"""
    root = corpus(tmp_path)
    payload = unit_detail(ArchiveStorage(root), "2024-01-15_0930_a_1001")
    assert payload["gist"] == "a gist"


def test_unit_detail_returns_body_and_capped_summary(tmp_path):
    """id: ADR-0008"""
    folder = unit(tmp_path, "2024-01-15_0930_a_1001", [ANNA], [event()])
    (folder / EMAIL_SUMMARY_FILENAME).write_text(
        "S" * (EXCERPT_CAP + 50), encoding="utf-8"
    )

    payload = unit_detail(tmp_path, "2024-01-15_0930_a_1001")

    assert payload["body"] == "the quoted span"
    assert payload["summary"] == "S" * EXCERPT_CAP
    assert payload["excerpt"] == "the quoted span"


def test_unit_detail_caps_a_long_body(tmp_path):
    """id: ADR-0008"""
    from tests.test_index_query import BODY

    folder = unit(tmp_path, "2024-01-15_0930_a_1001", [ANNA], [event()])
    (folder / BODY).write_text("B" * (EXCERPT_CAP + 20), encoding="utf-8")

    payload = unit_detail(tmp_path, "2024-01-15_0930_a_1001")

    assert payload["body"] == "B" * EXCERPT_CAP
    assert payload["excerpt"] == payload["body"]


def test_unit_detail_says_a_long_body_was_cut_and_where_the_rest_is(tmp_path):
    """RW2: the cut used to be silent. The API now says it, and names the file.

    id: ADR-0008
    """
    from tests.test_index_query import BODY

    folder = unit(tmp_path, "2024-01-15_0930_a_1001", [ANNA], [event()])
    long_body = "".join(f"line {n:05d}\n" for n in range(3000))
    (folder / BODY).write_text(long_body, encoding="utf-8")

    payload = unit_detail(tmp_path, "2024-01-15_0930_a_1001")

    assert payload["excerpt_truncated"] is True
    assert payload["excerpt_chars"] == len(long_body)
    assert payload["excerpt_cap"] == EXCERPT_CAP
    assert payload["excerpt_path"] == "2024-01-15_0930_a_1001/message_body.txt"
    assert len(payload["body"]) == EXCERPT_CAP
    # The path is one the workshop can open, and it holds everything.
    served = unit_file(tmp_path, payload["excerpt_path"])
    assert served["body"].decode("utf-8") == long_body


def test_unit_detail_does_not_flag_a_short_or_exactly_capped_body(tmp_path):
    """id: ADR-0008"""
    from tests.test_index_query import BODY

    folder = unit(tmp_path, "2024-01-15_0930_a_1001", [ANNA], [event()])

    short = unit_detail(tmp_path, "2024-01-15_0930_a_1001")
    assert short["excerpt_truncated"] is False
    assert short["excerpt_chars"] == len("the quoted span")
    assert short["excerpt_path"] == "2024-01-15_0930_a_1001/message_body.txt"

    (folder / BODY).write_text("B" * EXCERPT_CAP, encoding="utf-8")
    exact = unit_detail(tmp_path, "2024-01-15_0930_a_1001")
    assert exact["excerpt_truncated"] is False
    assert exact["excerpt_chars"] == EXCERPT_CAP


def test_unit_detail_counts_characters_not_bytes(tmp_path):
    """id: ADR-0008"""
    from tests.test_index_query import BODY

    folder = unit(tmp_path, "2024-01-15_0930_a_1001", [ANNA], [event()])
    (folder / BODY).write_text("ä" * (EXCERPT_CAP + 5), encoding="utf-8")

    payload = unit_detail(tmp_path, "2024-01-15_0930_a_1001")

    assert payload["excerpt_truncated"] is True
    assert payload["excerpt_chars"] == EXCERPT_CAP + 5


def test_unit_detail_names_the_summary_when_it_is_the_excerpt(tmp_path):
    """No body file text: the excerpt is the summary, and so is its path.

    id: ADR-0008
    """
    from tests.test_index_query import BODY

    folder = unit(tmp_path, "2024-01-15_0930_a_1001", [ANNA], [event()])
    (folder / BODY).write_text("", encoding="utf-8")
    (folder / EMAIL_SUMMARY_FILENAME).write_text(
        "S" * (EXCERPT_CAP + 50), encoding="utf-8"
    )

    payload = unit_detail(tmp_path, "2024-01-15_0930_a_1001")

    assert payload["excerpt"] == "S" * EXCERPT_CAP
    assert payload["excerpt_truncated"] is True
    assert payload["excerpt_chars"] == EXCERPT_CAP + 50
    assert payload["excerpt_path"] == f"2024-01-15_0930_a_1001/{EMAIL_SUMMARY_FILENAME}"


def test_unit_detail_has_no_excerpt_path_without_text(tmp_path):
    """id: ADR-0008"""
    from tests.test_index_query import BODY

    folder = unit(tmp_path, "2024-01-15_0930_a_1001", [ANNA], [event()])
    (folder / BODY).unlink()

    payload = unit_detail(tmp_path, "2024-01-15_0930_a_1001")

    assert payload["excerpt"] == ""
    assert payload["excerpt_truncated"] is False
    assert payload["excerpt_chars"] == 0
    assert payload["excerpt_path"] == ""


def test_unit_detail_refuses_a_path_that_escapes_the_archive(tmp_path):
    """id: ADR-0008"""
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
    """id: ADR-0008"""
    root = corpus(tmp_path)
    payload = unit_detail(root, "2024-01-15_0930_nope")
    assert payload["status"] == 404
    assert "No unit at" in payload["error"]


def test_unit_detail_includes_thread_mates(tmp_path):
    """id: ADR-0008"""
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
    """id: ADR-0008"""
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
    """id: ADR-0008"""
    folder = unit(tmp_path, "2024-01-15_0930_a_1001", [ANNA], [event()])
    (folder / "invoice.pdf").write_bytes(b"%PDF-1.4 test")

    payload = unit_file(tmp_path, "2024-01-15_0930_a_1001/invoice.pdf")
    assert "error" not in payload
    assert payload["body"] == b"%PDF-1.4 test"
    assert payload["content_type"] == "application/pdf"
    assert "invoice.pdf" in payload["disposition"]


def test_unit_file_carries_the_policy_the_handler_must_send(tmp_path):
    """RW1/RW3: the header rides in the result, because http.py copies only what it is given.

    id: ADR-0008
    """
    folder = unit(tmp_path, "2024-01-15_0930_a_1001", [ANNA], [event()])
    (folder / "invoice.pdf").write_bytes(b"%PDF-1.4 test")

    payload = unit_file(tmp_path, "2024-01-15_0930_a_1001/invoice.pdf")

    assert payload["csp"] == (
        "default-src 'none'; img-src data:; style-src 'unsafe-inline'; sandbox"
    )


def test_unit_file_strips_the_tags_a_policy_cannot_stop(tmp_path):
    """RW1: `<link rel=preconnect>` opens a connection whatever the CSP says.

    Measured in Chromium: with the policy in place, an image, a stylesheet and a
    meta refresh were all blocked, and a preconnect still reached the sender's
    host - which is the "opened, and from where" the policy exists to withhold.
    The preview drops every `<link>` and every `<meta http-equiv>`; the file on
    disk is untouched, and a `<meta charset>` stays so the text still decodes.

    id: ADR-0008
    """
    folder = unit(tmp_path, "2024-01-15_0930_a_1001", [ANNA], [event()])
    original = (
        b'<html><head><meta charset="utf-8">'
        b'<LINK rel="preconnect" href="http://tracker.example">'
        b"<link\nrel=dns-prefetch href=//tracker.example>"
        b'<link rel="stylesheet" href="http://tracker.example/s.css">'
        b'<meta http-equiv="refresh" content="0;url=http://tracker.example/r">'
        b"</head><body><p>Hallo</p></body></html>"
    )
    (folder / "message_body.html").write_bytes(original)

    payload = unit_file(tmp_path, "2024-01-15_0930_a_1001/message_body.html")

    served = payload["body"].lower()
    assert b"<link" not in served
    assert b"http-equiv" not in served
    assert b'<meta charset="utf-8">' in served
    assert b"<p>hallo</p>" in served
    assert (folder / "message_body.html").read_bytes() == original


def test_unit_file_names_the_charset_only_where_the_pipeline_wrote_it(tmp_path):
    """The exporter writes both body files as UTF-8; an attachment's bytes are the sender's.

    id: ADR-0008
    """
    folder = unit(tmp_path, "2024-01-15_0930_a_1001", [ANNA], [event()])
    (folder / "message_body.html").write_text("<p>Grüße</p>", encoding="utf-8")
    (folder / "notiz.txt").write_bytes("Grüße".encode("latin-1"))

    body = unit_file(tmp_path, "2024-01-15_0930_a_1001/message_body.txt")
    html = unit_file(tmp_path, "2024-01-15_0930_a_1001/message_body.html")
    attachment = unit_file(tmp_path, "2024-01-15_0930_a_1001/notiz.txt")

    assert body["content_type"] == "text/plain; charset=utf-8"
    assert html["content_type"] == "text/html; charset=utf-8"
    assert attachment["content_type"] == "text/plain"


def test_unit_file_refuses_a_path_that_escapes_the_archive(tmp_path):
    """id: ADR-0008"""
    unit(tmp_path, "2024-01-15_0930_a_1001", [ANNA], [event()])
    payload = unit_file(tmp_path, "../secret.pdf")
    assert payload["status"] == 400


def test_unit_file_refuses_a_file_that_is_not_in_a_unit(tmp_path):
    """id: ADR-0008"""
    unit(tmp_path, "2024-01-15_0930_a_1001", [ANNA], [event()])
    (tmp_path / "people.json").write_text("{}", encoding="utf-8")
    payload = unit_file(tmp_path, "people.json")
    assert payload["status"] == 404
    assert "not inside a unit" in payload["error"]


def test_a_large_text_file_is_offered_as_a_download(tmp_path):
    """The page fetches a text file whole, so a large one is not one to it.

    id: ADR-0008
    """
    folder = unit(tmp_path, "2024-01-15_0930_a_1001", [ANNA], [event()])
    (folder / "small.json").write_bytes(b"{}")
    with (folder / "large.csv").open("wb") as handle:
        handle.truncate(5 * 1024 * 1024 + 1)

    files = unit_detail(tmp_path, "2024-01-15_0930_a_1001")["files"]

    kinds = {item["filename"]: item["kind"] for item in files}
    assert kinds["small.json"] == "text"
    assert kinds["large.csv"] == "file"
