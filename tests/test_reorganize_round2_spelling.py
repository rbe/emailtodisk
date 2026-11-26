"""The on-disk spelling cache in ``apply_moves`` stays narrow and stays right.

``apply_moves`` records each moved unit under the spelling its path has on
disk, read from directory listings. Listing the archive root again for every
new period folder, or forgetting every listing whenever one period folder is
emptied, made a run quadratic in the number of periods (8.56 s against 1.67 s
for 15000 moves from 3000 folders). The cache now lists each directory once
and follows the run's own renames, removals and creations. These tests pin
that, and pin that a name this run made, or a failed move left behind, is
still read the way the file system stored it. Case-insensitive and normalising
file systems are simulated by patching ``Path.mkdir`` and ``Path.rename``, as
in ``tests/test_nest_moves_spelling.py``.
"""

from __future__ import annotations

import os
from pathlib import Path
import unicodedata

import pytest

from email_to_disk.archive.reorganize import Move, ReorganizePlan, apply_moves
from email_to_disk.archive.storage import ArchiveStorage
from tests.fixtures.filesystem import folds_case


def _folded(name: str) -> str:
    return unicodedata.normalize("NFC", name).casefold()


def onto_disk(path: Path, *, store_as: str) -> Path:
    """``path`` as a folding file system resolves it.

    Each component that matches an existing entry by NFC casefold is spelt as
    that entry; a new one is stored in the ``store_as`` normal form (``"NFD"``
    for an HFS+-like volume, ``"keep"`` to store it as given).
    """
    resolved = Path(path.anchor)
    for part in path.parts[1:]:
        try:
            match = {_folded(name): name for name in os.listdir(resolved)}.get(
                _folded(part)
            )
        except OSError:
            match = None
        if match is None:
            match = (
                part if store_as == "keep" else unicodedata.normalize(store_as, part)
            )
        resolved = resolved / match
    return resolved


def fold(
    monkeypatch, *, store_as: str = "keep", fail_rename_into: str | None = None
) -> None:
    """Make ``Path.mkdir`` and ``Path.rename`` behave as on a folding file system.

    ``fail_rename_into`` makes a rename whose target lies under that name fail
    after ``mkdir`` has made its parents, as a full disk or a permission would.
    """
    real_mkdir, real_rename = Path.mkdir, Path.rename

    def mkdir(self: Path, *args, **kwargs):
        return real_mkdir(onto_disk(self, store_as=store_as), *args, **kwargs)

    def rename(self: Path, target):
        if fail_rename_into is not None and fail_rename_into in Path(target).parts:
            raise PermissionError(13, "Permission denied", str(target))
        return real_rename(
            onto_disk(self, store_as=store_as),
            onto_disk(Path(target), store_as=store_as),
        )

    monkeypatch.setattr(Path, "mkdir", mkdir)
    monkeypatch.setattr(Path, "rename", rename)


def run(archive: Path, *pairs: tuple[str, str]) -> tuple[list[Move], list[Move]]:
    for old, _ in pairs:
        (archive / old).mkdir(parents=True, exist_ok=True)
    plan = ReorganizePlan(moves=[Move(old=old, new=new) for old, new in pairs])
    return apply_moves(ArchiveStorage(archive), plan)


def listings_for(tmp_path: Path, monkeypatch, periods: int) -> int:
    """How many directories ``apply_moves`` lists to move ``periods`` root folders' units."""
    archive = tmp_path / f"archive-{periods}"
    pairs = []
    for index in range(periods):
        period = f"2020-{index:05d}"
        for unit in range(2):
            relative = f"{period}/{period}_x_{unit}"
            pairs.append((relative, f"web/site/{relative}"))
    calls = []
    real_listdir = os.listdir

    def listdir(path=None):
        calls.append(path)
        return real_listdir(path)

    with monkeypatch.context() as patch:
        patch.setattr(os, "listdir", listdir)
        moved, collisions = run(archive, *pairs)
    assert len(moved) == 2 * periods and not collisions
    assert not any(archive.glob("2020-*")), (
        "every root period folder was emptied and removed"
    )
    return len(calls)


def test_listings_do_not_grow_with_the_number_of_period_folders(tmp_path, monkeypatch):
    """Each directory is listed once per run, however many periods are emptied.

    id: ADR-0012
    """
    few = listings_for(tmp_path, monkeypatch, 5)
    many = listings_for(tmp_path, monkeypatch, 60)

    assert many == few
    assert many <= 4


def test_a_name_this_run_made_still_catches_a_later_move_that_folds_onto_it(
    tmp_path, monkeypatch
):
    """id: ADR-0012"""
    fold(monkeypatch)
    archive = tmp_path / "archive"

    moved, _ = run(
        archive,
        ("2024-03-01/u1", "whatsapp/Anna/2024-03-01/u1"),
        ("2024-03-02/u2", "whatsapp/anna/2024-03-02/u2"),
    )

    assert os.listdir(archive / "whatsapp") == ["Anna"], (
        "the simulation folded the move"
    )
    assert [move.new for move in moved] == [
        "whatsapp/Anna/2024-03-01/u1",
        "whatsapp/Anna/2024-03-02/u2",
    ]


def test_an_exact_name_still_wins_over_one_this_run_made(tmp_path):
    """On a case-sensitive file system ``anna`` is made beside ``Anna``, not folded onto it.

    On one that folds case (APFS) the second move lands in the ``Anna`` this
    run made and is recorded so: on a real volume, what the simulated test
    above asserts.

    id: ADR-0012
    """
    folding = folds_case(tmp_path)
    archive = tmp_path / "archive"

    moved, _ = run(
        archive,
        ("2024-03-01/u1", "whatsapp/Anna/2024-03-01/u1"),
        ("2024-03-02/u2", "whatsapp/anna/2024-03-02/u2"),
    )

    if folding:
        assert os.listdir(archive / "whatsapp") == ["Anna"]
        assert [move.new for move in moved] == [
            "whatsapp/Anna/2024-03-01/u1",
            "whatsapp/Anna/2024-03-02/u2",
        ]
        return
    assert sorted(os.listdir(archive / "whatsapp")) == ["Anna", "anna"]
    assert [move.new for move in moved] == [
        "whatsapp/Anna/2024-03-01/u1",
        "whatsapp/anna/2024-03-02/u2",
    ]


def test_a_new_name_is_read_as_a_normalising_file_system_stored_it(
    tmp_path, monkeypatch
):
    """A name made after its parent was listed is not assumed to keep the plan's form.

    id: ADR-0012
    """
    fold(monkeypatch, store_as="NFD")
    archive = tmp_path / "archive"
    composed = unicodedata.normalize("NFC", "Anna-Müller")

    moved, _ = run(
        archive,
        ("2024-03-01/u1", "whatsapp/Bob/2024-03-01/u1"),
        ("2024-03-02/u2", f"whatsapp/{composed}/2024-03-02/u2"),
    )

    stored = unicodedata.normalize("NFD", composed)
    assert sorted(os.listdir(archive / "whatsapp")) == sorted(["Bob", stored])
    assert moved[1].new == f"whatsapp/{stored}/2024-03-02/u2"


def test_a_name_a_failed_move_left_behind_is_listed_afresh(tmp_path, monkeypatch):
    """A rename that fails after ``mkdir`` leaves a directory the cache never saw made.

    id: ADR-0012
    """
    fold(monkeypatch, fail_rename_into="u2")
    archive = tmp_path / "archive"

    moved, collisions = run(
        archive,
        ("2024-03-01/u1", "whatsapp/Bob/2024-03-01/u1"),
        ("2024-03-02/u2", "whatsapp/Anna/2024-03-02/u2"),
        ("2024-03-03/u3", "whatsapp/anna/2024-03-03/u3"),
    )

    assert [move.old for move in collisions] == ["2024-03-02/u2"]
    assert (archive / "2024-03-02/u2").is_dir(), (
        "the failed move left its source in place"
    )
    assert [move.new for move in moved] == [
        "whatsapp/Bob/2024-03-01/u1",
        "whatsapp/Anna/2024-03-03/u3",
    ]


@pytest.mark.parametrize("case_insensitive", [False, True], ids=["exact", "folding"])
def test_a_period_folder_emptied_and_made_again_is_spelt_as_made(
    tmp_path, monkeypatch, case_insensitive
):
    """Removing ``Anna`` drops it from the root's listing, so a later ``anna`` is new.

    id: ADR-0012
    """
    if case_insensitive:
        fold(monkeypatch)
    archive = tmp_path / "archive"

    moved, _ = run(
        archive,
        ("Anna/u1", "whatsapp/Anna/u1"),
        ("2024-03-02/u2", "anna/u2"),
    )

    assert sorted(os.listdir(archive)) == ["anna", "whatsapp"]
    assert [move.new for move in moved] == ["whatsapp/Anna/u1", "anna/u2"]
