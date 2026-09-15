"""``corpus nest-mail``: ACQ-1's operator move, without taking chat with it."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from email_to_disk.archive.acquisition import ACQUISITION_FILENAME
from email_to_disk.archive.nest_mail import (
    classify_unit,
    nest_mail_archive,
    plan_nest,
    primary_stream_root,
)
from email_to_disk.archive.storage import ArchiveStorage, ExportState
from email_to_disk.archive.units import UNIT_METADATA_FILENAME
from email_to_disk.cli import COMMANDS_BY_NAME, _NO_MAILBOX_COMMANDS, build_parser
from email_to_disk.settings import ImapSettings, PipelineSettings

PRIMARY = ImapSettings(
    server="imap.example.invalid",
    username="user@example.invalid",
    folders=("INBOX",),
)
SECOND = ImapSettings(
    server="imap.example.invalid",
    username="home@example.invalid",
)
PRIMARY_SLUG = "user-example.invalid"
FOLDER_SLUG = "INBOX"
STREAM = f"{PRIMARY_SLUG}/{FOLDER_SLUG}"
MAIL_REL = "2024-01-15/2024-01-15_0930_Vertrag_12"
CHAT_REL = "2024-01-15/2024-01-15_1200_Chat_1"
DOC_REL = "2024-01-15/2024-01-15_1400_Scan_1"


def nested_settings(root: Path) -> PipelineSettings:
    return PipelineSettings(output_dir=root, imap=PRIMARY, accounts=(SECOND,))


def write_mail(root: Path, relative: str = MAIL_REL, *, uid: int = 12, kind: str | None = "mail") -> Path:
    unit = root / relative
    unit.mkdir(parents=True, exist_ok=True)
    metadata: dict = {"uid": uid, "subject": "Vertrag", "date": "2024-01-15T09:30:00", "folder": "INBOX"}
    if kind is not None:
        metadata["kind"] = kind
    (unit / UNIT_METADATA_FILENAME).write_text(json.dumps(metadata), encoding="utf-8")
    (unit / "email.eml").write_bytes(b"From: a@example.invalid\n\nbody\n")
    return unit


def write_kind(root: Path, relative: str, kind: str) -> Path:
    unit = root / relative
    unit.mkdir(parents=True, exist_ok=True)
    (unit / UNIT_METADATA_FILENAME).write_text(
        json.dumps({"kind": kind, "subject": kind}), encoding="utf-8"
    )
    return unit


def write_store(root: Path, relative: str = MAIL_REL, *, highest: int = 12) -> None:
    storage = ArchiveStorage(root)
    storage.save_export_state(
        ExportState(
            server=PRIMARY.server,
            folder="INBOX",
            uidvalidity=9000,
            highest_uid_seen=highest,
            messages={str(highest): relative},
            failed_uids=[3],
        )
    )
    storage.close_acquisition_store()


def test_mixed_archive_moves_only_mail(tmp_path):
    write_mail(tmp_path)
    write_kind(tmp_path, CHAT_REL, "chat")
    write_kind(tmp_path, DOC_REL, "document")
    write_store(tmp_path)
    (tmp_path / "chat_state.json").write_text("{}", encoding="utf-8")
    (tmp_path / "export_state.json").write_text("{}", encoding="utf-8")

    settings = nested_settings(tmp_path)
    dest = primary_stream_root(settings)
    stats = nest_mail_archive(settings)

    assert (dest / MAIL_REL / "email.eml").is_file()
    assert not (tmp_path / MAIL_REL).exists()
    assert (tmp_path / CHAT_REL / UNIT_METADATA_FILENAME).is_file()
    assert (tmp_path / DOC_REL / UNIT_METADATA_FILENAME).is_file()
    assert (tmp_path / "2024-01-15").is_dir(), "chat still occupies the date folder"
    assert not (tmp_path / ACQUISITION_FILENAME).exists()
    assert (dest / "export_state.json").is_file()
    assert (tmp_path / "chat_state.json").is_file()
    assert not (dest / "chat_state.json").exists()

    loaded = ArchiveStorage(dest).load_export_state()
    assert loaded.highest_uid_seen == 12
    assert loaded.failed_uids == [3]
    assert loaded.messages["12"] == MAIL_REL
    assert stats.indexed is True
    assert stats.rendered is True


def test_sqlite_sidecars_move_with_the_store(tmp_path):
    write_mail(tmp_path)
    write_store(tmp_path)
    wal = tmp_path / f"{ACQUISITION_FILENAME}-wal"
    shm = tmp_path / f"{ACQUISITION_FILENAME}-shm"
    wal.write_bytes(b"wal")
    shm.write_bytes(b"shm")

    settings = nested_settings(tmp_path)
    dest = primary_stream_root(settings)
    nest_mail_archive(settings)

    assert (dest / wal.name).is_file()
    assert (dest / shm.name).is_file()
    assert not wal.exists()
    assert not shm.exists()


def test_dry_run_writes_nothing(tmp_path):
    write_mail(tmp_path)
    write_kind(tmp_path, CHAT_REL, "chat")
    write_store(tmp_path)

    settings = nested_settings(tmp_path)
    dest = primary_stream_root(settings)
    stats = nest_mail_archive(settings, dry_run=True)

    assert [m.old for m in stats.plan.moves] == [MAIL_REL]
    assert (CHAT_REL, "chat") in stats.plan.left_in_place
    assert ACQUISITION_FILENAME in stats.plan.state_files
    assert (tmp_path / MAIL_REL / "email.eml").is_file()
    assert not dest.exists()
    assert (tmp_path / ACQUISITION_FILENAME).is_file()


def test_single_stream_config_is_a_noop(tmp_path):
    write_mail(tmp_path)
    settings = PipelineSettings(output_dir=tmp_path, imap=PRIMARY)
    stats = nest_mail_archive(settings)
    assert stats.plan.already_at_root
    assert (tmp_path / MAIL_REL / "email.eml").is_file()
    assert stats.moved == []


def test_two_acquisition_stores_refuse_before_any_move(tmp_path):
    write_mail(tmp_path)
    write_store(tmp_path)
    settings = nested_settings(tmp_path)
    dest = primary_stream_root(settings)
    dest.mkdir(parents=True)
    write_store(dest, highest=99)

    with pytest.raises(SystemExit) as refused:
        nest_mail_archive(settings)
    assert refused.value.code == 1
    assert (tmp_path / MAIL_REL / "email.eml").is_file()
    assert (tmp_path / ACQUISITION_FILENAME).is_file()
    assert ArchiveStorage(dest).load_export_state().highest_uid_seen == 99


def test_relation_keys_gain_the_account_slug(tmp_path):
    from email_to_disk.index.adjudicate import read_verdicts

    write_mail(tmp_path)
    write_store(tmp_path)
    (tmp_path / "relations.json").write_text(
        json.dumps(
            {
                "file_version": 1,
                "relations": [
                    {
                        "from": f"{MAIL_REL}#0",
                        "to": f"{MAIL_REL}#1",
                        "answers": True,
                        "reason": "the payment follows the request",
                        "model": "gemma4:12b",
                        "decided_at": "2026-01-01T00:00:00",
                        "from_kind": "request",
                        "from_quote": "please pay",
                        "to_kind": "payment",
                        "to_quote": "sent",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    settings = nested_settings(tmp_path)
    stats = nest_mail_archive(settings)
    assert stats.relations_rewritten == 1
    (key,) = list(read_verdicts(tmp_path))
    assert key == (f"{STREAM}/{MAIL_REL}#0", f"{STREAM}/{MAIL_REL}#1")


def test_pre_kind_mail_with_a_uid_still_moves(tmp_path):
    write_mail(tmp_path, kind=None)
    settings = nested_settings(tmp_path)
    nest_mail_archive(settings)
    dest = primary_stream_root(settings)
    assert (dest / MAIL_REL / "email.eml").is_file()
    assert not (tmp_path / MAIL_REL).exists()


def test_a_folder_with_no_metadata_and_no_eml_is_left(tmp_path):
    mystery = tmp_path / "2024-01-15" / "2024-01-15_0930_Unknown_0"
    mystery.mkdir(parents=True)
    (mystery / "notes.txt").write_text("plain", encoding="utf-8")
    write_mail(tmp_path, "2024-01-15/2024-01-15_1000_Vertrag_12")

    settings = nested_settings(tmp_path)
    stats = nest_mail_archive(settings)
    assert mystery.is_dir()
    assert any(reason == "not mail" for _path, reason in stats.plan.left_in_place)


def test_recorded_chat_is_not_mail_even_with_an_eml(tmp_path):
    unit = write_kind(tmp_path, CHAT_REL, "chat")
    (unit / "email.eml").write_bytes(b"From: x\n\nnope\n")
    assert classify_unit(unit) == "chat"
    settings = nested_settings(tmp_path)
    nest_mail_archive(settings)
    assert (tmp_path / CHAT_REL / "email.eml").is_file()
    dest = primary_stream_root(settings)
    assert not (dest / CHAT_REL).exists()


def test_collision_leaves_the_source(tmp_path):
    write_mail(tmp_path)
    settings = nested_settings(tmp_path)
    dest = primary_stream_root(settings)
    occupied = dest / MAIL_REL
    occupied.mkdir(parents=True)
    (occupied / "already-here.txt").write_text("do not touch", encoding="utf-8")

    stats = nest_mail_archive(settings)
    assert stats.collisions
    assert (tmp_path / MAIL_REL / "email.eml").is_file()
    assert (occupied / "already-here.txt").read_text(encoding="utf-8") == "do not touch"
    assert not (occupied / "email.eml").exists()


def test_plan_names_the_same_destination_the_refusal_uses(tmp_path):
    write_mail(tmp_path)
    settings = nested_settings(tmp_path)
    plan = plan_nest(settings)
    dest = primary_stream_root(settings)
    assert dest == tmp_path / PRIMARY_SLUG / FOLDER_SLUG
    assert plan.destination == dest


def test_mail_under_the_account_slug_gains_the_folder(tmp_path):
    """Wave 52 nested to ``<account>/<period>/``. A second account with several
    folders already used ``<account>/<folder>/<period>/``; hop the rest."""
    account = tmp_path / PRIMARY_SLUG
    write_mail(account)
    write_store(account)
    write_kind(tmp_path, CHAT_REL, "chat")

    settings = nested_settings(tmp_path)
    dest = primary_stream_root(settings)
    stats = nest_mail_archive(settings)

    assert dest == account / FOLDER_SLUG
    assert (dest / MAIL_REL / "email.eml").is_file()
    assert not (account / MAIL_REL).exists()
    assert (tmp_path / CHAT_REL / UNIT_METADATA_FILENAME).is_file()
    assert (dest / ACQUISITION_FILENAME).is_file()
    assert not (account / ACQUISITION_FILENAME).exists()
    assert stats.indexed is True


def test_already_under_account_and_folder_is_a_noop(tmp_path):
    settings = nested_settings(tmp_path)
    dest = primary_stream_root(settings)
    write_mail(dest)
    write_store(dest)
    stats = nest_mail_archive(settings)
    assert stats.plan.nothing_to_do
    assert (dest / MAIL_REL / "email.eml").is_file()
    assert (dest / ACQUISITION_FILENAME).is_file()


def test_nest_mail_is_registered_with_dry_run():
    assert "nest-mail" in COMMANDS_BY_NAME
    assert "nest-mail" not in _NO_MAILBOX_COMMANDS
    parser = build_parser()
    args = parser.parse_args(["nest-mail", "--dry-run", "--archive-dir", "somewhere"])
    assert args.dry_run is True
    assert args.dir == "somewhere"
    assert parser.parse_args(["nest-mail"]).dry_run is False
