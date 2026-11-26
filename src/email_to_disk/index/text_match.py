"""The rows a text query selects, as SQL `query` composes with its other filters.

Three kinds of row hold text (feature 42 §5): a record's description or quote
(``fts`` fields ``description`` and ``quote``, keyed by event), a unit's
subject or gist (no speaker, so never a role filter's answer), and a passage
(``passages_fts``, keyed by passage). Each predicate here is a clause over
one table, so a role or said-at clause can be added beside it and the row,
not its unit, must satisfy both (decision 3a).

Without FTS5 every term is a folded substring of the row's tokens
(`match_tokens`, registered as a SQL function): it matches inside words too,
and is slower. A passage is read as its FTS row would hold it
(`passages.indexed_text`), so a line break, spaced punctuation or a chat's
attachment marker decides nothing FTS5 would not. ``instr`` rather than
``LIKE``: no pattern-length limit and nothing to escape.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass

from email_to_disk.index import trigram
from email_to_disk.index.passages import indexed_text
from email_to_disk.index.search_fold import match_fold
from email_to_disk.index.text_query import TextQuery

#: The `fts` fields a record holds; the others (subject, gist) are the unit's.
RECORD_FIELDS: tuple[str, ...] = ("description", "quote")
UNIT_FIELDS: tuple[str, ...] = ("subject", "gist")

_TOKEN = re.compile(r"[^\W_]+")


def match_tokens(text: str | None) -> str:
    """``text``'s tokens as the index compares them: folded (`match_fold`), one space apart."""
    return " ".join(_TOKEN.findall(match_fold(text or "")))


def passage_tokens(text: str | None, span_kind: str | None) -> str:
    """A stored passage's tokens, read from what its FTS row holds, not from what is shown."""
    return match_tokens(indexed_text(text or "", span_kind or ""))


def _contains(row: str, needles: tuple[str, ...]) -> tuple[str, list]:
    """Every needle a substring of ``row`` (an SQL expression yielding tokens).

    An empty needle (a term with no token) would be in every row: it matches none.
    """
    if not all(needles):
        return "0", []
    clauses = [f"instr({row}, ?) > 0" for _ in needles]
    return "(" + " AND ".join(clauses) + ")", list(needles)


@dataclass(frozen=True)
class TextMatch:
    """One parsed text, against the tables this index has."""

    query: TextQuery
    fts: bool
    #: How the trigram table folds (`trigram.mode`); None where the index has none.
    trigram: str | None = None

    @property
    def wants_trigram(self) -> bool:
        """Whether the text holds a word the second pass could have searched."""
        return self.fts and trigram.asks(self.query)

    def inside_passages(self) -> tuple[str, list] | None:
        """A clause over ``passages p``: every long bare word lies inside the passage's text,
        and the rest of the terms hold as in the first pass, which the row did not satisfy.

        None when there is no second pass: no trigram table, or no word of three characters.
        """
        if (
            not self.wants_trigram
            or self.trigram is None
            or not trigram.words(self.query)
        ):
            return None
        sql = (
            f"p.id IN (SELECT rowid FROM {trigram.TABLE} WHERE {trigram.TABLE} MATCH ?)"
            " AND p.id NOT IN (SELECT rowid FROM passages_fts WHERE passages_fts MATCH ?)"
        )
        params: list = [
            trigram.match_expression(self.query, self.trigram),
            self.query.fts(),
        ]
        rest = trigram.others(self.query)
        if not rest.empty:
            sql += " AND p.id IN (SELECT rowid FROM passages_fts WHERE passages_fts MATCH ?)"
            params.append(rest.fts())
        return sql, params

    def records(self) -> tuple[str, list]:
        """A clause over ``events``: the description or the quote holds every term."""
        if self.query.empty:
            return "0", []
        if self.fts:
            fields = ",".join("?" * len(RECORD_FIELDS))
            sql = f"events.id IN (SELECT ref_id FROM fts WHERE fts MATCH ? AND field IN ({fields}))"
            return sql, [self.query.fts(), *RECORD_FIELDS]
        needles = self.query.needles()
        description, first = _contains("match_tokens(events.description)", needles)
        quote, second = _contains("match_tokens(events.quote)", needles)
        return f"({description} OR {quote})", [*first, *second]

    def unit_fields(self) -> tuple[str, list]:
        """A select of unit ids whose subject or gist holds every term."""
        if self.query.empty:
            return "SELECT id FROM units WHERE 0", []
        if self.fts:
            fields = ",".join("?" * len(UNIT_FIELDS))
            sql = f"SELECT unit_id FROM fts WHERE fts MATCH ? AND field IN ({fields})"
            return sql, [self.query.fts(), *UNIT_FIELDS]
        needles = self.query.needles()
        # FTS5 holds a subject and a gist only for an analysed unit (build.py).
        subject, first = _contains("match_tokens(subject)", needles)
        gist, second = _contains("match_tokens(gist)", needles)
        return (
            f"SELECT id FROM units WHERE analysis_state = 'analysed' AND ({subject} OR {gist})",
            [*first, *second],
        )

    def passages(self) -> tuple[str, list]:
        """A clause over ``passages p``: the passage holds every term."""
        if self.query.empty:
            return "0", []
        if self.fts:
            return (
                "p.id IN (SELECT rowid FROM passages_fts WHERE passages_fts MATCH ?)",
                [self.query.fts()],
            )
        return _contains("passage_tokens(p.text, p.span_kind)", self.query.needles())


def ranked(
    conn: sqlite3.Connection, match: TextMatch, where: str, params: list
) -> dict[int, float]:
    """Each unit's lowest (best) ``bm25()`` among the passages ``where`` keeps.

    ``bm25`` of ``fts`` and of ``passages_fts`` cannot be compared (the tables
    differ in rows and lengths), so only passages rank; FTS5 only.
    """
    if not match.fts or match.query.empty:
        return {}
    rows = conn.execute(
        "WITH r AS MATERIALIZED (SELECT rowid AS id, bm25(passages_fts) AS score FROM passages_fts "
        "WHERE passages_fts MATCH ?) "
        f"SELECT p.unit_id, min(r.score) FROM r JOIN passages p ON p.id = r.id WHERE {where} "
        "GROUP BY p.unit_id",
        [match.query.fts(), *params],
    )
    return {int(unit_id): float(score) for unit_id, score in rows}


def text_match(conn: sqlite3.Connection, query: TextQuery) -> TextMatch:
    """``query`` against this index: by FTS5 where it was built with it, else by folded LIKE."""
    names = {
        str(row[0])
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE name IN ('fts', 'passages_fts')"
        )
    }
    fts = {"fts", "passages_fts"} <= names
    if not fts:
        conn.create_function("match_tokens", 1, match_tokens, deterministic=True)
        conn.create_function("passage_tokens", 2, passage_tokens, deterministic=True)
    return TextMatch(query=query, fts=fts, trigram=trigram.mode(conn) if fts else None)
