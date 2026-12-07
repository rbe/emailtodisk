"""The archive's one frame of time (ADR-0012 (a), audit L4).

The rules are in ``archive/time_frame.py``: a moment is an instant, a day
belongs to one declared zone, and what the source stated is kept.
"""

from __future__ import annotations

import ast
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from email_to_disk.archive import time_frame
from email_to_disk.archive.storage import ArchiveStorage

BERLIN = "Europe/Berlin"
SRC = Path(__file__).resolve().parents[1] / "src" / "email_to_disk"


def test_a_utc_stamp_late_in_the_evening_is_filed_on_the_next_berlin_day():
    """id: ADR-0012"""
    stamp = "2024-03-13T23:30:00+00:00"
    assert time_frame.day_of(stamp, BERLIN) == "2024-03-14"
    assert time_frame.stamp_in(stamp, BERLIN) == "2024-03-14T00:30:00+01:00"
    assert time_frame.month_of("2024-03-31T22:30:00+00:00", BERLIN) == "2024-04"


def test_an_offset_less_stamp_is_read_in_the_declared_zone():
    """id: ADR-0012"""
    assert (
        time_frame.stamp_in("2024-03-14T00:30:00", BERLIN)
        == "2024-03-14T00:30:00+01:00"
    )
    assert (
        time_frame.stamp_in("2024-07-14T00:30:00", BERLIN)
        == "2024-07-14T00:30:00+02:00"
    )
    assert time_frame.stamp_in("2024-03-14T00:30:00", "America/New_York") == (
        "2024-03-14T00:30:00-04:00"
    )


def test_ordering_follows_the_instant_not_the_digits():
    """id: ADR-0012"""
    later_digits_earlier_instant = "2024-03-14T00:40:00+05:00"  # 19:40 UTC on the 13th
    earlier_digits_later_instant = "2024-03-13T23:30:00+00:00"  # 23:30 UTC on the 13th
    assert later_digits_earlier_instant > earlier_digits_later_instant  # as text
    assert time_frame.instant_key(
        later_digits_earlier_instant, BERLIN
    ) < time_frame.instant_key(earlier_digits_later_instant, BERLIN)


def test_the_fall_back_hour_keeps_its_order():
    """Two Berlin stamps with one wall time: the offset, not the digits, decides.

    id: ADR-0012
    """
    first = "2024-10-27T02:30:00+02:00"  # 00:30 UTC
    second = "2024-10-27T02:15:00+01:00"  # 01:15 UTC
    assert time_frame.instant_key(first, BERLIN) < time_frame.instant_key(
        second, BERLIN
    )


def test_the_original_is_shown_only_where_it_differs():
    """id: ADR-0012"""
    assert time_frame.shown("2024-03-13T23:30:00+00:00", BERLIN) == (
        "2024-03-14 00:30:00 (sent 2024-03-13 23:30:00 +00:00)"
    )
    assert (
        time_frame.shown("2024-03-14T00:30:00+01:00", BERLIN) == "2024-03-14 00:30:00"
    )
    # Offset-less: read in the zone, so there is no other clock to show.
    assert time_frame.shown("2024-03-14T00:30:00", BERLIN) == "2024-03-14 00:30:00"
    assert time_frame.shown("2024-03-10T08:00:00+05:45", BERLIN) == (
        "2024-03-10 03:15:00 (sent 2024-03-10 08:00:00 +05:45)"
    )


def test_a_moment_is_shown_to_the_precision_its_source_stated():
    """id: ADR-0012"""
    stamp = "2024-03-13T23:30:00+00:00"
    assert time_frame.shown(stamp, BERLIN, "minute") == (
        "2024-03-14 00:30 (sent 2024-03-13 23:30 +00:00)"
    )
    # A day is the day it is filed under in the declared zone, with no clock.
    assert time_frame.shown(stamp, BERLIN, "day") == "2024-03-14"
    assert time_frame.shown(stamp, BERLIN, "hour") == time_frame.shown(stamp, BERLIN)


def test_one_rule_writes_every_time_shown_to_a_reader():
    """id: ADR-0012"""
    for path in ("analysis/render.py", "index/query.py"):
        source = (SRC / path).read_text(encoding="utf-8")
        assert "(sent {" not in source, path
        assert "time_frame.shown(" in source, path


def test_an_unreadable_value_is_shown_as_written_and_sorts_as_unknown():
    """id: ADR-0012"""
    assert time_frame.shown("Unknown Date", BERLIN) == "Unknown Date"
    assert time_frame.instant_key("Unknown Date", BERLIN) == ""
    assert time_frame.day_of("", BERLIN) == ""
    assert time_frame.parse(None, BERLIN) is None


def test_a_trailing_z_is_utc_on_every_supported_python():
    """id: ADR-0012"""
    assert (
        time_frame.stamp_in("2024-03-13T23:30:00Z", BERLIN)
        == "2024-03-14T00:30:00+01:00"
    )


def test_the_prompt_is_shown_the_writers_own_clock_in_the_shape_it_had():
    """id: ADR-0012"""
    assert time_frame.as_written("2024-03-13T23:30:00+00:00") == "2024-03-13T23:30:00"
    assert time_frame.as_written("2024-03-14T00:30:00") == "2024-03-14T00:30:00"
    assert time_frame.as_written("Unknown Date") == "Unknown Date"
    assert time_frame.as_written("") == ""


def test_a_file_mtime_is_an_instant_filed_in_the_zone():
    """id: ADR-0012"""
    epoch = datetime(2024, 3, 13, 23, 30, tzinfo=timezone.utc).timestamp()
    moment = time_frame.from_timestamp(epoch, BERLIN)
    assert moment.isoformat() == "2024-03-14T00:30:00+01:00"


def test_a_wall_time_the_zone_skips_or_repeats_is_read_the_same_way_every_time():
    """id: ADR-0012"""
    gap = time_frame.stamp_in("2024-03-31T02:30:00", BERLIN)  # does not exist in Berlin
    repeat = time_frame.stamp_in("2024-10-27T02:30:00", BERLIN)  # exists twice
    assert gap == time_frame.stamp_in("2024-03-31T02:30:00", BERLIN)
    assert repeat == "2024-10-27T02:30:00+02:00"  # fold=0: the first reading


def test_an_unknown_zone_names_the_setting_and_what_to_write():
    """id: ADR-0012"""
    with pytest.raises(ValueError, match=r"time_zone: 'Mars/Olympus'.*IANA"):
        time_frame.load_zone("Mars/Olympus")
    with pytest.raises(ValueError, match="time_zone: empty"):
        time_frame.load_zone("  ")


def test_the_offset_is_written_as_iso_8601_writes_it():
    """id: ADR-0012"""
    moment = datetime(2024, 1, 1, tzinfo=timezone(timedelta(hours=-3, minutes=-30)))
    assert time_frame.offset_text(moment) == "-03:30"


def test_the_archive_handle_files_a_folder_in_its_declared_zone(tmp_path):
    """id: ADR-0012"""
    utc_evening = datetime(2024, 3, 13, 23, 30, tzinfo=timezone.utc)
    berlin = ArchiveStorage(tmp_path / "berlin").create_unit_dir(
        utc_evening, "Hallo", "7"
    )
    assert berlin.parent.name == "2024-03-14"
    assert berlin.name.startswith("2024-03-14_0030_")

    new_york = ArchiveStorage(tmp_path / "ny", zone="America/New_York").create_unit_dir(
        utc_evening, "Hallo", "7"
    )
    assert new_york.parent.name == "2024-03-13"
    assert new_york.name.startswith("2024-03-13_1930_")


def test_every_production_archive_handle_states_its_zone():
    """A handle opened without the setting files in the default zone, silently.

    That is the failure `build_index(ArchiveStorage(root))` already had for
    translation languages, so every construction in the package must name its
    zone - ``zone=None`` included, for a handle used only for path arithmetic,
    so that the choice is visible where it is made.

    id: ADR-0012
    """
    missing = []
    for path in sorted(SRC.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
            if name != "ArchiveStorage":
                continue
            if not any(keyword.arg == "zone" for keyword in node.keywords):
                missing.append(f"{path.relative_to(SRC)}:{node.lineno}")
    assert not missing, f"ArchiveStorage(...) without zone=: {missing}"
