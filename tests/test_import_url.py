"""``import-url``: one https:// page becomes one document unit.

Nothing here opens a socket. The fetcher is injected; refusals for ``http://``
happen before it is called.
"""

from __future__ import annotations

import json
import urllib.request

import pytest

from email_to_disk.acquire.import_url import (
    Fetched,
    HttpsOnlyRedirectHandler,
    UrlImportError,
    attachment_urls,
    document_suffixes,
    run_url_import,
)
from email_to_disk.archive.storage import UNIT_METADATA_FILENAME, ArchiveStorage
from email_to_disk.archive.units import REGISTER_CORRESPONDENCE, REGISTER_KNOWLEDGE


PAGE = "https://example.com/info/rules"
HTML = """<!doctype html>
<html><head><title>Building rules</title></head>
<body>
<p>Opening hours eight to sixteen.</p>
<a href="https://example.com/files/rules.pdf">PDF</a>
<a href="https://example.com/other.html">another page</a>
<a href="javascript:void(0)">skip</a>
<img src="https://example.com/files/plan.png" alt="plan">
</body></html>
""".encode("utf-8")


def pages() -> dict[str, Fetched]:
    return {
        PAGE: Fetched(url=PAGE, body=HTML, content_type="text/html"),
        "https://example.com/files/rules.pdf": Fetched(
            url="https://example.com/files/rules.pdf",
            body=b"%PDF-1.4 fake",
            content_type="application/pdf",
            filename="rules.pdf",
        ),
        "https://example.com/files/plan.png": Fetched(
            url="https://example.com/files/plan.png",
            body=b"\x89PNG\r\n",
            content_type="image/png",
        ),
    }


def fetcher_for(mapping: dict[str, Fetched]):
    def get(url: str) -> Fetched:
        if url not in mapping:
            raise UrlImportError(f"unexpected fetch {url}")
        return mapping[url]

    return get


def test_linked_html_is_not_an_attachment():
    """id: ADR-0005"""
    urls = attachment_urls(HTML.decode("utf-8"), PAGE, suffixes=document_suffixes())
    assert "https://example.com/files/rules.pdf" in urls
    assert "https://example.com/files/plan.png" in urls
    assert "https://example.com/other.html" not in urls


def test_a_linked_doc_or_invitation_is_fetched_and_a_linked_zip_is_not():
    """id: ADR-0005"""
    page = (
        '<a href="https://example.com/files/antrag.doc">Antrag</a>'
        '<a href="https://example.com/files/termin.ics">Termin</a>'
        '<a href="https://example.com/files/alles.zip">Alle Unterlagen</a>'
    )

    urls = attachment_urls(page, PAGE, suffixes=document_suffixes())

    # convert reads all three, but a linked ZIP is as often a download or a
    # bundle of the documents linked beside it as a document of its own.
    assert "https://example.com/files/antrag.doc" in urls
    assert "https://example.com/files/termin.ics" in urls
    assert "https://example.com/files/alles.zip" not in urls


def test_a_link_no_parser_can_read_is_dropped_not_fatal():
    """id: ADR-0005"""
    page = '<a href="https://[oops/x.pdf">broken</a><a href="/files/a.pdf">A</a>'

    urls = attachment_urls(page, PAGE, suffixes=document_suffixes())

    assert urls == ["https://example.com/files/a.pdf"]


def test_credentials_on_a_link_or_the_page_address_are_not_carried_into_a_link():
    """id: ADR-0005"""
    page = '<a href="https://them:pw@example.com/files/a.pdf">A</a><a href="/files/b.pdf">B</a>'

    urls = attachment_urls(
        page, "https://user:secret@example.com/info/rules", suffixes=document_suffixes()
    )

    assert urls == [
        "https://example.com/files/a.pdf",
        "https://example.com/files/b.pdf",
    ]


def test_http_is_refused_before_any_fetch(tmp_path, settings_for):
    """id: ADR-0005"""

    def boom(url: str) -> Fetched:
        raise AssertionError(f"must not fetch {url}")

    with pytest.raises(UrlImportError, match="https"):
        run_url_import(settings_for(tmp_path), "http://example.com/x", fetcher=boom)


def test_a_redirect_off_https_is_refused():
    """id: ADR-0005"""
    handler = HttpsOnlyRedirectHandler()
    req = urllib.request.Request(PAGE)
    with pytest.raises(UrlImportError, match="left HTTPS"):
        handler.redirect_request(req, None, 302, "Found", {}, "http://evil.test/x")


def test_one_page_and_its_documents_are_one_unit(tmp_path, settings_for):
    """id: ADR-0005"""
    run_url_import(
        settings_for(tmp_path), PAGE, knowledge=True, fetcher=fetcher_for(pages())
    )

    storage = ArchiveStorage(tmp_path)
    dirs = storage.list_unit_dirs()
    assert len(dirs) == 1
    metadata = json.loads(
        (dirs[0] / UNIT_METADATA_FILENAME).read_text(encoding="utf-8")
    )
    assert metadata["kind"] == "webpage"
    assert metadata["register"] == REGISTER_KNOWLEDGE
    assert metadata["source_url"] == PAGE
    assert metadata["subject"] == "Building rules"
    assert metadata["documents"] == ["rules.warc"]
    from warcio.archiveiterator import ArchiveIterator

    with (dirs[0] / "rules.warc").open("rb") as handle:
        bodies = {
            r.rec_headers.get_header("WARC-Target-URI"): r.content_stream().read()
            for r in ArchiveIterator(handle)
            if r.rec_type == "response"
        }
    uris = list(bodies)
    assert uris[0] == PAGE
    assert "https://example.com/files/rules.pdf" in uris
    assert "https://example.com/files/plan.png" in uris
    assert b"Opening hours" in bodies[PAGE]


def test_a_pdf_url_is_a_one_file_unit(tmp_path, settings_for):
    """id: ADR-0005"""
    pdf = "https://example.com/files/alone.pdf"
    mapping = {
        pdf: Fetched(url=pdf, body=b"%PDF-1.4 x", content_type="application/pdf"),
    }
    run_url_import(settings_for(tmp_path), pdf, fetcher=fetcher_for(mapping))

    storage = ArchiveStorage(tmp_path)
    metadata = json.loads(
        (storage.list_unit_dirs()[0] / UNIT_METADATA_FILENAME).read_text(
            encoding="utf-8"
        )
    )
    assert metadata["register"] == REGISTER_CORRESPONDENCE
    assert len(metadata["documents"]) == 1
    assert metadata["documents"] == ["alone.warc"]
    assert metadata["warc_parts"] == {
        "pages": 0,
        "images": 0,
        "documents": 0,
        "loaded": 0,
    }


def test_the_same_page_is_not_imported_twice(tmp_path, settings_for):
    """id: ADR-0005"""
    configured = settings_for(tmp_path)
    get = fetcher_for(pages())
    run_url_import(configured, PAGE, fetcher=get)
    run_url_import(configured, PAGE, fetcher=get)
    assert len(ArchiveStorage(tmp_path).list_unit_dirs()) == 1


def test_a_dry_run_writes_nothing(tmp_path, settings_for):
    """id: ADR-0005"""
    run_url_import(
        settings_for(tmp_path), PAGE, dry_run=True, fetcher=fetcher_for(pages())
    )
    assert not any(tmp_path.rglob(UNIT_METADATA_FILENAME))


def test_last_modified_is_an_instant_filed_in_the_declared_zone(
    tmp_path, settings_for, monkeypatch
):
    """HTTP dates are GMT; the unit is filed in the archive's zone, not the
    clock of the machine that fetched it (ADR-0012).

    id: ADR-0005
    """
    import time

    pdf = "https://example.com/files/late.pdf"
    mapping = {
        pdf: Fetched(
            url=pdf,
            body=b"%PDF-1.4 late",
            content_type="application/pdf",
            last_modified="Wed, 13 Mar 2024 23:30:00 GMT",
        ),
    }
    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()
    try:
        run_url_import(settings_for(tmp_path), pdf, fetcher=fetcher_for(mapping))
    finally:
        monkeypatch.undo()
        time.tzset()

    [unit] = ArchiveStorage(tmp_path).list_unit_dirs()
    metadata = json.loads((unit / UNIT_METADATA_FILENAME).read_text(encoding="utf-8"))
    assert metadata["date"] == "2024-03-14T00:30:00+01:00"
    assert unit.name.startswith("2024-03-14_0030_")
