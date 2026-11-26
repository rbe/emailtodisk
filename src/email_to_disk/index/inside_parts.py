"""Sorting the second pass's passages into compound parts and coincidences (feature 43, module 1).

The trigram pass lists every passage that holds a typed word inside a longer
one. With a word list (`word_list`), `compound.is_part` can confirm some of
those longer words as compounds of the typed word. This module turns that into
SQL without touching the index (``INDEX_VERSION`` stays as it is):

1. The archive's vocabulary is read from the word table through a temporary
   ``fts5vocab`` table, asked for rather than assumed (`vocabulary`).
2. For each typed word that has a second pass, the vocabulary words that hold it
   inside are classified in Python; the confirmed ones, with the typed word as a
   prefix, become one word-table MATCH expression per typed word. A passage is a
   *part* when, for every such typed word, it holds a word that is a prefix of
   it (the first pass's own rule) or one of the confirmed words.
3. *Letters only* is every other passage the second pass found, so the two lists
   always add up to the second pass's total, by construction.

The words that make up the letters-only list are counted and named from the
vocabulary: never dropped silently, never mixed into the part list.
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass, field

from email_to_disk.index import compound, trigram
from email_to_disk.index.search_fold import match_fold
from email_to_disk.index.text_query import TextQuery

_VOCAB = "temp.inside_vocab"

#: How many confirmed words one MATCH expression holds: FTS5 limits an expression's size.
CHUNK = 200

#: How many letters-only words are named in the answer; how many are counted at most.
NAMED = 10
CONSIDERED = 1000

_TOKEN = re.compile(r"[^\W_]+")


@dataclass(frozen=True)
class Split:
    """What the word list made of one query: a clause for the parts, and the words left over."""

    #: A clause over ``passages p``: for each typed word, a prefix hit or a confirmed compound.
    part: tuple[str, list]
    #: The vocabulary words that hold a typed word inside and were not confirmed, by passages holding each.
    coincidences: dict[str, int] = field(default_factory=dict)


class VocabularyError(Exception):
    """The archive's vocabulary could not be read; the message is SQLite's own."""


def vocabulary(
    conn: sqlite3.Connection, needles: list[str]
) -> dict[str, dict[str, int]]:
    """For each needle, the words of the word table that hold it, with their passage counts.

    FTS5 offers the word list as a virtual table of its own (``fts5vocab``). It
    is created in the temporary schema and dropped again. A SQLite that cannot
    raises `VocabularyError` carrying the reason it gave, and the caller says so.
    """
    try:
        conn.execute(
            f"CREATE VIRTUAL TABLE {_VOCAB} USING fts5vocab(main, passages_fts, 'row')"
        )
    except sqlite3.Error as error:
        raise VocabularyError(str(error)) from error
    try:
        return {
            needle: {
                str(row[0]): int(row[1])
                for row in conn.execute(
                    f"SELECT term, doc FROM {_VOCAB} WHERE instr(term, ?) > 0",
                    (needle,),
                )
            }
            for needle in needles
        }
    except sqlite3.Error as error:
        raise VocabularyError(str(error)) from error
    finally:
        conn.execute(f"DROP TABLE IF EXISTS {_VOCAB}")


def _atom(word: str) -> str:
    return '"' + word.replace('"', '""') + '"'


def split(conn: sqlite3.Connection, query: TextQuery, lexicon: frozenset[str]) -> Split:
    """The part clause and the coincidence words for ``query``'s second pass; `VocabularyError` if unreadable."""
    terms = [term for term in query.terms if trigram.eligible(term)]
    needles = [match_fold(term.text) for term in terms]
    found = vocabulary(conn, needles)
    clauses: list[str] = []
    params: list = []
    coincidences: dict[str, int] = {}
    for term, needle in zip(terms, needles):
        inside = {
            word: docs
            for word, docs in found[needle].items()
            if not word.startswith(needle)
        }
        confirmed = sorted(
            word
            for word in inside
            if word.isalpha() and compound.is_part(word, needle, lexicon)
        )
        confirmed_set = set(confirmed)
        for word, docs in inside.items():
            if word not in confirmed_set:
                coincidences[word] = coincidences.get(word, 0) + docs
        # The typed word as a prefix is the first pass's own rule: a passage that holds it so is justified.
        atoms = [term.fts(), *(_atom(word) for word in confirmed)]
        chunks = [atoms[i : i + CHUNK] for i in range(0, len(atoms), CHUNK)]
        parts = []
        for chunk in chunks:
            parts.append(
                "p.id IN (SELECT rowid FROM passages_fts WHERE passages_fts MATCH ?)"
            )
            params.append(" OR ".join(chunk))
        clauses.append("(" + " OR ".join(parts) + ")")
    return Split(part=(" AND ".join(clauses), params), coincidences=coincidences)


def _spelling(conn: sqlite3.Connection, word: str, passage_id: int) -> str:
    """``word`` as the passage wrote it: folded words lose their capitals and umlauts."""
    row = conn.execute(
        "SELECT text FROM passages WHERE id = ?", (passage_id,)
    ).fetchone()
    for token in _TOKEN.findall(row[0] or "") if row else ():
        if match_fold(token) == word:
            return token
    return word


def name_coincidences(
    conn: sqlite3.Connection,
    found: Split,
    unit_ids: list[int],
    where: str,
    params: list,
) -> tuple[list[tuple[str, int]], int, bool]:
    """The words that account for the letters-only passages, most passages first; how many more; whether that is a floor.

    ``where`` is the clause over ``passages p`` that keeps those passages. Each
    word is counted over exactly them. At most `CONSIDERED` words are counted:
    a query with more distinct words than that names the commonest, and the
    third value is True: the count of further words is then "at least".
    """
    if not unit_ids or not found.coincidences:
        return [], 0, False
    wanted = {
        int(row[0])
        for row in conn.execute(
            f"SELECT p.id FROM passages p WHERE p.unit_id IN (SELECT value FROM json_each(?)) AND {where}",
            [json.dumps(unit_ids), *params],
        )
    }
    counted: list[tuple[str, int, int]] = []
    ranked = sorted(found.coincidences.items(), key=lambda item: (-item[1], item[0]))[
        :CONSIDERED
    ]
    for word, _ in ranked:
        holding = {
            int(row[0])
            for row in conn.execute(
                "SELECT rowid FROM passages_fts WHERE passages_fts MATCH ?",
                (_atom(word),),
            )
        } & wanted
        if holding:
            counted.append((word, len(holding), min(holding)))
    counted.sort(key=lambda item: (-item[1], item[0]))
    named = [
        (_spelling(conn, word, first), count) for word, count, first in counted[:NAMED]
    ]
    return named, max(0, len(counted) - NAMED), len(found.coincidences) > CONSIDERED


#: How many words one unit's line names.
UNIT_NAMED = 5


def unit_words(
    conn: sqlite3.Connection,
    found: Split,
    unit_ids: list[int],
    where: str,
    params: list,
) -> dict[int, list[str]]:
    """For each unit, the coincidence words its letters-only passages hold, as written, in file order.

    ``where`` is the clause over ``passages p`` that keeps those passages.
    """
    words: dict[int, list[str]] = {}
    for unit_id in unit_ids:
        seen: dict[str, str] = {}
        rows = conn.execute(
            f"SELECT p.text FROM passages p WHERE {where} AND p.unit_id = ? ORDER BY p.id",
            [*params, unit_id],
        )
        for (text,) in rows:
            for token in _TOKEN.findall(text or ""):
                folded = match_fold(token)
                if folded in found.coincidences and folded not in seen:
                    seen[folded] = token
        words[unit_id] = list(seen.values())[:UNIT_NAMED]
    return words
