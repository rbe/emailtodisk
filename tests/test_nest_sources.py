"""``corpus nest``: chat, files and web units out of the archive root, mail as before.

Each import kind files under a tree of its own (``archive.layout``). An archive
written before that holds those units in dated folders at the root; ``nest``
moves each by what it records, files a chat nothing settles under ``chat/``,
names what has no tree at all, and every import refuses until it has run. No
IMAP, no model, no socket.
"""

from __future__ import annotations

import json
from pathlib import Path
import shutil

import pytest

from email_to_disk.acquire.imap import (
    RelocationRefused,
    refuse_relocating_existing_mail,
)
from email_to_disk.archive.nest import format_run, nest_archive
from email_to_disk.archive.nest_mail import refuse_until_nested
from email_to_disk.archive.nest_sources import chat_platform, plan_sources
from email_to_disk.archive.reorganize import reorganize_archive
from email_to_disk.archive.storage import ArchiveStorage, ExportState
from email_to_disk.archive.units import UNIT_METADATA_FILENAME
from email_to_disk.index.reanalyze import REANALYZE_FILENAME
from email_to_disk.settings import ImapSettings, PipelineSettings

PRIMARY = ImapSettings(
    server="imap.example.invalid",
    username="user@example.invalid",
    folders=("INBOX",),
)
STREAM = "user-example.invalid/INBOX"

MAIL = "2024-01-15/2024-01-15_0930_Vertrag_12"
WA_1 = "2024-03-01/2024-03-01_1400_Anna-1-2_wa1"
WA_2 = "2024-03-02/2024-03-02_0900_Anna-2-2_wa2"
TG = "2024-03-01/2024-03-01_1800_Family-1-1_tg1"
CLUB = "2024-03-03/2024-03-03_1000_Club-1-1_cl1"
LETTER = "2024-03-01/2024-03-01_1200_Letter_doc1"
PAGE = "2024-03-04/2024-03-04_0800_Page_web1"
MYSTERY = "2024-03-05/2024-03-05_0000_Unknown_0"

WA_TREE = "whatsapp/Anna-Müller"
TG_TREE = "telegram/Family"
CLUB_TREE = "chat/Club"
FILES_TREE = "files/Scans"
WEB_TREE = "web/www.example.org"


def write_unit(archive: Path, relative: str, metadata: dict | None) -> Path:
    unit = archive / relative
    unit.mkdir(parents=True, exist_ok=True)
    if metadata is not None:
        (unit / UNIT_METADATA_FILENAME).write_text(
            json.dumps(metadata), encoding="utf-8"
        )
    return unit


def chat(
    conversation: str,
    fingerprint: str,
    message_id: str | None,
    source: Path | str,
    **extra,
) -> dict:
    """What the chat importer writes, minus what nest never reads."""
    metadata = {
        "kind": "chat",
        "conversation": conversation,
        "conversation_fingerprint": fingerprint,
        "date": "2024-03-01T14:00:00+01:00",
        "source_path": str(source),
        **extra,
    }
    if message_id is not None:
        metadata["message_id"] = message_id
    return metadata


def write_mail(archive: Path, relative: str = MAIL) -> Path:
    unit = write_unit(
        archive,
        relative,
        {
            "kind": "mail",
            "uid": 12,
            "subject": "Vertrag",
            "date": "2024-01-15T09:30:00",
            "folder": "INBOX",
        },
    )
    (unit / "email.eml").write_bytes(b"From: a@example.invalid\n\nbody\n")
    return unit


def write_store(root: Path) -> None:
    storage = ArchiveStorage(root)
    storage.save_export_state(
        ExportState(
            server=PRIMARY.server,
            folder="INBOX",
            uidvalidity=9000,
            highest_uid_seen=12,
            messages={"12": MAIL},
        )
    )
    storage.close_acquisition_store()


def exports(tmp_path: Path) -> tuple[Path, Path]:
    """A WhatsApp export (a directory holding _chat.txt) and a Telegram one (messages.html)."""
    whatsapp = tmp_path / "exports" / "Anna_Müller"
    whatsapp.mkdir(parents=True)
    (whatsapp / "_chat.txt").write_text(
        "[01.03.24, 14:00:00] Anna: hallo\n", encoding="utf-8"
    )
    telegram = tmp_path / "exports" / "ChatExport_2024-03-01"
    telegram.mkdir(parents=True)
    (telegram / "messages.html").write_text(
        "<div id='message12'></div>", encoding="utf-8"
    )
    return whatsapp, telegram


def old_archive(tmp_path: Path) -> PipelineSettings:
    """Every kind at the root, as the importers wrote it before each had a tree."""
    archive = tmp_path / "archive"
    whatsapp, telegram = exports(tmp_path)
    write_mail(archive)
    write_store(archive)
    # One WhatsApp burst from before units recorded a platform, one after.
    write_unit(archive, WA_1, chat("Anna_Müller", "fpA", "", whatsapp))
    write_unit(
        archive, WA_2, chat("Anna_Müller", "fpA", "", whatsapp, platform="whatsapp")
    )
    write_unit(archive, TG, chat("Family", "fpT", "chat:abc:message12", telegram))
    # Records WhatsApp, but carries a Telegram message id: it goes to chat/,
    # claiming neither.
    write_unit(
        archive,
        CLUB,
        chat("Club", "fpC", "chat:def:message7", "/gone/Club", platform="whatsapp"),
    )
    write_unit(
        archive,
        LETTER,
        {
            "kind": "document",
            "title": "Letter",
            "source_path": "/home/someone/Scans/Letter",
        },
    )
    write_unit(
        archive,
        PAGE,
        {
            "kind": "document",
            "title": "Page",
            "source_url": "https://www.example.org/a/b",
            "source_url_final": "https://www.example.org/a/b",
        },
    )
    write_unit(archive, MYSTERY, None)
    return PipelineSettings(output_dir=archive, imap=PRIMARY)


def listing(root: Path) -> list[Path]:
    return sorted(path.relative_to(root) for path in root.rglob("*"))


def write_relations(archive: Path, *pairs: tuple[str, str]) -> None:
    relations = [
        {
            "from": f"{source}#0",
            "to": f"{target}#0",
            "answers": True,
            "reason": "the reply settles it",
            "model": "gemma4:12b",
            "decided_at": "2026-01-01T00:00:00",
            "from_kind": "request",
            "from_quote": "please",
            "to_kind": "payment",
            "to_quote": "done",
        }
        for source, target in pairs
    ]
    (archive / "relations.json").write_text(
        json.dumps({"file_version": 1, "relations": relations}), encoding="utf-8"
    )


# ── The plan ───────────────────────────────────────────────────────────────


def test_the_plan_files_each_kind_by_what_it_records(tmp_path):
    """id: ADR-0012"""
    settings = old_archive(tmp_path)

    plan = plan_sources(settings.output_dir)

    assert sorted((item.move.old, item.move.new) for item in plan.moves) == sorted(
        [
            (WA_1, f"{WA_TREE}/{WA_1}"),
            (WA_2, f"{WA_TREE}/{WA_2}"),
            (TG, f"{TG_TREE}/{TG}"),
            (LETTER, f"{FILES_TREE}/{LETTER}"),
            (PAGE, f"{WEB_TREE}/{PAGE}"),
            (CLUB, f"{CLUB_TREE}/{CLUB}"),
        ]
    )
    named = {unit: group.why for group in plan.named for unit in group.units}
    assert set(named) == {MYSTERY}, "mail is the mail plan's, never the source plan's"
    assert "no kind" in named[MYSTERY]
    (club,) = plan.unsettled
    assert (club.tree, club.conversation, club.units, club.arriving) == (
        CLUB_TREE,
        "Club",
        1,
        (CLUB,),
    )
    assert "disagrees" in club.why
    assert "WhatsApp by the platform it records" in club.why
    assert "Telegram by its message ids" in club.why
    assert [item.record for item in plan.moves if item.move.old == CLUB] == [""], (
        "chat/ claims no platform, so none is recorded"
    )


def test_a_dry_run_writes_nothing_and_lists_every_move(tmp_path):
    """id: ADR-0012"""
    settings = old_archive(tmp_path)
    before = listing(tmp_path)

    run = nest_archive(settings, dry_run=True)
    text = format_run(run, dry_run=True)

    assert listing(tmp_path) == before
    assert [move.old for move in run.mail.plan.moves] == [MAIL]
    for old, tree in (
        (WA_1, WA_TREE),
        (WA_2, WA_TREE),
        (TG, TG_TREE),
        (LETTER, FILES_TREE),
        (PAGE, WEB_TREE),
    ):
        assert f"    {old} -> {tree}/{old}" in text
    assert f"  {WA_TREE}/  2 unit(s)" in text
    assert (
        "WhatsApp, by its units carrying no message ids and the platform it records"
        in text
    )
    assert "Telegram, by its message ids" in text
    assert "the export at its source path" not in text, (
        "the exports there are not these conversations: their fingerprints differ"
    )
    assert "the archive root -> user-example.invalid/INBOX/" in text
    assert f"    {CLUB} -> {CLUB_TREE}/{CLUB}" in text
    assert f"  {CLUB_TREE}/  Club#fpC  1 unit(s)" in text
    assert f"  {MYSTERY}" in text
    assert 'Would record "platform" in 2 unit(s)\' unit_metadata.json' in text
    assert f"  {WA_TREE}/  1 unit(s)" in text, "WA_2 records it already; WA_1 does not"
    assert "corpus nest --exports DIR" in text
    assert str(tmp_path) not in text


def test_a_real_run_moves_every_kind_into_its_tree_and_mail_into_its_stream(tmp_path):
    """id: ADR-0012"""
    settings = old_archive(tmp_path)
    archive = settings.output_dir

    run = nest_archive(settings)

    assert (archive / STREAM / MAIL / "email.eml").is_file()
    assert ArchiveStorage(archive / STREAM).load_export_state().highest_uid_seen == 12
    for old, tree in (
        (WA_1, WA_TREE),
        (WA_2, WA_TREE),
        (TG, TG_TREE),
        (LETTER, FILES_TREE),
        (PAGE, WEB_TREE),
        (CLUB, CLUB_TREE),
    ):
        assert (archive / tree / old / UNIT_METADATA_FILENAME).is_file(), old
        assert not (archive / old).exists(), old
    assert (archive / MYSTERY).is_dir(), "named, not moved"
    for emptied in (
        "2024-01-15",
        "2024-03-01",
        "2024-03-02",
        "2024-03-03",
        "2024-03-04",
    ):
        assert not (archive / emptied).exists(), f"{emptied} is pruned once empty"
    assert run.indexed and run.rendered
    assert sorted(run.recorded) == [f"{TG_TREE}/{TG}", f"{WA_TREE}/{WA_1}"]
    platform = {
        old: json.loads(
            (archive / tree / old / UNIT_METADATA_FILENAME).read_text(encoding="utf-8")
        ).get("platform")
        for old, tree in ((WA_1, WA_TREE), (TG, TG_TREE), (CLUB, CLUB_TREE))
    }
    assert platform == {WA_1: "whatsapp", TG: "telegram", CLUB: "whatsapp"}, (
        "decided ones are recorded; chat/ keeps what Club recorded and adds nothing"
    )

    text = format_run(run, dry_run=False)
    assert "Moved 1 mail unit(s) into account/folder directories." in text
    assert "Moved 5 chat, file and web unit(s) into their trees:" in text
    for tree, count in ((WA_TREE, 2), (TG_TREE, 1), (FILES_TREE, 1), (WEB_TREE, 1)):
        assert f"  {tree}/  {count} unit(s)" in text
    assert (
        "chat/ holds 1 conversation(s) whose platform nothing settles; 1 unit(s) moved in"
        in text
    )
    assert 'Recorded "platform" in 2 unit(s)\' unit_metadata.json:' in text
    assert "Named, not moved (1 unit(s); they stay where they are):" in text
    assert "query index rebuilt" in text
    assert str(tmp_path) not in text


def test_relation_keys_and_reanalyze_entries_follow_both_plans(tmp_path):
    """id: ADR-0012"""
    from email_to_disk.index.adjudicate import read_verdicts

    settings = old_archive(tmp_path)
    archive = settings.output_dir
    write_relations(archive, (WA_1, LETTER), (MAIL, CLUB))
    (archive / REANALYZE_FILENAME).write_text(
        json.dumps(
            {
                "units": [
                    {"path": WA_2, "reason": "scrambled OCR"},
                    {"path": MAIL, "reason": "re-run"},
                    {"path": PAGE, "reason": ""},
                    {"path": CLUB, "reason": "stays"},
                ]
            }
        ),
        encoding="utf-8",
    )

    run = nest_archive(settings)

    assert set(read_verdicts(archive)) == {
        (f"{WA_TREE}/{WA_1}#0", f"{FILES_TREE}/{LETTER}#0"),
        (f"{STREAM}/{MAIL}#0", f"{CLUB_TREE}/{CLUB}#0"),
    }
    listed = json.loads((archive / REANALYZE_FILENAME).read_text(encoding="utf-8"))[
        "units"
    ]
    assert listed == [
        {"path": f"{WA_TREE}/{WA_2}", "reason": "scrambled OCR"},
        {"path": f"{STREAM}/{MAIL}", "reason": "re-run"},
        {"path": f"{WEB_TREE}/{PAGE}", "reason": ""},
        {"path": f"{CLUB_TREE}/{CLUB}", "reason": "stays"},
    ]
    assert run.mail.relations_rewritten == 1 and run.relations_rewritten == 2
    assert run.mail.reanalyze_rewritten == 1 and run.reanalyze_rewritten == 3
    text = format_run(run, dry_run=False)
    assert "relations.json keys rewritten 3" in text
    assert "reanalyze.json entries rewritten 4" in text


def test_a_second_run_says_there_is_nothing_to_nest(tmp_path):
    """id: ADR-0012"""
    settings = old_archive(tmp_path)
    nest_archive(settings)
    # What the operator settles by hand.
    shutil.rmtree(settings.output_dir / Path(MYSTERY).parent)
    shutil.rmtree(settings.output_dir / "chat")
    before = listing(tmp_path)

    run = nest_archive(settings)
    text = format_run(run, dry_run=False)

    assert text.startswith("Nothing to nest.")
    assert not run.moved and not run.mail.moved and not run.indexed
    assert listing(tmp_path) == before


def test_a_run_that_only_names_says_so(tmp_path):
    """id: ADR-0012"""
    settings = old_archive(tmp_path)
    nest_archive(settings)

    text = format_run(nest_archive(settings, dry_run=True), dry_run=True)

    assert text.startswith(
        "Nothing to nest that can be moved; what is named or under chat/ below stays"
    )
    assert f"  {MYSTERY}" in text
    assert f"  {CLUB_TREE}/  Club#fpC  1 unit(s)" in text
    assert "0 unit(s) would move in from the archive root" in text


def test_a_destination_that_already_exists_is_named_and_neither_copy_moves(tmp_path):
    """id: ADR-0012"""
    settings = old_archive(tmp_path)
    taken = settings.output_dir / TG_TREE / TG
    taken.mkdir(parents=True)
    (taken / "already-here.txt").write_text("do not touch", encoding="utf-8")

    plan = plan_sources(settings.output_dir)
    nest_archive(settings)

    assert (TG,) in [group.units for group in plan.named]
    assert (settings.output_dir / TG / UNIT_METADATA_FILENAME).is_file()
    assert (taken / "already-here.txt").read_text(encoding="utf-8") == "do not touch"
    assert not (taken / UNIT_METADATA_FILENAME).exists()


# ── Deciding a platform ────────────────────────────────────────────────────


def test_a_platform_needs_evidence_and_absence_of_a_field_is_none(tmp_path):
    """Units written before wave 19 carry no message_id at all, Telegram ones
    included, so a missing field must not read as WhatsApp's empty one.

    id: ADR-0012
    """
    gone = "/no/longer/here"
    assert chat_platform([chat("A", "f", None, gone)])[0] is None
    assert chat_platform([chat("A", "f", "", gone)])[0] == "whatsapp"
    assert chat_platform([chat("A", "f", "chat:k:message1", gone)])[0] == "telegram"
    assert (
        chat_platform([chat("A", "f", None, gone, platform="Telegram")])[0]
        == "telegram"
    )


def test_the_export_on_disk_says_nothing_by_its_shape_alone(tmp_path):
    """Whether the export at ``source_path`` is this conversation takes its
    fingerprint (``nest_chat``), so the metadata-only rule never reads it.

    id: ADR-0012
    """
    whatsapp, telegram = exports(tmp_path)
    assert chat_platform([chat("A", "f", None, whatsapp)])[0] is None
    assert chat_platform([chat("A", "f", None, whatsapp / "_chat.txt")])[0] is None
    assert chat_platform([chat("A", "f", None, telegram)])[0] is None
    assert chat_platform([chat("A", "f", "", telegram)])[0] == "whatsapp"


def test_a_relative_source_path_says_nothing(tmp_path, monkeypatch):
    """It is relative to wherever the import ran, not to where nest runs.

    id: ADR-0012
    """
    exports(tmp_path)
    monkeypatch.chdir(tmp_path)
    platform, why = chat_platform([chat("A", "f", None, "exports/Anna_Müller")])
    assert platform is None
    assert "nothing says whether it is WhatsApp or Telegram" in why


def test_one_unit_that_disagrees_holds_back_its_whole_conversation(tmp_path):
    """id: ADR-0012"""
    archive = tmp_path / "archive"
    write_unit(archive, WA_1, chat("Anna_Müller", "fpA", "", "/gone"))
    write_unit(archive, WA_2, chat("Anna_Müller", "fpA", "chat:k:message3", "/gone"))

    plan = plan_sources(archive)

    assert sorted(item.move.new for item in plan.moves) == [
        f"chat/Anna-Müller/{WA_1}",
        f"chat/Anna-Müller/{WA_2}",
    ], "the whole conversation goes to chat/, neither unit to a platform"
    assert plan.named == []
    (entry,) = plan.unsettled
    assert (entry.units, entry.arriving) == (2, (WA_1, WA_2))


def test_two_conversations_sharing_a_name_are_decided_apart(tmp_path):
    """Grouped by name and fingerprint: one export's evidence does not decide another's.

    id: ADR-0012
    """
    archive = tmp_path / "archive"
    write_unit(archive, WA_1, chat("Anna_Müller", "fpA", "", "/gone"))
    write_unit(
        archive, WA_2, chat("Anna_Müller", "fpOther", "chat:k:message3", "/gone")
    )

    plan = plan_sources(archive)

    assert sorted(item.move.new for item in plan.moves) == [
        f"telegram/Anna-Müller/{WA_2}",
        f"{WA_TREE}/{WA_1}",
    ]


def test_a_chat_with_no_conversation_is_named(tmp_path):
    """id: ADR-0012"""
    archive = tmp_path / "archive"
    write_unit(archive, WA_1, chat("", "fpA", "", "/gone", platform="whatsapp"))

    plan = plan_sources(archive)

    assert plan.moves == []
    assert "records no conversation" in plan.named[0].why


def test_a_document_with_no_source_path_files_under_the_fallback(tmp_path):
    """id: ADR-0012"""
    archive = tmp_path / "archive"
    write_unit(archive, LETTER, {"kind": "document", "title": "Letter"})

    (item,) = plan_sources(archive).moves

    assert item.move.new == f"files/import/{LETTER}"
    assert item.why == "imported with no source directory recorded"


# ── The guard ──────────────────────────────────────────────────────────────


def test_import_imap_refuses_while_a_source_move_is_pending_and_not_after_nest(
    tmp_path,
):
    """id: ADR-0012"""
    archive = tmp_path / "archive"
    write_unit(
        archive,
        LETTER,
        {"kind": "document", "source_path": "/home/someone/Scans/Letter"},
    )
    settings = PipelineSettings(output_dir=archive, imap=PRIMARY)

    with pytest.raises(RelocationRefused) as refused:
        refuse_relocating_existing_mail(settings)
    message = refused.value.message
    assert refused.value.code == 1
    assert f"    {FILES_TREE}/: 1 unit(s)" in message
    assert "corpus nest --dry-run" in message
    assert "would relocate the mail" not in message, "no mail is pending here"
    assert str(tmp_path) not in message

    nest_archive(settings)

    refuse_until_nested(settings)


def test_units_the_plan_only_names_do_not_block(tmp_path):
    """id: ADR-0012"""
    archive = tmp_path / "archive"
    write_unit(archive, MYSTERY, None)
    settings = PipelineSettings(output_dir=archive, imap=PRIMARY)

    refuse_until_nested(settings)
    reorganize_archive(settings, keep_layout=True)


def test_a_chat_bound_for_chat_blocks_until_nested_and_not_once_it_is_there(tmp_path):
    """Its evidence disagrees, so it goes to chat/: a move like any other until
    nest has made it. Under chat/ it records a platform its evidence contradicts,
    so nest keeps it there - and a unit nest keeps never blocks.

    id: ADR-0012
    """
    archive = tmp_path / "archive"
    write_unit(
        archive,
        CLUB,
        chat("Club", "fpC", "chat:def:message7", "/gone", platform="whatsapp"),
    )
    settings = PipelineSettings(output_dir=archive, imap=PRIMARY)

    with pytest.raises(RelocationRefused) as refused:
        refuse_until_nested(settings)
    assert f"    {CLUB_TREE}/: 1 unit(s)" in refused.value.message

    nest_archive(settings)

    assert (archive / CLUB_TREE / CLUB).is_dir()
    refuse_until_nested(settings)
    reorganize_archive(settings, keep_layout=True)


def test_the_guard_reads_only_units_at_the_archive_root_and_under_chat(
    tmp_path, monkeypatch
):
    """Every import runs it first, so a nested archive must cost it nothing
    beyond what is still unsettled.

    id: ADR-0012
    """
    settings = old_archive(tmp_path)
    nest_archive(settings)
    read: list[Path] = []
    original = ArchiveStorage.load_unit_metadata

    def spy(unit_dir, *, archive_root=None):
        read.append(Path(unit_dir))
        return original(unit_dir, archive_root=archive_root)

    monkeypatch.setattr(ArchiveStorage, "load_unit_metadata", staticmethod(spy))

    refuse_until_nested(settings)

    archive = settings.output_dir.resolve()
    assert read, "the named units at the root are read"
    assert {path.parent.parent for path in read} == {archive, archive / CLUB_TREE}
