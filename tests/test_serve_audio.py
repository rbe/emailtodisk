"""Audio in the workshop: the kind a voice message gets, and byte ranges for the player."""

from __future__ import annotations

import pytest

from email_to_disk.analysis.schema import Participant
from email_to_disk.index.unit_view import _file_kind, unit_file
from email_to_disk.serve.http import dispatch, response_headers
from tests.test_index_query import event, unit
from tests.test_serve import _req

UNIT = "2024-01-15_0930_a_1001"
DATA = bytes(range(256)) * 4  # 1024 bytes, every offset distinguishable


@pytest.mark.parametrize(
    "name",
    [
        "a.ogg",
        "a.oga",
        "a.opus",
        "a.m4a",
        "a.MP3",
        "a.wav",
        "a.aac",
        "a.flac",
        "a.amr",
        "a.caf",
    ],
)
def test_audio_files_have_the_audio_kind(name):
    """id: ADR-0009"""
    assert _file_kind(name, "attachment") == "audio"


def test_a_sidecar_of_audio_is_not_audio():
    """id: ADR-0009"""
    assert _file_kind("a.ogg.md", "sidecar") == "sidecar"


@pytest.mark.parametrize(
    ("name", "mime"),
    [
        ("a.ogg", "audio/ogg"),
        ("a.oga", "audio/ogg"),
        ("a.opus", "audio/ogg"),
        ("a.m4a", "audio/mp4"),
        ("a.mp3", "audio/mpeg"),
        ("a.wav", "audio/wav"),
        ("a.aac", "audio/aac"),
        ("a.flac", "audio/flac"),
        ("a.amr", "audio/amr"),
        ("a.caf", "audio/x-caf"),
    ],
)
def test_audio_suffixes_map_to_explicit_types(tmp_path, name, mime):
    """id: ADR-0009"""
    folder = unit(
        tmp_path, UNIT, [Participant("Anna", "anna@example.test", "sender")], [event()]
    )
    (folder / name).write_bytes(DATA)
    assert unit_file(tmp_path, f"{UNIT}/{name}")["content_type"] == mime


def _get(tmp_path, range_header=None, name="v.ogg"):
    headers = {"Range": range_header} if range_header is not None else None
    return dispatch(
        tmp_path, _req("GET", f"/api/file?path={UNIT}/{name}", headers=headers)
    )


@pytest.fixture
def served_dir(tmp_path):
    folder = unit(
        tmp_path, UNIT, [Participant("Anna", "anna@example.test", "sender")], [event()]
    )
    (folder / "v.ogg").write_bytes(DATA)
    return tmp_path


def test_a_whole_file_says_it_accepts_ranges(served_dir):
    """id: ADR-0009"""
    served = _get(served_dir)
    assert served.status == 200 and served.body == DATA
    assert served.extra_headers["Accept-Ranges"] == "bytes"
    assert served.content_type == "audio/ogg"


@pytest.mark.parametrize(
    ("header", "start", "end"),
    [
        ("bytes=10-19", 10, 19),
        ("bytes=1000-", 1000, 1023),
        ("bytes=-24", 1000, 1023),
        ("bytes=1000-5000", 1000, 1023),
        ("bytes=-5000", 0, 1023),
        (" bytes = 0-0 ", 0, 0),
    ],
)
def test_a_single_range_answers_206(served_dir, header, start, end):
    """id: ADR-0009"""
    served = _get(served_dir, header)
    assert served.status == 206
    assert served.body == DATA[start : end + 1]
    assert served.content_type == "audio/ogg"
    assert served.extra_headers["Content-Range"] == f"bytes {start}-{end}/1024"
    assert served.extra_headers["Accept-Ranges"] == "bytes"
    sent = dict(response_headers(served))
    assert sent["Content-Security-Policy"] and sent["Content-Range"]


@pytest.mark.parametrize("header", ["bytes=1024-", "bytes=2000-3000", "bytes=-0"])
def test_an_unsatisfiable_range_answers_416(served_dir, header):
    """id: ADR-0009"""
    served = _get(served_dir, header)
    assert served.status == 416
    assert served.extra_headers["Content-Range"] == "bytes */1024"
    assert served.body == b"" and served.content_type == "audio/ogg"
    sent = dict(response_headers(served))
    assert sent["Content-Security-Policy"] and sent["Cache-Control"] == "no-store"
    assert sent["X-Content-Type-Options"] == "nosniff"


@pytest.mark.parametrize(
    "header",
    ["bytes=0-1,5-6", "bytes=abc", "bytes=5-2", "items=0-5", "bytes=", "bytes=--3", ""],
)
def test_a_malformed_or_multiple_range_is_no_range(served_dir, header):
    """id: ADR-0009"""
    served = _get(served_dir, header)
    assert served.status == 200
    assert served.body == DATA


def test_a_range_does_not_read_the_whole_file(served_dir, monkeypatch):
    """id: ADR-0009"""
    from pathlib import Path

    def refuse(self):
        raise AssertionError("read_bytes on a ranged request")

    monkeypatch.setattr(Path, "read_bytes", refuse)
    assert _get(served_dir, "bytes=0-9").status == 206


def test_a_range_cannot_leave_the_unit(served_dir):
    """id: ADR-0009"""
    (served_dir / "outside.ogg").write_bytes(DATA)
    served = dispatch(
        served_dir,
        _req("GET", "/api/file?path=../outside.ogg", headers={"Range": "bytes=0-9"}),
    )
    assert served.status == 400


@pytest.mark.parametrize(
    "header",
    [
        "bytes=" + "1" * 5000 + "-",
        "bytes=-" + "9" * 5000,
        "bytes=0-" + "9" * 5000,
        "bytes=\u0663-\u0664",
        "bytes=1-2\u00a0",
        "\u00a0bytes=1-2",
    ],
)
def test_an_overlong_or_non_ascii_range_is_no_range_and_never_a_500(served_dir, header):
    """id: ADR-0009"""
    served = _get(served_dir, header)
    assert served.status == 200
    assert served.body == DATA


def test_tab_is_allowed_whitespace_in_a_range(served_dir):
    """id: ADR-0009"""
    assert _get(served_dir, "\tbytes=1-2\t").status == 206


BIG = bytes(range(256)) * 12_000  # 3 MB, above the one chunk that is read at once


@pytest.fixture
def served_video(served_dir):
    (served_dir / UNIT / "v.mp4").write_bytes(BIG)
    return served_dir


@pytest.mark.parametrize(
    ("header", "status", "start"), [(None, 200, 0), ("bytes=5-", 206, 5)]
)
def test_a_large_file_is_not_read_into_the_answer(
    served_video, monkeypatch, header, status, start
):
    """id: ADR-0009"""
    from pathlib import Path

    def refuse(self):
        raise AssertionError("read_bytes of a large file")

    monkeypatch.setattr(Path, "read_bytes", refuse)

    served = _get(served_video, header, name="v.mp4")

    assert served.status == status
    assert not isinstance(served.body, bytes)
    assert len(served.body) == len(BIG) - start
    assert bytes(served.body) == BIG[start:]
