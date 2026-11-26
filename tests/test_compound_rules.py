"""Feature 43, module 1, second pass: the split rule's finer points, on tiny lists written here.

Each test builds the few words it needs: no word list or dictionary data lives in the repository.
"""

from __future__ import annotations

import time

import pytest

from email_to_disk.index import compound


def lex(*words: str) -> frozenset[str]:
    return frozenset(words)


# ---- what the rule must now accept ---------------------------------------------------------------


@pytest.mark.parametrize(
    "word, part, words",
    [
        ("lieferplan", "plan", ("liefern", "plan")),  # a verb stem: liefer(n)
        ("wohnzimmer", "zimmer", ("wohnen", "zimmer")),  # wohn(en)
        ("heizkosten", "kosten", ("heizen", "kosten")),
        (
            "rathaus",
            "haus",
            ("rat", "haus"),
        ),  # a 3-letter head that is a whole list word
        (
            "kuendigungsfrist",
            "frist",
            ("kundigung", "frist"),
        ),  # ae/oe/ue read as the umlaut
        ("buerostuhl", "stuhl", ("buro", "stuhl")),
        (
            "nebenkostenabrechnung",
            "rechnung",
            ("nebenkosten", "rechnung"),
        ),  # ab + rechnung
        (
            "wochenende",
            "ende",
            ("woche", "ende"),
        ),  # a noun in -ende is not a participle
    ],
)
def test_the_finer_rules_accept(word, part, words):
    """id: ADR-0008"""
    assert compound.is_part(word, part, lex(*words))


# ---- what it must refuse ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "word, part, words",
    [
        (
            "bauzahlung",
            "zahlung",
            ("bauen", "zahlung"),
        ),  # a verb stem needs 4 letters: bau(en) is 3
        (
            "derhaus",
            "haus",
            ("der", "haus"),
        ),  # a 3-letter head must not be a function word
        (
            "reisende",
            "ende",
            ("reisen", "ende"),
        ),  # a participle is not a compound of ende
        ("wartende", "ende", ("warten", "ende")),
        ("wandernde", "ende", ("wandern", "ende")),
        ("milchbar", "bar", ("milch", "bar")),  # a suffix look-alike at the end
        ("sichtbar", "bar", ("sicht", "bar")),
        ("ernsthaft", "haft", ("ernst", "haft")),
        ("arbeitslos", "los", ("arbeit", "los")),
        ("freundschaft", "schaft", ("freund", "schaft")),
        ("thematisch", "tisch", ("thema", "tisch")),  # -atisch adjective, not a table
        ("support", "ort", ("suppe", "ort")),  # supp(e): a doubled consonant is no stem
        ("rapport", "ort", ("rappe", "ort")),
        (
            "support",
            "ort",
            ("suppe", "suppen", "ort"),
        ),  # suppen is the plural of Suppe, no verb stem
        ("rapport", "ort", ("rappe", "rappen", "ort")),
        (
            "plantage",
            "tag",
            ("plan", "tag", "plantage"),
        ),  # a headword closed by an ending on a 3-letter word
        ("banknote", "not", ("bank", "not", "banknote")),
        ("fassade", "ade", ("fass", "ade")),  # -ade is a suffix
    ],
)
def test_the_finer_rules_refuse(word, part, words):
    """id: ADR-0008"""
    assert not compound.is_part(word, part, lex(*words))


def test_a_suffix_look_alike_is_a_part_when_it_does_not_end_the_word():
    """id: ADR-0008"""
    assert compound.is_part("barzahlung", "bar", lex("bar", "zahlung"))
    assert compound.is_part(
        "sichtbarkeit", "sicht", lex("sicht", "bar", "keit")
    )  # typed word first
    assert compound.is_part(
        "fristlos", "frist", lex("frist", "los")
    )  # the suffix may follow the typed word


def test_a_plural_of_a_short_typed_word_is_a_part_when_the_list_does_not_hold_the_whole():
    """id: ADR-0008"""
    assert compound.is_part("wochentage", "tag", lex("woche", "tag"))


def test_a_participle_is_refused_only_for_the_typed_word_inside_its_ending():
    """id: ADR-0008"""
    assert compound.is_part("zahlungsende", "ende", lex("zahlung", "ende"))
    assert compound.is_part(
        "warteliste", "liste", lex("warten", "liste")
    )  # wart(en) as a head stem


def test_the_prefix_set_is_closed_and_goes_directly_before_the_typed_word():
    """id: ADR-0008"""
    assert compound.is_part(
        "voraus" + "zahlung", "zahlung", lex("zahlung")
    )  # vor + aus + zahlung, both closed prefixes
    assert compound.is_part("auszahlung", "zahlung", lex("zahlung"))
    assert not compound.is_part("xyzzahlung", "zahlung", lex("zahlung"))


# ---- time ---------------------------------------------------------------------------------------------


def test_an_ambiguous_long_token_is_split_in_polynomial_time():
    """id: ADR-0008"""
    lexicon = lex("aaaa", "aaaaa", "aaaaaa", "ende")
    word = "a" * 100 + "x" + "ende"
    started = time.perf_counter()
    assert not compound.is_part(word, "ende", lexicon)
    assert time.perf_counter() - started < 3.0


def test_an_ambiguous_long_token_with_an_ambiguous_right_side_is_refused_quickly():
    # The right side of the typed word can be cut in exponentially many ways and never closes.
    """id: ADR-0008"""
    lexicon = lex("aaaa", "aaaaa", "aaaaaa", "ende")
    word = "ende" + "a" * 100 + "x"
    started = time.perf_counter()
    assert not compound.is_part(word, "ende", lexicon)
    assert time.perf_counter() - started < 3.0


# ---- finishing round: a prefix needs a long typed word -----------


@pytest.mark.parametrize(
    "word, part, words",
    [
        (
            "aufwand",
            "wand",
            ("wand",),
        ),  # a bare prefix before a short typed word is a coincidence
        ("beispiel", "spiel", ("spiel",)),
        ("vorrat", "rat", ("rat",)),
        ("anzug", "zug", ("zug",)),
        ("abort", "ort", ("ort",)),
        ("abende", "ende", ("ende",)),
        ("einwand", "wand", ("wand",)),
        (
            "giganzahlung",
            "zahlung",
            ("gig", "zahlung"),
        ),  # no prefix after a 3-letter head piece
    ],
)
def test_a_closed_class_prefix_before_a_short_typed_word_is_refused(word, part, words):
    """id: ADR-0008"""
    assert not compound.is_part(word, part, lex(*words))


@pytest.mark.parametrize(
    "word, part, words",
    [
        (
            "abrechnung",
            "rechnung",
            ("rechnung",),
        ),  # six letters or more: the prefix is accepted
        ("einzahlung", "zahlung", ("zahlung",)),
        (
            "hausanzahlung",
            "zahlung",
            ("haus", "zahlung"),
        ),  # after a head piece of four letters
        ("vorabrechnung", "rechnung", ("rechnung",)),  # a prefix after a prefix
    ],
)
def test_a_closed_class_prefix_before_a_long_typed_word_is_accepted(word, part, words):
    """id: ADR-0008"""
    assert compound.is_part(word, part, lex(*words))


def test_a_competing_cover_does_not_refuse_an_occurrence():
    # Measured and left out: refusing every occurrence for which another cover exists (arbeit + s + amt
    # for samt) removed 0.2 of the recall for nothing on precision, because the list holds stag, nerde,
    # kaste and bah beside tag, erde, kasten and bahn. These are known false parts, recorded as limits.
    """id: ADR-0008"""
    assert compound.is_part("geburtstag", "tag", lex("geburt", "tag", "stag"))
    assert compound.is_part("nebenkosten", "kosten", lex("neben", "kosten", "kost"))
    assert compound.is_part(
        "arbeitsamt", "samt", lex("arbeit", "amt", "samt")
    )  # a known false part


# ---- the final re-check's two findings (I1, I2) ----------------------------------------------------


@pytest.mark.parametrize(
    "word, part, words",
    [
        # "nach" is a list word of four letters: it is a prefix here, never a head piece.
        ("nachteil", "teil", ("nach", "teil")),
        ("nachwort", "wort", ("nach", "wort")),
        # A compound participle: the verb closes the base, another piece stands before it.
        ("alleinerziehende", "ende", ("allein", "erziehen", "ende")),
        ("gewerbetreibenden", "ende", ("gewerbe", "treiben", "ende")),
    ],
)
def test_a_short_word_after_nach_and_a_compound_participle_are_refused(
    word, part, words
):
    """id: ADR-0008"""
    assert not compound.is_part(word, part, lex(*words))


def test_a_long_word_after_nach_is_still_a_part():
    """id: ADR-0008"""
    assert compound.is_part("nachzahlung", "zahlung", lex("nach", "zahlung"))
