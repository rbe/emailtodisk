"""``reanalyze.json``: a user-authored list of units to convert/summarise again."""

from __future__ import annotations

import json

import pytest

from email_to_disk.index.reanalyze import (
    REANALYZE_FILENAME,
    add_unit,
    list_units,
    load_document,
    remove_unit,
    rewrite_unit_paths,
    write_document,
)


def test_add_remove_and_dedupe():
    """id: ADR-0008"""
    document = add_unit(
        {"units": []}, "2024-01/2024-01-15_0930_a_1001", reason="ocr junk"
    )
    document = add_unit(document, "./2024-01/2024-01-15_0930_a_1001/", reason="ignored")
    document = add_unit(document, "2024-02-15_0930_b_1002")

    assert list_units(document) == [
        {"path": "2024-01/2024-01-15_0930_a_1001", "reason": "ocr junk"},
        {"path": "2024-02-15_0930_b_1002", "reason": ""},
    ]

    document = remove_unit(document, "2024-01/2024-01-15_0930_a_1001")
    assert [row["path"] for row in list_units(document)] == ["2024-02-15_0930_b_1002"]


def test_add_refuses_dotdot_and_absolute_paths():
    """id: ADR-0008"""
    empty = {"units": []}
    with pytest.raises(ValueError, match=r"\.\."):
        add_unit(empty, "../outside")
    with pytest.raises(ValueError, match=r"\.\."):
        add_unit(empty, "foo/../../etc")
    with pytest.raises(ValueError, match="archive-relative"):
        add_unit(empty, "/tmp/abs")


def test_write_then_load_round_trips(tmp_path):
    """id: ADR-0008"""
    path = tmp_path / REANALYZE_FILENAME
    document = add_unit({"units": []}, "nested/unit_dir", reason="scrambled")
    write_document(path, document)

    loaded = load_document(path)
    assert loaded is not None
    assert list_units(loaded) == [{"path": "nested/unit_dir", "reason": "scrambled"}]
    assert path.read_text(encoding="utf-8").endswith("\n")


def test_missing_file_is_empty_corrupt_is_none(tmp_path):
    """id: ADR-0008"""
    missing = tmp_path / REANALYZE_FILENAME
    assert load_document(missing) == {"units": []}

    missing.write_text("{not json", encoding="utf-8")
    assert load_document(missing) is None

    missing.write_text(json.dumps(["units"]), encoding="utf-8")
    assert load_document(missing) is None


def test_rewrite_unit_paths_follows_a_move_and_keeps_everything_else(tmp_path):
    """nest and reorganize move units; a queued redo must follow its unit.

    id: ADR-0008
    """
    path = tmp_path / REANALYZE_FILENAME
    path.write_text(
        json.dumps(
            {
                "note": "kept",
                "units": [
                    {"path": "2024-01-15/a_1", "reason": "ocr junk", "by": "me"},
                    {"path": "./2024-01-16/b_2/", "reason": ""},
                    {"path": "elsewhere/c_3", "reason": "untouched"},
                    "not an entry",
                ],
            }
        ),
        encoding="utf-8",
    )

    changed = rewrite_unit_paths(
        tmp_path,
        {
            "2024-01-15/a_1": "files/Scans/2024-01-15/a_1",
            "2024-01-16/b_2": "whatsapp/Anna/2024-01-16/b_2",
        },
    )

    assert changed == 2
    document = json.loads(path.read_text(encoding="utf-8"))
    assert document["note"] == "kept"
    assert document["units"] == [
        {"path": "files/Scans/2024-01-15/a_1", "reason": "ocr junk", "by": "me"},
        {"path": "whatsapp/Anna/2024-01-16/b_2", "reason": ""},
        {"path": "elsewhere/c_3", "reason": "untouched"},
        "not an entry",
    ]


def test_rewrite_unit_paths_writes_nothing_it_does_not_have_to(tmp_path, capsys):
    """id: ADR-0008"""
    path = tmp_path / REANALYZE_FILENAME
    assert rewrite_unit_paths(tmp_path, {"a/b_1": "c/a/b_1"}) == 0
    assert not path.exists(), "no file is created"

    path.write_text("{not json", encoding="utf-8")
    assert rewrite_unit_paths(tmp_path, {"a/b_1": "c/a/b_1"}) == 0
    assert path.read_text(encoding="utf-8") == "{not json"
    assert "still name their old folders" in capsys.readouterr().out

    path.write_text(json.dumps({"units": [{"path": "x/y_2"}]}), encoding="utf-8")
    stamp = path.stat().st_mtime_ns
    assert rewrite_unit_paths(tmp_path, {"a/b_1": "c/a/b_1"}) == 0
    assert path.stat().st_mtime_ns == stamp
