"""Paragraphs and table cells, assembled into Markdown blocks.

For the readers that meet a document as one stream of characters with marks in
it - a Word ``.doc`` (``word97``) and RTF (``rtf``) - rather than as a tree the
way OpenDocument does. Both learn "this paragraph ended", "this cell ended",
"this row ended" one mark at a time, and both should come out the way the
OpenDocument reader's tables do: blocks separated by a blank line, the first
table row as the header, pipes in a cell escaped.

**A one-column table becomes paragraphs.** Word users lay a letter or a form out
in a single-cell table to get a frame; as a Markdown table that page would be
one cell on one line, so a table only stays a table when it has columns.
"""

from __future__ import annotations


class TextFlow:
    def __init__(self) -> None:
        self._blocks: list[str] = []
        self._cell: list[str] = []  # the open cell's paragraphs
        self._row: list[list[str]] = []
        self._rows: list[list[list[str]]] = []

    def paragraph(self, text: str, *, in_table: bool = False) -> None:
        """One finished paragraph, either in the open table cell or on its own."""
        if in_table:
            self._cell.append(text)
            return
        self._flush_table()
        if text:
            self._blocks.append(text)

    def end_cell(self, text: str) -> None:
        """The cell's last paragraph, and the end of the cell."""
        self._cell.append(text)
        self._row.append([part for part in self._cell if part])
        self._cell = []

    def end_row(self) -> None:
        if self._cell:
            self.end_cell("")
        self._rows.append(self._row)
        self._row = []

    def markdown(self) -> str:
        self._flush_table()
        return "\n\n".join(self._blocks)

    def _flush_table(self) -> None:
        if self._row or self._cell:
            self.end_row()
        rows = [row for row in self._rows if row]
        self._rows = []
        if not rows:
            return
        width = max(len(row) for row in rows)
        if width == 1:
            for row in rows:
                self._blocks.extend(paragraph for paragraph in row[0] if paragraph)
            return
        cells = [
            [" ".join(" ".join(cell).split()).replace("|", "\\|") for cell in row]
            + [""] * (width - len(row))
            for row in rows
        ]
        lines = ["| " + " | ".join(cells[0]) + " |", "|" + "---|" * width]
        lines += ["| " + " | ".join(row) + " |" for row in cells[1:]]
        self._blocks.append("\n".join(lines))
