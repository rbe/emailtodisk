"""Text from a Word 97-2003 ``.doc`` ([MS-DOC]), with the stdlib only.

The streams come from ``cfb.CompoundFile``. Inside them the text is not stored
in reading order but through a **piece table**: a list of character ranges,
each either 8-bit ("compressed", Windows-1252) or UTF-16, possibly scattered
across the ``WordDocument`` stream by Word's fast save. Reading the pieces in
order is the whole of "get the text"; everything else here is about making that
text read the way the document does.

- **Fields show their result, not their instruction.** ``0x13`` opens a field,
  ``0x14`` separates the instruction from the result and ``0x15`` closes it, so
  a link reads ``die Hinweise`` rather than ``HYPERLINK "https://..." die
  Hinweise``. A link keeps its address as a Markdown link, as MarkItDown renders
  a ``.docx`` one.
- **A table row is only known from paragraph properties.** Every cell ends in
  ``0x07`` and so does every row, so ``Miete 0x07 0x07 offen`` is an empty cell,
  not a row break, and the text alone cannot tell them apart. The row end is the
  paragraph whose properties carry ``sprmPFTtp``, so those are read from the
  paragraph property pages. Tables come out as Markdown tables, first row as the
  header, the shape the OpenDocument reader gives.
- **Footnotes, endnotes and comments stay attached.** Their reference marks in
  the body become Markdown footnote marks (``[^1]``, ``[^e1]``, ``[^c1]``) and
  their text follows the body as the matching definitions. Headers and footers
  and text boxes follow too, under their own headings.

**Word 6.0 and 95 are read for their body text.** Their header has the same
pointer table from offset 0x58, so the piece table is found the same way, but
every piece is 8-bit in the document's own code page. Which one is only stated
per font; the font table's charsets are read, and a declared non-Western code
page is used only when the text does not read as Western under Windows-1252
(Word itself lists East Asian fonts in documents written entirely in English).
Their notes, headers and table rows are not read: their paragraph properties use
a different encoding, so a table comes out as one line of cells. An East Asian
Word 95 document stores some characters in two bytes and is refused by name.

**Protected files are refused by name**: the stream is encrypted, and nothing
here guesses a password.
"""

from __future__ import annotations

import bisect
import re
import struct
from dataclasses import dataclass

from email_to_disk.convert.cfb import CompoundFile
from email_to_disk.convert.textflow import TextFlow
from email_to_disk.convert.word97_paragraphs import (
    NOT_IN_TABLE,
    Paragraph,
    ParagraphPages,
)

_WORD_IDENTS = (0xA5EC, 0xA5DC, 0xA699)
_FIRST_WORD97_NFIB = 0xC0
_WORD6_NFIBS = range(0x65, 0x69)
_WORD6_FC_LCB = 0x58
_WORD6_FONTS = 15

#: Windows font charsets and their single-byte code pages. East Asian
#: charsets are double-byte and are left out: their text is not one byte per
#: character position, which everything here relies on.
_LATIN_CODEPAGES = {238: "cp1250", 162: "cp1254", 186: "cp1257", 163: "cp1258"}
_OTHER_CODEPAGES = {
    204: "cp1251",
    161: "cp1253",
    177: "cp1255",
    178: "cp1256",
    222: "cp874",
}

_F_COMPLEX = 0x0004
_F_ENCRYPTED = 0x0100
_F_WHICH_TABLE_STREAM = 0x0200
_F_EXTENDED_CHARACTERS = 0x1000  # in Word 6/95: an East Asian, double-byte document

# Positions in FibRgLw97 (32-bit counts) and FibRgFcLcb97 (fc/lcb pairs).
_LW_STORY_LENGTHS = {
    "text": 3,
    "footnotes": 4,
    "headers": 5,
    "comments": 7,
    "endnotes": 8,
    "text_boxes": 9,
    "header_text_boxes": 10,
}
_STORY_ORDER = (
    "text",
    "footnotes",
    "headers",
    "comments",
    "endnotes",
    "text_boxes",
    "header_text_boxes",
)
_FC_FOOTNOTE_REFS, _FC_FOOTNOTE_TEXTS = 2, 3
_FC_COMMENT_REFS, _FC_COMMENT_TEXTS = 4, 5
_FC_PARAGRAPH_PAGES = 13
_FC_CLX = 33
_FC_ENDNOTE_REFS, _FC_ENDNOTE_TEXTS = 46, 47

#: Compressed text is Windows-1252, except where that code page leaves a byte
#: undefined; those keep their Latin-1 value rather than failing the document.
_COMPRESSED = {}
for _byte in range(0x80, 0xA0):
    try:
        _COMPRESSED[_byte] = ord(bytes([_byte]).decode("cp1252"))
    except UnicodeDecodeError:
        pass

_FIELD_TOKENS = re.compile(r'"([^"]*)"|(\S+)')
_PLAIN = str.maketrans({"\x0b": "\n", "\x1e": "-", "\x1f": "", "\xa0": " "})
_CONTROL = re.compile(r"[\x00-\x08\x0e-\x1f]")


class WordFormatError(ValueError):
    """Not a Word document this module can read; the message says why."""


def read_word_document(compound: CompoundFile) -> str:
    """The document's text as Markdown. Raises ``WordFormatError`` when unreadable."""
    word = compound.stream("WordDocument")
    if word is None:
        raise WordFormatError(
            f"no WordDocument stream, so not a Word document"
            f" (it holds: {', '.join(compound.names()) or 'nothing'})"
        )
    if len(word) < 0x40:
        raise WordFormatError("the WordDocument stream is too short to hold a header")
    ident, nfib = struct.unpack_from("<HH", word, 0)
    flags = _u16(word, 0x0A)
    if ident not in _WORD_IDENTS:
        raise WordFormatError(
            "the WordDocument stream does not start with a Word header"
        )
    if flags & _F_ENCRYPTED:
        raise WordFormatError(
            "the document is password-protected (its text is encrypted)"
        )
    if nfib in _WORD6_NFIBS:
        return _read_word6(word, flags)
    if nfib < _FIRST_WORD97_NFIB:
        raise WordFormatError(f"an unknown Word version (nFib {nfib:#x})")
    return _Word97(compound, word, flags).markdown()


def _read_word6(word: bytes, flags: int) -> str:
    """Word 6.0/95: the body, from one run when saved normally or from its pieces."""
    if flags & _F_EXTENDED_CHARACTERS:
        # Some characters take two bytes, so a character position is no longer
        # a byte offset and every piece would be cut in the wrong place.
        raise WordFormatError(
            "a Word 6.0/95 document in an East Asian double-byte character set,"
            " which is not read"
        )
    length = _u32(word, 0x34)
    if flags & _F_COMPLEX:
        fc, lcb = struct.unpack_from("<II", word, _WORD6_FC_LCB + 8 * _FC_CLX)
        pieces = _read_pieces(word, fc, lcb, word6=True)
    else:
        pieces = [_Piece(0, length, _u32(word, 0x18), True)]
    text = _decode(word, pieces, _word6_codepage(word, pieces, length))[:length]
    return _surrogates_joined(_Story(text, 0, _no_properties).render().strip())


def _word6_codepage(word: bytes, pieces: list[_Piece], length: int) -> str:
    """The code page the body is in, from the font table and the text itself."""
    fc, lcb = struct.unpack_from("<II", word, _WORD6_FC_LCB + 8 * _WORD6_FONTS)
    fonts = word[fc : fc + lcb]
    charsets: list[int] = []
    pos = 2  # after the table's own length
    while pos < len(fonts):
        record = fonts[pos : pos + fonts[pos] + 1]
        if len(record) < 6:
            break
        charsets.append(record[4])
        pos += len(record)
    # Cyrillic or Greek read as Windows-1252 is words made only of accented
    # letters; in a Western language a word has one or two. Counted over the
    # words that have any, so a document of mostly plain ASCII with a few
    # Russian lines still reads as Russian.
    sample = _decode(word, pieces, "cp1252")[:length]
    accented = [w for w in re.findall(r"[^\W\d_]{3,}", sample) if max(w) >= "\xc0"]
    letters = sum(len(w) for w in accented)
    share = sum(ch >= "\xc0" for w in accented for ch in w) / letters if letters else 0
    table = _LATIN_CODEPAGES if share < 0.6 else _OTHER_CODEPAGES
    return next((table[c] for c in charsets if c in table), "cp1252")


@dataclass(frozen=True)
class _Piece:
    cp: int
    length: int
    offset: int
    compressed: bool

    def fc(self, cp: int) -> int:
        return self.offset + (cp - self.cp) * (1 if self.compressed else 2)


def _no_properties(cp: int) -> Paragraph | None:
    return None


class _Word97:
    def __init__(self, compound: CompoundFile, word: bytes, flags: int) -> None:
        self._word = word
        csw = _u16(word, 32)
        lw = 34 + csw * 2 + 2
        cslw = _u16(word, lw - 2) if lw <= len(word) else 0
        fc_lcb = lw + cslw * 4 + 2
        if cslw < 11 or fc_lcb > len(word):
            raise WordFormatError(
                "the document header is damaged (its counts do not fit)"
            )
        pairs = _u16(word, fc_lcb - 2)
        if pairs <= _FC_CLX or fc_lcb + pairs * 8 > len(word):
            raise WordFormatError(
                "the document header is damaged (no piece table entry)"
            )
        self._lengths = {
            story: _u32(word, lw + 4 * index)
            for story, index in _LW_STORY_LENGTHS.items()
        }
        self._fc_lcb, self._pairs = fc_lcb, pairs

        table_name = "1Table" if flags & _F_WHICH_TABLE_STREAM else "0Table"
        table = compound.stream(table_name)
        if table is None:
            raise WordFormatError(
                f"the {table_name} stream the header names is missing"
            )
        self._table = table
        self._pieces = _read_pieces(table, *self._located(_FC_CLX))
        self._piece_cps = [p.cp for p in self._pieces]
        self._text = _decode(word, self._pieces)
        self._paragraphs = ParagraphPages(
            word, table, *self._located(_FC_PARAGRAPH_PAGES)
        )

    def markdown(self) -> str:
        starts, cp = {}, 0
        for story in _STORY_ORDER:
            starts[story] = cp
            cp += self._lengths[story]

        # A footnote or endnote reference carries 2 bytes beside its position,
        # a comment reference 30 (its author's initials and index).
        notes = {
            "footnotes": self._notes(
                "footnotes", _FC_FOOTNOTE_REFS, _FC_FOOTNOTE_TEXTS, 2, "", starts
            ),
            "endnotes": self._notes(
                "endnotes", _FC_ENDNOTE_REFS, _FC_ENDNOTE_TEXTS, 2, "e", starts
            ),
            "comments": self._notes(
                "comments", _FC_COMMENT_REFS, _FC_COMMENT_TEXTS, 30, "c", starts
            ),
        }
        marks = {cp: label for found in notes.values() for cp, label, _ in found}
        blocks = [self._story_text("text", starts, marks)]
        for story, heading in (
            ("footnotes", "Footnotes"),
            ("endnotes", "Endnotes"),
            ("comments", "Comments"),
        ):
            found = notes[story]
            if found:
                blocks.append(
                    f"## {heading}\n\n"
                    + "\n".join(
                        f"[^{label}]: {text}" for _, label, text in found if text
                    )
                )
            else:
                text = self._story_text(story, starts)
                if text:
                    blocks.append(f"## {heading}\n\n{text}")
        headers = _unique_blocks(self._story_text("headers", starts))
        if headers:
            blocks.append("## Headers and footers\n\n" + headers)
        boxes = "\n\n".join(
            t
            for t in (
                self._story_text("text_boxes", starts),
                self._story_text("header_text_boxes", starts),
            )
            if t
        )
        if boxes:
            blocks.append("## Text boxes\n\n" + boxes)
        return _surrogates_joined("\n\n".join(b for b in blocks if b.strip()).strip())

    # ── stories ──────────────────────────────────────────────────────────

    def _story_text(
        self, story: str, starts: dict[str, int], marks: dict[int, str] | None = None
    ) -> str:
        start = starts[story]
        text = self._text[start : start + self._lengths[story]]
        return _Story(text, start, self._paragraph_at, marks).render().strip()

    def _notes(
        self,
        story: str,
        refs_index: int,
        texts_index: int,
        ref_size: int,
        prefix: str,
        starts: dict[str, int],
    ) -> list[tuple[int, str, str]]:
        """``(reference cp, label, text)`` per note, or [] when the tables are unusable."""
        length = self._lengths[story]
        if not length:
            return []
        refs = self._cps(refs_index, ref_size)
        texts = self._cps(texts_index, 0)
        if not refs or len(texts) < len(refs) + 1:
            return []
        start = starts[story]
        found = []
        for number, ref in enumerate(refs, start=1):
            begin, end = texts[number - 1], texts[number]
            if not 0 <= begin <= end <= length:
                return []
            text = self._text[start + begin : start + end]
            rendered = _Story(text, start + begin, self._paragraph_at).render()
            found.append((ref, f"{prefix}{number}", " ".join(rendered.split())))
        return found

    def _cps(self, index: int, data_size: int) -> list[int]:
        """The character positions of a PLC; with ``data_size``, one per entry."""
        if index >= self._pairs:
            return []
        fc, lcb = self._located(index)
        plc = self._table[fc : fc + lcb]
        if lcb < 4 or len(plc) != lcb:
            return []
        if data_size:
            if (lcb - 4) % (4 + data_size):
                return []
            count = (lcb - 4) // (4 + data_size)
        else:
            count = lcb // 4
        return list(struct.unpack_from(f"<{count}I", plc, 0))

    def _located(self, index: int) -> tuple[int, int]:
        """``(fc, lcb)``: where in the table stream a structure is, and its size."""
        return struct.unpack_from("<II", self._word, self._fc_lcb + 8 * index)

    def _paragraph_at(self, cp: int) -> Paragraph | None:
        """The paragraph a character ends, found by where its byte sits in the stream."""
        if not self._paragraphs:
            return None
        i = bisect.bisect_right(self._piece_cps, cp) - 1
        if i < 0 or cp >= self._pieces[i].cp + self._pieces[i].length:
            return NOT_IN_TABLE
        return self._paragraphs.at(self._pieces[i].fc(cp))


def _read_pieces(
    table: bytes, fc: int, lcb: int, *, word6: bool = False
) -> list[_Piece]:
    """The piece table. In Word 6/95 every piece is 8-bit at a plain offset."""
    clx = table[fc : fc + lcb]
    if not lcb or len(clx) != lcb:
        raise WordFormatError("the piece table lies outside the table stream")
    pos = 0
    while pos < len(clx) and clx[pos] == 0x01:  # Prc: formatting the pieces refer to
        if pos + 3 > len(clx):
            raise WordFormatError("the piece table is truncated")
        pos += 3 + max(0, struct.unpack_from("<h", clx, pos + 1)[0])
    if pos + 5 > len(clx) or clx[pos] != 0x02:
        raise WordFormatError("no piece table where the header says one is")
    size = _u32(clx, pos + 1)
    plc = clx[pos + 5 : pos + 5 + size]
    if len(plc) != size or size < 16 or (size - 4) % 12:
        raise WordFormatError("the piece table is truncated")
    count = (size - 4) // 12
    cps = struct.unpack_from(f"<{count + 1}I", plc, 0)
    pieces = []
    for i in range(count):
        raw = _u32(plc, 4 * (count + 1) + 8 * i + 2)
        compressed = word6 or bool(raw & 0x40000000)
        if word6:
            offset = raw
        else:
            offset = (raw & 0x3FFFFFFF) // 2 if compressed else raw & 0x3FFFFFFF
        if cps[i + 1] < cps[i] or (
            pieces and cps[i] != pieces[-1].cp + pieces[-1].length
        ):
            raise WordFormatError("the piece table is out of order")
        pieces.append(_Piece(cps[i], cps[i + 1] - cps[i], offset, compressed))
    if pieces[0].cp != 0:
        raise WordFormatError("the piece table does not start at the first character")
    return pieces


def _decode(word: bytes, pieces: list[_Piece], codepage: str | None = None) -> str:
    """The text, one Python character per character position.

    UTF-16 is decoded with ``surrogatepass`` so a character outside the Basic
    Multilingual Plane still counts as the two positions Word counts it as;
    ``_surrogates_joined`` makes it one character again once positions no
    longer matter. ``codepage`` is for Word 6/95, whose 8-bit text is not the
    fixed mapping Word 97 compresses with.
    """
    parts = []
    for piece in pieces:
        width = 1 if piece.compressed else 2
        raw = word[piece.offset : piece.offset + piece.length * width]
        if len(raw) != piece.length * width:
            raise WordFormatError(
                "the text lies past the end of the WordDocument stream"
            )
        if piece.compressed and codepage:
            parts.append(raw.decode(codepage, errors="replace"))
        elif piece.compressed:
            parts.append(raw.decode("latin-1").translate(_COMPRESSED))
        else:
            parts.append(raw.decode("utf-16-le", errors="surrogatepass"))
    return "".join(parts)


def _surrogates_joined(text: str) -> str:
    return text.encode("utf-16-le", errors="surrogatepass").decode(
        "utf-16-le", errors="replace"
    )


class _Story:
    """One story's characters rendered as Markdown blocks."""

    def __init__(
        self,
        text: str,
        first_cp: int,
        paragraph_at,
        marks: dict[int, str] | None = None,
    ) -> None:
        self._text, self._first_cp = text, first_cp
        self._paragraph_at, self._marks = paragraph_at, marks or {}
        self._flow = TextFlow()
        self._line: list[str] = []
        self._loose_cells: list[str] = []
        # One frame per open field: [shows result yet, instruction chars, result start].
        self._fields: list[list] = []
        self._hidden = 0

    def render(self) -> str:
        for i, ch in enumerate(self._text):
            cp = self._first_cp + i
            if ch == "\x13":
                self._fields.append([False, [], None])
                self._hidden += 1
            elif ch == "\x14":
                self._separate_field()
            elif ch == "\x15":
                self._close_field()
            elif ch in "\r\x07\x0c":
                self._end_paragraph(ch, cp)
            elif self._hidden:
                if not self._fields[-1][0]:
                    self._fields[-1][1].append(ch)
            elif cp in self._marks and ch in "\x02\x05":
                self._line.append(f"[^{self._marks[cp]}]")
            else:
                self._line.append(ch)
        self._end_paragraph("\r", None)
        return self._flow.markdown()

    def _separate_field(self) -> None:
        if not self._fields or self._fields[-1][0]:
            return
        frame = self._fields[-1]
        frame[0] = True
        self._hidden -= 1
        frame[1] = _link_address(_CONTROL.sub("", "".join(frame[1])))
        frame[2] = len(self._line)

    def _close_field(self) -> None:
        if not self._fields:
            return
        shows, address, start = self._fields.pop()
        if not shows:
            self._hidden -= 1
            return
        if address and start is not None and start <= len(self._line):
            label = "".join(self._line[start:]).strip()
            if label:
                self._line[start:] = [f"[{label}]({address})"]

    def _end_paragraph(self, mark: str, cp: int | None) -> None:
        text = _CONTROL.sub("", "".join(self._line).translate(_PLAIN)).strip()
        self._line = []
        for (
            frame
        ) in self._fields:  # a field result never carries a link across a paragraph
            frame[2] = None
        # The end of the story has no mark of its own and takes the plain path.
        paragraph = self._paragraph_at(cp) if cp is not None else None
        if paragraph is None:
            # No paragraph properties to read (Word 6/95): cells still separate,
            # but a row end cannot be told from an empty cell, so a table
            # becomes one line of cells rather than rows that might be wrong.
            if mark == "\x07":
                self._loose_cells.append(text.replace("|", "\\|"))
                return
            if self._loose_cells:
                self._flow.paragraph(" | ".join(self._loose_cells).strip())
                self._loose_cells = []
            self._flow.paragraph(text)
        elif paragraph.depth == 0:
            self._flow.paragraph(text)
        elif paragraph.depth > 1 or paragraph.inner_cell or paragraph.inner_row_end:
            # A table inside a cell is flattened into that cell.
            self._flow.paragraph(
                text + (" /" if paragraph.inner_cell and text else ""), in_table=True
            )
        elif paragraph.row_end:
            self._flow.end_row()
        elif mark == "\x07":
            self._flow.end_cell(text)
        else:
            self._flow.paragraph(text, in_table=True)


def _link_address(instruction: str) -> str:
    """The address of a ``HYPERLINK`` field, or "" for any other field.

    ``\\l`` makes the link point at a bookmark inside the document, whose name
    is not an address; ``\\o`` and ``\\t`` take an argument that is not one
    either.
    """
    tokens = [quoted or bare for quoted, bare in _FIELD_TOKENS.findall(instruction)]
    if not tokens or tokens[0].upper() != "HYPERLINK":
        return ""
    rest = iter(tokens[1:])
    for token in rest:
        switch = token.lower()
        if switch == "\\l":
            return ""
        if switch in ("\\o", "\\t"):
            next(rest, None)
        elif not switch.startswith("\\"):
            return token
    return ""


def _unique_blocks(text: str) -> str:
    seen, kept = set(), []
    for block in text.split("\n\n"):
        if block and block not in seen:
            seen.add(block)
            kept.append(block)
    return "\n\n".join(kept)


def _u16(data: bytes, offset: int) -> int:
    return struct.unpack_from("<H", data, offset)[0]


def _u32(data: bytes, offset: int) -> int:
    return struct.unpack_from("<I", data, offset)[0]
