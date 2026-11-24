"""The one folding the full-text tables need beyond what their tokenizer does.

FTS5's ``unicode61`` tokenizer already folds case and removes diacritics, so
"Muller" finds "Müller". It does not fold ``ß``: "Strasse" missed "Straße"
(feature 42, *What already exists*). `search_fold` maps ``ß`` to ``ss`` and
``ẞ`` to ``SS``, and nothing else, before a row is inserted into ``fts`` or
``passages_fts`` and on every query against them, so both sides agree. ``ue``
for ``ü`` is deliberately not folded: "neue" and "Feuer" would match words a
reader cannot predict.

Where no tokenizer reads the text (the LIKE fallback, a snippet's highlight),
`match_fold` does the tokenizer's share as well: case and diacritics.
"""

from __future__ import annotations

import unicodedata
from functools import lru_cache

#: What ``meta.search_fold`` records: which folding the rows were inserted under.
SEARCH_FOLD = "ss"

_TABLE = str.maketrans({"ß": "ss", "ẞ": "SS"})


def search_fold(text: str) -> str:
    """``text`` with ``ß`` -> ``ss`` and ``ẞ`` -> ``SS``; every other character as it was."""
    return (text or "").translate(_TABLE)


@lru_cache(maxsize=4096)
def _fold_char(char: str) -> str:
    decomposed = unicodedata.normalize("NFKD", char)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def match_fold(text: str) -> str:
    """What the tokenizer compares, without it: casefolded, diacritics removed, ``ß`` as ``ss``.

    The LIKE fallback (no FTS5) and a snippet's highlight read text through
    this. It approximates ``unicode61`` plus `search_fold`, not equals it: it
    decomposes with NFKD, so it also folds compatibility forms (the ligature
    "ﬁ", full-width digits, superscripts) that ``unicode61`` keeps, and it
    strips every combining mark where ``unicode61`` keeps a letter that carries
    two diacritics. The fallback may therefore match a little more than FTS5.
    """
    return "".join(_fold_char(c) for c in text or "")


def search_fold_display(text: str) -> tuple[str, list[int]]:
    """`match_fold` of ``text``, and for each folded character the index of the one it came from."""
    folded: list[str] = []
    origin: list[int] = []
    for position, char in enumerate(text or ""):
        piece = _fold_char(char)
        folded.append(piece)
        origin.extend([position] * len(piece))
    return "".join(folded), origin
