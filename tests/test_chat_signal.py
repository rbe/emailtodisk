"""`import-chat` with the folder that Signal writes: every chat, and only new messages the next time."""

from __future__ import annotations

import json
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from email_to_disk.acquire.chat import importer, signal_app
from email_to_disk.acquire.chat.importer import (
    run_chat_import,
    run_fingerprint_backfill,
)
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

from tests.import_job import finished_import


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
    assert [len(unit["message_ids"]) for unit in metadata(root)] == [2, 1]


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
        ("Bob (( (reply to Anna)", "Bob reply to Anna)"),
        ("Bob (forwarded  from Anna)", "Bob forwarded from Anna)"),
        ("Bob (forwarded: from Anna)", "Bob forwarded from Anna)"),
        ("Bob (reply\u00a0to Anna)", "Bob reply to Anna)"),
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
        (
            {"updateMessage": {"individualCall": {"state": "ACCEPTED"}}},
            "<voice call>",
        ),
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
        "2 line(s) of main.jsonl could not be read and are left out. Their numbers: 12, 13."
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
    root, imported, monkeypatch, capsys
):
    """id: ADR-2027-01-01-wxp"""
    write = importer.atomic_write_text
    writes = []

    def full_disk_once(path, text):
        writes.append(path)
        if len(writes) == 1:
            raise OSError(28, "No space left on device")
        return write(path, text)

    items = [said("1", ANNA, 0, "Hello"), said("2", BOB, 1, "Seeds")]
    with monkeypatch.context() as patch:
        patch.setattr(importer, "atomic_write_text", full_disk_once)
        report = imported(*items)

    assert (report.imported, report.failed) == (1, 1)
    assert (
        "Could not import burst 1 of 'Anna': No space left" in capsys.readouterr().out
    )
    assert set(bodies(root)) == {"Garden-club"}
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
    """id: ADR-2027-01-01-wxp"""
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


def test_a_call_is_from_the_one_who_called_whoever_the_export_names(root, imported):
    """The desktop app names the owner as the author of every call.

    id: ADR-2027-01-01-wxp
    """

    def call(minute, direction):
        details = {"direction": direction, "state": "ACCEPTED"}
        return item("1", OWNER, minute, updateMessage={"individualCall": details})

    imported(call(0, "INCOMING"), call(1, "OUTGOING"))

    assert bodies(root)["Anna"].split("\n") == [
        "[2025-01-01 11:00] Anna: <voice call>",
        "[2025-01-01 11:01] Example Owner: <voice call>",
    ]


def test_a_mention_says_who_is_meant(root, imported):
    """id: ADR-2027-01-01-wxp"""
    anna = PEOPLE[2]["recipient"]["contact"]["aci"]
    text = {
        "body": "\U0001f33b \ufffc bring seeds, \ufffc too",
        "bodyRanges": [
            {"start": 3, "length": 1, "mentionAci": anna},
            {"length": 2, "style": "BOLD"},
            {"start": 18, "length": 1, "mentionAci": "AAAA"},
        ],
    }
    imported(item("2", BOB, 0, standardMessage={"text": text}))

    assert bodies(root)["Garden-club"] == (
        "[2025-01-01 11:00] Bob: \U0001f33b @Anna bring seeds, @Unknown contact too"
    )


def test_nobody_takes_the_name_of_the_owner(root, imported):
    """id: ADR-2027-01-01-wxp"""
    people = [*PEOPLE[:3], contact(BOB, profileGivenName="Example Owner"), *PEOPLE[4:]]
    pay, never = said("2", BOB, 0, "I will pay"), said("2", OWNER, 1, "I will not")
    imported(pay, people=people)
    imported(pay, never, people=people)

    lines = bodies(root)["Garden-club"].split("\n")
    assert lines[0] == "[2025-01-01 11:00] Example Owner (2): I will pay"
    assert lines[-1] == "[2025-01-01 11:01] Example Owner: I will not"


def test_two_people_with_one_name_keep_their_names_in_a_later_import(root, imported):
    """id: ADR-2027-01-01-wxp"""
    people = [*PEOPLE[:3], contact(BOB, profileGivenName="Anna"), *PEOPLE[4:]]
    first = said("2", BOB, 0, "I am B")
    imported(first, people=people)
    imported(
        first, said("2", ANNA, 1, "I am A"), said("2", BOB, 2, "B again"), people=people
    )

    assert bodies(root)["Garden-club"].split("\n")[-2:] == [
        "[2025-01-01 11:01] Anna (2): I am A",
        "[2025-01-01 11:02] Anna: B again",
    ]


def test_two_messages_of_one_millisecond_are_told_apart_by_their_author(root, imported):
    """id: ADR-2027-01-01-wxp"""
    bob = said("2", BOB, 0, "From Bob")
    anna = said("2", ANNA, 0, "From Anna")
    imported(anna)
    quote = {"targetSentTimestamp": sent(0), "authorId": BOB}

    imported(bob, anna, said("2", ANNA, 1, "Yes, Bob", quote=quote))

    text = bodies(root)["Garden-club"]
    assert text.count("Bob: From Bob") == 1
    assert "Anna (reply to 2025-01-01 11:00 Bob): Yes, Bob" in text
    assert imported(anna, bob).imported == 0


def test_a_chat_is_found_after_its_account_id_appeared_and_its_number_changed(
    root, imported
):
    """id: ADR-2027-01-01-wxp"""

    def people(**details):
        return [
            *PEOPLE[:2],
            {"recipient": {"id": ANNA, "contact": details}},
            *PEOPLE[3:],
        ]

    aci = PEOPLE[2]["recipient"]["contact"]["aci"]
    one, two, three = (said("1", ANNA, n, f"Words {n}") for n in range(3))
    imported(one, people=people(e164="4915550100"))
    imported(one, two, people=people(aci=aci, e164="4915550100"))
    imported(one, two, three, people=people(aci=aci, e164="4915550199"))

    assert [u["conversation"] for u in metadata(root)] == ["+4915550100"] * 3
    assert sum(len(u["message_ids"]) for u in metadata(root)) == 3
    assert len({u["conversation_fingerprint"] for u in metadata(root)}) == 1


def test_a_chat_that_signal_names_by_nothing_is_found_by_its_messages(root, imported):
    """id: ADR-2027-01-01-wxp"""
    people = [*PEOPLE[:2], {"recipient": {"id": ANNA, "contact": {}}}, *PEOPLE[3:]]
    lines = [said("1", ANNA, minute, f"Words {minute}") for minute in range(3)]
    imported(*lines[:2], people=people)

    assert imported(*lines[1:], people=people).imported == 1
    assert {u["conversation"] for u in metadata(root)} == {"Unknown contact"}


def test_names_that_give_one_folder_are_two_chats(root, imported):
    """id: ADR-2027-01-01-wxp"""
    people = [
        *PEOPLE[:2],
        contact(ANNA, profileGivenName="Anna B"),
        contact(BOB, profileGivenName="Anna-B"),
        PEOPLE[5],
        {"chat": {"id": "9", "recipientId": BOB}},
    ]
    imported(said("1", ANNA, 0, "One"), said("9", BOB, 1, "Two"), people=people)

    assert set(bodies(root)) == {"Anna-B", "Anna-B-2"}


@pytest.mark.parametrize("missing", range(6))
def test_a_contact_has_the_first_name_that_signal_states(root, imported, missing):
    """id: ADR-2027-01-01-wxp"""
    names = [
        ({"nickname": {"given": "Nick"}}, "Nick"),
        ({"systemGivenName": "Book"}, "Book"),
        ({"profileGivenName": "Profile"}, "Profile"),
        ({"sharedName": {"given": "Shared"}}, "Shared"),
        ({"username": "user.01"}, "user.01"),
        ({"e164": "4915550100"}, "+4915550100"),
    ]
    known = {key: value for part, _ in names[missing:] for key, value in part.items()}
    people = [*PEOPLE[:2], contact(ANNA, **known), *PEOPLE[3:]]
    imported(said("1", ANNA, 0, "Hello"), people=people)

    assert metadata(root)[0]["conversation"] == names[missing][1]


def test_what_is_no_chat_is_counted_and_not_imported(root, imported, capsys):
    """id: ADR-2027-01-01-wxp"""
    others = [{"releaseNotes": {}}, {"distributionList": {}}, {"callLink": {}}]
    people = [*PEOPLE]
    for number, other in enumerate(others, 50):
        people.append({"recipient": {"id": str(number), **other}})
        people.append({"chat": {"id": str(number), "recipientId": str(number)}})
    items = [said(str(n), str(n), 0, "News") for n in (50, 51, 52)]

    assert imported(*items, people=people).imported == 0
    assert "3 notice(s) of the app" in capsys.readouterr().out


def test_an_edited_message_has_its_last_text_and_its_first_time(root, imported):
    """id: ADR-2027-01-01-wxp"""
    edited = said("1", ANNA, 5, "Last words")
    edited["chatItem"]["revisions"] = [said("1", ANNA, 1, "First words")["chatItem"]]
    imported(edited)

    assert bodies(root)["Anna"] == "[2025-01-01 11:01] Anna: Last words"


def test_a_file_that_a_later_export_holds_is_not_added(root, export, imported):
    """id: ADR-2027-01-01-wxp"""
    photo = item(
        "1", ANNA, 0, standardMessage={"attachments": [attachment(b"p", "image/jpeg")]}
    )
    imported(photo)
    before = bodies(root)
    export.media(b"p", "image/jpeg", ".jpg")

    assert imported(photo).imported == 0
    assert bodies(root) == before


def test_a_linked_media_folder_is_not_read(root, export, imported, tmp_path):
    """id: ADR-2027-01-01-wxp"""
    whole = export.media(b"Text outside", "text/x-signal-plain", ".txt")["pointer"]
    (export.folder / "files").rename(tmp_path / "outside")
    (export.folder / "files").symlink_to(tmp_path / "outside")
    imported(said("1", ANNA, 0, "Text", longText=whole))

    assert "outside" not in bodies(root)["Anna"]


def test_a_message_whose_long_text_cannot_be_read_waits_for_the_next_import(
    root, export, imported, monkeypatch, capsys
):
    """id: ADR-2027-01-01-wxp"""
    whole = export.media(b"The whole text", "text/x-signal-plain", ".txt")["pointer"]
    items = [said("1", ANNA, 0, "Hello"), said("1", ANNA, 1, "The", longText=whole)]

    def refusing(path, *args, **options):
        if str(path).endswith(".txt"):
            raise PermissionError(13, "Permission denied")
        return open(path, *args, **options)

    with monkeypatch.context() as patch:
        patch.setattr(signal_app, "open", refusing, raising=False)
        imported(*items)
    out = capsys.readouterr().out
    assert "of the export: Permission denied" in out
    assert "Their numbers: 11." in out

    imported(*items)
    assert bodies(root)["Anna"].endswith("Anna: The whole text")


def test_half_of_a_surrogate_pair_ends_no_import(root, imported):
    """id: ADR-2027-01-01-wxp"""
    imported(said("1", ANNA, 0, "Hello"), said("2", BOB, 1, "Seeds"))
    folder = root.parent / "signal-export"
    lines = (folder / "main.jsonl").read_text(encoding="utf-8")
    broken = lines.replace("Hello", "Hel\\ud800lo")
    export = signal_app.read_export(_written(folder, broken), ZoneInfo("UTC"))

    assert export.conversations[0].messages[0].text == "Hel?lo"


def _written(folder: Path, lines: str) -> Path:
    main = folder / "main.jsonl"
    main.write_text(lines, encoding="utf-8")
    return main


def test_the_page_import_says_why_an_export_was_refused(
    root, settings_for, import_folder
):
    """id: ADR-2027-01-01-wxp"""
    root.mkdir()
    folder = SignalFolder(import_folder / "signal-export").write(version="2")

    job = finished_import(
        root, {"kind": "chat", "source": str(folder)}, settings_for(root)
    )

    assert job["state"] == "failed"
    assert "main.jsonl has version 2 of Signal's format" in job["error"]


def test_the_fingerprint_backfill_leaves_signal_out(
    root, imported, settings_for, tmp_path, capsys
):
    """id: ADR-2027-01-01-wxp"""
    folder = tmp_path / "Anna"
    folder.mkdir()
    (folder / "_chat.txt").write_text(
        "[01.01.25, 11:00:00] Anna: From WhatsApp\n", encoding="utf-8"
    )
    run_chat_import(settings_for(root), folder)
    (unit,) = root.glob("whatsapp/*/*/*/unit_metadata.json")
    stored = json.loads(unit.read_text(encoding="utf-8"))
    fingerprint = stored.pop("conversation_fingerprint")
    unit.write_text(json.dumps(stored), encoding="utf-8")
    imported(said("1", ANNA, 0, "From Signal"))
    capsys.readouterr()

    run_fingerprint_backfill(settings_for(root))

    assert "SKIP" not in capsys.readouterr().out
    stored = json.loads(unit.read_text(encoding="utf-8"))
    assert stored["conversation_fingerprint"] == fingerprint


def _people(first: dict, second: dict | None = None) -> list[dict]:
    """The two contacts with exactly these keys and names."""
    return [
        *PEOPLE[:2],
        {"recipient": {"id": ANNA, "contact": first}},
        {"recipient": {"id": BOB, "contact": second or {}}},
        *PEOPLE[4:],
        {"chat": {"id": "9", "recipientId": BOB}},
    ]


ACCOUNT = {n: PEOPLE[int(n)]["recipient"]["contact"]["aci"] for n in (ANNA, BOB)}


def test_a_number_that_another_person_got_mixes_no_two_people(root, imported):
    """id: ADR-2027-01-01-wxp"""
    anna = {"aci": ACCOUNT[ANNA], "profileGivenName": "Anna"}
    bob = {"aci": ACCOUNT[BOB], "profileGivenName": "Bob"}
    first = [said("1", ANNA, 0, "I am Anna"), said("2", ANNA, 1, "Anna in the group")]
    imported(*first, people=_people(anna | {"e164": "4915550100"}))

    second = [said("9", BOB, 2, "I am Bob"), said("2", BOB, 3, "Bob in the group")]
    imported(
        *first,
        *second,
        people=_people(anna | {"e164": "4915550199"}, bob | {"e164": "4915550100"}),
    )

    found = bodies(root)
    assert set(found) == {"Anna", "Bob", "Garden-club"}
    assert found["Bob"] == "[2025-01-01 11:02] Bob: I am Bob"
    assert found["Garden-club"].endswith("Bob: Bob in the group")


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ({"e164": "4915550100"}, {"aci": ACCOUNT[ANNA], "e164": "4915550199"}),
        ({"aci": ACCOUNT[ANNA], "profileGivenName": "Anna"}, {}),
        ({}, {"aci": ACCOUNT[ANNA], "profileGivenName": "Anna"}),
    ],
    ids=["another number", "a deleted contact", "a key appears"],
)
def test_a_chat_whose_keys_all_changed_is_found_by_its_messages(
    root, imported, before, after
):
    """id: ADR-2027-01-01-wxp"""
    lines = [said("1", ANNA, minute, f"Words {minute}") for minute in range(4)]
    imported(*lines[:3], people=_people(before))

    assert imported(*lines[1:], people=_people(after)).imported == 1

    assert len({unit["conversation"] for unit in metadata(root)}) == 1
    assert sum(len(unit["message_ids"]) for unit in metadata(root)) == 4
    assert len({name for unit in metadata(root) for name in unit["participants"]}) == 1


def test_a_reply_keeps_its_edge_to_a_message_that_disappeared(root, imported):
    """id: ADR-2027-01-01-wxp"""
    imported(said("2", BOB, 0, "Gone tomorrow"))
    quote = {"targetSentTimestamp": sent(0), "authorId": BOB}

    imported(said("2", ANNA, 1, "I saw it", quote=quote))

    first, second = metadata(root)
    assert second["in_reply_to"] == [first["message_id"]]


def test_a_mention_has_the_name_that_the_person_has_in_the_chat(root, imported):
    """Also the owner, whose account id no frame states: no contact has it.

    id: ADR-2027-01-01-wxp
    """
    owner = "AAAAAAAAAAAAAAAAAAAAAA=="
    group = json.loads(json.dumps(PEOPLE[4]))
    group["recipient"]["group"]["snapshot"]["members"] = [
        {"userId": account} for account in (*ACCOUNT.values(), owner)
    ]
    people = [*PEOPLE[:3], contact(BOB, profileGivenName="Anna"), group, *PEOPLE[5:]]

    def asks(minute, author, account):
        text = {"body": "\ufffc?", "bodyRanges": [{"length": 1, "mentionAci": account}]}
        return item("2", author, minute, standardMessage={"text": text})

    imported(
        said("2", BOB, 0, "I am B"),
        asks(1, ANNA, ACCOUNT[BOB]),
        asks(2, BOB, owner),
        people=people,
    )

    assert bodies(root)["Garden-club"].split("\n")[1:] == [
        "[2025-01-01 11:01] Anna: @Anna (2)?",
        "[2025-01-01 11:02] Anna (2): @Example Owner?",
    ]


def test_a_mention_in_the_missing_rest_of_a_text_changes_nothing(root, imported):
    """id: ADR-2027-01-01-wxp"""
    gone = attachment(b"gone", "text/x-signal-plain")["pointer"]
    text = {
        "body": "Cut",
        "bodyRanges": [{"start": 9, "length": 1, "mentionAci": ACCOUNT[BOB]}],
    }
    imported(item("2", ANNA, 0, standardMessage={"text": text, "longText": gone}))

    assert bodies(root)["Garden-club"] == (
        "[2025-01-01 11:00] Anna: Cut\n"
        "<the rest of the text is not included in the export>"
    )
