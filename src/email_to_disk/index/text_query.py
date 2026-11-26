"""What ``query --text`` asks for: its words, read by feature 42 §5's syntax.

- **Bare words are ANDed, each as a prefix.** ``Zahlung`` finds "Zahlungen". A
  word under three characters is matched whole, so ``zu`` is not every word
  starting "zu".
- **A quoted phrase is exact**, with no prefix: the words in that order.
- **A token holding a digit or punctuation** (``1.840,00``, ``4711/23``) is a
  phrase of its parts, with no prefix. Punctuation around a word (``Miete,``)
  is not part of it.

Every term reaches FTS5 as a string with ``"`` doubled, so ``AND``, ``OR``,
``NOT``, ``NEAR``, ``:`` and ``-`` are always words, never operators or column
filters. The terms are folded as the index is (`search_fold`). The AND holds
within one FTS row: one passage, or one record field. The text is read in NFC,
control characters other than whitespace dropped, before any of this.

Pure: no SQL here. `snippet` cuts the shown text around the first hit and says
where each term lies in it, by the token rule (`match_fold`).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

from email_to_disk.index.search_fold import match_fold, search_fold, search_fold_display

#: A word shorter than this is matched whole, not as a prefix.
PREFIX_MINIMUM = 3

#: How many characters of a passage a snippet shows, about.
SNIPPET_WIDTH = 160


@dataclass(frozen=True)
class Term:
    """One term: a word (``prefix`` when long enough) or a ``phrase`` of several parts."""

    text: str
    prefix: bool = False
    phrase: bool = False

    def fts(self) -> str:
        quoted = '"' + search_fold(self.text).replace('"', '""') + '"'
        return quoted + "*" if self.prefix else quoted

    def parts(self) -> list[str]:
        """The folded tokens the index holds for this term, in order."""
        return re.findall(r"[^\W_]+", match_fold(self.text))


@dataclass(frozen=True)
class TextQuery:
    terms: tuple[Term, ...] = ()

    @property
    def empty(self) -> bool:
        return not self.terms

    def fts(self) -> str:
        """The FTS5 query: every term, implicitly ANDed."""
        return " ".join(term.fts() for term in self.terms)

    def needles(self) -> tuple[str, ...]:
        """Each term for the no-FTS5 fallback: its folded tokens, one space apart.

        Matched as a substring of a row's tokens read the same way
        (`text_match.match_tokens`), so inside words too, but never across
        punctuation or a line break the index does not see.
        """
        return tuple(" ".join(term.parts()) for term in self.terms)

    def pattern(
        self, *, inside_words: bool = False, inside_terms: frozenset[str] = frozenset()
    ) -> re.Pattern | None:
        """Where the terms lie in `match_fold` text: a prefix at a word's start, a whole word, a phrase.

        ``inside_words`` lets every term lie anywhere; ``inside_terms`` only the
        terms with that text (the words the second pass searched).
        """
        alternatives: list[str] = []
        for term in self.terms:
            parts = term.parts()
            if not parts:
                continue
            body = r"[\W_]+".join(re.escape(part) for part in parts)
            if inside_words or term.text in inside_terms:
                alternatives.append(body)
                continue
            tail = "" if term.prefix else r"(?![^\W_])"
            alternatives.append(rf"(?<![^\W_]){body}{tail}")
        return re.compile("|".join(alternatives)) if alternatives else None


def _has_word(text: str) -> bool:
    return any(c.isalnum() for c in text)


def _bare(token: str) -> Term | None:
    start, end = 0, len(token)
    while start < end and not token[start].isalnum():
        start += 1
    # A mark NFC could not compose ('x' + U+0308) stays with the letter before it.
    while end > start and not (
        token[end - 1].isalnum() or unicodedata.combining(token[end - 1])
    ):
        end -= 1
    word = token[start:end]
    if not word:
        return None
    if all(c.isalpha() or unicodedata.combining(c) for c in word):
        return Term(word, prefix=len(word) >= PREFIX_MINIMUM)
    return Term(word, phrase=True)


def _cleaned(text: str) -> str:
    """``text`` in NFC, with every control, format or surrogate character that is not whitespace dropped.

    A lone surrogate (an invalid byte read with surrogateescape) cannot be
    bound to SQLite.


    Format characters (soft hyphen, zero-width space and joiner, BOM) are no
    part of a word a reader typed; a pasted "Mi­ete" is the word Miete.

    A decomposed word ('u' + U+0308, as macOS and PDF copy-paste give it) is
    then one word, read as a prefix like the composed one; a NUL would end an
    FTS5 string early ("unterminated string").
    """
    composed = unicodedata.normalize("NFC", text or "")
    return "".join(
        c
        for c in composed
        if c.isspace() or unicodedata.category(c) not in ("Cc", "Cf", "Cs")
    )


def parse(text: str) -> TextQuery:
    """The terms of ``text``. An unbalanced quote opens a phrase that runs to the end."""
    terms: list[Term] = []
    source = _cleaned(text)
    position = 0
    while position < len(source):
        char = source[position]
        if char.isspace():
            position += 1
            continue
        if char == '"':
            close = source.find('"', position + 1)
            close = len(source) if close == -1 else close
            phrase = " ".join(source[position + 1 : close].split())
            if _has_word(phrase):
                terms.append(Term(phrase, phrase=True))
            position = close + 1
            continue
        end = position
        while end < len(source) and not source[end].isspace() and source[end] != '"':
            end += 1
        term = _bare(source[position:end])
        if term is not None:
            terms.append(term)
        position = end
    return TextQuery(tuple(terms))


def snippet(
    text: str,
    query: TextQuery,
    width: int = SNIPPET_WIDTH,
    *,
    inside_words: bool = False,
    inside_terms: frozenset[str] = frozenset(),
) -> tuple[str, list[tuple[int, int]]]:
    """About ``width`` characters of ``text`` around its first hit, and where each hit lies in them.

    Whitespace runs become one space. ``…`` marks a cut at either end. With no
    hit found (a LIKE match the token rule does not see), the start is shown,
    unmarked.
    """
    pattern = query.pattern(inside_words=inside_words, inside_terms=inside_terms)
    folded, origin = search_fold_display(text)
    hits: list[tuple[int, int]] = []
    if pattern is not None:
        for found in pattern.finditer(folded):
            if found.end() > found.start():
                hits.append((origin[found.start()], origin[found.end() - 1] + 1))
    first = hits[0][0] if hits else 0
    start = max(0, first - width // 3)
    if start:
        space = text.rfind(" ", 0, start + 1)
        start = space + 1 if space > first - width // 2 else start
    end = min(len(text), start + width)
    if end < len(text):
        space = text.rfind(" ", start, end)
        end = space if space > first else end

    shown: list[str] = []
    mapped: dict[int, int] = {}
    previous_space = True
    for position in range(start, end):
        char = text[position]
        if char.isspace():
            if previous_space:
                continue
            char = " "
            previous_space = True
        else:
            previous_space = False
        mapped[position] = len(shown)
        shown.append(char)
    while shown and shown[-1] == " ":
        shown.pop()
    head = "… " if start > 0 else ""
    tail = " …" if end < len(text) else ""
    marks = [
        (mapped[a] + len(head), mapped[b - 1] + 1 + len(head))
        for a, b in hits
        if start <= a and b <= end and a in mapped and (b - 1) in mapped
    ]
    return head + "".join(shown) + tail, marks


def marked(shown: str, marks: list[tuple[int, int]]) -> str:
    """``shown`` with each hit between ``**``, as the text output prints it."""
    out: list[str] = []
    last = 0
    for a, b in sorted(marks):
        if a < last:
            continue
        out.append(shown[last:a])
        out.append(f"**{shown[a:b]}**")
        last = b
    out.append(shown[last:])
    return "".join(out)
