"""iOS system notes under a name, and WhatsApp messages in time order.

Two owner decisions of 15 November, landing in module 3's re-parse:

- **iOS writes some system notes under a name.** In a group the note carries
  the group's name as its sender (``[…] Projektgruppe: <U+200E>Anna hat die Gruppe
  erstellt``), and in a one-to-one chat the end-to-end encryption note
  carries the contact's. The name is not who said it: nobody did. What tells
  such a note from a person's message is the export's own mark - iOS puts a
  U+200E LEFT-TO-RIGHT MARK straight after the colon of a line it wrote
  itself - together with words from ``whatsapp.SYSTEM_NOTE_PHRASES``. A
  person who types the same words has no mark before them and stays their
  sender; an attachment or a deleted message carries the mark and is still
  its sender's.
- **Bug 116: WhatsApp messages are sorted by time**, ties in file order, so an
  export already in order reads exactly as it did. The autumn's repeated hour
  is read in file order first: a time that goes back inside it is the second
  pass, not an earlier message.

The ``PINNED_*`` digests were computed on the code before this change; the
``*_NOW`` ones are what an archive holds after ``import-chat --refresh
--reparse``.
"""

from __future__ import annotations

from datetime import timezone
from pathlib import Path

import pytest

from email_to_disk.acquire.chat import whatsapp
from email_to_disk.acquire.chat.importer import (
    conversation_fingerprint,
    opening_messages_from_units,
    read_conversation,
    run_chat_import,
)
from tests.test_chat_text_integrity import chat_units

LRM = chr(0x200E)  # LEFT-TO-RIGHT MARK, spelled so it can be seen

#: An iOS group export: the group's own notes under its name, each with the
#: mark; a person's messages, one quoting a note's words without the mark; an
#: attachment and a deleted message, which carry the mark and stay their
#: writers'.
IOS_GROUP = "\n".join(
    [
        f"[12.03.24, 09:00:00] Projektgruppe: {LRM}Nachrichten und Anrufe sind Ende-zu-Ende-verschlüsselt. "
        "Niemand außerhalb dieses Chats, nicht einmal WhatsApp, kann sie lesen oder anhören.",
        f"[12.03.24, 09:00:01] Projektgruppe: {LRM}Anna hat die Gruppe „Projektgruppe“ erstellt.",
        f"[12.03.24, 09:00:02] Projektgruppe: {LRM}Anna hat Ralf hinzugefügt.",
        "[12.03.24, 09:01:00] Anna: Willkommen!",
        "[12.03.24, 09:02:00] Ralf: Anna hat Ralf hinzugefügt, danke",
        f"[12.03.24, 09:03:00] Anna: {LRM}<attached: 00000012-PHOTO-2024-03-12-09-03-00.jpg>",
        f"[12.03.24, 09:04:00] Ralf: {LRM}Du hast diese Nachricht gelöscht.",
        f"[12.03.24, 09:05:00] Projektgruppe: {LRM}Ralf hat die Gruppe verlassen.",
        "",
    ]
)

#: An iOS one-to-one export: the encryption note under the contact's name.
IOS_ONE_TO_ONE = "\n".join(
    [
        f"[12.03.24, 09:00:00] Anna: {LRM}Messages and calls are end-to-end encrypted. No one outside "
        "of this chat, not even WhatsApp, can read or listen to them.",
        "[12.03.24, 09:01:00] Anna: Passt dir Freitag?",
        "[12.03.24, 09:02:00] Ralf: Ja",
        "",
    ]
)

#: Bug 116: a message the phone wrote out of order (sent offline, written on
#: arrival), and two messages in one minute that must keep their file order.
OUT_OF_ORDER = "\n".join(
    [
        "12.03.24, 09:00 - Anna: eins",
        "12.03.24, 09:05 - Ralf: drei",
        "12.03.24, 09:02 - Anna: zwei, offline geschrieben",
        "12.03.24, 09:05 - Anna: vier, gleiche Minute",
        "12.03.24, 09:06 - Ralf: fünf",
        "",
    ]
)

#: The night of 27 October 2024 in Berlin: 02:00-03:00 happens twice. In file
#: order the clock goes 02:50, then back to 02:05 - the second pass.
REPEATED_HOUR = "\n".join(
    [
        "27.10.24, 01:55 - Anna: vor der Umstellung",
        "27.10.24, 02:50 - Anna: erste Runde",
        "27.10.24, 02:05 - Ralf: zweite Runde",
        "27.10.24, 02:40 - Anna: noch zweite Runde",
        "27.10.24, 03:10 - Ralf: danach",
        "",
    ]
)


def write_export(directory: Path, text: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "_chat.txt").write_text(text, encoding="utf-8")
    return directory


def parse(text: str):
    return whatsapp.parse_chat(text, name="test")


# ---------------------------------------------------------------------------
# iOS notes filed under a name
# ---------------------------------------------------------------------------


class TestANoteUnderAName:
    def test_the_groups_notes_are_nobodys(self):
        """id: ADR-0005"""
        chat = parse(IOS_GROUP)

        assert [(m.sender, m.text) for m in chat.messages if not m.sender] == [
            (
                "",
                "Nachrichten und Anrufe sind Ende-zu-Ende-verschlüsselt. Niemand außerhalb "
                "dieses Chats, nicht einmal WhatsApp, kann sie lesen oder anhören.",
            ),
            ("", "Anna hat die Gruppe „Projektgruppe“ erstellt."),
            ("", "Anna hat Ralf hinzugefügt."),
            ("", "Ralf hat die Gruppe verlassen."),
        ]
        assert chat.participants == ("Anna", "Ralf")

    def test_the_encryption_note_of_a_one_to_one_chat_is_nobodys(self):
        """id: ADR-0005"""
        note, question, answer = parse(IOS_ONE_TO_ONE).messages

        assert note.is_system_note
        assert note.text.startswith("Messages and calls are end-to-end encrypted.")
        assert (question.sender, answer.sender) == ("Anna", "Ralf")

    def test_a_person_typing_a_notes_words_is_still_their_sender(self):
        """No mark after the colon: Ralf wrote it.

        id: ADR-0005
        """
        [message] = parse(
            "[12.03.24, 09:02:00] Ralf: Anna hat Ralf hinzugefügt, danke"
        ).messages

        assert (message.sender, message.text) == (
            "Ralf",
            "Anna hat Ralf hinzugefügt, danke",
        )

    @pytest.mark.parametrize(
        "line, sender",
        [
            (
                f"[12.03.24, 09:03:00] Anna: {LRM}<attached: 00000012-PHOTO-2024-03-12-09-03-00.jpg>",
                "Anna",
            ),
            (
                f"[12.03.24, 09:04:00] Ralf: {LRM}Du hast diese Nachricht gelöscht.",
                "Ralf",
            ),
            (f"[12.03.24, 09:04:00] Ralf: {LRM}You deleted this message.", "Ralf"),
            (f"[12.03.24, 09:04:00] Ralf: {LRM}This message was deleted.", "Ralf"),
            (
                f"[12.03.24, 09:04:00] Ralf: {LRM}Diese Nachricht wurde gelöscht.",
                "Ralf",
            ),
            (f"[12.03.24, 09:04:00] Ralf: {LRM}image omitted", "Ralf"),
            (f"[12.03.24, 09:04:00] Ralf: {LRM}Verpasster Sprachanruf", "Ralf"),
        ],
    )
    def test_a_marked_line_that_is_no_note_stays_its_senders(self, line, sender):
        """id: ADR-0005"""
        [message] = parse(line).messages

        assert message.sender == sender

    def test_the_mark_must_follow_the_senders_own_colon(self):
        """A mark later in the text, after a colon the person typed, is not the export's.

        id: ADR-0005
        """
        [message] = parse(
            f"[12.03.24, 09:04:00] Ralf: Hinweis: {LRM}Anna hat Ralf hinzugefügt"
        ).messages

        assert message.sender == "Ralf"

    def test_an_android_note_is_unchanged(self):
        """Android writes notes with no name at all; nothing here touches them.

        id: ADR-0005
        """
        [message] = parse("12.03.24, 09:00 - Anna hat Ralf hinzugefügt").messages

        assert (message.sender, message.text) == ("", "Anna hat Ralf hinzugefügt")


# ---------------------------------------------------------------------------
# Bug 116: time order
# ---------------------------------------------------------------------------


class TestTimeOrder:
    def test_a_message_written_late_takes_its_place_and_ties_keep_file_order(self):
        """id: ADR-0005"""
        texts = [m.text for m in parse(OUT_OF_ORDER).messages]

        assert texts == [
            "eins",
            "zwei, offline geschrieben",
            "drei",
            "vier, gleiche Minute",
            "fünf",
        ]

    def test_an_export_in_order_comes_back_exactly_as_the_file_gives_it(self):
        """id: ADR-0005"""
        raw = "\n".join(
            f"12.03.24, 09:{minute:02d} - Anna: m{i}"
            for i, minute in enumerate([0, 0, 1, 1, 1, 5])
        )

        assert [m.text for m in parse(raw).messages] == [f"m{i}" for i in range(6)]

    def test_the_repeated_hour_keeps_its_file_order(self):
        """id: ADR-0005"""
        messages = parse(REPEATED_HOUR).messages

        assert [m.text for m in messages] == [
            "vor der Umstellung",
            "erste Runde",
            "zweite Runde",
            "noch zweite Runde",
            "danach",
        ]
        assert [
            m.sent_at.astimezone(timezone.utc).strftime("%H:%M") for m in messages
        ] == [
            "23:55",
            "00:50",
            "01:05",
            "01:40",
            "02:10",
        ]

    def test_without_reading_the_second_pass_a_sort_would_reverse_that_hour(self):
        """The defect the second-pass reading prevents: every 02:xx read as the first pass.

        id: ADR-0005
        """
        first_pass_only = [
            m
            if m.sent_at.fold == 0
            else m.__class__(**{**m.__dict__, "sent_at": m.sent_at.replace(fold=0)})
            for m in parse(REPEATED_HOUR).messages
        ]

        naive = sorted(
            first_pass_only, key=lambda m: m.sent_at.astimezone(timezone.utc)
        )

        assert [m.text for m in naive][1:3] == ["zweite Runde", "noch zweite Runde"]


# ---------------------------------------------------------------------------
# What it changes for an archive
# ---------------------------------------------------------------------------

#: name -> (export, fingerprint before, fingerprint now, identity before, identity now).
CHANGED = {
    "Projektgruppe": (
        IOS_GROUP,
        "1cbb6b3a1689430f929e79b62dbe3a32045d6dd43deb8053b00e6d174bff97c4",
        "4bbce26e2dd2bebb6cf7d5c1cb71818b9d6a917ad6377229a323e86da0b99503",
        "sha256:e0e940dd5508ec842a4de77a10338c47153dc0f20ed06ef533f0b76167aa9ef1",
        "sha256:dfaa841dad1e7743af276a84389cfcfe1e90a93d1435d90f060e942348a8d44f",
    ),
    "Anna": (
        IOS_ONE_TO_ONE,
        "8277a2bf21aef216e33cb3867dec8ef78b9e4d3be9a80d2f1c745023f6631a45",
        "80ab75d1b4ddb655868ea81d8ab10527bfbed5d05a91d71799b1f1d8156519cf",
        "sha256:3c1ca0aa13a2eba50249dca6d5e0573cd16e45f4d92d5a2ede57b1c48c5fa6a1",
        "sha256:dfb29d77d74be7a33253dc45ceaf0d7bcbca88158f371320c0e24638bef3396c",
    ),
    "Spaet": (
        OUT_OF_ORDER,
        "725bbbe63eac628118d3bdc48503d46b9c4c293fb46b8da8e9e024198edc0b3f",
        "e5eb141231935e51829e324b6fb6cb7518f6880642cdbc103e7471cc65a132dc",
        "sha256:b536c739cedee420c75b4252a560f7dc04f3e9ae4bb0129be21734faf4b43d2f",
        "sha256:3b7dc4b2cb03df8fa8cf63f2f9c1ae9b01c4611d5874385e52fcd2a2ff75a149",
    ),
    "Nacht": (
        REPEATED_HOUR,
        "3c1d54b68475ddedd4fc0049aa06c7496195e4f08d38dea6d4ac0dfa358ac008",
        "3c1d54b68475ddedd4fc0049aa06c7496195e4f08d38dea6d4ac0dfa358ac008",
        "sha256:885c6f9b63f70d89b3fa3b2c7b381e8165d0d74ad00115f9eae76c39a2270918",
        "sha256:885c6f9b63f70d89b3fa3b2c7b381e8165d0d74ad00115f9eae76c39a2270918",
    ),
}


@pytest.fixture
def settings(tmp_path, settings_for):
    return settings_for(tmp_path / "box")


def as_before(monkeypatch) -> None:
    """The parser as it was: file order, and no note filed under a name."""
    monkeypatch.setattr(whatsapp, "_in_time_order", lambda messages: list(messages))
    monkeypatch.setattr(whatsapp, "_note_under_a_name", lambda *args: False)


@pytest.mark.parametrize("name", list(CHANGED))
def test_the_pinned_fingerprints_and_identities(tmp_path, settings, monkeypatch, name):
    """id: ADR-0005"""
    export_text, before, now, identity_before, identity_now = CHANGED[name]
    export = write_export(tmp_path / name, export_text)

    with monkeypatch.context() as old:
        as_before(old)
        assert conversation_fingerprint(read_conversation(export).messages) == before
    run_chat_import(settings, export)

    assert conversation_fingerprint(read_conversation(export).messages) == now
    assert [unit["message_identity"] for unit in chat_units(tmp_path / "box")] == [
        identity_now
    ]
    assert (before == now) is (identity_before == identity_now)


@pytest.mark.parametrize("name", ["Projektgruppe", "Anna", "Spaet"])
def test_an_archive_imported_before_is_healed_by_one_reparse(
    tmp_path, settings, monkeypatch, capsys, name
):
    """id: ADR-0005"""
    export = write_export(tmp_path / name, CHANGED[name][0])
    with monkeypatch.context() as old:
        as_before(old)
        run_chat_import(settings, export)
    [old_unit] = chat_units(tmp_path / "box")
    assert old_unit["conversation_fingerprint"] == CHANGED[name][1]

    plain = run_chat_import(settings, export)
    refresh = run_chat_import(settings, export, refresh=True)
    reparse = run_chat_import(settings, export, refresh=True, reparse=True)
    again = run_chat_import(settings, export)

    # A plain import counts the burst as changed and makes no second copy.
    assert (plain.imported, plain.already_present, plain.changed) == (0, 0, 1)
    # --refresh cannot show it is the same conversation, and writes nothing.
    assert (refresh.refreshed, refresh.refresh_refused) == (0, 1)
    assert "--refresh --reparse" in capsys.readouterr().out
    # --reparse rewrites it in place, analysis kept, nothing moved aside.
    assert (reparse.refreshed, reparse.imported, reparse.moved_aside) == (1, 0, [])
    [unit] = chat_units(tmp_path / "box")
    assert unit["_dir"] == old_unit["_dir"]
    assert unit["conversation_fingerprint"] == CHANGED[name][2]
    assert (again.imported, again.already_present, again.changed, again.unmatched) == (
        0,
        1,
        0,
        0,
    )
    opening = opening_messages_from_units({unit["segment"]: unit["_dir"]})
    assert conversation_fingerprint(opening) == CHANGED[name][2]
