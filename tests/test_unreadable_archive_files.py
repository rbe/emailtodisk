"""A stored file that is not UTF-8 is refused by name, never raised as a traceback.

Every import runs ``refuse_until_nested`` first, and it reads each unit's
``unit_metadata.json``; one that is not UTF-8 raised ``UnicodeDecodeError``
(a ``ValueError``, not a ``JSONDecodeError``), so every import died. And
``import-chat`` reads back each stored burst of the conversation it imports;
a body it cannot read back would match nothing, so it refuses rather than
file a second copy beside it.

Synthetic archives only; no socket, no model.
"""

from __future__ import annotations

from datetime import datetime
import hashlib
from pathlib import Path

import pytest

from email_to_disk.acquire.chat.importer import run_chat_import
from email_to_disk.archive.nest_mail import RelocationRefused, refuse_until_nested
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.archive.units import BODY_FILENAME, UNIT_METADATA_FILENAME
from tests.fixtures.chat import write_chat_export
from tests.test_nest_review_chat_planning import daily

NOT_UTF8 = b'{"kind": "chat", "conversation": "\xff\xfe"}'
SPOILED = {
    "not utf-8": b"\xff\xfe\x00bad \xc3\x28 body\n",
    "no date": b"[2024-99-99 09:00] Anna: Tag 1 Nachricht 1\n",
}


def snapshot(root: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        digest.update(str(path.relative_to(root)).encode())
        if path.is_file():
            digest.update(path.read_bytes())
    return digest.hexdigest()


def test_metadata_that_is_not_utf8_reads_as_none_and_says_where(tmp_path, capsys):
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
    unit = tmp_path / under / "2024-03-01" / "2024-03-01_0900_Anna_c1"
    unit.mkdir(parents=True)
    (unit / UNIT_METADATA_FILENAME).write_bytes(NOT_UTF8)

    try:
        refuse_until_nested(settings_for(tmp_path))
    except RelocationRefused:
        pass  # a refusal is the guard's own answer; a traceback is not


@pytest.mark.parametrize("spoiled", sorted(SPOILED))
@pytest.mark.parametrize("dry_run", [False, True])
def test_import_chat_refuses_and_names_a_stored_burst_it_cannot_read(
    tmp_path, settings_for, capsys, spoiled, dry_run
):
    archive = tmp_path / "archive"
    export = write_chat_export(
        tmp_path / "export" / "Anna", daily("Anna", "whatsapp", datetime(2024, 3, 12, 9), 3)
    )
    first = run_chat_import(settings_for(archive), export)
    body = archive / first.created[0] / BODY_FILENAME
    body.write_bytes(SPOILED[spoiled])
    before = snapshot(archive)
    capsys.readouterr()

    report = run_chat_import(settings_for(archive), export, dry_run=dry_run)

    out = capsys.readouterr().out
    assert f"Not imported: {first.created[0]}/{BODY_FILENAME} cannot be read back" in out
    assert str(archive) not in out
    assert not report.created
    assert snapshot(archive) == before
