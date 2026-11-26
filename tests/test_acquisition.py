"""Feature 14b: acquisition state in SQLite, day-sharded folders, `reorganize`.

Three properties are load-bearing here and each has a test that fails loudly if
it stops holding: recording a message costs the same whatever is already stored
(the quadratic fix), the whole store can be derived from the tree (what makes
"the database is not authoritative" true), and a leftover ``export_state.json``
neither disappears nor comes back to life.
"""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path

import pytest

from email_to_disk.acquire.imap import state_is_reusable
from email_to_disk.archive.acquisition import (
    ACQUISITION_FILENAME,
    AcquisitionStore,
    acquisition_path,
)
from email_to_disk.archive.reorganize import (
    day_folder_for,
    plan_moves,
    reorganize_archive,
)
from email_to_disk.archive.storage import ArchiveStorage, ExportState
from email_to_disk.archive.units import UNIT_METADATA_FILENAME


def write_unit(
    root: Path,
    relative: str,
    *,
    uid: int | None = None,
    identity: str = "",
    kind: str = "mail",
    date: str = "2024-01-15T09:30:00",
    server: str = "",
    folder: str = "INBOX",
    uidvalidity: int | None = 9000,
) -> Path:
    """One analysis unit on disk, with the metadata acquisition would have written."""
    unit_dir = root / relative
    unit_dir.mkdir(parents=True, exist_ok=True)
    metadata: dict = {"kind": kind, "subject": "Vertrag", "date": date}
    if uid is not None:
        metadata["uid"] = uid
        metadata["uidvalidity"] = uidvalidity
        metadata["folder"] = folder
        metadata["server"] = server
    if identity:
        metadata["message_identity"] = identity
    (unit_dir / UNIT_METADATA_FILENAME).write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )
    (unit_dir / "email.eml").write_bytes(b"From: a@example.invalid\n\nbody\n")
    return unit_dir


LEGACY_STATE = {
    "schema_version": 1,
    "server": "imap.example.invalid",
    "folder": "INBOX",
    "uidvalidity": 9000,
    "highest_uid_seen": 12,
    "messages": {"12": "2024-01/2024-01-15_0930_Vertrag_12"},
    "identities": {"mid:legacy@example.invalid": "2024-01/2024-01-15_0930_Vertrag_12"},
    "failed_uids": [],
}


# ---------------------------------------------------------------------------
# Load: SQLite, then a leftover JSON, then nothing
# ---------------------------------------------------------------------------


def test_a_leftover_json_still_loads_when_there_is_no_database(tmp_path):
    """The upgrade path. An archive exported before 14b has only the JSON, and
    reading it is what stops the first run after the upgrade re-fetching the
    whole folder from UID 1.

    id: ADR-0005
    """
    storage = ArchiveStorage(tmp_path)
    storage.export_state_file.write_text(json.dumps(LEGACY_STATE), encoding="utf-8")

    state = storage.load_export_state()

    assert state.highest_uid_seen == 12
    assert state.messages == {"12": "2024-01/2024-01-15_0930_Vertrag_12"}
    assert not storage.acquisition_file.exists(), "reading must not write a database"


def test_once_the_database_exists_the_leftover_json_is_ignored(tmp_path):
    """Nothing deletes from a mailbox, so the JSON stays on disk saying what was
    true on the day the store took over. Merging it back in would resurrect a
    UID map the export has already moved past.

    id: ADR-0005
    """
    storage = ArchiveStorage(tmp_path)
    storage.save_export_state(
        ExportState(server="imap.example.invalid", folder="INBOX", uidvalidity=9000)
    )
    storage.acquisition_store().record_success(
        40, "2024-02-01/2024-02-01_1000_Neu_40", 40
    )
    storage.export_state_file.write_text(json.dumps(LEGACY_STATE), encoding="utf-8")

    state = ArchiveStorage(tmp_path).load_export_state()

    assert state.highest_uid_seen == 40
    assert set(state.messages) == {"40"}
    assert storage.export_state_file.exists(), "never delete from a mailbox"


def test_an_unreadable_database_warns_and_falls_back_rather_than_failing(
    tmp_path, capsys
):
    """The store is derived. Losing a whole export run to protect a cache would
    be the wrong trade in the one direction that costs the user real time.

    id: ADR-0005
    """
    storage = ArchiveStorage(tmp_path)
    storage.acquisition_file.write_bytes(b"this is not a database")
    storage.export_state_file.write_text(json.dumps(LEGACY_STATE), encoding="utf-8")

    state = storage.load_export_state()

    assert state.highest_uid_seen == 12
    assert ACQUISITION_FILENAME in capsys.readouterr().out


def test_saving_writes_the_database_and_never_the_json(tmp_path):
    """id: ADR-0005"""
    storage = ArchiveStorage(tmp_path)

    storage.save_export_state(ExportState(server="s", folder="INBOX", uidvalidity=1))

    assert storage.acquisition_file.exists()
    assert not storage.export_state_file.exists()


def test_saving_does_not_touch_a_leftover_json(tmp_path):
    """id: ADR-0005"""
    storage = ArchiveStorage(tmp_path)
    before = json.dumps(LEGACY_STATE)
    storage.export_state_file.write_text(before, encoding="utf-8")

    storage.save_export_state(ExportState(server="s", folder="INBOX", uidvalidity=1))

    assert storage.export_state_file.read_text(encoding="utf-8") == before


def test_clearing_removes_both_stores_so_the_json_cannot_resurrect_state(tmp_path):
    """`load_export_state` prefers SQLite, so clearing only the database would
    let the JSON stand back up as exactly the state that was just cleared.

    id: ADR-0005
    """
    storage = ArchiveStorage(tmp_path)
    storage.export_state_file.write_text(json.dumps(LEGACY_STATE), encoding="utf-8")
    storage.save_export_state(ExportState(server="s", folder="INBOX", uidvalidity=1))

    storage.clear_export_state()

    assert ArchiveStorage(tmp_path).load_export_state() == ExportState()


# ---------------------------------------------------------------------------
# The quadratic fix
# ---------------------------------------------------------------------------


def test_recording_one_message_does_not_rewrite_the_others(tmp_path):
    """id: ADR-0005"""
    store = AcquisitionStore(acquisition_path(tmp_path))

    store.record_success(1, "2024-01-15/a_1", 1)
    store.record_success(2, "2024-01-16/b_2", 2)

    state = store.snapshot()
    store.close()
    assert state.messages == {"1": "2024-01-15/a_1", "2": "2024-01-16/b_2"}
    assert state.highest_uid_seen == 2


def test_a_message_and_its_identity_land_in_the_same_transaction(tmp_path):
    """The JSON path wrote both in one file. Two SQLite commits would let a
    kill keep the UID and lose the identity.

    id: ADR-0005
    """
    store = AcquisitionStore(acquisition_path(tmp_path))
    store.record_success(1, "2024-01-15/a_1", 1, identity="mid:a@example.invalid")

    reopened = AcquisitionStore(acquisition_path(tmp_path))
    state = reopened.snapshot()
    reopened.close()
    store.close()

    assert state.messages == {"1": "2024-01-15/a_1"}
    assert state.identities == {"mid:a@example.invalid": "2024-01-15/a_1"}


def test_each_message_is_committed_before_the_next_one_is_fetched(tmp_path):
    """The contract `export_state.json` bought by rewriting itself per message:
    a kill costs at most the message in flight. Simulated by dropping the
    connection rather than closing it politely.

    id: ADR-0005
    """
    store = AcquisitionStore(acquisition_path(tmp_path))
    store.record_success(1, "2024-01-15/a_1", 1)
    store.record_success(2, "2024-01-16/b_2", 2)

    # Read through a second handle without closing the first: the claim is about
    # a process that went away, not one that tidied up on the way out.
    reopened = AcquisitionStore(acquisition_path(tmp_path))
    state = reopened.snapshot()
    reopened.close()
    store.close()

    assert set(state.messages) == {"1", "2"}


def test_recording_a_message_costs_the_same_whatever_is_already_stored(tmp_path):
    """This is the whole point of feature 14b's first bullet.

    `save_export_state` serialised every UID-to-path mapping and the export
    called it after every message, so message N wrote N mappings. Counting the
    statements one `record_success` issues against an almost-empty store and
    against a large one is the cheapest way to say "that is no longer true" in a
    form that fails if someone puts a full rewrite back.

    id: ADR-0005
    """

    def statements_to_record(existing: int) -> int:
        store = AcquisitionStore(acquisition_path(tmp_path / f"box-{existing}"))
        store.replace(
            ExportState(
                server="s",
                folder="INBOX",
                uidvalidity=1,
                highest_uid_seen=existing,
                messages={
                    str(uid): f"2024-01-15/unit_{uid}" for uid in range(existing)
                },
            )
        )
        counted: list[str] = []
        store.connection().set_trace_callback(counted.append)
        store.record_success(existing + 1, "2024-01-16/new_unit", existing + 1)
        store.connection().set_trace_callback(None)
        store.close()
        return len(counted)

    (tmp_path / "box-1").mkdir()
    (tmp_path / "box-500").mkdir()

    small = statements_to_record(1)
    large = statements_to_record(500)
    assert small == large
    assert small < 15, f"one message issued {small} statements; a rewrite snuck back"


def test_a_failure_is_remembered_and_a_later_success_clears_it(tmp_path):
    """id: ADR-0005"""
    store = AcquisitionStore(acquisition_path(tmp_path))

    store.record_failure(7, 7)
    assert store.snapshot().failed_uids == [7]

    store.record_success(7, "2024-01-15/recovered_7", 7)
    state = store.snapshot()
    store.close()
    assert state.failed_uids == []
    assert state.messages == {"7": "2024-01-15/recovered_7"}


# ---------------------------------------------------------------------------
# Derived, not authoritative
# ---------------------------------------------------------------------------


def test_the_whole_store_is_rebuildable_from_the_units_on_disk(tmp_path):
    """id: ADR-0005"""
    storage = ArchiveStorage(tmp_path)
    write_unit(
        tmp_path,
        "2024-01-15/2024-01-15_0930_Vertrag_10",
        uid=10,
        identity="mid:one@example.invalid",
        server="imap.example.invalid",
    )
    write_unit(
        tmp_path,
        "2024-02-01/2024-02-01_1000_Rechnung_11",
        uid=11,
        identity="mid:two@example.invalid",
        server="imap.example.invalid",
    )
    write_unit(
        tmp_path, "2024-03-01/2024-03-01_1100_Chat_1", kind="chat", identity="chat:x"
    )

    state = storage.acquisition_store().rebuild_from_tree(storage)

    assert state.messages == {
        "10": "2024-01-15/2024-01-15_0930_Vertrag_10",
        "11": "2024-02-01/2024-02-01_1000_Rechnung_11",
    }
    assert (
        state.identities["mid:one@example.invalid"]
        == "2024-01-15/2024-01-15_0930_Vertrag_10"
    )
    # A chat unit is not a UID, but it still has an identity worth indexing.
    assert state.identities["chat:x"] == "2024-03-01/2024-03-01_1100_Chat_1"
    assert state.highest_uid_seen == 11
    assert state.server == "imap.example.invalid"
    assert state.folder == "INBOX"
    assert state.uidvalidity == 9000
    # A failure left nothing on disk to read, so it cannot be reconstructed.
    # Retrying an old failure once is inconvenience, not loss.
    assert state.failed_uids == []
    assert ArchiveStorage(tmp_path).load_export_state().messages == state.messages


def test_a_disagreeing_folder_is_decided_by_weight_not_by_order(tmp_path):
    """One stray unit must not discard a whole UID map.

    id: ADR-0005
    """
    storage = ArchiveStorage(tmp_path)
    for uid in (10, 11, 12):
        write_unit(
            tmp_path, f"2024-01-15/2024-01-15_0930_A_{uid}", uid=uid, folder="INBOX"
        )
    write_unit(tmp_path, "2024-01-15/2024-01-15_0930_B_99", uid=99, folder="Archive")

    state = storage.acquisition_store().rebuild_from_tree(storage)

    assert state.folder == "INBOX"


def test_a_rebuilt_state_with_no_recorded_server_is_still_reusable(tmp_path):
    """`server` is only on units exported since it was written into
    `unit_metadata.json`. Treating its absence as a mismatch would make
    `reorganize` hand the export a UID map it then threw away.

    id: ADR-0005
    """
    rebuilt = ExportState(
        server="",
        folder="INBOX",
        uidvalidity=9000,
        highest_uid_seen=11,
        messages={"11": "2024-01-15/unit_11"},
    )

    reusable, reason = state_is_reusable(rebuilt, "imap.example.invalid", "INBOX", 9000)

    assert reusable and not reason
    # A recorded value that disagrees is still a mismatch.
    named = ExportState(
        server="other.example.invalid",
        folder="INBOX",
        uidvalidity=9000,
        highest_uid_seen=11,
        messages={"11": "2024-01-15/unit_11"},
    )
    assert not state_is_reusable(named, "imap.example.invalid", "INBOX", 9000)[0]


# ---------------------------------------------------------------------------
# Day-sharded folders
# ---------------------------------------------------------------------------


def test_a_new_unit_is_filed_under_its_day(tmp_path):
    """id: ADR-0005"""
    storage = ArchiveStorage(tmp_path)

    unit_dir = storage.create_unit_dir(datetime(2025, 3, 3, 10, 0), "Vertrag", "10")

    assert unit_dir.parent.name == "2025-03-03"
    assert unit_dir.name == "2025-03-03_1000_Vertrag_10"


def test_both_layouts_are_found_in_the_same_archive(tmp_path):
    """`list_unit_dirs` walks rather than assuming a shape, so an archive that
    is half migrated is not half invisible.

    id: ADR-0005
    """
    storage = ArchiveStorage(tmp_path)
    old = write_unit(tmp_path, "2024-01/2024-01-15_0930_Alt_1", uid=1)
    new = write_unit(tmp_path, "2024-02-01/2024-02-01_1000_Neu_2", uid=2)

    assert sorted(storage.list_unit_dirs()) == sorted([old, new])


def test_an_attachment_inside_a_unit_is_found_and_one_at_the_root_is_not(tmp_path):
    """Discovery is scoped to units now. A file at the archive root is in no
    unit, so no stage after conversion could read its sidecar anyway.

    id: ADR-0005
    """
    unit_dir = write_unit(tmp_path, "2024-01-15/2024-01-15_0930_Vertrag_1", uid=1)
    (unit_dir / "report.pdf").write_bytes(b"%PDF-1.4")
    (unit_dir / "nested").mkdir()
    (unit_dir / "nested" / "brought-in.pdf").write_bytes(b"%PDF-1.4")
    (tmp_path / "loose.pdf").write_bytes(b"%PDF-1.4")

    found = {
        p.name for p in ArchiveStorage(tmp_path).find_convertible_attachments({".pdf"})
    }

    assert found == {"report.pdf", "brought-in.pdf"}


# ---------------------------------------------------------------------------
# reorganize
# ---------------------------------------------------------------------------


@pytest.fixture
def month_archive(tmp_path) -> Path:
    """One unit in the pre-14b month layout, with everything a unit carries."""
    unit_dir = write_unit(tmp_path, "2024-01/2024-01-15_0930_Vertrag_7", uid=7)
    (unit_dir / "analysis.json").write_text("{}", encoding="utf-8")
    (unit_dir / "annotations.json").write_text("[]", encoding="utf-8")
    return tmp_path


def test_the_day_a_unit_belongs_to_comes_from_its_name_then_its_metadata(tmp_path):
    """id: ADR-0005"""
    named = write_unit(tmp_path, "2024-01/2024-01-15_0930_Vertrag_7", uid=7)
    assert day_folder_for(named) == "2024-01-15"

    unnamed = write_unit(
        tmp_path, "2024-01/oddly_named_unit", uid=8, date="2024-01-20T08:00:00"
    )
    assert day_folder_for(unnamed) == "2024-01-20"

    undated = tmp_path / "2024-01" / "no_metadata_here"
    undated.mkdir(parents=True)
    assert day_folder_for(undated) is None


def test_reorganize_moves_a_month_unit_into_its_day_folder(month_archive, settings_for):
    """id: ADR-0005"""
    stats = reorganize_archive(settings_for(month_archive))

    moved = month_archive / "2024-01-15" / "2024-01-15_0930_Vertrag_7"
    assert [m.new for m in stats.moved] == ["2024-01-15/2024-01-15_0930_Vertrag_7"]
    assert (moved / "email.eml").is_file()
    assert (moved / "analysis.json").is_file()
    assert (moved / "annotations.json").is_file(), (
        "human-authored notes travel with the unit"
    )
    assert not (month_archive / "2024-01").exists(), (
        "the emptied month folder is removed"
    )

    assert ArchiveStorage(month_archive).load_export_state().messages == {
        "7": "2024-01-15/2024-01-15_0930_Vertrag_7"
    }
    # The index and the timeline both key on paths this command just changed.
    assert stats.indexed and stats.rendered
    assert (month_archive / ".index.sqlite3").exists()


def test_reorganize_keeps_the_stream_a_unit_belongs_to(tmp_path, settings_for):
    """Only the period component changes. An account slug above it says which
    stream's acquisition store records the unit, and moving a unit out of its
    stream would orphan it.

    id: ADR-0005
    """
    write_unit(tmp_path, "home-example/2024-03/2024-03-11_1400_Subj_7", uid=7)

    plan = plan_moves(ArchiveStorage(tmp_path))

    assert [m.new for m in plan.moves] == [
        "home-example/2024-03-11/2024-03-11_1400_Subj_7"
    ]


def test_a_unit_already_under_its_day_is_left_alone(tmp_path, settings_for):
    """id: ADR-0005"""
    write_unit(tmp_path, "2024-01-15/2024-01-15_0930_Vertrag_7", uid=7)

    stats = reorganize_archive(settings_for(tmp_path))

    assert stats.moved == []
    assert stats.plan.already_sharded == 1
    assert (tmp_path / "2024-01-15" / "2024-01-15_0930_Vertrag_7").is_dir()


def test_a_unit_with_no_readable_date_stays_where_it_is_and_is_reported(
    tmp_path, settings_for
):
    """id: ADR-0005"""
    undated = tmp_path / "2024-01" / "no_date_here"
    undated.mkdir(parents=True)
    (undated / "email.eml").write_bytes(b"x")

    stats = reorganize_archive(settings_for(tmp_path))

    assert stats.moved == []
    assert [relative for relative, _ in stats.plan.left_in_place] == [
        "2024-01/no_date_here"
    ]
    assert undated.is_dir()


def test_reorganize_dry_run_writes_nothing_at_all(month_archive, settings_for):
    """id: ADR-0005"""
    stats = reorganize_archive(settings_for(month_archive), dry_run=True)

    assert [m.new for m in stats.plan.moves] == ["2024-01-15/2024-01-15_0930_Vertrag_7"]
    assert stats.moved == []
    assert (month_archive / "2024-01" / "2024-01-15_0930_Vertrag_7").is_dir()
    assert not (month_archive / ACQUISITION_FILENAME).exists()
    assert not (month_archive / ".index.sqlite3").exists()
    assert not (month_archive / "MASTER_TIMELINE.md").exists()


def test_reorganize_keep_layout_rebuilds_the_store_without_moving_anything(
    month_archive, settings_for
):
    """The "my database is gone" path: no path changed, so nothing that keys on
    a path needs rewriting.

    id: ADR-0005
    """
    stats = reorganize_archive(settings_for(month_archive), keep_layout=True)

    assert stats.moved == []
    assert (month_archive / "2024-01" / "2024-01-15_0930_Vertrag_7").is_dir()
    assert (month_archive / ACQUISITION_FILENAME).exists()
    assert ArchiveStorage(month_archive).load_export_state().messages == {
        "7": "2024-01/2024-01-15_0930_Vertrag_7"
    }
    assert not (month_archive / ".index.sqlite3").exists()


def test_a_destination_that_already_exists_is_never_overwritten(tmp_path, settings_for):
    """id: ADR-0005"""
    source = write_unit(tmp_path, "2024-01/2024-01-15_0930_Vertrag_7", uid=7)
    occupied = tmp_path / "2024-01-15" / "2024-01-15_0930_Vertrag_7"
    occupied.mkdir(parents=True)
    (occupied / "already-here.txt").write_text("do not touch", encoding="utf-8")

    stats = reorganize_archive(settings_for(tmp_path))

    assert stats.moved == []
    assert [m.old for m in stats.collisions] == ["2024-01/2024-01-15_0930_Vertrag_7"]
    assert (source / "email.eml").is_file(), "the source stays exactly where it is"
    assert (occupied / "already-here.txt").read_text(encoding="utf-8") == "do not touch"
    assert not (occupied / "email.eml").exists()


def test_relation_verdicts_follow_the_units_they_were_decided_about(
    month_archive, settings_for
):
    """A verdict is keyed `<unit path>#<ordinal>` and a decided pair is never
    re-asked, so a move without this would orphan every decision in silence.

    id: ADR-0005
    """
    from email_to_disk.index.adjudicate import read_verdicts

    (month_archive / "relations.json").write_text(
        json.dumps(
            {
                "file_version": 1,
                "relations": [
                    {
                        "from": "2024-01/2024-01-15_0930_Vertrag_7#0",
                        "to": "2024-01/2024-01-15_0930_Vertrag_7#1",
                        "answers": True,
                        "reason": "die Zahlung folgt der Forderung",
                        "model": "gemma4:12b",
                        "decided_at": "2026-01-01T00:00:00",
                        "from_kind": "request",
                        "from_quote": "bitte zahlen",
                        "to_kind": "payment",
                        "to_quote": "ueberwiesen",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    stats = reorganize_archive(settings_for(month_archive))

    assert stats.relations_rewritten == 1
    verdicts = read_verdicts(month_archive)
    (key,) = list(verdicts)
    assert key == (
        "2024-01-15/2024-01-15_0930_Vertrag_7#0",
        "2024-01-15/2024-01-15_0930_Vertrag_7#1",
    )
    verdict = verdicts[key]
    assert verdict.answers is True
    assert (verdict.from_kind, verdict.to_quote) == ("request", "ueberwiesen")


def test_an_absent_relations_file_is_simply_skipped(month_archive, settings_for):
    """id: ADR-0005"""
    stats = reorganize_archive(settings_for(month_archive))

    assert stats.relations_rewritten == 0
    assert not (month_archive / "relations.json").exists()


def test_each_stream_gets_its_own_store_rather_than_one_at_the_root(
    tmp_path, settings_for
):
    """Two accounts both start at UID 1. One store at `output_dir` would record
    the second account's UID 4711 over the first's.

    id: ADR-0005
    """
    settings = settings_for(
        tmp_path,
        **{
            "imap.server": "imap.example.invalid",
            "imap.username": "work@example.invalid",
            "imap.folder": "INBOX",
            "imap.accounts": [
                {
                    "server": "imap.example.invalid",
                    "username": "home@example.invalid",
                    "folder": "INBOX",
                }
            ],
        },
    )
    write_unit(
        tmp_path, "work-example.invalid/INBOX/2024-01/2024-01-15_0930_A_10", uid=10
    )
    write_unit(
        tmp_path, "home-example.invalid/INBOX/2024-01/2024-01-15_0930_B_10", uid=10
    )

    stats = reorganize_archive(settings, keep_layout=True)

    assert sorted(p.parent.parent.name for p in stats.stores) == [
        "home-example.invalid",
        "work-example.invalid",
    ]
    for slug, expected in (
        ("work-example.invalid", "2024-01/2024-01-15_0930_A_10"),
        ("home-example.invalid", "2024-01/2024-01-15_0930_B_10"),
    ):
        state = ArchiveStorage(tmp_path / slug / "INBOX").load_export_state()
        assert state.messages == {"10": expected}
    assert not (tmp_path / ACQUISITION_FILENAME).exists()


def test_reorganize_is_registered_with_both_its_flags():
    """id: ADR-0005"""
    from email_to_disk.cli import COMMANDS_BY_NAME, build_parser

    assert "reorganize" in COMMANDS_BY_NAME
    parser = build_parser()
    args = parser.parse_args(["reorganize", "--dry-run", "--dir", "somewhere", "-v"])
    assert args.dry_run is True
    assert parser.parse_args(["reorganize", "--keep-layout"]).keep_layout is True
    assert parser.parse_args(["reorganize"]).dry_run is False
