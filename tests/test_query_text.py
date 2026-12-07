"""Feature 42, module 6: asking for text finds the sentence, and who said it.

`query --text` reads its words by §5's syntax and selects rows, not units: a
record whose description or quote holds the words, or a passage (every
sentence of every source file) that does. With ``--said-by``, ``--said-to``,
``--said-since`` or ``--said-until`` (decision 3a) the row itself must satisfy
them, so ``--said-by Anna --text Miete`` is "Anna said something containing
Miete" and never "a unit holding Miete in which Anna also said something".
Each archive here is files on disk, as the exporter and the importers leave them.
"""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from email_to_disk.acquire.chat.importer import run_chat_import
from email_to_disk.analysis.schema import EventKind
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.index import schema as index_schema
from email_to_disk.index.build import build_index
from email_to_disk.index.query import search
from email_to_disk.index.query_command import open_index, run_query
from email_to_disk.index.query_json import render_json
from email_to_disk.index.query_spec import QuerySpec
from email_to_disk.index.query_text import render_text
from email_to_disk.index.saved_queries import SAVED_QUERIES_FILENAME
from email_to_disk.serve.http import dispatch
from tests.fixtures.chat import (
    WHATSAPP_VOICE_FILE,
    ChatExportSpec,
    ChatLine,
    whatsapp_voice_note,
    write_chat_export,
)
from tests.test_passages import (
    ANNA,
    BODY,
    RALF,
    REPLY_OUTLOOK,
    REPLY_TIGHT,
    SAID,
    SUMMER,
    event,
    indexed,
    mail,
    needs_fts,
    original_and_reply,
    save,
    sidecar,
)
from tests.test_query_roles import args
from tests.test_serve import _req

#: Two passages holding the word, kept apart by a paragraph too long to group with either.
TWO_HITS = "Die Miete ist da.\n\n" + "x " * 700 + "\n\nUnd die Miete ist neu.\n"


def ask(root: Path, **spec):
    conn = open_index(root)
    try:
        return search(conn, QuerySpec(**spec))
    finally:
        conn.close()


def paths(root: Path, **spec) -> list[str]:
    return sorted(hit.path for hit in ask(root, **spec).units)


def answer(root: Path, **spec) -> tuple[str, dict]:
    result = ask(root, **spec)
    return render_text(result, QuerySpec(**spec)), render_json(
        result, QuerySpec(**spec)
    )


def fts(root: Path) -> None:
    needs_fts(indexed(root))


def chat(tmp_path: Path, settings_for, spec: ChatExportSpec) -> Path:
    root = tmp_path / "box"
    run_chat_import(
        settings_for(root), write_chat_export(tmp_path / "export" / spec.name, spec)
    )
    return root


START = datetime(2024, 3, 12, 9, 0)


def family_chat() -> ChatExportSpec:
    """Three members on the first day; on the next, Ralf alone writes to the group."""
    return ChatExportSpec(
        name="Familie",
        kind="whatsapp",
        lines=(
            ChatLine(START, "Anna", "Passt dir Freitag?"),
            ChatLine(START + timedelta(minutes=2), "Bob", "Die Miete ist schon da"),
            ChatLine(START + timedelta(minutes=4), "Sabine", "Gut so"),
            ChatLine(START + timedelta(days=1), "Ralf", "Die Nebenkosten kommen extra"),
        ),
    )


def unit_named(root: Path, holding: str) -> str:
    """The archive-relative path of the chat unit whose body holds ``holding``."""
    for unit in ArchiveStorage(root).list_unit_dirs():
        if holding in (unit / BODY).read_text(encoding="utf-8"):
            return unit.relative_to(root).as_posix()
    raise AssertionError(holding)


# ---------------------------------------------------------------------------
# The syntax reaches the index (Measuring it, step 5)
# ---------------------------------------------------------------------------


def test_zahlung_finds_zahlungen(tmp_path):
    """id: ADR-0008"""
    unit = mail(
        tmp_path, "2018-06-08_0900_plain_0001", body="Die Zahlungen sind eingegangen.\n"
    )
    fts(tmp_path)

    assert paths(tmp_path, text="Zahlung") == [unit.name]


def test_kosten_schule_finds_kosten_der_schule(tmp_path):
    """id: ADR-0008"""
    unit = mail(
        tmp_path, "2018-06-08_0900_plain_0001", body="Die Kosten der Schule steigen.\n"
    )
    mail(tmp_path, "2018-06-09_0900_other_0002", body="Die Kosten steigen.\n")
    fts(tmp_path)

    assert paths(tmp_path, text="Kosten Schule") == [unit.name]
    # A quoted phrase is exact: the words in this order, next to each other.
    assert paths(tmp_path, text='"Kosten Schule"') == []
    assert paths(tmp_path, text='"Kosten der Schule"') == [unit.name]


def test_words_and_within_one_passage_not_across_a_unit(tmp_path):
    """id: ADR-0008"""
    unit = mail(
        tmp_path,
        "2018-06-08_0900_two_0001",
        body="Die Miete ist da.\n\n" + "x " * 700 + "\n\nDer Keller ist nass.\n",
    )
    fts(tmp_path)

    assert len(ask(tmp_path, text="Miete").units) == 1
    assert paths(tmp_path, text="Miete Keller") == []
    assert paths(tmp_path, text="Keller nass") == [unit.name]


def test_an_amount_is_a_phrase_of_its_parts(tmp_path):
    """id: ADR-0008"""
    unit = mail(
        tmp_path,
        "2018-06-08_0900_sum_0001",
        body="Bitte überweisen Sie 1.840,00 Euro.\n",
    )
    mail(
        tmp_path, "2018-06-09_0900_sum_0002", body="Bitte überweisen Sie 1.840 Euro.\n"
    )
    fts(tmp_path)

    assert paths(tmp_path, text="1.840,00") == [unit.name]


def test_operators_are_words_and_raise_nothing(tmp_path):
    """id: ADR-0008"""
    mail(tmp_path, "2018-06-08_0900_plain_0001", body="Ein Satz.\n")
    fts(tmp_path)

    assert ask(tmp_path, text="AND OR").matched_units == 0
    assert ask(tmp_path, text='NEAR text:foo -x "').matched_units == 0


def test_a_text_with_no_word_matches_nothing_and_says_so(tmp_path):
    """id: ADR-0008"""
    mail(tmp_path, "2018-06-08_0900_plain_0001", body="Ein Satz.\n")
    fts(tmp_path)

    result = ask(tmp_path, text=' ... "" ')

    assert result.matched_units == 0
    assert any("no word" in note for note in result.notes)


# ---------------------------------------------------------------------------
# Decision 3a: --said-by with --text means that person said the text
# ---------------------------------------------------------------------------


def test_said_by_finds_her_own_sentence_in_a_unit_with_no_record_of_hers(tmp_path):
    """id: ADR-0008"""
    unit = mail(
        tmp_path,
        "2018-06-07_1000_anna_0001",
        body="Die Miete ist seit März offen.\n",
        sender=ANNA,
        to=RALF,
    )
    fts(tmp_path)

    assert paths(tmp_path, said_by=("anna@example.test",), text="Miete") == [unit.name]
    assert paths(tmp_path, said_by=("ralf@example.test",), text="Miete") == []


def test_said_by_never_finds_another_person_s_text_in_a_unit_she_spoke_in(
    tmp_path, settings_for
):
    """The worst defect is a wrong speaker: Bob said Miete; Anna has a record in the unit.

    id: ADR-0008
    """
    root = chat(tmp_path, settings_for, family_chat())
    unit = unit_named(root, "Passt dir Freitag")
    save(root / unit, event("Passt dir Freitag?"))
    fts(root)

    assert paths(root, said_by=("Anna",), text="Miete") == []
    assert paths(root, said_by=("Bob",), text="Miete") == [unit]
    _, payload = answer(root, said_by=("Bob",), text="Miete")
    [hit] = payload["units"]
    assert hit["records"] == []
    [passage] = hit["passages"]
    assert [p["value"] for p in passage["roles"]["speaker"]] == ["Bob"]
    assert passage["snippet"] == "Die Miete ist schon da"


def test_a_record_and_its_text_must_both_be_hers(tmp_path, settings_for):
    """id: ADR-0008"""
    root = chat(tmp_path, settings_for, family_chat())
    unit = unit_named(root, "Passt dir Freitag")
    save(root / unit, event("Passt dir Freitag?"))
    fts(root)

    _, payload = answer(root, said_by=("Anna",), text="Freitag")

    [hit] = payload["units"]
    assert [r["quote"] for r in hit["records"]] == ["Passt dir Freitag?"]
    assert payload["matched_records"] == 1
    assert payload["role_coverage"]["said_by"]["records"] == 1


@pytest.mark.parametrize("reply_body", [REPLY_TIGHT, REPLY_OUTLOOK])
def test_said_by_hides_a_reply_quoting_her_and_shows_it_marked_on_request(
    tmp_path, reply_body
):
    """id: ADR-0008"""
    original, reply = original_and_reply(tmp_path, reply_body)
    fts(tmp_path)

    assert paths(tmp_path, said_by=("anna@example.test",), text="Bitte zahlen") == [
        original.name
    ]
    text, payload = answer(
        tmp_path,
        said_by=("anna@example.test",),
        text="Bitte zahlen",
        with_quoted_copies=True,
    )
    assert sorted(u["path"] for u in payload["units"]) == sorted(
        [original.name, reply.name]
    )
    [copy] = next(u for u in payload["units"] if u["path"] == reply.name)["passages"]
    assert copy["copy_of"] == original.name
    assert f"quoted copy of {original.name}" in text
    hidden = ask(tmp_path, said_by=("anna@example.test",), text="Bitte zahlen")
    assert hidden.passage_copies_hidden == 1
    assert any(
        note.startswith("1 passage(s) holding the text are quoted copies")
        for note in hidden.notes
    )


def test_a_reply_quoting_a_message_not_here_is_her_words_in_quoted_history(tmp_path):
    """id: ADR-0008"""
    reply = mail(
        tmp_path, "2018-06-08_0900_reply_0002", body=REPLY_TIGHT, replies_to="missing"
    )
    fts(tmp_path)

    text, payload = answer(
        tmp_path, said_by=("anna@example.test",), text="Bitte zahlen"
    )

    assert [u["path"] for u in payload["units"]] == [reply.name]
    [passage] = payload["units"][0]["passages"]
    assert passage["span_kind"] == "quoted"
    assert "from quoted history" in text
    assert paths(tmp_path, said_by=("ralf@example.test",), text="Bitte zahlen") == []


def test_a_forward_is_the_forwarded_person_s_words_not_the_forwarder_s(
    tmp_path, settings_for
):
    """id: ADR-0008"""
    spec = ChatExportSpec(
        name="Telegram Weiterleitung",
        kind="telegram",
        lines=(
            ChatLine(START, "Anna", "Schau mal", message_id="message301"),
            ChatLine(
                START + timedelta(minutes=1),
                "Bob",
                "Ich zahle nichts mehr",
                message_id="message302",
                forwarded_from="Carol Example",
            ),
        ),
    )
    root = chat(tmp_path, settings_for, spec)
    fts(root)

    assert paths(root, said_by=("Bob",), text="zahle") == []
    [unit] = paths(root, said_by=("Carol Example",), text="zahle")
    _, payload = answer(root, said_by=("Carol Example",), text="zahle")
    [passage] = payload["units"][0]["passages"]
    assert [p["value"] for p in passage["roles"]["passed_on_by"]] == ["Bob"]
    assert unit
    # Carol is named only by the forward: no person, so the literal-match note
    # counts the passage her string matched, not only records (it used to say nothing).
    notes = ask(root, said_by=("Carol Example",), text="zahle").notes
    assert any(
        "'Carol Example' is not a resolved person" in note
        and "0 record(s) and 1 passage(s)" in note
        for note in notes
    ), notes


# ---------------------------------------------------------------------------
# --said-to reaches a chat line through its conversation's members
# ---------------------------------------------------------------------------


def test_said_to_matches_a_chat_line_through_the_conversation_s_members(
    tmp_path, settings_for
):
    """id: ADR-0008"""
    root = chat(tmp_path, settings_for, family_chat())
    later = unit_named(root, "Nebenkosten")
    fts(root)

    # Sabine did not speak on the second day; she is still in the conversation.
    assert paths(root, said_to=("Sabine",), text="Nebenkosten") == [later]
    assert paths(root, said_to=("Anna",), text="Nebenkosten") == [later]
    # Nobody addresses himself.
    assert paths(root, said_to=("Ralf",), text="Nebenkosten") == []
    assert paths(root, said_to=("Niemand",), text="Nebenkosten") == []
    text, _ = answer(root, said_to=("Sabine",), text="Nebenkosten")
    assert "to " in text and "Sabine" in text and "[conversation" in text


def test_said_to_reads_a_mail_s_stated_recipients(tmp_path):
    """id: ADR-0008"""
    unit = mail(
        tmp_path,
        "2018-06-08_0900_plain_0001",
        body="Der Wasserschaden im Keller ist gemeldet.\n",
    )
    fts(tmp_path)

    assert paths(tmp_path, said_to=("anna@example.test",), text="Wasserschaden") == [
        unit.name
    ]
    assert paths(tmp_path, said_to=("ralf@example.test",), text="Wasserschaden") == []


def test_said_since_bounds_passages_by_when_they_were_said(tmp_path):
    """id: ADR-0008"""
    early = mail(tmp_path, "2018-06-08_0900_early_0001", body="Die Miete ist da.\n")
    late = mail(
        tmp_path,
        "2019-06-08_0900_late_0002",
        body="Die Miete ist wieder da.\n",
        sent=datetime(2019, 6, 8, 9, 0, tzinfo=SUMMER),
    )
    fts(tmp_path)

    assert paths(tmp_path, said_since="2019", text="Miete") == [late.name]
    assert paths(tmp_path, said_until="2018", text="Miete") == [early.name]


def forwarded_chat() -> ChatExportSpec:
    """Bob forwards Carol's words; the export does not say when Carol said them."""
    return ChatExportSpec(
        name="Telegram Weiterleitung",
        kind="telegram",
        lines=(
            ChatLine(START, "Anna", "Schau mal", message_id="message301"),
            ChatLine(
                START + timedelta(minutes=1),
                "Bob",
                "Ich zahle nichts mehr",
                message_id="message302",
                forwarded_from="Carol Example",
            ),
        ),
    )


@pytest.mark.parametrize("who", [(), ("Carol Example",)])
def test_said_since_counts_and_names_the_passages_it_cannot_place(
    tmp_path, settings_for, who
):
    """A forward with no known time is dropped by --said-since, never silently.

    id: ADR-0008
    """
    root = chat(tmp_path, settings_for, forwarded_chat())
    fts(root)

    result = ask(root, said_by=who, said_since="2020", text="zahle")

    assert result.matched_units == 0
    assert result.passages_said_at_unknown == 1
    assert any(
        note.startswith("1 passage(s) holding the text have no known said_at")
        for note in result.notes
    ), result.notes
    _, payload = answer(root, said_by=who, said_since="2020", text="zahle")
    assert payload["passages_said_at_unknown"] == 1
    # Nothing to count where the passage was placed and matched.
    assert ask(root, said_by=who, text="zahle").passages_said_at_unknown == 0


# ---------------------------------------------------------------------------
# Records: a quoted copy no longer selects a unit through --text
# ---------------------------------------------------------------------------


def test_a_quoted_copy_record_selects_nothing_through_text(tmp_path):
    """id: ADR-0008"""
    original, reply = original_and_reply(tmp_path, REPLY_TIGHT)
    save(original, event("Die Miete ist seit März offen."))
    save(reply, event("Die Miete ist seit März offen."))
    fts(tmp_path)

    # A phrase the old literal rule matched too: what changes is the copy, not the syntax.
    assert paths(tmp_path, text='"seit März offen"') == [original.name]
    assert paths(tmp_path, text='"seit März offen"', with_quoted_copies=True) == sorted(
        [original.name, reply.name]
    )


def test_about_with_text_asks_records_only_and_says_so(tmp_path):
    """id: ADR-0008"""
    mail(tmp_path, "2018-06-08_0900_plain_0001", body="Anna Schmidt zahlt die Miete.\n")
    fts(tmp_path)

    result = ask(tmp_path, about=("Anna Schmidt",), text="Miete")

    assert result.matched_units == 0
    assert any("--about" in note and "records" in note for note in result.notes)


def test_a_record_only_filter_with_text_says_a_passage_does_not_satisfy_it(tmp_path):
    """id: ADR-0008"""
    mail(tmp_path, "2018-06-08_0900_plain_0001", body="Die Miete ist da.\n")
    fts(tmp_path)

    result = ask(tmp_path, kinds=("payment",), text="Miete")

    assert result.matched_units == 0
    assert any("--kind" in note and "passage" in note for note in result.notes)


def reply_with_a_payment(root: Path) -> Path:
    """Ralf's reply: his payment record, and Anna's quoted sentence about the Miete."""
    reply = mail(
        root, "2018-06-08_0900_reply_0002", body=REPLY_TIGHT, replies_to="missing"
    )
    paid = replace(
        event("ich habe die Rechnung am Montag bezahlt."),
        kind=EventKind.PAYMENT,
        description="Ralf paid the invoice",
    )
    save(reply, paid, event("Die Miete ist seit März offen."))
    fts(root)
    return reply


def test_a_kind_said_by_and_text_are_all_one_record_s(tmp_path):
    """Adding --text never widens: Anna's passage and Ralf's payment are not one payment of Anna's.

    id: ADR-0008
    """
    reply = reply_with_a_payment(tmp_path)

    assert paths(tmp_path, kinds=("payment",), said_by=("anna@example.test",)) == []
    assert (
        paths(
            tmp_path, kinds=("payment",), said_by=("anna@example.test",), text="Miete"
        )
        == []
    )
    assert (
        paths(
            tmp_path, kinds=("payment",), said_by=("ralf@example.test",), text="Miete"
        )
        == []
    )

    paid = ask(
        tmp_path, kinds=("payment",), said_by=("ralf@example.test",), text="bezahlt"
    )
    assert [u.path for u in paid.units] == [reply.name]
    assert [e.quote for e in paid.units[0].events] == [
        "ich habe die Rechnung am Montag bezahlt."
    ]
    said = ask(
        tmp_path, kinds=("statement",), said_by=("anna@example.test",), text="Miete"
    )
    assert [u.path for u in said.units] == [reply.name]
    assert [e.quote for e in said.units[0].events] == ["Die Miete ist seit März offen."]
    # A passage has no kind: it is not what selected the unit, and none is listed as if it were.
    assert said.units[0].passages == [] and said.matched_passages == 0
    assert any(
        "--kind" in note and "passages were not searched" in note for note in said.notes
    ), said.notes


@pytest.mark.parametrize(
    "record_only",
    [
        {"since": "2018"},
        {"until": "2030"},
        {"verified_only": True},
        {"date_checks": ("unchecked",)},
        {"kinds": ("statement",)},
    ],
)
def test_a_record_only_filter_never_lets_a_passage_alone_select_a_unit(
    tmp_path, record_only
):
    """A unit with no records: HEAD dropped it under these filters, and --text must not add it back.

    id: ADR-0008
    """
    unit = mail(
        tmp_path,
        "2018-06-07_1000_anna_0001",
        body="Die Miete ist seit März offen.\n",
        sender=ANNA,
        to=RALF,
    )
    fts(tmp_path)
    assert paths(tmp_path, said_by=("anna@example.test",), text="Miete") == [unit.name]

    assert paths(tmp_path, said_by=("anna@example.test",), **record_only) == []
    assert (
        paths(tmp_path, said_by=("anna@example.test",), text="Miete", **record_only)
        == []
    )
    assert paths(tmp_path, said_since="2018", text="Miete", **record_only) == []


# ---------------------------------------------------------------------------
# What is shown
# ---------------------------------------------------------------------------


def test_passages_are_listed_under_their_unit_with_who_said_them(tmp_path):
    """id: ADR-0008"""
    unit = mail(
        tmp_path,
        "2018-06-08_0900_plain_0001",
        body="Hallo Anna, ich überweise die Miete morgen früh.\n",
    )
    fts(tmp_path)

    text, payload = answer(tmp_path, text="Miete")

    assert f"» {BODY} · by Ralf Bensmann" in text
    assert "**Miete**" in text
    assert "1 unit(s) matched" in text and "1 passage(s)" in text
    [hit] = payload["units"]
    [passage] = hit["passages"]
    assert set(passage) >= {
        "roles",
        "span_kind",
        "said_at",
        "said_at_shown",
        "said_at_original",
        "said_at_precision",
        "said_at_evidence",
        "passed_on_at",
        "copy_of",
        "file",
        "source",
        "start",
        "end",
        "snippet",
        "highlights",
        "voice_link",
        "from_ocr",
        "from_transcript",
        "from_hand_corrected_text",
        "suspect",
    }
    assert "about" not in passage["roles"]
    assert passage["roles"]["addressee"][0]["value"] == ANNA
    assert (passage["file"], passage["source"], passage["said_at"]) == (
        BODY,
        "body",
        "2018-06-08T09:00:00",
    )
    body = (unit / BODY).read_text(encoding="utf-8")
    assert body[passage["start"] : passage["end"]].startswith("Hallo Anna")
    [(a, b)] = passage["highlights"]
    assert passage["snippet"][a:b] == "Miete"
    assert (
        payload["matched_passages"],
        payload["passage_copies_hidden"],
        payload["passages_speaker_unknown"],
    ) == (1, 0, 0)


def test_passages_shown_per_unit_is_an_invocation_setting(tmp_path):
    """id: ADR-0008"""
    body = (
        "\n\n".join(f"Absatz {n}: die Miete." + " füllt" * 250 for n in range(5)) + "\n"
    )
    mail(tmp_path, "2018-06-08_0900_long_0001", body=body)
    fts(tmp_path)

    assert len(ask(tmp_path, text="Miete").units[0].passages) == 3
    assert len(ask(tmp_path, text="Miete", passages=1).units[0].passages) == 1
    assert ask(tmp_path, text="Miete", passages=1).matched_passages == 5


def test_a_transcript_s_sentence_is_found_with_the_voice_note_s_sender_and_minute(
    tmp_path, settings_for
):
    """id: ADR-0008"""
    root = chat(tmp_path, settings_for, whatsapp_voice_note())
    [unit] = ArchiveStorage(root).list_unit_dirs()
    name = sidecar(
        unit, WHATSAPP_VOICE_FILE, f"{SAID}.\n", transcribed=True, suspect=(SAID,)
    )
    save(unit, event(SAID, file=name))
    fts(root)

    text, payload = answer(root, said_by=("Anna",), text="Unterlagen morgen")

    [passage] = payload["units"][0]["passages"]
    assert passage["from_transcript"] is True and passage["suspect"] is True
    assert passage["said_at"] == "2024-03-12T14:41:00"
    assert [p["value"] for p in passage["roles"]["speaker"]] == ["Anna"]
    assert "from a transcript flagged as possibly not speech" in text
    # The record read from the same transcript says so too.
    [record] = payload["units"][0]["records"]
    assert record["from_transcript"] is True


def test_a_sentence_of_a_pdf_attachment_is_listed_with_its_passer(tmp_path):
    """id: ADR-0008"""
    unit = mail(
        tmp_path,
        "2018-06-08_0900_pdf_0001",
        body="Anbei.\n",
        attachments=("brief.pdf",),
    )
    (unit / "brief.pdf").write_bytes(b"%PDF")
    sidecar(unit, "brief.pdf", "Die Nebenkostenabrechnung liegt bei.\n")
    fts(tmp_path)

    text, payload = answer(tmp_path, text="Nebenkostenabrechnung")

    [passage] = payload["units"][0]["passages"]
    assert passage["file"] == "brief.pdf.md" and passage["source"] == "attachment"
    assert passage["roles"]["passed_on_by"][0]["value"] == RALF
    assert "passed on by Ralf Bensmann" in text
    assert payload["passages_speaker_unknown"] == 1
    # Passing a document on is not saying its words.
    assert (
        paths(tmp_path, said_by=("ralf@example.test",), text="Nebenkostenabrechnung")
        == []
    )


def test_records_say_whether_their_text_is_a_transcript(tmp_path):
    """id: ADR-0008"""
    unit = mail(tmp_path, "2018-06-08_0900_plain_0001", body="Die Miete ist da.\n")
    save(unit, event("Die Miete ist da"))
    fts(tmp_path)

    _, payload = answer(tmp_path, text="Miete")

    assert payload["units"][0]["records"][0]["from_transcript"] is False


def test_by_relevance_orders_units_by_their_best_passage(tmp_path):
    """id: ADR-0008"""
    mail(
        tmp_path,
        "2018-06-09_0900_newer_0002",
        body="Die Miete. " + "Anderes Thema hier. " * 60 + "\n",
    )
    best = mail(
        tmp_path,
        "2018-06-08_0900_older_0001",
        body="Miete Miete Miete.\n",
        sent=datetime(2018, 6, 7, 9, 0, tzinfo=SUMMER),
    )
    fts(tmp_path)

    newest_first = [u.path for u in ask(tmp_path, text="Miete").units]
    relevant = [u.path for u in ask(tmp_path, text="Miete", by_relevance=True).units]

    assert newest_first[-1] == best.name
    assert relevant[0] == best.name


def test_by_relevance_without_text_is_refused_with_a_note(tmp_path):
    """id: ADR-0008"""
    mail(tmp_path, "2018-06-08_0900_plain_0001", body="Ein Satz.\n")
    indexed(tmp_path)

    result = ask(tmp_path, source_kinds=("mail",), by_relevance=True)

    assert any("--by-relevance" in note for note in result.notes)


# ---------------------------------------------------------------------------
# Without FTS5: a folded LIKE, matching inside words, said so
# ---------------------------------------------------------------------------


def test_without_fts5_each_word_is_a_folded_substring(tmp_path, monkeypatch):
    """id: ADR-0008"""
    monkeypatch.setattr(index_schema, "has_fts5", lambda conn: False)
    unit = mail(
        tmp_path,
        "2018-06-08_0900_plain_0001",
        body="Wir wohnen in der GARTENSTRASSE bei Müller.\n",
    )
    mail(tmp_path, "2018-06-09_0900_other_0002", body="Nichts davon.\n")
    build_index(ArchiveStorage(tmp_path))

    result = ask(tmp_path, text="gartenstraße muller")

    assert [u.path for u in result.units] == [unit.name]
    assert any("inside words" in note for note in result.notes)
    assert result.units[0].passages[0].snippet


def wrapped_archive(root: Path, tmp_path: Path, settings_for) -> dict[str, str]:
    """Shapes where the shown text and the indexed text differ: a line break, spaced punctuation, a marker."""
    wrap = mail(
        root, "2018-06-08_0900_wrap_0001", body="Die Kosten der\nSchule steigen.\n"
    )
    spaced = mail(root, "2018-06-14_0900_sp_0007", body="Rechnung 4711 / 23 kommt.\n")
    spec = ChatExportSpec(
        name="Familie",
        kind="whatsapp",
        lines=(
            ChatLine(
                START, "Anna", "IMG-20240312-WA0001.jpg (Datei angehängt)\nSchau mal"
            ),
        ),
    )
    run_chat_import(
        settings_for(root), write_chat_export(tmp_path / "export" / spec.name, spec)
    )
    [line] = [
        u
        for u in ArchiveStorage(root).list_unit_dirs()
        if u.name not in {wrap.name, spaced.name}
    ]
    return {
        "wrap": wrap.name,
        "spaced": spaced.name,
        "chat": line.relative_to(root).as_posix(),
    }


@pytest.mark.parametrize("with_fts", [True, False])
def test_the_fallback_reads_the_text_fts5_indexes(
    tmp_path, settings_for, monkeypatch, with_fts
):
    """Without FTS5 the same passages answer: whitespace collapsed, a chat's attachment marker left out.

    id: ADR-0008
    """
    root = tmp_path / "box"
    if not with_fts:
        monkeypatch.setattr(index_schema, "has_fts5", lambda conn: False)
    units = wrapped_archive(root, tmp_path, settings_for)
    if with_fts:
        fts(root)
    else:
        build_index(ArchiveStorage(root))

    assert paths(root, text='"Kosten der Schule"') == [units["wrap"]]
    assert paths(root, text="4711/23") == [units["spaced"]]
    assert paths(root, text="Schau") == [units["chat"]]
    for marker in ("datei", "IMG", "jpg"):
        assert paths(root, text=marker) == [], marker


def test_without_fts5_a_term_longer_than_any_like_pattern_matches_nothing(
    tmp_path, monkeypatch
):
    """id: ADR-0008"""
    monkeypatch.setattr(index_schema, "has_fts5", lambda conn: False)
    mail(tmp_path, "2018-06-08_0900_plain_0001", body="Die Miete ist da.\n")
    build_index(ArchiveStorage(tmp_path))

    assert ask(tmp_path, text="x" * 60000).matched_units == 0
    assert ask(tmp_path, text='"' + "Miete " * 9000 + '"').matched_units == 0
    assert ask(tmp_path, text="Miete").matched_units == 1


def test_a_control_character_in_the_text_is_no_error(tmp_path):
    """id: ADR-0008"""
    mail(tmp_path, "2018-06-08_0900_plain_0001", body="Die Miete ist da.\n")
    fts(tmp_path)

    assert ask(tmp_path, text="Mi\x00ete").matched_units == 1
    assert ask(tmp_path, text='"\x00"').matched_units == 0
    answered = dispatch(tmp_path, _req("POST", "/api/query", {"text": "a\u0000b"}))
    assert answered.status == 200


def test_a_word_typed_decomposed_finds_its_prefix(tmp_path):
    """id: ADR-0008"""
    unit = mail(
        tmp_path, "2018-06-08_0900_plain_0001", body="Die Müllerstraße ist gesperrt.\n"
    )
    fts(tmp_path)

    assert paths(tmp_path, text="Müller") == [unit.name]


# ---------------------------------------------------------------------------
# Saved queries and the workshop
# ---------------------------------------------------------------------------


def test_passages_and_relevance_are_never_saved_and_are_taken_with_load(
    tmp_path, settings_for, capsys
):
    """id: ADR-0008"""
    mail(tmp_path, "2018-06-08_0900_plain_0001", body=TWO_HITS)
    fts(tmp_path)
    settings = settings_for(tmp_path)

    run_query(
        settings, args(text="Miete", passages=1, by_relevance=True, save_as="miete")
    )
    capsys.readouterr()
    stored = json.loads((tmp_path / SAVED_QUERIES_FILENAME).read_text(encoding="utf-8"))
    run_query(
        settings, args(load_name="miete", passages=1, by_relevance=True, json=True)
    )
    payload = json.loads(capsys.readouterr().out)

    assert stored["queries"]["miete"] == {"text": "Miete"}
    assert len(payload["units"][0]["passages"]) == 1


def test_the_workshop_carries_passages_beside_limit(tmp_path):
    """id: ADR-0008"""
    mail(tmp_path, "2018-06-08_0900_plain_0001", body=TWO_HITS)
    fts(tmp_path)

    answered = dispatch(
        tmp_path,
        _req(
            "POST", "/api/query", {"text": "Miete", "passages": 1, "by_relevance": True}
        ),
    )

    assert answered.status == 200
    assert len(json.loads(answered.body)["units"][0]["passages"]) == 1
    assert (
        dispatch(
            tmp_path, _req("POST", "/api/query", {"text": "Miete", "passages": "x"})
        ).status
        == 400
    )
    # Blank is the default, as for limit: never an error inside the handler.
    blank = dispatch(
        tmp_path, _req("POST", "/api/query", {"text": "Miete", "passages": "  "})
    )
    assert blank.status == 200
    assert len(json.loads(blank.body)["units"][0]["passages"]) == 2


def test_a_saved_text_finds_more_than_before(tmp_path, settings_for, capsys):
    """queries.json is not migrated: a saved text now reads as prefixes, ANDed.

    id: ADR-0008
    """
    unit = mail(
        tmp_path, "2018-06-08_0900_plain_0001", body="Die Zahlungen sind eingegangen.\n"
    )
    fts(tmp_path)
    (tmp_path / SAVED_QUERIES_FILENAME).write_text(
        json.dumps({"queries": {"alt": {"text": "Zahlung"}}}), encoding="utf-8"
    )

    run_query(settings_for(tmp_path), args(load_name="alt", json=True))

    assert [u["path"] for u in json.loads(capsys.readouterr().out)["units"]] == [
        unit.name
    ]


def test_the_workshop_blurb_is_the_first_passage_with_its_who_line_beside_it(tmp_path):
    """id: ADR-0008"""
    from tests.test_query_page_statements import _js

    mail(
        tmp_path,
        "2018-06-08_0900_plain_0001",
        body="Hallo Anna, ich überweise die Miete <b>morgen</b>.\n",
    )
    fts(tmp_path)
    _, payload = answer(tmp_path, text="Miete")
    [hit] = payload["units"]
    hit["gist"] = "a gist that is not what was asked"

    out = _js(
        {
            "blurb": ["hitBlurb", [hit]],
            "who": ["passageWho", [hit]],
            "none": ["passageWho", [{"gist": "g"}]],
        }
    )

    assert out["blurb"].startswith("Hallo Anna, ich überweise die Miete")
    assert "by " in out["who"] and "Ralf Bensmann" in out["who"] and BODY in out["who"]
    assert "<b>" not in out["who"]
    assert out["none"] == ""


def test_the_workshop_names_its_date_fields_for_records():
    """id: ADR-0008"""
    from email_to_disk.serve.http import STATIC_DIR

    page = (STATIC_DIR / "index.html").read_text(encoding="utf-8")

    assert "Records dated since" in page and "Records dated until" in page


def test_the_unresolved_note_of_a_records_alone_query_counts_no_passages(
    tmp_path, settings_for
):
    """A passage is not searched beside --kind, so the note must not count one.

    id: ADR-0008
    """
    spec = ChatExportSpec(
        name="Telegram Weiterleitung",
        kind="telegram",
        lines=(
            ChatLine(START, "Anna", "Schau mal", message_id="message301"),
            ChatLine(
                START + timedelta(minutes=1),
                "Bob",
                "Ich zahle nichts mehr",
                message_id="message302",
                forwarded_from="Carol Example",
            ),
        ),
    )
    root = chat(tmp_path, settings_for, spec)
    fts(root)

    result = ask(root, kinds=("payment",), said_by=("Carol Example",), text="zahle")

    assert not any("passage(s)" in note for note in result.notes), result.notes


@pytest.mark.parametrize("with_fts", [True, False])
def test_a_soft_hyphen_or_zero_width_space_typed_is_no_part_of_the_word(
    tmp_path, monkeypatch, with_fts
):
    """id: ADR-0008"""
    if not with_fts:
        monkeypatch.setattr(index_schema, "has_fts5", lambda conn: False)
    unit = mail(
        tmp_path, "2018-06-08_0900_plain_0001", body="Die Mieterhöhung ist da.\n"
    )
    if with_fts:
        fts(tmp_path)
    else:
        build_index(ArchiveStorage(tmp_path))

    for typed in ("Mi­ete", "Mi​ete", "﻿Miete", "Mi‍ete"):
        assert paths(tmp_path, text=typed) == [unit.name], repr(typed)


@pytest.mark.parametrize("with_fts", [True, False])
def test_an_unanalysed_unit_s_metadata_subject_is_no_text_with_or_without_fts5(
    tmp_path, monkeypatch, with_fts
):
    """FTS5 holds a subject only for an analysed unit; the fallback reads the same.

    id: ADR-0008
    """
    if not with_fts:
        monkeypatch.setattr(index_schema, "has_fts5", lambda conn: False)
    plain = mail(tmp_path, "2018-06-08_0900_plain_0001", body="Nichts davon.\n")
    done = mail(tmp_path, "2018-06-09_0900_done_0002", body="Auch nichts.\n")
    save(done)
    if with_fts:
        fts(tmp_path)
    else:
        build_index(ArchiveStorage(tmp_path))

    assert paths(tmp_path, text="subject") == [done.name]
    assert plain.name not in paths(tmp_path, text="subject")
