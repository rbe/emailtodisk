"""A stored file that is not UTF-8 is skipped or refused by name, never raised as a traceback.

Every import runs ``refuse_until_nested`` first, and it reads each unit's
``unit_metadata.json``; one that is not UTF-8 raised ``UnicodeDecodeError``
(a ``ValueError``, not a ``JSONDecodeError``), so every import died. The
legacy ``export_state.json``, ``relations.json`` and ``reanalyze.json`` had
the same gap; the last two are rewritten in the ``finally`` of ``nest``, so a
bad ``relations.json`` stopped the ``reanalyze.json`` rewrite after the moves.

``import-chat`` reads back each stored burst of the conversation it imports.
A body that is not UTF-8 would match nothing, so it refuses rather than file a
second copy beside it. A line shaped like a message whose stamp is no date is
not damage: it is a line someone pasted into a message, and it is read as text.

Synthetic archives only; no socket, no model.
"""

from __future__ import annotations

from datetime import datetime
import hashlib
from pathlib import Path

import pytest

from email_to_disk.acquire.chat.importer import messages_from_body, run_chat_import
from email_to_disk.archive.nest import nest_archive
from email_to_disk.archive.nest_mail import (
    RelocationRefused,
    recorded_stream,
    refuse_until_nested,
)
from email_to_disk.archive.storage import ArchiveStorage, ExportState
from email_to_disk.archive.units import BODY_FILENAME, UNIT_METADATA_FILENAME
from email_to_disk.index.adjudicate import read_verdicts
from email_to_disk.index.disputes import DISPUTES_FILENAME, load_disputes_document
from email_to_disk.index.people import MANUAL_PEOPLE_FILENAME
from email_to_disk.index.people_draft import load_people_document
from email_to_disk.index.reanalyze import REANALYZE_FILENAME, load_document
from email_to_disk.index.saved_queries import load_queries_document
from email_to_disk.settings import PipelineSettings
from tests.fixtures.chat import ChatExportSpec, ChatLine, write_chat_export
from tests.test_nest_moves_interrupted import (
    TREE,
    WA_1,
    WA_2,
    chat_archive,
    reanalyze_paths,
)
from tests.test_nest_review_chat_planning import daily

NOT_UTF8 = b'{"kind": "chat", "conversation": "\xff\xfe"}'
NOT_UTF8_BODY = b"\xff\xfe\x00bad \xc3\x28 body\n"
PASTED = "[2024-02-30 10:00] Bob: aus dem Log"


def snapshot(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        digest.update(str(path.relative_to(root)).encode())
        if path.is_file():
            digest.update(path.read_bytes())
    return digest.hexdigest()


def test_metadata_that_is_not_utf8_reads_as_none_and_says_where(tmp_path, capsys):
    """id: ADR-0012"""
    unit = tmp_path / "files" / "Scans" / "2024-03-01" / "2024-03-01_0900_Brief_i1"
    unit.mkdir(parents=True)
    (unit / UNIT_METADATA_FILENAME).write_bytes(NOT_UTF8)

    assert ArchiveStorage.load_unit_metadata(unit, archive_root=tmp_path) is None
    assert (
        f"files/Scans/2024-03-01/2024-03-01_0900_Brief_i1/{UNIT_METADATA_FILENAME}"
        in capsys.readouterr().out
    )


@pytest.mark.parametrize("under", ["", "chat/Anna", "whatsapp/Anna"])
def test_the_guard_reads_past_metadata_that_is_not_utf8(tmp_path, settings_for, under):
    """id: ADR-0012"""
    unit = tmp_path / under / "2024-03-01" / "2024-03-01_0900_Anna_c1"
    unit.mkdir(parents=True)
    (unit / UNIT_METADATA_FILENAME).write_bytes(NOT_UTF8)

    try:
        refuse_until_nested(settings_for(tmp_path))
    except RelocationRefused:
        pass  # a refusal is the guard's own answer; a traceback is not


def test_a_legacy_export_state_that_is_not_utf8_reads_as_empty(tmp_path, capsys):
    """id: ADR-0012"""
    (tmp_path / "export_state.json").write_bytes(b'{"server": "\xff"}')

    assert ArchiveStorage(tmp_path).load_export_state() == ExportState()
    assert "Warning: failed to parse export_state.json" in capsys.readouterr().out
    assert recorded_stream(tmp_path) is None


def test_relations_and_reanalyze_that_are_not_utf8_read_as_unusable(tmp_path):
    """id: ADR-0012"""
    (tmp_path / "relations.json").write_bytes(b'{"relations": [], "x": "\xff"}')
    (tmp_path / REANALYZE_FILENAME).write_bytes(b'{"units": [], "x": "\xff"}')

    assert read_verdicts(tmp_path) == {}
    assert load_document(tmp_path / REANALYZE_FILENAME) is None


def test_people_disputes_and_queries_that_are_not_utf8_read_as_unusable(tmp_path):
    """id: ADR-0012"""
    people = tmp_path / MANUAL_PEOPLE_FILENAME
    disputes = tmp_path / DISPUTES_FILENAME
    queries = tmp_path / "queries.json"
    for path in (people, disputes, queries):
        path.write_bytes(b'{"x": "\xff"}')

    assert load_people_document(people) is None
    assert load_disputes_document(disputes) is None
    assert load_queries_document(queries) is None


def test_nest_still_repoints_reanalyze_when_relations_is_not_utf8(tmp_path):
    """id: ADR-0012"""
    archive = chat_archive(tmp_path)
    spoiled = b'{"relations": [], "x": "\xff"}'
    (archive / "relations.json").write_bytes(spoiled)

    nest_archive(PipelineSettings(output_dir=archive))

    assert reanalyze_paths(archive) == [f"{TREE}/{WA_1}", f"{TREE}/{WA_2}"]
    assert (archive / "relations.json").read_bytes() == spoiled


@pytest.mark.parametrize("dry_run", [False, True])
def test_import_chat_refuses_and_names_a_stored_burst_that_is_not_utf8(
    tmp_path, settings_for, capsys, dry_run
):
    """id: ADR-0012"""
    archive = tmp_path / "archive"
    export = write_chat_export(
        tmp_path / "export" / "Anna",
        daily("Anna", "whatsapp", datetime(2024, 3, 12, 9), 3),
    )
    first = run_chat_import(settings_for(archive), export)
    (archive / first.created[0] / BODY_FILENAME).write_bytes(NOT_UTF8_BODY)
    before = snapshot(archive)
    capsys.readouterr()

    report = run_chat_import(settings_for(archive), export, dry_run=dry_run)

    out = capsys.readouterr().out
    assert (
        f"Not imported: {first.created[0]}/{BODY_FILENAME} cannot be read back" in out
    )
    assert str(archive) not in out
    assert not report.created
    assert snapshot(archive) == before


def test_a_pasted_line_whose_stamp_is_no_date_is_text():
    """id: ADR-0012"""
    body = f"# Anna\n\n[2024-03-12 09:00] Anna: schau\n{PASTED}\n[2024-03-12 09:01] Ralf: ok\n"

    messages = messages_from_body(body)

    assert [(m.sender, m.text) for m in messages] == [
        ("Anna", f"schau\n{PASTED}"),
        ("Ralf", "ok"),
    ]


@pytest.mark.parametrize("refresh", [False, True])
def test_a_conversation_holding_a_pasted_line_imports_again(
    tmp_path, settings_for, capsys, refresh
):
    """Its own body reads back, so a re-import pairs every burst and refuses none.

    id: ADR-0012
    """
    base = daily("Anna", "whatsapp", datetime(2024, 3, 12, 9), 3)
    lines = list(base.lines)
    lines[1] = ChatLine(lines[1].sent_at, lines[1].sender, f"{lines[1].text}\n{PASTED}")
    export = write_chat_export(
        tmp_path / "export" / "Anna",
        ChatExportSpec(name="Anna", kind="whatsapp", lines=tuple(lines)),
    )
    archive = tmp_path / "archive"
    first = run_chat_import(settings_for(archive), export)
    assert PASTED in (archive / first.created[0] / BODY_FILENAME).read_text(
        encoding="utf-8"
    )
    capsys.readouterr()

    again = run_chat_import(settings_for(archive), export, refresh=refresh)

    out = capsys.readouterr().out
    assert "Not imported" not in out and "Refusing" not in out
    assert not again.created
    assert again.unmatched == 0
