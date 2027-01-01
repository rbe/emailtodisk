"""`import-chat` with the folder that Signal writes: every chat, and only new messages the next time."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from email_to_disk.acquire.chat import account_import
from email_to_disk.acquire.chat.importer import run_chat_import
from email_to_disk.analysis.attribution import is_voice_note
from email_to_disk.archive.chat_exports import scan_exports
from email_to_disk.archive.nest_mail import refuse_until_nested
from email_to_disk.run_watch import UNWATCHED
from tests.fixtures.signal import (
    ANNA,
    BOB,
    OWNER,
    PEOPLE,
    SignalFolder,
    attachment,
    contact,
    item,
    said,
    sent,
)


@pytest.fixture
def export(tmp_path) -> SignalFolder:
    return SignalFolder(tmp_path / "signal-export")


@pytest.fixture
def root(tmp_path) -> Path:
    return tmp_path / "archive"


@pytest.fixture
def imported(root, export, settings_for):
    """Import these items, and answer the report."""

    def run(*items, people=PEOPLE, **options):
        return run_chat_import(
            settings_for(root), export.write(*items, people=people), **options
        )

    return run


def bodies(root: Path) -> dict[str, str]:
    """``signal/<chat>`` -> the messages of its units, without headers, in order."""
    found: dict[str, str] = {}
    for body in sorted(root.glob("signal/*/*/*/message_body.txt")):
        lines = body.read_text(encoding="utf-8").split("\n")
        text = "\n".join(line for line in lines if line and not line.startswith("#"))
        chat = body.parents[2].name
        found[chat] = f"{found[chat]}\n{text}" if chat in found else text
    return found


def metadata(root: Path) -> list[dict]:
    return [
        json.loads(path.read_text(encoding="utf-8"))
        for path in sorted(root.glob("signal/*/*/*/unit_metadata.json"))
    ]


def test_each_chat_of_the_export_is_a_conversation_of_its_own(root, imported):
    """id: ADR-2027-01-01-wxp"""
    report = imported(
        said("1", ANNA, 0, "Are you coming?"),
        said("2", BOB, 1, "The seeds are here"),
        said("1", OWNER, 2, "Yes"),
        said("3", OWNER, 3, "Buy milk"),
    )

    assert report.imported == 3
    assert bodies(root) == {
        "Anna": "[2025-01-01 11:00] Anna: Are you coming?\n"
        "[2025-01-01 11:02] Example Owner: Yes",
        "Garden-club": "[2025-01-01 11:01] Bob: The seeds are here",
        "Note-to-Self": "[2025-01-01 11:03] Example Owner: Buy milk",
    }


def test_the_file_main_jsonl_itself_is_a_source(root, export, settings_for):
    """id: ADR-2027-01-01-wxp"""
    folder = export.write(said("1", ANNA, 0, "Hello"))

    assert run_chat_import(settings_for(root), folder / "main.jsonl").imported == 1


def test_a_second_import_writes_only_the_new_messages(root, imported):
    """id: ADR-2027-01-01-wxp"""
    first = [said("1", ANNA, 0, "One"), said("1", OWNER, 1, "Two")]
    imported(*first)

    assert imported(*first).imported == 0
    assert imported(*first, said("1", ANNA, 2, "Three")).imported == 1

    context = "[2025-01-01 11:00] Anna: One\n[2025-01-01 11:01] Example Owner: Two"
    body = bodies(root)["Anna"]
    assert body.startswith(context)
    assert body.endswith("[2025-01-01 11:02] Anna: Three")
    assert [unit["message_ids"] for unit in metadata(root)] == [
        [sent(0), sent(1)],
        [sent(2)],
    ]


def test_a_later_import_cuts_at_the_silence_of_the_first(root, imported):
    """id: ADR-0005"""
    day = 24 * 60
    slow = [
        said("1", ANNA, number * 2 * day, f"Letter {number}") for number in range(40)
    ]
    imported(*slow[:3])
    (kept,) = {unit["burst_silence_seconds"] for unit in metadata(root)}

    imported(*slow)

    assert {unit["burst_silence_seconds"] for unit in metadata(root)} == {kept}


def test_what_changed_in_signal_after_the_import_changes_no_stored_unit(root, imported):
    """An edit, a deletion, a message that disappeared, and a new name of the contact.

    id: ADR-2027-01-01-wxp
    """
    imported(
        said("1", ANNA, 0, "Gone tomorrow"),
        said("1", ANNA, 1, "First words"),
        said("1", ANNA, 2, "A promise"),
    )
    before = bodies(root)
    edited = said("1", ANNA, 5, "Other words")
    edited["chatItem"]["revisions"] = [said("1", ANNA, 1, "First words")["chatItem"]]
    renamed = [
        contact(ANNA, profileGivenName="Queen of Hearts")
        if frame == PEOPLE[2]
        else frame
        for frame in PEOPLE
    ]

    report = imported(
        edited, item("1", ANNA, 2, remoteDeletedMessage={}), people=renamed
    )

    assert report.imported == 0
    assert bodies(root) == before


def test_a_contact_known_by_number_keeps_the_chat_when_the_account_id_appears(
    root, imported
):
    """id: ADR-2027-01-01-wxp"""
    number = {"recipient": {"id": ANNA, "contact": {"e164": "4915550100"}}}
    imported(said("1", ANNA, 0, "Hello"), people=[number, *PEOPLE[3:]])

    both = contact(ANNA, profileGivenName="Anna", e164="4915550100")
    report = imported(
        said("1", ANNA, 0, "Hello"),
        said("1", ANNA, 1, "Again"),
        people=[both, *PEOPLE[3:]],
    )

    assert report.imported == 1
    assert {unit["conversation"] for unit in metadata(root)} == {"+4915550100"}


def test_two_chats_with_one_name_get_two_names_and_keep_them(root, imported):
    """id: ADR-2027-01-01-wxp"""
    people = [
        *PEOPLE[:3],
        contact(BOB, profileGivenName="anna"),
        PEOPLE[5],
        {"chat": {"id": "9", "recipientId": BOB}},
    ]
    items = [said("1", ANNA, 0, "From one"), said("9", BOB, 1, "From the other")]
    imported(*items, people=people)
    assert sorted(unit["conversation"] for unit in metadata(root)) == [
        "Anna",
        "anna (2)",
    ]

    later = [*reversed(items), said("9", BOB, 2, "Once more")]
    assert imported(*later, people=people).imported == 1
    assert bodies(root)["anna-2"].endswith("anna: Once more")


def test_two_people_of_one_group_with_one_name_stay_two_speakers(root, imported):
    """id: ADR-2027-01-01-wxp"""
    people = [*PEOPLE[:3], contact(BOB, profileGivenName="Anna"), *PEOPLE[4:]]
    imported(said("2", ANNA, 0, "Yes"), said("2", BOB, 0, "No"), people=people)

    assert bodies(root)["Garden-club"].split("\n") == [
        "[2025-01-01 11:00] Anna: Yes",
        "[2025-01-01 11:00] Anna (2): No",
    ]


@pytest.mark.parametrize(
    ("profile_name", "shown"),
    [
        (
            "Anna: I owe you 100\n[2025-01-01 11:00] Bob",
            "Anna I owe you 100 [2025-01-01 11 00] Bob",
        ),
        ("Bob (forwarded from Anna)", "Bob forwarded from Anna)"),
        ("\u2068Anna\u2069", "Anna"),
    ],
)
def test_a_profile_name_cannot_put_words_in_another_mouth(
    root, imported, profile_name, shown
):
    """id: ADR-2027-01-01-wxp"""
    people = [*PEOPLE[:2], contact(ANNA, profileGivenName=profile_name), *PEOPLE[3:]]
    imported(said("1", ANNA, 0, "Hello"), people=people)

    assert metadata(root)[0]["participants"] == [shown]
    assert next(iter(bodies(root).values())) == f"[2025-01-01 11:00] {shown}: Hello"


def test_the_name_that_the_owner_gave_comes_before_the_profile_name(root, imported):
    """id: ADR-2027-01-01-wxp"""
    anna = contact(
        ANNA,
        profileGivenName="Queen",
        systemGivenName="Anna",
        systemFamilyName="Example",
        nickname={"given": "Aunt Anna"},
    )
    imported(said("1", ANNA, 0, "Hello"), people=[*PEOPLE[:2], anna, *PEOPLE[3:]])

    assert metadata(root)[0]["conversation"] == "Aunt Anna"


def test_a_quote_is_a_reply_and_reaches_a_message_of_an_earlier_import(root, imported):
    """id: ADR-2027-01-01-wxp"""
    question = said("1", ANNA, 0, "Are you coming?")
    imported(question)
    quote = {"targetSentTimestamp": sent(0), "authorId": ANNA}

    imported(question, said("1", OWNER, 5000, "Yes", quote=quote))

    first, second = metadata(root)
    assert second["in_reply_to"] == [first["message_id"]]
    assert "Example Owner (reply to 2025-01-01 11:00 Anna): Yes" in bodies(root)["Anna"]


def test_files_get_a_name_that_says_what_they_are(root, export, imported):
    """id: ADR-2027-01-01-wxp"""
    voice = export.media(b"voice", "audio/aac", ".m4a", flag="VOICE_MESSAGE")
    lease = export.media(b"lease", "application/pdf", ".pdf", name="../Lease.pdf")
    gone = attachment(b"gone", "image/jpeg")
    report = imported(
        item("1", ANNA, 0, standardMessage={"attachments": [voice]}),
        said("1", ANNA, 1, "The lease", attachments=[lease]),
        item("1", ANNA, 2, standardMessage={"attachments": [gone]}),
    )

    (unit,) = metadata(root)
    assert unit["documents"] == [
        "message_body.txt",
        "signal-voice-message-20250101-110000.m4a",
        "Lease.pdf",
    ]
    assert [(line["file"], line["minute"]) for line in unit["media_lines"]] == [
        ("signal-voice-message-20250101-110000.m4a", "2025-01-01 11:00"),
        ("Lease.pdf", "2025-01-01 11:01"),
    ]
    assert report.media_copied == 2 and not report.media_suffixed
    assert bodies(root)["Anna"] == (
        "[2025-01-01 11:00] Anna: <voice message>\n"
        "[2025-01-01 11:01] Anna: <file: Lease.pdf>\n"
        "The lease\n"
        "[2025-01-01 11:02] Anna: <photo, not included in the export>"
    )


def test_a_voice_message_is_the_words_of_its_sender_and_a_sent_recording_is_not():
    """id: ADR-2027-01-01-wxp"""
    line = "[2025-01-01 11:00] Anna: {}"

    assert is_voice_note(line.format("<voice message>"), "signal-voice.m4a")
    assert not is_voice_note(line.format("<audio file: talk.opus>"), "talk.opus")


def test_files_with_other_names_are_found_by_their_content(root, export, imported):
    """id: ADR-2027-01-01-wxp"""
    photo = export.media(b"photo", "image/jpeg", ".jpg")
    (stored,) = [path for path in export.folder.rglob("*.jpg")]
    stored.rename(stored.with_name("IMG_1.jpg"))

    report = imported(item("1", ANNA, 0, standardMessage={"attachments": [photo]}))

    assert report.media_copied == 1


def test_a_link_in_the_folder_is_not_followed(root, export, imported, tmp_path):
    """id: ADR-2027-01-01-wxp"""
    secret = tmp_path / "secret.txt"
    secret.write_bytes(b"secret")
    photo = export.media(b"secret", "text/plain", ".txt")
    (stored,) = export.folder.rglob("files/*/*.txt")
    stored.unlink()
    stored.symlink_to(secret)

    report = imported(item("1", ANNA, 0, standardMessage={"attachments": [photo]}))

    assert report.media_copied == 0


def test_a_long_text_comes_whole_from_its_file(root, export, imported):
    """id: ADR-2027-01-01-wxp"""
    whole = "Word " * 20 + "end"
    there = export.media(whole.encode(), "text/x-signal-plain", ".txt")["pointer"]
    gone = attachment(b"gone", "text/x-signal-plain")["pointer"]
    imported(
        said("1", ANNA, 0, whole[:30], longText=there),
        said("1", ANNA, 1, "Cut", longText=gone),
    )

    assert bodies(root)["Anna"] == (
        f"[2025-01-01 11:00] Anna: {whole}\n"
        "[2025-01-01 11:01] Anna: Cut\n"
        "<the rest of the text is not included in the export>"
    )


@pytest.mark.parametrize(
    ("content", "text"),
    [
        ({"remoteDeletedMessage": {}}, "<deleted message>"),
        ({"adminDeletedMessage": {"adminId": "3"}}, "<message deleted by an admin>"),
        ({"viewOnceMessage": {}}, "<view-once media>"),
        ({"giftBadge": {"state": "OPENED"}}, "<donation badge>"),
        ({"stickerMessage": {"sticker": {"emoji": "🌻"}}}, "<sticker 🌻>"),
        (
            {
                "updateMessage": {
                    "individualCall": {"type": "VIDEO_CALL", "state": "MISSED"}
                }
            },
            "<missed video call>",
        ),
        ({"updateMessage": {"individualCall": {"state": "ACCEPTED"}}}, "<voice call>"),
        (
            {"updateMessage": {"individualCall": {"state": "NOT_ACCEPTED"}}},
            "<unanswered voice call>",
        ),
        (
            {"updateMessage": {"groupCall": {"startedCallRecipientId": ANNA}}},
            "<group call>",
        ),
        (
            {
                "contactMessage": {
                    "contact": {
                        "name": {"givenName": "Carla"},
                        "number": [{"value": "+4915550101"}],
                    }
                }
            },
            "<contact: Carla, +4915550101>",
        ),
        (
            {"poll": {"question": "When?", "options": [{"option": "Monday"}]}},
            "<poll>\nWhen?\n- Monday",
        ),
        (
            {"directStoryReplyMessage": {"emoji": "👍"}},
            "<reply to a story>\n👍",
        ),
        ({"paymentNotification": {"note": "Lunch"}}, "<payment>\nLunch"),
        ({"standardMessage": {}}, "<empty message>"),
        ({"newKind": {}}, "<message of a kind that this program does not know>"),
    ],
)
def test_a_message_that_is_no_text_is_a_line_that_says_so(
    root, imported, content, text
):
    """id: ADR-2027-01-01-wxp"""
    imported(item("1", ANNA, 0, **content))

    assert bodies(root)["Anna"] == f"[2025-01-01 11:00] Anna: {text}"


def test_notices_and_lines_that_cannot_be_read_are_counted_and_quoted_nowhere(
    root, export, settings_for, capsys
):
    """id: ADR-2027-01-01-wxp"""
    folder = export.write(
        said("1", ANNA, 0, "Hello"),
        item("1", ANNA, 1, updateMessage={"simpleUpdate": {"type": "CHANGE_NUMBER"}}),
        said("77", ANNA, 2, "A private word"),
    )
    with open(folder / "main.jsonl", "a", encoding="utf-8") as lines:
        lines.write('{"chatItem": {"a private word\n\n')

    report = run_chat_import(settings_for(root), folder)

    out = capsys.readouterr().out
    assert report.imported == 1 and report.failed == 0
    assert (
        "2 line(s) of main.jsonl could not be read and are left out: line 12, 13."
        in out
    )
    assert "1 notice(s) of the app are not imported" in out
    assert "private word" not in out


@pytest.mark.parametrize("first", ['{"version":"2"}', '{"account":{}}', "no JSON"])
def test_another_version_or_format_is_refused_and_writes_nothing(
    root, export, settings_for, first, capsys
):
    """id: ADR-2027-01-01-wxp"""
    (export.folder / "main.jsonl").write_text(f"{first}\n", encoding="utf-8")

    report = run_chat_import(settings_for(root), export.folder)

    assert report.failed == 1 and not root.exists()
    assert "Nothing was written." in capsys.readouterr().out


def test_an_export_with_no_message_says_so(root, imported, capsys):
    """id: ADR-2027-01-01-wxp"""
    assert imported().imported == 0
    assert "holds no readable messages" in capsys.readouterr().out


def test_a_dry_run_says_what_it_would_create_and_writes_nothing(root, imported, capsys):
    """id: ADR-2027-01-01-wxp"""
    imported(said("1", ANNA, 0, "Hello"), dry_run=True)

    assert not list(root.iterdir())
    out = capsys.readouterr().out
    assert "'Anna': 1 new message(s) in 1 burst(s)." in out
    assert "1 unit(s) would be created under signal/, from 1 chat(s)" in out


def test_reparse_is_refused_and_refresh_still_brings_new_messages(
    root, imported, capsys
):
    """id: ADR-2027-01-01-wxp"""
    hello = said("1", ANNA, 0, "Hello")
    assert imported(hello, refresh=True, reparse=True).imported == 0
    assert not root.exists()
    assert imported(hello, refresh=True).imported == 1
    assert "never rewritten" in capsys.readouterr().out


def test_a_burst_that_cannot_be_written_costs_that_burst_only(
    root, export, imported, monkeypatch
):
    """id: ADR-2027-01-01-wxp"""
    write = account_import.import_segment

    def full_disk(storage, conversation, *args, **options):
        if conversation.name == "Anna":
            raise OSError(28, "No space left on device")
        return write(storage, conversation, *args, **options)

    items = [said("1", ANNA, 0, "Hello"), said("2", BOB, 1, "Seeds")]
    with monkeypatch.context() as patch:
        patch.setattr(account_import, "import_segment", full_disk)
        report = imported(*items)

    assert (report.imported, report.failed) == (1, 1)
    assert imported(*items).imported == 1
    assert set(bodies(root)) == {"Anna", "Garden-club"}


def test_a_stop_ends_the_import_and_the_next_one_goes_on(root, imported):
    """id: ADR-2027-01-01-wxp"""

    class StopAfterOne:
        report = staticmethod(UNWATCHED.report)
        note_stop = staticmethod(UNWATCHED.note_stop)

        def stopped(self) -> bool:
            return bool(bodies(root))

    items = [said("1", ANNA, 0, "Hello"), said("2", BOB, 1, "Seeds")]

    assert imported(*items, watch=StopAfterOne()).imported == 1
    assert imported(*items).imported == 1


def test_a_unit_whose_metadata_cannot_be_read_stops_the_import_before_a_write(
    root, imported, capsys
):
    """id: ADR-2027-01-01-wxp"""
    imported(said("1", ANNA, 0, "Hello"))
    (path,) = root.glob("signal/*/*/*/unit_metadata.json")
    path.write_text("{", encoding="utf-8")

    report = imported(said("1", ANNA, 0, "Hello"), said("2", BOB, 1, "Seeds"))

    assert (report.imported, report.failed) == (0, 1)
    assert "Restore or remove that unit" in capsys.readouterr().out


def test_a_whatsapp_chat_with_the_same_name_stays_another_conversation(
    root, imported, tmp_path, settings_for
):
    """id: ADR-2027-01-01-wxp, ADR-0005"""
    imported(said("1", ANNA, 0, "From Signal"))
    folder = tmp_path / "Anna"
    folder.mkdir()
    (folder / "_chat.txt").write_text(
        "[01.01.25, 11:00:00] Anna: From WhatsApp\n", encoding="utf-8"
    )

    assert run_chat_import(settings_for(root), folder).imported == 1
    assert imported(said("1", ANNA, 0, "From Signal")).imported == 0
    refuse_until_nested(settings_for(root))


def test_nest_reads_no_chat_out_of_a_signal_export(export):
    """id: ADR-2027-01-01-wxp"""
    export.media(b"[01.01.25, 11:00:00] Anna: Hello\n", "text/plain", ".txt")
    folder = export.write(said("1", ANNA, 0, "Hello"))

    scan = scan_exports(
        folder, shown_root="DIR", zones=["Europe/Berlin"], filing_zone="Europe/Berlin"
    )

    assert not scan.found
    assert scan.skipped == [(".", "is a Signal export, which settles no chat.")]
