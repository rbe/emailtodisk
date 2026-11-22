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
spelling differs from its index fold would be searched as another word, so it is
left out and named (`Sets.ambiguous`), never searched under a name that is not
what is found.
"""

from __future__ import annotations

import re
import unicodedata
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
    return any(";" in line and not line.lstrip().startswith("#") for line in _lines(text))


def _folded(text: str) -> str:
    return _MARKS.sub("", unicodedata.normalize("NFKD", text)).casefold()


def _terms(line: str) -> list[str]:
    """The terms of a line, tags cut off, empty ones dropped."""
    return [term for term in (_TAG.sub("", raw).strip() for raw in line.split(";")) if term]


@lru_cache(maxsize=1)
def _prepared(text: str) -> tuple[list[str], list[str]]:
    """The lines of ``text`` and the same lines folded (once per list, not per query)."""
    lines = _lines(text)
    folded = _folded("\n".join(lines)).split("\n")
    if len(folded) != len(lines):
        # A fold that moved a line break: read every line exactly rather than trust the prefilter.
        folded = []
    return lines, folded


def lookup(text: str, words: Iterable[str]) -> dict[str, Sets]:
    """For each word of ``words`` (as `spelled`), the sets of ``text`` that hold it.

    ``text`` is a list as `word_list.load` kept it. A word in no set, or alone
    on its line, has no sets and no synonyms.
    """
    needles = sorted(set(words))
    found: dict[str, dict] = {
        needle: {"sets": 0, "synonyms": {}, "left_out": 0, "ambiguous": {}} for needle in needles
    }
    if not needles:
        return {}
    lines, folded = _prepared(text)
    if not folded:
        candidates = range(len(lines))
    else:
        # The prefilter folds marks off, so it never misses a word the exact check would accept.
        plain = [_folded(needle) for needle in needles]
        candidates = [i for i, line in enumerate(folded) if any(needle in line for needle in plain)]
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
                if spelled(written) == needle:
                    continue
                # The index would search this under its fold: a spelling it cannot tell apart.
                bucket = "synonyms" if spelled(written) == folded_term else "ambiguous"
                entry[bucket].setdefault(folded_term, written)
    return {
        needle: Sets(
            sets=entry["sets"],
            synonyms=tuple(entry["synonyms"].items()),
            left_out=entry["left_out"],
            ambiguous=tuple(entry["ambiguous"].values()),
        )
        for needle, entry in found.items()
    }
