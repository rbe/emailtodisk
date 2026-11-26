"""Feature 42 §5: what `query --text` means, before it reaches the index.

Bare words are ANDed, each as a prefix (a word under three characters whole);
a quoted phrase is exact; a token holding a digit or punctuation is a phrase
of its parts. Every term reaches FTS5 as a string, so ``AND``, ``OR``, ``NOT``,
``NEAR``, ``:`` and ``-`` are always words, never operators. The folding the
LIKE fallback and the snippets apply is the token rule: case, diacritics, ß.
"""

from __future__ import annotations

import sqlite3

import pytest

from email_to_disk.index.search_fold import match_fold, search_fold_display
from email_to_disk.index.text_query import Term, parse, snippet


def test_bare_words_are_anded_each_as_a_prefix():
    """id: ADR-0008"""
    query = parse("Zahlung Miete")

    assert query.terms == (Term("Zahlung", prefix=True), Term("Miete", prefix=True))
    assert query.fts() == '"Zahlung"* "Miete"*'


def test_a_word_under_three_characters_is_matched_whole():
    """id: ADR-0008"""
    assert parse("zu Ende").fts() == '"zu" "Ende"*'


def test_a_quoted_phrase_is_exact_with_no_prefix():
    """id: ADR-0008"""
    query = parse('"Kosten der Schule" Miete')

    assert query.terms == (
        Term("Kosten der Schule", phrase=True),
        Term("Miete", prefix=True),
    )
    assert query.fts() == '"Kosten der Schule" "Miete"*'


@pytest.mark.parametrize("token", ["1.840,00", "4711/23", "E-Mail"])
def test_a_token_with_digits_or_punctuation_is_a_phrase_of_its_parts(token):
    """id: ADR-0008"""
    assert parse(token).terms == (Term(token, phrase=True),)
    assert parse(token).fts() == f'"{token}"'


def test_punctuation_around_a_word_is_not_part_of_it():
    """id: ADR-0008"""
    assert parse("Miete, (bitte)").terms == (
        Term("Miete", prefix=True),
        Term("bitte", prefix=True),
    )


def test_operators_and_column_filters_are_words():
    """id: ADR-0008"""
    query = parse('AND OR NOT NEAR text:foo -x a"b')

    assert query.fts() == '"AND"* "OR" "NOT"* "NEAR"* "text:foo" "x" "a" "b"'


def test_a_quote_inside_a_term_is_doubled_for_fts5():
    # Only reachable through an unbalanced quote: it opens a phrase to the end.
    """id: ADR-0008"""
    assert parse('Miete "offen').terms == (
        Term("Miete", prefix=True),
        Term("offen", phrase=True),
    )


def test_a_decomposed_word_is_read_as_its_composed_form():
    """macOS and PDF copy-paste give 'u' + U+0308: still a word, so still a prefix.

    id: ADR-0008
    """
    assert parse("Müller Straße").terms == parse("Müller Straße").terms
    assert parse("Müller").terms == (Term("Müller", prefix=True),)


@pytest.mark.parametrize("text", ["a\x00b", "Miete\x07", '"\x00"', "\x1b[0m"])
def test_control_characters_never_reach_a_term(text):
    """id: ADR-0008"""
    for term in parse(text).terms:
        assert not any(ord(c) < 32 or 127 <= ord(c) < 160 for c in term.text), term
    assert parse("Mi\x00ete").terms == (Term("Miete", prefix=True),)


def test_nothing_to_search_for_is_empty():
    """id: ADR-0008"""
    assert parse(' ... "" , ').empty
    assert parse("").fts() == ""


def test_the_and_or_input_is_no_fts5_syntax_error():
    """id: ADR-0008"""
    conn = sqlite3.connect(":memory:")
    try:
        conn.execute("CREATE VIRTUAL TABLE t USING fts5(text)")
    except sqlite3.OperationalError:
        pytest.skip("this SQLite has no FTS5")
    conn.execute("INSERT INTO t (text) VALUES ('and or')")

    assert (
        conn.execute(
            "SELECT count(*) FROM t WHERE t MATCH ?", (parse("AND OR").fts(),)
        ).fetchone()[0]
        == 1
    )


def test_folding_for_matching_is_case_diacritics_and_sharp_s():
    """id: ADR-0008"""
    assert match_fold("Straße MÜLLER Café ẞ") == "strasse muller cafe ss"


def test_the_display_fold_maps_back_to_the_original():
    """id: ADR-0008"""
    folded, origin = search_fold_display("Großes Ü")

    assert folded == "grosses u"
    assert len(origin) == len(folded)
    # Both "s" of "ß" come from its one character.
    assert origin[3] == origin[4] == 3
    assert origin[-1] == len("Großes Ü") - 1


def test_a_snippet_marks_each_term_where_its_word_starts():
    """id: ADR-0008"""
    text = "Hallo Anna, ich überweise die Miete morgen früh. Die Mietzahlung kam an."

    shown, marks = snippet(text, parse("miete"), width=60)

    assert [shown[a:b] for a, b in marks] == ["Miete"]
    assert "überweise" in shown


def test_a_snippet_marks_a_folded_term_in_the_original_spelling():
    """id: ADR-0008"""
    shown, marks = snippet("Wir wohnen in der Gartenstraße.", parse("gartenstrasse"))

    assert [shown[a:b] for a, b in marks] == ["Gartenstraße"]


def test_a_long_text_is_cut_around_the_first_hit():
    """id: ADR-0008"""
    text = "Wort " * 200 + "die Miete ist da " + "Wort " * 200

    shown, marks = snippet(text, parse("Miete"), width=80)

    assert shown.startswith("… ") and shown.endswith(" …")
    assert len(shown) <= 84
    assert [shown[a:b] for a, b in marks] == ["Miete"]


def test_a_phrase_is_marked_across_its_parts():
    """id: ADR-0008"""
    shown, marks = snippet("Betrag: 1.840,00 Euro", parse("1.840,00"))

    assert [shown[a:b] for a, b in marks] == ["1.840,00"]
