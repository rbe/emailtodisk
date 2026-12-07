"""Feature 43, module 1: a word list tells a compound part from a coincidence of letters.

``query --text ende`` finds "übersendet" by the trigram pass, and so did every
other word holding those letters. With ``search.word_list`` set to a file the
owner supplies, a word of the archive counts as a *part* when the list can
explain all of it: pieces from the list, linking elements, an inflection ending,
with the typed word as one of the pieces. Everything else stays in the
second pass, by letters only, counted and named. The decisions behind it are
built under the page's recommendations; the owner has not decided them.

No word list or dictionary data lives in the repository: each test writes its
own tiny list.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from email_to_disk.index import compound, trigram, word_list
from email_to_disk.index.query_command import run_query
from email_to_disk.index.query_json import render_json
from email_to_disk.index.query_spec import QuerySpec, spec_from_args
from tests.test_passages import mail
from tests.test_query_roles import args
from tests.test_query_text import answer, ask, fts

#: The OpenThesaurus text format: comment lines, terms divided by ";", tags in parentheses.
LIST = """\
# OpenThesaurus test list, written by hand for the tests
Frist;Termin (ugs.)
Kündigung
Miete;Mietzins
Zahlung;Bezahlung
Erinnerung
Haus
Verwaltung
Frei
Tag;Tage
Plan
Kosten
Ende;Schluss
Laut;Geräusch
Amt
Über
Gesamt
Nachricht
# words that tempt a cover of Legende, Dividende and Spende
Divid
Legen
Leg
Mehr wort ausdruck
Nord-Süd
"""


@pytest.fixture
def listing(tmp_path_factory) -> str:
    """The path of a word list outside the archive."""
    path = tmp_path_factory.mktemp("lists") / "words.txt"
    path.write_text(LIST, encoding="utf-8")
    return str(path)


@pytest.fixture
def lexicon(listing) -> frozenset[str]:
    return word_list.load(listing).words


@pytest.fixture(autouse=True)
def _needs_trigram(request):
    if "degraded" in request.node.name or request.node.name.startswith(
        "test_the_compound"
    ):
        return
    if not trigram.has_trigram(sqlite3.connect(":memory:")):
        pytest.skip("this SQLite has no trigram tokenizer")


# ---------------------------------------------------------------------------
# The word list reader
# ---------------------------------------------------------------------------


def test_the_list_is_read_folded_as_the_index_folds_and_only_single_words(listing):
    """id: ADR-0008"""
    loaded = word_list.load(listing)

    assert loaded.note == ""
    # Tags and comments are gone; a multi-word term and a hyphenated one are not single words.
    assert {
        "frist",
        "termin",
        "kundigung",
        "mietzins",
        "gerausch",
        "ende",
        "schluss",
    } <= loaded.words
    assert "ugs" not in loaded.words and "mehr wort ausdruck" not in loaded.words
    assert not any(" " in w or "-" in w or "#" in w for w in loaded.words)
    assert loaded.count == len(loaded.words)
    assert len(loaded.digest) == 64
    assert loaded.path == listing


def test_one_word_per_line_is_read_the_same_way(tmp_path):
    """id: ADR-0008"""
    path = tmp_path / "plain.txt"
    path.write_text("Straße\nHaus\n\nZahlung\n", encoding="utf-8")

    assert word_list.load(str(path)).words == frozenset({"strasse", "haus", "zahlung"})


@pytest.mark.parametrize("name", ["missing.txt", "."])
def test_a_missing_or_unreadable_list_is_a_note_never_a_crash(tmp_path, name):
    """id: ADR-0008"""
    value = str(tmp_path / name)
    loaded = word_list.load(value)

    assert loaded.words == frozenset()
    assert "search.word_list" in loaded.note
    assert "not a readable file" in loaded.note or "not a regular file" in loaded.note


def test_a_list_with_a_byte_that_is_no_utf8_is_not_read_in_part(tmp_path):
    """id: ADR-0008"""
    path = tmp_path / "bad.txt"
    path.write_bytes(b"Haus\n\xff\xfe\nZahlung\n")

    loaded = word_list.load(str(path))

    assert not loaded.usable and "is not UTF-8 text" in loaded.note


def test_an_empty_list_is_a_note(tmp_path):
    """id: ADR-0008"""
    path = tmp_path / "empty.txt"
    path.write_text("# nothing\n", encoding="utf-8")

    assert "no usable word" in word_list.load(str(path)).note


def test_nothing_set_is_no_list_and_no_note():
    """id: ADR-0008"""
    loaded = word_list.load("")

    assert loaded.words == frozenset() and loaded.note == "" and not loaded.configured


def test_a_value_with_a_scheme_is_refused_and_nothing_is_opened(monkeypatch):
    """id: ADR-0008"""

    def forbidden(*_a, **_k):
        raise AssertionError("a URL must never be opened")

    monkeypatch.setattr(Path, "read_bytes", forbidden)
    monkeypatch.setattr(Path, "open", forbidden)
    monkeypatch.setattr(Path, "is_file", forbidden)

    loaded = word_list.load("https://example.invalid/openthesaurus.txt")

    assert loaded.words == frozenset()
    assert loaded.note == word_list.NOT_A_URL
    assert "never a URL" in loaded.note


# ---------------------------------------------------------------------------
# The split
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "word, part",
    [
        ("kundigungsfrist", "frist"),
        ("kundigungsfristen", "frist"),  # an inflection ending on the last piece
        ("mietzahlung", "zahlung"),  # miet is Miete without its -e
        ("hausverwaltung", "verwaltung"),
        ("zahlungserinnerung", "zahlung"),  # a linking s
        ("freitag", "tag"),  # frei + tag: a part, by decision 8's recommendation
        (
            "kuendigungsfrist",
            "frist",
        ),  # "ue" read as the umlaut: kundigung is in the list
    ],
)
def test_the_compound_parts_are_confirmed(lexicon, word, part):
    """id: ADR-0008"""
    assert compound.is_part(word, part, lexicon)


@pytest.mark.parametrize(
    "word, part",
    [
        ("ubersendet", "ende"),
        ("senden", "ende"),
        ("unveraendert", "ende"),
        ("gesamten", "amt"),
        ("erlautert", "laut"),
    ],
)
def test_a_coincidence_of_letters_is_not_confirmed(lexicon, word, part):
    """id: ADR-0008"""
    assert not compound.is_part(word, part, lexicon)


@pytest.mark.parametrize(
    "word, part",
    [
        ("legende", "ende"),
        ("dividende", "ende"),
        ("spende", "ende"),
        ("etage", "tag"),
        ("insgesamt", "amt"),
    ],
)
def test_the_deny_list_wins_over_a_cover(lexicon, word, part):
    # The list holds divid, so divid + ende is a full cover of dividende; the rest are short.
    """id: ADR-0008"""
    assert word in compound.DENIED
    assert not compound.is_part(word, part, lexicon)
    assert compound.is_part(word, part, lexicon | {word, part}) is False


def test_without_the_deny_list_the_tempting_covers_would_be_taken(lexicon, monkeypatch):
    """id: ADR-0008"""
    monkeypatch.setattr(compound, "DENIED", frozenset())

    assert compound.is_part("dividende", "ende", lexicon)  # divid + ende


def test_a_piece_is_three_letters_or_more_and_a_short_one_is_no_function_word(lexicon):
    # A piece of two letters is nothing; a typed word of three letters is a part of Freitag.
    """id: ADR-0008"""
    assert not compound.is_part("eiende", "ende", frozenset({"ei", "ende"}))
    assert compound.is_part("freitag", "tag", frozenset({"frei", "tag"}))
    # leg (3 letters, not a function word) + ende covers "legendeende"; der (a function word) does not.
    assert compound.is_part("legendeende", "ende", frozenset({"leg", "ende"}))
    assert not compound.is_part("derende", "ende", frozenset({"der", "ende"}))


def test_the_stem_rule_is_a_dropped_final_e_or_a_verb_ending_on_a_stem_of_four_letters_or_more():
    """id: ADR-0008"""
    lexicon = frozenset(
        {"neben", "kosten", "nabe", "rechnung", "miete", "zahlung", "lege", "ende"}
    )

    # "Nab(e)" once covered Nebenkostenabrechnung for rechnung: a 3-letter stem is no piece.
    assert not compound.is_part("nabrechnung", "rechnung", lexicon)
    assert compound.is_part(
        "nebenkostenabrechnung", "rechnung", lexicon
    )  # neben + kosten + ab + rechnung
    assert not compound.is_part("legende", "ende", lexicon - {"lege"} | {"legen"})
    assert compound.is_part("mietzahlung", "zahlung", lexicon)
    # A stem is read off a verb: mach(en) is a piece "mach"; bau(en) is only three letters.
    assert compound.is_part("machzahlung", "zahlung", frozenset({"machen", "zahlung"}))
    assert not compound.is_part(
        "bauzahlung", "zahlung", frozenset({"bauen", "zahlung"})
    )
    # A dropped -e is for a piece that is followed by another, not for the last one.
    assert not compound.is_part(
        "zahlungmiet", "zahlung", frozenset({"zahlung", "miete"})
    )


def test_a_linking_element_joins_two_pieces_and_never_two_in_a_row(lexicon):
    """id: ADR-0008"""
    assert compound.is_part("hausenverwaltung", "verwaltung", lexicon)  # linking -en-
    assert not compound.is_part("hausesenverwaltung", "verwaltung", lexicon)
    assert not compound.is_part(
        "shausverwaltung", "verwaltung", lexicon
    )  # none at the start


def test_the_typed_word_must_be_in_the_list_to_be_confirmed(lexicon):
    """id: ADR-0008"""
    assert not compound.is_part("kundigungsmeier", "meier", lexicon | {"kundigung"})


# ---------------------------------------------------------------------------
# The setting
# ---------------------------------------------------------------------------


def test_the_setting_defaults_to_no_list_and_is_read_from_overrides(
    tmp_path, settings_for, listing
):
    """id: ADR-0008"""
    assert settings_for(tmp_path).search.word_list == ""
    assert (
        settings_for(tmp_path, **{"search.word_list": listing}).search.word_list
        == listing
    )


def test_a_config_file_sets_the_list(tmp_path, listing):
    """id: ADR-0008"""
    from email_to_disk.settings import PipelineSettings

    config = tmp_path / "config.json"
    config.write_text(json.dumps({"search": {"word_list": listing}}), encoding="utf-8")

    assert (
        PipelineSettings.resolve(config_file=config, env={}).search.word_list == listing
    )


# ---------------------------------------------------------------------------
# The query
# ---------------------------------------------------------------------------

BODIES = {
    "a": "Die Kündigungsfrist läuft ab.\n",
    "b": "Die Kündigungsfristen sind kurz.\n",
    "c": "Die Mietzahlung ist da.\n",
    "d": "Die Nachricht wurde übersendet.\n",
    "e": "Die gesamten Kosten sind hoch.\n",
    "f": "Das wurde erläutert.\n",
    "g": "Die Legende steht dort.\n",
    "h": "Die Legende fehlt.\n",
    "i": "Die Dividende ist da.\n",
    "j": "Die Spende kam an.\n",
    "k": "In der Etage ist es ruhig.\n",
    "l": "Es sind insgesamt viele.\n",
    "m": "Am Freitag ist es so.\n",
}


def corpus(root: Path) -> None:
    for number, (key, body) in enumerate(BODIES.items(), start=1):
        mail(root, f"2018-06-08_09{number:02d}_{key}_{number:04d}", body=body)
    fts(root)


def counts(payload: dict) -> tuple[int, int, int]:
    return (
        payload["matched_passages_inside_a_longer_word"],
        payload["matched_passages_inside_a_longer_word_as_a_part"],
        payload["matched_passages_inside_a_longer_word_by_letters_only"],
    )


@pytest.mark.parametrize(
    "text, part, letters",
    [
        ("frist", 2, 0),  # Kündigungsfrist and Kündigungsfristen
        ("zahlung", 1, 0),  # Mietzahlung
        ("ende", 0, 5),  # übersendet, Legende x2, Dividende, Spende
        ("amt", 0, 2),  # gesamten, insgesamt
        ("laut", 0, 1),  # erläutert
        ("tag", 1, 1),  # Freitag is a part; Etage is not
    ],
)
def test_a_word_list_sorts_the_inside_passages_into_parts_and_coincidences(
    tmp_path, listing, text, part, letters
):
    """id: ADR-0008"""
    corpus(tmp_path)

    _, payload = answer(tmp_path, text=text, word_list=listing)

    assert counts(payload) == (part + letters, part, letters)


def test_part_plus_letters_only_is_today_s_inside_total_for_every_query(
    tmp_path, listing
):
    """id: ADR-0008"""
    corpus(tmp_path)
    for text in [
        "frist",
        "zahlung",
        "ende",
        "amt",
        "laut",
        "tag",
        "kosten",
        "plan",
        "ende laut",
        "frist kundigung",
        "haus",
    ]:
        _, without = answer(tmp_path, text=text)
        _, with_list = answer(tmp_path, text=text, word_list=listing)
        total, part, letters = (
            counts(with_list)
            if "matched_passages_inside_a_longer_word_as_a_part" in with_list
            else (None,) * 3
        )
        if without["matched_passages_inside_a_longer_word"]:
            assert (
                part + letters
                == total
                == without["matched_passages_inside_a_longer_word"]
            ), text
        # The first list is byte-identical whatever the list says.
        assert with_list["matched_passages"] == without["matched_passages"], text
        first = lambda payload: [  # noqa: E731
            (u["path"], p["snippet"])
            for u in payload["units"]
            for p in u["passages"]
            if not p["inside_a_longer_word"]
        ]
        assert first(with_list) == first(without), text
        assert with_list["matched_units"] == without["matched_units"], text


def test_the_three_lists_are_never_mixed_and_the_letters_only_one_is_a_count_by_default(
    tmp_path, listing
):
    """id: ADR-0008"""
    corpus(tmp_path)

    text, payload = answer(tmp_path, text="tag", word_list=listing)
    shown = {
        p["snippet"]: p["inside_kind"] for u in payload["units"] for p in u["passages"]
    }

    assert shown == {"Am **Freitag** ist es so.".replace("**", ""): "part"}
    assert "inside a compound, as a part (by the word list):" in text
    assert "by letters only:" not in text  # not listed without the flag
    assert "Am Frei**tag** ist es so." in text
    assert "1 inside a longer word by letters only" not in text.split("\n")[0]
    assert "+ 1 as a compound part + 1 inside a longer word by letters only" in text
    assert (
        "Inside longer words by letters only, 1 passage(s): Etage 1. --letters-only lists them."
        in text
    )


def test_a_flag_lists_the_letters_only_passages_after_the_parts(tmp_path, listing):
    """id: ADR-0008"""
    corpus(tmp_path)

    text, payload = answer(tmp_path, text="tag", word_list=listing, letters_only=True)
    shown = [
        (p["snippet"], p["inside_kind"])
        for u in payload["units"]
        for p in u["passages"]
    ]

    assert shown == [
        ("Am Freitag ist es so.", "part"),
        ("In der Etage ist es ruhig.", "letters_only"),
    ]
    assert text.index("inside a compound, as a part (by the word list):") < text.index(
        "inside a longer word, by letters only:"
    )
    assert "--letters-only lists them" not in text


def test_the_letters_only_count_names_each_word_in_its_own_spelling_most_first(
    tmp_path, listing
):
    """id: ADR-0008"""
    corpus(tmp_path)

    text, payload = answer(tmp_path, text="ende", word_list=listing)

    assert (
        "Inside longer words by letters only, 5 passage(s): Legende 2, Dividende 1, Spende 1, übersendet 1. "
        "--letters-only lists them." in text
    )
    assert payload["inside_by_letters_only_words"] == [
        {"word": "Legende", "passages": 2},
        {"word": "Dividende", "passages": 1},
        {"word": "Spende", "passages": 1},
        {"word": "übersendet", "passages": 1},
    ]
    assert payload["inside_by_letters_only_more_words"] == 0
    # The part list stays empty: nothing of this is a compound with "ende".
    assert "inside a compound, as a part" not in text


def test_the_json_names_the_list_its_digest_and_its_word_count(tmp_path, listing):
    """id: ADR-0008"""
    corpus(tmp_path)

    _, payload = answer(tmp_path, text="frist", word_list=listing)

    loaded = word_list.load(listing)
    assert payload["word_list"] == {
        "path": listing,
        "digest": loaded.digest,
        "words": loaded.count,
    }
    assert {p["inside_kind"] for u in payload["units"] for p in u["passages"]} == {
        "part"
    }


def test_passages_caps_all_three_lists_together(tmp_path, listing):
    """id: ADR-0008"""
    filler = "\n\n" + "x " * 700 + "\n\n"
    body = (
        "Der Tag ist da."
        + filler
        + "Am Freitag ist es so."
        + filler
        + "In der Etage ist es ruhig.\n"
    )
    mail(tmp_path, "2018-06-08_0900_a_0001", body=body)
    fts(tmp_path)

    def shown(**spec):
        _, payload = answer(tmp_path, text="tag", word_list=listing, **spec)
        return [
            (p["inside_kind"] if p["inside_a_longer_word"] else "word")
            for u in payload["units"]
            for p in u["passages"]
        ]

    assert shown(passages=3, letters_only=True) == ["word", "part", "letters_only"]
    assert shown(passages=2, letters_only=True) == ["word", "part"]
    assert shown(passages=1, letters_only=True) == ["word"]
    assert shown(passages=3) == ["word", "part"]
    assert shown(passages=0) == []


def test_no_list_is_today_s_output_plus_one_note(tmp_path):
    """id: ADR-0008"""
    from dataclasses import replace

    from email_to_disk.index.query_text import render_text

    corpus(tmp_path)
    spec = QuerySpec(text="ende")

    result = ask(tmp_path, text="ende")
    [note] = [n for n in result.notes if "search.word_list" in n]
    assert "letters only" in note
    without = replace(result, notes=[n for n in result.notes if n != note])

    # The text differs by that note's line and nothing else: same units, same headings, same summary.
    full, plain = render_text(result, spec), render_text(without, spec)
    assert full.splitlines() == [*plain.splitlines(), f"note: {note}"]
    assert "inside a longer word:" in full
    assert "by the word list" not in plain and "by letters only" not in plain
    # The JSON likewise: that note, and no new key, here or on a passage.
    payload, bare = render_json(result, spec), render_json(without, spec)
    assert payload["notes"] == [*bare["notes"], note]
    assert {**payload, "notes": []} == {**bare, "notes": []}
    assert payload.keys() == bare.keys()
    assert not any(
        "by_letters_only" in key or "as_a_part" in key or key == "word_list"
        for key in payload
    )
    assert all("inside_kind" not in p for u in payload["units"] for p in u["passages"])


def test_no_list_and_no_inside_hit_adds_no_note_at_all(tmp_path):
    """id: ADR-0008"""
    corpus(tmp_path)

    assert not [n for n in ask(tmp_path, text="Nachricht").notes if "word_list" in n]
    assert not [n for n in ask(tmp_path, text="gibtesnicht").notes if "word_list" in n]


@pytest.mark.parametrize("which", ["missing", "url"])
def test_a_missing_or_refused_list_is_a_note_and_the_old_labels(tmp_path, which):
    """id: ADR-0008"""
    corpus(tmp_path)
    value = (
        str(tmp_path.parent / "no-such-list.txt")
        if which == "missing"
        else "http://example.invalid/list.txt"
    )

    text, payload = answer(tmp_path, text="ende", word_list=value)

    assert any("search.word_list" in n for n in payload["notes"])
    assert (
        "word_list" not in payload
        and "matched_passages_inside_a_longer_word_as_a_part" not in payload
    )
    assert "inside a longer word:" in text and "by the word list" not in text
    assert payload["matched_passages_inside_a_longer_word"] == 5


def test_stop_words_and_short_words_behave_as_before(tmp_path, listing):
    """id: ADR-0008"""
    mail(
        tmp_path,
        "2018-06-08_0900_a_0001",
        body="Das fordert die Kündigungsfrist ein.\n",
    )
    fts(tmp_path)
    for text in ["der", "und", "ie", "der und frist"]:
        assert answer(tmp_path, text=text, word_list=listing) == answer(
            tmp_path, text=text
        )
    assert ask(tmp_path, text="der", word_list=listing).matched_passages_inside == 0


def test_a_term_that_holds_as_a_word_still_counts_beside_a_compound_part(
    tmp_path, listing
):
    """id: ADR-0008"""
    mail(tmp_path, "2018-06-08_0900_a_0001", body="Die Mietzahlung hat eine Frist.\n")
    mail(tmp_path, "2018-06-09_0900_b_0002", body="Die Übersendung hat eine Frist.\n")
    fts(tmp_path)

    _, payload = answer(tmp_path, text="zahlung frist", word_list=listing)

    assert counts(payload) == (1, 1, 0)


def test_the_vocabulary_that_cannot_be_read_is_said_and_the_old_labels_stay(
    tmp_path, listing, monkeypatch
):
    """id: ADR-0008"""
    from email_to_disk.index import inside_parts

    corpus(tmp_path)

    def unreadable(*_a, **_k):
        raise inside_parts.VocabularyError("no such module: fts5vocab")

    monkeypatch.setattr(inside_parts, "vocabulary", unreadable)

    text, payload = answer(tmp_path, text="ende", word_list=listing)

    assert any(
        "vocabulary" in n and "no such module: fts5vocab" in n for n in payload["notes"]
    )
    assert "inside a longer word:" in text and "by the word list" not in text
    assert payload["matched_passages_inside_a_longer_word"] == 5


def test_run_query_reads_the_setting_and_prints_the_new_keys(
    tmp_path, settings_for, listing, capsys
):
    """id: ADR-0008"""
    corpus(tmp_path)

    run_query(
        settings_for(tmp_path, **{"search.word_list": listing}),
        args(text="frist", json=True),
    )
    payload = json.loads(capsys.readouterr().out)

    assert counts(payload) == (2, 2, 0)
    assert payload["word_list"]["path"] == listing


def test_the_letters_only_flag_is_read_and_not_saved(tmp_path, settings_for):
    """id: ADR-0008"""
    assert spec_from_args(args(text="tag", letters_only=True)).letters_only is True
    assert spec_from_args(args(text="tag")).letters_only is False

    corpus(tmp_path)
    run_query(
        settings_for(tmp_path), args(text="tag", save_as="tags", letters_only=True)
    )
    stored = json.loads((tmp_path / "queries.json").read_text(encoding="utf-8"))
    assert "letters_only" not in stored["queries"]["tags"]


def test_the_flag_without_text_or_without_a_list_says_what_it_did(tmp_path):
    """id: ADR-0008"""
    corpus(tmp_path)

    assert any(
        "--letters-only" in n
        for n in ask(tmp_path, kinds=("deadline",), letters_only=True).notes
    )
    without_list = ask(tmp_path, text="ende", letters_only=True)
    assert any(
        "--letters-only" in n and "no word list" in n for n in without_list.notes
    )


# ---------------------------------------------------------------------------
# The reader's limits (review F4)
# ---------------------------------------------------------------------------


def test_a_path_that_is_not_a_regular_file_is_a_note_and_is_never_opened(
    tmp_path, monkeypatch
):
    """id: ADR-0008"""
    import os

    fifo = tmp_path / "pipe"
    if not hasattr(os, "mkfifo"):
        pytest.skip("no fifo on this platform")
    os.mkfifo(fifo)

    def forbidden(*_a, **_k):
        raise AssertionError("a fifo must not be opened: it blocks")

    monkeypatch.setattr(Path, "read_bytes", forbidden)
    monkeypatch.setattr(Path, "open", forbidden)
    monkeypatch.setattr("builtins.open", forbidden)
    monkeypatch.setattr(os, "open", forbidden)

    loaded = word_list.load(str(fifo))

    assert not loaded.usable and "not a regular file" in loaded.note


def test_a_file_over_the_size_cap_is_a_note_and_is_not_read(tmp_path, monkeypatch):
    """id: ADR-0008"""
    big = tmp_path / "big.txt"
    big.write_text("Haus\n", encoding="utf-8")
    monkeypatch.setattr(word_list, "MAXIMUM_BYTES", 4)

    loaded = word_list.load(str(big))

    assert not loaded.usable
    assert "larger than" in loaded.note and "4 bytes" in loaded.note


def test_the_size_cap_admits_the_real_thesaurus_with_room_to_spare():
    # The OpenThesaurus text is about 4 MB (82 MB of memory); distinct words cost about 35 times their size, so
    # the cap is twice that file, not more: 8 MiB of distinct words held 285 MB in the measurement.
    """id: ADR-0008"""
    assert 2 * 4_100_000 <= word_list.MAXIMUM_BYTES <= 8 * 1024 * 1024


def test_a_binary_file_is_not_a_word_list(tmp_path):
    """id: ADR-0008"""
    path = tmp_path / "blob.bin"
    path.write_bytes(b"\x00\x01Haus\x00\xff\xfe" * 50)

    loaded = word_list.load(str(path))

    assert not loaded.usable and "not text" in loaded.note


def test_a_file_whose_only_words_are_not_words_is_not_usable(tmp_path):
    """id: ADR-0008"""
    path = tmp_path / "noise.txt"
    path.write_text("# c\n12 34\nab\n-- ++\n", encoding="utf-8")

    loaded = word_list.load(str(path))

    assert not loaded.usable and "no usable word" in loaded.note


# ---------------------------------------------------------------------------
# A unit found only by coincidence, the cap, the workshop and the notes (review F6, F7, F9)
# ---------------------------------------------------------------------------


def test_a_unit_found_only_by_letters_says_so_and_names_the_words(tmp_path, listing):
    """id: ADR-0008"""
    corpus(tmp_path)

    text, payload = answer(tmp_path, text="tag", word_list=listing)
    by_path = {u["path"]: u for u in payload["units"]}
    etage = next(u for path, u in by_path.items() if "_k_" in path)
    freitag = next(u for path, u in by_path.items() if "_m_" in path)

    assert etage["found_only_by_letters"] == ["Etage"]
    assert freitag["found_only_by_letters"] == []
    assert text.count("found only inside a longer word, by letters: Etage") == 1
    assert "found only inside a longer word, by letters: Freitag" not in text


def test_the_unit_line_names_each_word_of_a_unit_once_with_its_spelling(
    tmp_path, listing
):
    """id: ADR-0008"""
    mail(
        tmp_path,
        "2018-06-08_0900_a_0001",
        body="Die Legende steht dort.\n\nDie Legende fehlt und die Spende kam.\n",
    )
    fts(tmp_path)

    text, payload = answer(tmp_path, text="ende", word_list=listing, letters_only=True)

    assert payload["units"][0]["found_only_by_letters"] == ["Legende", "Spende"]
    assert "found only inside a longer word, by letters: Legende, Spende" in text


def test_a_unit_that_also_holds_the_word_whole_is_not_marked(tmp_path, listing):
    """id: ADR-0008"""
    filler = "\n\n" + "x " * 700 + "\n\n"
    mail(
        tmp_path,
        "2018-06-08_0900_a_0001",
        body="Das Ende ist da." + filler + "Die Legende steht dort.\n",
    )
    fts(tmp_path)

    text, payload = answer(tmp_path, text="ende", word_list=listing)

    assert payload["units"][0]["found_only_by_letters"] == []
    assert "found only inside" not in text


def test_without_a_list_no_unit_carries_the_new_key_or_line(tmp_path):
    """id: ADR-0008"""
    corpus(tmp_path)

    text, payload = answer(tmp_path, text="ende")

    assert all("found_only_by_letters" not in unit for unit in payload["units"])
    assert "found only inside" not in text


def test_the_more_words_count_says_when_it_is_capped(tmp_path, listing, monkeypatch):
    """id: ADR-0008"""
    from email_to_disk.index import inside_parts

    monkeypatch.setattr(inside_parts, "NAMED", 2)
    monkeypatch.setattr(inside_parts, "CONSIDERED", 3)
    corpus(tmp_path)

    text, payload = answer(tmp_path, text="ende", word_list=listing)

    # Four coincidence words hold "ende" in the corpus; only three are counted, two are named.
    assert "and at least 1 more word(s)" in text
    assert payload["inside_by_letters_only_more_words"] == 1
    assert payload["inside_by_letters_only_more_words_capped"] is True


def test_an_uncapped_count_is_said_as_it_was(tmp_path, listing, monkeypatch):
    """id: ADR-0008"""
    from email_to_disk.index import inside_parts

    monkeypatch.setattr(inside_parts, "NAMED", 2)
    corpus(tmp_path)

    text, payload = answer(tmp_path, text="ende", word_list=listing)

    assert "and 2 more word(s)" in text and "at least" not in text
    assert payload["inside_by_letters_only_more_words_capped"] is False


def test_the_workshop_applies_the_configured_list_and_never_one_from_the_request(
    tmp_path, settings_for, listing
):
    """id: ADR-0008"""
    from tests.test_serve import _req
    from email_to_disk.serve.http import dispatch

    corpus(tmp_path)
    settings = settings_for(tmp_path, **{"search.word_list": listing})

    body = json.loads(
        dispatch(
            tmp_path, _req("POST", "/api/query", {"text": "ende"}), settings=settings
        ).body
    )
    forged = json.loads(
        dispatch(
            tmp_path,
            _req("POST", "/api/query", {"text": "ende", "word_list": "/etc/passwd"}),
            settings=settings,
        ).body
    )

    assert body["word_list"]["words"] == word_list.load(listing).count
    assert body["matched_passages_inside_a_longer_word_by_letters_only"] == 5
    assert forged["word_list"] == body["word_list"]
    assert not any("No word list is set" in n for n in body["notes"])


def test_the_workshop_without_a_configured_list_says_none_is_set(
    tmp_path, settings_for
):
    """id: ADR-0008"""
    from tests.test_serve import _req
    from email_to_disk.serve.http import dispatch

    corpus(tmp_path)

    body = json.loads(
        dispatch(
            tmp_path,
            _req("POST", "/api/query", {"text": "ende"}),
            settings=settings_for(tmp_path),
        ).body
    )

    assert any("No word list is set" in n for n in body["notes"])


def test_an_unreadable_vocabulary_names_the_real_error(tmp_path, listing, monkeypatch):
    """id: ADR-0008"""
    from email_to_disk.index import inside_parts

    corpus(tmp_path)
    monkeypatch.setattr(inside_parts, "_VOCAB", "temp.no such table!")

    _, payload = answer(tmp_path, text="ende", word_list=listing)

    [note] = [n for n in payload["notes"] if "vocabulary" in n]
    assert "no fts5vocab" not in note
    assert "syntax error" in note or "unrecognized" in note or "near" in note


def test_a_note_about_the_list_names_it_as_a_path_in_the_archive_when_it_is_in_one(
    tmp_path,
):
    """id: ADR-0008"""
    corpus(tmp_path)
    inside = tmp_path / "lists" / "words.txt"

    _, payload = answer(tmp_path, text="ende", word_list=str(inside))

    [note] = [n for n in payload["notes"] if "search.word_list" in n]
    assert "(lists/words.txt)" in note and str(tmp_path) not in note


def test_a_note_about_a_list_outside_the_archive_names_it_as_given(tmp_path):
    """id: ADR-0008"""
    corpus(tmp_path / "box")
    outside = tmp_path / "elsewhere" / "words.txt"

    _, payload = answer(tmp_path / "box", text="ende", word_list=str(outside))

    [note] = [n for n in payload["notes"] if "search.word_list" in n]
    assert str(outside) in note


def test_the_bulk_parse_reads_tags_crlf_comments_and_umlauts_as_the_line_by_line_one_did():
    """id: ADR-0008"""
    text = (
        "# a comment; Kommentar\r\n"
        "Frist;Termin (ugs.);Zahlung (a) (b);Bar (x) mehr;(ugs.) Plan\r\n"
        "  Äpfel ; Straße;Über (geh.)\r\n"
        "ab;12;Haus Tür;Nord-Süd\r\n"
    )

    assert word_list.parse(text) == frozenset(
        {"frist", "termin", "zahlung", "plan", "apfel", "strasse", "uber"}
    )


# ---- the reader's line ends, BOM and encoding ----------------------------------------------------


@pytest.mark.parametrize("ending", ["\n", "\r\n", "\r"])
def test_every_line_end_separates_words(ending):
    """id: ADR-0008"""
    assert word_list.parse(ending.join(["Haus", "Frist", "Kosten", ""])) == frozenset(
        {"haus", "frist", "kosten"}
    )


def test_a_byte_order_mark_does_not_cost_the_first_word(tmp_path):
    """id: ADR-0008"""
    path = tmp_path / "bom.txt"
    path.write_bytes("\ufeffHaus\r\nFrist\r\n".encode("utf-8"))

    loaded = word_list.load(str(path))

    assert loaded.usable and loaded.words == frozenset({"haus", "frist"})


@pytest.mark.parametrize(
    "raw", ["Fenster\nTür\n".encode("latin-1"), bytes(range(1, 200)) * 40]
)
def test_a_file_that_is_not_utf8_is_not_text(tmp_path, raw):
    """id: ADR-0008"""
    path = tmp_path / "latin.txt"
    path.write_bytes(raw)

    loaded = word_list.load(str(path))

    assert not loaded.usable and "is not UTF-8 text" in loaded.note
