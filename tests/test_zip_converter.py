"""ZIP attachments: the documents inside, read by the pipeline's own converters.

A `.zip` used to be counted under "No Extractor For Format" and nothing more, so
what it carried never reached analysis. These tests cover the reading - one
sidecar for the ZIP, each member through the converter its suffix names - and,
more importantly, what an odd or hostile archive must not be able to do: escape
the temporary directory, exhaust memory or disk, leave files behind, or make a
member disappear without a count (review RC8).

Every ZIP is built in tmp_path with `zipfile`. No network, no Tesseract: the
OCR path is a fake that answers the way the PDF converter's fallback does.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import io
from pathlib import Path
import tempfile
import unicodedata
import zipfile

import pytest

from email_to_disk.archive.provenance import OCR_MARKER, sidecar_shows_ocr
from email_to_disk.convert import zipped
from email_to_disk.convert.base import (
    STATUS_FAILED,
    ConversionResult,
    Converter,
    display_path,
)
from email_to_disk.convert.plain import PlainTextConverter
from email_to_disk.convert.registry import ConverterRegistry, build_default_registry
from email_to_disk.convert.sidecar import convert_file
from email_to_disk.convert.zipped import ZipConverter
from email_to_disk.settings import PipelineSettings
from tests.fixtures.documents import make_docx, make_text_pdf


@pytest.fixture(autouse=True)
def scratch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Every temporary directory lands where the test can look - and must be gone after."""
    folder = tmp_path / "scratch"
    folder.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(folder))
    yield folder
    assert list(folder.iterdir()) == [], (
        "the converter left its temporary directory behind"
    )


@pytest.fixture
def unit(tmp_path: Path) -> Path:
    folder = tmp_path / "2024-01-05_0900_Unterlagen"
    folder.mkdir()
    return folder


class ScanFake(Converter):
    """Answers as the PDF converter's OCR fallback does, and records what it was handed."""

    name = "scan"
    suffixes = (".pdf",)

    def __init__(self) -> None:
        self.seen: list[tuple[Path, str]] = []

    def to_markdown(self, path, settings):
        self.seen.append((path, display_path(path, settings)))
        content = path.read_text(encoding="utf-8")
        return ConversionResult.success(
            f"<!-- Page 1 (OCR) -->\n{content}", self.name, used_ocr=True, page_count=1
        )


class Exploding(Converter):
    """Breaks the never-raise contract."""

    name = "exploding"
    suffixes = (".docx",)

    def to_markdown(self, path, settings):
        raise RuntimeError("converter bug")


class Refusing(Converter):
    """Fails the way real converters do: naming the file it was handed."""

    name = "refusing"
    suffixes = (".odt",)

    def to_markdown(self, path, settings):
        return ConversionResult.failure(self.name, f"cannot open {path}")


def make_registry(*extra: Converter) -> ConverterRegistry:
    registry = ConverterRegistry()
    registry.register(PlainTextConverter())
    for converter in extra:
        registry.register(converter)
    registry.register(ZipConverter(registry))
    return registry


def settings_at(root: Path) -> PipelineSettings:
    """Settings whose archive is ``root``, isolated from config.json and the environment."""
    return PipelineSettings.resolve(
        config_file=None, env={}, overrides={"output_dir": str(root)}
    )


def convert(path: Path, *extra: Converter) -> ConversionResult:
    # `unit` sits directly under the archive root.
    return (
        make_registry(*extra)
        .get("zip")
        .to_markdown(path, settings_at(path.parent.parent))
    )


def zip_bytes(members, compression: int = zipfile.ZIP_DEFLATED) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=compression) as archive:
        for name, data in members:
            archive.writestr(name, data)
    return buffer.getvalue()


def make_zip(path: Path, members, compression: int = zipfile.ZIP_DEFLATED) -> Path:
    path.write_bytes(zip_bytes(members, compression))
    return path


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------


def test_one_sidecar_holds_every_member_in_archive_order(unit):
    """id: ADR-0006"""
    path = make_zip(
        unit / "Unterlagen.zip",
        [
            ("Brief.txt", "Sehr geehrte Frau Muster"),
            ("daten.bin", b"\x00\x01\x02"),
            ("Anhang/Liste.txt", "Punkt eins"),
        ],
    )

    result = convert(path)

    assert result.ok and result.extractor == "zip"
    assert result.used_ocr is False and result.page_count is None
    assert result.text.startswith(
        "# ZIP archive: Unterlagen.zip\n\n3 files: 2 read, 1 not read.\n\n"
    )
    assert "## Brief.txt\n\nSehr geehrte Frau Muster\n\n" in result.text
    assert "## Anhang/Liste.txt\n\nPunkt eins\n\n" in result.text
    assert (
        result.text.index("## Brief.txt")
        < result.text.index("## Anhang/Liste.txt")
        < result.text.index("## Not read")
    )
    assert result.text.endswith("## Not read\n\n- daten.bin: no extractor for .bin\n")


def test_markdown_inside_a_zip_is_the_senders_document(unit):
    # In a unit folder every *.md is pipeline output; inside a ZIP it cannot be.
    """id: ADR-0006"""
    path = make_zip(
        unit / "Unterlagen.zip", [("notes.md", "# Notizen\n\nRueckruf am Montag")]
    )

    assert "## notes.md\n\n# Notizen\n\nRueckruf am Montag" in convert(path).text


def test_a_member_with_no_suffix_is_named_not_dropped(unit):
    """id: ADR-0006"""
    path = make_zip(unit / "Unterlagen.zip", [("README", "x"), ("a.txt", "a")])

    assert "- README: no extractor for (no suffix)" in convert(path).text


def test_a_failed_member_carries_its_converters_reason(unit):
    """id: ADR-0006"""
    path = make_zip(unit / "Unterlagen.zip", [("leer.txt", ""), ("a.txt", "a")])

    assert "- leer.txt: File contained no readable text" in convert(path).text


def test_a_raising_member_converter_costs_only_that_member(unit):
    """id: ADR-0006"""
    path = make_zip(
        unit / "Unterlagen.zip", [("kaputt.docx", b"PK"), ("a.txt", "lesbar")]
    )

    result = convert(path, Exploding())

    assert result.ok
    assert "## a.txt\n\nlesbar" in result.text
    assert "- kaputt.docx: Unhandled extractor error: converter bug" in result.text


def test_members_go_to_the_converters_an_attachment_would(unit, tmp_path, settings_for):
    """id: ADR-0006"""
    office = "urn:oasis:names:tc:opendocument:xmlns:office:1.0"
    text = "urn:oasis:names:tc:opendocument:xmlns:text:1.0"
    odt = zip_bytes(
        [
            ("mimetype", "application/vnd.oasis.opendocument.text"),
            (
                "content.xml",
                f'<?xml version="1.0"?><office:document-content xmlns:office="{office}"'
                f' xmlns:text="{text}"><office:body><office:text>'
                "<text:p>Angebot aus ODT</text:p></office:text></office:body>"
                "</office:document-content>",
            ),
        ]
    )
    path = make_zip(
        unit / "Unterlagen.zip",
        [
            ("Vertrag.pdf", make_text_pdf("Textebene aus PDF")),
            ("Brief.docx", make_docx(["Absatz aus DOCX"], heading="Brief")),
            ("Angebot.odt", odt),
        ],
    )
    registry = build_default_registry()  # the stock set, the ZIP converter included

    result = registry.for_path(path).to_markdown(path, settings_for(tmp_path))

    assert result.text.startswith(
        "# ZIP archive: Unterlagen.zip\n\n3 files: 3 read, 0 not read.\n"
    )
    assert "## Vertrag.pdf\n\nTextebene aus PDF" in result.text
    assert "## Brief.docx\n\n# Brief\n\nAbsatz aus DOCX" in result.text
    assert "## Angebot.odt\n\nAngebot aus ODT" in result.text
    assert result.used_ocr is False


def test_ocr_in_any_member_marks_the_sidecar_and_its_markers_survive(unit):
    """id: ADR-0006"""
    path = make_zip(
        unit / "Unterlagen.zip", [("a.txt", "Text"), ("Scan.pdf", "gescannt")]
    )
    scan = ScanFake()

    result = convert(path, scan)

    assert result.used_ocr is True
    assert "## Scan.pdf\n\n<!-- Page 1 (OCR) -->\ngescannt" in result.text
    assert OCR_MARKER.search(result.text)
    # The temporary copy is named by where it sits in the archive, not in scratch.
    assert [shown for _, shown in scan.seen] == [f"{unit.name}/Unterlagen.zip/Scan.pdf"]


# ---------------------------------------------------------------------------
# Nested archives
# ---------------------------------------------------------------------------


def test_a_nested_zip_is_read_under_its_own_path(unit):
    """id: ADR-0006"""
    inner = zip_bytes([("Foto.pdf", "Bildtext"), ("b.txt", "innen")])
    path = make_zip(
        unit / "Unterlagen.zip", [("a.txt", "aussen"), ("docs/inner.zip", inner)]
    )
    scan = ScanFake()

    result = convert(path, scan)

    assert result.text.startswith(
        "# ZIP archive: Unterlagen.zip\n\n3 files: 3 read, 0 not read.\n"
    )
    assert "## a.txt\n\naussen" in result.text
    assert (
        "## docs/inner.zip/Foto.pdf\n\n<!-- Page 1 (OCR) -->\nBildtext" in result.text
    )
    assert "## docs/inner.zip/b.txt\n\ninnen" in result.text
    assert result.used_ocr is True
    # The chain of ZIPs, each by its name inside the one holding it, as headed above.
    assert [shown for _, shown in scan.seen] == [
        f"{unit.name}/Unterlagen.zip/docs/inner.zip/Foto.pdf"
    ]


def test_nesting_stops_at_max_depth(unit):
    """id: ADR-0006"""
    level4 = zip_bytes([("vier.txt", "zu tief")])
    level3 = zip_bytes([("drei.txt", "drei"), ("l4.zip", level4)])
    level2 = zip_bytes([("l3.zip", level3)])
    path = make_zip(unit / "Unterlagen.zip", [("l2.zip", level2)])

    result = convert(path)

    assert "## l2.zip/l3.zip/drei.txt\n\ndrei" in result.text
    assert (
        "- l2.zip/l3.zip/l4.zip: a ZIP nested more than 3 deep is not opened"
        in result.text
    )
    assert "zu tief" not in result.text


def test_max_depth_is_read_at_call_time(unit, monkeypatch):
    """id: ADR-0006"""
    monkeypatch.setattr(zipped, "MAX_DEPTH", 1)
    inner = zip_bytes([("b.txt", "innen")])
    path = make_zip(unit / "Unterlagen.zip", [("a.txt", "a"), ("inner.zip", inner)])

    result = convert(path)

    assert "- inner.zip: a ZIP nested more than 1 deep is not opened" in result.text
    assert "innen" not in result.text


def test_an_unreadable_or_empty_nested_zip_is_listed(unit):
    """id: ADR-0006"""
    path = make_zip(
        unit / "Unterlagen.zip",
        [
            ("a.txt", "a"),
            ("kaputt.zip", b"not a zip at all"),
            ("leer.zip", zip_bytes([])),
        ],
    )

    text = convert(path).text

    assert "3 files: 1 read, 2 not read." in text
    assert "- kaputt.zip: Not a readable ZIP archive: File is not a zip file" in text
    assert "- leer.zip: ZIP archive is empty" in text


# ---------------------------------------------------------------------------
# Limits
# ---------------------------------------------------------------------------


def test_files_past_the_member_limit_are_counted_not_opened(unit, monkeypatch):
    """id: ADR-0006"""
    monkeypatch.setattr(zipped, "MAX_MEMBERS", 2)
    path = make_zip(
        unit / "Unterlagen.zip", [(f"{n}.txt", f"Datei {n}") for n in range(1, 5)]
    )

    result = convert(path)

    assert result.text.startswith(
        "# ZIP archive: Unterlagen.zip\n\n4 files: 2 read, 2 not read.\n"
    )
    assert "## 2.txt" in result.text and "## 3.txt" not in result.text
    assert (
        "- (2 more files): not opened, over the limit of 2 files per attachment"
        in result.text
    )


def test_the_member_limit_spans_nested_archives(unit, monkeypatch):
    """id: ADR-0006"""
    monkeypatch.setattr(zipped, "MAX_MEMBERS", 2)
    inner = zip_bytes([("b.txt", "b"), ("c.txt", "c")])
    path = make_zip(unit / "Unterlagen.zip", [("inner.zip", inner), ("d.txt", "d")])

    text = convert(path).text

    # inner.zip and inner.zip/b.txt take the two places.
    assert "3 files: 1 read, 2 not read." in text
    assert "## inner.zip/b.txt" in text
    assert "- inner.zip/(1 more file): not opened" in text
    assert "- (1 more file): not opened" in text


def test_a_member_declaring_more_than_the_limit_is_not_read(unit, monkeypatch):
    """id: ADR-0006"""
    monkeypatch.setattr(zipped, "MAX_MEMBER_BYTES", 50)
    path = make_zip(
        unit / "Unterlagen.zip", [("gross.txt", "x" * 100), ("klein.txt", "ok")]
    )

    text = convert(path).text

    assert (
        "- gross.txt: 100 bytes uncompressed, over the limit of 50 bytes per file"
        in text
    )
    assert "## klein.txt\n\nok" in text


def test_the_attachment_total_is_capped(unit, monkeypatch):
    """id: ADR-0006"""
    monkeypatch.setattr(zipped, "MAX_TOTAL_BYTES", 25)
    path = make_zip(
        unit / "Unterlagen.zip", [(f"{n}.txt", "0123456789") for n in "abc"]
    )

    text = convert(path).text

    assert "## a.txt" in text and "## b.txt" in text
    assert "- c.txt: over the limit of 25 bytes uncompressed per attachment" in text


def test_the_total_counts_a_nested_archive_and_its_contents(unit, monkeypatch):
    """id: ADR-0006"""
    inner = zip_bytes([("x.txt", "y" * 100)], compression=zipfile.ZIP_STORED)
    monkeypatch.setattr(zipped, "MAX_TOTAL_BYTES", len(inner) + 50)
    path = make_zip(unit / "Unterlagen.zip", [("inner.zip", inner), ("a.txt", "kurz")])

    text = convert(path).text

    assert "- inner.zip/x.txt: over the limit of" in text
    assert "## a.txt\n\nkurz" in text


def test_an_extreme_compression_ratio_is_not_read(unit, monkeypatch):
    """id: ADR-0006"""
    monkeypatch.setattr(zipped, "RATIO_CHECKED_ABOVE_BYTES", 1000)
    varied = " ".join(str(n * 7919 % 10007) for n in range(600))
    path = make_zip(
        unit / "Unterlagen.zip", [("nullen.txt", "0" * 100_000), ("zahlen.txt", varied)]
    )

    text = convert(path).text

    assert "- nullen.txt: compression ratio of " in text
    assert ":1, over the limit of 200:1" in text
    assert "## zahlen.txt" in text


@pytest.mark.parametrize(
    ("limit", "reason"),
    [
        (
            "MAX_MEMBER_BYTES",
            "more than 100 bytes uncompressed, though it declared 10 bytes",
        ),
        ("MAX_TOTAL_BYTES", "over the limit of 100 bytes uncompressed per attachment"),
    ],
)
def test_bytes_are_counted_while_streaming_whatever_the_header_says(
    unit, monkeypatch, limit, reason
):
    # CPython's reader stops at the declared size, so no real archive yields
    # more than it declares; a reader that does is simulated instead.
    """id: ADR-0006"""
    monkeypatch.setattr(zipped, limit, 100)
    path = make_zip(
        unit / "Unterlagen.zip", [("a.txt", "ok"), ("luege.txt", "0123456789")]
    )
    real_open = zipfile.ZipFile.open

    def lying_open(self, name, *args, **kwargs):
        member = name.filename if isinstance(name, zipfile.ZipInfo) else name
        if member == "luege.txt":
            return io.BytesIO(b"x" * 10_000)
        return real_open(self, name, *args, **kwargs)

    monkeypatch.setattr(zipfile.ZipFile, "open", lying_open)

    result = convert(path)

    assert result.ok and "## a.txt\n\nok" in result.text
    assert f"- luege.txt: {reason}" in result.text
    assert "xxxx" not in result.text


def test_a_real_member_that_understates_its_size_is_not_read(unit):
    # What a lying header does to CPython's reader: it stops at the declared
    # size, and the checksum over the truncated bytes then fails.
    """id: ADR-0006"""
    data = bytearray(
        zip_bytes(
            [("a.txt", "x" * 100), ("b.txt", "ok")], compression=zipfile.ZIP_STORED
        )
    )
    entry = data.index(b"PK\x01\x02")  # a.txt's central directory entry
    data[entry + 24 : entry + 28] = (10).to_bytes(4, "little")  # uncompressed size
    path = unit / "Unterlagen.zip"
    path.write_bytes(bytes(data))

    text = convert(path).text

    assert "- a.txt: could not be extracted: Bad CRC-32 for file 'a.txt'" in text
    assert "## b.txt\n\nok" in text


def test_each_member_is_deleted_before_the_next_is_written(unit):
    """id: ADR-0006"""
    seen: list[list[str]] = []

    class Looking(Converter):
        name = "looking"
        suffixes = (".pdf",)

        def to_markdown(self, path, settings):
            seen.append(sorted(p.name for p in path.parent.iterdir()))
            return ConversionResult.success("text", self.name)

    path = make_zip(unit / "Unterlagen.zip", [(f"{n}.pdf", "x") for n in range(3)])

    convert(path, Looking())

    assert seen == [["0.pdf"], ["1.pdf"], ["2.pdf"]]


# ---------------------------------------------------------------------------
# What is refused
# ---------------------------------------------------------------------------


def test_an_encrypted_member_is_listed_and_no_password_is_tried(unit):
    """id: ADR-0006"""
    path = unit / "Unterlagen.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("offen.txt", "lesbar")
        archive.writestr("geheim.txt", "verschluesselt")
        # writestr resets the flags; the central directory, which is what a
        # reader consults, is written at close.
        archive.getinfo("geheim.txt").flag_bits |= 0x1

    text = convert(path).text

    assert "## offen.txt\n\nlesbar" in text
    assert "- geheim.txt: encrypted; no password is tried" in text
    assert "verschluesselt" not in text


def test_an_archive_of_only_encrypted_members_is_password_protected(unit):
    """id: ADR-0006"""
    path = unit / "Unterlagen.zip"
    with zipfile.ZipFile(path, "w") as archive:
        for name in ("a.txt", "b.pdf"):
            archive.writestr(name, "x")
            archive.getinfo(name).flag_bits |= 0x1

    result = convert(path)

    assert result.status == STATUS_FAILED
    assert result.error_message == (
        "ZIP archive is password-protected (2 encrypted files); no password is tried"
    )


def test_a_symbolic_link_is_not_followed(unit):
    """id: ADR-0006"""
    link = zipfile.ZipInfo("verweis.txt")
    link.create_system = 3
    link.external_attr = 0o120777 << 16
    path = make_zip(unit / "Unterlagen.zip", [(link, "/etc/passwd"), ("a.txt", "a")])

    text = convert(path).text

    assert "- verweis.txt: symbolic link, not followed" in text
    assert "/etc/passwd" not in text


def test_member_names_never_become_paths(unit, scratch, tmp_path):
    """id: ADR-0006"""
    names = [
        "../../escape.pdf",
        "../../../../escape.pdf",  # joined naively, this one lands outside the scratch folder
        "/abs/escape.pdf",
        "..\\..\\escape.pdf",
        "C:\\escape.pdf",
        "a/../../escape.pdf",
    ]
    path = make_zip(unit / "Unterlagen.zip", [(name, f"from {name}") for name in names])
    scan = ScanFake()

    result = convert(path, scan)

    for name in names:
        assert f"## {name}\n\n<!-- Page 1 (OCR) -->\nfrom {name}" in result.text
    assert len(scan.seen) == len(names)
    for (handed, shown), name in zip(scan.seen, names):
        assert handed.resolve().is_relative_to(scratch.resolve())
        # Display text, the same the sidecar heads it with; nothing resolves it.
        assert shown == f"{unit.name}/Unterlagen.zip/{name}"
    assert list(tmp_path.rglob("escape*")) == []
    assert not Path("/abs/escape.pdf").exists()
    assert list(scratch.iterdir()) == []


def test_file_system_noise_is_ignored_and_counted(unit):
    """id: ADR-0006"""
    path = make_zip(
        unit / "Unterlagen.zip",
        [
            ("docs/", b""),
            ("docs/Brief.txt", "Inhalt"),
            ("__MACOSX/", b""),
            ("__MACOSX/docs/._Brief.txt", b"\x00\x05\x16\x07"),
            (".DS_Store", b"Bud1"),
            ("docs/.DS_Store", b"Bud1"),
            ("Thumbs.db", b"\xd0\xcf"),
            ("docs/Desktop.ini", "[.ShellClassInfo]"),
        ],
    )

    result = convert(path)

    assert result.text.startswith(
        "# ZIP archive: Unterlagen.zip\n\n1 file: 1 read, 0 not read."
        " Ignored: 2 folder entries, 5 system files.\n"
    )
    assert "## docs/Brief.txt\n\nInhalt" in result.text
    assert "## Not read" not in result.text
    assert "Bud1" not in result.text and "ShellClassInfo" not in result.text


@pytest.mark.parametrize(
    ("stored", "shown"),
    [
        ("Übersicht.txt".encode("utf-8"), "Übersicht.txt"),
        # macOS also writes names decomposed; shown composed, as every name here is.
        (unicodedata.normalize("NFD", "Café.txt").encode("utf-8"), "Café.txt"),
        # Not UTF-8, so the format's own cp437 reading stands: 0x81 is "ü".
        (b"\x81ber.txt", "über.txt"),
    ],
)
def test_a_name_without_the_utf8_flag(unit, stored, shown):
    # zipfile flags every name it writes as UTF-8, so a name stored as UTF-8
    # without the flag - as macOS tools write it - is made by swapping the bytes
    # in. Same length, so no offset moves.
    """id: ADR-0006"""
    placeholder = b"P" * (len(stored) - 4) + b".txt"
    data = zip_bytes([(placeholder.decode("ascii"), "Inhalt")])
    path = unit / "Unterlagen.zip"
    path.write_bytes(data.replace(placeholder, stored))
    with zipfile.ZipFile(path) as archive:
        assert not archive.infolist()[0].flag_bits & 0x800

    assert f"## {shown}\n\nInhalt" in convert(path).text


def test_a_name_cannot_break_out_of_its_heading_or_reorder_itself(unit):
    """id: ADR-0006"""
    right_to_left_override = chr(0x202E)
    path = make_zip(
        unit / "Unterlagen.zip",
        [
            ("a\n## Eingeschoben.txt", "x"),
            (f"Rechnung{right_to_left_override}fdp.txt", "y"),
        ],
    )

    text = convert(path).text

    assert "## a?## Eingeschoben.txt\n\nx" in text
    assert "\n## Eingeschoben" not in text
    assert "## Rechnung?fdp.txt\n\ny" in text
    assert right_to_left_override not in text


def test_a_very_long_name_is_shown_with_its_middle_elided(unit):
    """id: ADR-0006"""
    path = make_zip(unit / "Unterlagen.zip", [("a" * 2000 + "-ende.txt", "Inhalt")])

    text = convert(path).text

    heading = next(line for line in text.splitlines() if line.startswith("## "))
    assert len(heading) <= len("## ") + 300
    assert (
        heading.startswith("## aaa")
        and "…" in heading
        and heading.endswith("-ende.txt")
    )
    assert text.endswith(
        "\n\nInhalt\n"
    )  # still read: the suffix comes from the full name


# ---------------------------------------------------------------------------
# Failures: never raised, always explained
# ---------------------------------------------------------------------------


def test_an_empty_zip_is_a_failure(unit):
    """id: ADR-0006"""
    result = convert(make_zip(unit / "Unterlagen.zip", []))

    assert result.status == STATUS_FAILED
    assert result.error_message == "ZIP archive is empty"


def test_a_zip_of_only_noise_is_empty(unit):
    """id: ADR-0006"""
    path = make_zip(unit / "Unterlagen.zip", [("__MACOSX/", b""), (".DS_Store", b"x")])

    result = convert(path)

    assert result.status == STATUS_FAILED
    assert result.error_message == (
        "ZIP archive is empty: it holds only 1 folder entry and 1 system file"
    )


def test_a_signature_or_an_icon_inside_is_counted_not_listed_as_unread(unit):
    # No document, so no gap: the "Not read" list is for what is missing.
    """id: ADR-0006"""
    path = make_zip(
        unit / "Unterlagen.zip",
        [
            ("Brief.txt", "Inhalt"),
            ("smime.p7s", b"\x30\x82"),
            ("img/Logo.ICO", b"\x00\x00\x01\x00"),
        ],
    )

    result = convert(path)

    assert result.text.startswith(
        "# ZIP archive: Unterlagen.zip\n\n1 file: 1 read, 0 not read."
        " Ignored: 2 files that are not documents.\n"
    )
    assert "## Not read" not in result.text


def test_a_zip_holding_only_a_signature_is_empty(unit):
    """id: ADR-0006"""
    path = make_zip(unit / "signiert.zip", [("smime.p7s", b"\x30\x82")])

    result = convert(path)

    assert result.status == STATUS_FAILED
    assert result.error_message == (
        "ZIP archive is empty: it holds only 1 file that is not a document"
    )


def test_a_converter_registered_for_an_icon_reads_it(unit):
    """id: ADR-0006"""

    class IconReader(Converter):
        name = "icon"
        suffixes = (".ico",)

        def to_markdown(self, path, settings):
            return ConversionResult.success("ein Symbol", self.name)

    path = make_zip(unit / "Unterlagen.zip", [("Logo.ico", b"\x00\x00\x01\x00")])

    result = convert(path, IconReader())

    assert "## Logo.ico\n\nein Symbol" in result.text


@pytest.mark.parametrize(
    "data",
    [b"", b"not a zip", zip_bytes([("a.txt", "x" * 1000)])[:60]],
    ids=["empty-file", "not-a-zip", "truncated"],
)
def test_bytes_that_are_not_a_zip_fail_without_raising(unit, data):
    """id: ADR-0006"""
    path = unit / "Unterlagen.zip"
    path.write_bytes(data)

    result = convert(path)

    assert result.status == STATUS_FAILED
    assert result.error_message.startswith("Not a readable ZIP archive: ")


def test_nothing_readable_names_every_member(unit):
    """id: ADR-0006"""
    path = make_zip(
        unit / "Unterlagen.zip", [("a.bin", b"\x00"), ("README", "x"), ("leer.txt", "")]
    )

    result = convert(path)

    assert result.status == STATUS_FAILED
    assert result.error_message == (
        "Nothing in the ZIP archive could be read: a.bin: no extractor for .bin;"
        " README: no extractor for (no suffix); leer.txt: File contained no readable text"
    )


def test_a_long_failure_names_twenty_and_counts_the_rest(unit):
    """id: ADR-0006"""
    path = make_zip(
        unit / "Unterlagen.zip", [(f"{n:02d}.bin", b"\x00") for n in range(25)]
    )

    message = convert(path).error_message

    assert "19.bin: no extractor for .bin; and 5 more" in message
    assert "20.bin" not in message


def test_a_member_that_fails_its_checksum_is_listed(unit):
    """id: ADR-0006"""
    data = zip_bytes(
        [("a.txt", "hello world"), ("b.txt", "intakt")], compression=zipfile.ZIP_STORED
    )
    path = unit / "Unterlagen.zip"
    path.write_bytes(data.replace(b"hello world", b"hello WORLD"))

    text = convert(path).text

    assert "- a.txt: could not be extracted: Bad CRC-32 for file 'a.txt'" in text
    assert "## b.txt\n\nintakt" in text


def test_an_unsupported_compression_method_is_listed(unit):
    """id: ADR-0006"""
    path = unit / "Unterlagen.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("a.txt", "lesbar")
        archive.writestr("b.txt", "fremd")
        archive.getinfo("b.txt").compress_type = 99  # a method this reader lacks

    text = convert(path).text

    assert "- b.txt: could not be extracted: " in text
    assert "## a.txt\n\nlesbar" in text


def test_an_unforeseen_error_is_a_failure_not_a_raise(unit, monkeypatch):
    """id: ADR-0006"""

    def broken(self, *args):
        raise RuntimeError("unforeseen")

    monkeypatch.setattr(ZipConverter, "_walk_archive", broken)

    result = convert(make_zip(unit / "Unterlagen.zip", [("a.txt", "a")]))

    assert result.status == STATUS_FAILED
    assert result.error_message == "ZIP extraction failed: unforeseen"


# ---------------------------------------------------------------------------
# Output that stays put
# ---------------------------------------------------------------------------


def test_a_reason_never_names_the_temporary_directory(unit, scratch):
    """id: ADR-0006"""
    path = make_zip(unit / "Unterlagen.zip", [("a.txt", "a"), ("Brief.odt", b"PK")])

    first = convert(path, Refusing())
    second = convert(path, Refusing())

    # The sidecar's bytes decide its mtime, which --redo-changed-sources reads.
    assert "- Brief.odt: cannot open Brief.odt" in first.text
    assert str(scratch) not in first.text
    assert first.text == second.text


def test_members_not_read_are_named_on_the_console(unit, capsys):
    """id: ADR-0006"""
    convert(make_zip(unit / "Unterlagen.zip", [("a.txt", "a"), ("daten.bin", b"\x00")]))

    out = capsys.readouterr().out

    assert (
        f"{unit.name}/Unterlagen.zip: 1 of 2 files inside not read"
        " - daten.bin: no extractor for .bin"
    ) in out


def test_a_fully_read_zip_prints_nothing(unit, capsys):
    """id: ADR-0006"""
    convert(make_zip(unit / "Unterlagen.zip", [("a.txt", "a")]))

    assert capsys.readouterr().out == ""


def test_one_instance_serves_concurrent_calls(tmp_path):
    """id: ADR-0006"""
    paths = []
    for n in range(8):
        folder = tmp_path / f"unit{n}"
        folder.mkdir()
        members = [(f"{n}-{m}.txt", f"Datei {n}.{m}") for m in range(3)] + [
            ("x.bin", b"\x00")
        ]
        paths.append(make_zip(folder / "Unterlagen.zip", members))
    converter = make_registry().get("zip")
    settings = settings_at(tmp_path)
    expected = [converter.to_markdown(path, settings).text for path in paths]

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(
            pool.map(lambda path: converter.to_markdown(path, settings), paths)
        )

    assert all(text.startswith("# ZIP archive: Unterlagen.zip\n") for text in expected)
    assert [result.text for result in results] == expected


def test_the_driver_writes_one_sidecar_and_nothing_else(tmp_path, settings_for):
    """id: ADR-0006"""
    archive_root = tmp_path / "archive"
    folder = archive_root / "2024-01-05" / "2024-01-05_0900_Unterlagen"
    folder.mkdir(parents=True)
    path = make_zip(
        folder / "Unterlagen.zip", [("Scan.pdf", "gescannt"), ("Brief.txt", "Hallo")]
    )

    status, sidecar, result = convert_file(
        path, settings_for(archive_root), registry=make_registry(ScanFake())
    )

    assert status == "converted"
    assert sidecar == folder / "Unterlagen.zip.md"
    assert sorted(p.name for p in folder.iterdir()) == [
        "Unterlagen.zip",
        "Unterlagen.zip.md",
    ]
    assert sidecar.read_text(encoding="utf-8") == result.text
    assert sidecar_shows_ocr(sidecar)
