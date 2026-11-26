"""``query --text --synonyms``: the typed words' synonyms, searched in a list of their own (feature 43, module 4).

The synonyms come only from the local file ``search.word_list`` names
(`synonym_sets`): nothing is fetched and no model is asked. For each typed
word that can have synonyms, the sets of the list that hold it are read, no
sense is chosen (the synonyms of every set are its synonyms), the ones the
archive holds are kept, and at most `MAXIMUM_SYNONYMS` of them, in the file's
order, are searched. The rest are named in a note, never dropped silently.

A synonym is searched as the first list searches a word: a whole word or a
prefix of one ("Abrechnung" finds "Abrechnungen"), never inside a longer word.
The second pass exists because a typed word that stands inside a compound may be
meant; a synonym is another word, and the list cannot tell a compound of it from
a coincidence of letters, so searching inside would bring the noise that the word
list removed. A synonym that holds the typed letters ("Abrechnung" for
"Rechnung") is already found inside a longer word where the second pass runs, and
is then counted as listed above, not repeated.

A passage is in the synonym list when the expanded query matches it, the typed
words alone do not (so it is not in the first list), and the second pass did not
find it (so it is in no earlier list). The three SQL clauses keep every count
exact.
"""

from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
from dataclasses import dataclass

from email_to_disk.index import synonym_sets, trigram
from email_to_disk.index.passage_hits import PassageCounts, count_passages
from email_to_disk.index.search_fold import match_fold
from email_to_disk.index.stop_words import is_stop_word
from email_to_disk.index.text_query import Term, TextQuery
from email_to_disk.index.word_list import MINIMUM_WORD, WordList

#: How many synonyms one typed word searches at most.
MAXIMUM_SYNONYMS = 25

#: How many left-out names a note spells out.
NAMED = 10

#: How many pairs a unit's "found only by a synonym" line names.
UNIT_NAMED = 5

#: Reading the archive's spellings (`_archive_other`): passages read per word, and per run, at most.
#: A word with more passages than that is not read to the end and is left out, never guessed.
SPELLING_SCAN = 2000
SPELLING_BUDGET = 20000

_TOKEN = re.compile(r"[^\W_]+")

#: The clause that keeps quoted copies out of every list (`query._text_rows`).
_VISIBLE = "p.copy_of_unit IS NULL"

NO_LIST = "--synonyms: no word list is set (search.word_list), so no synonym was added."


@dataclass(frozen=True)
class Synonym:
    """One synonym searched: ``of`` is the word as typed, ``written`` the synonym as the file spells it."""

    of: str
    folded: str
    written: str

    @property
    def term(self) -> Term:
        return Term(self.written, prefix=True)


@dataclass(frozen=True)
class Word:
    """What became of one typed word."""

    word: str
    folded: str
    #: Why no synonym was looked for or found, as a phrase after the word; empty where some were.
    reason: str = ""
    sets: int = 0
    #: Synonyms of its sets that are searchable words (not the word, its own forms or function words).
    in_list: int = 0
    in_archive: int = 0
    used: tuple[Synonym, ...] = ()
    left_out_by_bound: tuple[str, ...] = ()
    left_out_terms: int = 0
    function_words: int = 0
    own_forms: int = 0
    #: Synonyms left out because searching their fold would find another word (Zählung is Zahlung there),
    #: and for each, why (the list or the archive holds that other word, or the archive was not read to the end).
    ambiguous: tuple[str, ...] = ()
    ambiguous_why: tuple[str, ...] = ()
    #: The typed word, when it is spelled with an accent: what it is searched as, and the other spellings
    #: of that fold found (`same_fold_where`: "list", "archive" or "unchecked"); empty where nothing collides.
    searched_as: str = ""
    same_fold_as: tuple[str, ...] = ()
    same_fold_where: str = ""


@dataclass(frozen=True)
class Expansion:
    words: tuple[Word, ...]
    query: TextQuery

    @property
    def used(self) -> list[Synonym]:
        return [synonym for word in self.words for synonym in word.used]

    def expression(self) -> str:
        """The FTS5 query: each typed term, or any of it and its synonyms, implicitly ANDed."""
        by_word = {word.folded: word.used for word in self.words}
        parts = []
        for term in self.query.terms:
            group = by_word.get(match_fold(term.text), ()) if not term.phrase else ()
            if group:
                parts.append(
                    "("
                    + " OR ".join([term.fts(), *(s.term.fts() for s in group)])
                    + ")"
                )
            else:
                parts.append(term.fts())
        # Explicit AND: FTS5 takes an implicit one between phrases, but not between two groups.
        return " AND ".join(parts)

    def highlight(self) -> TextQuery:
        """The typed terms and the synonyms: what a snippet marks."""
        return TextQuery((*self.query.terms, *(s.term for s in self.used)))

    def found_in(self, text: str) -> list[tuple[str, str]]:
        """The ``(typed word, synonym)`` pairs ``text`` holds, as a whole word or a prefix, in search order."""
        tokens = {match_fold(token) for token in _TOKEN.findall(text or "")}
        return [
            (s.of, s.written)
            for s in self.used
            if any(token.startswith(s.folded) for token in tokens)
        ]


def heading(pairs: list[tuple[str, str]]) -> str:
    """``by a synonym, Faktura for rechnung`` or ``by synonyms, A and B for x; C for y``."""
    grouped: dict[str, list[str]] = {}
    for of, written in pairs:
        grouped.setdefault(of, []).append(written)
    text = "; ".join(f"{', '.join(found)} for {of}" for of, found in grouped.items())
    return f"by {'a synonym' if len(pairs) == 1 else 'synonyms'}, {text}"


def pair_names(pairs: list[tuple[str, str]]) -> str:
    """The same pairs as a unit's line reads them: ``Faktura for rechnung, Pacht for miete``."""
    return ", ".join(f"{written} for {of}" for of, written in pairs)


@dataclass(frozen=True)
class Rows:
    """The synonym list over ``passages p``, and what it needs to be counted and shown."""

    expansion: Expansion
    #: The list: expanded query matches, typed words alone do not, no earlier list holds it.
    new: tuple[str, list] | None = None
    #: Synonym passages the second pass already lists: counted, not repeated.
    listed_above: tuple[str, list] | None = None
    #: Units the list adds or holds.
    units: frozenset[int] = frozenset()
    word_list: dict | None = None
    #: The list's passages a quoted copy hides (counted, not shown); None where copies are shown.
    copies: tuple[str, list] | None = None


def _eligible(term: Term) -> str:
    """Why ``term`` has no synonyms, or '' when it may."""
    if term.phrase:
        return "a phrase or a term with a digit"
    if trigram.folded_length(term.text) < MINIMUM_WORD:
        return f"under {MINIMUM_WORD} letters"
    if is_stop_word(term.text):
        return "a function word"
    return ""


def _present(conn: sqlite3.Connection, synonym: Synonym) -> bool:
    """Whether the archive's word table holds the synonym as a word or a prefix."""
    return (
        conn.execute(
            "SELECT 1 FROM passages_fts WHERE passages_fts MATCH ? LIMIT 1",
            (synonym.term.fts(),),
        ).fetchone()
        is not None
    )


class _Budget:
    """How many passages the spelling checks of one run may still read."""

    def __init__(self, passages: int) -> None:
        self.left = passages


def _strict(text: str) -> str:
    """``text`` compared with case folded but ß kept (`synonym_sets.spelled` folds ß to ss)."""
    return unicodedata.normalize("NFC", text).lower()


def _archive_other(
    conn: sqlite3.Connection,
    written: str,
    budget: _Budget,
    *,
    whole: bool = False,
    keep_eszett: bool = False,
) -> tuple[str, bool]:
    """Another word the archive holds under ``written``'s fold, as a passage writes it; whether the search was complete.

    ``written`` is searched as the first list searches it (a whole word or a prefix). The passages
    that hold it are read, at most `SPELLING_SCAN` of them and what ``budget`` allows, looking for a
    word whose fold starts with the fold of ``written`` but whose spelling does not start with its
    spelling: that word is what a hit under this name might really be. ``("", False)`` means no such
    word in the passages read, and passages were left unread. With ``whole`` the word is searched as
    a whole word (another form, `form_hits`): only a token with exactly that fold and another spelling
    is another word. With ``keep_eszett`` spellings are compared with ß kept (case aside), so Straße
    is another word than Strasse; synonyms leave it off and read ß and ss as one word (wave 140).
    """
    spell = _strict if keep_eszett else synonym_sets.spelled
    fold, mine = match_fold(written), spell(written)
    wanted = min(SPELLING_SCAN, budget.left)
    ids = [
        int(row[0])
        for row in conn.execute(
            "SELECT rowid FROM passages_fts WHERE passages_fts MATCH ? LIMIT ?",
            (Term(written, prefix=not whole).fts(), wanted + 1),
        )
    ]
    complete = len(ids) <= wanted
    ids = ids[:wanted]
    budget.left -= len(ids)
    for start in range(0, len(ids), 200):
        for (text,) in conn.execute(
            "SELECT text FROM passages WHERE id IN (SELECT value FROM json_each(?))",
            (json.dumps(ids[start : start + 200]),),
        ):
            for token in _TOKEN.findall(text or ""):
                token_fold, token_spelled = match_fold(token), spell(token)
                if whole:
                    if token_fold == fold and token_spelled != mine:
                        return token, True
                elif token_fold.startswith(fold) and not token_spelled.startswith(mine):
                    return token, True
    return "", complete


def _warn_typed(
    conn: sqlite3.Connection, term: Term, folded: str, text: str, budget: _Budget
) -> dict:
    """What `Word` says of a typed word the index folds: the other spellings of its fold, or nothing."""
    mine = synonym_sets.spelled(term.text)
    if term.phrase or mine == folded:
        return {}
    others = [
        other
        for other in synonym_sets.spellings(text, [folded])[folded]
        if synonym_sets.spelled(other) != mine
    ]
    if others:
        return {
            "searched_as": folded,
            "same_fold_as": tuple(others),
            "same_fold_where": "list",
        }
    other, complete = _archive_other(conn, term.text, budget)
    if other:
        return {
            "searched_as": folded,
            "same_fold_as": (other,),
            "same_fold_where": "archive",
        }
    if not complete:
        return {"searched_as": folded, "same_fold_where": "unchecked"}
    return {}


def resolve(conn: sqlite3.Connection, query: TextQuery, text: str) -> Expansion:
    """Each typed word of ``query`` with the synonyms ``text`` (a word list's text) gives it."""
    typed: dict[str, Term] = {}
    for term in query.terms:
        typed.setdefault(match_fold(term.text), term)
    reasons = {folded: _eligible(term) for folded, term in typed.items()}
    budget = _Budget(SPELLING_BUDGET)
    warnings = {
        folded: _warn_typed(conn, term, folded, text, budget)
        for folded, term in typed.items()
    }
    # A set holds the word as the list spells it: Zahlung is not Zählung, whatever the index folds.
    sets = synonym_sets.lookup(
        text,
        [
            synonym_sets.spelled(typed[folded].text)
            for folded, reason in reasons.items()
            if not reason
        ],
    )
    words: list[Word] = []
    for folded, term in typed.items():
        warned = warnings[folded]
        if reasons[folded]:
            words.append(
                Word(word=term.text, folded=folded, reason=reasons[folded], **warned)
            )
            continue
        found = sets[synonym_sets.spelled(term.text)]
        if not found.sets:
            words.append(
                Word(
                    word=term.text,
                    folded=folded,
                    reason="in no synonym set of the list",
                    **warned,
                )
            )
            continue
        why = tuple(f"the list also spells {other}" for _, other in found.collides_with)
        if not found.synonyms:
            words.append(
                Word(
                    word=term.text,
                    folded=folded,
                    reason="its sets hold no other single word",
                    sets=found.sets,
                    left_out_terms=found.left_out,
                    ambiguous=found.ambiguous,
                    ambiguous_why=why,
                    **warned,
                )
            )
            continue
        function_words = own_forms = 0
        candidates: list[Synonym] = []
        for other, written in found.synonyms:
            if other.startswith(folded):
                # The typed word, a prefix of it, already finds this one in the first list.
                own_forms += 1
            elif is_stop_word(written):
                function_words += 1
            else:
                candidates.append(Synonym(of=term.text, folded=other, written=written))
        present: list[Synonym] = []
        ambiguous, ambiguous_why = list(found.ambiguous), list(why)
        for synonym in candidates:
            if not _present(conn, synonym):
                continue
            if synonym_sets.spelled(synonym.written) != synonym.folded:
                # Its fold is no other list term; the archive may still hold another word under it.
                other, complete = _archive_other(conn, synonym.written, budget)
                if other or not complete:
                    ambiguous.append(synonym.written)
                    ambiguous_why.append(
                        f"this archive holds {other}"
                        if other
                        else "its spelling in this archive was not checked to the end"
                    )
                    continue
            present.append(synonym)
        words.append(
            Word(
                word=term.text,
                folded=folded,
                sets=found.sets,
                in_list=len(candidates),
                in_archive=len(present),
                used=tuple(present[:MAXIMUM_SYNONYMS]),
                left_out_by_bound=tuple(s.written for s in present[MAXIMUM_SYNONYMS:]),
                left_out_terms=found.left_out,
                function_words=function_words,
                own_forms=own_forms,
                ambiguous=tuple(ambiguous),
                ambiguous_why=tuple(ambiguous_why),
                **warned,
            )
        )
    return Expansion(words=tuple(words), query=query)


def _plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def _names(names: list[str] | tuple[str, ...]) -> str:
    shown = ", ".join(names[:NAMED])
    return shown + (f" and {len(names) - NAMED} more" if len(names) > NAMED else "")


def notes(expansion: Expansion) -> list[str]:
    """What the run did for each typed word, so that no word and no cut goes unsaid."""
    lines: list[str] = []
    none = [word for word in expansion.words if word.reason]
    if none:
        lines.append(
            "--synonyms: no synonym was added for "
            + ", ".join(f"{word.word} ({word.reason})" for word in none)
            + "."
        )
    for word in expansion.words:
        if word.reason:
            continue
        text = f"--synonyms: {word.word} is in {_plural(word.sets, 'synonym set')}"
        if word.sets > 1:
            text += ", and no sense is chosen: the synonyms of all of them are searched"
        text += f". {_plural(word.in_list, 'synonym')} in the list, "
        if not word.in_archive:
            text += "none of them in this archive."
        elif word.left_out_by_bound:
            text += (
                f"{word.in_archive} of them in this archive; the bound of {MAXIMUM_SYNONYMS} synonyms per word "
                f"left out {len(word.left_out_by_bound)}: {_names(word.left_out_by_bound)}. "
                f"Searched, in the file's order: {_names([s.written for s in word.used])}."
            )
        else:
            text += f"{word.in_archive} of them in this archive, all searched: {_names([s.written for s in word.used])}."
        extra = [
            f"{count} {what}"
            for count, what in (
                (word.function_words, "function word(s)"),
                (word.own_forms, "form(s) the word itself finds"),
            )
            if count
        ]
        if extra:
            text += f" Not searched: {', '.join(extra)}."
        if word.left_out_terms:
            was = "was" if word.left_out_terms == 1 else "were"
            text += f" {word.left_out_terms} multi-word or hyphenated term{'' if word.left_out_terms == 1 else 's'} {was} left out."
        if word.ambiguous:
            text += " " + _ambiguous(word)
        if word.used:
            text += " A synonym is found as a word or at the start of a longer word (Date also finds Dateinamen)."
        lines.append(text)
    lines.extend(
        f"--synonyms: {word.word}: {_ambiguous(word)}"
        for word in expansion.words
        if word.reason and word.ambiguous
    )
    lines.extend(
        _typed_warning(word) for word in expansion.words if word.same_fold_where
    )
    lines.extend(_mutual(expansion))
    return lines


def _ambiguous(
    word: Word, noun: str = "synonym", folds: str = "accents and umlauts"
) -> str:
    """The synonyms (or ``noun``) left out because the index cannot tell them from another word."""
    named = ", ".join(
        f"{written} (searched as {match_fold(written)}; {why})"
        for written, why in zip(word.ambiguous[:NAMED], word.ambiguous_why[:NAMED])
    )
    more = (
        f" and {len(word.ambiguous) - NAMED} more"
        if len(word.ambiguous) > NAMED
        else ""
    )
    return (
        f"{_plural(len(word.ambiguous), noun)} left out, because the index folds {folds} "
        f"and a search for them would find another word: {named}{more}."
    )


def _typed_warning(word: Word) -> str:
    """The note for a typed word with an accent: it is searched as its fold, which may be another word."""
    head = f"--synonyms: {word.word} is searched as {word.searched_as} (the index folds accents and umlauts)"
    if word.same_fold_where == "list":
        return f"{head}; the list also spells {', '.join(word.same_fold_as)}, so a hit may be that word."
    if word.same_fold_where == "archive":
        return f"{head}; this archive holds {', '.join(word.same_fold_as)}, so a hit may be that word."
    return f"{head}; its spelling in this archive was not checked to the end, so a hit may be another word."


def _mutual(expansion: Expansion) -> list[str]:
    """Typed words that are each other's synonyms: either one then satisfies the other's place in the query."""
    used = {(synonym.of, synonym.folded) for synonym in expansion.used}
    lines = []
    words = [word for word in expansion.words if word.used]
    for number, first in enumerate(words):
        for second in words[number + 1 :]:
            if (first.word, second.folded) in used and (
                second.word,
                first.folded,
            ) in used:
                lines.append(
                    f"--synonyms: {first.word} and {second.word} are each other's synonyms in the list, so a passage "
                    "holding only one of the two words is also in the synonym list."
                )
    return lines


def search(
    conn: sqlite3.Connection,
    query: TextQuery,
    loaded: WordList,
    shown: str,
    scope: tuple[list[str], list],
    second: tuple[str, list] | None,
    out: list[str],
) -> Rows | None:
    """The synonym list for ``query``, or None with the reason said in ``out``.

    ``scope`` is the clauses over ``passages p`` every list keeps (visible copies, role and
    said-at filters); ``second`` the second pass's own clause, which the list must not repeat.
    """
    if not loaded.configured:
        out.append(NO_LIST)
        return None
    if not loaded.usable:
        if loaded.is_url:
            out.append(
                "--synonyms: search.word_list is a local file, never a URL: nothing was read, so no synonym was added."
            )
        else:
            out.append(
                f"--synonyms: search.word_list ({shown}) {loaded.reason}, so no synonym was added."
            )
        return None
    if not synonym_sets.has_sets(loaded.text):
        out.append(
            f"--synonyms: search.word_list ({shown}) holds no synonym sets (it is one word per line), "
            "so no synonym was added."
        )
        return None
    expansion = resolve(conn, query, loaded.text)
    out.extend(notes(expansion))
    identity = {"path": shown, "digest": loaded.digest, "words": loaded.count}
    return rows_for(conn, expansion, query, identity, scope, second)


def rows_for(
    conn: sqlite3.Connection,
    expansion,
    query: TextQuery,
    identity: dict,
    scope: tuple[list[str], list],
    second: tuple[str, list] | None,
) -> Rows:
    """The list over ``passages p`` for an expansion (this module's, or `form_hits`'): its clauses, units and copies.

    ``expansion`` needs ``used`` (the searched members) and ``expression()``, the FTS5 query
    that holds each typed word or any of its members.
    """
    if not expansion.used:
        return Rows(expansion=expansion, word_list=identity)
    clauses, params = scope
    base = [
        "p.id IN (SELECT rowid FROM passages_fts WHERE passages_fts MATCH ?)",
        "p.id NOT IN (SELECT rowid FROM passages_fts WHERE passages_fts MATCH ?)",
        *clauses,
    ]
    head = [expansion.expression(), query.fts(), *params]
    if second is None:
        new = (" AND ".join(base), head)
        listed = None
    else:
        new = (" AND ".join([*base, f"NOT ({second[0]})"]), [*head, *second[1]])
        listed = (" AND ".join([*base, f"({second[0]})"]), [*head, *second[1]])
    units = frozenset(
        int(row[0])
        for row in conn.execute(
            f"SELECT DISTINCT p.unit_id FROM passages p WHERE {new[0]}", new[1]
        )
    )
    copies = None
    if _VISIBLE in clauses:
        # The same list over the quoted copies the first list hides: counted, never silently dropped.
        shown = [c for c in clauses if c != _VISIBLE]
        copies = (" AND ".join([*base[:2], "p.copy_of_unit IS NOT NULL", *shown]), head)
    return Rows(
        expansion=expansion,
        new=new,
        listed_above=listed,
        units=units,
        word_list=identity,
        copies=copies,
    )


@dataclass
class Counts:
    """The synonym list's exact counts over the matched units."""

    passages: PassageCounts
    listed_above: int
    #: ``(typed word, synonym, passages of the list that hold it)`` for each synonym that holds any.
    by_synonym: list[tuple[str, str, int]]
    #: The same for every synonym searched, zero included, keyed ``(typed word, folded synonym)``.
    each: dict[tuple[str, str], int]
    #: Passages the list would hold that are quoted copies (hidden, as in the first list).
    copies_hidden: int = 0


def count(conn: sqlite3.Connection, rows: Rows, unit_ids: list[int]) -> Counts:
    """How many passages the list holds in these units, how many more are listed above, and by synonym."""
    if rows.new is None or not unit_ids:
        return Counts(PassageCounts(), 0, [], {})
    passages = count_passages(conn, unit_ids, *rows.new)
    above = (
        count_passages(conn, unit_ids, *rows.listed_above).matched
        if rows.listed_above
        else 0
    )
    wanted = {
        int(row[0])
        for row in conn.execute(
            f"SELECT p.id FROM passages p WHERE p.unit_id IN (SELECT value FROM json_each(?)) AND {rows.new[0]}",
            [json.dumps(unit_ids), *rows.new[1]],
        )
    }
    each: dict[tuple[str, str], int] = {}
    by_synonym: list[tuple[str, str, int]] = []
    for synonym in rows.expansion.used:
        holding = {
            int(row[0])
            for row in conn.execute(
                "SELECT rowid FROM passages_fts WHERE passages_fts MATCH ?",
                (synonym.term.fts(),),
            )
        } & wanted
        each[(synonym.of, synonym.folded)] = len(holding)
        if holding:
            by_synonym.append((synonym.of, synonym.written, len(holding)))
    return Counts(passages, above, by_synonym, each)


def unit_pairs(
    conn: sqlite3.Connection, rows: Rows, unit_ids: list[int]
) -> dict[int, list[tuple[str, str]]]:
    """For each unit, the synonyms its list passages hold, in search order, at most `UNIT_NAMED`."""
    if rows.new is None:
        return {}
    found: dict[int, list[tuple[str, str]]] = {}
    for unit_id in unit_ids:
        seen: list[tuple[str, str]] = []
        for (text,) in conn.execute(
            f"SELECT p.text FROM passages p WHERE {rows.new[0]} AND p.unit_id = ? ORDER BY p.id",
            [*rows.new[1], unit_id],
        ):
            for pair in rows.expansion.found_in(text or ""):
                if pair not in seen:
                    seen.append(pair)
        found[unit_id] = seen[:UNIT_NAMED]
    return found


def report(rows: Rows | None, counts: Counts | None) -> dict:
    """The run's synonyms as JSON: what was searched, what was cut, what was found."""
    if rows is None:
        return {"searched": False}
    each = counts.each if counts is not None else {}
    return {
        "searched": True,
        "word_list": dict(rows.word_list or {}),
        "bound": MAXIMUM_SYNONYMS,
        "passage_copies_hidden": counts.copies_hidden if counts is not None else 0,
        "words": [
            {
                "word": word.word,
                "reason": word.reason,
                "sets": word.sets,
                "in_list": word.in_list,
                "in_archive": word.in_archive,
                "used": [
                    {"synonym": s.written, "passages": each.get((s.of, s.folded), 0)}
                    for s in word.used
                ],
                "left_out_by_bound": list(word.left_out_by_bound),
                "left_out_terms": word.left_out_terms,
                "function_words": word.function_words,
                "own_forms": word.own_forms,
                "ambiguous": list(word.ambiguous),
                "ambiguous_why": list(word.ambiguous_why),
                "searched_as": word.searched_as,
                "same_fold_as": list(word.same_fold_as),
                "same_fold_where": word.same_fold_where,
            }
            for word in rows.expansion.words
        ],
        "passages": [
            {"of": of, "synonym": written, "passages": number}
            for of, written, number in (counts.by_synonym if counts is not None else [])
        ],
    }
