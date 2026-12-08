"""WARC files: a stored web page, read into one sidecar.

`import-url` keeps a page as one uncompressed WARC. These tests build such files
with `warcio` in tmp_path and check what `WarcConverter` reads, counts and lists.
No network, no model.
"""

from __future__ import annotations

import io
from pathlib import Path
import tempfile

import pytest
from warcio.statusandheaders import StatusAndHeaders
from warcio.warcwriter import WARCWriter

from email_to_disk.convert.base import STATUS_FAILED
from email_to_disk.convert.registry import build_default_registry
from email_to_disk.convert.warc import WarcConverter
from email_to_disk.settings import PipelineSettings

PAGE_URL = "https://example.org/start"
RENDERED = "<html><body><p>Rendered by scripts</p></body></html>"
RAW = "<html><body><p>Raw before scripts</p></body></html>"


@pytest.fixture(autouse=True)
def scratch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    folder = tmp_path / "scratch"
    folder.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(folder))
    yield folder
    assert list(folder.iterdir()) == []


@pytest.fixture
def converter() -> WarcConverter:
    return WarcConverter(build_default_registry())


def _response(writer, url: str, body: bytes, content_type: str, status: str = "200 OK"):
    headers = StatusAndHeaders(
        status, [("Content-Type", content_type)], protocol="HTTP/1.1"
    )
    record = writer.create_warc_record(
        url, "response", payload=io.BytesIO(body), http_headers=headers
    )
    writer.write_record(record)
    return record.rec_headers.get_header("WARC-Record-ID")


def _write(path: Path, build) -> Path:
    with path.open("wb") as handle:
        build(WARCWriter(handle, gzip=False))
    return path


def _convert(converter, path: Path, tmp_path: Path):
    return converter.to_markdown(path, PipelineSettings(output_dir=tmp_path))


def test_page_only(converter, tmp_path):
    """The first response is the page.

    id: ADR-0005
    """
    path = _write(
        tmp_path / "p.warc",
        lambda w: _response(w, PAGE_URL, RAW.encode(), "text/html; charset=utf-8"),
    )
    result = _convert(converter, path, tmp_path)
    assert result.ok
    assert f"## Page: {PAGE_URL}" in result.text
    assert "Raw before scripts" in result.text
    assert "0 images kept in the WARC file and not read." in result.text


def test_rendered_resource_wins(converter, tmp_path):
    """A resource that names the page as concurrent record replaces its HTML.

    id: ADR-0005
    """

    def build(w):
        rid = _response(w, PAGE_URL, RAW.encode(), "text/html")
        record = w.create_warc_record(
            PAGE_URL,
            "resource",
            payload=io.BytesIO(RENDERED.encode()),
            warc_content_type="text/html",
            warc_headers_dict={"WARC-Concurrent-To": rid},
        )
        w.write_record(record)

    result = _convert(converter, _write(tmp_path / "p.warc", build), tmp_path)
    assert "Rendered by scripts" in result.text
    assert "Raw before scripts" not in result.text


def test_linked_page_and_document(converter, tmp_path):
    """A linked page and a linked .txt document follow the page, in that order.

    id: ADR-0005
    """

    def build(w):
        _response(w, PAGE_URL, RAW.encode(), "text/html")
        _response(w, "https://example.org/a.txt", b"Plain letter", "text/plain")
        _response(w, "https://example.org/next", b"<p>Second page</p>", "text/html")

    text = _convert(converter, _write(tmp_path / "p.warc", build), tmp_path).text
    assert text.index("## Page:") < text.index("## Linked page:")
    assert text.index("## Linked page:") < text.index("## Document:")
    assert "Second page" in text
    assert "Plain letter" in text


def test_image_counted_not_read(converter, tmp_path):
    """Images are counted in one line and never listed.

    id: ADR-0005
    """

    def build(w):
        _response(w, PAGE_URL, RAW.encode(), "text/html")
        _response(w, "https://example.org/a.png", b"\x89PNG", "image/png")
        _response(w, "https://example.org/b.jpg", b"\xff\xd8", "image/jpeg")

    text = _convert(converter, _write(tmp_path / "p.warc", build), tmp_path).text
    assert "2 images kept in the WARC file and not read." in text
    assert "a.png" not in text


def test_not_found_listed_under_not_read(converter, tmp_path):
    """A response with status 404 is listed with its status.

    id: ADR-0005
    """

    def build(w):
        _response(w, PAGE_URL, RAW.encode(), "text/html")
        _response(w, "https://example.org/gone", b"x", "text/html", "404 Not Found")

    text = _convert(converter, _write(tmp_path / "p.warc", build), tmp_path).text
    assert "## Not read" in text
    assert "https://example.org/gone: HTTP status 404" in text


def test_broken_file_fails_with_reason(converter, tmp_path):
    """A file that is no WARC returns a failure with a reason and does not raise.

    id: ADR-0005
    """
    path = tmp_path / "bad.warc"
    path.write_bytes(b"this is not a web archive\n" * 10)
    result = _convert(converter, path, tmp_path)
    assert result.status == STATUS_FAILED
    assert result.error_message
    empty = tmp_path / "empty.warc"
    empty.write_bytes(b"")
    assert _convert(converter, empty, tmp_path).status == STATUS_FAILED


def test_user_info_never_in_output(converter, tmp_path):
    """The user:password part of a URL appears in no heading and no reason.

    id: ADR-0005
    """

    def build(w):
        _response(
            w, "https://alice:s3cret@example.org/start", RAW.encode(), "text/html"
        )
        _response(
            w, "https://bob:hunter2@example.org/x", b"x", "text/html", "500 Error"
        )

    text = _convert(converter, _write(tmp_path / "p.warc", build), tmp_path).text
    assert "https://example.org/start" in text
    for secret in ("alice", "s3cret", "bob", "hunter2"):
        assert secret not in text
