"""Words that get no second pass: function words, German and English (feature 42, decision 2a).

The second pass (`trigram`) finds a word inside a longer one: "Zahlung" in
"Mietzahlung". For a function word that is noise: "der" lies inside "fordert"
and "geänderten", "und" inside "Kündigungsfrist". A bare word of ``--text``
that is in `STOP_WORDS` is therefore not searched inside longer words; the
word table still finds it as a word, and it is never dropped from the query.

Membership rule: a word is in the list only if it is a function word AND a
reader would not type it in order to find a compound that contains it.
Articles, pronouns, prepositions, conjunctions, auxiliary and modal verb
forms, and common particles and adverbs ("auch", "noch", "nicht", "sehr")
qualify when the second condition holds. Written by hand from general
knowledge of the two languages, not taken from a package.

What does not: a content word, however noisy. "Zahlung", "Frist", "Plan",
"Tag", "Amt", "Zeit" and "Ende" are nouns people search for and stay
searchable inside compounds. So do function-word forms that are also a noun
people look for in compounds: "waren" (Backwaren), "wohl" (Kindeswohl), "soll"
(Sollzinsen), "laut" (Wortlaut; left to the owner). When in doubt, leave a
word out: a missing entry costs a few unrelated hits, a wrong one hides a
compound.

The words are in the table ``[stop_words]`` of each file in
``archive/languages/`` (ADR-0003), written as the languages spell them. `STOP_WORDS`
holds them folded as the index folds (`match_fold`: case, diacritics, ß as ss), so a
comparison is made on the folded form. The fold has a price, accepted: "für"
also stops "fur", "über" also "uber", and "würde" also "wurde" and the noun
"Würde". A transliteration ("fuer", "ueber") is not caught.
"""

from __future__ import annotations

from email_to_disk.archive.language_words import words
from email_to_disk.index.search_fold import match_fold

STOP_WORDS: frozenset[str] = frozenset(
    match_fold(word) for word in words("stop_words", "function_words")
)


def is_stop_word(word: str) -> bool:
    """Whether ``word`` (any case or spelling the table folds alike) is a function word."""
    return match_fold(word) in STOP_WORDS
