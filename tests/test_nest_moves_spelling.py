"""A moved unit is recorded under the spelling its path has on disk.

On a case-insensitive (macOS APFS) or normalising file system, a move planned
into ``whatsapp/anna/`` lands in an existing ``whatsapp/Anna/``. ``relations.json``
and ``reanalyze.json`` are matched by exact string against paths read from disk,
so they must name ``Anna``. The file system these tests run on is
case-sensitive, so the folding is simulated by patching ``Path.mkdir`` and
``Path.rename`` to resolve each component onto an existing entry, as such a file
system would.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import unicodedata

import pytest

from email_to_disk.archive.reorganize import (
    Move,
    ReorganizePlan,
    apply_moves,
    rewrite_reanalyze_paths,
    rewrite_relation_keys,
)
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.index.reanalyze import REANALYZE_FILENAME
from tests.fixtures.filesystem import folds_case

UNIT = "2024-03-02_0900_Anna-1-1_wa2"
OLD = f"2024-03-02/{UNIT}"
OTHER = "2024-01-01/2024-01-01_0800_Other-1-1_wa1"


def _folded(name: str) -> str:
    return unicodedata.normalize("NFC", name).casefold()


def onto_disk(path: Path) -> Path:
    """``path`` with each component that matches an existing entry by NFC casefold spelt as that entry."""
    resolved = Path(path.anchor)
    for part in path.parts[1:]:
        try:
            match = {_folded(name): name for name in os.listdir(resolved)}.get(
                _folded(part), part
            )
        except OSError:
            match = part
        resolved = resolved / match
    return resolved


@pytest.fixture
def folding_file_system(monkeypatch):
    real_mkdir, real_rename = Path.mkdir, Path.rename

    def mkdir(self: Path, *args, **kwargs):
        return real_mkdir(onto_disk(self), *args, **kwargs)

    def rename(self: Path, target):
        return real_rename(onto_disk(self), onto_disk(Path(target)))

    monkeypatch.setattr(Path, "mkdir", mkdir)
    monkeypatch.setattr(Path, "rename", rename)


def archive_with(tmp_path: Path, existing: str) -> Path:
    """An archive where ``whatsapp/<existing>/`` already holds a conversation, and one unit at the root."""
    archive = tmp_path / "archive"
    (archive / "whatsapp" / existing / OTHER).mkdir(parents=True)
    (archive / OLD).mkdir(parents=True)
    return archive


def move_into(archive: Path, planned: str) -> list[Move]:
    storage = ArchiveStorage(archive)
    plan = ReorganizePlan(moves=[Move(old=OLD, new=f"whatsapp/{planned}/{OLD}")])
    moved, collisions = apply_moves(storage, plan)
    assert not collisions
    return moved


@pytest.mark.parametrize(
    ("existing", "planned"),
    [
        ("Anna", "anna"),
        (
            unicodedata.normalize("NFD", "Anna-Müller"),
            unicodedata.normalize("NFC", "Anna-Müller"),
        ),
    ],
    ids=["differs only by case", "differs only by NFC/NFD"],
)
def test_a_move_folded_onto_an_existing_tree_records_the_spelling_on_disk(
    tmp_path, folding_file_system, existing, planned
):
    """id: ADR-0012"""
    archive = archive_with(tmp_path, existing)
    (archive / "relations.json").write_text(
        json.dumps(
            {
                "file_version": 1,
                "relations": [
                    {
                        "from": f"{OLD}#0",
                        "to": f"whatsapp/{existing}/{OTHER}#0",
                        "answers": True,
                        "reason": "r",
                        "model": "m",
                        "decided_at": "2026-01-01T00:00:00",
                        "from_kind": "request",
                        "from_quote": "q",
                        "to_kind": "payment",
                        "to_quote": "q",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    (archive / REANALYZE_FILENAME).write_text(
        json.dumps({"units": [{"path": OLD}]}), encoding="utf-8"
    )

    moved = move_into(archive, planned)

    on_disk = f"whatsapp/{existing}/{OLD}"
    assert os.listdir(archive / "whatsapp") == [existing], (
        "the simulation folded the move"
    )
    assert moved == [Move(old=OLD, new=on_disk)]
    rewrite_relation_keys(archive, moved)
    rewrite_reanalyze_paths(archive, moved)
    stored = json.loads((archive / "relations.json").read_text(encoding="utf-8"))[
        "relations"
    ][0]
    assert stored["from"] == f"{on_disk}#0"
    units = json.loads((archive / REANALYZE_FILENAME).read_text(encoding="utf-8"))[
        "units"
    ]
    assert units == [{"path": on_disk}]


def test_an_exact_name_wins_over_one_that_only_folds_to_it(tmp_path):
    """On a case-sensitive file system ``anna`` is its own directory beside ``Anna``.

    On one that folds case (APFS, HFS+ as macOS formats them) there is one
    directory, and the move is recorded under the spelling it has on disk: on a
    real volume, what ``folding_file_system`` simulates above.

    id: ADR-0012
    """
    folding = folds_case(tmp_path)
    archive = archive_with(tmp_path, "Anna")

    moved = move_into(archive, "anna")

    if folding:
        assert os.listdir(archive / "whatsapp") == ["Anna"]
        assert moved == [Move(old=OLD, new=f"whatsapp/Anna/{OLD}")]
        return
    assert sorted(os.listdir(archive / "whatsapp")) == ["Anna", "anna"]
    assert moved == [Move(old=OLD, new=f"whatsapp/anna/{OLD}")]
