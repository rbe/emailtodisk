"""Feature 42, module 8: a word inside a compound is found, and listed as the weaker match it is.

``query --text Zahlung`` finds "Zahlungen" by prefix (module 6). A second,
contentless FTS5 table with the trigram tokenizer finds the word *inside* a
longer one ("Mietzahlung"): those rows are listed after the first pass's, under
"inside a longer word", and never replace or repeat a first-pass row.
"""

from __future__ import annotations

import sqlite3
import unicodedata
from datetime import datetime
from pathlib import Path

import pytest

from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.index import trigram
from email_to_disk.index.query_command import open_index
from email_to_disk.index.query_json import render_json
from email_to_disk.index.query_spec import QuerySpec
from tests.fixtures.chat import WHATSAPP_VOICE_FILE, whatsapp_voice_note
from tests.test_passages import (
    ANNA,
    ORIGINAL,
    RALF,
    REPLY_TIGHT,
    SAID,
    SUMMER,
    event,
    mail,
    save,
    sidecar,
)
from tests.test_query_text import answer, ask, chat, fts, paths

HEADING = "inside a longer word"


@pytest.fixture(autouse=True)
def _needs_trigram(request):
    if "degraded" in request.node.name:
        return
    if not trigram.has_trigram(sqlite3.connect(":memory:")):
        pytest.skip("this SQLite has no trigram tokenizer")


def inside(root: Path, **spec) -> dict[str, bool]:
    """Each shown passage's text, by unit, with whether it is listed as inside a longer word."""
    _, payload = answer(root, **spec)
    return {
        passage["snippet"]: passage["inside_a_longer_word"]
        for unit in payload["units"]
        for passage in unit["passages"]
    }


def test_mietzahlung_is_found_by_zahlung_and_listed_as_inside_a_longer_word(tmp_path):
    """id: ADR-0008"""
    compound = mail(
        tmp_path, "2018-06-08_0900_a_0001", body="Die Mietzahlung ist fällig.\n"
    )
    word = mail(tmp_path, "2018-06-09_0900_b_0002", body="Die Zahlung ist fällig.\n")
    fts(tmp_path)

    assert paths(tmp_path, text="Zahlung") == sorted([compound.name, word.name])
    text, payload = answer(tmp_path, text="Zahlung")
    flags = {
        u["path"]: [p["inside_a_longer_word"] for p in u["passages"]]
        for u in payload["units"]
    }
    assert flags == {compound.name: [True], word.name: [False]}
    assert (
        payload["matched_passages"] == 1
        and payload["matched_passages_inside_a_longer_word"] == 1
    )
    assert text.count(f"{HEADING}:") == 1
    assert (
        text.index("Die **Zahlung**")
        < text.index(f"{HEADING}:")
        < text.index("Miet**zahlung**")
    )
    # A hit stays one row: found by the word pass, it is not found again by the second.
    assert ask(tmp_path, text="Zahlung").matched_passages == 1


@pytest.mark.parametrize("text", ["zahlung", "ZAHLUNG", "Zahlung"])
def test_case_is_folded(tmp_path, text):
    """id: ADR-0008"""
    mail(tmp_path, "2018-06-08_0900_a_0001", body="Die MIETZAHLUNG ist fällig.\n")
    fts(tmp_path)

    assert list(inside(tmp_path, text=text).values()) == [True]


def test_sharp_s_and_diacritics_are_folded_like_the_word_table(tmp_path):
    """id: ADR-0008"""
    mail(tmp_path, "2018-06-08_0900_a_0001", body="Die Gartenstraße ist gesperrt.\n")
    mail(tmp_path, "2018-06-09_0900_b_0002", body="Die Hausmüllabfuhr kommt.\n")
    fts(tmp_path)

    assert len(paths(tmp_path, text="strasse")) == 1
    assert len(paths(tmp_path, text="STRAßE")) == 1
    assert len(paths(tmp_path, text="mull")) == 1
    assert len(paths(tmp_path, text="müll")) == 1
    assert list(inside(tmp_path, text="strasse").values()) == [True]


def test_a_word_at_the_start_the_middle_and_the_end_of_a_compound(tmp_path):
    """id: ADR-0008"""
    mail(tmp_path, "2018-06-08_0900_a_0001", body="Zahlungsfrist läuft.\n")
    mail(tmp_path, "2018-06-09_0900_b_0002", body="Mietzahlungsfrist läuft.\n")
    mail(tmp_path, "2018-06-10_0900_c_0003", body="Mietzahlung läuft.\n")
    fts(tmp_path)

    assert inside(tmp_path, text="Zahlung") == {
        "Zahlungsfrist läuft.": False,
        "Mietzahlungsfrist läuft.": True,
        "Mietzahlung läuft.": True,
    }


def test_a_word_of_two_characters_gets_no_second_pass(tmp_path):
    """id: ADR-0008"""
    mail(tmp_path, "2018-06-08_0900_a_0001", body="Der Mieter zahlt.\n")
    fts(tmp_path)

    assert paths(tmp_path, text="ie") == []
    assert paths(tmp_path, text="ie Mieter") == []


@pytest.mark.parametrize(
    "text",
    [
        "Zahlung OR Miete",
        "NOT Zahlung",
        'Zahlung" OR "x',
        "Zahlung NEAR(a b)",
        "-Zahlung:",
        "*",
        '"',
    ],
)
def test_fts5_operators_in_the_input_are_words_and_widen_nothing(tmp_path, text):
    """id: ADR-0008"""
    mail(tmp_path, "2018-06-08_0900_a_0001", body="Die Mietzahlung ist da.\n")
    fts(tmp_path)

    ask(tmp_path, text=text)
    assert paths(tmp_path, text="Zahlung OR Miete") == []
    assert paths(tmp_path, text="NOT Zahlung") == []
    assert paths(tmp_path, text="-Zahlung:") != []


def test_said_by_holds_for_a_second_pass_hit_itself(tmp_path):
    """id: ADR-0008"""
    unit = mail(
        tmp_path,
        "2018-06-07_1000_anna_0001",
        body="Die Mietzahlung ist offen.\n",
        sender=ANNA,
        to=RALF,
        sent=datetime(2018, 6, 7, 10, 0, tzinfo=SUMMER),
    )
    other = mail(
        tmp_path,
        "2018-06-08_1000_ralf_0002",
        body="Die Mietzahlung ist da.\n",
        sender=RALF,
        to=ANNA,
        sent=datetime(2018, 6, 8, 10, 0, tzinfo=SUMMER),
    )
    fts(tmp_path)

    assert paths(tmp_path, said_by=("anna@example.test",), text="Zahlung") == [
        unit.name
    ]
    assert paths(tmp_path, said_by=("ralf@example.test",), text="Zahlung") == [
        other.name
    ]
    assert paths(tmp_path, said_by=("nobody@example.test",), text="Zahlung") == []
    assert paths(tmp_path, said_to=("anna@example.test",), text="Zahlung") == [
        other.name
    ]
    assert paths(tmp_path, said_since="2018-06-08", text="Zahlung") == [other.name]
    assert paths(tmp_path, said_until="2018-06-07", text="Zahlung") == [unit.name]


def test_a_quoted_copy_in_the_second_pass_is_hidden_and_counted(tmp_path):
    """id: ADR-0008"""
    original = mail(
        tmp_path,
        "2018-06-07_1000_orig_0001",
        body=ORIGINAL.replace("zahlen", "Mietzahlung"),
        sender=ANNA,
        to=RALF,
        sent=datetime(2018, 6, 7, 10, 0, tzinfo=SUMMER),
        message_id="original",
    )
    reply = mail(
        tmp_path,
        "2018-06-08_0900_reply_0002",
        body=REPLY_TIGHT.replace("zahlen", "Mietzahlung"),
        replies_to="original",
    )
    fts(tmp_path)

    hidden = ask(tmp_path, said_by=("anna@example.test",), text="Zahlung")
    assert [u.path for u in hidden.units] == [original.name]
    assert hidden.passage_copies_hidden == 1
    shown = ask(
        tmp_path,
        said_by=("anna@example.test",),
        text="Zahlung",
        with_quoted_copies=True,
    )
    assert sorted(u.path for u in shown.units) == sorted([original.name, reply.name])


def test_a_transcript_passage_keeps_its_marks_in_the_second_list(
    tmp_path, settings_for
):
    """id: ADR-0008"""
    said = SAID.replace("Unterlagen", "Mietunterlagen")
    root = chat(tmp_path, settings_for, whatsapp_voice_note())
    [unit] = ArchiveStorage(root).list_unit_dirs()
    name = sidecar(
        unit, WHATSAPP_VOICE_FILE, f"{said}.\n", transcribed=True, suspect=(said,)
    )
    save(unit, event(said, file=name))
    fts(root)

    text, payload = answer(root, said_by=("Anna",), text="Unterlagen")

    [passage] = payload["units"][0]["passages"]
    assert passage["inside_a_longer_word"] is True
    assert passage["from_transcript"] is True and passage["suspect"] is True
    assert [p["value"] for p in passage["roles"]["speaker"]] == ["Anna"]
    assert HEADING in text and "possibly not speech" in text
    [(a, b)] = passage["highlights"]
    assert passage["snippet"][a:b] == "unterlagen"


def test_passages_and_relevance_keep_working(tmp_path):
    """id: ADR-0008"""
    body = (
        "\n\n".join(f"Absatz {n}: die Mietzahlung." + " füllt" * 250 for n in range(5))
        + "\n"
    )
    mail(tmp_path, "2018-06-08_0900_long_0001", body=body)
    mail(tmp_path, "2018-06-09_0900_w_0002", body="Die Zahlung.\n")
    fts(tmp_path)

    assert len(ask(tmp_path, text="Zahlung", passages=1).units[1].passages) == 1
    result = ask(tmp_path, text="Zahlung", by_relevance=True)
    # The unit holding the word itself ranks before the unit holding it inside a compound.
    assert result.units[0].path == "2018-06-09_0900_w_0002"
    assert ask(tmp_path, text="Zahlung", passages=0).matched_passages == 1


def test_a_quoted_phrase_is_first_pass_only(tmp_path):
    """id: ADR-0008"""
    mail(tmp_path, "2018-06-08_0900_a_0001", body="Die Mietzahlung ist da.\n")
    fts(tmp_path)

    assert paths(tmp_path, text='"Zahlung"') == []
    assert paths(tmp_path, text="4711") == []


def test_the_index_builds_a_contentless_trigram_table(tmp_path):
    """id: ADR-0008"""
    mail(tmp_path, "2018-06-08_0900_a_0001", body="Die Mietzahlung ist da.\n")
    fts(tmp_path)
    conn = open_index(tmp_path)
    try:
        [(sql,)] = conn.execute(
            "SELECT sql FROM sqlite_master WHERE name = 'passages_trigram'"
        )
        assert "trigram" in sql and "content=''" in sql.replace(" ", "")
        assert (
            conn.execute(
                "SELECT count(*) FROM passages_trigram WHERE passages_trigram MATCH '\"zahlung\"'"
            ).fetchone()[0]
            == 1
        )
    finally:
        conn.close()


def test_without_the_tokenizer_before_3_45_diacritics_are_folded_in_python(
    tmp_path, monkeypatch
):
    """id: ADR-0008"""
    monkeypatch.setattr(trigram, "accepts_remove_diacritics", lambda conn: False)
    mail(
        tmp_path,
        "2018-06-08_0900_a_0001",
        body="Die Hausmüllabfuhr und die Gartenstraße.\n",
    )
    fts(tmp_path)

    assert list(inside(tmp_path, text="MULL").values()) == [True]
    assert list(inside(tmp_path, text="strasse").values()) == [True]


def test_the_degraded_path_without_the_tokenizer_says_so_and_keeps_the_first_pass(
    tmp_path, monkeypatch
):
    """id: ADR-0008"""
    monkeypatch.setattr(trigram, "has_trigram", lambda conn: False)
    compound = mail(
        tmp_path, "2018-06-08_0900_a_0001", body="Die Mietzahlung ist da.\n"
    )
    word = mail(tmp_path, "2018-06-09_0900_b_0002", body="Die Zahlung ist da.\n")
    fts(tmp_path)

    result = ask(tmp_path, text="Zahlung")
    assert [u.path for u in result.units] == [word.name]
    notes = [n for n in result.notes if "trigram" in n]
    assert len(notes) == 1
    assert compound.name not in [u.path for u in result.units]
    # Said once, and only when a word could have had a second pass.
    assert not [n for n in ask(tmp_path, text="ie").notes if "trigram" in n]
    conn = open_index(tmp_path)
    try:
        assert not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE name = 'passages_trigram'"
        ).fetchall()
    finally:
        conn.close()


def test_the_workshop_labels_a_second_pass_blurb(tmp_path):
    """id: ADR-0008"""
    from tests.test_query_page_statements import _js

    mail(tmp_path, "2018-06-08_0900_a_0001", body="Die Mietzahlung ist da.\n")
    mail(tmp_path, "2018-06-09_0900_b_0002", body="Die Zahlung ist da.\n")
    fts(tmp_path)
    _, payload = answer(tmp_path, text="Zahlung")
    by_path = {u["path"]: u for u in payload["units"]}

    out = _js(
        {
            "weak": ["passageWho", [by_path["2018-06-08_0900_a_0001"]]],
            "plain": ["passageWho", [by_path["2018-06-09_0900_b_0002"]]],
        }
    )

    assert HEADING in out["weak"]
    assert HEADING not in out["plain"]


# Review fixes after module 8.

WIDE = "qb́"  # three code points, two characters once the mark is folded away


@pytest.mark.parametrize("python_fold", [False, True])
def test_a_word_that_folds_under_three_characters_never_widens_the_search(
    tmp_path, monkeypatch, python_fold
):
    """id: ADR-0008"""
    if python_fold:
        monkeypatch.setattr(trigram, "accepts_remove_diacritics", lambda conn: False)
    mail(tmp_path, "2018-06-08_0900_a_0001", body="Die Mietzahlung ist da.\n")
    mail(tmp_path, "2018-06-09_0900_b_0002", body="Die Zahlung ist da.\n")
    fts(tmp_path)

    assert paths(tmp_path, text=f"Zahlung {WIDE}") == []
    result = ask(tmp_path, text=f"Zahlung {WIDE}")
    assert result.matched_passages_inside == 0


def test_a_word_that_folds_short_still_holds_by_the_word_table(tmp_path):
    """id: ADR-0008"""
    mail(tmp_path, "2018-06-08_0900_a_0001", body="Die Mietzahlung und qb́ sind da.\n")
    mail(tmp_path, "2018-06-09_0900_b_0002", body="Die Mietzahlung ist da.\n")
    fts(tmp_path)

    # The row holding the word is still found; the row without it is not.
    assert paths(tmp_path, text=f"Zahlung {WIDE}") == ["2018-06-08_0900_a_0001"]


@pytest.mark.parametrize("how", [trigram.TOKENIZER, trigram.PYTHON])
@pytest.mark.parametrize(
    "text",
    [
        f"Zahlung {WIDE}",
        "x̂y Zahlung",
        "ß Zahlung",
        "ßa Zahlung",
        "ﬁx Zahlung",
        "Zahlung abc",
        "ABC",
    ],
)
def test_no_term_reaches_the_trigram_match_under_three_folded_characters(text, how):
    """id: ADR-0008"""
    import re

    from email_to_disk.index.text_query import parse

    expression = trigram.match_expression(parse(text), how)
    for term in re.findall(r'"([^"]*)"', expression):
        stripped = "".join(
            c
            for c in unicodedata.normalize("NFD", term)
            if not unicodedata.combining(c)
        )
        assert len(stripped) >= 3, (text, term)


def test_passages_caps_the_whole_list_under_a_unit(tmp_path):
    """id: ADR-0008"""
    pad = " füllt" * 250
    sentences = [
        "Die Zahlung ist da.",
        "Die Mietzahlung ist da.",
        "Die Zahlungen sind da.",
        "Die Hauszahlung.",
    ]
    body = "\n\n".join(s + pad for s in sentences) + "\n"
    mail(tmp_path, "2018-06-08_0900_a_0001", body=body)
    fts(tmp_path)

    def shown(n: int) -> list[bool]:
        return [
            p.inside_word
            for p in ask(tmp_path, text="Zahlung", passages=n).units[0].passages
        ]

    assert shown(1) == [False]
    assert shown(2) == [False, False]
    assert shown(3) == [False, False, True]
    assert len(shown(10)) == 4
    full = ask(tmp_path, text="Zahlung", passages=1)
    assert (full.matched_passages, full.matched_passages_inside) == (2, 2)


def test_the_help_says_what_the_second_pass_and_the_caps_do():
    """id: ADR-0008"""
    from email_to_disk.cli import build_parser

    actions = {
        a.dest: a.help
        for a in build_parser()._subparsers._group_actions[0].choices["query"]._actions
    }
    text = " ".join(actions["text"].split())
    assert "inside a longer word" in text and "three" in text
    passages = " ".join(actions["passages"].split())
    assert "in total" in passages and "inside a longer word" in passages
    relevance = " ".join(actions["by_relevance"].split())
    assert "inside a longer word" in relevance


def test_only_the_words_of_the_second_pass_are_highlighted_inside_words(tmp_path):
    """id: ADR-0008"""
    mail(
        tmp_path,
        "2018-06-08_0900_a_0001",
        body="Die Mietzahlung ist ab Habicht und Abend.\n",
    )
    fts(tmp_path)
    _, payload = answer(tmp_path, text="Zahlung ab")
    [passage] = payload["units"][0]["passages"]
    assert passage["inside_a_longer_word"] is True
    assert [passage["snippet"][a:b] for a, b in passage["highlights"]] == [
        "zahlung",
        "ab",
    ]


def test_a_lone_surrogate_in_the_text_is_dropped_not_a_crash(tmp_path):
    """id: ADR-0008"""
    from email_to_disk.index.text_query import parse

    mail(tmp_path, "2018-06-08_0900_a_0001", body="Die Zahlung ist da.\n")
    fts(tmp_path)

    assert [t.text for t in parse("Zah\ud800lung").terms] == ["Zahlung"]
    assert paths(tmp_path, text="Zah\ud800lung") == ["2018-06-08_0900_a_0001"]


def test_a_dropped_byte_in_the_text_is_said(tmp_path):
    """id: ADR-0008"""
    mail(tmp_path, "2018-06-08_0900_a_0001", body="Die Zahlung ist da.\n")
    fts(tmp_path)

    _, said = answer(tmp_path, text="Zah\ud800lung")
    _, plain = answer(tmp_path, text="Zahlung")

    assert any("not text" in note for note in said["notes"])
    assert not any("not text" in note for note in plain["notes"])


# --- Stop words: no second pass for a function word (owner decision of 2026-11-22) ---

STOP_NOTE = "inside longer words"


def _stop_notes(result) -> list[str]:
    return [n for n in result.notes if STOP_NOTE in n]


def test_der_finds_the_word_but_not_the_inside_of_other_words(tmp_path):
    """id: ADR-0008"""
    mail(tmp_path, "2018-06-08_0900_a_0001", body="Er fordert die Zahlung.\n")
    mail(
        tmp_path, "2018-06-09_0900_b_0002", body="Die geänderten Bedingungen gelten.\n"
    )
    word = mail(tmp_path, "2018-06-10_0900_c_0003", body="Der Mieter zahlt.\n")
    fts(tmp_path)

    assert paths(tmp_path, text="der") == [word.name]
    result = ask(tmp_path, text="der")
    assert result.matched_passages == 1 and result.matched_passages_inside == 0


def test_und_does_not_find_kuendigungsfrist(tmp_path):
    """id: ADR-0008"""
    mail(tmp_path, "2018-06-08_0900_a_0001", body="Die Kündigungsfrist läuft.\n")
    fts(tmp_path)

    assert paths(tmp_path, text="und") == []
    assert paths(tmp_path, text="frist") != []


def test_content_words_keep_their_second_pass(tmp_path):
    """id: ADR-0008"""
    mail(tmp_path, "2018-06-08_0900_a_0001", body="Die Mietzahlung ist da.\n")
    mail(tmp_path, "2018-06-09_0900_b_0002", body="Die Kündigungsfrist läuft.\n")
    fts(tmp_path)

    assert len(paths(tmp_path, text="Zahlung")) == 1
    assert list(inside(tmp_path, text="frist").values()) == [True]


def test_a_stop_word_beside_a_content_word_still_has_to_hold_as_a_word(tmp_path):
    """id: ADR-0008"""
    holds = mail(tmp_path, "2018-06-08_0900_a_0001", body="Der Mietvertrag endet.\n")
    lacks = mail(tmp_path, "2018-06-09_0900_b_0002", body="Dieser Mietvertrag endet.\n")
    fts(tmp_path)

    assert inside(tmp_path, text="der Vertrag") == {"Der Mietvertrag endet.": True}
    assert paths(tmp_path, text="der Vertrag") == [holds.name]
    assert lacks.name not in paths(tmp_path, text="der Vertrag")


@pytest.mark.parametrize("text", ["DER", "Der", "für", "FÜR", "über", "ÜBER"])
def test_case_and_diacritics_of_a_stop_word_are_caught(tmp_path, text):
    """id: ADR-0008"""
    mail(
        tmp_path,
        "2018-06-08_0900_a_0001",
        body="Die Hoffürsorge und die Mietübernahme.\n",
    )
    mail(tmp_path, "2018-06-09_0900_b_0002", body="Er fordert die Zahlung der Miete.\n")
    fts(tmp_path)

    # "fordert" holds "der" inside: at HEAD DER/Der find it as an inside hit.
    assert not [v for v in inside(tmp_path, text=text).values() if v]
    assert _stop_notes(ask(tmp_path, text=text))
    if text.lower() in {"für", "über"}:
        assert paths(tmp_path, text=text) == []


def test_the_note_names_the_stop_words_once(tmp_path):
    """id: ADR-0008"""
    mail(tmp_path, "2018-06-08_0900_a_0001", body="Der Mietvertrag und die Zahlung.\n")
    fts(tmp_path)

    result = ask(tmp_path, text="der und Zahlung")
    [note] = _stop_notes(result)
    assert "der" in note and "und" in note and "Zahlung" not in note
    assert note in render_json(result, QuerySpec(text="der und Zahlung"))["notes"]
    assert not _stop_notes(ask(tmp_path, text="Zahlung"))
    assert not _stop_notes(ask(tmp_path, text="ie"))


def test_the_note_names_each_stop_word_once_in_first_typed_spelling_and_query_order(
    tmp_path,
):
    """id: ADR-0008"""
    mail(tmp_path, "2018-06-08_0900_a_0001", body="Der Mietvertrag und die Zahlung.\n")
    fts(tmp_path)

    [note] = _stop_notes(ask(tmp_path, text="Der DER der und Und"))
    listed = note.split(": ", 1)[1].split(" (")[0]
    assert listed == "Der, und"


def test_no_stop_note_when_only_records_are_searched(tmp_path):
    """id: ADR-0008"""
    mail(tmp_path, "2018-06-08_0900_a_0001", body="Der Mietvertrag und die Zahlung.\n")
    fts(tmp_path)

    result = ask(tmp_path, text="der", kinds=("request",), said_by=("Anna",))
    assert not _stop_notes(result)


def test_without_the_trigram_table_a_text_of_only_stop_words_still_says_nothing_was_searched_inside_words(
    tmp_path, monkeypatch
):
    """id: ADR-0008"""
    monkeypatch.setattr(trigram, "has_trigram", lambda conn: False)
    mail(tmp_path, "2018-06-08_0900_a_0001", body="Er fordert die Zahlung.\n")
    fts(tmp_path)

    for text in ("der", "der und", "Der der"):
        result = ask(tmp_path, text=text)
        assert len([n for n in result.notes if "No trigram tokenizer" in n]) == 1, text
        assert not [n for n in result.notes if "common function words" in n], text


def test_no_stop_word_ever_reaches_the_trigram_match_expression():
    """id: ADR-0008"""
    from email_to_disk.index.stop_words import STOP_WORDS
    from email_to_disk.index.text_query import parse

    for word in sorted(STOP_WORDS):
        for how in (trigram.TOKENIZER, trigram.PYTHON):
            assert trigram.match_expression(parse(word), how) == "", word
            assert (
                trigram.match_expression(parse(f"{word.upper()} Zahlung"), how).lower()
                == '"zahlung"'
            ), word


def test_the_stop_word_list_is_hand_written_function_words_only():
    """id: ADR-0008"""
    from email_to_disk.index.search_fold import match_fold
    from email_to_disk.index.stop_words import STOP_WORDS

    assert 250 <= len(STOP_WORDS) <= 450
    for word in STOP_WORDS:
        assert len(word) >= 2 and word == word.lower() and match_fold(word) == word
    content = {
        "zahlung",
        "frist",
        "plan",
        "tag",
        "amt",
        "zeit",
        "ende",
        "haus",
        "miete",
        "vertrag",
        "waren",
        "wohl",
        "soll",
        "laut",
    }
    assert not content & STOP_WORDS
    assert {
        "der",
        "und",
        "fur",
        "uber",
        "auch",
        "noch",
        "nicht",
        "sehr",
        "the",
        "and",
        "das",
        "dass",
    } <= STOP_WORDS
