"""An imported Markdown input that is not UTF-8 is read, not stripped (bug 138).

``analysable_inputs`` read an input ``.md`` as UTF-8 and dropped every byte
that was not, in silence. Decided 17 November, option (a): it reads through
``archive/text_decoding.py`` as a ``.txt`` attachment does in ``convert``, and
the run says what it did. ``message_body.txt`` stays UTF-8 on purpose: the
pipeline writes it itself.
"""

from __future__ import annotations

import json

import pytest

from email_to_disk.archive import storage as storage_module
from email_to_disk.archive.storage import (
    BODY_FILENAME,
    ArchiveStorage,
    analysable_inputs,
)

TEXT = "Größe: 12 €, fällig am 3. März"


@pytest.fixture(autouse=True)
def _fresh_notices(monkeypatch):
    monkeypatch.setattr(storage_module, "_DECODING_SAID", set(), raising=False)


def _unit(root, files: dict[str, bytes], documents=None):
    unit = root / "2024" / "2024-03-01_0900_notes_d1"
    unit.mkdir(parents=True)
    for name, data in files.items():
        (unit / name).write_bytes(data)
    metadata = {
        "kind": "directory",
        "documents": documents if documents is not None else list(files),
    }
    (unit / "unit_metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
    return unit


def test_a_cp1252_markdown_input_reads_exactly_and_says_so(tmp_path, capsys):
    """id: ADR-0006"""
    unit = _unit(tmp_path, {"Notizen.md": TEXT.encode("cp1252")})

    loaded = ArchiveStorage(
        tmp_path, zone="Europe/Berlin", archive_root=tmp_path
    ).load_unit(unit)

    assert loaded is not None
    assert loaded.documents == {"Notizen.md": TEXT}
    out = capsys.readouterr().out
    assert "2024/2024-03-01_0900_notes_d1/Notizen.md" in out
    assert "cp1252" in out
    assert str(tmp_path) not in out, "the path is shown relative to the archive"


def test_the_notice_is_said_once_per_file_not_on_every_load(tmp_path, capsys):
    """id: ADR-0006"""
    unit = _unit(tmp_path, {"Notizen.md": TEXT.encode("cp1252")})
    store = ArchiveStorage(tmp_path, zone="Europe/Berlin", archive_root=tmp_path)

    store.load_unit(unit)
    store.load_unit(unit)
    list(analysable_inputs(unit, metadata={"documents": ["Notizen.md"]}))

    assert capsys.readouterr().out.count("Notizen.md") == 1


def test_a_utf8_markdown_reads_as_before_and_says_nothing(tmp_path, capsys):
    """id: ADR-0006"""
    unit = _unit(tmp_path, {"Notizen.md": TEXT.encode("utf-8")})

    assert dict(analysable_inputs(unit)) == {"Notizen.md": TEXT}
    assert capsys.readouterr().out == ""


def test_a_utf8_bom_is_utf8_and_says_nothing(tmp_path, capsys):
    """id: ADR-0006"""
    unit = _unit(tmp_path, {"Notizen.md": b"\xef\xbb\xbf" + TEXT.encode("utf-8")})

    assert dict(analysable_inputs(unit)) == {"Notizen.md": TEXT}
    assert capsys.readouterr().out == ""


def test_the_body_stays_utf8_and_drops_what_is_not(tmp_path, capsys):
    """The pipeline writes ``message_body.txt`` itself, always as UTF-8.

    id: ADR-0006
    """
    unit = _unit(
        tmp_path, {BODY_FILENAME: "ok ".encode() + "ä".encode("cp1252")}, documents=[]
    )

    assert dict(analysable_inputs(unit)) == {BODY_FILENAME: "ok "}
    assert capsys.readouterr().out == ""
