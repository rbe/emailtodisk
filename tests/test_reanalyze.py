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
    write_document,
)


def test_add_remove_and_dedupe():
    document = add_unit({"units": []}, "2024-01/2024-01-15_0930_a_1001", reason="ocr junk")
    document = add_unit(document, "./2024-01/2024-01-15_0930_a_1001/", reason="ignored")
    document = add_unit(document, "2024-02-15_0930_b_1002")

    assert list_units(document) == [
        {"path": "2024-01/2024-01-15_0930_a_1001", "reason": "ocr junk"},
        {"path": "2024-02-15_0930_b_1002", "reason": ""},
    ]

    document = remove_unit(document, "2024-01/2024-01-15_0930_a_1001")
    assert [row["path"] for row in list_units(document)] == ["2024-02-15_0930_b_1002"]


def test_add_refuses_dotdot_and_absolute_paths():
    empty = {"units": []}
    with pytest.raises(ValueError, match=r"\.\."):
        add_unit(empty, "../outside")
    with pytest.raises(ValueError, match=r"\.\."):
        add_unit(empty, "foo/../../etc")
    with pytest.raises(ValueError, match="archive-relative"):
        add_unit(empty, "/tmp/abs")


def test_write_then_load_round_trips(tmp_path):
    path = tmp_path / REANALYZE_FILENAME
    document = add_unit({"units": []}, "nested/unit_dir", reason="scrambled")
    write_document(path, document)

    loaded = load_document(path)
    assert loaded is not None
    assert list_units(loaded) == [{"path": "nested/unit_dir", "reason": "scrambled"}]
    assert path.read_text(encoding="utf-8").endswith("\n")


def test_missing_file_is_empty_corrupt_is_none(tmp_path):
    missing = tmp_path / REANALYZE_FILENAME
    assert load_document(missing) == {"units": []}

    missing.write_text("{not json", encoding="utf-8")
    assert load_document(missing) is None

    missing.write_text(json.dumps(["units"]), encoding="utf-8")
    assert load_document(missing) is None
