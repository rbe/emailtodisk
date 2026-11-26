"""``corpus nest-mail``: ACQ-1's operator move, without taking chat with it."""

from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path

import pytest

from email_to_disk.acquire.imap import (
    RelocationRefused,
    refuse_relocating_existing_mail,
)
from email_to_disk.archive.acquisition import ACQUISITION_FILENAME
from email_to_disk.archive.nest_mail import (
    classify_unit,
    format_stats,
    nest_mail_archive,
    plan_nest,
    primary_stream_root,
    recorded_stream,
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


def write_mail(
    root: Path, relative: str = MAIL_REL, *, uid: int = 12, kind: str | None = "mail"
) -> Path:
    unit = root / relative
    unit.mkdir(parents=True, exist_ok=True)
    metadata: dict = {
        "uid": uid,
        "subject": "Vertrag",
        "date": "2024-01-15T09:30:00",
        "folder": "INBOX",
    }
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


def write_store(
    root: Path,
    relative: str = MAIL_REL,
    *,
    highest: int = 12,
    server: str = PRIMARY.server,
    folder: str = "INBOX",
) -> None:
    storage = ArchiveStorage(root)
    storage.save_export_state(
        ExportState(
            server=server,
            folder=folder,
            uidvalidity=9000,
            highest_uid_seen=highest,
            messages={str(highest): relative},
            failed_uids=[3],
        )
    )
    storage.close_acquisition_store()


def test_mixed_archive_moves_only_mail(tmp_path):
    """id: ADR-0012"""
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
    """id: ADR-0012"""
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
    """id: ADR-0012"""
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
    """Once nested, a single stream is where it stays: one account and one
    folder now has the <account>/<folder>/ tree every stream has.

    id: ADR-0012
    """
    settings = PipelineSettings(output_dir=tmp_path, imap=PRIMARY)
    dest = primary_stream_root(settings)
    write_mail(dest)
    write_store(dest)
    stats = nest_mail_archive(settings)
    assert stats.plan.already_at_root
    assert (dest / MAIL_REL / "email.eml").is_file()
    assert stats.moved == []


def test_a_single_stream_archive_at_the_root_nests_too(tmp_path):
    """The old rule wrote one account exporting one folder into output_dir
    itself. The same configuration now puts it under <account>/<folder>/, so
    the root hop applies with no second stream in sight.

    id: ADR-0012
    """
    write_mail(tmp_path)
    write_store(tmp_path)
    write_kind(tmp_path, CHAT_REL, "chat")
    settings = PipelineSettings(output_dir=tmp_path, imap=PRIMARY)

    stats = nest_mail_archive(settings)

    dest = tmp_path / PRIMARY_SLUG / FOLDER_SLUG
    assert [m.new for m in stats.moved] == [f"{STREAM}/{MAIL_REL}"]
    assert (dest / MAIL_REL / "email.eml").is_file()
    assert ArchiveStorage(dest).load_export_state().highest_uid_seen == 12
    assert not (tmp_path / ACQUISITION_FILENAME).exists()
    assert (tmp_path / CHAT_REL / UNIT_METADATA_FILENAME).is_file()


def test_two_acquisition_stores_refuse_before_any_move(tmp_path):
    """id: ADR-0012"""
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
    """id: ADR-0012"""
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
    """id: ADR-0012"""
    write_mail(tmp_path, kind=None)
    settings = nested_settings(tmp_path)
    nest_mail_archive(settings)
    dest = primary_stream_root(settings)
    assert (dest / MAIL_REL / "email.eml").is_file()
    assert not (tmp_path / MAIL_REL).exists()


def test_a_folder_with_no_metadata_and_no_eml_is_left(tmp_path):
    """id: ADR-0012"""
    mystery = tmp_path / "2024-01-15" / "2024-01-15_0930_Unknown_0"
    mystery.mkdir(parents=True)
    (mystery / "notes.txt").write_text("plain", encoding="utf-8")
    write_mail(tmp_path, "2024-01-15/2024-01-15_1000_Vertrag_12")

    settings = nested_settings(tmp_path)
    stats = nest_mail_archive(settings)
    assert mystery.is_dir()
    assert any(reason == "not mail" for _path, reason in stats.plan.left_in_place)


def test_recorded_chat_is_not_mail_even_with_an_eml(tmp_path):
    """id: ADR-0012"""
    unit = write_kind(tmp_path, CHAT_REL, "chat")
    (unit / "email.eml").write_bytes(b"From: x\n\nnope\n")
    assert classify_unit(unit) == "chat"
    settings = nested_settings(tmp_path)
    nest_mail_archive(settings)
    assert (tmp_path / CHAT_REL / "email.eml").is_file()
    dest = primary_stream_root(settings)
    assert not (dest / CHAT_REL).exists()


def test_collision_leaves_the_source(tmp_path):
    """id: ADR-0012"""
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
    """id: ADR-0012"""
    write_mail(tmp_path)
    settings = nested_settings(tmp_path)
    plan = plan_nest(settings)
    dest = primary_stream_root(settings)
    assert dest == tmp_path / PRIMARY_SLUG / FOLDER_SLUG
    assert plan.destination == dest


def test_mail_under_the_account_slug_gains_the_folder(tmp_path):
    """Wave 52 nested to ``<account>/<period>/``. A second account with several
    folders already used ``<account>/<folder>/<period>/``; hop the rest.

    id: ADR-0012
    """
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
    """id: ADR-0012"""
    settings = nested_settings(tmp_path)
    dest = primary_stream_root(settings)
    write_mail(dest)
    write_store(dest)
    stats = nest_mail_archive(settings)
    assert stats.plan.nothing_to_do
    assert (dest / MAIL_REL / "email.eml").is_file()
    assert (dest / ACQUISITION_FILENAME).is_file()


def test_nest_mail_is_registered_with_dry_run():
    """id: ADR-0012"""
    assert "nest-mail" in COMMANDS_BY_NAME
    assert "nest-mail" not in _NO_MAILBOX_COMMANDS
    parser = build_parser()
    args = parser.parse_args(["nest-mail", "--dry-run", "--archive-dir", "somewhere"])
    assert args.dry_run is True
    assert args.dir == "somewhere"
    assert parser.parse_args(["nest-mail"]).dry_run is False


def test_nothing_to_do_names_the_layout_not_a_single_stream(tmp_path):
    """id: ADR-0012"""
    settings = PipelineSettings(output_dir=tmp_path, imap=PRIMARY)
    text = format_stats(nest_mail_archive(settings), dry_run=False)
    assert "<account>/<folder>/" in text
    assert "single-stream" not in text


# ---------------------------------------------------------------------------
# The account hop without a second account; the folder hop; the rename hop
# ---------------------------------------------------------------------------

TWO_FOLDERS = ImapSettings(
    server="imap.example.invalid",
    username="user@example.invalid",
    folders=("INBOX", "Sent"),
)
#: PRIMARY after its label changed from "work" (or "office") to "job".
RENAMED = ImapSettings(
    server="imap.example.invalid",
    username="user@example.invalid",
    label="job",
    folders=("INBOX",),
)
HOME_INBOX = ImapSettings(
    server="imap.example.invalid",
    username="home@example.invalid",
    folders=("INBOX",),
)


def write_relation(root: Path, unit_relative: str) -> None:
    (root / "relations.json").write_text(
        json.dumps(
            {
                "file_version": 1,
                "relations": [
                    {
                        "from": f"{unit_relative}#0",
                        "to": f"{unit_relative}#1",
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


def test_the_account_hop_needs_no_second_account(tmp_path):
    """Wave 53 gated the <account>/<period>/ hop on imap.accounts. Every stream
    now has a folder level, so one account on its own takes the hop too.

    id: ADR-0012
    """
    account = tmp_path / PRIMARY_SLUG
    write_mail(account)
    write_store(account)
    settings = PipelineSettings(output_dir=tmp_path, imap=PRIMARY)

    with pytest.raises(RelocationRefused):
        refuse_relocating_existing_mail(settings)
    nest_mail_archive(settings)

    assert (account / FOLDER_SLUG / MAIL_REL / "email.eml").is_file()
    assert (account / FOLDER_SLUG / ACQUISITION_FILENAME).is_file()
    assert not (account / ACQUISITION_FILENAME).exists()
    refuse_relocating_existing_mail(settings)


def test_a_folder_directory_gains_the_account_and_the_rest_waits_for_the_source_plan(
    tmp_path,
):
    """One account exporting several folders wrote <folder>/ with no account
    level. Each folder's tree moves under the account, store included; the mail
    plan leaves chat and documents at the root to the source plan, so the guard
    still refuses for the document until ``nest`` has filed it.

    id: ADR-0012
    """
    from email_to_disk.index.adjudicate import read_verdicts

    for folder in ("INBOX", "Sent"):
        write_mail(tmp_path / folder)
        write_store(tmp_path / folder, folder=folder)
    write_kind(tmp_path, CHAT_REL, "chat")
    write_kind(tmp_path, DOC_REL, "document")
    write_relation(tmp_path, f"INBOX/{MAIL_REL}")
    settings = PipelineSettings(output_dir=tmp_path, imap=TWO_FOLDERS)

    with pytest.raises(RelocationRefused):
        refuse_relocating_existing_mail(settings)
    stats = nest_mail_archive(settings)

    for folder in ("INBOX", "Sent"):
        tree = tmp_path / PRIMARY_SLUG / folder
        assert (tree / MAIL_REL / "email.eml").is_file()
        assert recorded_stream(tree) == (PRIMARY.server, folder)
        assert ArchiveStorage(tree).load_export_state().highest_uid_seen == 12
        assert not (tmp_path / folder).exists(), "the emptied folder directory goes"
    assert (tmp_path / CHAT_REL / UNIT_METADATA_FILENAME).is_file()
    assert (tmp_path / DOC_REL / UNIT_METADATA_FILENAME).is_file()
    assert sorted(stats.state_moved) == [
        f"{PRIMARY_SLUG}/INBOX/{ACQUISITION_FILENAME}",
        f"{PRIMARY_SLUG}/Sent/{ACQUISITION_FILENAME}",
    ], "each store is named by where it went"
    assert stats.relations_rewritten == 1
    (key,) = list(read_verdicts(tmp_path))
    assert key == (f"{STREAM}/{MAIL_REL}#0", f"{STREAM}/{MAIL_REL}#1")
    assert stats.indexed and stats.rendered
    with pytest.raises(RelocationRefused) as refused:
        refuse_relocating_existing_mail(settings)
    assert "files/import/: 1 unit(s)" in refused.value.message

    from email_to_disk.archive.nest import nest_archive

    nest_archive(settings)

    assert (tmp_path / "files" / "import" / DOC_REL / UNIT_METADATA_FILENAME).is_file()
    assert (tmp_path / CHAT_REL).is_dir(), (
        "a chat recording no conversation is named, not moved"
    )
    refuse_relocating_existing_mail(settings)


def test_a_folder_hop_dry_run_writes_nothing(tmp_path):
    """id: ADR-0012"""
    for folder in ("INBOX", "Sent"):
        write_mail(tmp_path / folder)
        write_store(tmp_path / folder, folder=folder)
    write_kind(tmp_path, CHAT_REL, "chat")
    before = sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*"))
    settings = PipelineSettings(output_dir=tmp_path, imap=TWO_FOLDERS)

    stats = nest_mail_archive(settings, dry_run=True)

    assert sorted(m.new for m in stats.plan.moves) == [
        f"{PRIMARY_SLUG}/INBOX/{MAIL_REL}",
        f"{PRIMARY_SLUG}/Sent/{MAIL_REL}",
    ]
    assert sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*")) == before


def test_a_label_added_moves_the_tree_its_username_named(tmp_path):
    """PRIMARY was exported with no label, so its tree sits under its username.
    Given the label "job", that directory is no configured account's, and its
    store records the server and folder of job/INBOX/, which has none. The
    directory is what the account is called without its label: one login
    under a new name, so it moves.

    id: ADR-0012
    """
    old = tmp_path / PRIMARY_SLUG / FOLDER_SLUG
    write_mail(old)
    write_store(old)
    write_relation(tmp_path, f"{PRIMARY_SLUG}/INBOX/{MAIL_REL}")
    write_kind(tmp_path, CHAT_REL, "chat")
    settings = PipelineSettings(output_dir=tmp_path, imap=RENAMED, accounts=(SECOND,))
    new = tmp_path / "job" / FOLDER_SLUG

    with pytest.raises(RelocationRefused) as refused:
        refuse_relocating_existing_mail(settings)
    assert refused.value.code == 1
    assert f"Exported mail lives in: {STREAM}\n" in refused.value.message
    assert f"Its stream's directory is: job/{FOLDER_SLUG}\n" in refused.value.message
    assert str(tmp_path) not in refused.value.message

    stats = nest_mail_archive(settings)

    assert (new / MAIL_REL / "email.eml").is_file()
    assert ArchiveStorage(new).load_export_state().highest_uid_seen == 12
    assert not (tmp_path / PRIMARY_SLUG).exists(), "the emptied account directory goes"
    assert (tmp_path / CHAT_REL / UNIT_METADATA_FILENAME).is_file()
    assert stats.relations_rewritten == 1
    refuse_relocating_existing_mail(settings)


def test_a_label_changed_to_another_is_named_not_moved(tmp_path):
    """work/INBOX/ after a label changed from work to job. Its store records
    job/INBOX/'s server and folder, but a store names no login, and an account
    removed while another was added on the same server and folder leaves the
    same shape. Nothing moves; giving the old label back settles it without a
    move.

    id: ADR-0012
    """
    old = tmp_path / "work" / FOLDER_SLUG
    write_mail(old)
    write_store(old)
    settings = PipelineSettings(output_dir=tmp_path, imap=RENAMED)

    with pytest.raises(RelocationRefused) as refused:
        refuse_relocating_existing_mail(settings)
    assert f"    tree:   work/{FOLDER_SLUG}\n" in refused.value.message
    assert f"    stream: job/{FOLDER_SLUG}\n" in refused.value.message
    assert str(tmp_path) not in refused.value.message
    assert "its directory name as label again" in refused.value.message

    stats = nest_mail_archive(settings)

    assert stats.moved == [] and stats.state_moved == []
    (group,) = stats.plan.unresolved
    assert group.sources == (old.resolve(),)
    assert group.destinations == ((tmp_path / "job" / FOLDER_SLUG).resolve(),)
    assert (old / ACQUISITION_FILENAME).is_file()
    assert not (tmp_path / "job").exists()

    relabelled = PipelineSettings(
        output_dir=tmp_path, imap=replace(RENAMED, label="work")
    )
    refuse_relocating_existing_mail(relabelled)


def test_an_account_replaced_on_the_same_server_and_folder_is_named_not_moved(tmp_path):
    """home@ was removed and user@ added, both exporting one server's INBOX.
    Moving home@'s tree under user@ would let user@'s export find another
    mailbox's UIDVALIDITY and set every unit aside. Named, not moved; keeping
    home@ configured with no folders settles it.

    id: ADR-0012
    """
    old = tmp_path / "home-example.invalid" / FOLDER_SLUG
    write_mail(old)
    write_store(old)
    settings = PipelineSettings(output_dir=tmp_path, imap=PRIMARY)

    with pytest.raises(RelocationRefused):
        refuse_relocating_existing_mail(settings)
    stats = nest_mail_archive(settings)

    assert stats.moved == [] and stats.state_moved == []
    assert (old / MAIL_REL / "email.eml").is_file()
    assert (old / ACQUISITION_FILENAME).is_file()
    assert not (tmp_path / PRIMARY_SLUG).exists()

    kept = PipelineSettings(output_dir=tmp_path, imap=PRIMARY, accounts=(SECOND,))
    refuse_relocating_existing_mail(kept)


def test_the_guard_and_a_dry_run_leave_a_renamed_tree_exactly_as_it_was(tmp_path):
    """Learning a store's server and folder must not write: even a read-only
    SQLite connection leaves -wal and -shm beside a WAL database.

    id: ADR-0012
    """
    old = tmp_path / PRIMARY_SLUG / FOLDER_SLUG
    write_mail(old)
    write_store(old)
    before = sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*"))
    stamp = (old / ACQUISITION_FILENAME).stat().st_mtime_ns
    settings = PipelineSettings(output_dir=tmp_path, imap=RENAMED)

    with pytest.raises(RelocationRefused):
        refuse_relocating_existing_mail(settings)
    stats = nest_mail_archive(settings, dry_run=True)

    assert [m.old for m in stats.plan.moves] == [f"{PRIMARY_SLUG}/INBOX/{MAIL_REL}"]
    assert sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*")) == before
    assert (old / ACQUISITION_FILENAME).stat().st_mtime_ns == stamp


def test_a_store_a_killed_run_left_open_is_read_from_its_log_without_writing(tmp_path):
    """id: ADR-0012"""
    from email_to_disk.archive.acquisition import AcquisitionStore

    old = tmp_path / "work" / FOLDER_SLUG
    old.mkdir(parents=True)
    store = AcquisitionStore(old / ACQUISITION_FILENAME)
    store.replace(ExportState(server=PRIMARY.server, folder="INBOX", uidvalidity=1))
    try:
        assert (old / f"{ACQUISITION_FILENAME}-wal").exists(), (
            "the writer is still open"
        )
        before = sorted(p.name for p in old.iterdir())
        assert recorded_stream(old) == (PRIMARY.server, "INBOX")
        assert sorted(p.name for p in old.iterdir()) == before
    finally:
        store.close()


def test_a_leftover_json_is_read_when_there_is_no_database(tmp_path):
    """id: ADR-0012"""
    old = tmp_path / "work" / FOLDER_SLUG
    old.mkdir(parents=True)
    (old / "export_state.json").write_text(
        json.dumps({"server": PRIMARY.server, "folder": "INBOX"}), encoding="utf-8"
    )
    assert recorded_stream(old) == (PRIMARY.server, "INBOX")


def test_an_unreadable_store_pairs_with_nothing(tmp_path):
    """No server and folder can be read, so it is no stream's candidate. It is
    left exactly as it is; the stream it might belong to starts its own tree.

    id: ADR-0012
    """
    old = tmp_path / "work" / FOLDER_SLUG
    old.mkdir(parents=True)
    (old / ACQUISITION_FILENAME).write_bytes(b"not a database")
    settings = PipelineSettings(output_dir=tmp_path, imap=RENAMED)

    assert recorded_stream(old) is None
    refuse_relocating_existing_mail(settings)
    assert (old / ACQUISITION_FILENAME).read_bytes() == b"not a database"


def test_two_trees_that_fit_one_stream_are_named_and_neither_moves(tmp_path):
    """id: ADR-0012"""
    for old in ("work", "office"):
        write_mail(tmp_path / old / FOLDER_SLUG)
        write_store(tmp_path / old / FOLDER_SLUG)
    settings = PipelineSettings(output_dir=tmp_path, imap=RENAMED)

    with pytest.raises(RelocationRefused) as refused:
        refuse_relocating_existing_mail(settings)
    for old in ("work", "office"):
        assert f"    tree:   {old}/{FOLDER_SLUG}\n" in refused.value.message
    assert str(tmp_path) not in refused.value.message

    stats = nest_mail_archive(settings)

    assert stats.moved == [] and stats.state_moved == []
    (group,) = stats.plan.unresolved
    assert group.sources == tuple(
        (tmp_path / old / FOLDER_SLUG).resolve() for old in ("office", "work")
    )
    assert group.destinations == ((tmp_path / "job" / FOLDER_SLUG).resolve(),)
    for old in ("work", "office"):
        assert (tmp_path / old / FOLDER_SLUG / ACQUISITION_FILENAME).is_file()
        assert (tmp_path / old / FOLDER_SLUG / MAIL_REL / "email.eml").is_file()
    assert not (tmp_path / "job").exists()
    report = format_stats(stats, dry_run=False)
    assert f"    tree:   office/{FOLDER_SLUG}\n" in report
    assert str(tmp_path) not in report
    assert "will not choose" in report
    assert "Imports refuse until every tree named above" in report


def test_one_tree_that_fits_two_streams_is_named_and_does_not_move(tmp_path):
    """A renamed account and a second account on the same server and folder,
    neither with a store yet, and a tree under a directory neither was ever
    called: nothing says whose it is.

    id: ADR-0012
    """
    old = tmp_path / "work" / FOLDER_SLUG
    write_mail(old)
    write_store(old)
    settings = PipelineSettings(
        output_dir=tmp_path, imap=RENAMED, accounts=(HOME_INBOX,)
    )

    with pytest.raises(RelocationRefused):
        refuse_relocating_existing_mail(settings)
    stats = nest_mail_archive(settings)

    assert stats.moved == []
    (group,) = stats.plan.unresolved
    assert group.sources == (old.resolve(),)
    assert set(group.destinations) == {
        (tmp_path / "job" / FOLDER_SLUG).resolve(),
        (tmp_path / "home-example.invalid" / FOLDER_SLUG).resolve(),
    }
    assert (old / ACQUISITION_FILENAME).is_file()


def test_a_label_added_beside_a_fresh_account_follows_the_old_name(tmp_path):
    """The same shape, except the tree's directory is what the renamed account
    was called before its label: its username. That is evidence, not a guess.

    id: ADR-0012
    """
    old = tmp_path / PRIMARY_SLUG / FOLDER_SLUG
    write_mail(old)
    write_store(old)
    settings = PipelineSettings(
        output_dir=tmp_path, imap=RENAMED, accounts=(HOME_INBOX,)
    )

    plan = plan_nest(settings)

    assert plan.unresolved == []
    assert [(item.source, item.destination) for item in plan.relocations] == [
        (old.resolve(), (tmp_path / "job" / FOLDER_SLUG).resolve())
    ]


def test_a_fresh_account_on_the_same_server_and_folder_is_not_refused(tmp_path):
    """The existing tree's directory is a configured account's, so it is no
    candidate for the newcomer, which starts its own tree from UID 1.

    id: ADR-0012
    """
    settings = PipelineSettings(
        output_dir=tmp_path, imap=PRIMARY, accounts=(HOME_INBOX,)
    )
    dest = primary_stream_root(settings)
    write_mail(dest)
    write_store(dest)

    refuse_relocating_existing_mail(settings)
    stats = nest_mail_archive(settings)

    assert stats.plan.nothing_to_do
    assert (dest / ACQUISITION_FILENAME).is_file()


def test_two_trees_bringing_state_into_one_stream_refuse_before_any_move(tmp_path):
    """The root and INBOX/ both claim to be the primary's INBOX: two UID maps
    for one stream, which is the fork, so nothing moves.

    id: ADR-0012
    """
    later = "2024-01-16/2024-01-16_0930_Rechnung_13"
    write_mail(tmp_path)
    write_store(tmp_path)
    write_mail(tmp_path / "INBOX", later, uid=13)
    write_store(tmp_path / "INBOX", later, highest=13)
    settings = PipelineSettings(output_dir=tmp_path, imap=TWO_FOLDERS)

    with pytest.raises(SystemExit) as refused:
        nest_mail_archive(settings)

    assert refused.value.code == 1
    assert (tmp_path / MAIL_REL / "email.eml").is_file()
    assert (tmp_path / "INBOX" / later / "email.eml").is_file()
    assert (tmp_path / ACQUISITION_FILENAME).is_file()
    assert (tmp_path / "INBOX" / ACQUISITION_FILENAME).is_file()
    assert not (tmp_path / PRIMARY_SLUG).exists()


@pytest.mark.parametrize(
    "folders, recorded_server",
    [
        pytest.param(("Sent", "INBOX"), PRIMARY.server, id="folders reordered"),
        pytest.param(("INBOX",), "other.example.invalid", id="another server"),
    ],
)
def test_a_tree_whose_store_names_another_stream_is_named_not_moved(
    tmp_path, folders, recorded_server
):
    """The root goes to the primary's first folder, but this store says it is
    INBOX on its own server. Moved anyway, the export would find the store not
    its own and replace it: the UID map the move was for, gone.

    id: ADR-0012
    """
    write_mail(tmp_path)
    write_store(tmp_path, server=recorded_server)
    primary = ImapSettings(
        server=PRIMARY.server, username=PRIMARY.username, folders=folders
    )
    settings = PipelineSettings(output_dir=tmp_path, imap=primary)

    with pytest.raises(RelocationRefused) as refused:
        refuse_relocating_existing_mail(settings)
    assert f"Its store records {recorded_server} / INBOX" in refused.value.message
    stats = nest_mail_archive(settings)

    assert stats.moved == [] and stats.state_moved == []
    (group,) = stats.plan.unresolved
    assert group.sources == (tmp_path.resolve(),)
    assert (tmp_path / MAIL_REL / "email.eml").is_file()
    assert (tmp_path / ACQUISITION_FILENAME).is_file()
    assert not (tmp_path / PRIMARY_SLUG).exists()


def test_a_directory_two_rules_send_to_different_streams_is_named(tmp_path):
    """An account labelled like one of its folders: Sent/ could be the account
    directory (into Sent/INBOX/) or the folder directory (into Sent/Sent/).

    id: ADR-0012
    """
    labelled = ImapSettings(
        server="imap.example.invalid",
        username="user@example.invalid",
        label="Sent",
        folders=("INBOX", "Sent"),
    )
    write_mail(tmp_path / "Sent")
    write_store(tmp_path / "Sent", folder="Sent")
    settings = PipelineSettings(output_dir=tmp_path, imap=labelled)

    with pytest.raises(RelocationRefused):
        refuse_relocating_existing_mail(settings)
    stats = nest_mail_archive(settings)

    assert stats.moved == []
    (group,) = stats.plan.unresolved
    assert group.sources == ((tmp_path / "Sent").resolve(),)
    assert set(group.destinations) == {
        (tmp_path / "Sent" / "INBOX").resolve(),
        (tmp_path / "Sent" / "Sent").resolve(),
    }
    assert (tmp_path / "Sent" / MAIL_REL / "email.eml").is_file()


def test_reanalyze_entries_gain_the_account_slug(tmp_path):
    """nest-mail moved units and left reanalyze.json naming the root folders.

    id: ADR-0012
    """
    write_mail(tmp_path)
    write_store(tmp_path)
    (tmp_path / "reanalyze.json").write_text(
        json.dumps({"units": [{"path": MAIL_REL, "reason": "scrambled"}]}),
        encoding="utf-8",
    )

    stats = nest_mail_archive(nested_settings(tmp_path))

    listed = json.loads((tmp_path / "reanalyze.json").read_text(encoding="utf-8"))[
        "units"
    ]
    assert listed == [{"path": f"{STREAM}/{MAIL_REL}", "reason": "scrambled"}]
    assert stats.reanalyze_rewritten == 1
    assert "reanalyze.json entries rewritten 1" in format_stats(stats, dry_run=False)


def test_a_line_names_the_root_rather_than_a_dot(tmp_path, capsys):
    """id: ADR-0012"""
    write_mail(tmp_path)
    settings = nested_settings(tmp_path)

    text = format_stats(nest_mail_archive(settings, dry_run=True), dry_run=True)
    with pytest.raises(RelocationRefused) as refused:
        refuse_relocating_existing_mail(settings)

    assert f"  the archive root -> {STREAM}/" in text
    assert "Exported mail lives in: the archive root\n" in refused.value.message
    assert ": .\n" not in refused.value.message
