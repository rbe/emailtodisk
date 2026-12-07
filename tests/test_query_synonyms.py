"""Feature 43, module 4: ``query --text WORD --synonyms`` searches the word's synonyms from the word list.

The synonyms come only from the local file named by ``search.word_list`` (an
OpenThesaurus line is one set, terms divided by ``;``). They are searched as a
whole word and its prefix forms, exactly as the first list matches, never inside
a longer word. Their passages are a list of their own that names which synonym
of which typed word was found; a passage an earlier list holds is not repeated,
and the earlier lists do not change. Without the flag nothing changes.

Nothing here reads a data file of the repository: each test writes a tiny list.
"""

from __future__ import annotations

import json
import sqlite3

import pytest

from email_to_disk.index import synonym_hits, trigram
from email_to_disk.index.query_command import run_query
from email_to_disk.index.query_json import render_json
from email_to_disk.index.query_spec import QuerySpec, spec_from_args
from email_to_disk.index.query_text import render_text
from tests.test_passages import mail
from tests.test_query_roles import args
from tests.test_query_text import answer, ask, fts
from tests.test_query_word_list import BODIES as COMPOUND_BODIES
from tests.test_query_word_list import LIST as COMPOUND_LIST

#: Synonym sets, written by hand. Rechnung is in two sets (two senses); "auf Rechnung" is a
#: multi-word term; Und and Ei have sets but are a function word and a two-letter word.
LIST = (
    COMPOUND_LIST.replace("Ende;Schluss\n", "Ende;Schluss;Wurstzipfel\n").replace(
        "Miete;Mietzins\n", "Miete;Mietzins;Pacht\n"
    )
    + """\
Rechnung;Abrechnung;Faktura (veraltet);Zeche
Ansatz;Rechnung;Kalkulation;auf Rechnung
Haus;Gebäude
Rand;am Rande
Und;Sowie
Ei;Eizelle
"""
)

BODIES = {
    "a": "Die Abrechnung liegt bei.\n",
    "b": "Bitte die Faktura prüfen.\n",
    "c": "Die Rechnung ist da.\n",
    "d": "Die Rechnung und die Faktura sind da.\n",
    "e": "Die Kalkulation ist fertig.\n",
    "f": "Am Schluss kam nichts.\n",
    "g": "Das Wurstzipfel gab es.\n",
    "h": "Ein Schlusssatz folgt.\n",
    "i": "Der Mauerschluss hielt.\n",
    "j": "Die Zeche ist offen.\n",
    "k": "Die Faktura und die Pacht sind da.\n",
    "l": "Die Rechnung und die Pacht sind da.\n",
    "m": "Es geht sowie weiter.\n",
}


@pytest.fixture
def listing(tmp_path_factory) -> str:
    path = tmp_path_factory.mktemp("lists") / "words.txt"
    path.write_text(LIST, encoding="utf-8")
    return str(path)


@pytest.fixture(autouse=True)
def _needs_trigram(request):
    if not trigram.has_trigram(sqlite3.connect(":memory:")):
        pytest.skip("this SQLite has no trigram tokenizer")


def corpus(root, bodies=BODIES) -> None:
    for number, (key, body) in enumerate(bodies.items(), start=1):
        mail(root, f"2018-06-08_09{number:02d}_{key}_{number:04d}", body=body)
    fts(root)


def names(payload: dict) -> list[str]:
    """The unit folders shown, by their letter (the mail's key)."""
    return sorted(unit["path"].split("_")[2] for unit in payload["units"])


def listed(payload: dict, unit_key: str) -> list[dict]:
    return next(
        u["passages"] for u in payload["units"] if u["path"].split("_")[2] == unit_key
    )


def pairs(passage: dict) -> list[tuple[str, str]]:
    return [(p["of"], p["synonym"]) for p in passage.get("synonyms", [])]


# ---------------------------------------------------------------------------
# What it finds
# ---------------------------------------------------------------------------


def test_a_synonym_that_holds_no_typed_letters_is_found_in_a_list_of_its_own_with_the_word_named(
    tmp_path, listing
):
    """id: ADR-0008"""
    corpus(tmp_path)

    text, payload = answer(tmp_path, text="rechnung", word_list=listing, synonyms=True)

    # b holds only "Faktura", e only "Kalkulation", j only "Zeche": found by no earlier list.
    assert {"b", "e", "j"} <= set(names(payload))
    assert pairs(listed(payload, "b")[0]) == [("rechnung", "Faktura")]
    assert pairs(listed(payload, "e")[0]) == [("rechnung", "Kalkulation")]
    assert pairs(listed(payload, "j")[0]) == [("rechnung", "Zeche")]
    assert "  by a synonym, Faktura for rechnung:" in text
    assert "Bitte die **Faktura** prüfen." in text
    assert "found only by a synonym: Faktura for rechnung" in text


def test_a_unit_found_only_by_a_synonym_says_so_in_json_too(tmp_path, listing):
    """id: ADR-0008"""
    corpus(tmp_path)

    _, payload = answer(tmp_path, text="rechnung", word_list=listing, synonyms=True)

    unit = next(u for u in payload["units"] if u["path"].split("_")[2] == "b")
    assert unit["found_only_by_synonym"] == [{"of": "rechnung", "synonym": "Faktura"}]
    first = next(u for u in payload["units"] if u["path"].split("_")[2] == "c")
    assert first["found_only_by_synonym"] == []


def test_abrechnung_is_found_in_its_own_list_where_no_earlier_list_holds_it(
    tmp_path, listing, monkeypatch
):
    """The page's acceptance: Rechnung finds a passage holding only "Abrechnung", the word named.

    id: ADR-0008
    """
    corpus(tmp_path)
    # An index without the trigram table has no second pass, so no earlier list holds Abrechnung.
    monkeypatch.setattr(trigram, "mode", lambda conn: None)

    text, payload = answer(tmp_path, text="rechnung", word_list=listing, synonyms=True)

    assert pairs(listed(payload, "a")[0]) == [("rechnung", "Abrechnung")]
    assert "by a synonym, Abrechnung for rechnung:" in text
    assert (
        payload["matched_passages_by_synonym"] == 5
    )  # Abrechnung, Faktura x2 (b, k), Kalkulation, Zeche
    assert payload["matched_passages_by_synonym_listed_above"] == 0


def test_with_the_second_pass_abrechnung_is_already_listed_above_and_is_counted_not_repeated(
    tmp_path, listing
):
    """id: ADR-0008"""
    corpus(tmp_path)

    text, payload = answer(tmp_path, text="rechnung", word_list=listing, synonyms=True)

    # Abrechnung holds "rechnung" inside: the compound list has it, so the synonym list does not repeat it.
    only_a = listed(payload, "a")
    assert [p["inside_kind"] for p in only_a] == ["part"]
    assert pairs(only_a[0]) == []
    assert (
        payload["matched_passages_by_synonym"] == 4
    )  # Faktura x2 (b, k), Kalkulation, Zeche
    assert payload["matched_passages_by_synonym_listed_above"] == 1  # Abrechnung
    assert (
        "1 more passage(s) holding a synonym are already listed above, in the list of words found inside longer words, and not repeated."
        in text
    )


def test_a_passage_the_first_list_holds_is_not_repeated_even_if_it_holds_a_synonym(
    tmp_path, listing
):
    """id: ADR-0008"""
    corpus(tmp_path)

    _, payload = answer(tmp_path, text="rechnung", word_list=listing, synonyms=True)

    both = listed(payload, "d")  # "Die Rechnung und die Faktura"
    assert (
        len(both) == 1 and not both[0]["inside_a_longer_word"] and pairs(both[0]) == []
    )
    assert payload["matched_passages_by_synonym"] == 4


def test_counts_are_exact_and_each_synonym_is_counted_by_the_passages_that_hold_it(
    tmp_path, listing
):
    """id: ADR-0008"""
    corpus(tmp_path)

    text, payload = answer(
        tmp_path, text="rechnung", word_list=listing, synonyms=True, limit=100
    )

    by_word = {
        (p["of"], p["synonym"]): p["passages"] for p in payload["synonyms"]["passages"]
    }
    assert by_word == {
        ("rechnung", "Faktura"): 2,
        ("rechnung", "Kalkulation"): 1,
        ("rechnung", "Zeche"): 1,
    }
    shown = sum(1 for u in payload["units"] for p in u["passages"] if p.get("synonyms"))
    assert shown == payload["matched_passages_by_synonym"] == 4
    assert "+ 4 by a synonym" in text
    assert (
        "By a synonym, 4 passage(s): Faktura (for rechnung) 2, Zeche (for rechnung) 1, Kalkulation (for rechnung) 1."
        in text
    )


def test_a_synonym_is_matched_as_a_whole_word_or_by_its_prefix_never_inside_a_longer_word(
    tmp_path, listing
):
    """id: ADR-0008"""
    corpus(tmp_path)

    _, payload = answer(tmp_path, text="ende", word_list=listing, synonyms=True)

    found = {
        u["path"].split("_")[2]
        for u in payload["units"]
        if any(pairs(p) for p in u["passages"])
    }
    # Schluss as a word (f) and as a prefix (Schlusssatz, h); not inside Mauerschluss (i).
    assert found == {"f", "g", "h"}
    assert pairs(listed(payload, "h")[0]) == [("ende", "Schluss")]
    assert "i" not in names(payload)


def test_a_hit_for_two_typed_words_names_both_pairs(tmp_path, listing):
    """id: ADR-0008"""
    corpus(
        tmp_path,
        {
            "a": "Die Faktura und die Pacht sind da.\n",
            "b": "Die Rechnung und die Pacht sind da.\n",
        },
    )

    text, payload = answer(
        tmp_path, text="rechnung miete", word_list=listing, synonyms=True
    )

    assert pairs(listed(payload, "a")[0]) == [
        ("rechnung", "Faktura"),
        ("miete", "Pacht"),
    ]
    assert pairs(listed(payload, "b")[0]) == [("miete", "Pacht")]
    assert "by synonyms, Faktura for rechnung; Pacht for miete:" in text
    assert "by a synonym, Pacht for miete:" in text


def test_the_synonym_is_highlighted_where_it_stands(tmp_path, listing):
    """id: ADR-0008"""
    corpus(tmp_path)

    _, payload = answer(tmp_path, text="rechnung", word_list=listing, synonyms=True)

    passage = listed(payload, "b")[0]
    start, end = passage["highlights"][0]
    assert passage["snippet"][start:end] == "Faktura"


# ---------------------------------------------------------------------------
# What stays as it was
# ---------------------------------------------------------------------------


def test_without_the_flag_no_synonym_key_and_no_synonym_word_appears(tmp_path, listing):
    """id: ADR-0008"""
    corpus(tmp_path)

    text, payload = answer(tmp_path, text="rechnung", word_list=listing)

    assert not any("synonym" in key for key in payload)
    assert not any("synonym" in key for u in payload["units"] for key in u)
    assert not any(
        "synonym" in key for u in payload["units"] for p in u["passages"] for key in p
    )
    assert "synonym" not in text and "Bitte die Faktura" not in text
    assert names(payload) == ["a", "c", "d", "l"]


COMPOUND_AND_SYNONYMS = {
    **COMPOUND_BODIES,
    "n": "Ein Geräusch kam.\n",
    "o": "Am Schluss kam es.\n",
}


@pytest.mark.parametrize(
    "text", ["frist", "ende", "tag", "amt", "laut", "zahlung", "ende laut", "kosten"]
)
def test_the_existing_lists_and_counts_do_not_change_with_the_flag(
    tmp_path, listing, text
):
    """id: ADR-0008"""
    corpus(tmp_path, COMPOUND_AND_SYNONYMS)

    _, without = answer(
        tmp_path,
        text=text,
        word_list=listing,
        limit=100,
        passages=100,
        letters_only=True,
    )
    _, with_flag = answer(
        tmp_path,
        text=text,
        word_list=listing,
        limit=100,
        passages=100,
        letters_only=True,
        synonyms=True,
    )

    for key in (
        "matched_passages",
        "matched_passages_inside_a_longer_word",
        "matched_passages_inside_a_longer_word_as_a_part",
        "matched_passages_inside_a_longer_word_by_letters_only",
        "inside_by_letters_only_words",
    ):
        assert with_flag.get(key) == without.get(key), (text, key)

    def old(payload):
        return {
            u["path"]: [
                (p["snippet"], p.get("inside_kind", ""))
                for p in u["passages"]
                if not p.get("synonyms")
            ]
            for u in payload["units"]
        }

    before = old(without)
    after = old(with_flag)
    assert {path: after[path] for path in before} == before


def test_passages_caps_all_the_lists_together(tmp_path, listing):
    """id: ADR-0008"""
    body = (
        "Die Rechnung ist da.\n\n"
        + "x " * 700
        + "\n\nDie Faktura ist neu.\n\n"
        + "x " * 700
        + "\n\nDie Zeche auch.\n"
    )
    corpus(tmp_path, {"a": body})

    _, one = answer(
        tmp_path, text="rechnung", word_list=listing, synonyms=True, passages=1
    )
    _, two = answer(
        tmp_path, text="rechnung", word_list=listing, synonyms=True, passages=2
    )
    _, six = answer(
        tmp_path, text="rechnung", word_list=listing, synonyms=True, passages=6
    )

    assert [len(listed(p, "a")) for p in (one, two, six)] == [1, 2, 3]
    assert [bool(pairs(x)) for x in listed(six, "a")] == [False, True, True]
    # The counts are of everything found, not of what is shown.
    assert one["matched_passages"] == 1 and one["matched_passages_by_synonym"] == 2


# ---------------------------------------------------------------------------
# What it will not do, and says so
# ---------------------------------------------------------------------------


def test_a_function_word_and_a_two_letter_word_get_no_synonyms_and_the_note_says_why(
    tmp_path, listing
):
    """id: ADR-0008"""
    corpus(tmp_path)

    text, payload = answer(tmp_path, text="und", word_list=listing, synonyms=True)
    _, short = answer(tmp_path, text="ei", word_list=listing, synonyms=True)

    assert "m" not in names(
        payload
    )  # "sowie" is Und's synonym in the list, and is not searched
    assert any("und" in n and "function word" in n for n in payload["notes"])
    assert any("ei" in n and "under 3 letters" in n for n in short["notes"])
    assert (
        payload["matched_passages_by_synonym"] == 0
        and short["matched_passages_by_synonym"] == 0
    )
    assert "no synonym was added for" in text


def test_a_word_in_no_set_and_a_word_whose_sets_hold_nothing_else_are_named_with_the_reason(
    tmp_path, listing
):
    """id: ADR-0008"""
    corpus(tmp_path)

    _, payload = answer(tmp_path, text="tisch rand", word_list=listing, synonyms=True)

    note = next(n for n in payload["notes"] if "no synonym was added for" in n)
    assert "tisch (in no synonym set of the list)" in note
    assert "rand (its sets hold no other single word)" in note


def test_a_word_in_several_senses_takes_the_union_and_the_note_says_no_sense_is_chosen(
    tmp_path, listing
):
    """id: ADR-0008"""
    corpus(tmp_path)

    text, payload = answer(tmp_path, text="rechnung", word_list=listing, synonyms=True)

    note = next(
        n
        for n in payload["notes"]
        if n.startswith("--synonyms: rechnung is in 2 synonym sets")
    )
    assert "no sense is chosen" in note
    word = payload["synonyms"]["words"][0]
    assert word["word"] == "rechnung" and word["sets"] == 2
    # Both senses' synonyms were used: Faktura from the first set, Kalkulation from the second.
    assert {"Faktura", "Kalkulation"} <= {s["synonym"] for s in word["used"]}
    assert "1 multi-word or hyphenated term was left out" in note
    assert "note: " + note in text


def test_a_word_in_one_set_does_not_claim_a_choice_was_left_out(tmp_path, listing):
    """id: ADR-0008"""
    corpus(tmp_path)

    _, payload = answer(tmp_path, text="ende", word_list=listing, synonyms=True)

    note = next(
        n
        for n in payload["notes"]
        if n.startswith("--synonyms: ende is in 1 synonym set")
    )
    assert "no sense" not in note


def test_only_the_synonyms_the_archive_holds_are_searched_and_the_rest_are_counted(
    tmp_path, listing
):
    """id: ADR-0008"""
    corpus(tmp_path)

    _, payload = answer(tmp_path, text="rechnung", word_list=listing, synonyms=True)

    word = payload["synonyms"]["words"][0]
    assert word["in_list"] == 5  # Abrechnung, Faktura, Zeche, Ansatz, Kalkulation
    assert word["in_archive"] == 4  # Ansatz is not in this archive
    assert [s["synonym"] for s in word["used"]] == [
        "Abrechnung",
        "Faktura",
        "Zeche",
        "Kalkulation",
    ]
    assert word["left_out_by_bound"] == []


def test_the_number_of_synonyms_used_per_word_is_bounded_and_the_output_states_the_bound(
    tmp_path, listing, monkeypatch
):
    """id: ADR-0008"""
    assert synonym_hits.MAXIMUM_SYNONYMS == 25
    monkeypatch.setattr(synonym_hits, "MAXIMUM_SYNONYMS", 2)
    corpus(tmp_path)

    text, payload = answer(tmp_path, text="rechnung", word_list=listing, synonyms=True)

    word = payload["synonyms"]["words"][0]
    assert [s["synonym"] for s in word["used"]] == ["Abrechnung", "Faktura"]
    assert word["left_out_by_bound"] == ["Zeche", "Kalkulation"]
    assert payload["synonyms"]["bound"] == 2
    assert "bound of 2 synonyms per word left out 2: Zeche, Kalkulation" in text
    # What the bound cut was not searched, and its passages are not claimed.
    assert "e" not in names(payload)
    assert (
        payload["matched_passages_by_synonym"] == 2
    )  # Faktura in b and k; Zeche and Kalkulation are cut


def test_no_bound_is_mentioned_where_it_cut_nothing(tmp_path, listing):
    """id: ADR-0008"""
    corpus(tmp_path)

    text, _ = answer(tmp_path, text="rechnung", word_list=listing, synonyms=True)

    assert "bound" not in text


def test_a_one_word_per_line_list_has_no_sets_and_the_note_says_so(tmp_path):
    """id: ADR-0008"""
    corpus(tmp_path)
    plain = tmp_path / "plain.txt"
    plain.write_text("Rechnung\nFaktura\nZahlung\n", encoding="utf-8")

    text, payload = answer(
        tmp_path, text="rechnung", word_list=str(plain), synonyms=True
    )

    assert any(
        "holds no synonym sets" in n and "one word per line" in n
        for n in payload["notes"]
    )
    assert payload["matched_passages_by_synonym"] == 0
    assert "b" not in names(payload)
    assert "synonym" in text


@pytest.mark.parametrize(
    "value, phrase",
    [
        ("", "no word list is set"),
        ("MISSING", "is not a readable file"),
        ("https://example.invalid/openthesaurus.txt", "never a URL"),
    ],
)
def test_without_a_usable_list_the_flag_adds_one_note_and_nothing_else(
    tmp_path, value, phrase
):
    """id: ADR-0008"""
    corpus(tmp_path)
    value = str(tmp_path / "missing.txt") if value == "MISSING" else value

    _, without = answer(tmp_path, text="rechnung", word_list=value)
    _, with_flag = answer(tmp_path, text="rechnung", word_list=value, synonyms=True)

    extra = [n for n in with_flag["notes"] if n not in without["notes"]]
    assert len(extra) == 1 and extra[0].startswith("--synonyms:") and phrase in extra[0]
    assert "so no synonym was added" in extra[0]
    assert names(with_flag) == names(without)


def test_the_flag_without_text_says_it_was_ignored(tmp_path, listing):
    """id: ADR-0008"""
    corpus(tmp_path)

    result = ask(tmp_path, kinds=("deadline",), synonyms=True, word_list=listing)

    assert any("--synonyms" in n and "without --text" in n for n in result.notes)


def test_a_phrase_and_a_term_with_a_digit_have_no_synonyms(tmp_path, listing):
    """id: ADR-0008"""
    corpus(tmp_path)

    _, payload = answer(
        tmp_path, text='"die rechnung" 4711', word_list=listing, synonyms=True
    )

    assert payload["matched_passages_by_synonym"] == 0
    words = payload["synonyms"]["words"]
    assert words and all(w["used"] == [] and "phrase" in w["reason"] for w in words)


def test_a_query_with_roles_keeps_the_synonym_passages_to_the_same_filters(
    tmp_path, listing
):
    """id: ADR-0008"""
    corpus(tmp_path)

    _, payload = answer(
        tmp_path,
        text="rechnung",
        word_list=listing,
        synonyms=True,
        said_by=("Nobody Atall",),
    )

    assert payload["matched_passages_by_synonym"] == 0


# ---------------------------------------------------------------------------
# The flag, per run
# ---------------------------------------------------------------------------


def test_the_flag_is_read_from_the_command_and_not_saved(
    tmp_path, settings_for, listing, capsys
):
    """id: ADR-0008"""
    assert spec_from_args(args(text="rechnung", synonyms=True)).synonyms is True
    assert spec_from_args(args(text="rechnung")).synonyms is False

    corpus(tmp_path)
    settings = settings_for(tmp_path, **{"search.word_list": listing})
    run_query(settings, args(text="rechnung", save_as="rechnungen", synonyms=True))
    capsys.readouterr()
    stored = json.loads((tmp_path / "queries.json").read_text(encoding="utf-8"))
    assert "synonyms" not in stored["queries"]["rechnungen"]

    # A saved question is replayed without synonyms, and with them on request.
    run_query(settings, args(load_name="rechnungen", json=True))
    assert "synonyms" not in json.loads(capsys.readouterr().out)
    run_query(settings, args(load_name="rechnungen", json=True, synonyms=True))
    again = json.loads(capsys.readouterr().out)
    assert again["matched_passages_by_synonym"] == 4


def test_the_command_has_the_flag_and_its_help_names_the_list(tmp_path):
    """id: ADR-0008"""
    from email_to_disk.cli import build_parser

    parsed = build_parser().parse_args(["query", "--text", "rechnung", "--synonyms"])

    assert parsed.synonyms is True
    assert build_parser().parse_args(["query", "--text", "rechnung"]).synonyms is False


def test_the_text_output_of_a_run_with_the_flag_is_the_json_s_story(tmp_path, listing):
    """id: ADR-0008"""
    corpus(tmp_path)
    spec_kwargs = dict(text="rechnung", word_list=listing, synonyms=True)

    result = ask(tmp_path, **spec_kwargs)
    spec = QuerySpec(**spec_kwargs)

    assert (
        result.expansions["synonym"].matched
        == render_json(result, spec)["matched_passages_by_synonym"]
        == 4
    )
    assert "4 by a synonym" in render_text(result, spec)


def test_a_passage_holding_two_synonyms_counts_once_in_the_total_and_under_each_synonym(
    tmp_path,
):
    # Faktur is a prefix of Faktura, so the passage holds both; the total is of passages.
    """id: ADR-0008"""
    both = tmp_path / "prefixes.txt"
    both.write_text("Rechnung;Faktur;Faktura\n", encoding="utf-8")
    corpus(tmp_path / "box", {"a": "Die Faktura liegt bei.\n"})

    text, payload = answer(
        tmp_path / "box", text="rechnung", word_list=str(both), synonyms=True
    )

    assert payload["matched_passages_by_synonym"] == 1
    assert pairs(listed(payload, "a")[0]) == [
        ("rechnung", "Faktur"),
        ("rechnung", "Faktura"),
    ]
    assert {(p["synonym"], p["passages"]) for p in payload["synonyms"]["passages"]} == {
        ("Faktur", 1),
        ("Faktura", 1),
    }
    assert "(a passage holding more than one is counted under each)" in text
    assert "by synonyms, Faktur, Faktura for rechnung:" in text


# ---------------------------------------------------------------------------
# Review findings: nothing is hidden, and every hit says the truth about why
# ---------------------------------------------------------------------------


def test_a_synonym_the_index_cannot_tell_apart_is_not_searched_under_a_wrong_name(
    tmp_path,
):
    """Zählung (counting) folds into Zahlung (payment): searching it would label payments as counting.

    id: ADR-0008
    """
    path = tmp_path / "colliding.txt"
    path.write_text(
        "Ansatz;Rechnung;Zählung\nBezahlung;Entrichtung;Zahlung\n", encoding="utf-8"
    )
    corpus(
        tmp_path / "box",
        {
            "a": "Die Zahlungserinnerung kam.\n",
            "b": "Die Rechnung ist da.\n",
            "c": "Der Ansatz steht.\n",
        },
    )

    text, payload = answer(
        tmp_path / "box", text="rechnung", word_list=str(path), synonyms=True
    )

    assert "a" not in names(payload)
    assert "Zählung for rechnung" not in text
    note = next(n for n in payload["notes"] if "rechnung is in" in n)
    assert (
        "left out" in note
        and "Zählung (searched as zahlung; the list also spells Zahlung)" in note
    )
    assert next(w for w in payload["synonyms"]["words"] if w["word"] == "rechnung")[
        "ambiguous"
    ] == ["Zählung"]
    _, other = answer(
        tmp_path / "box", text="zahlung", word_list=str(path), synonyms=True
    )
    # Zahlung's own set holds Bezahlung and Entrichtung, not Rechnung's.
    assert not any(s["synonym"] == "Rechnung" for s in other["synonyms"]["passages"])
    assert "b" not in names(other)


def test_units_found_only_by_a_synonym_follow_every_unit_the_word_itself_found(
    tmp_path, listing
):
    # Newest first: e and f (synonym only) are newer than a and c, but a and c hold the typed word.
    """id: ADR-0008"""
    corpus(
        tmp_path,
        {
            "a": "Die Rechnung ist da.\n",
            "c": "Die Rechnung kam.\n",
            "e": "Die Faktura kam.\n",
            "f": "Die Faktura liegt.\n",
        },
    )

    _, plain = answer(tmp_path, text="rechnung", word_list=listing, limit=2)
    _, with_flag = answer(
        tmp_path, text="rechnung", word_list=listing, synonyms=True, limit=2
    )
    _, whole = answer(
        tmp_path, text="rechnung", word_list=listing, synonyms=True, limit=10
    )

    assert names(with_flag) == names(plain) == ["a", "c"]
    paths = [u["path"].split("_")[2] for u in whole["units"]]
    assert paths[:2] == ["c", "a"] and sorted(paths[2:]) == ["e", "f"]


def test_a_quoted_copy_that_holds_a_synonym_is_hidden_and_counted(tmp_path, listing):
    """id: ADR-0008"""
    from tests.test_passages import ANNA, RALF, SUMMER
    from datetime import datetime

    mail(
        tmp_path,
        "2018-06-07_1000_orig_0001",
        body="Die Faktura ist offen.\n",
        sender=ANNA,
        to=RALF,
        sent=datetime(2018, 6, 7, 10, 0, tzinfo=SUMMER),
        message_id="original",
    )
    mail(
        tmp_path,
        "2018-06-08_0900_reply_0002",
        body="Erledigt.\n\nAm Donnerstag, dem 07.06.2018 um 10:00 schrieb\nAnna Schmidt <anna@example.test>:\n> Die Faktura ist offen.\n",
        replies_to="original",
    )
    fts(tmp_path)

    text, payload = answer(tmp_path, text="rechnung", word_list=listing, synonyms=True)

    assert payload["synonyms"]["passage_copies_hidden"] == 1
    assert "1 passage(s) holding a synonym are quoted copies" in text
    assert "--with-quoted-copies shows them" in text


def test_two_typed_words_that_are_each_other_s_synonyms_are_named_in_a_note(tmp_path):
    """id: ADR-0008"""
    path = tmp_path / "pair.txt"
    path.write_text("Rechnung;Faktura;Zahlung\n", encoding="utf-8")
    corpus(
        tmp_path / "box", {"a": "Die Zahlung ist da.\n", "b": "Die Rechnung ist da.\n"}
    )

    text, payload = answer(
        tmp_path / "box", text="rechnung zahlung", word_list=str(path), synonyms=True
    )

    note = next(n for n in payload["notes"] if "each other's synonyms" in n)
    assert "rechnung" in note and "zahlung" in note and "only one of the two" in note
    assert "only one of the two" in text


def test_the_note_says_a_synonym_is_also_found_at_the_start_of_a_longer_word(
    tmp_path, listing
):
    """id: ADR-0008"""
    corpus(tmp_path)

    _, payload = answer(tmp_path, text="rechnung", word_list=listing, synonyms=True)

    note = next(n for n in payload["notes"] if "rechnung is in" in n)
    assert "start of a longer word" in note


# ---------------------------------------------------------------------------
# An accented synonym is left out only where it really collides
# ---------------------------------------------------------------------------


def _accents(tmp_path, lines: str, bodies: dict[str, str], **spec):
    path = tmp_path / "accents.txt"
    path.write_text(lines, encoding="utf-8")
    corpus(tmp_path / "box", bodies)
    return answer(tmp_path / "box", word_list=str(path), synonyms=True, **spec)


def test_an_accented_synonym_that_collides_with_nothing_is_searched_and_named_with_its_spelling(
    tmp_path,
):
    """id: ADR-0008"""
    text, payload = _accents(
        tmp_path,
        "Vertrag;Übereinkunft;Abkommen\n",
        {"a": "Die Übereinkunft gilt.\n", "b": "Der Vertrag gilt.\n"},
        text="vertrag",
    )

    assert "a" in names(payload)
    assert "by a synonym, Übereinkunft for vertrag" in text
    word = next(w for w in payload["synonyms"]["words"] if w["word"] == "vertrag")
    assert word["ambiguous"] == []
    assert [s["synonym"] for s in word["used"]] == ["Übereinkunft"]


def test_a_synonym_is_left_out_when_the_archive_holds_another_word_under_its_fold(
    tmp_path,
):
    """id: ADR-0008"""
    text, payload = _accents(
        tmp_path,
        "Rechnung;Kalkül;Ansatz\n",
        {
            "a": "Das Kalkulationsblatt liegt da.\n",
            "b": "Das Kalkül gilt.\n",
            "c": "Die Rechnung ist da.\n",
        },
        text="rechnung",
    )

    assert "a" not in names(payload) and "b" not in names(payload)
    assert "Kalkül for rechnung" not in text
    note = next(n for n in payload["notes"] if "rechnung is in" in n)
    assert "Kalkül (searched as kalkul; this archive holds Kalkulationsblatt)" in note
    word = next(w for w in payload["synonyms"]["words"] if w["word"] == "rechnung")
    assert word["ambiguous"] == ["Kalkül"]


def test_a_synonym_the_archive_holds_only_in_its_own_spelling_is_kept_whatever_the_case(
    tmp_path,
):
    """id: ADR-0008"""
    _, payload = _accents(
        tmp_path,
        "Rechnung;Kalkül;Ansatz\n",
        {"a": "KALKÜL und Kalküle gelten.\n", "b": "Die Rechnung ist da.\n"},
        text="rechnung",
    )

    assert "a" in names(payload)


def test_a_synonym_whose_passages_cannot_be_read_to_the_bound_is_left_out_and_says_so(
    tmp_path, monkeypatch
):
    """id: ADR-0008"""
    monkeypatch.setattr(synonym_hits, "SPELLING_SCAN", 1)
    text, payload = _accents(
        tmp_path,
        "Rechnung;Kalkül;Ansatz\n",
        {
            "a": "Das Kalkül gilt.\n",
            "b": "Auch das Kalkül gilt.\n",
            "c": "Die Rechnung ist da.\n",
        },
        text="rechnung",
    )

    assert "a" not in names(payload)
    note = next(n for n in payload["notes"] if "rechnung is in" in n)
    assert (
        "Kalkül (searched as kalkul; its spelling in this archive was not checked to the end)"
        in note
    )


def test_a_typed_word_the_index_cannot_tell_from_another_list_term_is_warned_about(
    tmp_path,
):
    """id: ADR-0008"""
    text, payload = _accents(
        tmp_path,
        "Zählung;Rechnung\nZahlung;Bezahlung\n",
        {"a": "Die Zahlungserinnerung kam.\n", "b": "Die Rechnung ist da.\n"},
        text="zählung",
    )

    note = next(n for n in payload["notes"] if "zählung is searched as zahlung" in n)
    assert "the list also spells Zahlung" in note
    word = next(w for w in payload["synonyms"]["words"] if w["word"] == "zählung")
    assert word["searched_as"] == "zahlung" and word["same_fold_as"] == ["Zahlung"]


def test_a_typed_word_is_warned_about_when_the_archive_holds_another_word_under_its_fold(
    tmp_path,
):
    """id: ADR-0008"""
    _, payload = _accents(
        tmp_path,
        "Zählung;Rechnung\n",
        {"a": "Die Zahlungserinnerung kam.\n", "b": "Die Zählung ist da.\n"},
        text="zählung",
    )

    note = next(n for n in payload["notes"] if "zählung is searched as zahlung" in n)
    assert "this archive holds Zahlungserinnerung" in note


def test_a_typed_word_that_collides_with_nothing_gets_no_warning(tmp_path):
    """id: ADR-0008"""
    _, payload = _accents(
        tmp_path,
        "Zählung;Rechnung\n",
        {"a": "Die Zählung ist da.\n", "b": "Die Rechnung ist da.\n"},
        text="zählung",
    )

    assert not any("is searched as" in n for n in payload["notes"])


def test_a_plain_typed_word_gets_no_spelling_warning(tmp_path, listing):
    """id: ADR-0008"""
    corpus(tmp_path)
    _, payload = answer(tmp_path, text="rechnung", word_list=listing, synonyms=True)

    assert not any("is searched as" in n for n in payload["notes"])
