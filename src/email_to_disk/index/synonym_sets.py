"""The synonym sets of the owner's word list (feature 43, module 4).

An OpenThesaurus text line is one set of synonyms: terms divided by ``;``, a
tag in parentheses after a term, ``#`` for a comment. A one-word-per-line list
has no sets. `word_list.load` keeps the file's text and reads none of this: only
a run that asks for synonyms comes here, and only for the typed words.

`lookup` does not fold the file line by line. The whole text is folded once with
C-level string operations, the lines that hold a typed word's letters are picked
out, and only those are read term by term, folded as the index folds
(`match_fold`). The prefilter folds a letter and its combining marks of the Latin
blocks like `match_fold` does; a mark outside them would make a word hidden in
an exotic script miss, which no list this feature names holds.

A term is a *single word* when it is letters only after its tag is cut off and
has the list's minimum length. A multi-word or hyphenated term ("auf Rechnung",
"Nord-Süd") is left out and counted; a term shorter than the minimum is no word
of the list and is not counted. No sense is chosen: the synonyms of every set
that holds the word are its synonyms.

The index folds diacritics, so it cannot tell Zählung from Zahlung. A set is the
list's own statement, so a typed word belongs to a set only when a term *spells*
it alike (`spelled`: case and ß/ss folded, diacritics kept). A synonym whose
spelling differs from its index fold is searched under that fold, which finds
another word only if the fold is also the fold of another term of the list with
another spelling (Zählung beside Zahlung): then it is left out and named
(`Sets.ambiguous`, with the fold in `Sets.collides_with`), never searched under
a name that is not what is found. A fold that is no other list term can still be
another word *in the archive*; `synonym_hits` reads that.
"""

from __future__ import annotations

import re
import unicodedata
from bisect import bisect_right
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache

from email_to_disk.index.search_fold import match_fold
from email_to_disk.index.word_list import _TAG, MINIMUM_WORD

#: The combining blocks of the Latin script and its marks (what `match_fold` strips for them).
_MARKS = re.compile("[̀-ͯ᪰-᫿᷀-᷿⃐-⃿︠-︯]")


@dataclass(frozen=True)
class Sets:
    """What the list says of one typed word."""

    #: How many sets (lines of two terms or more) hold the word as a term.
    sets: int = 0
    #: Its synonyms: ``(folded, as the file spells it)``, in file order, each once, never the word itself.
    synonyms: tuple[tuple[str, str], ...] = ()
    #: Terms of those sets that are no single word (multi-word, hyphenated, with another character).
    left_out: int = 0
    #: Synonyms the index cannot tell from another word (Zählung is searched as Zahlung): left out.
    ambiguous: tuple[str, ...] = ()
    #: For each of those, ``(synonym, the other term of the list, as written, that has its fold)``.
    collides_with: tuple[tuple[str, str], ...] = ()


def spelled(text: str) -> str:
    """``text`` as the list spells it, compared alike: case and ß/ss folded, diacritics kept."""
    return unicodedata.normalize("NFC", text).casefold()


def _lines(text: str) -> list[str]:
    text = text.removeprefix("﻿")
    if "\r" in text:
        text = text.replace("\r\n", "\n").replace("\r", "\n")
    return text.split("\n")


def has_sets(text: str) -> bool:
    """Whether any line of ``text`` is a set: a line that is not a comment and holds a ``;``."""
    if ";" not in text:
        return False
    return any(
        ";" in line and not line.lstrip().startswith("#") for line in _lines(text)
    )


def _folded(text: str) -> str:
    return _MARKS.sub("", unicodedata.normalize("NFKD", text)).casefold()


def _terms(line: str) -> list[str]:
    """The terms of a line, tags cut off, empty ones dropped."""
    return [
        term for term in (_TAG.sub("", raw).strip() for raw in line.split(";")) if term
    ]


@lru_cache(maxsize=1)
def _prepared(text: str) -> tuple[list[str], list[str]]:
    """The lines of ``text`` and the same lines folded (once per list, not per query)."""
    lines = _lines(text)
    folded = _folded("\n".join(lines)).split("\n")
    if len(folded) != len(lines):
        # A fold that moved a line break: read every line exactly rather than trust the prefilter.
        folded = []
    return lines, folded


@lru_cache(maxsize=1)
def _joined(text: str) -> tuple[str, list[int]] | None:
    """The folded lines as one string and where each starts, or None where the prefilter is not usable."""
    folded = _prepared(text)[1]
    if not folded:
        return None
    starts = [0]
    for line in folded[:-1]:
        starts.append(starts[-1] + len(line) + 1)
    return "\n".join(folded), starts


def spellings(text: str, folds: Iterable[str]) -> dict[str, tuple[str, ...]]:
    """For each fold (as `match_fold`), the list's single-word terms that fold to it, as written, one per `spelled` form.

    Any line of the list counts, in a set or alone. The folded text is searched with
    C-level ``find``, once per fold, not line by line.
    """
    wanted = sorted(set(folds))
    result: dict[str, dict[str, str]] = {fold: {} for fold in wanted}
    if not wanted:
        return {}
    lines = _prepared(text)[0]
    joined = _joined(text)
    for fold in wanted:
        if joined is None:
            candidates: Iterable[int] = range(len(lines))
        else:
            haystack, starts = joined
            needle = _folded(fold)
            hit: set[int] = set()
            at = haystack.find(needle) if needle else -1
            while at != -1:
                number = bisect_right(starts, at) - 1
                hit.add(number)
                # A line holding the fold a hundred times is read once: go on at the next line.
                at = (
                    haystack.find(needle, starts[number + 1])
                    if number + 1 < len(starts)
                    else -1
                )
            candidates = sorted(hit)
        for index in candidates:
            line = lines[index]
            if line.lstrip().startswith("#"):
                continue
            for term in _terms(line):
                if (
                    term.isalpha()
                    and len(term) >= MINIMUM_WORD
                    and match_fold(term) == fold
                ):
                    result[fold].setdefault(spelled(term), term)
    return {fold: tuple(found.values()) for fold, found in result.items()}


def lookup(text: str, words: Iterable[str]) -> dict[str, Sets]:
    """For each word of ``words`` (as `spelled`), the sets of ``text`` that hold it.

    ``text`` is a list as `word_list.load` kept it. A word in no set, or alone
    on its line, has no sets and no synonyms.
    """
    needles = sorted(set(words))
    found: dict[str, dict] = {
        needle: {"sets": 0, "members": {}, "left_out": 0} for needle in needles
    }
    if not needles:
        return {}
    lines, folded = _prepared(text)
    if not folded:
        candidates = range(len(lines))
    else:
        # The prefilter folds marks off, so it never misses a word the exact check would accept.
        plain = [_folded(needle) for needle in needles]
        candidates = [
            i
            for i, line in enumerate(folded)
            if any(needle in line for needle in plain)
        ]
    for index in candidates:
        line = lines[index]
        if line.lstrip().startswith("#"):
            continue
        terms = _terms(line)
        if len(terms) < 2:
            continue
        singles: list[tuple[str, str]] = []
        left_out = 0
        for term in terms:
            if term.isalpha():
                if len(term) >= MINIMUM_WORD:
                    singles.append((match_fold(term), term))
            else:
                left_out += 1
        members = {spelled(written) for _, written in singles}
        for needle in needles:
            if needle not in members:
                continue
            entry = found[needle]
            entry["sets"] += 1
            entry["left_out"] += left_out
            for folded_term, written in singles:
                if spelled(written) != needle:
                    entry["members"].setdefault(
                        spelled(written), (folded_term, written)
                    )
    # A spelling the index folds is left out only if another term of the list has the same fold.
    accented = {
        fold
        for entry in found.values()
        for spell, (fold, _) in entry["members"].items()
        if spell != fold
    }
    others = spellings(text, accented)
    result: dict[str, Sets] = {}
    for needle, entry in found.items():
        synonyms: dict[str, str] = {}
        ambiguous: dict[str, tuple[str, str]] = {}
        for spell, (fold, written) in entry["members"].items():
            other = (
                next(
                    (term for term in others.get(fold, ()) if spelled(term) != spell),
                    "",
                )
                if spell != fold
                else ""
            )
            if other:
                ambiguous[spell] = (other, written)
            else:
                synonyms.setdefault(fold, written)
        result[needle] = Sets(
            sets=entry["sets"],
            synonyms=tuple(synonyms.items()),
            left_out=entry["left_out"],
            ambiguous=tuple(written for _, written in ambiguous.values()),
            collides_with=tuple(
                (written, other) for other, written in ambiguous.values()
            ),
        )
    return result
