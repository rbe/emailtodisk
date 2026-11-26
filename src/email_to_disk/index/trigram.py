"""The second full-text table: a word inside a longer word (feature 42, decision 2a).

``passages_fts`` (unicode61) finds a word and its prefixes. ``passages_trigram``
holds the same passage text under FTS5's ``trigram`` tokenizer, which finds any
run of three or more characters inside it: "Zahlung" in "Mietzahlung". It is
contentless, keyed by ``passages.id`` like its sibling, and only ever read with
MATCH (a ``LIKE`` or ``GLOB`` on a trigram table is a different, slower thing).

Folding. Where this SQLite accepts ``remove_diacritics 1`` for the tokenizer
(3.45.0 and later) it removes diacritics and case itself, and ``search_fold``
adds the ß/ss share, as for the word table. Where it does not, both the
indexed text and the query go through `match_fold` (case, diacritics, ß) in
Python. Which one built the table is read back from its own definition
(`mode`), so a reader never guesses.
"""

from __future__ import annotations

import sqlite3
import unicodedata
from dataclasses import replace

from email_to_disk.index.search_fold import match_fold, search_fold
from email_to_disk.index.stop_words import is_stop_word
from email_to_disk.index.text_query import Term, TextQuery

TABLE = "passages_trigram"

#: `mode`: the tokenizer folds diacritics itself, or Python does before it.
TOKENIZER = "tokenizer"
PYTHON = "python"

#: The shortest word that has a trigram.
MINIMUM = 3


def _accepts(conn: sqlite3.Connection, tokenize: str) -> bool:
    try:
        conn.execute(
            f"CREATE VIRTUAL TABLE temp.trigram_probe USING fts5(x, tokenize='{tokenize}')"
        )
    except sqlite3.OperationalError:
        return False
    conn.execute("DROP TABLE temp.trigram_probe")
    return True


def has_trigram(conn: sqlite3.Connection) -> bool:
    """Whether this SQLite has the trigram tokenizer, asked rather than assumed."""
    return _accepts(conn, "trigram")


def accepts_remove_diacritics(conn: sqlite3.Connection) -> bool:
    """Whether the tokenizer takes ``remove_diacritics 1`` (SQLite 3.45.0 and later)."""
    return _accepts(conn, "trigram remove_diacritics 1")


def create_table(conn: sqlite3.Connection) -> bool:
    """Create the table where the tokenizer exists. Returns whether it was created."""
    if not has_trigram(conn):
        return False
    options = (
        "trigram remove_diacritics 1" if accepts_remove_diacritics(conn) else "trigram"
    )
    conn.execute(
        f"CREATE VIRTUAL TABLE {TABLE} USING fts5(text, content='', tokenize='{options}')"
    )
    return True


def mode(conn: sqlite3.Connection) -> str | None:
    """How this index's trigram table folds; None when it has none."""
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE name = ?", (TABLE,)
    ).fetchone()
    if row is None:
        return None
    return TOKENIZER if "remove_diacritics" in (row[0] or "") else PYTHON


def folded(text: str, how: str) -> str:
    """``text`` as the table under ``how`` holds it (and as its query must read)."""
    return search_fold(text) if how == TOKENIZER else match_fold(text)


def insert(conn: sqlite3.Connection, passage_id: int, text: str, how: str) -> None:
    conn.execute(
        f"INSERT INTO {TABLE} (rowid, text) VALUES (?, ?)",
        (passage_id, folded(text, how)),
    )


def folded_length(word: str) -> int:
    """How many characters ``word`` has once the table has folded it, by either folding.

    The shorter of `match_fold` (the Python path) and `search_fold` with marks
    removed (what the tokenizer is left with): a letter and a mark that has no
    precomposed form ("qb" + U+0301) is two, not three.
    """
    stripped = "".join(
        c
        for c in unicodedata.normalize("NFD", search_fold(word))
        if not unicodedata.combining(c)
    )
    return min(len(match_fold(word)), len(stripped))


def _long_bare_word(term: Term) -> bool:
    return term.prefix and folded_length(term.text) >= MINIMUM


def eligible(term: Term) -> bool:
    """Whether ``term`` goes to the table: a bare word with three characters or more *after folding*, not a stop word.

    FTS5's trigram tokenizer matches every row for a string under three
    characters, so such a word must never reach MATCH. A function word
    (`stop_words`) is noise inside longer words and is treated as a short word
    is: it still has to hold as a word, by the word table.
    """
    return _long_bare_word(term) and not is_stop_word(term.text)


def stopped(query: TextQuery) -> list[str]:
    """The function words of ``query`` that got no second pass: each once (folded), as first typed, in query order."""
    seen: dict[str, str] = {}
    for term in query.terms:
        if _long_bare_word(term) and is_stop_word(term.text):
            seen.setdefault(match_fold(term.text), term.text)
    return list(seen.values())


def asks(query: TextQuery) -> bool:
    """Whether ``query`` holds a bare word long enough for a second pass, a function word or not."""
    return any(_long_bare_word(term) for term in query.terms)


def words(query: TextQuery) -> list[str]:
    """The bare words of ``query`` that have a second pass: three folded characters or more, no phrase."""
    return [term.text for term in query.terms if eligible(term)]


def match_expression(query: TextQuery, how: str) -> str:
    """Every eligible word as a quoted string, implicitly ANDed (so ``OR``, ``-`` or ``:`` are never operators)."""
    return " ".join(
        '"' + folded(word, how).replace('"', '""') + '"' for word in words(query)
    )


def others(query: TextQuery) -> TextQuery:
    """The terms with no second pass (short words, phrases): they still have to hold, by the word table.

    A bare word too short once folded holds as a whole word, as any short word does.
    """
    return TextQuery(
        tuple(replace(term, prefix=False) for term in query.terms if not eligible(term))
    )
