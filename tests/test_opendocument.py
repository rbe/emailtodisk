"""OpenDocument extraction, with the stdlib only (feature 32).

An `.odt` used to be invisible to analysis, and *quietly*: with no extractor
registered it was not converted, not reported, and not even a failure. These
tests cover the mapping, and — more importantly — the containers this must
refuse rather than appear to succeed on.
"""

from __future__ import annotations

import zipfile
from pathlib import Path

from email_to_disk.archive.letter_cues import letter_cues
from email_to_disk.convert.base import STATUS_EXTRACTED, STATUS_FAILED
from email_to_disk.convert.opendocument import OpenDocumentConverter
from email_to_disk.convert.registry import build_default_registry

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


def odt(
    tmp_path: Path, body: str, *, name: str = "Angebot.odt", meta: str | None = None
) -> Path:
    path = tmp_path / name
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("mimetype", "application/vnd.oasis.opendocument.text")
        archive.writestr("content.xml", content(body))
        if meta is not None:
            archive.writestr("meta.xml", meta)
    return path


def extract(path: Path):
    return OpenDocumentConverter().to_markdown(path, None)


# ---------------------------------------------------------------------------
# The mapping
# ---------------------------------------------------------------------------


def test_headings_and_paragraphs(tmp_path):
    """id: ADR-0006"""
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
    """id: ADR-0006"""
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
    """id: ADR-0006"""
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
    """id: ADR-0006"""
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
    """id: ADR-0006"""
    path = tmp_path / "Notiz.fodt"
    path.write_text(content("<text:p>Ein flaches Dokument</text:p>"), encoding="utf-8")

    result = extract(path)

    assert result.status == STATUS_EXTRACTED
    assert "Ein flaches Dokument" in result.text


# ---------------------------------------------------------------------------
# What it refuses
# ---------------------------------------------------------------------------


def test_a_renamed_zip_is_refused_rather_than_listed(tmp_path):
    """id: ADR-0006"""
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
    """id: ADR-0006"""
    path = tmp_path / "Angebot.odt"
    path.write_bytes(b"just some bytes")

    assert extract(path).status == STATUS_FAILED


def test_malformed_xml_is_a_failure_not_a_crash(tmp_path):
    """id: ADR-0006"""
    path = tmp_path / "Angebot.odt"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("mimetype", "application/vnd.oasis.opendocument.text")
        archive.writestr("content.xml", "<office:document-content>")

    result = extract(path)

    assert result.status == STATUS_FAILED
    assert "malformed" in result.error_message


def test_an_empty_document_is_a_stated_failure(tmp_path):
    """id: ADR-0006"""
    result = extract(odt(tmp_path, "<text:p></text:p>"))

    assert result.status == STATUS_FAILED
    assert "no extractable text" in result.error_message


# ---------------------------------------------------------------------------
# Provenance
# ---------------------------------------------------------------------------


def test_a_recorded_page_count_is_read_and_an_absent_one_is_not_estimated(tmp_path):
    """id: ADR-0006"""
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
    """id: ADR-0006"""
    registry = build_default_registry()

    assert registry.for_path(Path("x/Angebot.odt")) is not None
    assert ".odt" in {s for e in [OpenDocumentConverter()] for s in e.suffixes}
    # Discovery is driven by the registry's suffix set, so registering the
    # extractor is the whole of making the format start being picked up.
    assert ".odt" in registry.suffixes()


# ---------------------------------------------------------------------------
# Footnotes, endnotes and comments (bug 90)
# ---------------------------------------------------------------------------

LETTER = Path(__file__).parent / "fixtures" / "files" / "letter.fodt"
DC = "http://purl.org/dc/elements/1.1/"


def note(body: str, *, kind: str = "footnote", citation: str = "1") -> str:
    return (
        f'<text:note text:note-class="{kind}"><text:note-citation>{citation}</text:note-citation>'
        f"<text:note-body>{body}</text:note-body></text:note>"
    )


def comment(body: str, *, author: str = "") -> str:
    creator = f"<dc:creator>{author}</dc:creator>" if author else ""
    return (
        f'<office:annotation xmlns:dc="{DC}">{creator}<dc:date>2018-05-02T10:00:00</dc:date>'
        f"{body}</office:annotation>"
    )


def test_each_note_in_the_libreoffice_letter_is_read_once_and_apart_from_the_body():
    """id: ADR-0006"""
    text = extract(LETTER).text

    for note_text in (
        "Endnote: Kopie an die Hausverwaltung.",
        "Gemäß § 573c BGB.",
        "Bitte prüfen.",
    ):
        assert text.count(note_text) == 1, note_text
    assert "GrüßeniEndnote" not in text
    assert "fristgerecht1Gemäß" not in text
    # The mark stays where the note was anchored; the text follows the body,
    # as the .doc and RTF readers write the same letter.
    assert "fristgerecht[^1]. Die „Kaution“" in text
    assert "Mit freundlichen Grüßen[^e1]" in text
    assert "Siehe die Hinweise.[^c1]" in text
    assert text.endswith(
        "Mit freundlichen Grüßen[^e1]\n\n"
        "## Footnotes\n\n[^1]: Gemäß § 573c BGB.\n\n"
        "## Endnotes\n\n[^e1]: Endnote: Kopie an die Hausverwaltung.\n\n"
        "## Comments\n\n[^c1]: A. Prüfer: Bitte prüfen."
    )


def test_the_letters_closing_is_read_so_a_name_under_it_is_its_author(tmp_path):
    # Glued to its endnote, the closing ran into the letter and was not a
    # closing at all, so the name under it was never read as the author.
    """id: ADR-0006"""
    source = LETTER.read_text(encoding="utf-8")
    closing = "</text:note></text:p>\n  </office:text>"
    assert source.count(closing) == 1
    signed = tmp_path / "Brief.fodt"
    signed.write_text(
        source.replace(
            closing, "</text:note></text:p><text:p>Anna Schmidt</text:p></office:text>"
        ),
        encoding="utf-8",
    )

    cues = letter_cues(extract(signed).text)

    assert cues.author is not None
    assert cues.author.name == "Anna Schmidt"


def test_a_note_is_marked_where_it_stands_in_a_heading_a_list_and_a_table(tmp_path):
    """id: ADR-0006"""
    result = extract(
        odt(
            tmp_path,
            f'<text:h text:outline-level="2">Leistungen{note("<text:p>Stand Mai.</text:p>")}</text:h>'
            "<text:list><text:list-item>"
            f"<text:p>Montage{note('<text:p>Ohne Gerüst.</text:p>', citation='2')}</text:p>"
            "</text:list-item></text:list>"
            "<table:table><table:table-row><table:table-cell><text:p>Posten</text:p></table:table-cell>"
            "</table:table-row><table:table-row><table:table-cell>"
            f"<text:p>Anfahrt{comment('<text:p>Zu hoch?</text:p>')}</text:p>"
            "</table:table-cell></table:table-row></table:table>",
        )
    )

    assert result.text == (
        "## Leistungen[^1]\n\n"
        "- Montage[^2]\n\n"
        "| Posten |\n|---|\n| Anfahrt[^c1] |\n\n"
        "## Footnotes\n\n[^1]: Stand Mai.\n[^2]: Ohne Gerüst.\n\n"
        "## Comments\n\n[^c1]: Zu hoch?"
    )


def test_a_note_of_several_paragraphs_is_one_entry_and_an_empty_one_leaves_no_mark(
    tmp_path,
):
    """id: ADR-0006"""
    result = extract(
        odt(
            tmp_path,
            "<text:p>Erstens"
            + note(
                "<text:p>Absatz eins.</text:p><text:list><text:list-item><text:p>Punkt."
                "</text:p></text:list-item></text:list><text:p>Absatz zwei.</text:p>",
                kind="endnote",
            )
            + ", zweitens"
            + note("<text:p/>", citation="2")
            + comment("<text:p>  </text:p>", author="B. Leer")
            + ".</text:p>",
        )
    )

    assert result.text == (
        "Erstens[^e1], zweitens.\n\n"
        "## Endnotes\n\n[^e1]: Absatz eins. Punkt. Absatz zwei."
    )


# ---------------------------------------------------------------------------
# Tracked changes
# ---------------------------------------------------------------------------


def test_text_a_tracked_change_deleted_is_not_read_and_inserted_text_is(tmp_path):
    # The change log keeps a deletion's text so it can be undone; the body no
    # longer contains it. An insertion is in the body between empty markers.
    """id: ADR-0006"""
    info = (
        f'<office:change-info xmlns:dc="{DC}"><dc:creator>A. Prüfer</dc:creator>'
        "<dc:date>2018-05-02T10:00:00</dc:date><text:p>Zu streng.</text:p></office:change-info>"
    )
    path = tmp_path / "Entwurf.fodt"
    path.write_text(
        '<?xml version="1.0"?>'
        f'<office:document xmlns:office="{OFFICE}" xmlns:text="{TEXT}">'
        "<office:body><office:text>"
        "<text:tracked-changes>"
        f'<text:changed-region text:id="ct1"><text:deletion>{info}'
        "<text:p>GESTRICHENER SATZ</text:p><text:list><text:list-item><text:p>GESTRICHENER PUNKT"
        "</text:p></text:list-item></text:list></text:deletion></text:changed-region>"
        f'<text:changed-region text:id="ct2"><text:insertion>{info}</text:insertion>'
        "</text:changed-region>"
        "</text:tracked-changes>"
        '<text:p>Es gilt<text:change text:change-id="ct1"/> die '
        '<text:change-start text:change-id="ct2"/>neue<text:change-end text:change-id="ct2"/>'
        " Frist.</text:p>"
        "</office:text></office:body></office:document>",
        encoding="utf-8",
    )

    assert extract(path).text == "Es gilt die neue Frist."
