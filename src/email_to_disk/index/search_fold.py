"""The one folding the full-text tables need beyond what their tokenizer does.

FTS5's ``unicode61`` tokenizer already folds case and removes diacritics, so
"Muller" finds "Müller". It does not fold ``ß``: "Strasse" missed "Straße"
(feature 42, *What already exists*). `search_fold` maps ``ß`` to ``ss`` and
``ẞ`` to ``SS``, and nothing else, before a row is inserted into ``fts`` or
``passages_fts`` and on every query against them, so both sides agree. ``ue``
for ``ü`` is deliberately not folded: "neue" and "Feuer" would match words a
reader cannot predict.
"""

from __future__ import annotations

#: What ``meta.search_fold`` records: which folding the rows were inserted under.
SEARCH_FOLD = "ss"

_TABLE = str.maketrans({"ß": "ss", "ẞ": "SS"})


def search_fold(text: str) -> str:
    """``text`` with ``ß`` -> ``ss`` and ``ẞ`` -> ``SS``; every other character as it was."""
    return (text or "").translate(_TABLE)
