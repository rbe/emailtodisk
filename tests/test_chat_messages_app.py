"""`import-chat` with the folder of the app Messages of a Mac: SMS and iMessage."""

from __future__ import annotations

import json
from pathlib import Path
import plistlib
import sqlite3
import tempfile

import pytest

from email_to_disk.acquire.chat.attributed_text import attributed_text, read_summary
from email_to_disk.acquire.chat.importer import run_chat_import
from email_to_disk.acquire.chat.vcard import Contacts
from email_to_disk.archive.chat_exports import scan_exports
from tests.fixtures.messages_app import MessagesFolder, attributed
from tests.import_job import finished_import

ANNA, BOB = "+4915123456789", "bob@example.invalid"


@pytest.fixture
def copy(tmp_path) -> MessagesFolder:
    return MessagesFolder(tmp_path / "Messages")


@pytest.fixture
def root(tmp_path) -> Path:
    return tmp_path / "archive"


@pytest.fixture
def imported(root, copy, settings_for):
    def run(**options):
        return run_chat_import(settings_for(root), copy.folder, **options)

    return run


def bodies(root: Path) -> dict[str, list[str]]:
    """``messages/<chat>`` -> the lines of its units, without headers, in order."""
    found: dict[str, list[str]] = {}
    for body in sorted(root.glob("messages/*/*/*/message_body.txt")):
        lines = body.read_text(encoding="utf-8").split("\n")
        said = [line for line in lines if line and not line.startswith("#")]
        found.setdefault(body.parents[2].name, []).extend(said)
    return found


def metadata(root: Path) -> list[dict]:
    return [
        json.loads(path.read_text(encoding="utf-8"))
        for path in sorted(root.glob("messages/*/*/*/unit_metadata.json"))
    ]


def test_sms_and_imessage_with_one_number_are_one_chat(root, copy, imported):
    """id: ADR-2027-01-01-8j2"""
    sms, blue = copy.person(ANNA, "SMS"), copy.person(ANNA)
    first = copy.chat(sms, address=ANNA, service_name="SMS")
    second = copy.chat(blue, address=ANNA, service_name="iMessage")
    copy.say(first, sms, 0, "Are you coming?")
    copy.say(second, 0, 1, "Yes")
    copy.say(second, blue, 2, "Good")

    assert imported().imported == 1
    assert bodies(root) == {
        "4915123456789": [
            "[2025-01-01 11:00] +4915123456789: Are you coming?",
            "[2025-01-01 11:01] Me: Yes",
            "[2025-01-01 11:02] +4915123456789: Good",
        ]
    }


def test_the_file_with_contacts_gives_the_names(root, copy, imported, capsys):
    """id: ADR-2027-01-01-8j2"""
    copy.contacts(
        ("Anna Example", "item1.TEL;type=CELL:0151 2345 6789"),
        ("Bob\\, the gardener", "EMAIL;type=HOME:Bob@Example.invalid"),
        ("Example Owner", "TEL:+49 151 99999999"),
    )
    anna, bob = copy.person(ANNA), copy.person(BOB)
    one = copy.chat(anna, address=ANNA)
    club = copy.chat(anna, bob, address="chat123", group=True)
    copy.say(one, 0, 0, "Hello", destination_caller_id="+4915199999999")
    copy.say(club, bob, 1, "Seeds")

    imported()

    assert bodies(root) == {
        "Anna-Example": ["[2025-01-01 11:00] Example Owner: Hello"],
        "Anna-Example-Bob-the-gardener": [
            "[2025-01-01 11:01] Bob, the gardener: Seeds"
        ],
    }
    assert "No contact with a number" not in capsys.readouterr().out


def test_a_number_that_two_contacts_share_has_no_name(root, copy, imported):
    """id: ADR-2027-01-01-8j2"""
    copy.contacts(("Anna", f"TEL:{ANNA}"), ("Carla", f"TEL:{ANNA}"))
    anna = copy.person(ANNA)
    copy.say(copy.chat(anna, address=ANNA), anna, 0, "Hello")

    imported()

    assert metadata(root)[0]["conversation"] == ANNA


def test_a_sender_with_a_name_and_a_short_number_stay_as_they_are(
    root, copy, imported, capsys
):
    """id: ADR-2027-01-01-8j2"""
    bank, short = copy.person("MyBank"), copy.person("72345")
    copy.say(copy.chat(bank, address="MyBank"), bank, 0, "Hello")
    copy.say(copy.chat(short, address="72345"), short, 1, "Code")

    imported()

    assert set(bodies(root)) == {"MyBank", "72345"}
    assert "No contact with a number" in capsys.readouterr().out


def test_a_group_has_its_own_name_or_those_of_its_members(root, copy, imported):
    """id: ADR-2027-01-01-8j2"""
    people = [copy.person(f"p{number}@example.invalid") for number in range(4)]
    named = copy.chat(*people, address="chat1", group=True, display_name="Garden: club")
    unnamed = copy.chat(*people, address="chat2", group=True)
    copy.say(named, people[0], 0, "One")
    copy.say(unnamed, people[1], 1, "Two")

    imported()

    assert {unit["conversation"] for unit in metadata(root)} == {
        "Garden club",
        "p0@example.invalid, p1@example.invalid, p2@example.invalid and others",
    }


def test_a_second_import_writes_only_the_new_messages(root, copy, imported):
    """Also after a message was deleted.

    id: ADR-2027-01-01-8j2
    """
    anna = copy.person(ANNA)
    chat = copy.chat(anna, address=ANNA)
    for minute in range(3):
        copy.say(chat, anna, minute, f"Words {minute}")
    imported()
    assert imported().imported == 0

    copy.run("DELETE FROM message WHERE text = 'Words 0'")
    copy.contacts(("Anna", f"TEL:{ANNA}"))
    copy.say(chat, anna, 3, "Words 3")
    assert imported().imported == 1

    assert sum(len(unit["message_ids"]) for unit in metadata(root)) == 4
    assert {unit["conversation"] for unit in metadata(root)} == {ANNA}


@pytest.mark.parametrize("text", ["Seeds 🌻", "Long " * 200])
def test_a_text_that_only_the_rich_form_holds_is_read(root, copy, imported, text):
    """id: ADR-2027-01-01-8j2"""
    anna = copy.person(ANNA)
    chat = copy.chat(anna, address=ANNA)
    copy.say(chat, anna, 0, None, attributedBody=attributed(text))

    imported()

    (said,) = bodies(root)["4915123456789"]
    assert said == f"[2025-01-01 11:00] {ANNA}: {text.strip()}"


@pytest.mark.parametrize(
    "data", [b"", b"NSString", b"NSString\x84\x01+", b"\x84\x01+\x02ab"]
)
def test_a_rich_form_that_is_cut_off_gives_no_text(data):
    """id: ADR-2027-01-01-8j2"""
    assert attributed_text(data) == ""


def test_files_are_linked_to_their_line(root, copy, imported):
    """id: ADR-2027-01-01-8j2"""
    anna = copy.person(ANNA)
    chat = copy.chat(anna, address=ANNA)
    photo = copy.say(chat, anna, 0, "\ufffcLook")
    copy.attach(photo, "IMG_1.heic", "image/heic", b"photo")
    voice = copy.say(chat, anna, 1, "\ufffc", is_audio_message=1)
    copy.attach(voice, "Audio Message.caf", "audio/x-caf", b"voice")
    gone = copy.say(chat, anna, 2, "\ufffc")
    copy.attach(gone, "Lease.pdf", "application/pdf", None)
    link = copy.say(chat, anna, 3, "https://example.org")
    copy.attach(link, "x.pluginPayloadAttachment", "", b"preview")

    report = imported()

    assert bodies(root)["4915123456789"] == [
        f"[2025-01-01 11:00] {ANNA}: <photo>",
        "Look",
        f"[2025-01-01 11:01] {ANNA}: <voice message>",
        f"[2025-01-01 11:02] {ANNA}: <file: Lease.pdf, not included in the export>",
        f"[2025-01-01 11:03] {ANNA}: https://example.org",
    ]
    assert report.media_copied == 2
    assert [line["file"] for line in metadata(root)[0]["media_lines"]] == [
        "IMG_1.heic",
        "Audio Message.caf",
    ]


@pytest.mark.parametrize("path", ["../../secret.txt", "../chat.db"])
def test_a_path_out_of_the_attachments_is_not_read(
    root, copy, imported, tmp_path, path
):
    """id: ADR-2027-01-01-8j2"""
    (tmp_path / "secret.txt").write_text("secret", encoding="utf-8")
    anna = copy.person(ANNA)
    message = copy.say(copy.chat(anna, address=ANNA), anna, 0, "\ufffc")
    copy.attach(message, "a.txt", "text/plain", None)
    copy.run(
        f"UPDATE attachment SET filename = '~/Library/Messages/Attachments/{path}'"
    )

    assert imported().media_copied == 0
    assert not list(root.rglob("a.txt"))


@pytest.mark.parametrize(
    ("columns", "text"),
    [
        ({"date_retracted": 5}, "<deleted message>"),
        ({"associated_message_type": 1000}, "<sticker>"),
        ({"balloon_bundle_id": "com.example.game"}, "<message of an app>"),
        ({}, "<empty message>"),
        ({"subject": "Hello"}, "Hello"),
    ],
)
def test_a_message_without_a_text_says_what_it_is(root, copy, imported, columns, text):
    """id: ADR-2027-01-01-8j2"""
    anna = copy.person(ANNA)
    copy.say(copy.chat(anna, address=ANNA), anna, 0, None, **columns)

    imported()

    assert bodies(root)["4915123456789"] == [f"[2025-01-01 11:00] {ANNA}: {text}"]


def test_reactions_notices_plans_and_the_bin_are_not_imported(
    root, copy, imported, capsys
):
    """id: ADR-2027-01-01-8j2"""
    anna = copy.person(ANNA)
    chat = copy.chat(anna, address=ANNA)
    copy.say(chat, anna, 0, "Hello")
    copy.say(chat, anna, 1, "Liked “Hello”", associated_message_type=2001)
    copy.say(chat, anna, 2, None, item_type=2)
    copy.say(chat, 0, 3, "Tomorrow", schedule_type=2, is_sent=0)
    copy.say(chat, 0, 4, "Thrown away")
    copy.say(chat, 0, 5, "Lost")
    copy.run(
        "DELETE FROM chat_message_join WHERE message_id > 4;"
        "CREATE TABLE chat_recoverable_message_join (chat_id INTEGER, message_id INTEGER);"
        "INSERT INTO chat_recoverable_message_join VALUES (1, 5)"
    )

    imported()

    assert bodies(root)["4915123456789"] == [f"[2025-01-01 11:00] {ANNA}: Hello"]
    out = capsys.readouterr().out
    assert "1 notice(s) of the app" in out
    assert "1 message(s) in Recently Deleted" in out
    assert "1 message(s) belong to no chat" in out
    assert "1 message(s) that wait to be sent" in out


def test_a_reply_names_the_message_that_it_answers(root, copy, imported):
    """id: ADR-2027-01-01-8j2"""
    anna = copy.person(ANNA)
    chat = copy.chat(anna, address=ANNA)
    copy.say(chat, anna, 0, "Are you coming?", guid="question")
    copy.say(chat, 0, 1, "Yes", thread_originator_guid="question")

    imported()

    assert bodies(root)["4915123456789"][1] == (
        f"[2025-01-01 11:01] Me (reply to 2025-01-01 11:00 {ANNA}): Yes"
    )


def test_what_the_app_has_not_written_into_the_database_is_read_too(
    root, copy, imported, tmp_path, monkeypatch
):
    """id: ADR-2027-01-01-8j2"""
    anna = copy.person(ANNA)
    chat = copy.chat(anna, address=ANNA)
    database = sqlite3.connect(copy.folder / "chat.db")
    database.execute("PRAGMA journal_mode=WAL")
    database.execute("SELECT * FROM chat").fetchall()
    copy.say(chat, anna, 0, "New")
    saved = {path.name: path.read_bytes() for path in copy.folder.glob("chat.db*")}
    database.close()
    for path in copy.folder.glob("chat.db*"):
        path.unlink()
    for name in ("chat.db", "chat.db-wal"):
        (copy.folder / name).write_bytes(saved[name])
    before = {path.name for path in copy.folder.iterdir()}
    temporary = tmp_path / "temporary"
    temporary.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temporary))

    imported()

    assert bodies(root)["4915123456789"] == [f"[2025-01-01 11:00] {ANNA}: New"]
    assert {path.name for path in copy.folder.iterdir()} == before
    assert not list(temporary.iterdir())


def test_an_old_database_with_seconds_and_fewer_columns_is_read(root, copy, imported):
    """id: ADR-2027-01-01-8j2"""
    anna = copy.person(ANNA)
    copy.say(copy.chat(anna, address=ANNA), anna, 0, "Old", date=757_418_400)
    for column in ("attributedBody", "date_retracted", "schedule_type"):
        copy.run(f"ALTER TABLE message DROP COLUMN {column}")

    imported()

    assert bodies(root)["4915123456789"] == [f"[2025-01-01 11:00] {ANNA}: Old"]


def test_a_database_that_was_copied_badly_is_refused(root, copy, imported, capsys):
    """id: ADR-2027-01-01-8j2"""
    (copy.folder / "chat.db").write_bytes(b"no database, but long enough" * 40)

    report = imported()

    assert report.failed == 1 and not root.exists()
    assert "Quit the app Messages" in capsys.readouterr().out


def test_a_row_that_cannot_be_read_costs_that_row(root, copy, imported, capsys):
    """id: ADR-2027-01-01-8j2"""
    anna = copy.person(ANNA)
    chat = copy.chat(anna, address=ANNA)
    copy.say(chat, anna, 0, "Hello")
    copy.say(chat, anna, 1, "No time", date=None)

    assert imported().imported == 1
    out = capsys.readouterr().out
    assert "1 message(s) of chat.db could not be read" in out
    assert "Their numbers: 2." in out and "No time" not in out


def test_nest_reads_no_chat_out_of_a_copy_of_messages(copy):
    """id: ADR-2027-01-01-8j2"""
    scan = scan_exports(
        copy.folder,
        shown_root="DIR",
        zones=["Europe/Berlin"],
        filing_zone="Europe/Berlin",
    )

    assert scan.skipped == [(".", "is a copy of Messages, which settles no chat.")]


def texts_by_chat(root: Path) -> dict[str, list[str]]:
    return {
        chat: [line.split(": ", 1)[1] for line in lines]
        for chat, lines in bodies(root).items()
    }


def test_messages_of_one_time_keep_their_place_and_are_told_apart_later(
    root, copy, imported
):
    """The parts of a long SMS have one time, and another copy can hold other parts.

    id: ADR-2027-01-01-8j2
    """
    anna = copy.person(ANNA)
    chat = copy.chat(anna, address=ANNA)
    copy.say(chat, anna, 0, "Part 2", guid="two", ROWID=20)
    copy.say(chat, anna, 0, "Part 3", guid="three", ROWID=30)
    imported()
    copy.run("DELETE FROM message WHERE guid = 'two'")
    copy.say(chat, anna, 0, "Part 1", guid="one", ROWID=10)
    copy.run(
        "UPDATE message SET ROWID = 99 WHERE guid = 'three';"
        "UPDATE chat_message_join SET message_id = 99 WHERE message_id = 30"
    )

    assert imported().imported == 1

    said = texts_by_chat(root)["4915123456789"]
    assert sorted(said) == ["Part 1", "Part 2", "Part 3"]
    assert said.index("Part 2") < said.index("Part 3")


def test_a_group_with_a_new_identifier_stays_one_chat(root, copy, imported):
    """id: ADR-2027-01-01-8j2"""
    anna = copy.person(ANNA)
    group = {"group": True, "display_name": "Club", "group_id": "G"}
    first = copy.chat(anna, address="chat1", **group)
    second = copy.chat(anna, address="chat2", **group)
    copy.say(first, anna, 0, "One")
    copy.say(second, anna, 1, "Two")
    imported()
    copy.run(
        "UPDATE chat SET ROWID = 9 WHERE ROWID = 1;"
        "UPDATE chat_message_join SET chat_id = 9 WHERE chat_id = 1"
    )

    assert imported().imported == 0
    assert texts_by_chat(root) == {"Club": ["One", "Two"]}


@pytest.mark.parametrize(
    ("contact", "handle", "is_found"),
    [
        ("0151 2345 6789", ANNA, True),
        ("+49 (0)151 2345-6789", ANNA, True),
        ("0049 151 23456789", ANNA, True),
        (ANNA, "0151 23456789", True),
        ("(212) 555-0123", "+12125550123", True),
        ("+12125550123", "+13125550123", False),
        (ANNA, "+4915223456789", False),
        (ANNA, "+4315123456789", False),
        ("2345678", ANNA, False),
        ("24", "Check24", False),
        (ANNA, "A4915123456789", False),
        ("072345", "72345", False),
        ("", "", False),
    ],
)
def test_a_number_finds_only_its_own_contact(contact, handle, is_found):
    """id: ADR-2027-01-01-8j2"""
    contacts = Contacts()
    contacts.add("Anna", [contact])

    assert contacts.name_of(handle) == ("Anna" if is_found else "")


def test_a_number_and_a_mail_address_are_two_chats(root, copy, imported):
    """id: ADR-2027-01-01-8j2"""
    copy.contacts(("Anna", f"TEL:{ANNA}\r\nEMAIL:anna@example.invalid"))
    for minute, address in enumerate((ANNA, "anna@example.invalid")):
        anna = copy.person(address)
        copy.say(copy.chat(anna, address=address), anna, minute, "Hello")

    imported()

    assert {unit["conversation"] for unit in metadata(root)} == {"Anna", "Anna (2)"}


def summary(**parts) -> bytes:
    return plistlib.dumps(parts, fmt=plistlib.FMT_BINARY)


@pytest.mark.parametrize(
    ("columns", "text"),
    [
        (
            {
                "message_summary_info": summary(
                    ec={"0": [{"t": attributed("Helo")}, {"t": attributed("Hello")}]}
                )
            },
            "Hello",
        ),
        ({"message_summary_info": summary(rp=[0])}, "<deleted message>"),
        ({"message_summary_info": b"bplist00broken"}, "<text that could not be read>"),
        ({"date_edited": 0, "attributedBody": b"x"}, "<text that could not be read>"),
    ],
)
def test_an_edited_message_has_its_last_text(
    root, copy, imported, capsys, columns, text
):
    """id: ADR-2027-01-01-8j2"""
    anna = copy.person(ANNA)
    chat = copy.chat(anna, address=ANNA)
    copy.say(chat, anna, 0, None, **{"date_edited": 5, **columns})

    imported()

    assert texts_by_chat(root)["4915123456789"] == [text]
    is_named = (
        "1 message(s) have a text that could not be read" in capsys.readouterr().out
    )
    assert is_named == (text == "<text that could not be read>")


@pytest.mark.parametrize(
    "data",
    [b"", b"junk", summary(ec={"x": []}), plistlib.dumps([1], fmt=plistlib.FMT_BINARY)],
)
def test_a_summary_of_another_form_says_nothing(data):
    """id: ADR-2027-01-01-8j2"""
    assert read_summary(data).text == ""


def test_files_that_the_copy_lacks_are_counted_before_the_import(
    copy, imported, capsys
):
    """id: ADR-2027-01-01-8j2"""
    anna = copy.person(ANNA)
    message = copy.say(copy.chat(anna, address=ANNA), anna, 0, "\ufffc")
    copy.attach(message, "Lease.pdf", "application/pdf", None)

    imported(dry_run=True)

    assert "1 file(s) are not in the copy" in capsys.readouterr().out


def test_a_link_below_the_attachments_is_not_followed(root, copy, imported, tmp_path):
    """id: ADR-2027-01-01-8j2"""
    (tmp_path / "secret.txt").write_text("secret", encoding="utf-8")
    anna = copy.person(ANNA)
    message = copy.say(copy.chat(anna, address=ANNA), anna, 0, "\ufffc")
    copy.attach(message, "a.txt", "text/plain", b"x")
    (attached,) = copy.folder.rglob("a.txt")
    attached.unlink()
    attached.symlink_to(tmp_path / "secret.txt")

    assert imported().media_copied == 0
    assert not list(root.rglob("a.txt"))


def test_the_database_itself_can_be_the_source(root, copy, settings_for):
    """id: ADR-2027-01-01-8j2"""
    anna = copy.person(ANNA)
    copy.say(copy.chat(anna, address=ANNA), anna, 0, "Hello")

    report = run_chat_import(settings_for(root), copy.folder / "chat.db")

    assert report.imported == 1


def test_an_empty_database_says_so(root, imported, capsys):
    """id: ADR-2027-01-01-8j2"""
    assert imported().imported == 0
    assert "Nothing to import" in capsys.readouterr().out
    assert not root.exists()


def test_the_page_import_reads_the_folder(root, copy, settings_for, import_folder):
    """id: ADR-2027-01-01-8j2"""
    root.mkdir()
    anna = copy.person(ANNA)
    copy.say(copy.chat(anna, address=ANNA), anna, 0, "Hello")

    job = finished_import(
        root, {"kind": "chat", "source": str(copy.folder)}, settings_for(root)
    )

    assert job["state"] == "done", job
    assert texts_by_chat(root) == {"4915123456789": ["Hello"]}
