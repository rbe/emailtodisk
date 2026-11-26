"""``corpus nest --platform "NAME=whatsapp"``: the operator settles one conversation.

It applies to the unsettled conversations - at the archive root or under
``chat/`` - called NAME. A name is not an identity: when two conversations
share one, nothing moves until ``NAME#<id>`` picks one. A NAME that matches
nothing unsettled is refused with the reason. It may override the evidence,
and says what it overrode. Every refusal comes before anything moves, mail
included. Synthetic archives only; no socket, no model.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from email_to_disk.archive.nest import format_run, nest_archive
from email_to_disk.archive.nest_platform import PlatformRefused
from email_to_disk.archive.storage import ArchiveStorage, ExportState
from email_to_disk.archive.units import BODY_FILENAME, UNIT_METADATA_FILENAME
from email_to_disk.settings import ImapSettings, PipelineSettings

PRIMARY = ImapSettings(
    server="imap.example.invalid", username="user@example.invalid", folders=("INBOX",)
)
MAIL = "2024-01-15/2024-01-15_0930_Vertrag_12"

ANNA_A1 = "2024-01-05/2024-01-05_0900_Anna-1-2_a1"
ANNA_A2 = "2024-01-07/2024-01-07_0900_Anna-2-2_a2"
ANNA_B = "2024-06-01/2024-06-01_0900_Anna-1-1_b1"
BOB = "2024-02-01/2024-02-01_0900_Bob-1-1_c1"
CARL = "2024-02-02/2024-02-02_0900_Carl-1-1_d1"

FP_A = "aaaa1111" + "0" * 56
FP_B = "bbbb2222" + "0" * 56


def chat_unit(
    archive: Path, relative: str, conversation: str, fingerprint: str, **recorded
) -> Path:
    unit = archive / relative
    unit.mkdir(parents=True, exist_ok=True)
    day = relative[:10]
    metadata = {
        "kind": "chat",
        "conversation": conversation,
        "conversation_fingerprint": fingerprint,
        "date": f"{day}T09:00:00+01:00",
        "ended_at": f"{day}T09:30:00+01:00",
        "source_path": f"/gone/{conversation}",
        "documents": [BODY_FILENAME],
        **recorded,
    }
    (unit / UNIT_METADATA_FILENAME).write_text(json.dumps(metadata), encoding="utf-8")
    (unit / BODY_FILENAME).write_text(
        f"# {conversation}\n\n[{day} 09:00] X: hallo\n", encoding="utf-8"
    )
    return unit


def archive_with_names(tmp_path: Path) -> PipelineSettings:
    """Two conversations called Anna, one Bob, one Carl whose media names and missing
    message ids say WhatsApp; and mail."""
    archive = tmp_path / "archive"
    chat_unit(archive, ANNA_A1, "Anna", FP_A)
    chat_unit(archive, ANNA_A2, "Anna", FP_A)
    chat_unit(archive, ANNA_B, "Anna", FP_B)
    chat_unit(archive, BOB, "Bob", "cccc3333")
    chat_unit(
        archive,
        CARL,
        "Carl",
        "dddd4444",
        documents=[BODY_FILENAME, "IMG-20240202-WA0001.jpg"],
        message_id="",
    )
    mail = archive / MAIL
    mail.mkdir(parents=True)
    (mail / UNIT_METADATA_FILENAME).write_text(
        json.dumps(
            {"kind": "mail", "uid": 12, "subject": "Vertrag", "folder": "INBOX"}
        ),
        encoding="utf-8",
    )
    (mail / "email.eml").write_bytes(b"From: a@example.invalid\n\nbody\n")
    storage = ArchiveStorage(archive)
    storage.save_export_state(
        ExportState(
            server=PRIMARY.server,
            folder="INBOX",
            uidvalidity=9,
            highest_uid_seen=12,
            messages={"12": MAIL},
        )
    )
    storage.close_acquisition_store()
    return PipelineSettings(output_dir=archive, imap=PRIMARY)


def listing(root: Path) -> list[str]:
    return sorted(path.relative_to(root).as_posix() for path in root.rglob("*"))


def platform_of(unit: Path) -> str | None:
    return json.loads((unit / UNIT_METADATA_FILENAME).read_text(encoding="utf-8")).get(
        "platform"
    )


def test_a_platform_settles_the_one_conversation_it_names(tmp_path):
    """id: ADR-0012"""
    settings = archive_with_names(tmp_path)
    archive = settings.output_dir

    dry = format_run(
        nest_archive(settings, dry_run=True, platforms=["Bob=whatsapp"]), dry_run=True
    )
    nest_archive(settings, platforms=["Bob=whatsapp"])

    assert platform_of(archive / "whatsapp" / "Bob" / BOB) == "whatsapp"
    assert (archive / "chat" / "Anna" / ANNA_B).is_dir(), (
        "the others are not touched by it"
    )
    assert (archive / "whatsapp" / "Carl" / CARL).is_dir(), (
        "Carl's own evidence settles Carl"
    )
    assert (
        '  whatsapp/Bob/  1 unit(s)\n    WhatsApp, by --platform "Bob=whatsapp"\n'
        in dry
    )


def test_a_platform_moves_a_conversation_out_of_chat(tmp_path):
    """id: ADR-0012"""
    settings = archive_with_names(tmp_path)
    archive = settings.output_dir
    nest_archive(settings)
    assert (archive / "chat" / "Bob" / BOB).is_dir()

    run = nest_archive(settings, platforms=["Bob=telegram"])

    assert platform_of(archive / "telegram" / "Bob" / BOB) == "telegram"
    assert not (archive / "chat" / "Bob").exists()
    assert run.recorded == [f"telegram/Bob/{BOB}"]


def test_a_name_two_conversations_share_is_refused_before_anything_moves(
    tmp_path, capsys
):
    """id: ADR-0012"""
    settings = archive_with_names(tmp_path)
    before = listing(tmp_path)

    with pytest.raises(PlatformRefused) as refused:
        nest_archive(settings, platforms=["Anna=telegram"])

    assert refused.value.code == 1
    assert listing(tmp_path) == before, "not the mail either"
    message = refused.value.message
    assert "--platform \"Anna=telegram\" names 2 conversations called 'Anna'" in message
    assert (
        "    Anna#aaaa1111  2024-01-05 to 2024-01-07  2 unit(s)  the archive root; no evidence"
        in message
    )
    assert (
        "    Anna#bbbb2222  2024-06-01 to 2024-06-01  1 unit(s)  the archive root; no evidence"
        in message
    )
    assert 'Pick one: --platform "Anna#<id>=telegram".' in message
    assert "Nothing was moved." in message
    assert message in capsys.readouterr().out
    assert str(tmp_path) not in message


def test_a_name_with_an_id_picks_one_of_them(tmp_path):
    """id: ADR-0012"""
    settings = archive_with_names(tmp_path)
    archive = settings.output_dir

    nest_archive(settings, platforms=["Anna#aaaa1111=telegram"])

    assert (archive / "telegram" / "Anna" / ANNA_A1).is_dir()
    assert (archive / "telegram" / "Anna" / ANNA_A2).is_dir()
    assert (archive / "chat" / "Anna" / ANNA_B).is_dir()
    assert platform_of(archive / "chat" / "Anna" / ANNA_B) is None


def test_two_conversations_sharing_a_name_share_a_chat_directory_but_are_listed_apart(
    tmp_path,
):
    """One chat/Anna/ for both, each entry with its own units and id.

    id: ADR-0012
    """
    settings = archive_with_names(tmp_path)

    text = format_run(nest_archive(settings, dry_run=True), dry_run=True)

    first = text.index("  chat/Anna/  Anna#aaaa1111  2 unit(s)")
    second = text.index("  chat/Anna/  Anna#bbbb2222  1 unit(s)")
    assert first < second
    assert text[first:second].count(" -> chat/Anna/") == 2
    assert f"{ANNA_A1} -> chat/Anna/{ANNA_A1}" in text[first:second]
    assert f"{ANNA_B} -> chat/Anna/{ANNA_B}" not in text[first:second]
    assert f"{ANNA_B} -> chat/Anna/{ANNA_B}" in text[second:]


def test_an_id_that_names_none_of_them_is_refused_with_the_ones_there_are(tmp_path):
    """id: ADR-0012"""
    settings = archive_with_names(tmp_path)

    with pytest.raises(PlatformRefused) as refused:
        nest_archive(settings, platforms=["Anna#ffff=telegram"])

    assert (
        "no conversation called 'Anna' has an id starting ffff" in refused.value.message
    )
    assert "Anna#aaaa1111" in refused.value.message


def test_an_unknown_name_and_a_settled_name_are_refused_with_their_reasons(tmp_path):
    """id: ADR-0012"""
    settings = archive_with_names(tmp_path)
    nest_archive(settings, platforms=["Bob=whatsapp"])
    before = listing(tmp_path)

    with pytest.raises(PlatformRefused) as refused:
        nest_archive(settings, platforms=["Zed=whatsapp", "Bob=telegram"])

    message = refused.value.message
    assert (
        "--platform \"Zed=whatsapp\": no chat at the archive root or under chat/ records conversation 'Zed'."
        in message
    )
    assert (
        "--platform \"Bob=telegram\": 'Bob' is settled already (whatsapp/Bob/)"
        in message
    )
    assert listing(tmp_path) == before


def test_a_platform_overrides_the_evidence_and_says_what_it_overrode(tmp_path):
    """id: ADR-0012"""
    settings = archive_with_names(tmp_path)
    archive = settings.output_dir
    unit = archive / CARL
    metadata = json.loads((unit / UNIT_METADATA_FILENAME).read_text(encoding="utf-8"))
    metadata["platform"] = "whatsapp"
    (unit / UNIT_METADATA_FILENAME).write_text(json.dumps(metadata), encoding="utf-8")

    dry = nest_archive(settings, dry_run=True, platforms=["Carl=telegram"])
    text = format_run(dry, dry_run=True)
    nest_archive(settings, platforms=["Carl=telegram"])

    assert (
        '  Carl#dddd4444: --platform "Carl=telegram" overrode WhatsApp by its units '
        "carrying no message ids, the platform it records and its media names." in text
    )
    assert 'Telegram, by --platform "Carl=telegram", overriding WhatsApp by' in text
    assert platform_of(archive / "telegram" / "Carl" / CARL) == "telegram"


@pytest.mark.parametrize(
    ("values", "said"),
    [
        (["Bob"], '--platform "Bob": write it "NAME=whatsapp" or "NAME=telegram".'),
        (
            ["Bob=signal"],
            "--platform \"Bob=signal\": 'signal' is neither whatsapp nor telegram.",
        ),
        (["=whatsapp"], '--platform "=whatsapp": write it'),
        (
            ["Bob=whatsapp", "Bob=telegram"],
            '--platform "Bob=whatsapp" and "Bob=telegram" name one conversation, \'Bob\', as two platforms.',
        ),
    ],
    ids=["no-platform", "unknown-platform", "no-name", "two-platforms"],
)
def test_a_value_nest_cannot_act_on_is_refused(tmp_path, values, said):
    """id: ADR-0012"""
    settings = archive_with_names(tmp_path)
    before = listing(tmp_path)

    with pytest.raises(PlatformRefused) as refused:
        nest_archive(settings, dry_run=True, platforms=values)

    assert said in refused.value.message
    assert listing(tmp_path) == before
