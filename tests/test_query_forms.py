"""Feature 43, module 5: ``query --text WORD --forms`` searches the other forms of a word, from a local file.

``search.word_forms`` names a file the owner supplies: one ``lemma<TAB>form`` pair per
line, further columns ignored (the UniMorph shape). The typed word, folded as the index
folds, is looked up as a lemma and as a form; every form of every lemma it belongs to,
and those lemmas, are searched as whole words. Their passages are a list of their own,
each naming the form and its lemma; they are never in the first list and never a hit for
the typed word. Without the flag nothing changes.

No data file of the repository is read: each test writes a tiny file.
"""

from __future__ import annotations

import json
import sqlite3

import pytest

from email_to_disk.index import form_hits, synonym_hits, word_forms
from email_to_disk.index.query_command import run_query
from email_to_disk.index.query_json import render_json
from email_to_disk.index.query_spec import QuerySpec, spec_from_args
from email_to_disk.index.query_text import render_text
from tests.test_passages import mail
from tests.test_query_roles import args
from tests.test_query_text import answer, ask, fts

#: UniMorph-shaped: lemma, form, features. Zahlen has no umlaut twin in its own lines; zählen is
#: another lemma whose folded forms equal zahlen's (zählte / zahlte). Geleitet is a form of two lemmas.
FORMS = (
    "zahlen\tzahlte\tV;IND;PST;1;SG\n"
    "zahlen\tgezahlt\tV.PTCP;PST\n"
    "zahlen\tzahlt\tV;IND;PRS;3;SG\n"
    "zahlen\tzahlen\tV;NFIN\n"
    "zählen\tzählte\tV;IND;PST;1;SG\n"
    "zählen\tgezählt\tV.PTCP;PST\n"
    "leiten\tleitete\n"
    "leiten\tgeleitet\n"
    "leiten\tleitet\n"
    "geleiten\tgeleitet\n"
    "geleiten\tgeleitete\n"
    "geleiten\tleitet\n"
    "tragen\tträgt\tV;IND;PRS;3;SG\n"
    "Haus\tHäuser\tN;NOM;PL\n"
    "Haus\tHauses\tN;GEN;SG\n"
    "auf Rechnung\tx\n"
    "Nord-Süd\tNord-Süden\n"
)

BODIES = {
    "a": "Er zahlte gestern die Miete.\n",
    "b": "Die Rechnung ist gezahlt.\n",
    "c": "Wir wollen zahlen.\n",
    "d": "Man zahlt monatlich.\n",
    "e": "Nichts davon gilt.\n",
    "f": "Sie zahlen und zahlte.\n",
    "g": "Er bezahlte alles.\n",
    "h": "Dort stehen Häuser.\n",
    "i": "Das Haus ist alt.\n",
}


@pytest.fixture
def forms_file(tmp_path_factory) -> str:
    path = tmp_path_factory.mktemp("lists") / "forms.tsv"
    path.write_text(FORMS, encoding="utf-8")
    return str(path)


@pytest.fixture(autouse=True)
def _clear_cache():
    word_forms._cache.clear()
    yield
    word_forms._cache.clear()


def corpus(root, bodies=BODIES) -> None:
    for number, (key, body) in enumerate(bodies.items(), start=1):
        mail(root, f"2018-06-08_09{number:02d}_{key}_{number:04d}", body=body)
    fts(root)


def names(payload: dict) -> list[str]:
    return sorted(unit["path"].split("_")[2] for unit in payload["units"])


def listed(payload: dict, unit_key: str) -> list[dict]:
    return next(
        u["passages"] for u in payload["units"] if u["path"].split("_")[2] == unit_key
    )


def named(passage: dict) -> list[tuple[str, tuple[str, ...], bool]]:
    return [
        (f["form"], tuple(f["lemmas"]), f["is_lemma"]) for f in passage.get("forms", [])
    ]


def by_form(payload: dict) -> set[str]:
    """The units that hold a passage found only by another form."""
    return {
        u["path"].split("_")[2]
        for u in payload["units"]
        if any(p.get("forms") for p in u["passages"])
    }


# ---------------------------------------------------------------------------
# The file
# ---------------------------------------------------------------------------


def test_a_pair_is_the_first_two_tab_columns_and_further_columns_are_ignored():
    """id: ADR-0008"""
    loaded = word_forms.parse("zahlen\tzahlte\tV;IND;PST\textra\tmore\n")

    family = loaded.family("zahlen")
    assert [(m.written, m.lemmas) for m in family] == [("zahlte", ("zahlen",))]


def test_a_bom_and_crlf_line_ends_are_read(tmp_path):
    """id: ADR-0008"""
    path = tmp_path / "forms.tsv"
    path.write_bytes("﻿zahlen\tzahlte\r\nzahlen\tgezahlt\r\n".encode())

    loaded = word_forms.load(str(path))

    assert loaded.usable and loaded.reason == ""
    assert [m.written for m in loaded.family("zahlen")] == ["zahlte", "gezahlt"]


def test_a_line_without_a_tab_an_empty_field_or_a_space_is_skipped_and_counted_when_nothing_is_usable(
    tmp_path,
):
    """id: ADR-0008"""
    path = tmp_path / "forms.tsv"
    path.write_text(
        "zahlen zahlte\n\tzahlte\nzahlen\t\nauf Rechnung\tx\nzahlen\tzahlte x\n",
        encoding="utf-8",
    )

    loaded = word_forms.load(str(path))

    assert not loaded.usable
    assert (
        "no usable lemma and form" in loaded.reason
        and "5 line(s) skipped" in loaded.reason
    )


def test_skipped_lines_are_not_mentioned_where_something_is_usable(tmp_path):
    """id: ADR-0008"""
    path = tmp_path / "forms.tsv"
    path.write_text("junk without a tab\nzahlen\tzahlte\n", encoding="utf-8")

    loaded = word_forms.load(str(path))

    assert loaded.usable and loaded.reason == ""


def test_a_multi_word_or_hyphenated_entry_is_not_a_lemma_or_a_form():
    """id: ADR-0008"""
    loaded = word_forms.parse("auf Rechnung\tx\nNord-Süd\tNord-Süden\nzahlen\tzahlte\n")

    assert loaded.family("rechnung") == [] and loaded.family("nord") == []
    assert [m.written for m in loaded.family("zahlen")] == ["zahlte"]


def test_a_value_with_a_scheme_is_refused_unread(tmp_path):
    """id: ADR-0008"""
    loaded = word_forms.load("https://example.invalid/forms.tsv")

    assert loaded.configured and not loaded.usable and loaded.is_url


def test_a_file_that_is_not_utf8_is_a_note(tmp_path):
    """id: ADR-0008"""
    path = tmp_path / "forms.tsv"
    path.write_bytes("zählen\tzählte\n".encode("latin-1"))

    loaded = word_forms.load(str(path))

    assert not loaded.usable and "is not UTF-8 text" in loaded.reason


def test_a_missing_file_is_a_note():
    """id: ADR-0008"""
    loaded = word_forms.load("/nonexistent/forms.tsv")

    assert not loaded.usable and "is not a readable file" in loaded.reason


def test_the_cap_is_sixty_four_mebibytes_and_a_larger_file_is_refused_with_the_cap_named(
    tmp_path, monkeypatch
):
    """id: ADR-0008"""
    assert word_forms.MAXIMUM_BYTES == 64 * 1024 * 1024
    big = tmp_path / "big.tsv"
    big.write_bytes(b"zahlen\tzahlte\n" * 100_000)  # 1.4 MB
    monkeypatch.setattr(word_forms, "MAXIMUM_BYTES", 1024 * 1024)

    loaded = word_forms.load(str(big))

    assert not loaded.usable
    assert "is larger than 1 MiB" in loaded.reason


def test_a_form_with_two_lemmas_names_both():
    """id: ADR-0008"""
    loaded = word_forms.parse(FORMS)

    members = {m.written: m for m in loaded.family("leiten")}
    assert members["geleitet"].lemmas == ("leiten", "geleiten")
    assert members["leitet"].lemmas == ("leiten", "geleiten")


# ---------------------------------------------------------------------------
# What it finds
# ---------------------------------------------------------------------------


def test_zahlen_finds_a_passage_with_only_zahlte_and_one_with_only_gezahlt_in_a_list_of_its_own(
    tmp_path, forms_file
):
    """id: ADR-0008"""
    corpus(tmp_path)

    text, payload = answer(tmp_path, text="zahlen", word_forms=forms_file, forms=True)

    # a holds only zahlte, b only gezahlt, d only zahlt: found by no earlier list.
    assert {"a", "b", "d"} <= set(names(payload))
    assert named(listed(payload, "a")[0]) == [("zahlte", ("zahlen",), False)]
    assert named(listed(payload, "b")[0]) == [("gezahlt", ("zahlen",), False)]
    assert "  by another form: zahlte (zahlen):" in text
    assert "  by another form: gezahlt (zahlen):" in text
    assert "Er **zahlte** gestern die Miete." in text
    assert "found only by another form: zahlte (zahlen)" in text


def test_the_forms_are_never_in_the_first_list_and_never_counted_as_a_hit_for_the_typed_word(
    tmp_path, forms_file
):
    """id: ADR-0008"""
    corpus(tmp_path)

    _, without = answer(tmp_path, text="zahlen")
    _, payload = answer(tmp_path, text="zahlen", word_forms=forms_file, forms=True)

    assert payload["matched_passages"] == without["matched_passages"]
    assert {"c", "f"} <= set(names(payload))
    # f holds zahlen as well as zahlte: the first list has it, so the forms list does not repeat it.
    assert [named(p) for p in listed(payload, "f")] == [[]]
    assert (
        payload["matched_passages_by_form"] == 3
    )  # zahlte (a), gezahlt (b), zahlt (d)


def test_a_form_is_searched_as_a_whole_word_never_inside_a_longer_one(
    tmp_path, forms_file
):
    """id: ADR-0008"""
    corpus(tmp_path)

    _, payload = answer(tmp_path, text="zahlen", word_forms=forms_file, forms=True)

    assert "g" not in by_form(payload)  # bezahlte holds zahlte inside it


def test_typed_gezahlt_finds_zahlen_and_zahlte_and_names_the_lemma(
    tmp_path, forms_file
):
    """id: ADR-0008"""
    corpus(tmp_path)

    text, payload = answer(tmp_path, text="gezahlt", word_forms=forms_file, forms=True)

    assert named(listed(payload, "c")[0]) == [("zahlen", (), True)]
    assert named(listed(payload, "a")[0]) == [("zahlte", ("zahlen",), False)]
    assert "by another form: zahlen (the lemma):" in text
    assert "by another form: zahlte (zahlen):" in text
    # b holds gezahlt itself: the first list.
    assert named(listed(payload, "b")[0]) == []
    assert (
        "by other forms: zahlen (the lemma), zahlte (zahlen):" in text
    )  # f holds both


def test_a_typed_word_is_looked_up_folded_so_case_does_not_matter(tmp_path, forms_file):
    """id: ADR-0008"""
    corpus(tmp_path)

    _, payload = answer(tmp_path, text="ZAHLEN", word_forms=forms_file, forms=True)

    assert {"a", "b"} <= by_form(payload)


def test_the_forms_are_highlighted_where_they_stand(tmp_path, forms_file):
    """id: ADR-0008"""
    corpus(tmp_path)

    _, payload = answer(tmp_path, text="zahlen", word_forms=forms_file, forms=True)

    passage = listed(payload, "a")[0]
    start, end = passage["highlights"][0]
    assert passage["snippet"][start:end] == "zahlte"


def test_a_form_with_two_lemmas_expands_to_all_of_them_each_named(tmp_path, forms_file):
    """id: ADR-0008"""
    corpus(
        tmp_path,
        {
            "a": "Er leitete es.\n",
            "b": "Er geleitete sie.\n",
            "c": "Es ist geleitet.\n",
            "d": "Er geleiten sie.\n",
            "e": "Sie geleitete.",
        },
    )

    _, payload = answer(tmp_path, text="geleitet", word_forms=forms_file, forms=True)

    # geleitet is a form of leiten and geleiten: both lemmas' families are searched.
    assert named(listed(payload, "a")[0]) == [("leitete", ("leiten",), False)]
    # geleitete starts with the typed word: the first list finds it, so it is not searched again.
    assert named(listed(payload, "b")[0]) == []
    assert payload["forms"]["words"][0]["own_forms"] == 1
    assert named(listed(payload, "d")[0]) == [("geleiten", (), True)]
    word = payload["forms"]["words"][0]
    assert word["lemmas"] == ["leiten", "geleiten"]
    assert "geleitet is a form of 2 lemmas (leiten, geleiten)" in " ".join(
        payload["notes"]
    )


def test_a_form_shared_by_two_lemmas_is_named_with_both(tmp_path, forms_file):
    """id: ADR-0008"""
    corpus(tmp_path, {"a": "Er leitet es.\n"})

    text, payload = answer(tmp_path, text="geleitet", word_forms=forms_file, forms=True)

    assert named(listed(payload, "a")[0]) == [("leitet", ("leiten", "geleiten"), False)]
    assert "by another form: leitet (leiten, geleiten):" in text


# ---------------------------------------------------------------------------
# The umlaut fold
# ---------------------------------------------------------------------------


def test_an_accented_form_the_file_also_spells_plain_is_left_out_and_named(
    tmp_path, forms_file
):
    """id: ADR-0008"""
    corpus(tmp_path, {"a": "Er zahlte laut.\n", "c": "Wir zahlen.\n"})

    _, payload = answer(tmp_path, text="zahlen", word_forms=forms_file, forms=True)

    word = payload["forms"]["words"][0]
    # zählte folds to zahlte, which the file also spells plain (a form of zahlen): not searched under another name.
    assert word["ambiguous"] == ["zählte", "gezählt"]
    assert word["ambiguous_why"] == [
        "the file also spells zahlte",
        "the file also spells gezahlt",
    ]
    note = next(n for n in payload["notes"] if n.startswith("--forms: zahlen"))
    assert "2 forms left out" in note
    assert "zählte (searched as zahlte; the file also spells zahlte)" in note
    assert [s["form"] for s in word["used"]] == ["zahlte"]
    assert named(listed(payload, "a")[0]) == [("zahlte", ("zahlen",), False)]


def test_a_plain_form_whose_twin_the_archive_holds_is_left_out_and_named(
    tmp_path, forms_file
):
    # The file spells zählte and zahlte; this archive holds both, which the index cannot tell apart.
    """id: ADR-0008"""
    corpus(
        tmp_path,
        {"a": "Er zählte laut.\n", "b": "Er zahlte laut.\n", "c": "Wir zahlen.\n"},
    )

    _, payload = answer(tmp_path, text="zahlen", word_forms=forms_file, forms=True)

    assert names(payload) == ["c"]
    word = payload["forms"]["words"][0]
    assert "zahlte" in word["ambiguous"]
    assert (
        word["ambiguous_why"][word["ambiguous"].index("zahlte")]
        == "this archive holds zählte"
    )
    note = next(n for n in payload["notes"] if n.startswith("--forms: zahlen"))
    assert "zahlte (searched as zahlte; this archive holds zählte)" in note


def test_a_plain_form_whose_twin_the_archive_does_not_hold_is_kept(
    tmp_path, forms_file
):
    """id: ADR-0008"""
    corpus(tmp_path, {"b": "Er zahlte laut.\n", "c": "Wir zahlen.\n"})

    _, payload = answer(tmp_path, text="zahlen", word_forms=forms_file, forms=True)

    assert "b" in names(payload)
    assert "zahlte" not in payload["forms"]["words"][0]["ambiguous"]


def test_an_accented_form_the_archive_holds_another_word_under_is_left_out_and_named(
    tmp_path, forms_file
):
    # The file says trägt; the archive also holds "tragt" (ihr tragt): searching tragt would find both.
    """id: ADR-0008"""
    corpus(
        tmp_path,
        {"a": "Ihr tragt es.\n", "b": "Er trägt es.\n", "c": "Wir tragen es.\n"},
    )

    _, payload = answer(tmp_path, text="tragen", word_forms=forms_file, forms=True)

    assert names(payload) == ["c"]
    note = next(n for n in payload["notes"] if n.startswith("--forms: tragen"))
    assert "trägt (searched as tragt; this archive holds tragt)" in note
    word = payload["forms"]["words"][0]
    assert word["ambiguous"] == ["trägt"] and word["ambiguous_why"] == [
        "this archive holds tragt"
    ]


def test_an_accented_form_the_archive_holds_only_in_its_own_spelling_is_kept(
    tmp_path, forms_file
):
    """id: ADR-0008"""
    corpus(tmp_path, {"a": "Er TRÄGT es und trägt es.\n", "b": "Wir tragen es.\n"})

    _, payload = answer(tmp_path, text="tragen", word_forms=forms_file, forms=True)

    assert "a" in names(payload)
    assert named(listed(payload, "a")[0]) == [("trägt", ("tragen",), False)]


def test_a_form_whose_spelling_cannot_be_read_to_the_bound_is_left_out_and_says_so(
    tmp_path, forms_file, monkeypatch
):
    """id: ADR-0008"""
    monkeypatch.setattr(synonym_hits, "SPELLING_SCAN", 1)
    corpus(
        tmp_path,
        {"a": "Er trägt es.\n", "b": "Sie trägt es.\n", "c": "Wir tragen es.\n"},
    )

    _, payload = answer(tmp_path, text="tragen", word_forms=forms_file, forms=True)

    assert names(payload) == ["c"]
    note = next(n for n in payload["notes"] if n.startswith("--forms: tragen"))
    # R2: the reason is its own group with the true reason, not the umlaut heading.
    assert (
        "trägt (held in more than 1 passages)" in note
        and "could not be read to the end" in note
    )


# ---------------------------------------------------------------------------
# Bounds, reasons, notes
# ---------------------------------------------------------------------------


def test_the_family_is_bounded_and_the_output_says_what_the_bound_cut(
    tmp_path, forms_file, monkeypatch
):
    """id: ADR-0008"""
    monkeypatch.setattr(form_hits, "MAXIMUM_FORMS", 1)
    corpus(tmp_path)

    _, payload = answer(tmp_path, text="zahlen", word_forms=forms_file, forms=True)

    word = payload["forms"]["words"][0]
    assert [s["form"] for s in word["used"]] == ["zahlte"]
    assert word["left_out_by_bound"] == ["gezahlt", "zahlt"]
    note = next(n for n in payload["notes"] if n.startswith("--forms: zahlen"))
    assert "the bound of 1 forms per word left out 2: gezahlt, zahlt" in note


def test_no_bound_is_mentioned_where_it_cut_nothing(tmp_path, forms_file):
    """id: ADR-0008"""
    corpus(tmp_path)

    _, payload = answer(tmp_path, text="zahlen", word_forms=forms_file, forms=True)

    assert not any("the bound of" in n for n in payload["notes"])


def test_only_the_forms_the_archive_holds_are_searched_and_the_rest_are_counted(
    tmp_path, forms_file
):
    """id: ADR-0008"""
    corpus(tmp_path, {"a": "Er zahlte.\n"})

    _, payload = answer(tmp_path, text="zahlen", word_forms=forms_file, forms=True)

    word = payload["forms"]["words"][0]
    # zahlte, gezahlt, zahlt, zählte, gezählt: the archive holds zahlte, and zählte folds onto it (N2)
    assert word["in_file"] == 5 and word["searched"] == 1
    assert [s["form"] for s in word["used"]] == ["zahlte"]


def test_a_function_word_a_short_word_and_a_phrase_get_no_forms_and_the_note_says_why(
    tmp_path,
):
    """id: ADR-0008"""
    path = tmp_path / "forms.tsv"
    path.write_text("sein\tist\nsein\tbin\nsein\twar\nHaus\tHauses\n", encoding="utf-8")
    corpus(tmp_path, {"a": "Es ist da.\n"})

    _, payload = answer(
        tmp_path, text='ist "das haus" 4711', word_forms=str(path), forms=True
    )

    words = {w["word"]: w for w in payload["forms"]["words"]}
    assert "function word" in words["ist"]["reason"]
    assert all(w["used"] == [] for w in words.values())
    assert payload["matched_passages_by_form"] == 0


def test_a_word_in_no_lemma_or_form_of_the_file_is_named_with_the_reason(
    tmp_path, forms_file
):
    """id: ADR-0008"""
    corpus(tmp_path)

    _, payload = answer(tmp_path, text="gilt", word_forms=forms_file, forms=True)

    assert any("gilt (in no lemma or form of the file)" in n for n in payload["notes"])
    assert payload["matched_passages_by_form"] == 0


def test_a_form_the_typed_word_already_finds_as_a_prefix_is_not_searched_again(
    tmp_path,
):
    """id: ADR-0008"""
    path = tmp_path / "forms.tsv"
    path.write_text("zahlen\tzahlend\nzahlen\tzahlte\n", encoding="utf-8")
    corpus(tmp_path, {"a": "Er zahlte.\n", "b": "Die zahlende Seite.\n"})

    _, payload = answer(tmp_path, text="zahlen", word_forms=str(path), forms=True)

    word = payload["forms"]["words"][0]
    assert word["own_forms"] == 1 and [s["form"] for s in word["used"]] == ["zahlte"]


# ---------------------------------------------------------------------------
# What stays as it was
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("text", ["zahlen", "gezahlt", "haus", "zahlen miete", "ist"])
def test_without_the_flag_the_output_is_byte_identical_whatever_the_setting(
    tmp_path, forms_file, text
):
    """id: ADR-0008"""
    corpus(tmp_path)

    assert answer(tmp_path, text=text) == answer(
        tmp_path, text=text, word_forms=forms_file
    )
    assert answer(tmp_path, text=text, letters_only=True) == answer(
        tmp_path, text=text, letters_only=True, word_forms=forms_file
    )


def test_without_the_flag_no_form_key_and_no_form_word_appears(tmp_path, forms_file):
    """id: ADR-0008"""
    corpus(tmp_path)

    text, payload = answer(tmp_path, text="zahlen", word_forms=forms_file)

    assert not any("form" in key for key in payload)
    assert not any("form" in key for u in payload["units"] for key in u)
    assert not any(
        "form" in key for u in payload["units"] for p in u["passages"] for key in p
    )
    assert "another form" not in text
    assert names(payload) == ["c", "f"]


@pytest.mark.parametrize("text", ["zahlen", "haus", "zahlen miete"])
def test_the_existing_lists_and_counts_do_not_change_with_the_flag(
    tmp_path, forms_file, text
):
    """id: ADR-0008"""
    corpus(tmp_path)

    _, without = answer(tmp_path, text=text, limit=100, passages=100)
    _, with_flag = answer(
        tmp_path, text=text, limit=100, passages=100, word_forms=forms_file, forms=True
    )

    for key in ("matched_passages", "matched_passages_inside_a_longer_word"):
        assert with_flag.get(key) == without.get(key), (text, key)

    def old(payload):
        return {
            u["path"]: [
                (p["snippet"], p.get("inside_kind", ""))
                for p in u["passages"]
                if not p.get("forms")
            ]
            for u in payload["units"]
        }

    before, after = old(without), old(with_flag)
    assert {path: after[path] for path in before} == before


def test_passages_caps_all_the_lists_together(tmp_path, forms_file):
    """id: ADR-0008"""
    body = (
        "Er zahlte.\n\n"
        + "x " * 700
        + "\n\nSie zahlen es.\n\n"
        + "x " * 700
        + "\n\nEs ist gezahlt.\n"
    )
    corpus(tmp_path, {"a": body})

    _, one = answer(
        tmp_path, text="zahlen", word_forms=forms_file, forms=True, passages=1
    )
    _, six = answer(
        tmp_path, text="zahlen", word_forms=forms_file, forms=True, passages=6
    )

    assert [len(listed(p, "a")) for p in (one, six)] == [1, 3]
    assert [bool(named(x)) for x in listed(six, "a")] == [False, True, True]
    assert one["matched_passages"] == 1 and one["matched_passages_by_form"] == 2


def test_a_second_pass_passage_that_holds_a_form_is_counted_as_listed_above_not_repeated(
    tmp_path,
):
    """id: ADR-0008"""
    path = tmp_path / "forms.tsv"
    path.write_text("Rechnung\tAbrechnung\nRechnung\tRechnungen\n", encoding="utf-8")
    corpus(
        tmp_path,
        {"a": "Die Abrechnung liegt bei.\n", "b": "Die Rechnungen liegen bei.\n"},
    )

    text, payload = answer(tmp_path, text="rechnung", word_forms=str(path), forms=True)

    # Rechnungen is a prefix form: the first list. Abrechnung holds the word inside it: the compound list.
    assert [p.get("inside_kind", "") for p in listed(payload, "a")] in (["part"], [""])
    assert payload["matched_passages_by_form"] == 0
    assert payload["matched_passages_by_form_listed_above"] == 1
    assert "1 passage(s) holding another form are already listed above" in text


def test_counts_are_exact_and_each_form_is_counted_by_the_passages_that_hold_it(
    tmp_path, forms_file
):
    """id: ADR-0008"""
    corpus(tmp_path)

    text, payload = answer(
        tmp_path, text="zahlen", word_forms=forms_file, forms=True, limit=100
    )

    by_word = {
        (p["of"], p["form"]): p["passages"] for p in payload["forms"]["passages"]
    }
    assert by_word == {
        ("zahlen", "zahlte"): 1,
        ("zahlen", "gezahlt"): 1,
        ("zahlen", "zahlt"): 1,
    }
    assert (
        sum(1 for u in payload["units"] for p in u["passages"] if p.get("forms")) == 3
    )
    assert "+ 3 by another form" in text
    assert (
        "By another form, 3 passage(s): zahlte (zahlen) 1, gezahlt (zahlen) 1, zahlt (zahlen) 1."
        in text
    )


def test_the_json_says_where_the_file_is_and_what_was_searched(tmp_path, forms_file):
    """id: ADR-0008"""
    corpus(tmp_path)

    _, payload = answer(tmp_path, text="zahlen", word_forms=forms_file, forms=True)

    report = payload["forms"]
    assert report["searched"] is True
    assert report["word_forms"]["path"] == forms_file or report["word_forms"][
        "path"
    ].endswith("forms.tsv")
    assert len(report["word_forms"]["digest"]) == 64
    assert report["word_forms"]["lemmas"] == 6 and report["word_forms"]["pairs"] > 0
    assert report["bound"] == form_hits.MAXIMUM_FORMS
    unit = next(u for u in payload["units"] if u["path"].split("_")[2] == "a")
    assert unit["found_only_by_form"] == [
        {"form": "zahlte", "lemmas": ["zahlen"], "is_lemma": False}
    ]
    first = next(u for u in payload["units"] if u["path"].split("_")[2] == "c")
    assert first["found_only_by_form"] == []


def test_the_text_output_of_a_run_with_the_flag_is_the_json_s_story(
    tmp_path, forms_file
):
    """id: ADR-0008"""
    corpus(tmp_path)
    kwargs = {"text": "zahlen", "word_forms": forms_file, "forms": True}

    result = ask(tmp_path, **kwargs)
    spec = QuerySpec(**kwargs)

    assert (
        result.expansions["form"].matched
        == render_json(result, spec)["matched_passages_by_form"]
        == 3
    )
    assert "3 by another form" in render_text(result, spec)


def test_units_found_only_by_a_form_follow_every_unit_the_word_itself_found(
    tmp_path, forms_file
):
    """id: ADR-0008"""
    corpus(tmp_path)

    result = ask(tmp_path, text="zahlen", word_forms=forms_file, forms=True, limit=100)

    order = [u.path.split("_")[2] for u in result.units]
    assert set(order[:2]) == {"c", "f"}


def test_a_quoted_copy_that_holds_a_form_is_hidden_and_counted(tmp_path, forms_file):
    """id: ADR-0008"""
    from datetime import datetime

    from tests.test_passages import ANNA, RALF, SUMMER

    mail(
        tmp_path,
        "2018-06-07_1000_orig_0001",
        body="Die Miete ist gezahlt.\n",
        sender=ANNA,
        to=RALF,
        sent=datetime(2018, 6, 7, 10, 0, tzinfo=SUMMER),
        message_id="original",
    )
    mail(
        tmp_path,
        "2018-06-08_0900_reply_0002",
        body="Erledigt.\n\nAm Donnerstag, dem 07.06.2018 um 10:00 schrieb\nAnna Schmidt <anna@example.test>:\n> Die Miete ist gezahlt.\n",
        replies_to="original",
    )
    fts(tmp_path)

    text, payload = answer(tmp_path, text="zahlen", word_forms=forms_file, forms=True)

    assert payload["forms"]["passage_copies_hidden"] == 1
    assert "1 passage(s) holding another form are quoted copies" in text
    assert "--with-quoted-copies shows them" in text


# ---------------------------------------------------------------------------
# Together with the other flags
# ---------------------------------------------------------------------------

SYNONYMS = "Haus;Gebäude\nZahlen;Entrichten\n"


def test_with_synonyms_and_letters_only_neither_list_changes_the_other(
    tmp_path, forms_file
):
    """id: ADR-0008"""
    words = tmp_path / "syn.txt"
    words.write_text(SYNONYMS, encoding="utf-8")
    bodies = {
        **BODIES,
        "j": "Das Gebäude steht.\n",
        "k": "Er will entrichten und hat gezahlt.\n",
    }
    corpus(tmp_path, bodies)
    common = {"text": "zahlen", "word_list": str(words), "limit": 100, "passages": 100}

    _, forms_only = answer(tmp_path, **common, word_forms=forms_file, forms=True)
    _, syn_only = answer(tmp_path, **common, synonyms=True)
    _, letters_only = answer(tmp_path, **common, letters_only=True)
    _, both = answer(
        tmp_path,
        **common,
        word_forms=forms_file,
        forms=True,
        synonyms=True,
        letters_only=True,
    )

    def lists(payload, key):
        return sorted(
            (u["path"], p["snippet"])
            for u in payload["units"]
            for p in u["passages"]
            if p.get(key)
        )

    assert lists(both, "forms") == lists(forms_only, "forms") != []
    assert lists(both, "synonyms") == lists(syn_only, "synonyms") != []
    assert both["matched_passages_by_form"] == forms_only["matched_passages_by_form"]
    assert (
        both["matched_passages_by_synonym"] == syn_only["matched_passages_by_synonym"]
    )
    assert (
        both["matched_passages_inside_a_longer_word"]
        == letters_only["matched_passages_inside_a_longer_word"]
    )


# ---------------------------------------------------------------------------
# What it will not do, and says so
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "value, phrase",
    [
        ("", "no word forms file is set (search.word_forms)"),
        ("MISSING", "is not a readable file"),
        ("https://example.invalid/forms.tsv", "never a URL"),
    ],
)
def test_without_a_usable_file_the_flag_adds_one_note_and_nothing_else(
    tmp_path, value, phrase
):
    """id: ADR-0008"""
    corpus(tmp_path)
    value = str(tmp_path / "missing.tsv") if value == "MISSING" else value

    _, without = answer(tmp_path, text="zahlen", word_forms=value)
    _, with_flag = answer(tmp_path, text="zahlen", word_forms=value, forms=True)

    extra = [n for n in with_flag["notes"] if n not in without["notes"]]
    assert len(extra) == 1 and extra[0].startswith("--forms:") and phrase in extra[0]
    assert "so no other form was added" in extra[0]
    assert names(with_flag) == names(without)
    assert with_flag["matched_passages"] == without["matched_passages"]


def test_a_file_the_size_cap_refuses_says_the_cap_in_the_note(tmp_path, monkeypatch):
    """id: ADR-0008"""
    big = tmp_path / "big.tsv"
    big.write_bytes(b"zahlen\tzahlte\n" * 100_000)
    monkeypatch.setattr(word_forms, "MAXIMUM_BYTES", 1024 * 1024)
    corpus(tmp_path)

    _, payload = answer(tmp_path, text="zahlen", word_forms=str(big), forms=True)

    [note] = [n for n in payload["notes"] if n.startswith("--forms:")]
    assert "is larger than 1 MiB" in note and "so no other form was added" in note


def test_the_flag_without_text_says_it_was_ignored(tmp_path, forms_file):
    """id: ADR-0008"""
    corpus(tmp_path)

    result = ask(tmp_path, kinds=("deadline",), forms=True, word_forms=forms_file)

    assert any("--forms" in n and "without --text" in n for n in result.notes)


def test_a_query_with_roles_keeps_the_form_passages_to_the_same_filters(
    tmp_path, forms_file
):
    """id: ADR-0008"""
    corpus(tmp_path)

    _, payload = answer(
        tmp_path,
        text="zahlen",
        word_forms=forms_file,
        forms=True,
        said_by=("Nobody Atall",),
    )

    assert payload["matched_passages_by_form"] == 0


# ---------------------------------------------------------------------------
# The flag, the setting and the index version
# ---------------------------------------------------------------------------


def test_the_flag_is_read_from_the_command_and_not_saved(
    tmp_path, settings_for, forms_file, capsys
):
    """id: ADR-0008"""
    assert spec_from_args(args(text="zahlen", forms=True)).forms is True
    assert spec_from_args(args(text="zahlen")).forms is False

    corpus(tmp_path)
    settings = settings_for(tmp_path, **{"search.word_forms": forms_file})
    run_query(settings, args(text="zahlen", save_as="zahlungen", forms=True))
    capsys.readouterr()
    stored = json.loads((tmp_path / "queries.json").read_text(encoding="utf-8"))
    assert "forms" not in stored["queries"]["zahlungen"]
    assert not any("word_forms" in key for key in stored["queries"]["zahlungen"])

    run_query(settings, args(load_name="zahlungen", json=True))
    assert "forms" not in json.loads(capsys.readouterr().out)
    run_query(settings, args(load_name="zahlungen", json=True, forms=True))
    again = json.loads(capsys.readouterr().out)
    assert again["matched_passages_by_form"] == 3


def test_the_file_is_the_operator_s_setting_never_a_question_s(
    tmp_path, settings_for, forms_file, capsys
):
    """id: ADR-0008"""
    corpus(tmp_path)

    run_query(settings_for(tmp_path), args(text="zahlen", json=True, forms=True))

    notes = json.loads(capsys.readouterr().out)["notes"]
    assert any("no word forms file is set (search.word_forms)" in n for n in notes)


def test_the_command_has_the_flag_and_its_help_names_the_setting():
    """id: ADR-0008"""
    from email_to_disk.cli import build_parser

    parsed = build_parser().parse_args(["query", "--text", "zahlen", "--forms"])

    assert parsed.forms is True
    assert build_parser().parse_args(["query", "--text", "zahlen"]).forms is False
    help_text = build_parser().format_help()
    assert "query" in help_text
    query_help = next(
        action
        for action in build_parser()
        ._subparsers._group_actions[0]
        .choices["query"]
        ._actions
        if action.dest == "forms"
    ).help
    assert "search.word_forms" in query_help


def test_the_setting_is_read_from_config_json_and_defaults_to_none(
    tmp_path, settings_for
):
    """id: ADR-0008"""
    assert settings_for(tmp_path).search.word_forms == ""
    assert (
        settings_for(
            tmp_path, **{"search.word_forms": "/lists/forms.tsv"}
        ).search.word_forms
        == "/lists/forms.tsv"
    )


def test_the_workshop_cannot_be_asked_for_forms_and_a_request_names_no_file(
    tmp_path, settings_for, forms_file
):
    """id: ADR-0008"""
    from email_to_disk.serve.http import dispatch
    from tests.test_serve import _req

    corpus(tmp_path)
    settings = settings_for(tmp_path, **{"search.word_forms": forms_file})

    body = json.loads(
        dispatch(
            tmp_path,
            _req(
                "POST",
                "/api/query",
                {"text": "zahlen", "forms": True, "word_forms": "/etc/passwd"},
            ),
            settings=settings,
        ).body
    )

    assert "forms" not in body and "matched_passages_by_form" not in body


def test_the_index_is_version_twenty_one_and_an_index_at_nineteen_is_asked_to_be_rebuilt(
    tmp_path, capsys
):
    """id: ADR-0008"""
    from email_to_disk.index.query_command import open_index
    from email_to_disk.index.schema import INDEX_VERSION, index_path

    corpus(tmp_path)
    assert INDEX_VERSION == 21
    conn = sqlite3.connect(index_path(tmp_path))
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 21
    conn.execute("PRAGMA user_version = 19")
    conn.commit()
    conn.close()

    assert open_index(tmp_path) is None
    out = capsys.readouterr().out
    assert (
        "index version 19" in out
        and "this is version 21" in out
        and "Rebuild it:  corpus index" in out
    )


# ---------------------------------------------------------------------------
# Independent check of module 5 (F1 to F6)
# ---------------------------------------------------------------------------


def test_f1_a_form_with_no_twin_in_the_file_is_left_out_where_this_archive_holds_its_umlaut_twin(
    tmp_path,
):
    # UniMorph deu has no zählen: zahlte has no twin in the file, yet this archive holds zählte.
    """id: ADR-0008"""
    path = tmp_path / "forms.tsv"
    path.write_text("zahlen\tzahlte\nzahlen\tgezahlt\n", encoding="utf-8")
    corpus(
        tmp_path,
        {
            "c": "Wir zahlen.\n",
            "d": "Sie zählte die Stimmen.\n",
            "b": "Es ist gezahlt.\n",
        },
    )

    _, payload = answer(tmp_path, text="zahlen", word_forms=str(path), forms=True)

    word = payload["forms"]["words"][0]
    assert "zahlte" in word["ambiguous"]
    assert (
        word["ambiguous_why"][word["ambiguous"].index("zahlte")]
        == "this archive holds zählte"
    )
    assert "d" not in names(payload)
    assert "b" in names(payload)


def test_f2_an_accented_typed_word_gets_its_own_lemma_and_a_plain_one_does_not_get_the_umlaut_lemma(
    tmp_path, forms_file
):
    """id: ADR-0008"""
    corpus(
        tmp_path,
        {
            "c": "Wir zahlen.\n",
            "d": "Er zählte.\n",
            "e": "Es ist gezahlt.\n",
            "f": "Man zahlt.\n",
        },
    )

    _, accented = answer(tmp_path, text="zählte", word_forms=forms_file, forms=True)
    _, plain = answer(tmp_path, text="zahlte", word_forms=forms_file, forms=True)

    word = accented["forms"]["words"][0]
    assert word["lemmas"] == ["zählen"]
    assert all("zahlen" not in f["lemmas"] for f in word["used"])
    assert not (by_form(accented) & {"c", "e", "f"})
    assert word["same_fold_where"] == "list" and word["same_fold_as"] == ["zahlte"]
    assert any("zählte is searched as zahlte" in n for n in accented["notes"])
    assert "zahlen" in plain["forms"]["words"][0]["lemmas"]


def test_f2_a_plain_typed_word_the_file_only_spells_with_an_umlaut_is_still_looked_up_by_its_fold():
    """id: ADR-0008"""
    loaded = word_forms.parse("zählen\tzählte\n")

    assert [w for _, w in loaded.lookup("zahlte").lemmas] == ["zählen"]
    assert loaded.lookup("zahlte", exact="zahlte").lemmas
    assert loaded.lookup("zählte", exact="zählte").lemmas
    assert (
        not word_forms.parse("zahlen\tzahlte\n").lookup("zahlte", exact="zählte").lemmas
    )


def test_f3_a_passage_in_the_synonym_list_and_the_forms_list_is_said_to_be_in_both_and_counted_once_in_the_honesty_counts(
    tmp_path, forms_file
):
    """id: ADR-0008"""
    from tests.test_passages import sidecar

    words = tmp_path / "syn.txt"
    words.write_text("Zahlen;Begleichen\n", encoding="utf-8")
    corpus(tmp_path, {"c": "Wir wollen zahlen.\n", "b": "Es ist gezahlt.\n"})
    # A passage with no known speaker (a document's sentence) that holds a synonym and a form.
    unit = mail(
        tmp_path, "2018-06-08_0990_m_0099", body="Anbei.\n", attachments=("brief.pdf",)
    )
    (unit / "brief.pdf").write_bytes(b"%PDF")
    sidecar(unit, "brief.pdf", "Wir begleichen, was gezahlt ist.\n")
    fts(tmp_path)
    common = {
        "text": "zahlen",
        "word_list": str(words),
        "word_forms": forms_file,
        "limit": 100,
        "passages": 100,
    }

    text, both = answer(tmp_path, **common, forms=True, synonyms=True)
    _, forms_only = answer(tmp_path, **common, forms=True)
    _, syn_only = answer(tmp_path, **common, synonyms=True)

    assert (
        both["matched_passages_by_synonym"]
        == syn_only["matched_passages_by_synonym"]
        == 1
    )
    assert (
        both["matched_passages_by_form"] == forms_only["matched_passages_by_form"] == 2
    )
    assert both["matched_passages_in_synonym_and_form_lists"] == 1
    assert "1 of them in both the synonym list and the forms list" in text
    assert "matched_passages_in_synonym_and_form_lists" not in forms_only
    assert (
        forms_only["passages_speaker_unknown"]
        == syn_only["passages_speaker_unknown"]
        == 1
    )
    assert both["passages_speaker_unknown"] == 1


def test_f6_the_help_names_the_bound_from_the_code_not_a_second_copy(monkeypatch):
    """id: ADR-0008"""
    from email_to_disk.cli import build_parser

    monkeypatch.setattr(form_hits, "MAXIMUM_FORMS", 7)
    help_text = next(
        action
        for action in build_parser()
        ._subparsers._group_actions[0]
        .choices["query"]
        ._actions
        if action.dest == "forms"
    ).help

    assert "at most 7 per word" in help_text


def test_f4_a_lemma_is_named_as_the_file_spells_it_as_a_lemma_not_as_a_plural_noun_form():
    """id: ADR-0008"""
    loaded = word_forms.parse(
        "Zahl\tZahlen\tN;NOM;PL\nzahlen\tzahlte\nzahlen\tgezahlt\n"
    )

    members = {m.written: m for m in loaded.family("zahlen")}
    assert members["zahlte"].lemmas == ("zahlen",)
    assert members["gezahlt"].lemmas == ("zahlen",)
    assert [w for _, w in loaded.lookup("zahlen").lemmas] == ["zahlen", "Zahl"]


# ---------------------------------------------------------------------------
# Second independent check (R1 to R3)
# ---------------------------------------------------------------------------

#: The shape of the real UniMorph deu file: the noun Zahlen (capitalised) comes before the verb zahlen.
UNIMORPH_SHAPE = "Zahlen\tZahlens\nZahl\tZahlen\nzahlen\tgezahlt\n"


def test_r1_each_form_names_the_lemma_spelling_written_on_its_own_line():
    """id: ADR-0008"""
    loaded = word_forms.parse(UNIMORPH_SHAPE)

    members = {m.written: m for m in loaded.family("zahlen")}
    assert members["gezahlt"].lemmas == ("zahlen",)
    assert members["Zahlens"].lemmas == ("Zahlen",)


def test_r1_lemmas_that_differ_only_by_case_are_two_names_but_one_lookup():
    """id: ADR-0008"""
    loaded = word_forms.parse(UNIMORPH_SHAPE)

    assert [w for _, w in loaded.lookup("zahlen").lemmas] == [
        "Zahlen",
        "zahlen",
        "Zahl",
    ]
    assert [w for _, w in loaded.lookup("gezahlt").lemmas] == ["zahlen"]
    assert label_of(loaded, "zahlen", "gezahlt") == "gezahlt (zahlen)"


def label_of(loaded, typed, form):
    member = next(m for m in loaded.family(typed) if m.written == form)
    return form_hits.label(member.written, member.lemmas, member.is_lemma)


def test_r1_the_output_names_gezahlt_with_the_verb_and_zahlens_with_the_noun(tmp_path):
    """id: ADR-0008"""
    path = tmp_path / "forms.tsv"
    path.write_text(UNIMORPH_SHAPE + "Zahlen\tZahlern\n", encoding="utf-8")
    corpus(
        tmp_path,
        {
            "c": "Wir wollen zahlen.\n",
            "b": "Es ist gezahlt.\n",
            "d": "Den Zahlern wegen.\n",
        },
    )

    _, payload = answer(tmp_path, text="zahlen", word_forms=str(path), forms=True)

    forms = {f["form"]: f["lemmas"] for f in payload["forms"]["words"][0]["used"]}
    assert forms["gezahlt"] == ["zahlen"]
    assert forms["Zahlern"] == ["Zahlen"]


def forms_for_gehen() -> tuple[str, list[str]]:
    # No a, o, u or ss in any of them: no other spelling can fold onto them.
    forms = [
        "gehe",
        "gehst",
        "geht",
        "gehen",
        "ging",
        "gingst",
        "gingen",
        "gingt",
        "gehet",
        "gehest",
        "ginge",
        "gingest",
    ]
    return "".join(f"gehen\t{f}\n" for f in forms), forms


def test_r2_forms_that_cannot_have_an_umlaut_twin_are_searched_without_a_scan_and_spend_no_budget(
    tmp_path,
):
    # 1900 units each holding 12 forms of gehen: scanning each form would spend the 20000-passage budget.
    """id: ADR-0008"""
    text, forms = forms_for_gehen()
    path = tmp_path / "forms.tsv"
    path.write_text(text, encoding="utf-8")
    body = "Wir wollen gehen. " + " ".join(forms) + "\n"
    corpus(tmp_path, {f"u{n}": body for n in range(1900)})

    _, payload = answer(
        tmp_path, text="gehen", word_forms=str(path), forms=True, limit=5
    )

    word = payload["forms"]["words"][0]
    assert word["ambiguous"] == [] and word["unchecked"] == []
    assert sorted(f["form"] for f in word["used"]) == sorted(set(forms) - {"gehen"})


def test_r2_the_letters_that_make_a_scan_needed_come_from_the_fold():
    """id: ADR-0008"""
    assert set(form_hits.TWIN_LETTERS) == {"a", "o", "u", "ss"}
    assert form_hits.may_have_twin("zahlte", "zahlte") and form_hits.may_have_twin(
        "strasse", "straße"
    )
    assert not form_hits.may_have_twin("gingen", "gingen")
    assert form_hits.may_have_twin("bebe", "bébé")


def test_r2_a_scan_that_cannot_finish_leaves_the_form_out_under_its_true_reason_in_a_group_of_its_own(
    tmp_path, forms_file, monkeypatch
):
    """id: ADR-0008"""
    monkeypatch.setattr(synonym_hits, "SPELLING_SCAN", 1)
    corpus(
        tmp_path,
        {"a": "Er zahlte es.\n", "b": "Sie zahlte es.\n", "c": "Wir zahlen es.\n"},
    )

    _, payload = answer(tmp_path, text="zahlen", word_forms=forms_file, forms=True)

    word = payload["forms"]["words"][0]
    assert "zahlte" in word["unchecked"] and "zahlte" not in word["ambiguous"]
    assert (
        word["unchecked_why"][word["unchecked"].index("zahlte")]
        == "held in more than 1 passages"
    )
    note = next(n for n in payload["notes"] if n.startswith("--forms: zahlen"))
    assert (
        "could not be read to the end" in note
        and "zahlte (held in more than 1 passages)" in note
    )
    assert (
        "folds accents and umlauts" not in note.split("could not be read to the end")[1]
    )


def test_r2_a_spent_reading_budget_is_named_as_that(tmp_path, forms_file, monkeypatch):
    """id: ADR-0008"""
    monkeypatch.setattr(synonym_hits, "SPELLING_BUDGET", 0)
    corpus(tmp_path, {"a": "Er zahlte es.\n", "c": "Wir zahlen es.\n"})

    _, payload = answer(tmp_path, text="zahlen", word_forms=forms_file, forms=True)

    word = payload["forms"]["words"][0]
    assert "zahlte" in word["unchecked"]
    assert "reading budget" in word["unchecked_why"][word["unchecked"].index("zahlte")]


def test_r3_a_plain_typed_word_is_not_said_to_be_a_form_of_a_lemma_the_file_does_not_list_it_under(
    tmp_path,
):
    """id: ADR-0008"""
    path = tmp_path / "forms.tsv"
    path.write_text(
        "Zahlen\tZahlens\nZahl\tZahlen\nzahlen\tgezahlt\nzählen\tgezählt\n",
        encoding="utf-8",
    )
    corpus(tmp_path, {"c": "Wir wollen zahlen.\n"})

    _, payload = answer(tmp_path, text="zahlen", word_forms=str(path), forms=True)

    note = next(n for n in payload["notes"] if n.startswith("--forms: zahlen"))
    standing = note.split(" The index's fold")[0]
    assert "zählen" not in standing.lower() and "Zahlen, zahlen, Zahl" in standing
    assert "The index's fold of zahlen also reaches the lemma zählen" in note
    assert payload["forms"]["words"][0]["lemmas_by_fold"] == ["zählen"]


# ---------------------------------------------------------------------------
# Third independent check (F1 to F3)
# ---------------------------------------------------------------------------

#: The shape of the real file: a capitalised noun lemma beside a lowercase verb form of the same letters.
STAND = "Stand\tStandes\nStand\tStände\nstehen\tstand\nstehen\tstehe\n"


def test_f1_a_form_is_named_by_the_spelling_its_own_line_writes_and_the_case_twin_is_named():
    """id: ADR-0008"""
    loaded = word_forms.parse(STAND)

    members = {m.written: m for m in loaded.family("stehen")}
    assert sorted(members) == ["stand", "stehe"]
    assert loaded.case_twins(members["stand"]) == ("Stand",)
    assert loaded.case_twins(members["stehe"]) == ()
    assert label_of(loaded, "stehen", "stand") == "stand (stehen)"


def test_f1_a_lemma_is_not_given_the_lemma_of_a_form_the_file_spells_with_another_case():
    """id: ADR-0008"""
    loaded = word_forms.parse("Zahl\tZahlen\nzahlen\tzahl\nzahlen\tzahlte\n")

    members = {m.written: m for m in loaded.family("zahlte")}
    assert sorted(members) == ["zahl", "zahlen"]
    assert label_of(loaded, "zahlte", "zahlen") == "zahlen (the lemma)"
    assert label_of(loaded, "zahlte", "zahl") == "zahl (zahlen)"
    assert loaded.case_twins(members["zahlen"]) == ("Zahlen",)


def test_f1_a_form_the_file_also_spells_with_another_case_is_left_out_and_named(
    tmp_path,
):
    """id: ADR-0008"""
    path = tmp_path / "forms.tsv"
    path.write_text(STAND, encoding="utf-8")
    corpus(
        tmp_path,
        {
            "a": "Der Stand der Dinge ist unklar.\n",
            "b": "Ich stehe hier.\n",
            "c": "Wir wollen stehen.\n",
        },
    )

    _, payload = answer(tmp_path, text="stehen", word_forms=str(path), forms=True)

    assert by_form(payload) == {"b"}
    word = payload["forms"]["words"][0]
    assert word["ambiguous"] == ["stand"] and word["ambiguous_why"] == [
        "the file also spells Stand"
    ]
    assert [f["form"] for f in word["used"]] == ["stehe"]
    note = next(n for n in payload["notes"] if n.startswith("--forms: stehen"))
    assert "stand (searched as stand; the file also spells Stand)" in note
    assert "case" in note.split("left out")[1].split(":")[0]


def test_f2_a_unit_found_by_a_synonym_and_by_another_form_is_not_said_to_be_found_only_by_either(
    tmp_path,
):
    """id: ADR-0008"""
    words = tmp_path / "syn.txt"
    words.write_text("zahlen;begleichen\n", encoding="utf-8")
    path = tmp_path / "forms.tsv"
    path.write_text("begleichen\tbeglich\n", encoding="utf-8")
    corpus(
        tmp_path,
        {
            "a": "Er beglich alles, wir zahlen morgen.\n",
            "b": "Er beglich alles.\n",
            "c": "Wir wollen begleichen.\n",
        },
    )

    text, payload = answer(
        tmp_path,
        text="begleichen",
        word_list=str(words),
        word_forms=str(path),
        synonyms=True,
        forms=True,
    )

    assert "found only by a synonym:" not in text.split("_a_")[1].split("_b_")[0]
    both = next(
        line
        for line in text.splitlines()
        if "found only by a synonym and by another form" in line
    )
    assert "zahlen for begleichen" in both and "beglich (begleichen)" in both
    # A unit found by one of them alone keeps the plain line.
    assert "found only by another form: beglich (begleichen)" in text
    unit = next(u for u in payload["units"] if "_a_" in u["path"])
    assert unit["found_only_by_synonym"] and unit["found_only_by_form"]


def test_f3_a_word_with_one_lemma_of_its_own_is_not_said_to_search_the_family_of_each_lemma(
    tmp_path,
):
    """id: ADR-0008"""
    path = tmp_path / "forms.tsv"
    path.write_text("fahren\tfuhr\nFähre\tFähren\n", encoding="utf-8")
    corpus(tmp_path, {"c": "Wir wollen fahren.\n"})

    _, payload = answer(tmp_path, text="fahren", word_forms=str(path), forms=True)

    note = next(n for n in payload["notes"] if n.startswith("--forms: fahren"))
    assert "the lemma fahren" in note and "the family of each lemma" not in note
    assert payload["forms"]["words"][0]["lemmas_by_fold"] == ["Fähre"]


# ---------------------------------------------------------------------------
# Fourth check: N1 to N3
# ---------------------------------------------------------------------------


def test_n1_a_sz_collision_only_the_archive_holds_is_left_out_and_named(tmp_path):
    """id: ADR-0008"""
    path = tmp_path / "forms.tsv"
    path.write_text("Strass\tStrasse\nStrass\tStrasses\n", encoding="utf-8")
    corpus(
        tmp_path,
        {
            "a": "Die Straße ist gesperrt.\n",
            "b": "Der Strass glitzert.\n",
            "c": "Die Strasse glitzern, sagt er.\n",
        },
    )

    text, payload = answer(tmp_path, text="Strasses", word_forms=str(path), forms=True)

    word = payload["forms"]["words"][0]
    assert "Strasse" in word["ambiguous"]
    assert (
        word["ambiguous_why"][word["ambiguous"].index("Strasse")]
        == "this archive holds Straße"
    )
    assert "a" not in by_form(payload)
    assert "by another form: Strasse" not in text


def test_n1_the_synonym_path_still_treats_sz_and_ss_as_one_word():
    # The shared helper keeps wave 140's reading unless the caller asks for the strict one.
    """id: ADR-0008"""
    import inspect

    parameter = inspect.signature(synonym_hits._archive_other).parameters["keep_eszett"]
    assert parameter.default is False


def test_n2_forms_the_archive_holds_but_the_run_left_out_are_counted_as_held(
    tmp_path, forms_file
):
    # zahlte is held with its twin zählte, and the file spells zählte: both held, none searched.
    """id: ADR-0008"""
    corpus(
        tmp_path,
        {"a": "Er zählte laut.\n", "b": "Er zahlte laut.\n", "c": "Wir zahlen.\n"},
    )

    _, payload = answer(tmp_path, text="zahlen", word_forms=forms_file, forms=True)

    word = payload["forms"]["words"][0]
    assert word["in_archive"] == 2 and word["searched"] == 0
    note = next(n for n in payload["notes"] if n.startswith("--forms: zahlen"))
    assert "none of them in this archive" not in note
    assert "2 of them in this archive, 0 searched" in note


def test_n2_in_archive_is_held_and_searched_is_the_forms_actually_searched(
    tmp_path, forms_file
):
    """id: ADR-0008"""
    corpus(tmp_path, {"a": "Er zahlte.\n"})

    _, payload = answer(tmp_path, text="zahlen", word_forms=forms_file, forms=True)

    word = payload["forms"]["words"][0]
    assert word["in_file"] == 5 and word["in_archive"] == 2 and word["searched"] == 1
    note = next(n for n in payload["notes"] if n.startswith("--forms: zahlen"))
    assert "2 of them in this archive, 1 searched" in note


def test_n3_a_lemma_listed_under_the_sz_twin_is_not_the_typed_words_own(tmp_path):
    """id: ADR-0008"""
    path = tmp_path / "forms.tsv"
    path.write_text(
        "misshandeln\tmisshandelte\nmißhandeln\tmißhandelte\n", encoding="utf-8"
    )
    corpus(tmp_path, {"c": "Wir wollen misshandeln.\n"})

    _, payload = answer(tmp_path, text="misshandelte", word_forms=str(path), forms=True)

    word = payload["forms"]["words"][0]
    note = next(n for n in payload["notes"] if n.startswith("--forms: misshandelte"))
    assert "a form of 1 lemma (misshandeln)" in note
    assert word["lemmas_by_fold"] == ["mißhandeln"]
    assert (
        "reaches the lemma mißhandeln" in note
        or "also reaches the lemma mißhandeln" in note
    )


def test_n3_a_word_spelled_with_the_sz_only_by_the_fold_is_not_a_lemma_of_it(tmp_path):
    """id: ADR-0008"""
    path = tmp_path / "forms.tsv"
    path.write_text("Straße\tStraßen\nStrass\tStrasse\n", encoding="utf-8")
    corpus(tmp_path, {"c": "Die Straßen sind leer.\n"})

    _, payload = answer(tmp_path, text="strasse", word_forms=str(path), forms=True)

    note = next(n for n in payload["notes"] if n.startswith("--forms: strasse"))
    assert "a form of 1 lemma (Strass)" in note and "both a lemma" not in note
    assert payload["forms"]["words"][0]["lemmas_by_fold"] == ["Straße"]


# ---------------------------------------------------------------------------
# Fifth check: V1
# ---------------------------------------------------------------------------


def test_v1_a_typed_sz_is_held_to_its_own_spelling_and_said_to_be_searched_as_its_fold(
    tmp_path,
):
    """id: ADR-0008"""
    path = tmp_path / "forms.tsv"
    path.write_text(
        "Straße\tStraßen\nStrass\tStrasse\nStrass\tStrasses\n", encoding="utf-8"
    )
    corpus(
        tmp_path,
        {
            "a": "Der Strass glitzert.\n",
            "b": "Die Straßen sind nass.\n",
            "c": "Die Straße ist gesperrt.\n",
        },
    )

    text, payload = answer(tmp_path, text="Straße", word_forms=str(path), forms=True)

    word = payload["forms"]["words"][0]
    # The rhinestone lemma is the ss twin's, not the typed word's: no family of it is searched.
    assert "Strass" not in [form["form"] for form in word["used"]]
    assert "by another form: Strass" not in text and "Strass (the lemma)" not in text
    assert word["searched_as"] == "strasse" and "Strasse" in word["same_fold_as"]
    assert any(
        n.startswith("--forms: Straße is searched as strasse") for n in payload["notes"]
    )


# ---------------------------------------------------------------------------
# Sixth check: W1, W3
# ---------------------------------------------------------------------------


def _sz_pair_file(tmp_path):
    path = tmp_path / "forms.tsv"
    path.write_text(
        "misshandeln\tmisshandelte\nmißhandeln\tmißhandelt\n", encoding="utf-8"
    )
    corpus(
        tmp_path, {"a": "Er misshandelte niemanden.\n", "b": "Sie wurde mißhandelt.\n"}
    )
    return str(path)


def test_w1_a_typed_sz_takes_forms_only_from_the_lines_of_its_own_lemma_spelling(
    tmp_path,
):
    """id: ADR-0008"""
    path = _sz_pair_file(tmp_path)

    _, payload = answer(tmp_path, text="mißhandeln", word_forms=path, forms=True)

    word = payload["forms"]["words"][0]
    assert [form["form"] for form in word["used"]] == ["mißhandelt"]
    assert word["lemmas_by_fold"] == ["misshandeln"]
    assert "misshandelte" not in json.dumps(payload["units"], ensure_ascii=False)


def test_w1_a_plain_typed_word_still_stands_for_its_fold(tmp_path):
    """id: ADR-0008"""
    path = _sz_pair_file(tmp_path)

    _, payload = answer(tmp_path, text="misshandeln", word_forms=path, forms=True)

    word = payload["forms"]["words"][0]
    assert sorted(form["form"] for form in word["used"]) == [
        "misshandelte",
        "mißhandelt",
    ]


def test_w3_the_note_for_a_typed_sz_says_the_index_folds_sz_and_synonyms_say_what_they_did(
    tmp_path,
):
    """id: ADR-0008"""
    path = _sz_pair_file(tmp_path)

    _, payload = answer(tmp_path, text="mißhandeln", word_forms=path, forms=True)

    note = next(
        n
        for n in payload["notes"]
        if n.startswith("--forms: mißhandeln is searched as")
    )
    assert "(the index folds accents, umlauts and ß)" in note
    assert "(the index folds accents and umlauts)" not in note


# ---------------------------------------------------------------------------
# Seventh check: W1 and W3 residuals, the naming of a ß word's forms
# ---------------------------------------------------------------------------


def test_w1_a_typed_sz_with_an_umlaut_is_held_to_its_own_lemma_spelling_too(tmp_path):
    """id: ADR-0008"""
    path = tmp_path / "forms.tsv"
    path.write_text("grüßen\tgrüßte\ngrüssen\tgegrüsst\n", encoding="utf-8")
    corpus(tmp_path, {"a": "Er hat gegrüsst.\n", "b": "Sie grüßte.\n"})

    _, payload = answer(tmp_path, text="grüßen", word_forms=str(path), forms=True)

    word = payload["forms"]["words"][0]
    assert [form["form"] for form in word["used"]] == ["grüßte"]
    assert word["lemmas_by_fold"] == ["grüssen"]
    note = next(n for n in payload["notes"] if n.startswith("--forms: grüßen is"))
    assert "2 lemmas" not in note


def test_w3_a_capital_sz_is_a_sz_word_in_the_note_too(tmp_path):
    """id: ADR-0008"""
    path = tmp_path / "forms.tsv"
    path.write_text("Straße\tStraßen\nStrass\tStrasse\n", encoding="utf-8")
    corpus(tmp_path, {"c": "Die Straßen sind leer.\n"})

    _, payload = answer(tmp_path, text="STRAẞE", word_forms=str(path), forms=True)

    note = next(
        n for n in payload["notes"] if n.startswith("--forms: STRAẞE is searched as")
    )
    assert "(the index folds accents, umlauts and ß)" in note


def test_a_form_of_a_typed_sz_word_is_named_by_the_spelling_its_own_line_writes(
    tmp_path,
):
    """id: ADR-0008"""
    path = tmp_path / "forms.tsv"
    path.write_text("abbeissen\tabzubeissen\nabbeißen\tabzubeißen\n", encoding="utf-8")
    corpus(tmp_path, {"a": "Er will abzubeißen.\n"})

    _, payload = answer(tmp_path, text="abbeißen", word_forms=str(path), forms=True)

    word = payload["forms"]["words"][0]
    assert word["ambiguous"] == ["abzubeißen"]
    assert word["ambiguous_why"] == ["the file also spells abzubeissen"]
    note = next(n for n in payload["notes"] if n.startswith("--forms: abbeißen is"))
    assert "abzubeißen (searched as abzubeissen" in note
    assert "the index folds case, accents, umlauts and ß" in note


def test_a_plain_typed_word_whose_form_collides_only_through_sz_is_given_that_reason(
    tmp_path,
):
    """id: ADR-0008"""
    path = tmp_path / "forms.tsv"
    path.write_text(
        "misshandeln\tmisshandelte\nmißhandeln\tmißhandelt\n", encoding="utf-8"
    )
    corpus(
        tmp_path, {"a": "Er misshandelte niemanden.\n", "b": "Sie wurde mißhandelt.\n"}
    )

    _, payload = answer(tmp_path, text="misshandelte", word_forms=str(path), forms=True)

    note = next(n for n in payload["notes"] if "left out" in n)
    assert "the file also spells mißhandeln" in note
    assert "the index folds case, accents, umlauts and ß" in note


# ---------------------------------------------------------------------------
# The fold wording names ß for an upper-case ẞ and for any colliding spelling
# ---------------------------------------------------------------------------


def _left_out_note(payload: dict, typed: str) -> str:
    return next(n for n in payload["notes"] if n.startswith(f"--forms: {typed} "))


def test_a1_an_upper_case_eszett_in_the_archive_is_named_as_the_sz_fold(tmp_path):
    """id: ADR-0008"""
    path = tmp_path / "forms.tsv"
    path.write_text("misshandeln\tmisshandelte\n", encoding="utf-8")
    corpus(
        tmp_path,
        {"a": "Er misshandelte niemanden.\n", "b": "ER MIẞHANDELTE NIEMANDEN.\n"},
    )

    _, payload = answer(tmp_path, text="misshandeln", word_forms=str(path), forms=True)

    note = _left_out_note(payload, "misshandeln")
    assert "left out, because the index folds case, accents, umlauts and ß" in note


def test_a1_an_upper_case_eszett_in_the_file_is_named_as_the_sz_fold(tmp_path):
    """id: ADR-0008"""
    path = tmp_path / "forms.tsv"
    path.write_text(
        "misshandeln\tmisshandelte\nMIẞHANDELN\tMIẞHANDELTE\n", encoding="utf-8"
    )
    corpus(tmp_path, {"a": "Er misshandelte niemanden.\n"})

    _, payload = answer(tmp_path, text="misshandeln", word_forms=str(path), forms=True)

    note = _left_out_note(payload, "misshandeln")
    assert "left out, because the index folds case, accents, umlauts and ß" in note


def test_a2_the_fold_wording_names_sz_when_a_later_colliding_spelling_has_one(tmp_path):
    """id: ADR-0008"""
    path = tmp_path / "forms.tsv"
    path.write_text(
        "grüssen\tgrüsse\ngrussen\tgrusse\ngrüßen\tgrüße\n", encoding="utf-8"
    )
    corpus(tmp_path, {"a": "Viele grüsse.\n"})

    _, payload = answer(tmp_path, text="grüssen", word_forms=str(path), forms=True)

    word = payload["forms"]["words"][0]
    assert "grüsse" in word["ambiguous"]
    note = _left_out_note(payload, "grüssen")
    assert "left out, because the index folds case, accents, umlauts and ß" in note


def test_a2_a_collision_without_sz_keeps_the_wording_without_it(tmp_path, forms_file):
    """id: ADR-0008"""
    corpus(tmp_path, {"a": "Er zahlte laut.\n", "c": "Wir zahlen.\n"})

    _, payload = answer(tmp_path, text="zahlen", word_forms=forms_file, forms=True)

    note = _left_out_note(payload, "zahlen")
    assert "because the index folds case, accents and umlauts and a search" in note


def test_haus_finds_haeuser_by_its_fold_and_gezahlt_needs_the_forms_file(
    tmp_path, forms_file
):
    """A changed vowel is found by the fold; another changed stem only by the owner's forms file.

    "Häuser" folds to "hauser", so the prefix "haus" finds it with no file.
    "gezahlt" does not start with "zahlen", so only `--forms` finds it.

    id: ADR-0008
    """
    corpus(tmp_path)

    _, haus = answer(tmp_path, text="Haus")
    _, zahlen = answer(tmp_path, text="zahlen")
    _, with_forms = answer(tmp_path, text="zahlen", word_forms=forms_file, forms=True)

    assert {"h", "i"} <= set(names(haus))
    assert "b" not in names(zahlen)
    assert named(listed(with_forms, "b")[0]) == [("gezahlt", ("zahlen",), False)]
