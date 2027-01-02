"""Which paragraphs of a Word 97-2003 document sit in a table, read from their properties.

In a ``.doc`` every table cell ends in ``0x07`` and so does every table row, so
the text cannot tell an empty cell from the end of a row (see ``word97``). The
paragraph properties can: the paragraph that ends a row carries ``sprmPFTtp``.
They are stored in 512-byte pages (FKPs) of the ``WordDocument`` stream, listed
by a table in the table stream, each page holding runs of stream offsets and
the property modifiers (sprms) that apply to them.

Only the table facts are read: in a table, at what depth, row end, and the
inner-cell and inner-row marks of a table nested in a cell. Everything else in a
sprm list is skipped by its declared size, which is why the two variable-size
sprms whose size is not their first byte are spelled out.
"""

from __future__ import annotations

import bisect
import struct
from dataclasses import dataclass

_PAGE_SIZE = 512

_SPRM_IN_TABLE = 0x2416
_SPRM_ROW_END = 0x2417
_SPRM_INNER_CELL = 0x244B
_SPRM_INNER_ROW_END = 0x244C
_SPRM_TABLE_DEPTH = 0x6649
_SPRM_TABLE_DEFINITION = 0xD608
_SPRM_CHANGE_TABS = 0xC615


@dataclass(frozen=True)
class Paragraph:
    """The table facts of one paragraph. Depth 0 is outside any table."""

    depth: int = 0
    row_end: bool = False
    inner_cell: bool = False
    inner_row_end: bool = False


NOT_IN_TABLE = Paragraph()


class ParagraphPages:
    """Paragraph property runs, searchable by offset in the ``WordDocument`` stream."""

    def __init__(self, word: bytes, table: bytes, fc: int, lcb: int) -> None:
        self._starts: list[int] = []
        self._runs: list[tuple[int, int, Paragraph]] = []
        plc = table[fc : fc + lcb]
        if lcb < 12 or len(plc) != lcb or (lcb - 4) % 8:
            return
        count = (lcb - 4) // 8
        for pn in struct.unpack_from(f"<{count}I", plc, 4 * (count + 1)):
            number = pn & 0x3FFFFF
            page = word[number * _PAGE_SIZE : (number + 1) * _PAGE_SIZE]
            if len(page) == _PAGE_SIZE:
                self._runs.extend(_page_runs(page))
        self._runs.sort(key=lambda run: run[0])
        self._starts = [run[0] for run in self._runs]

    def __bool__(self) -> bool:
        return bool(self._runs)

    def at(self, fc: int) -> Paragraph:
        """The paragraph whose bytes include stream offset ``fc``."""
        i = bisect.bisect_right(self._starts, fc) - 1
        if i < 0:
            return NOT_IN_TABLE
        _, end, paragraph = self._runs[i]
        return paragraph if fc < end else NOT_IN_TABLE


def _page_runs(page: bytes) -> list[tuple[int, int, Paragraph]]:
    count = page[_PAGE_SIZE - 1]
    if 4 * (count + 1) + 13 * count > _PAGE_SIZE - 1:
        return []
    bounds = struct.unpack_from(f"<{count + 1}I", page, 0)
    runs = []
    for j in range(count):
        offset = page[4 * (count + 1) + 13 * j] * 2
        paragraph = _properties(page, offset) if offset else NOT_IN_TABLE
        runs.append((bounds[j], bounds[j + 1], paragraph))
    return runs


def _properties(page: bytes, offset: int) -> Paragraph:
    if offset >= _PAGE_SIZE - 1:
        return NOT_IN_TABLE
    size = page[offset]
    if size == 0:
        start, length = offset + 2, 2 * page[offset + 1]
    else:
        start, length = offset + 1, 2 * size - 1
    grpprl = page[
        start + 2 : min(start + length, _PAGE_SIZE - 1)
    ]  # after the style index
    depth, flags = 0, {}
    pos = 0
    while pos + 2 <= len(grpprl):
        sprm = struct.unpack_from("<H", grpprl, pos)[0]
        pos += 2
        operand = _operand_size(sprm, grpprl, pos)
        if operand is None or pos + operand > len(grpprl):
            break
        if sprm == _SPRM_TABLE_DEPTH:
            depth = struct.unpack_from("<i", grpprl, pos)[0]
        elif sprm in (
            _SPRM_IN_TABLE,
            _SPRM_ROW_END,
            _SPRM_INNER_CELL,
            _SPRM_INNER_ROW_END,
        ):
            flags[sprm] = grpprl[pos] == 1
        pos += operand
    # Word 2000 and later state the nesting depth; Word 97 only says "in a table".
    if depth < 1:
        depth = 1 if flags.get(_SPRM_IN_TABLE) or flags.get(_SPRM_ROW_END) else 0
    return Paragraph(
        depth=depth,
        row_end=flags.get(_SPRM_ROW_END, False),
        inner_cell=flags.get(_SPRM_INNER_CELL, False),
        inner_row_end=flags.get(_SPRM_INNER_ROW_END, False),
    )


def _operand_size(sprm: int, grpprl: bytes, pos: int) -> int | None:
    """Bytes of the sprm's operand, from the size class in its top three bits."""
    kind = sprm >> 13
    if kind in (0, 1):
        return 1
    if kind in (2, 4, 5):
        return 2
    if kind == 3:
        return 4
    if kind == 7:
        return 3
    if pos >= len(grpprl):
        return None
    if sprm == _SPRM_TABLE_DEFINITION:  # a 2-byte size, counting one byte too many
        return (
            struct.unpack_from("<H", grpprl, pos)[0] + 1
            if pos + 2 <= len(grpprl)
            else None
        )
    if (
        sprm == _SPRM_CHANGE_TABS and grpprl[pos] == 255
    ):  # size spelled out by its tab counts
        deleted_at = pos + 1
        if deleted_at >= len(grpprl):
            return None
        added_at = deleted_at + 1 + 4 * grpprl[deleted_at]
        if added_at >= len(grpprl):
            return None
        return 1 + (1 + 4 * grpprl[deleted_at]) + (1 + 3 * grpprl[added_at])
    return grpprl[pos] + 1
