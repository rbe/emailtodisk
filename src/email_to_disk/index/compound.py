"""Whether a word of the archive is a compound with the typed word as one of its parts (feature 43, module 1).

The trigram pass finds a word anywhere inside a longer one, by letters: "ende"
in "übersendet" as much as "frist" in "Kündigungsfrist". A word list can tell
them apart, but only in one direction: it can *explain* a word, never prove a
coincidence. ``is_part`` is that explanation, the full-cover method (Koehn and
Knight): the longer word counts as a compound of the typed word when the list
can account for **all** of it, and the typed word is one of the pieces.

The rule, on words folded as the index folds them (`match_fold`):

1. The typed word ``part`` must itself be in the list, and ``word`` must hold it
   (any occurrence is tried) and must not be it. A word in `DENIED` is never confirmed.
2. Left of the typed word is a chain of **head pieces**, each followed by at most
   one **linking element** (``s es n en e er``; never first, never twice in a
   row). The chain may end in closed-class **prefixes** (`PREFIXES`: ab, an, auf,
   aus, bei, ein, mit, nach, vor, zu) that stand directly before the typed word:
   rechnung is a part of Nebenkosten-ab-rechnung. A prefix counts only when the
   typed word has six letters or more (Abrechnung, Einzahlung; not Aufwand/wand,
   Beispiel/spiel, Anzug/zug), and never after a head piece of three letters.
3. Right of it is nothing; an inflection ending of the typed word (``e en n s es
   er ern``); or an optional link and then a chain whose last piece is a whole
   list word (four letters or more, or three that are no function word) with an
   optional ending. The last piece is never a stem.
4. A **head piece** is a list word of four letters or more, or of three letters
   when it is not a function word (Rat in Rathaus; never *der*, *mit*); or a
   **stem** of four letters or more: a list noun without its final ``e`` (miet for
   Miete, unless it ends in a doubled consonant: Suppe is no stem in Support), or a
   list verb without ``en``/``n`` (liefer for liefern, wohn for wohnen) unless
   the stem plus ``e`` is itself a list word (suppen is Suppe's plural, not a verb).
5. The spellings ``ae oe ue`` are read as the folded umlaut, but only for a word
   the list does not explain as written (Kuendigungsfrist as Kündigungsfrist).
6. Four refusals, each for a reason in the language. A participle is no compound
   of the ending it ends in: Reisende (reisen + d + e) is not a part of *ende*.
   The few derivational suffixes that are also words (`SUFFIXES`: bar, haft, los,
   schaft, ...) are not a part when they close the word: Milchbar and sichtbar
   cannot be told apart by any list, so both stay by letters only; *tisch* closing
   a -matisch adjective (thematisch) likewise. And a word the list holds as a
   headword of its own, closed by an ending on a typed word of three letters
   (Plantage as plan + tag + e, Banknote as bank + not + e), is that headword,
   not a compound.

What it cannot do, and says by not confirming: a name, a coinage, a word the
list lacks. Those stay in the second pass, *by letters only*, counted and named,
not dropped: a wrong refusal is the cheaper error. The folding costs one more
coincidence: "laut" equals "läut".

The split is memoized per call, so its time is polynomial in the word's length.
"""

from __future__ import annotations

from email_to_disk.index.stop_words import STOP_WORDS

#: The shortest list word or stem that is a head piece without being a non-function 3-letter word.
MINIMUM_PIECE = 4
SHORT_PIECE = 3

#: A token longer than this is no word (the longest compounds are about sixty letters): it is
#: never confirmed, which also keeps the chains' recursion shallow.
MAXIMUM_WORD = 120

#: What may stand between two pieces.
LINKING = ("s", "es", "n", "en", "e", "er")

#: What may close the last piece: the inflection of the whole compound.
ENDINGS = ("e", "en", "n", "s", "es", "er", "ern")

#: A closed-class prefix directly before the typed word counts only when the typed word has at least
#: this many letters: Abrechnung and Einzahlung, but not Aufwand/wand, Beispiel/spiel or Anzug/zug.
PREFIX_MINIMUM = 6

#: Separable verb prefixes: a closed class, accepted directly before the typed word.
PREFIXES = ("ab", "an", "auf", "aus", "bei", "ein", "mit", "nach", "vor", "zu")

#: Derivational suffixes that are also list words: no part of anything when they close a word.
SUFFIXES = frozenset({"bar", "haft", "los", "sam", "schaft", "tum", "ling", "ade"})

#: Words, folded, whose letters cover as a compound of something but are not
#: one: Legende is not leg(en) + ende, Dividende not divid + ende, Etage not
#: e + tage, insgesamt not ins + gesamt. Kept short and by hand: a word added here
#: is never offered as a part of anything, so it is listed by letters only.
DENIED: frozenset[str] = frozenset(
    {"legende", "dividende", "spende", "etage", "insgesamt"}
)

_UMLAUT = (("ae", "a"), ("oe", "o"), ("ue", "u"))
_VOWELS = "aeiou"


def _umlaut(text: str) -> str:
    for spelled, folded in _UMLAUT:
        text = text.replace(spelled, folded)
    return text


#: The shortest verb, in letters, that the end of a participle's base is read as (gehen).
_PARTICIPLE_VERB = 5


def _participle_cut(word: str, lexicon: frozenset[str]) -> int:
    """Where the ``end`` of a present participle starts in ``word`` (reisende: 4); len + 1 for none."""
    for ending in ("", "e", "en", "er", "es", "em"):
        if not word.endswith(ending):
            continue
        base = word[: len(word) - len(ending)]
        if not (base.endswith("end") and len(base) > 5):
            continue
        verb = base[:-1]
        # The verb may close a longer base: alleinerziehend ends in erziehen, a list verb.
        if any(
            verb[start:] in lexicon for start in range(len(verb) - _PARTICIPLE_VERB + 1)
        ):
            return len(base) - 3
    return len(word) + 1


class _Cover:
    """The memoized chains of one list: each text is judged once, however many ways it can be cut."""

    def __init__(self, lexicon: frozenset[str]) -> None:
        self.lexicon = lexicon
        self._heads: dict[str, bool] = {}
        self._chains: dict[tuple[str, int], bool] = {}
        self._lefts: dict[str, bool] = {}
        self._lasts: dict[str, bool] = {}

    def head(self, piece: str) -> bool:
        known = self._heads.get(piece)
        if known is None:
            known = self._heads[piece] = self._is_head(piece)
        return known

    def _is_head(self, piece: str) -> bool:
        lexicon = self.lexicon
        # A prefix is judged as a prefix (the six-letter rule), never as a head piece: "nach" is a list word.
        if len(piece) < SHORT_PIECE or piece in PREFIXES:
            return False
        if piece in lexicon:
            return len(piece) >= MINIMUM_PIECE or piece not in STOP_WORDS
        if len(piece) < MINIMUM_PIECE:
            return False
        if piece + "e" in lexicon and (piece[-1] in _VOWELS or piece[-1] != piece[-2]):
            return True
        # An infinitive, not the plural of a noun in -e: suppen is Suppe's, no verb stem supp.
        if piece + "en" in lexicon and piece + "e" not in lexicon:
            return True
        return piece.endswith(("er", "el")) and piece + "n" in lexicon

    def chain(self, text: str, last_minimum: int = 0) -> bool:
        """Head pieces, each with an optional linking element after it; empty counts.

        ``last_minimum`` is the least length of the last head piece (a link after it does not
        change which piece is last).
        """
        if not text:
            return True
        key = (text, last_minimum)
        known = self._chains.get(key)
        if known is None:
            known = self._chains[key] = self._chain(text, last_minimum)
        return known

    def _chain(self, text: str, last_minimum: int) -> bool:
        for end in range(SHORT_PIECE, len(text) + 1):
            if not self.head(text[:end]):
                continue
            rest = text[end:]
            if rest == "" or rest in LINKING:
                if end >= last_minimum:
                    return True
                continue
            if self.chain(rest, last_minimum):
                return True
            if any(
                rest.startswith(link) and self.chain(rest[len(link) :], last_minimum)
                for link in LINKING
            ):
                return True
        return False

    def left(self, text: str, prefixes: bool) -> bool:
        """What may stand left of the typed word: a chain, then (when ``prefixes``) closed-class prefixes."""
        return self.chain(text) or (prefixes and self._by_prefix(text))

    def _by_prefix(self, text: str) -> bool:
        known = self._lefts.get(text)
        if known is None:
            known = self._lefts[text] = any(
                text.endswith(prefix) and self._before_prefix(text[: -len(prefix)])
                for prefix in PREFIXES
            )
        return known

    def _before_prefix(self, text: str) -> bool:
        """What may stand before a prefix: nothing, another prefix, or a chain not ending in a 3-letter piece."""
        return not text or self.chain(text, MINIMUM_PIECE) or self._by_prefix(text)

    def last(self, text: str) -> bool:
        """Head pieces (links between) closed by a whole list word of four letters and an optional ending."""
        known = self._lasts.get(text)
        if known is None:
            known = self._lasts[text] = self._last(text)
        return known

    def _last(self, text: str) -> bool:
        for ending in ("", *ENDINGS):
            stem = text[: len(text) - len(ending)] if ending else text
            if text.endswith(ending) and stem in self.lexicon and self.head(stem):
                return True
        for end in range(SHORT_PIECE, len(text)):
            if not self.head(text[:end]):
                continue
            rest = text[end:]
            if self.last(rest):
                return True
            if any(
                rest.startswith(link) and self.last(rest[len(link) :])
                for link in LINKING
            ):
                return True
        return False

    def after(self, text: str) -> bool:
        if not text or text in ENDINGS:
            return True
        return self.last(text) or any(
            text.startswith(link) and self.last(text[len(link) :]) for link in LINKING
        )


def _refused(
    word: str, part: str, left: str, right: str, lexicon: frozenset[str]
) -> bool:
    """The occurrence is one of the look-alikes the rule refuses (refusals of the module page, item 6)."""
    closing = right == "" or right in ENDINGS
    if closing and part in SUFFIXES:
        return True
    if closing and part == "tisch" and left.endswith("a"):
        return True
    return right in ENDINGS and len(part) <= SHORT_PIECE and word in lexicon


def is_part(word: str, part: str, lexicon: frozenset[str]) -> bool:
    """Whether the list explains ``word`` as a compound of which ``part`` is one piece. Both folded."""
    if (
        word == part
        or word in DENIED
        or part not in lexicon
        or len(word) > MAXIMUM_WORD
    ):
        return False
    cover = _Cover(lexicon)
    cut = _participle_cut(word, lexicon)
    prefixes = len(part) >= PREFIX_MINIMUM
    start = word.find(part)
    while start != -1:
        left, right = word[:start], word[start + len(part) :]
        if start < cut and not _refused(word, part, left, right, lexicon):
            spelled = (_umlaut(left), _umlaut(right))
            explained = (cover.left(left, prefixes) and cover.after(right)) or (
                spelled != (left, right)
                and cover.left(spelled[0], prefixes)
                and cover.after(spelled[1])
            )
            if explained:
                return True
        start = word.find(part, start + 1)
    return False
