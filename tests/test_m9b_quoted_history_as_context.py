"""Bug 106 (review RV4), the model's half: quoted history the archive already holds is context.

A reply's quoted history sat inside the extraction region, so the model could
file the other party's sentence under the replier's unit and date, and again
under every later reply that quoted it. Wave 95 built the index half; this is
what the model reads. Quoted history whose original message is in the archive
moves into the reference-only block a chat's previous burst uses (wave 28);
quoted history whose original is not here stays extractable, because it is the
only copy (feature 40, decision 2). Everything else reaches the model byte for
byte as before.

Every archive here is built the way acquisition writes one - a real
``email.eml``, a body, ``unit_metadata.json`` with the threading ids - and run
through the real ``summarize`` loop with a fake provider that records what it
was asked.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from email_to_disk.analysis import store
from email_to_disk.analysis.analyzers.structured import chunk_prompts
from email_to_disk.analysis.context_block import (
    CONTEXT_BEGIN,
    CONTEXT_END,
    split_context,
    with_context,
)
from email_to_disk.analysis.pipeline import process_mailbox_timeline
from email_to_disk.analysis.prompts import prompt_id
from email_to_disk.analysis.analyzers.structured import system_prompt_for
from email_to_disk.analysis.quoted_readings import (
    QuotedOriginals,
    archived_quotes_as_context,
)
from email_to_disk.archive.storage import ArchiveStorage
from tests.test_analyzers import FakeProvider, patch_provider
from tests.test_index_record_roles import ANNA, RALF, REPLY_BODY, SUMMER, mail

ORIGINAL_BODY = "Die Miete ist seit März offen.\nBitte zahlen Sie bis Freitag.\n"
ORIGINAL = "2018-06-07_1000_orig_0001"
REPLY = "2018-06-08_0900_reply_0002"


def original(
    root: Path, name: str = ORIGINAL, body: str = ORIGINAL_BODY, **fields
) -> Path:
    return mail(
        root,
        name,
        body=body,
        sender=ANNA,
        to=RALF,
        sent=datetime(2018, 6, 7, 10, 0, tzinfo=SUMMER),
        message_id=fields.pop("message_id", "original"),
        **fields,
    )


def quoting(quote: str, own: str = "own words") -> dict:
    """A model that answers with one event quoting ``quote`` and one quoting ``own``."""

    def answer(prompt: str) -> dict:
        def event(text: str) -> dict:
            return {
                "date": "2018-06-07",
                "precision": "day",
                "kind": "statement",
                "subtype": "",
                "description": "something was stated",
                "actors": [],
                "source": {"file": "message_body.txt", "quote": text},
                "confidence": 0.9,
            }

        return {
            "language": "German",
            "gist": "a gist",
            "participants": [],
            "events": [event(quote), event(own)],
            "action_items": [],
        }

    return answer


def summarize(
    root: Path, settings_for, monkeypatch, structured=None, **overrides
) -> FakeProvider:
    provider = FakeProvider(structured=structured)
    patch_provider(monkeypatch, provider)
    settings = settings_for(root, **{"analysis.strategy": "structured", **overrides})
    process_mailbox_timeline(settings)
    return provider


def asked_about(provider: FakeProvider, needle: str) -> str:
    """The one prompt that carried ``needle``."""
    found = [prompt for prompt in provider.structured_prompts if needle in prompt]
    assert len(found) == 1, found
    return found[0]


def region(prompt: str) -> str:
    """The extraction region, BEGIN to END, markers included."""
    start = prompt.index("--- BEGIN message_body.txt ---")
    end = prompt.index("--- END message_body.txt ---") + len(
        "--- END message_body.txt ---"
    )
    return prompt[start:end]


def prompts_as_loaded(root: Path, name: str, settings_for) -> list[str]:
    """What ``chunk_prompts`` builds from the unit exactly as it is on disk: the old payload."""
    settings = settings_for(root, **{"analysis.strategy": "structured"})
    unit = ArchiveStorage(root, zone=settings.time_zone).load_unit(root / name)
    return [
        prompt for _, prompts in chunk_prompts(unit, settings) for prompt in prompts
    ]


# ---------------------------------------------------------------------------
# What the model reads
# ---------------------------------------------------------------------------


def test_quoted_history_whose_original_is_here_is_context_the_model_may_not_extract_from(
    tmp_path, settings_for, monkeypatch
):
    """id: ADR-0007"""
    original(tmp_path)
    mail(tmp_path, REPLY, body=REPLY_BODY, replies_to="original")
    before = prompts_as_loaded(tmp_path, REPLY, settings_for)

    provider = summarize(tmp_path, settings_for, monkeypatch)
    prompt = asked_about(provider, "Hallo Anna,")

    # Before: the other party's words were inside the region rule 1 extracts from.
    assert (
        region(before[0])
        == "--- BEGIN message_body.txt ---\n"
        + REPLY_BODY
        + "\n--- END message_body.txt ---"
    )
    # After: the same words, as the block a chat's previous burst is, with the
    # same instruction; the region holds the writer's own text only.
    assert (
        "\n--- EARLIER CONTEXT (background only) ---\n"
        "Am 07.06.2018 um 10:00 schrieb Anna Schmidt <anna@example.test>:\n"
        "> Die Miete ist seit März offen.\n"
        "> Bitte zahlen Sie bis Freitag.\n"
        "--- END EARLIER CONTEXT ---\n"
        "The block above is for resolving references such as 'wie besprochen'. "
        "Extract NOTHING from it: no events, no action items, no participants, "
        "no quotes. It has already been recorded elsewhere.\n"
        "\n--- BEGIN message_body.txt ---\n"
        "Hallo Anna,\n"
        "ich habe die Rechnung am Montag bezahlt.\n"
        "\n"
        "\n--- END message_body.txt ---"
    ) in prompt
    assert prompt.count("Die Miete ist seit März offen") == 1
    # Everything above the block is as it was.
    head = before[0][: before[0].index("--- BEGIN")]
    assert prompt.startswith(head.rstrip("\n"))


def test_quoted_history_whose_original_is_not_here_stays_extractable(
    tmp_path, settings_for, monkeypatch
):
    """id: ADR-0007"""
    mail(tmp_path, REPLY, body=REPLY_BODY, replies_to="missing")
    before = prompts_as_loaded(tmp_path, REPLY, settings_for)

    provider = summarize(tmp_path, settings_for, monkeypatch)

    # The only copy: the payload is the one it always was, byte for byte.
    assert provider.structured_prompts == before
    assert "EARLIER CONTEXT" not in before[0]
    assert "> Die Miete ist seit März offen." in region(before[0])


def test_a_message_with_no_quote_is_asked_about_byte_for_byte_as_before(
    tmp_path, settings_for, monkeypatch
):
    """id: ADR-0007"""
    original(tmp_path)
    plain = "Hallo Anna,\nich habe die Rechnung am Montag bezahlt.\n"
    mail(tmp_path, REPLY, body=plain, replies_to="original")
    before = {
        name: prompts_as_loaded(tmp_path, name, settings_for)
        for name in (ORIGINAL, REPLY)
    }

    provider = summarize(tmp_path, settings_for, monkeypatch)

    assert provider.structured_prompts == [*before[ORIGINAL], *before[REPLY]]
    unit = ArchiveStorage(tmp_path).load_unit(tmp_path / REPLY)
    assert (
        archived_quotes_as_context(unit, QuotedOriginals.of(ArchiveStorage(tmp_path)))
        is unit
    )


def test_a_quote_the_replier_edited_is_not_a_copy_and_stays_extractable(
    tmp_path, settings_for, monkeypatch
):
    """id: ADR-0007"""
    original(tmp_path)
    edited = REPLY_BODY.replace(
        "> Bitte zahlen Sie bis Freitag.", "> Bitte zahlen Sie bis Montag."
    )
    mail(tmp_path, REPLY, body=edited, replies_to="original")
    before = prompts_as_loaded(tmp_path, REPLY, settings_for)

    provider = summarize(tmp_path, settings_for, monkeypatch)

    # Lifting the block would take "bis Montag", which the original never said,
    # out of every extraction region in the archive.
    assert asked_about(provider, "Hallo Anna,") == before[0]


def test_an_outlook_header_block_is_set_aside_and_the_quote_found(
    tmp_path, settings_for, monkeypatch
):
    """id: ADR-0007"""
    original(tmp_path)
    body = (
        "Antwort oben: erledigt.\n"
        "\n"
        "-----Ursprüngliche Nachricht-----\n"
        "Von: Anna Schmidt <anna@example.test>\n"
        "Gesendet: Donnerstag, 7. Juni 2018 10:00\n"
        "An: Ralf Bensmann <ralf@example.test>\n"
        "Betreff: Miete\n"
        "\n"
        "Die Miete ist seit März offen.\n"
        "Bitte zahlen Sie bis Freitag.\n"
    )
    mail(tmp_path, REPLY, body=body, replies_to="original")

    prompt = asked_about(summarize(tmp_path, settings_for, monkeypatch), "Antwort oben")

    assert region(prompt) == (
        "--- BEGIN message_body.txt ---\nAntwort oben: erledigt.\n\n\n--- END message_body.txt ---"
    )
    assert (
        "Betreff: Miete\n\nDie Miete ist seit März offen."
        in prompt.split("--- BEGIN")[0]
    )


def test_an_inline_reply_keeps_its_answers_and_lifts_each_quoted_run(
    tmp_path, settings_for, monkeypatch
):
    """id: ADR-0007"""
    original(tmp_path)
    body = (
        "Am 07.06.2018 um 10:00 schrieb Anna Schmidt <anna@example.test>:\n"
        "> Die Miete ist seit März offen.\n"
        "\n"
        "Nein, sie ist bezahlt.\n"
        "\n"
        "> Bitte zahlen Sie bis Freitag.\n"
        "\n"
        "Das ist nicht nötig.\n"
    )
    mail(tmp_path, REPLY, body=body, replies_to="original")

    prompt = asked_about(
        summarize(tmp_path, settings_for, monkeypatch), "Nein, sie ist bezahlt"
    )

    assert region(prompt) == (
        "--- BEGIN message_body.txt ---\n"
        # The blank lines that stood around the lifted run stay where they were.
        "Nein, sie ist bezahlt.\n\n\nDas ist nicht nötig.\n"
        "\n--- END message_body.txt ---"
    )
    context = prompt[
        prompt.index("--- EARLIER CONTEXT") : prompt.index("--- END EARLIER CONTEXT")
    ]
    assert "> Die Miete ist seit März offen." in context
    assert "> Bitte zahlen Sie bis Freitag." in context


def test_a_deeper_quote_whose_own_original_is_missing_stays_extractable(
    tmp_path, settings_for, monkeypatch
):
    # The parent is here; the message it quoted in turn is not. The index links
    # a quoted record only to an ancestor's own text, so the same rule here.
    """id: ADR-0007"""
    original(
        tmp_path,
        body="Ja, bis Freitag.\n\nAm 06.06.2018 um 09:00 schrieb Bernd:\n> Zahlen Sie die Kaution?\n",
        replies_to="grandparent",
    )
    body = (
        "Danke.\n"
        "\n"
        "Am 07.06.2018 um 10:00 schrieb Anna Schmidt <anna@example.test>:\n"
        "> Ja, bis Freitag.\n"
        ">\n"
        "> Am 06.06.2018 um 09:00 schrieb Bernd:\n"
        ">> Zahlen Sie die Kaution?\n"
    )
    mail(tmp_path, REPLY, body=body, replies_to="original")

    prompt = asked_about(summarize(tmp_path, settings_for, monkeypatch), "Danke.")

    context = prompt[: prompt.index("--- BEGIN")]
    assert "> Ja, bis Freitag." in context
    assert ">> Zahlen Sie die Kaution?" in region(prompt)


def test_a_grandparent_in_the_archive_is_an_original_too(
    tmp_path, settings_for, monkeypatch
):
    """id: ADR-0007"""
    original(
        tmp_path,
        name="2018-06-06_0900_first_0000",
        body="Zahlen Sie die Kaution?\n",
        message_id="first",
    )
    original(
        tmp_path,
        body="Ja, bis Freitag.\n\nAm 06.06.2018 um 09:00 schrieb Bernd:\n> Zahlen Sie die Kaution?\n",
        replies_to="first",
    )
    body = (
        "Danke.\n"
        "\n"
        "Am 07.06.2018 um 10:00 schrieb Anna Schmidt <anna@example.test>:\n"
        "> Ja, bis Freitag.\n"
        ">\n"
        "> Am 06.06.2018 um 09:00 schrieb Bernd:\n"
        ">> Zahlen Sie die Kaution?\n"
    )
    mail(tmp_path, REPLY, body=body, replies_to="original")

    prompt = asked_about(summarize(tmp_path, settings_for, monkeypatch), "Danke.")

    assert (
        region(prompt)
        == "--- BEGIN message_body.txt ---\nDanke.\n\n\n--- END message_body.txt ---"
    )


def test_a_forward_is_never_lifted(tmp_path, settings_for, monkeypatch):
    """id: ADR-0007"""
    from email_to_disk.acquire.mime import FORWARDED_CLOSING, FORWARDED_OPENING

    original(tmp_path)
    body = (
        "Zur Info.\n"
        f"{FORWARDED_OPENING}\n"
        "From: Anna Schmidt <anna@example.test>\n"
        "Date: Thu, 07 Jun 2018 10:00:00 +0200\n"
        "\n"
        f"{ORIGINAL_BODY}"
        f"{FORWARDED_CLOSING}\n"
    )
    mail(tmp_path, REPLY, body=body, replies_to="original")
    before = prompts_as_loaded(tmp_path, REPLY, settings_for)

    assert (
        asked_about(summarize(tmp_path, settings_for, monkeypatch), "Zur Info.")
        == before[0]
    )


# ---------------------------------------------------------------------------
# Verification, the file and the fingerprint
# ---------------------------------------------------------------------------


def test_a_record_taken_from_the_block_anyway_still_verifies_against_the_file(
    tmp_path, settings_for, monkeypatch
):
    """id: ADR-0007"""
    original(tmp_path)
    reply = mail(tmp_path, REPLY, body=REPLY_BODY, replies_to="original")

    summarize(
        tmp_path,
        settings_for,
        monkeypatch,
        structured=quoting(
            "Die Miete ist seit März offen", "ich habe die Rechnung am Montag bezahlt"
        ),
    )
    stored = store.load(reply)

    # As for a chat's context block: verification reads the file, which keeps
    # every line, and the index then attributes the record to its quoted author.
    assert {event.source.quote: event.verified for event in stored.events} == {
        "Die Miete ist seit März offen": True,
        "ich habe die Rechnung am Montag bezahlt": True,
    }
    assert (reply / "message_body.txt").read_text(encoding="utf-8") == REPLY_BODY


def test_the_prompt_id_does_not_move(tmp_path, settings_for, monkeypatch):
    """id: ADR-0007"""
    original(tmp_path)
    reply = mail(tmp_path, REPLY, body=REPLY_BODY, replies_to="original")
    settings = settings_for(tmp_path, **{"analysis.strategy": "structured"})

    summarize(tmp_path, settings_for, monkeypatch)

    # Only the payload changed: the instruction is the one the context digest
    # already covers, so stored analyses are not stale-marked by this change.
    assert store.load(reply).prompt_hash == prompt_id(
        system_prompt_for(settings), None, settings=settings
    )


def test_the_prose_strategy_is_asked_as_before(tmp_path, settings_for, monkeypatch):
    """id: ADR-0007"""
    original(tmp_path)
    mail(tmp_path, REPLY, body=REPLY_BODY, replies_to="original")
    provider = FakeProvider(text="Zusammenfassung.")
    patch_provider(monkeypatch, provider)

    process_mailbox_timeline(settings_for(tmp_path, **{"analysis.strategy": "prose"}))

    # Prose has no context block to put the history in.
    assert not any(CONTEXT_BEGIN in prompt for prompt in provider.prompts)
    assert any(
        "> Die Miete ist seit März offen." in prompt for prompt in provider.prompts
    )


# ---------------------------------------------------------------------------
# Chat, and the convention itself
# ---------------------------------------------------------------------------


def test_a_chat_unit_is_left_as_it_was(tmp_path):
    """id: ADR-0007"""
    from tests.test_index_record_roles import document_unit

    text = "\n".join([CONTEXT_BEGIN, "Anna: earlier", CONTEXT_END, "Bob: later", ""])
    unit_dir = document_unit(
        tmp_path, "2018-06-08_0900_chat_0001", {"message_body.txt": text}
    )
    storage = ArchiveStorage(tmp_path)
    unit = storage.load_unit(unit_dir)

    assert archived_quotes_as_context(unit, QuotedOriginals.of(storage)) is unit


def test_with_context_is_split_back_by_the_one_rule():
    """id: ADR-0007"""
    document = with_context("earlier line\n", "\nlater line\n")

    assert document == f"{CONTEXT_BEGIN}\nearlier line\n{CONTEXT_END}\nlater line\n"
    assert split_context(document) == ("earlier line", "later line\n")


@pytest.mark.parametrize(
    ("context", "body"),
    [
        (f"quoted\n{CONTEXT_END}\nmore", "own"),
        ("quoted", f"own\n{CONTEXT_BEGIN}\n"),
        ("   \n", "own"),
    ],
)
def test_with_context_refuses_what_would_not_split_back(context, body):
    """id: ADR-0007"""
    assert with_context(context, body) is None
