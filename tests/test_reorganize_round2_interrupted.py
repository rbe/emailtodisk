"""A reorganize stopped part-way still repoints what keys on the units that did move.

A re-run counts a unit already in its day folder as sharded and never moves it
again, so its ``relations.json`` keys and its ``reanalyze.json`` entry are
rewritten by the interrupted run's ``finally``. ``nest`` closed the same gap in
``tests/test_nest_moves_interrupted.py``; power loss mid-run is
``.move-journal.json``'s, tested in ``tests/test_m7b_move_journal.py``.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from email_to_disk.archive.reorganize import reorganize_archive
from email_to_disk.archive.units import UNIT_METADATA_FILENAME
from email_to_disk.index.reanalyze import REANALYZE_FILENAME

FIRST = "2024-01/2024-01-15_0930_Offer_7"
SECOND = "2024-01/2024-01-16_1000_Reply_8"
FIRST_DAY = "2024-01-15/2024-01-15_0930_Offer_7"
SECOND_DAY = "2024-01-16/2024-01-16_1000_Reply_8"


def month_archive(root: Path) -> Path:
    """Two units in the pre-14b month layout, one decided pair, both on the redo list."""
    for relative, uid in ((FIRST, 7), (SECOND, 8)):
        unit = root / relative
        unit.mkdir(parents=True)
        metadata = {
            "kind": "mail",
            "uid": uid,
            "subject": "s",
            "date": f"{unit.name[:10]}T09:30:00",
        }
        (unit / UNIT_METADATA_FILENAME).write_text(
            json.dumps(metadata), encoding="utf-8"
        )
        (unit / "email.eml").write_bytes(b"From: a@example.invalid\n\nbody\n")
    relation = {
        "from": f"{FIRST}#0",
        "to": f"{SECOND}#0",
        "answers": True,
        "reason": "the reply settles it",
        "model": "gemma4:12b",
        "decided_at": "2026-01-01T00:00:00",
        "from_kind": "request",
        "from_quote": "please",
        "to_kind": "payment",
        "to_quote": "done",
    }
    (root / "relations.json").write_text(
        json.dumps({"file_version": 1, "relations": [relation]}), encoding="utf-8"
    )
    (root / REANALYZE_FILENAME).write_text(
        json.dumps({"units": [{"path": FIRST}, {"path": SECOND}]}), encoding="utf-8"
    )
    return root


def relation_keys(archive: Path) -> list[tuple[str, str]]:
    stored = json.loads((archive / "relations.json").read_text(encoding="utf-8"))[
        "relations"
    ]
    return [(item["from"], item["to"]) for item in stored]


def reanalyze_paths(archive: Path) -> list[str]:
    stored = json.loads((archive / REANALYZE_FILENAME).read_text(encoding="utf-8"))[
        "units"
    ]
    return [item["path"] for item in stored]


@pytest.mark.parametrize(
    "error",
    [KeyboardInterrupt(), RuntimeError("disk said no")],
    ids=["Ctrl-C", "an exception"],
)
def test_an_interrupted_reorganize_still_repoints_the_unit_it_moved(
    tmp_path, monkeypatch, settings_for, error
):
    """id: ADR-0012"""
    archive = month_archive(tmp_path / "archive")
    settings = settings_for(archive)
    real = Path.rename
    calls = {"n": 0}

    def rename(self: Path, target):
        calls["n"] += 1
        if calls["n"] == 2:
            raise error
        return real(self, target)

    monkeypatch.setattr(Path, "rename", rename)
    with pytest.raises(type(error)):
        reorganize_archive(settings)
    monkeypatch.undo()

    assert (archive / FIRST_DAY).is_dir() and (archive / SECOND).is_dir()
    assert relation_keys(archive) == [(f"{FIRST_DAY}#0", f"{SECOND}#0")]
    assert reanalyze_paths(archive) == [FIRST_DAY, SECOND]

    # The re-run moves the rest, and every key ends at a folder that exists.
    stats = reorganize_archive(settings)
    assert [move.old for move in stats.moved] == [SECOND]
    assert relation_keys(archive) == [(f"{FIRST_DAY}#0", f"{SECOND_DAY}#0")]
    assert reanalyze_paths(archive) == [FIRST_DAY, SECOND_DAY]
    for path in reanalyze_paths(archive):
        assert (archive / path).is_dir()
