"""Bytes into text, with no byte lost and nothing guessed silently (review RC17).

The one decoder for a text file of unknown encoding: a text attachment
(``convert.plain``), a calendar line (``convert.ics``) and a chat export
(``acquire.chat.export_text``). It lives in ``archive`` because both stages
import from here already, and it imports nothing beyond the standard library,
so reading a chat export does not load the convert registry.

In order:

1. **A byte-order mark decides** - UTF-32 (checked first: its little-endian
   mark begins with UTF-16's), UTF-8, UTF-16. A file whose mark promises more
   than it keeps is still read in that encoding, each unreadable unit as
   U+FFFD, and counted.
2. **UTF-16 without a mark**, recognised by its NUL bytes: in mostly-Latin
   UTF-16 every second byte is NUL, always on the same side, and UTF-8 and the
   Western code pages never put a NUL in text. The decode must still give
   mostly printable text.
3. **Strict UTF-8.** A valid file reads exactly as it always did and says
   nothing.
4. **UTF-8, with only the bytes that are not UTF-8 read as Windows-1252** -
   the encoding an old Windows program or phone wrote such a file in. Only
   those bytes: reading the whole file as cp1252 instead would turn every
   correct umlaut around one stray byte into mojibake (``Grüße`` into
   ``GrÃ¼ÃŸe``) on every line. A file with no valid multi-byte UTF-8 in it is
   then exactly a cp1252 file, and is named so. The five bytes cp1252 leaves
   undefined (0x81, 0x8D, 0x8F, 0x90, 0x9D) are written ``\\x81`` and the like:
   latin-1 would make them C1 control characters, invisible in any viewer.

The cost of rule 4: a cp1252 file in which two adjacent bytes happen to form
valid UTF-8 (``ß`` followed by ``“`` is 0xDF 0x93) reads that pair as one
character. Such pairs are rare in Western text; mojibake on every line is not.

``DecodedText`` says which rule applied, how many bytes it could not read as
they stood and the first line holding one, so a caller can say so.
"""

from __future__ import annotations

import codecs
from dataclasses import dataclass
import re

#: Checked in this order: UTF-32-LE's mark begins with UTF-16-LE's.
_BOMS = (
    (codecs.BOM_UTF32_LE, "utf-32-le"),
    (codecs.BOM_UTF32_BE, "utf-32-be"),
    (codecs.BOM_UTF8, "utf-8"),
    (codecs.BOM_UTF16_LE, "utf-16-le"),
    (codecs.BOM_UTF16_BE, "utf-16-be"),
)

#: What ``surrogateescape`` makes of a byte that is not UTF-8: U+DC80..U+DCFF.
_ESCAPED_BYTE = re.compile("[\udc80-\udcff]")
#: A character that only valid multi-byte UTF-8 can have produced.
_DECODED_MULTIBYTE = re.compile("[^\x00-\x7f\udc80-\udcff]")

#: The encoding names rule 4 reports.
CP1252 = "cp1252"
CP1252_UNDEFINED_VISIBLE = "cp1252, undefined bytes as \\xNN"
UTF8_WITH_CP1252 = "utf-8 with cp1252 bytes"


@dataclass(frozen=True)
class DecodedText:
    """Text read from bytes, and how.

    ``encoding`` names the codec used. ``basis`` says why: ``""`` for plain
    UTF-8, the common case and the only one that needs no saying; ``"BOM"``
    when the file declared it; ``"NUL pattern"`` for UTF-16 recognised without
    a mark; ``"fallback"`` when some bytes were not UTF-8 (rule 4).
    ``replaced`` counts the bytes - for a declared encoding, the units - that
    could not be read as they stood: shown as cp1252 or ``\\xNN`` under the
    fallback, as U+FFFD under a mark. ``first_line`` is the 1-based line of
    the first of them, 0 when there is none.
    """

    text: str
    encoding: str = "utf-8"
    basis: str = ""
    replaced: int = 0
    first_line: int = 0

    @property
    def note(self) -> str:
        """A few words for a progress line; empty for plain UTF-8."""
        if not self.basis:
            return ""
        note = f"{self.encoding} ({self.basis})"
        if self.replaced and self.basis != "fallback":
            return f"{note}, with replacements"
        return note


def _line_of(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def _visible(byte: int) -> str:
    """One byte that is not UTF-8: the cp1252 character, or ``\\xNN`` where cp1252 has none."""
    try:
        return bytes([byte]).decode("cp1252")
    except UnicodeDecodeError:
        return f"\\x{byte:02x}"


def _utf16_without_bom(data: bytes) -> str | None:
    """``utf-16-le`` or ``utf-16-be`` when the NUL bytes say so, else None.

    A NUL on one side in at least a quarter of the pairs, almost none on the
    other. The decode itself is then still checked.
    """
    sample = data[:4096]
    sample = sample[: len(sample) - len(sample) % 2]
    pairs = len(sample) // 2
    if not pairs or len(data) % 2:
        return None
    even = sample[0::2].count(0)
    odd = sample[1::2].count(0)
    if odd >= max(1, pairs / 4) and even <= pairs / 20:
        return "utf-16-le"
    if even >= max(1, pairs / 4) and odd <= pairs / 20:
        return "utf-16-be"
    return None


def _mostly_printable(text: str) -> bool:
    sample = text[:2048]
    printable = sum(ch.isprintable() or ch in "\t\r\n\f" for ch in sample)
    return printable >= 0.9 * len(sample)


def _declared(payload: bytes, encoding: str) -> DecodedText:
    """Rule 1: the encoding a mark declares, honoured even where a unit is unreadable."""
    try:
        return DecodedText(payload.decode(encoding), encoding, "BOM")
    except UnicodeDecodeError:
        pass
    text = payload.decode(encoding, errors="replace")
    # U+FFFD the file itself holds survives "ignore"; the difference is ours.
    replaced = text.count("�") - payload.decode(encoding, errors="ignore").count("�")
    first = text.find("�")
    return DecodedText(
        text,
        encoding,
        "BOM",
        replaced=replaced,
        first_line=_line_of(text, first) if first >= 0 else 0,
    )


def _fallback(data: bytes) -> DecodedText:
    """Rule 4: UTF-8 where it is UTF-8, cp1252 (or ``\\xNN``) for each byte that is not."""
    escaped = data.decode("utf-8", errors="surrogateescape")
    bad = [ord(found.group()) - 0xDC00 for found in _ESCAPED_BYTE.finditer(escaped)]
    first = _ESCAPED_BYTE.search(escaped)
    text = _ESCAPED_BYTE.sub(
        lambda found: _visible(ord(found.group()) - 0xDC00), escaped
    )
    if _DECODED_MULTIBYTE.search(escaped):
        encoding = UTF8_WITH_CP1252
    elif any(_visible(byte).startswith("\\x") for byte in set(bad)):
        encoding = CP1252_UNDEFINED_VISIBLE
    else:
        encoding = CP1252
    return DecodedText(
        text,
        encoding,
        "fallback",
        replaced=len(bad),
        first_line=_line_of(escaped, first.start()) if first else 0,
    )


def decode_text(data: bytes) -> DecodedText:
    """Decode the bytes of a text file by the four rules above. Never raises."""
    for bom, encoding in _BOMS:
        if data.startswith(bom):
            return _declared(data[len(bom) :], encoding)

    if b"\x00" in data:
        encoding = _utf16_without_bom(data)
        if encoding is not None:
            try:
                text = data.decode(encoding)
            except UnicodeDecodeError:
                text = None
            if text is not None and _mostly_printable(text):
                return DecodedText(text, encoding, "NUL pattern")

    try:
        return DecodedText(data.decode("utf-8"))
    except UnicodeDecodeError:
        return _fallback(data)
