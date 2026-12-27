"""``import-url`` stores a page and what it links as one uncompressed WARC file.

Nothing here opens a socket: the fetcher is injected. The WARC is read back
with ``warcio``.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from warcio.archiveiterator import ArchiveIterator

from email_to_disk.acquire.import_url import (
    Fetched,
    UrlImportError,
    run_url_import,
)
from email_to_disk.archive.identity import identity_for_documents
from email_to_disk.archive.storage import UNIT_METADATA_FILENAME, ArchiveStorage
from email_to_disk.convert.registry import build_default_registry
from email_to_disk.convert.warc import WarcConverter
from email_to_disk.settings import PipelineSettings

PAGE = "https://example.com/info/rules"
HOST = "https://example.com"
PDF = f"{HOST}/files/rules.pdf"
IMAGE = f"{HOST}/img/logo.gif"
SRCSET_SMALL = f"{HOST}/img/small.gif"
SRCSET_LARGE = f"{HOST}/img/large.gif"
LINKED = f"{HOST}/info/more.html"
SVG = f"{HOST}/img/logo.svg"
OTHER_HOST = "https://elsewhere.example/page.html"
HTML = f"""<!doctype html><html><head><title>Building rules</title></head><body>
<p>Opening hours eight to sixteen.</p>
<a href="{LINKED}">more</a>
<a href="{OTHER_HOST}">elsewhere</a>
<a href="{LINKED}#top">same page, fragment</a>
<a href="{PDF}">PDF</a>
<img src="{IMAGE}" srcset="{SRCSET_SMALL} 1x, {SRCSET_LARGE} 2x">
<img src="{IMAGE}">
</body></html>
""".encode("utf-8")
LINKED_HTML = (
    f"<html><head><title>More</title></head><body><p>Second page text.</p>"
    f'<a href="{HOST}/info/deeper.html">deeper</a>'
    f'<img src="{HOST}/img/not-wanted.gif"></body></html>'
).encode("utf-8")


def html_fetched(url: str, body: bytes) -> Fetched:
    return Fetched(
        url=url,
        body=body,
        content_type="text/html",
        headers=(
            ("Content-Type", "text/html"),
            ("Content-Encoding", "gzip"),
            ("Transfer-Encoding", "chunked"),
            ("Content-Length", "1"),
            ("X-Served-By", "origin"),
            ("Set-Cookie", "session=secret"),
        ),
    )


def site() -> dict[str, Fetched]:
    return {
        PAGE: html_fetched(PAGE, HTML),
        PDF: Fetched(url=PDF, body=b"%PDF-1.4 rules", content_type="application/pdf"),
        IMAGE: Fetched(url=IMAGE, body=b"GIF89a-logo", content_type="image/gif"),
        SRCSET_SMALL: Fetched(url=SRCSET_SMALL, body=b"GIF89a-s"),
        SRCSET_LARGE: Fetched(url=SRCSET_LARGE, body=b"GIF89a-l"),
        LINKED: html_fetched(LINKED, LINKED_HTML),
    }


class Recorder:
    """A fetcher over a mapping that remembers what was asked, in order."""

    def __init__(self, mapping: dict[str, Fetched]) -> None:
        self.mapping = mapping
        self.asked: list[str] = []

    def __call__(self, url: str) -> Fetched:
        self.asked.append(url)
        if url not in self.mapping:
            raise UrlImportError(f"unexpected fetch {url}")
        return self.mapping[url]


def read_warc(path: Path) -> list[dict]:
    records = []
    with path.open("rb") as handle:
        for record in ArchiveIterator(handle):
            records.append(
                {
                    "type": record.rec_type,
                    "uri": record.rec_headers.get_header("WARC-Target-URI"),
                    "date": record.rec_headers.get_header("WARC-Date"),
                    "status": record.http_headers.get_statuscode()
                    if record.http_headers
                    else None,
                    "headers": dict(record.http_headers.headers)
                    if record.http_headers
                    else {},
                    "body": record.content_stream().read(),
                    "version": record.rec_headers.protocol,
                }
            )
    return records


def run(tmp_path, settings_for, url=PAGE, mapping=None, **options):
    recorder = Recorder(mapping if mapping is not None else site())
    # Never start a browser by accident, even on a machine that has Playwright.
    options.setdefault("render", False)
    unit = run_url_import(settings_for(tmp_path), url, fetcher=recorder, **options)
    return unit, recorder


def metadata_of(unit: Path) -> dict:
    return json.loads((unit / UNIT_METADATA_FILENAME).read_text(encoding="utf-8"))


def responses(unit: Path, name: str = "rules.warc") -> list[dict]:
    return [r for r in read_warc(unit / name) if r["type"] == "response"]


def test_the_first_response_is_the_page_and_the_order_is_images_documents_pages(
    tmp_path, settings_for
):
    """id: ADR-0005"""
    unit, recorder = run(tmp_path, settings_for)

    records = read_warc(unit / "rules.warc")
    assert records[0]["type"] == "warcinfo"
    assert records[0]["version"] == "WARC/1.1"
    assert b"software: corpus import-url" in records[0]["body"]
    assert b"format: WARC File Format 1.1" in records[0]["body"]
    uris = [r["uri"] for r in records if r["type"] == "response"]
    assert uris == [PAGE, IMAGE, SRCSET_SMALL, SRCSET_LARGE, PDF, LINKED]
    assert recorder.asked == uris
    # Only the one WARC and the metadata are in the unit folder.
    assert sorted(p.name for p in unit.iterdir()) == [
        "rules.warc",
        UNIT_METADATA_FILENAME,
    ]


def test_a_response_record_keeps_status_and_headers_and_a_decoded_length(
    tmp_path, settings_for
):
    """id: ADR-0005"""
    unit, _ = run(tmp_path, settings_for)

    page = responses(unit)[0]
    assert page["status"] == "200"
    assert page["body"] == HTML
    headers = {name.lower(): value for name, value in page["headers"].items()}
    assert headers["x-served-by"] == "origin"
    assert "content-encoding" not in headers
    assert "set-cookie" not in headers
    assert "transfer-encoding" not in headers
    assert headers["content-length"] == str(len(HTML))
    assert page["date"].endswith("Z")


def test_a_linked_page_on_another_host_is_not_fetched(tmp_path, settings_for):
    """id: ADR-0005"""
    unit, recorder = run(tmp_path, settings_for)

    assert OTHER_HOST not in recorder.asked
    assert OTHER_HOST not in [r["uri"] for r in responses(unit)]


def test_links_on_a_linked_page_and_its_images_are_not_followed(tmp_path, settings_for):
    """id: ADR-0005"""
    _unit, recorder = run(tmp_path, settings_for)

    assert f"{HOST}/info/deeper.html" not in recorder.asked
    assert f"{HOST}/img/not-wanted.gif" not in recorder.asked


def test_a_failed_extra_part_is_printed_and_skipped(tmp_path, settings_for, capsys):
    """id: ADR-0005"""
    mapping = site()
    del mapping[IMAGE]

    unit, _ = run(tmp_path, settings_for, mapping=mapping)

    assert (
        f"Skipping image {IMAGE}: unexpected fetch {IMAGE}" in capsys.readouterr().out
    )
    assert IMAGE not in [r["uri"] for r in responses(unit)]
    assert metadata_of(unit)["warc_parts"] == {
        "pages": 1,
        "images": 2,
        "documents": 1,
        "loaded": 0,
    }


def test_max_files_stops_fetching_and_the_run_says_what_was_left(
    tmp_path, settings_for, capsys
):
    """id: ADR-0005"""
    unit, recorder = run(tmp_path, settings_for, max_files=3)

    assert recorder.asked == [PAGE, IMAGE, SRCSET_SMALL]
    out = capsys.readouterr().out
    assert "1 further image link(s) not fetched (limit of 3 file(s))." in out
    assert "1 further document link(s) not fetched (limit of 3 file(s))." in out
    assert "1 further linked page link(s) not fetched (limit of 3 file(s))." in out
    assert len(responses(unit)) == 3


def test_max_bytes_stops_fetching_and_the_run_says_so(tmp_path, settings_for, capsys):
    """id: ADR-0005"""
    room = len(HTML) + len(b"GIF89a-logo") + len(b"GIF89a-s")
    unit, recorder = run(tmp_path, settings_for, max_bytes=room)

    assert [r["uri"] for r in responses(unit)] == [PAGE, IMAGE, SRCSET_SMALL]
    out = capsys.readouterr().out
    assert f"further image link(s) not fetched (limit of {room} byte(s))." in out
    assert f"further document link(s) not fetched (limit of {room} byte(s))." in out
    assert f"further linked page link(s) not fetched (limit of {room} byte(s))." in out


def test_a_private_address_image_is_refused_and_counted(
    tmp_path, settings_for, capsys, monkeypatch
):
    """id: ADR-0001"""
    private = "https://10.0.0.7/secret.gif"
    page = html_fetched(PAGE, f'<img src="{private}"><img src="{IMAGE}">'.encode())
    mapping = {PAGE: page, IMAGE: site()[IMAGE]}
    monkeypatch.setattr(
        "email_to_disk.acquire.import_url.socket.getaddrinfo",
        lambda host, port, **kw: [(2, 1, 6, "", (host, port))],
    )

    unit, recorder = run(tmp_path, settings_for, mapping=mapping)

    assert private not in recorder.asked
    out = capsys.readouterr().out
    assert f"Skipping image {private}: 10.0.0.7 is a private address" in out
    assert "1 image link(s) refused" in out
    assert [r["uri"] for r in responses(unit)] == [PAGE, IMAGE]


def test_metadata_names_the_warc_its_digest_and_its_parts(tmp_path, settings_for):
    """id: ADR-0005"""
    unit, _ = run(tmp_path, settings_for)

    metadata = metadata_of(unit)
    assert metadata["documents"] == ["rules.warc"]
    expected = hashlib.sha256((unit / "rules.warc").read_bytes()).hexdigest()
    assert metadata["document_digests"] == {"rules.warc": expected}
    assert metadata["warc_parts"] == {
        "pages": 1,
        "images": 3,
        "documents": 1,
        "loaded": 0,
    }
    assert metadata["rendered"] is False
    assert metadata["source_url"] == PAGE


def test_a_non_html_url_is_a_warc_of_one_response(tmp_path, settings_for):
    """id: ADR-0005"""
    mapping = {PDF: site()[PDF]}

    unit, _ = run(tmp_path, settings_for, url=PDF, mapping=mapping)

    assert metadata_of(unit)["documents"] == ["rules.warc"]
    assert [r["uri"] for r in responses(unit)] == [PDF]


def test_the_identity_is_what_it_was_for_a_page_and_its_one_document(
    tmp_path, settings_for
):
    """A page with one document gets the identity the separate-files form gave it.

    id: ADR-0005
    """
    page = html_fetched(
        PAGE,
        f'<a href="{PDF}">PDF</a><img src="{SVG}"><a href="{LINKED}">m</a>'.encode(),
    )
    mapping = {
        **site(),
        PAGE: page,
        SVG: Fetched(url=SVG, body=b"<svg/>", content_type="image/svg+xml"),
    }

    unit, _ = run(tmp_path, settings_for, mapping=mapping)

    old_rule = identity_for_documents(
        {
            "rules.html": hashlib.sha256(page.body).hexdigest(),
            "rules.pdf": hashlib.sha256(mapping[PDF].body).hexdigest(),
        }
    )
    assert metadata_of(unit)["message_identity"] == old_rule
    assert metadata_of(unit)["content_digest"] == old_rule[7:]
    # The same page again, images and linked page included, is not imported twice.
    run(tmp_path, settings_for, mapping=mapping)
    assert len(ArchiveStorage(tmp_path).list_unit_dirs()) == 1


def test_an_image_with_a_suffix_convert_reads_keeps_its_old_place_in_the_identity(
    tmp_path, settings_for
):
    """id: ADR-0005"""
    page = html_fetched(PAGE, f'<img src="{IMAGE}">'.encode())
    mapping = {PAGE: page, IMAGE: site()[IMAGE]}

    unit, _ = run(tmp_path, settings_for, mapping=mapping)

    old_rule = identity_for_documents(
        {
            "rules.html": hashlib.sha256(page.body).hexdigest(),
            "logo.gif": hashlib.sha256(mapping[IMAGE].body).hexdigest(),
        }
    )
    assert metadata_of(unit)["message_identity"] == old_rule
    assert metadata_of(unit)["warc_parts"] == {
        "pages": 0,
        "images": 1,
        "documents": 0,
        "loaded": 0,
    }


def test_a_dry_run_lists_each_part_with_size_and_url_and_writes_nothing(
    tmp_path, settings_for, capsys
):
    """id: ADR-0005"""
    unit, _ = run(tmp_path, settings_for, dry_run=True)

    assert unit is None
    out = capsys.readouterr().out
    assert f"would store page  ({len(HTML)} byte(s)) {PAGE}" in out
    assert f"would store image  ({len(b'GIF89a-logo')} byte(s)) {IMAGE}" in out
    assert f"would store document  ({len(b'%PDF-1.4 rules')} byte(s)) {PDF}" in out
    assert f"would store linked page  ({len(LINKED_HTML)} byte(s)) {LINKED}" in out
    assert "Nothing was written." in out
    assert not any(tmp_path.rglob("*.warc"))
    assert not any(tmp_path.rglob(UNIT_METADATA_FILENAME))


def test_a_failed_write_leaves_no_half_file(tmp_path, settings_for, monkeypatch):
    """id: ADR-0005"""

    def boom(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr("email_to_disk.acquire.import_url.os.replace", boom)

    try:
        run(tmp_path, settings_for)
    except OSError:
        pass

    assert not any(tmp_path.rglob("*.warc"))
    assert not any(tmp_path.rglob("*.part"))
    assert not any(tmp_path.rglob(UNIT_METADATA_FILENAME))


def test_the_warc_converter_reads_the_written_file_page_text_first(
    tmp_path, settings_for
):
    """id: ADR-0005"""
    unit, _ = run(tmp_path, settings_for)

    result = WarcConverter(build_default_registry()).to_markdown(
        unit / "rules.warc", PipelineSettings(output_dir=tmp_path)
    )

    assert result.ok, result
    assert "Opening hours eight to sixteen." in result.text
    assert "Second page text." in result.text
    assert result.text.index("Opening hours") < result.text.index("Second page text.")


# --- the rendered page (page_render) ----------------------------------------------

RENDERED = "<html><body><p>Text that only the scripts wrote.</p></body></html>"
SCRIPT_URL = f"{HOST}/app.json"
INSTALL_LINE = (
    "Chromium through Playwright is not installed; the page is stored as the server "
    "sent it. To render pages: uv sync --extra browser, then uv run playwright "
    "install chromium."
)


class FakeRenderer:
    """Stands for ``render_page``: asks the real request logic for what a browser would load."""

    def __init__(self, requests: list[str], html: str = RENDERED, result=True) -> None:
        self.requests = requests
        self.html = html
        self.result = result
        self.calls = 0

    def __call__(self, page_url, page, fetch, policy, *, admit, stored, on_failure):
        from email_to_disk.acquire.page_render import Rendered, RequestAnswerer

        self.calls += 1
        if not self.result:
            on_failure("Executable doesn't exist")
            return None
        answerer = RequestAnswerer(page_url, page, fetch, policy, admit, stored)
        for url in self.requests:
            answerer.answer(url)
        return Rendered(self.html, answerer.loaded, answerer.refused, answerer.failed)


def script_site() -> dict[str, Fetched]:
    return {
        **site(),
        SCRIPT_URL: Fetched(
            url=SCRIPT_URL, body=b'{"a": 1}', content_type="application/json"
        ),
    }


def test_the_rendered_page_is_a_resource_record_naming_the_page_response(
    tmp_path, settings_for, capsys
):
    """id: ADR-0005"""
    renderer = FakeRenderer([PAGE, IMAGE, SCRIPT_URL, "http://example.com/plain"])

    unit, recorder = run(
        tmp_path,
        settings_for,
        mapping=script_site(),
        render=True,
        renderer=renderer,
    )

    records = read_warc(unit / "rules.warc")
    types = [r["type"] for r in records]
    assert types[:3] == ["warcinfo", "response", "resource"]
    with (unit / "rules.warc").open("rb") as handle:
        found = list(ArchiveIterator(handle))
    page_id = found[1].rec_headers.get_header("WARC-Record-ID")
    resource = found[2]
    assert resource.rec_headers.get_header("WARC-Concurrent-To") == page_id
    assert resource.rec_headers.get_header("WARC-Target-URI") == PAGE
    assert resource.rec_headers.get_header("Content-Type") == "text/html; charset=utf-8"
    assert records[2]["body"] == RENDERED.encode("utf-8")
    # The browser's one new response is stored last; the stored image was not fetched again.
    assert [r["uri"] for r in responses(unit)][-1] == SCRIPT_URL
    assert recorder.asked.count(IMAGE) == 1
    assert recorder.asked.count(SCRIPT_URL) == 1
    metadata = metadata_of(unit)
    assert metadata["rendered"] is True
    assert metadata["warc_parts"]["loaded"] == 1
    assert "1 response(s) loaded, 0 refused, 0 failed" in capsys.readouterr().out


def test_the_converter_reads_the_rendered_text_instead_of_the_server_text(
    tmp_path, settings_for
):
    """id: ADR-0005"""
    unit, _ = run(
        tmp_path,
        settings_for,
        render=True,
        renderer=FakeRenderer([]),
    )

    result = WarcConverter(build_default_registry()).to_markdown(
        unit / "rules.warc", PipelineSettings(output_dir=tmp_path)
    )

    assert result.ok, result
    assert "Text that only the scripts wrote." in result.text
    assert "Opening hours eight to sixteen." not in result.text


def test_the_identity_is_the_same_with_and_without_the_browser(tmp_path, settings_for):
    """id: ADR-0005"""
    plain, _ = run(tmp_path / "plain", settings_for)
    rendered, _ = run(
        tmp_path / "rendered",
        settings_for,
        render=True,
        renderer=FakeRenderer([SCRIPT_URL]),
        mapping=script_site(),
    )

    assert (
        metadata_of(plain)["message_identity"]
        == metadata_of(rendered)["message_identity"]
    )


def test_what_the_browser_loads_counts_against_the_limits(tmp_path, settings_for):
    """id: ADR-0001"""
    unit, _ = run(
        tmp_path,
        settings_for,
        mapping=script_site(),
        render=True,
        renderer=FakeRenderer([SCRIPT_URL]),
        max_files=6,
    )

    # The page, three images, the document and the linked page already use 6 files.
    assert SCRIPT_URL not in [r["uri"] for r in responses(unit)]
    assert metadata_of(unit)["warc_parts"]["loaded"] == 0


def test_a_private_address_the_browser_asks_for_is_refused_and_reported(
    tmp_path, settings_for, capsys, monkeypatch
):
    """id: ADR-0001"""
    private = "https://10.0.0.7/track.js"
    monkeypatch.setattr(
        "email_to_disk.acquire.import_url.socket.getaddrinfo",
        lambda host, port, **kw: [(2, 1, 6, "", (host, port))],
    )

    unit, recorder = run(
        tmp_path,
        settings_for,
        render=True,
        renderer=FakeRenderer([private]),
    )

    assert private not in recorder.asked
    assert "0 response(s) loaded, 1 refused, 0 failed" in capsys.readouterr().out
    assert metadata_of(unit)["rendered"] is True


def test_without_the_browser_the_run_says_how_to_install_it_and_still_imports(
    tmp_path, settings_for, capsys, monkeypatch
):
    """id: ADR-0005"""
    monkeypatch.setattr(
        "email_to_disk.acquire.page_render.browser_available",
        lambda: "playwright is not installed",
    )

    unit, _ = run(tmp_path, settings_for, render=True)

    out = capsys.readouterr().out
    assert out.count(INSTALL_LINE) == 1
    assert metadata_of(unit)["rendered"] is False
    assert "resource" not in [r["type"] for r in read_warc(unit / "rules.warc")]


def test_no_browser_never_calls_the_renderer_or_prints_the_install_line(
    tmp_path, settings_for, capsys
):
    """id: ADR-0005"""
    renderer = FakeRenderer([])

    unit, _ = run(tmp_path, settings_for, render=False, renderer=renderer)

    assert renderer.calls == 0
    assert "Playwright" not in capsys.readouterr().out
    assert metadata_of(unit)["rendered"] is False


def test_a_renderer_that_fails_still_imports_the_server_html(
    tmp_path, settings_for, capsys
):
    """id: ADR-0005"""
    renderer = FakeRenderer([], result=False)

    unit, _ = run(tmp_path, settings_for, render=True, renderer=renderer)

    assert renderer.calls == 1
    assert "Executable doesn't exist" in capsys.readouterr().out
    assert metadata_of(unit)["rendered"] is False
    assert responses(unit)[0]["body"] == HTML


def test_a_url_that_is_not_html_is_not_rendered(tmp_path, settings_for):
    """id: ADR-0005"""
    renderer = FakeRenderer([])

    run(
        tmp_path,
        settings_for,
        url=PDF,
        mapping={PDF: site()[PDF]},
        render=True,
        renderer=renderer,
    )

    assert renderer.calls == 0


def test_a_dry_run_does_not_render_and_says_it_would(tmp_path, settings_for, capsys):
    """id: ADR-0005"""
    renderer = FakeRenderer([])

    run(tmp_path, settings_for, dry_run=True, render=True, renderer=renderer)

    assert renderer.calls == 0
    assert "the page would be rendered in a browser" in capsys.readouterr().out
