"""Underlines that a PDF draws as underscore characters over its text.

Some invoice programs underline a total by printing ``________`` at the place
of the amount. A reader sees an underlined amount. The text layer holds two
strings at one place, and pdfplumber, which MarkItDown uses for a page with
columns, sorts the characters of a line from left to right. So the total
``1.299,50`` arrives as ``1_._2_9_9_,_5_0_``. No search finds that amount, and
the gist and the quotes repeat it.

The position of each character tells the two cases apart: an underscore that
belongs to the text (``konto_nr``, ``Name: ______``) has a place of its own,
and an underline lies under other characters. The text alone does not tell.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
import re

_UNDERSCORE = "_"

#: An underscore next to another visible character. ``|`` is the cell border
#: MarkItDown writes. Without a match no underline is mixed into the text, and
#: the document is not opened a second time.
_MIXED_IN = re.compile(r"[^\s_|]_|_[^\s_|]")

#: The word settings of MarkItDown: with blanks for a page with columns, and
#: the defaults of ``extract_text`` for another page of the same document.
_WORD_SETTINGS = (
    {"keep_blank_chars": True, "x_tolerance": 3, "y_tolerance": 3},
    {},
)

#: The largest gap in points between two underscores of one line.
_LINE_GAP = 1.0


def _lines(underscores: list[dict]) -> Iterator[list[dict]]:
    """The underscores of one word, grouped into lines without a gap."""
    line: list[dict] = []
    for char in sorted(underscores, key=lambda c: c["x0"]):
        if line and char["x0"] - line[-1]["x1"] > _LINE_GAP:
            yield line
            line = []
        line.append(char)
    if line:
        yield line


def _lies_under(line: list[dict], glyphs: list[dict]) -> bool:
    """Whether the middle of a visible character is between the ends of the line."""
    left, right = line[0]["x0"], line[-1]["x1"]
    return any(left < (g["x0"] + g["x1"]) / 2 < right for g in glyphs)


def without_underline(word: dict) -> str:
    """The text of a pdfplumber word (``return_chars=True``) without its underline."""
    text, chars = word["text"], word["chars"]
    underscores = [c for c in chars if c["text"] == _UNDERSCORE]
    if not underscores:
        return text
    glyphs = [c for c in chars if c["text"] != _UNDERSCORE and c["text"].strip()]
    drawn = {
        id(char)
        for line in _lines(underscores)
        if _lies_under(line, glyphs)
        for char in line
    }
    # The n-th underscore of the text is the n-th underscore of the characters.
    # The other characters are not counted: pdfplumber writes a ligature as two.
    in_order = iter(underscores)
    return "".join(
        c for c in text if c != _UNDERSCORE or id(next(in_order)) not in drawn
    )


def _underlined_words(pdf_path: Path) -> dict[str, str]:
    """Each word with an underline mixed in, and its text without the underline."""
    import pdfplumber

    found: dict[str, str] = {}
    with pdfplumber.open(str(pdf_path)) as pdf:
        for page in pdf.pages:
            for settings in _WORD_SETTINGS:
                for word in page.extract_words(return_chars=True, **settings):
                    clean = without_underline(word)
                    if clean != word["text"]:
                        found[word["text"]] = clean
            page.close()
    return found


def remove_underlines(text: str, pdf_path: Path) -> str:
    """``text``, the text layer of ``pdf_path``, without the underlines mixed in.

    A text without such a mix comes back unchanged and costs one search.
    """
    if not _MIXED_IN.search(text):
        return text
    words = _underlined_words(pdf_path)
    if not words:
        return text
    # Longest first: a word with blanks also holds the shorter words in it.
    longest_first = sorted(words, key=len, reverse=True)
    pattern = "|".join(re.escape(word) for word in longest_first)
    return re.sub(rf"(?<!\S)(?:{pattern})(?!\S)", lambda m: words[m.group()], text)
