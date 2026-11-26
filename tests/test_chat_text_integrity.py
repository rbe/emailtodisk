"""Text integrity of a chat import: module 3's chat part.

Four findings, each a way the words in an archive stopped being the words in
the export without anything saying so:

- RC17: ``_chat.txt`` and Telegram pages were read with ``errors="ignore"``,
  so a byte that was not UTF-8 vanished. Now a file is decoded strictly, a
  byte-order mark decides UTF-16, and a byte that is not UTF-8 is kept as the
  Windows-1252 character it most likely was, with a warning naming the file.
- RC18, first half: a folder holding two WhatsApp exports imported the first
  and said nothing about the second. Now it is refused, naming both.
- RC18, second half, with A5-chat: a system note holding ": " read its first
  clause as a sender and invented a participant. Now the clause is checked
  against phrase lists (``whatsapp.SYSTEM_NOTE_PHRASES``).
- RC22, with wave 99's limit 9: a continuation line shaped like a rendered
  message header read back as a message of its own. Now it is escaped when
  the body is written (``body_lines``), and unescaped when it is read.

And the constraint over all four: an ordinary export - valid UTF-8, no system
note holding ": ", no header-shaped continuation line - must fingerprint and
render exactly as before, or every chat already in an archive would stop
matching its export. The pinned digests below were computed by the code as it
was before this change.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from email_to_disk.acquire.chat import body_lines, export_text, whatsapp
from email_to_disk.acquire.chat.importer import (
    SeveralExportsError,
    conversation_fingerprint,
    messages_from_body,
    opening_messages_from_units,
    read_conversation,
    render_segment,
    run_chat_import,
    speaker_of_quote,
)
from email_to_disk.acquire.chat.importer import _MESSAGE_LINE_RE
from email_to_disk.acquire.chat.messages import ChatMessage
from email_to_disk.acquire.chat.segmentation import Segment
from email_to_disk.analysis.context_block import CONTEXT_BEGIN, CONTEXT_END
from email_to_disk.archive.chat_spans import CHAT_LINE
from email_to_disk.archive.storage import (
    BODY_FILENAME,
    UNIT_METADATA_FILENAME,
    ArchiveStorage,
)
from tests.fixtures.chat import (
    COVERAGE_SPECS,
    ChatExportSpec,
    ChatLine,
    write_chat_export,
)

BERLIN = "Europe/Berlin"


@pytest.fixture
def settings(tmp_path, settings_for):
    return settings_for(tmp_path / "box")


def chat_units(root: Path) -> list[dict]:
    storage = ArchiveStorage(root)
    found = []
    for unit in sorted(storage.list_unit_dirs()):
        metadata = json.loads(
            (unit / UNIT_METADATA_FILENAME).read_text(encoding="utf-8")
        )
        if metadata.get("kind") == "chat":
            found.append({**metadata, "_dir": unit})
    return sorted(found, key=lambda m: m["segment"])


# ---------------------------------------------------------------------------
# Nothing changes for an ordinary export
# ---------------------------------------------------------------------------

#: name -> (fingerprint, [message_identity per segment]), computed on the code
#: before this change. A change here means every archive's chats stop matching.
PINNED = {
    "WhatsApp mit Anna": (
        "bb95947e823f7cd1aa974d4ee9c0399fb9583887ee14a4a834c3ff7193882bb6",
        ["sha256:a511088a2d440861163e3417feeff0af92a560d8ea0ded791ee942eabbbc8ede"],
    ),
    "Projektgruppe": (
        "308c7a8a1c49178d49bf081016024c036bf8b203744f189e4fadb28c3ac939a0",
        ["sha256:a1f698439ec3168898c9bdc247340864b8bef9b226329035890cefbc560b683d"],
    ),
    "Afternoon chat": (
        "cbc80a2435047410e360c37afa6db6e31b7cd3063be89fc23c318c48e844ff07",
        ["sha256:91b847b613e92c3962e80fcd5015d32312c1f711553e874ab3cf3ba0c04cb753"],
    ),
    "Gruppe mit Hinweis": (
        "d298193b5972432011b2007a6b3daa8b6540cbfb8bbd81c81f3a011db36b6664",
        ["sha256:228025e09efc202b57829d410df8f465e36f9ce5af389b299824dd74c0cf0d18"],
    ),
    "Telegram mit Anna": (
        "69dcdf34e708b882f052a13ed34bc990bab14f3084ecc8a075f5eb2b05c1ed62",
        ["sha256:dfdd460b29c8d94759de043a6a75b11d6b4c64cb58e49723e8ef5c41bb75ebdd"],
    ),
    "Telegram Gruppe": (
        "23acc5c0d16cd58a845652db47a5ab631fca67378f21861b2e1c78fe7356c4b4",
        ["sha256:e3175321555bb36d671eba4477a2533a1a529b0ab8ddbdaac1afca6340bdcda6"],
    ),
    "Telegram Weiterleitung": (
        "45fd5de705f3f8694262bd9d9741118e86b61ddf48157d3b1e48417e9ac5b12f",
        ["sha256:28d73da7d46f2be1c4499b6bb86234dbae4ee941b22519e72ce3f7000b613ab1"],
    ),
    # Added with feature 42's voice-note fixtures, computed on the code before
    # module 3: recording which file a line carried must not move a body.
    "WhatsApp Sprachnachricht": (
        "5a50c8b836f1af096efa4713ae78fdcc792c042ccc83be749d4df120ee6ad9e3",
        ["sha256:b62a0423d7261a05bdd3c38cbaee41f7970412060732d9e60518a6dd08d4dc18"],
    ),
    "Telegram Sprachnachrichten": (
        "187d7ec2ef3f5397a7f2f18864eba630e316a4b4898600dffe9274dc74b367ad",
        ["sha256:641c5ead5caaffc822015cf22d67036a9c2b3985946e44cbd04625a1921f26ba"],
    ),
    "Grüße ohne Einfügung": (
        "f39570e99084b26764363ba7af5f5d0bc6a03bb62a87573ea75b7b7fa9ca0198",
        [
            "sha256:f715b6f8431c568b75308eeeaefcabb1a792d2177e0565deedb8e057f0b13d57",
            "sha256:f82febfe8d902cb3dfacb1f38479469bef015108c1aea41ed333eb8fb76ef470",
        ],
    ),
}


def multi_line_umlauts() -> ChatExportSpec:
    """Umlauts, typographic quotes, a euro sign, a '#' line, two bursts."""
    start = datetime(2024, 3, 12, 9, 0)
    return ChatExportSpec(
        name="Grüße ohne Einfügung",
        kind="whatsapp",
        clock="ios",
        lines=(
            ChatLine(
                start, "Anna", "Grüße aus Köln\nzweite Zeile mit „Anführung“ und 5 €"
            ),
            ChatLine(
                start + timedelta(minutes=2),
                "",
                "Nachrichten sind Ende-zu-Ende-verschluesselt.",
            ),
            ChatLine(
                start + timedelta(minutes=3),
                "Ralf",
                "ok\n# keine Überschrift\n- [ ] Liste",
            ),
            ChatLine(start + timedelta(hours=9), "Anna", "später"),
        ),
    )


@pytest.mark.parametrize(
    "spec", [*COVERAGE_SPECS, multi_line_umlauts()], ids=lambda spec: spec.name
)
def test_an_ordinary_export_fingerprints_and_renders_exactly_as_before(
    tmp_path, settings, spec
):
    """id: ADR-0005"""
    export = write_chat_export(tmp_path / "export" / spec.name, spec)
    fingerprint, identities = PINNED[spec.name]

    conversation = read_conversation(export)
    run_chat_import(settings, export)
    units = chat_units(tmp_path / "box")

    assert conversation_fingerprint(conversation.messages) == fingerprint
    assert [unit["message_identity"] for unit in units] == identities
    assert {unit["conversation_fingerprint"] for unit in units} == {fingerprint}


def test_a_pasted_impossible_date_keeps_the_fingerprint_it_had(tmp_path):
    """The body of such a burst changes (its line is now escaped), its fingerprint does not.

    id: ADR-0005
    """
    spec = multi_line_umlauts()
    lines = list(spec.lines)
    lines[2] = ChatLine(
        lines[2].sent_at,
        "Ralf",
        "ok\n# keine Überschrift\n[2024-02-30 10:00] Bob: aus dem Log",
    )
    export = write_chat_export(
        tmp_path / "Grüße Gruppe",
        ChatExportSpec("Grüße Gruppe", "whatsapp", tuple(lines)),
    )

    conversation = read_conversation(export)

    assert conversation_fingerprint(conversation.messages) == (
        "f66311bb2afa4cff61d9b809729fefb796b04c94327288c0e6fa26763481195a"
    )


# ---------------------------------------------------------------------------
# RC17: no byte vanishes
# ---------------------------------------------------------------------------


def write_bytes_export(directory: Path, data: bytes, name: str = "_chat.txt") -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / name).write_bytes(data)
    return directory


class TestDecoding:
    def test_a_cp1252_export_keeps_the_euro_and_the_quotes_and_says_so(
        self, tmp_path, capsys
    ):
        """id: ADR-0005"""
        raw = "[12.03.2024, 14:00:00] Anna: Preis 5 € „gut“ für Müller\n".encode(
            "cp1252"
        )
        export = write_bytes_export(tmp_path / "Anna", raw)

        [message] = read_conversation(export).messages

        assert message.text == "Preis 5 € „gut“ für Müller"
        out = capsys.readouterr().out
        assert "Warning" in out
        assert str(export / "_chat.txt") in out
        assert "Windows-1252" in out

    def test_a_stray_byte_in_a_utf8_export_is_kept_and_the_rest_stays_utf8(
        self, tmp_path, capsys
    ):
        """id: ADR-0005"""
        raw = (
            "[12.03.2024, 14:00:00] Anna: Grüße\n".encode()
            + b"[12.03.2024, 14:01:00] Ralf: kostet 5 \x80\n"
        )
        export = write_bytes_export(tmp_path / "Anna", raw)

        first, second = read_conversation(export).messages

        assert first.text == "Grüße"
        assert second.text == "kostet 5 €"
        out = capsys.readouterr().out
        assert "1 byte" in out and "line 2" in out

    def test_a_byte_cp1252_leaves_undefined_stays_visible(self):
        """id: ADR-0005"""
        text, problem = export_text.decode_export(b"a \x81 b")

        assert text == "a \\x81 b"
        assert problem

    def test_every_byte_survives_as_something_visible(self):
        """id: ADR-0005"""
        data = bytes(range(0x80, 0x100))

        text, problem = export_text.decode_export(data)

        assert problem
        assert not any(0x80 <= ord(ch) <= 0x9F for ch in text), (
            "a C1 control is invisible"
        )
        assert len(text) >= len(data)

    @pytest.mark.parametrize("encoding", ["utf-16", "utf-16-le", "utf-16-be"])
    def test_utf16_with_a_byte_order_mark_is_read(self, tmp_path, capsys, encoding):
        """id: ADR-0005"""
        text = "[12.03.2024, 14:00:00] Anna: Grüße\n"
        bom = {"utf-16": b"", "utf-16-le": b"\xff\xfe", "utf-16-be": b"\xfe\xff"}[
            encoding
        ]
        export = write_bytes_export(tmp_path / "Anna", bom + text.encode(encoding))

        [message] = read_conversation(export).messages

        assert (message.sender, message.text) == ("Anna", "Grüße")
        assert "Warning" not in capsys.readouterr().out

    def test_a_utf8_byte_order_mark_is_dropped(self):
        """id: ADR-0005"""
        text, problem = export_text.decode_export(b"\xef\xbb\xbf[x] y")

        assert (text, problem) == ("[x] y", "")

    def test_valid_utf8_reads_exactly_as_it_did_and_says_nothing(
        self, tmp_path, capsys
    ):
        """id: ADR-0005"""
        raw = "[12.03.2024, 14:00:00] Anna: Grüße „gut“ 5 €\n"
        export = write_bytes_export(tmp_path / "Anna", raw.encode("utf-8"))

        [message] = read_conversation(export).messages

        assert message.text == "Grüße „gut“ 5 €"
        assert capsys.readouterr().out == ""

    def test_a_telegram_page_that_is_not_utf8_keeps_its_bytes_and_says_so(
        self, tmp_path, capsys
    ):
        """id: ADR-0005"""
        directory = tmp_path / "tg"
        directory.mkdir()
        page = (
            '<div class="message default clearfix"><div class="body">'
            '<div class="pull_right date details" title="12.03.2024 14:32:11 UTC+01:00">x</div>'
            '<div class="from_name">Anna</div><div class="text">5 € für Müller</div></div></div>'
        )
        (directory / "messages.html").write_bytes(page.encode("cp1252"))

        [message] = read_conversation(directory).messages

        assert message.text == "5 € für Müller"
        assert "messages.html" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# RC18, first half: two exports in one folder
# ---------------------------------------------------------------------------


def two_exports(directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "WhatsApp Chat mit Anna.txt").write_text(
        "12.03.24, 09:00 - Anna: Hallo von Anna\n", encoding="utf-8"
    )
    (directory / "WhatsApp Chat mit Bob.txt").write_text(
        "12.03.24, 10:00 - Bob: Hallo von Bob\n", encoding="utf-8"
    )
    return directory


class TestSeveralExportsInOneFolder:
    def test_reading_the_folder_is_refused_naming_every_export(self, tmp_path):
        """id: ADR-0005"""
        with pytest.raises(SeveralExportsError) as refused:
            read_conversation(two_exports(tmp_path / "Exporte"))

        assert [p.name for p in refused.value.candidates] == [
            "WhatsApp Chat mit Anna.txt",
            "WhatsApp Chat mit Bob.txt",
        ]

    def test_importing_the_folder_writes_nothing_and_says_how_to_import_one(
        self, tmp_path, settings, capsys
    ):
        """id: ADR-0005"""
        export = two_exports(tmp_path / "Exporte")

        report = run_chat_import(settings, export)

        out = capsys.readouterr().out
        assert report.several_exports == [
            "WhatsApp Chat mit Anna.txt",
            "WhatsApp Chat mit Bob.txt",
        ]
        assert not report.created
        assert (
            "WhatsApp Chat mit Anna.txt" in out and "WhatsApp Chat mit Bob.txt" in out
        )
        assert "--from" in out and "Nothing was written." in out
        assert chat_units(tmp_path / "box") == []

    def test_two_chat_txt_files_are_refused_too(self, tmp_path):
        """id: ADR-0005"""
        directory = tmp_path / "Anna"
        directory.mkdir()
        for name in ("_chat.txt", "alt_chat.txt"):
            (directory / name).write_text(
                "[12.03.24, 09:00:00] Anna: x\n", encoding="utf-8"
            )

        with pytest.raises(SeveralExportsError):
            read_conversation(directory)

    def test_pointing_from_at_one_file_imports_that_export(self, tmp_path, settings):
        """id: ADR-0005"""
        export = two_exports(tmp_path / "Exporte")

        report = run_chat_import(settings, export / "WhatsApp Chat mit Bob.txt")

        [unit] = chat_units(tmp_path / "box")
        assert report.imported == 1
        assert unit["conversation"] == "Exporte"
        assert "Hallo von Bob" in (unit["_dir"] / BODY_FILENAME).read_text(
            encoding="utf-8"
        )

    def test_a_text_file_beside_the_export_is_not_a_second_export(self, tmp_path):
        """A shared document that holds no message header is an attachment, not a chat.

        id: ADR-0005
        """
        directory = two_exports(tmp_path / "Anna")
        (directory / "WhatsApp Chat mit Bob.txt").unlink()
        (directory / "Protokoll.txt").write_text(
            "Tagesordnung\n1. Punkt\n", encoding="utf-8"
        )

        conversation = read_conversation(directory)

        assert [m.text for m in conversation.messages] == ["Hallo von Anna"]


# ---------------------------------------------------------------------------
# RC18 second half, A5-chat: a system note invents no sender
# ---------------------------------------------------------------------------

SYSTEM_NOTES = [
    "Anna hat den Gruppennamen geändert zu: Projekt X",
    "Du hast diese Gruppe erstellt: Projekt",
    "Anna hat die Gruppe erstellt: Projekt",
    "Anna hat die Gruppenbeschreibung geändert: neue Regeln",
    "Anna hat den Betreff geändert: Sommerfest",
    "Anna hat das Gruppenbild geändert: neu",
    "Anna hat Bob hinzugefügt: willkommen",
    "Anna hat Bob entfernt: Grund",
    "Anna hat die Gruppe verlassen: tschüss",
    "Bob ist über den Einladungslink beigetreten: Gruppe",
    "Deine Sicherheitsnummer für Anna hat sich geändert: Tippe",
    "Nachrichten und Anrufe sind Ende-zu-Ende-verschlüsselt: mehr",
    "Anna hat die Gruppeneinstellungen geändert: nur Admins",
    "Anna changed the group name to: Project X",
    "Anna changed the subject to: Summer party",
    "Anna changed the group description: new rules",
    "Anna changed this group's icon: new",
    "You created group: Project",
    "Anna created this group: Project",
    "Anna added Bob: welcome",
    "Anna removed Bob: reason",
    "Anna left the group: bye",
    "Bob joined using this group's invite link: Project",
    "Your security code with Anna changed: Tap to learn more",
    "Messages and calls are end-to-end encrypted: more",
    "Anna changed the group settings: only admins",
]


class TestSystemNotes:
    @pytest.mark.parametrize("note", SYSTEM_NOTES)
    def test_a_note_holding_a_colon_is_a_system_note(self, note):
        """id: ADR-0005"""
        chat = whatsapp.parse_chat(
            f"[12.03.2024, 14:00:00] Anna: hallo\n[12.03.2024, 14:01:00] {note}",
            name="test",
        )

        _greeting, system = chat.messages
        assert system.is_system_note
        assert system.text == note
        assert chat.participants == ("Anna",)

    @pytest.mark.parametrize("note", SYSTEM_NOTES)
    def test_an_android_note_holding_a_colon_is_a_system_note(self, note):
        """id: ADR-0005"""
        [system] = whatsapp.parse_chat(
            f"12.03.24, 14:01 - {note}", name="test"
        ).messages

        assert (system.sender, system.text) == ("", note)

    @pytest.mark.parametrize(
        "name",
        [
            "Anna",
            "Dr. Müller",
            "Hans-Peter (Arbeit)",
            "+49 151 2345678",
            "Gruppe Nord",
            "Mama",
        ],
    )
    def test_a_name_is_still_a_sender(self, name):
        """id: ADR-0005"""
        [message] = whatsapp.parse_chat(
            f"[12.03.2024, 14:00:00] {name}: hallo", name="t"
        ).messages

        assert (message.sender, message.text) == (name, "hallo")

    def test_a_message_quoting_a_note_stays_its_writers(self):
        """id: ADR-0005"""
        [message] = whatsapp.parse_chat(
            "[12.03.2024, 14:00:00] Anna: Bob hat die Gruppe verlassen: schade",
            name="t",
        ).messages

        assert (message.sender, message.text) == (
            "Anna",
            "Bob hat die Gruppe verlassen: schade",
        )

    def test_the_rendered_note_reads_back_as_a_system_note(self, tmp_path, settings):
        """id: ADR-0005"""
        directory = tmp_path / "Gruppe"
        directory.mkdir()
        (directory / "_chat.txt").write_text(
            "[12.03.2024, 14:00:00] Anna: hallo\n"
            "[12.03.2024, 14:01:00] Anna hat den Gruppennamen geändert zu: Projekt X\n",
            encoding="utf-8",
        )

        run_chat_import(settings, directory)

        [unit] = chat_units(tmp_path / "box")
        body = (unit["_dir"] / BODY_FILENAME).read_text(encoding="utf-8")
        assert "] (system): Anna hat den Gruppennamen geändert zu: Projekt X" in body
        assert [m.sender for m in messages_from_body(body)] == ["Anna", ""]


# ---------------------------------------------------------------------------
# RC22 and wave 99's limit 9: a header-shaped line inside a message
# ---------------------------------------------------------------------------

PASTED = "[2024-03-01 10:00] Bob: Ich zahle nichts"


def part_of(*messages: ChatMessage) -> Segment:
    return Segment(messages=tuple(messages))


def at(minute: int) -> datetime:
    return datetime(2024, 3, 12, 9, minute)


class TestTheEscape:
    @pytest.mark.parametrize(
        "text",
        [
            f"Schau:\n{PASTED}",
            f"Schau:\n\\{PASTED}",
            f"Schau:\n\\\\{PASTED}",
            f"Schau:\r{PASTED}",
            f"Schau: {PASTED}",
            f"{PASTED}\n{PASTED}",
            "Schau:\n[2024-02-30 10:00] Bob: kein Datum",
            "kein\\ Escape\n\\ hier",
            "",
            f"Schau:\n{CONTEXT_BEGIN}\nmitten\n{CONTEXT_END}",
            f"Schau:\n\\{CONTEXT_END}",
            f"Schau:\r{CONTEXT_BEGIN} {CONTEXT_END}",
            f"Schau:\n{CONTEXT_END} und mehr\n {CONTEXT_BEGIN}",
        ],
    )
    def test_unescape_reverses_escape(self, text):
        """id: ADR-0005"""
        assert body_lines.unescape_text(body_lines.escape_text(text)) == text

    @pytest.mark.parametrize(
        "text", [f"Schau:\n{PASTED}", f"Schau:\r{PASTED}", f"a {PASTED}\n{PASTED}"]
    )
    def test_no_escaped_line_reads_as_a_header(self, text):
        """id: ADR-0005"""
        line = f"[2024-03-12 09:00] Anna: {body_lines.escape_text(text)}"

        later = line.splitlines()[1:]

        assert later
        assert not any(
            CHAT_LINE.match(each) or _MESSAGE_LINE_RE.match(each) for each in later
        )

    def test_text_without_such_a_line_is_written_unchanged(self):
        """id: ADR-0005"""
        text = (
            f"eins\n# zwei\n[ ] drei\n\\vier\n[2024-03-01] fünf\n"
            f"{CONTEXT_END} und mehr\n {CONTEXT_BEGIN}\n--- sechs ---"
        )

        assert body_lines.escape_text(text) == text

    def test_a_marker_line_gets_one_backslash(self):
        """id: ADR-0005"""
        text = f"Schau:\n{CONTEXT_BEGIN}\n\\{CONTEXT_END}"

        assert (
            body_lines.escape_text(text)
            == f"Schau:\n\\{CONTEXT_BEGIN}\n\\\\{CONTEXT_END}"
        )


def marker_message() -> ChatMessage:
    return ChatMessage(
        sent_at=at(0),
        sender="Anna",
        text=f"Kopiert:\n{CONTEXT_BEGIN}\nalter Text\n{CONTEXT_END}\nEnde",
    )


class TestAMarkerInsideAMessage:
    def test_it_is_escaped_and_reads_back_as_the_same_message(self):
        """id: ADR-0005"""
        ralf = ChatMessage(sent_at=at(1), sender="Ralf", text="ok")

        body = render_segment("Anna", part_of(marker_message(), ralf), 1)

        assert f"\n\\{CONTEXT_BEGIN}\n" in body and f"\n\\{CONTEXT_END}\n" in body
        assert [(m.sender, m.text) for m in messages_from_body(body)] == [
            ("Anna", marker_message().text),
            ("Ralf", "ok"),
        ]

    def test_it_ends_no_message_for_speaker_of_quote(self):
        """id: ADR-0005"""
        body = render_segment("Anna", part_of(marker_message()), 1)

        assert speaker_of_quote(body, "alter Text") == "Anna"
        assert speaker_of_quote(body, "Ende") == "Anna"

    def test_an_old_body_lost_the_marker_line_and_the_text_after_it(self):
        """What the escape fixes: unescaped, the reader took the line for a marker.

        id: ADR-0005
        """
        body = f"[2024-03-12 09:00] Anna: Kopiert:\n{CONTEXT_BEGIN}\nalter Text\n"

        [message] = messages_from_body(body)

        assert message.text == "Kopiert:"


def telegram_with_a_marker_line() -> ChatExportSpec:
    start = datetime(2024, 3, 12, 14, 0)
    return ChatExportSpec(
        name="Telegram Marker",
        kind="telegram",
        lines=(
            ChatLine(
                start, "Anna", f"Kopiert:\n{CONTEXT_END}\nweiter", message_id="message1"
            ),
            ChatLine(start + timedelta(minutes=1), "Bob", "gut", message_id="message2"),
        ),
    )


def test_a_marker_line_keeps_the_fingerprint_from_bodies_equal_to_the_exports(
    tmp_path, settings
):
    """id: ADR-0005"""
    export = write_chat_export(
        tmp_path / "Telegram Marker", telegram_with_a_marker_line()
    )
    from_export = conversation_fingerprint(read_conversation(export).messages)

    run_chat_import(settings, export)
    units = chat_units(tmp_path / "box")
    opening = opening_messages_from_units(
        {unit["segment"]: unit["_dir"] for unit in units}
    )

    assert [m.text for m in opening] == [f"Kopiert:\n{CONTEXT_END}\nweiter", "gut"]
    assert conversation_fingerprint(opening) == from_export


class TestTheBody:
    def test_the_pasted_line_is_escaped_and_reads_back_as_one_message(self):
        """id: ADR-0005"""
        message = ChatMessage(
            sent_at=at(0), sender="Anna", text=f"Schau, was er schrieb:\n{PASTED}"
        )

        body = render_segment("Anna", part_of(message), 1)

        assert f"\n\\{PASTED}\n" in body
        [read] = messages_from_body(body)
        assert (read.sender, read.text) == ("Anna", message.text)

    def test_speaker_of_quote_takes_no_name_from_a_pasted_line(self):
        """id: ADR-0005"""
        anna = ChatMessage(
            sent_at=at(0), sender="Anna", text=f"Schau, was er schrieb:\n{PASTED}"
        )
        ralf = ChatMessage(sent_at=at(1), sender="Ralf", text="Unglaublich")

        body = render_segment("Anna", part_of(anna, ralf), 1)

        assert speaker_of_quote(body, "Ich zahle nichts") == "Anna"
        assert speaker_of_quote(body, f"schrieb: {PASTED}") == "Anna"

    def test_a_body_the_old_writer_wrote_reads_and_renders_exactly_as_it_did(self):
        """No line needed escaping, so the old writer's bytes are the new writer's.

        id: ADR-0005
        """
        written_before = (
            "# Anna\n"
            "# Segment 1: 2024-03-12 09:00 to 2024-03-12 09:02\n"
            "\n"
            "[2024-03-12 09:00] Anna: Grüße\n"
            "zweite Zeile\n"
            "\\ein Backslash\n"
            "# keine Überschrift\n"
            "[2024-03-12 09:01] (system): Nachrichten sind verschlüsselt.\n"
            "[2024-03-12 09:02] Ralf: [2024-03-01] kein Kopf\n"
        )
        messages = [
            ChatMessage(
                sent_at=at(0),
                sender="Anna",
                text="Grüße\nzweite Zeile\n\\ein Backslash\n# keine Überschrift",
            ),
            ChatMessage(
                sent_at=at(1), sender="", text="Nachrichten sind verschlüsselt."
            ),
            ChatMessage(sent_at=at(2), sender="Ralf", text="[2024-03-01] kein Kopf"),
        ]

        assert (
            render_segment("Anna", part_of(*messages), 1, zone=BERLIN) == written_before
        )
        assert [
            (m.sent_at, m.sender, m.text) for m in messages_from_body(written_before)
        ] == [(m.sent_at, m.sender, m.text) for m in messages]

    def test_an_old_body_with_an_impossible_date_still_reads_as_text(self):
        """The rule bodies written before the escape relied on stays.

        id: ADR-0005
        """
        body = "[2024-03-12 09:00] Anna: schau\n[2024-02-30 10:00] Bob: aus dem Log\n"

        [message] = messages_from_body(body)

        assert message.text == "schau\n[2024-02-30 10:00] Bob: aus dem Log"


def telegram_with_a_pasted_date_line() -> ChatExportSpec:
    """Wave 99's limit 9: a Telegram message quoting a line whose stamp is a date."""
    start = datetime(2024, 3, 12, 14, 0)
    return ChatExportSpec(
        name="Telegram Zitat",
        kind="telegram",
        lines=(
            ChatLine(start, "Anna", "Hallo", message_id="message1"),
            ChatLine(
                start + timedelta(minutes=1),
                "Anna",
                f"Das stand im Verlauf:\n{PASTED}",
                message_id="message2",
            ),
            ChatLine(
                start + timedelta(minutes=2),
                "Bob",
                "Stimmt nicht",
                message_id="message3",
            ),
        ),
    )


def test_the_fingerprint_from_bodies_equals_the_exports(tmp_path, settings):
    """Wave 99's limit 9: before the escape, the bodies read back four messages, not three.

    id: ADR-0005
    """
    export = write_chat_export(
        tmp_path / "Telegram Zitat", telegram_with_a_pasted_date_line()
    )
    from_export = conversation_fingerprint(read_conversation(export).messages)

    run_chat_import(settings, export)
    units = chat_units(tmp_path / "box")
    opening = opening_messages_from_units(
        {unit["segment"]: unit["_dir"] for unit in units}
    )

    assert len(opening) == 3
    assert conversation_fingerprint(opening) == from_export
    assert {unit["conversation_fingerprint"] for unit in units} == {from_export}


def test_a_re_import_of_the_escaped_export_finds_every_burst_present(
    tmp_path, settings
):
    """id: ADR-0005"""
    export = write_chat_export(
        tmp_path / "Telegram Zitat", telegram_with_a_pasted_date_line()
    )
    run_chat_import(settings, export)

    again = run_chat_import(settings, export)

    assert (again.imported, again.changed, again.unmatched) == (0, 0, 0)
    assert again.already_present == again.segments
