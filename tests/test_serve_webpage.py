"""`/api/webpage`: a page from a unit's WARC file, shown as it looked, offline.

The WARC files are built with `warcio` in tmp_path. No network, no model.
"""

from __future__ import annotations

import base64
import io
from pathlib import Path
from urllib.parse import quote

from warcio.statusandheaders import StatusAndHeaders
from warcio.warcwriter import WARCWriter

from email_to_disk.index.unit_view import FILE_CSP, unit_detail
from email_to_disk.index.webpage_view import (
    LIVE_LINK_ATTRIBUTE,
    LIVE_LINK_MARK,
    WEBPAGE_CSP,
    webpage_file,
    webpage_href,
)
from email_to_disk.serve.http import dispatch, response_headers
from tests.test_index_query import unit
from tests.test_serve import _req

UNIT = "2024-01-15_0930_page"
WARC = f"{UNIT}/start.warc"
PAGE = "https://example.org/start"
PNG = b"\x89PNG\r\n\x1a\n-not-a-real-image"


def _response(writer, url: str, body: bytes, content_type: str, status: str = "200 OK"):
    headers = StatusAndHeaders(
        status, [("Content-Type", content_type)], protocol="HTTP/1.1"
    )
    record = writer.create_warc_record(
        url, "response", payload=io.BytesIO(body), http_headers=headers
    )
    writer.write_record(record)
    return record


def _rendered(writer, page_record, html: str) -> None:
    record = writer.create_warc_record(
        PAGE,
        "resource",
        payload=io.BytesIO(html.encode("utf-8")),
        warc_content_type="text/html; charset=utf-8",
        warc_headers_dict={
            "WARC-Concurrent-To": page_record.rec_headers.get_header("WARC-Record-ID")
        },
    )
    writer.write_record(record)


def _archive(tmp_path: Path, build) -> Path:
    folder = unit(tmp_path, UNIT)
    with (folder / "start.warc").open("wb") as handle:
        build(WARCWriter(handle, gzip=False))
    return tmp_path


def _page(html: str, *, rendered: str | None = None, extra=()):
    def build(writer):
        record = _response(
            writer, PAGE, html.encode("utf-8"), "text/html; charset=utf-8"
        )
        if rendered is not None:
            _rendered(writer, record, rendered)
        for url, body, kind in extra:
            _response(writer, url, body, kind)

    return build


def _html(root: Path, **query) -> str:
    result = webpage_file(root, WARC, **query)
    assert "error" not in result, result
    assert result["content_type"] == "text/html; charset=utf-8"
    return result["body"].decode("utf-8")


def test_rendered_form_is_shown_and_sent_form_on_request(tmp_path):
    """The rendered record wins; ``form=sent`` shows the response.

    id: ADR-0009
    """
    root = _archive(
        tmp_path,
        _page(
            "<p>Sent</p><noscript>Enable JS</noscript>",
            rendered="<p>Rendered</p><noscript>Enable JS</noscript>",
        ),
    )
    assert "Rendered" in _html(root)
    assert "Enable JS" not in _html(root)
    sent = _html(root, form="sent")
    assert "<p>Sent</p>" in sent
    assert "Enable JS" in sent


def test_stored_images_and_stylesheets_are_put_into_the_page(tmp_path):
    """No load leaves the document: images become data URIs, sheets become style elements.

    id: ADR-0009
    """
    html = (
        '<link rel="stylesheet" href="/site.css">'
        '<img src="logo.png" alt="Logo"><img src="https://tracker.test/pixel.gif" alt="Pixel">'
        "<div style=\"background: url('logo.png')\"></div>"
    )
    root = _archive(
        tmp_path,
        _page(
            html,
            extra=[
                ("https://example.org/logo.png", PNG, "image/png"),
                (
                    "https://example.org/site.css",
                    b"body{background:url(bg.png)}</style><b>",
                    "text/css",
                ),
            ],
        ),
    )
    page = _html(root)
    data = f"data:image/png;base64,{base64.b64encode(PNG).decode()}"
    assert f'<img src="{data}" alt="Logo">' in page
    assert '<img alt="Pixel">' in page
    assert f"url(&quot;{data}&quot;)" in page
    assert "<style>body{background:none}<\\/style><b></style>" in page
    assert "<link" not in page
    assert "tracker.test" not in page


def test_scripts_handlers_base_and_refresh_are_removed(tmp_path):
    """id: ADR-0009"""
    html = (
        '<base href="https://example.org/sub/"><meta http-equiv="refresh" content="0;url=https://x.test">'
        '<script>alert(1)</script><p onclick="steal()">Text</p>'
        '<form action="https://x.test/post"><button formaction="https://x.test">Go</button></form>'
        '<iframe src="https://x.test/frame"></iframe>'
    )
    page = _html(_archive(tmp_path, _page(html, rendered=None)))
    for gone in ("<base", "http-equiv", "alert(1)", "onclick", "x.test", "<script"):
        assert gone not in page
    assert "<p>Text</p>" in page


def test_links_open_stored_copies_here_and_the_live_web_marked(tmp_path):
    """A link to a stored response opens it through /api/webpage; another opens the live web, marked.

    id: ADR-0009
    """
    html = (
        '<a href="/about">About</a> <a href="#top">Top</a> '
        '<a href="https://user:pw@elsewhere.test/x" target="_self" title="T" rel="opener">Out</a> '
        '<a href="javascript:steal()">Bad</a>'
    )
    root = _archive(
        tmp_path,
        _page(
            html, extra=[("https://example.org/about", b"<p>About us</p>", "text/html")]
        ),
    )
    page = _html(root)
    about = webpage_href(WARC, "https://example.org/about")
    assert f'<a href="{about.replace("&", "&amp;")}">About</a>' in page
    assert '<a href="#top">Top</a>' in page
    assert (
        '<a href="https://elsewhere.test/x" target="_blank" rel="noopener noreferrer"'
        ' title="Opens the live web, not archived: https://elsewhere.test/x"'
        f' {LIVE_LINK_ATTRIBUTE}="">Out{LIVE_LINK_MARK}</a>'
    ) in page
    assert '<a title="Not archived: javascript:steal()">Bad</a>' in page
    assert page.count(LIVE_LINK_MARK) == 1

    linked = _html(root, url="https://example.org/about")
    assert "About us" in linked


def test_route_sends_the_file_policy(tmp_path):
    """id: ADR-0009"""
    root = _archive(tmp_path, _page("<p>Hello</p>"))
    served = dispatch(root, _req("GET", f"/api/webpage?path={quote(WARC)}"))
    assert served.status == 200
    headers = dict(response_headers(served))
    # The file policy, and only a new tab for a link to the live web on top of it.
    assert headers["Content-Security-Policy"] == WEBPAGE_CSP
    assert WEBPAGE_CSP == (
        "default-src 'none'; img-src data:; style-src 'unsafe-inline'; "
        "sandbox allow-popups allow-popups-to-escape-sandbox"
    )
    assert headers["Content-Type"] == "text/html; charset=utf-8"
    assert b"<p>Hello</p>" in served.body


def test_a_stored_document_is_served_as_its_own_bytes(tmp_path):
    """id: ADR-0009"""
    root = _archive(
        tmp_path,
        _page(
            "<p>x</p>",
            extra=[("https://example.org/a.pdf", b"%PDF-1.4", "application/pdf")],
        ),
    )
    result = webpage_file(root, WARC, url="https://example.org/a.pdf")
    assert result["body"] == b"%PDF-1.4"
    assert result["content_type"] == "application/pdf"
    assert result["csp"] == FILE_CSP


def test_refusals(tmp_path):
    """id: ADR-0009"""
    root = _archive(tmp_path, _page("<p>x</p>"))
    (root / UNIT / "notes.txt").write_text("x", encoding="utf-8")
    assert webpage_file(root, f"{UNIT}/notes.txt")["status"] == 400
    assert webpage_file(root, "../etc/passwd")["status"] == 400
    assert webpage_file(root, WARC, url="https://example.org/missing")["status"] == 404
    (root / UNIT / "broken.warc").write_bytes(b"not a warc")
    assert webpage_file(root, f"{UNIT}/broken.warc")["status"] == 400
    served = dispatch(root, _req("GET", "/api/webpage?path=nothing.warc"))
    assert served.status == 404


def test_unit_detail_names_a_warc_file_a_webpage(tmp_path):
    """The Contents tab shows a WARC file through /api/webpage.

    id: ADR-0009
    """
    root = _archive(tmp_path, _page("<p>x</p>"))
    files = {row["filename"]: row for row in unit_detail(root, UNIT)["files"]}
    assert files["start.warc"]["kind"] == "webpage"


def test_a_page_cannot_put_the_link_pass_into_the_address_of_another_site(tmp_path):
    """A browser ends `<![CDATA[` at the first ">", and the parser does not.

    id: ADR-0009
    """
    html = (
        "<![CDATA[x><svg><a xlink:href='https://evil.example/?]]>"
        "<a href='/2'>n</a>'>x</a></svg>"
    )
    extra = [("https://example.org/2", b"two", "text/html")]
    root = _archive(tmp_path, _page(html, extra=extra))
    shown = _html(root, link_pass="the-pass")
    assert "&amp;pass=the-pass" in shown
    assert "evil.example" not in shown


def test_a_link_in_an_svg_image_is_rewritten_as_any_other_link(tmp_path):
    """id: ADR-0009"""
    extra = [("https://example.org/2", b"two", "text/html")]
    html = (
        '<svg><a xlink:href="/2">n</a><a xlink:href="https://live.example/">l</a></svg>'
    )
    shown = _html(_archive(tmp_path, _page(html, extra=extra)))
    assert "xlink:href" not in shown
    assert "/api/webpage?path=" in shown
    assert LIVE_LINK_MARK in shown
