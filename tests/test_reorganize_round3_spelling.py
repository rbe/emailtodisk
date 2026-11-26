"""Names with umlauts stay cheap to spell, and a failed move under an alias is forgotten.

A name that reads otherwise in NFC and NFD (a German subject with an umlaut)
used to be listed afresh on every move, so 5000 such units into one day folder
took about 50 times as long as at HEAD. The first such name now decides
whether this file system keeps names as given; only one that normalises keeps
paying for a listing per name. Separately, a failed move under a parent the
plan spells otherwise than disk (``Web/`` for ``web/``) used to leave the real
listing cached, so a later unit was recorded in the plan's spelling.
Case-insensitive and normalising file systems are simulated as in
``tests/test_reorganize_round2_spelling.py``.
"""

from __future__ import annotations

import os
from pathlib import Path
import unicodedata

import pytest

from email_to_disk.archive.reorganize import Move
from tests.test_reorganize_round2_spelling import fold, run

UMLAUT = unicodedata.normalize("NFC", "Rückfrage")


def counted_run(
    archive: Path, monkeypatch, *pairs: tuple[str, str]
) -> tuple[list[Move], list[Move], int]:
    """``run``, and how many directories it listed."""
    calls = []
    real_listdir = os.listdir

    def listdir(path=None):
        calls.append(path)
        return real_listdir(path)

    with monkeypatch.context() as patch:
        patch.setattr(os, "listdir", listdir)
        moved, collisions = run(archive, *pairs)
    return moved, collisions, len(calls)


def one_day(count: int, name: str = UMLAUT) -> list[tuple[str, str]]:
    units = [f"2020-01-05_{index:05d}_{name}" for index in range(count)]
    return [(f"2020-01/{unit}", f"2020-01-05/{unit}") for unit in units]


def test_umlaut_names_into_one_day_folder_are_listed_a_fixed_number_of_times(
    tmp_path, monkeypatch
):
    """On a file system that keeps names as given, the first umlaut name decides.

    id: ADR-0012
    """
    _, _, few = counted_run(tmp_path / "few", monkeypatch, *one_day(5))
    moved, collisions, many = counted_run(tmp_path / "many", monkeypatch, *one_day(80))

    assert len(moved) == 80 and not collisions
    assert [move.new for move in moved] == [new for _old, new in one_day(80)]
    assert many == few
    assert many <= 4


def test_a_normalising_file_system_still_has_every_umlaut_name_read_as_stored(
    tmp_path, monkeypatch
):
    """id: ADR-0012"""
    archive = tmp_path / "archive"
    for old, _new in one_day(4):
        (archive / old).mkdir(parents=True)  # the sources as given, before the folding
    fold(monkeypatch, store_as="NFD")

    moved, collisions = run(archive, *one_day(4))

    stored = unicodedata.normalize("NFD", UMLAUT)
    assert not collisions
    assert sorted(os.listdir(archive / "2020-01-05")) == [
        f"2020-01-05_{index:05d}_{stored}" for index in range(4)
    ]
    assert [move.new for move in moved] == [
        f"2020-01-05/2020-01-05_{index:05d}_{stored}" for index in range(4)
    ]


def test_a_name_given_in_nfd_does_not_decide_for_one_given_in_nfc(
    tmp_path, monkeypatch
):
    """A file system that stores NFD keeps an NFD name as given, and still decomposes NFC.

    id: ADR-0012
    """
    decomposed = unicodedata.normalize("NFD", "Jürgen")
    pairs = [
        ("2020-01/a", "2020-01-05/a"),
        ("2020-01/b", f"2020-01-05/{decomposed}"),
        ("2020-01/c", f"2020-01-05/{UMLAUT}_1"),
        ("2020-01/d", f"2020-01-05/{UMLAUT}_2"),
    ]
    fold(monkeypatch, store_as="NFD")
    archive = tmp_path / "archive"

    moved, collisions = run(archive, *pairs)

    stored = unicodedata.normalize("NFD", UMLAUT)
    assert not collisions
    assert [move.new for move in moved] == [
        "2020-01-05/a",
        f"2020-01-05/{decomposed}",
        f"2020-01-05/{stored}_1",
        f"2020-01-05/{stored}_2",
    ]
    for move in moved:
        assert Path(move.new).name in os.listdir(archive / "2020-01-05")


def test_a_name_kept_as_given_does_not_stop_a_later_one_folding_onto_it(
    tmp_path, monkeypatch
):
    """Deciding the file system keeps names never skips a name that folds onto one listed.

    id: ADR-0012
    """
    fold(monkeypatch)
    archive = tmp_path / "archive"
    upper = unicodedata.normalize("NFC", "Müller")

    moved, _ = run(
        archive,
        ("2024-03-01/u1", f"web/{upper}/2024-03-01/u1"),
        ("2024-03-02/u2", "web/Jürgen/2024-03-02/u2"),
        ("2024-03-03/u3", f"web/{upper.lower()}/2024-03-03/u3"),
    )

    assert sorted(os.listdir(archive / "web")) == sorted(["Jürgen", upper])
    assert [move.new for move in moved] == [
        f"web/{upper}/2024-03-01/u1",
        "web/Jürgen/2024-03-02/u2",
        f"web/{upper}/2024-03-03/u3",
    ]


def test_a_failed_move_under_a_parent_the_plan_spells_otherwise_is_listed_afresh(
    tmp_path, monkeypatch
):
    """``Web/Anna/u2`` fails after ``mkdir`` made ``web/Anna``; ``web/anna/u3`` lands in it.

    id: ADR-0012
    """
    fold(monkeypatch, fail_rename_into="u2")
    archive = tmp_path / "archive"

    moved, collisions = run(
        archive,
        ("2024-03-01/u1", "web/Bob/u1"),
        ("2024-03-02/u2", "Web/Anna/u2"),
        ("2024-03-03/u3", "web/anna/u3"),
    )

    assert [move.old for move in collisions] == ["2024-03-02/u2"]
    assert sorted(os.listdir(archive / "web")) == ["Anna", "Bob"]
    assert [move.new for move in moved] == ["web/Bob/u1", "web/Anna/u3"]
    for move in moved:
        assert (archive / move.new).is_dir()
        assert Path(move.new).name in os.listdir(archive / Path(move.new).parent)


def _decomposed_by_hfs(char: str) -> str:
    """HFS+ keeps U+2000-2FFF, U+F900-FAFF, U+2F800-2FAFF and what Unicode 3.2 did not decompose."""
    code = ord(char)
    if (
        0x2000 <= code <= 0x2FFF
        or 0xF900 <= code <= 0xFAFF
        or 0x2F800 <= code <= 0x2FAFF
    ):
        return char
    return unicodedata.ucd_3_2_0.normalize("NFD", char)


@pytest.mark.parametrize("kept", ["\u2260", "\u1b06"], ids=["not-equal", "balinese"])
def test_a_name_hfs_keeps_as_given_does_not_decide_for_its_form(
    tmp_path, monkeypatch, kept
):
    """HFS+ stores ``≠`` (U+2260) or Balinese ``ᬆ`` as given and still decomposes ``ü``.

    ``Kosten ≠ Angebot`` is NFC and lands on disk exactly; were that taken to
    mean NFC names are kept, ``Müller`` would be recorded composed while disk
    holds it decomposed. ``ᬆ`` decomposes since Unicode 4.1, after HFS+ froze
    its tables.

    id: ADR-0012
    """
    real_mkdir, real_rename = Path.mkdir, Path.rename

    def hfs(path: Path) -> Path:
        resolved = Path(path.anchor)
        for part in path.parts[1:]:
            listed = (
                {name.casefold(): name for name in os.listdir(resolved)}
                if resolved.is_dir()
                else {}
            )
            stored = "".join(_decomposed_by_hfs(char) for char in part)
            resolved = resolved / listed.get(stored.casefold(), stored)
        return resolved

    monkeypatch.setattr(
        Path, "mkdir", lambda self, *a, **k: real_mkdir(hfs(self), *a, **k)
    )
    monkeypatch.setattr(
        Path, "rename", lambda self, target: real_rename(hfs(self), hfs(Path(target)))
    )
    archive = tmp_path / "archive"
    mueller = unicodedata.normalize("NFC", "Müller")

    moved, collisions = run(
        archive,
        ("2020-01/a", "2020-01-05/a"),
        ("2020-01/b", f"2020-01-05/Kosten {kept} Angebot"),
        ("2020-01/c", f"2020-01-05/{mueller}"),
    )

    assert not collisions
    on_disk = os.listdir(archive / "2020-01-05")
    assert unicodedata.normalize("NFD", mueller) in on_disk
    for move in moved:
        assert Path(move.new).name in on_disk
