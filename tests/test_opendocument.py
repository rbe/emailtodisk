"""OpenDocument extraction, with the stdlib only (feature 32).

An `.odt` used to be invisible to analysis, and *quietly*: with no extractor
registered it was not converted, not reported, and not even a failure. These
tests cover the mapping, and — more importantly — the containers this must
refuse rather than appear to succeed on.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

from email_to_disk.extractors.base import STATUS_EXTRACTED, STATUS_FAILED
from email_to_disk.extractors.opendocument import OpenDocumentExtractor
from email_to_disk.extractors.registry import build_default_registry

OFFICE = "urn:oasis:names:tc:opendocument:xmlns:office:1.0"
TEXT = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
TABLE = "urn:oasis:names:tc:opendocument:xmlns:table:1.0"
META = "urn:oasis:names:tc:opendocument:xmlns:meta:1.0"


def content(body: str) -> str:
    return (
        '<?xml version="1.0"?>'
        f'<office:document-content xmlns:office="{OFFICE}" xmlns:text="{TEXT}" '
        f'xmlns:table="{TABLE}">'
        f"<office:body><office:text>{body}</office:text></office:body>"
        "</office:document-content>"
    )


def odt(tmp_path: Path, body: str, *, name: str = "Angebot.odt", meta: str | None = None) -> Path:
    path = tmp_path / name
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("mimetype", "application/vnd.oasis.opendocument.text")
        archive.writestr("content.xml", content(body))
        if meta is not None:
            archive.writestr("meta.xml", meta)
    return path


def extract(path: Path):
    return OpenDocumentExtractor().extract(path, None)


# ---------------------------------------------------------------------------
# The mapping
# ---------------------------------------------------------------------------


def test_headings_and_paragraphs(tmp_path):
    result = extract(
        odt(
            tmp_path,
            '<text:h text:outline-level="1">Angebot</text:h>'
            '<text:h text:outline-level="3">Leistungen</text:h>'
            "<text:p>Sehr geehrte Damen und Herren</text:p>",
        )
    )

    assert result.status == STATUS_EXTRACTED
    assert "# Angebot" in result.text
    assert "### Leistungen" in result.text


def test_opendocument_whitespace_elements_are_not_lost(tmp_path):
    result = extract(
        odt(
            tmp_path,
            "<text:p>Zeile eins<text:line-break/>Zeile zwei</text:p>"
            '<text:p>A<text:s text:c="3"/>B<text:tab/>C</text:p>',
        )
    )

    # `text:s`, `text:tab` and `text:line-break` are elements, not characters,
    # so a naive itertext runs the words together - which reads as a conversion
    # that worked.
    assert "Zeile eins\nZeile zwei" in result.text
    assert "A   B C" in result.text


def test_a_nested_list_keeps_its_shape_and_is_not_rendered_twice(tmp_path):
    result = extract(
        tmp_path
        and odt(
            tmp_path,
            "<text:list>"
            "<text:list-item><text:p>Position eins</text:p></text:list-item>"
            "<text:list-item><text:p>Position zwei</text:p>"
            "<text:list><text:list-item><text:p>Unterpunkt</text:p></text:list-item></text:list>"
            "</text:list-item>"
            "</text:list>",
        )
    )

    assert "- Position eins" in result.text
    assert "  - Unterpunkt" in result.text
    # A paragraph inside a list is rendered by its container; rendering it again
    # would duplicate every line of every list.
    assert result.text.count("Position eins") == 1


def test_a_table_becomes_a_table_and_a_pipe_is_escaped(tmp_path):
    result = extract(
        odt(
            tmp_path,
            "<table:table>"
            "<table:table-row><table:table-cell><text:p>Posten</text:p></table:table-cell>"
            "<table:table-cell><text:p>Betrag</text:p></table:table-cell></table:table-row>"
            "<table:table-row><table:table-cell><text:p>A|B</text:p></table:table-cell>"
            "<table:table-cell><text:p>1.250,00</text:p></table:table-cell></table:table-row>"
            "</table:table>",
        )
    )

    assert "| Posten | Betrag |" in result.text
    assert "|---|---|" in result.text
    # One unescaped pipe turns the rest of the table into prose.
    assert r"A\|B" in result.text


def test_a_flat_document_needs_no_container(tmp_path):
    path = tmp_path / "Notiz.fodt"
    path.write_text(content("<text:p>Ein flaches Dokument</text:p>"), encoding="utf-8")

    result = extract(path)

    assert result.status == STATUS_EXTRACTED
    assert "Ein flaches Dokument" in result.text


# ---------------------------------------------------------------------------
# What it refuses
# ---------------------------------------------------------------------------


def test_a_renamed_zip_is_refused_rather_than_listed(tmp_path):
    path = tmp_path / "Angebot.odt"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("something.txt", "not an OpenDocument file at all")

    result = extract(path)

    # is_zipfile accepts any well-formed archive; the mimetype member is what
    # makes the container identifiable. Without this check a renamed .zip
    # "converts" into a listing of its contents, recorded as a success.
    assert result.status == STATUS_FAILED
    assert "not an OpenDocument package" in result.error_message


def test_a_file_that_is_not_a_container_at_all_fails_cleanly(tmp_path):
    path = tmp_path / "Angebot.odt"
    path.write_bytes(b"just some bytes")

    assert extract(path).status == STATUS_FAILED


def test_malformed_xml_is_a_failure_not_a_crash(tmp_path):
    path = tmp_path / "Angebot.odt"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("mimetype", "application/vnd.oasis.opendocument.text")
        archive.writestr("content.xml", "<office:document-content>")

    result = extract(path)

    assert result.status == STATUS_FAILED
    assert "malformed" in result.error_message


def test_an_empty_document_is_a_stated_failure(tmp_path):
    result = extract(odt(tmp_path, "<text:p></text:p>"))

    assert result.status == STATUS_FAILED
    assert "no extractable text" in result.error_message


# ---------------------------------------------------------------------------
# Provenance
# ---------------------------------------------------------------------------


def test_a_recorded_page_count_is_read_and_an_absent_one_is_not_estimated(tmp_path):
    meta = (
        '<?xml version="1.0"?>'
        f'<office:document-meta xmlns:office="{OFFICE}" xmlns:meta="{META}">'
        f'<office:meta><meta:document-statistic meta:page-count="4"/></office:meta>'
        "</office:document-meta>"
    )
    with_meta = odt(tmp_path, "<text:p>Text</text:p>", meta=meta)
    without = odt(tmp_path, "<text:p>Text</text:p>", name="Ohne.odt")

    assert extract(with_meta).page_count == 4
    # Written by the last application to save the file, and absent otherwise.
    # Estimating one from the character count would be a guess presented as a
    # measurement - the rule schema 4 set for amounts.
    assert extract(without).page_count is None


def test_the_format_is_discoverable_through_the_registry(tmp_path):
    registry = build_default_registry()

    assert registry.for_path(Path("x/Angebot.odt")) is not None
    assert ".odt" in {s for e in [OpenDocumentExtractor()] for s in e.suffixes}
    # Discovery is driven by the registry's suffix set, so registering the
    # extractor is the whole of making the format start being picked up.
    assert ".odt" in registry.suffixes()
