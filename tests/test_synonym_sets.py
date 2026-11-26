"""Feature 43, module 4: the synonym sets of the owner's word list, read only when asked for.

An OpenThesaurus text line is one set of synonyms, terms divided by ``;``,
tags in parentheses. ``synonym_sets.lookup`` finds the sets that hold a typed
word, in the file's own order, without folding the whole file singly. The
word list's `load` does not read sets at all: a run that does not ask for
synonyms pays nothing for them. No data file lives in the repository: each test
writes its own lines.
"""

from __future__ import annotations

import pytest

from email_to_disk.index import synonym_sets, word_list

TEXT = """\
# OpenThesaurus test lines, written by hand
Rechnung;Abrechnung;Faktura (veraltet);Zeche
Ansatz;Rechnung;Kalkulation;auf Rechnung;Nord-Süd
Ende;Schluß;Abschluss;Wurstzipfel
Muße;Ruhe;Schlüssel
Haus
Café;Kaffeehaus
"""


def found(word: str, text: str = TEXT):
    return synonym_sets.lookup(text, [word])[word]


def test_a_word_in_two_sets_has_the_union_of_their_synonyms_in_file_order():
    """id: ADR-0008"""
    sets = found("rechnung")

    assert sets.sets == 2
    assert [folded for folded, _ in sets.synonyms] == [
        "abrechnung",
        "faktura",
        "zeche",
        "ansatz",
        "kalkulation",
    ]
    # Each is spelled as the file spells it, its tag gone.
    assert dict(sets.synonyms)["faktura"] == "Faktura"
    assert dict(sets.synonyms)["ansatz"] == "Ansatz"


def test_a_multi_word_and_a_hyphenated_term_are_left_out_and_counted():
    """id: ADR-0008"""
    sets = found("rechnung")

    assert sets.left_out == 2  # "auf Rechnung" and "Nord-Süd"
    assert not any(" " in word or "-" in word for _, word in sets.synonyms)


def test_the_typed_word_is_found_as_the_index_folds_it():
    # The list spells Schluß and Muße; a typed word is read as it is spelled, ß and ss alike.
    """id: ADR-0008"""
    folded_member = synonym_sets.lookup(TEXT, ["schluss", "musse"])

    assert [w for w, _ in folded_member["schluss"].synonyms] == [
        "ende",
        "abschluss",
        "wurstzipfel",
    ]
    # Schlüssel folds onto no other term of the list, so it is searched (it is no longer left out).
    assert [w for w, _ in folded_member["musse"].synonyms] == ["ruhe", "schlussel"]
    assert folded_member["musse"].ambiguous == ()


def test_a_word_in_no_set_and_a_word_alone_on_its_line_have_none():
    # A line of one term is no set of synonyms.
    """id: ADR-0008"""
    assert found("haus").sets == 0 and found("haus").synonyms == ()
    unknown = found("tisch")
    assert unknown.sets == 0 and unknown.synonyms == ()


def test_the_word_itself_is_never_its_own_synonym():
    """id: ADR-0008"""
    assert "rechnung" not in [w for w, _ in found("rechnung").synonyms]


def test_a_list_with_no_semicolon_holds_no_sets():
    """id: ADR-0008"""
    assert synonym_sets.has_sets(TEXT)
    assert not synonym_sets.has_sets("Haus\nZahlung\n# a;b in a comment only\n")
    assert not synonym_sets.has_sets("")


def test_crlf_cr_and_a_bom_are_read_like_lf():
    """id: ADR-0008"""
    text = "﻿# c\r\nRechnung;Faktura\rEnde;Schluss\r\n"

    assert [w for w, _ in found("rechnung", text).synonyms] == ["faktura"]
    assert [w for w, _ in found("ende", text).synonyms] == ["schluss"]


def test_a_term_shorter_than_the_list_words_is_no_synonym():
    # A two-letter term is no word of this list (`word_list.MINIMUM_WORD`).
    """id: ADR-0008"""
    assert found("rechnung", "Rechnung;Re;Faktura\n").synonyms == (
        ("faktura", "Faktura"),
    )


def test_load_does_not_read_the_sets(tmp_path, monkeypatch):
    # A run that does not ask for synonyms pays nothing for them.
    """id: ADR-0008"""

    def forbidden(*_a, **_k):
        raise AssertionError("the load must not read synonym sets")

    monkeypatch.setattr(synonym_sets, "lookup", forbidden)
    monkeypatch.setattr(synonym_sets, "has_sets", forbidden)
    path = tmp_path / "words.txt"
    path.write_text(TEXT, encoding="utf-8")

    loaded = word_list.load(str(path))

    assert loaded.usable and loaded.text == TEXT.replace("\r", "")


def test_a_refused_or_missing_list_holds_no_text(tmp_path):
    """id: ADR-0008"""
    assert word_list.load("").text == ""
    assert word_list.load(str(tmp_path / "missing.txt")).text == ""


def test_the_text_is_not_part_of_what_a_list_is_compared_or_shown_by(tmp_path):
    """id: ADR-0008"""
    path = tmp_path / "words.txt"
    path.write_text(TEXT, encoding="utf-8")
    loaded = word_list.load(str(path))

    assert "Rechnung;Abrechnung" not in repr(loaded)


@pytest.mark.parametrize("line", ["Rechnung;Faktura (a;b)", "Rechnung;(ugs.);Faktura"])
def test_a_tag_is_no_term_and_never_a_synonym(line):
    # A parenthesis may hold a semicolon; what stays of a bare tag is nothing.
    """id: ADR-0008"""
    words = [w for w, _ in found("rechnung", line + "\n").synonyms]

    assert "ugs" not in words and "a" not in words and "b" not in words


# ---------------------------------------------------------------------------
# The index folds Zählung and Zahlung into one word; the list does not
# ---------------------------------------------------------------------------

COLLISION = "Ansatz;Rechnung;Zählung\nZahlung;Bezahlung;Entrichtung\n"


def test_a_synonym_the_index_cannot_tell_from_another_word_is_left_out_and_named():
    """id: ADR-0008"""
    sets = found("rechnung", COLLISION)

    assert [written for _, written in sets.synonyms] == ["Ansatz"]
    assert sets.ambiguous == ("Zählung",)


def test_a_typed_word_is_a_member_of_the_sets_that_spell_it_alike_not_of_those_that_fold_alike():
    """id: ADR-0008"""
    zahlung = found("zahlung", COLLISION)
    zaehlung = found("zählung", COLLISION)

    assert zahlung.sets == 1
    assert [written for _, written in zahlung.synonyms] == ["Bezahlung", "Entrichtung"]
    assert zaehlung.sets == 1
    assert [written for _, written in zaehlung.synonyms] == ["Ansatz", "Rechnung"]


# ---------------------------------------------------------------------------
# An accented synonym is left out only if its fold is another term of the list
# ---------------------------------------------------------------------------


def test_an_accented_synonym_that_no_other_list_term_folds_onto_is_kept():
    """id: ADR-0008"""
    sets = found("rechnung", "Rechnung;Kalkül;Zählung\nVertrag;Übereinkunft\n")

    assert sets.synonyms == (("kalkul", "Kalkül"), ("zahlung", "Zählung"))
    assert sets.ambiguous == ()


def test_only_the_synonym_whose_fold_is_another_term_of_the_list_is_left_out_and_names_it():
    """id: ADR-0008"""
    sets = found("rechnung", "Rechnung;Kalkül;Zählung\nZahlung;Bezahlung\n")

    assert [written for _, written in sets.synonyms] == ["Kalkül"]
    assert sets.ambiguous == ("Zählung",)
    assert sets.collides_with == (("Zählung", "Zahlung"),)


def test_a_term_that_only_differs_in_case_or_eszett_is_not_another_spelling():
    """id: ADR-0008"""
    sets = found("rechnung", "Rechnung;Straße;Müll\nStrasse;Mull\n")

    # Straße/Strasse are one word to the index and to the list; Müll/Mull are not.
    assert [written for _, written in sets.synonyms] == ["Straße"]
    assert sets.ambiguous == ("Müll",)


def test_spellings_of_a_fold_lists_every_single_word_term_that_folds_to_it():
    """id: ADR-0008"""
    text = "Zahlung;Zählung (veraltet)\nBezahlung;zahlung;Zahlung\nauf Zählung;Nord-Zahlung\n"

    assert synonym_sets.spellings(text, ["zahlung", "nope"]) == {
        "zahlung": ("Zahlung", "Zählung"),
        "nope": (),
    }
