"""The import guard and ``corpus nest`` decide every chat group they share alike.

The guard (``refuse_until_nested``) runs nest's chat plan on the groups that
can hold a pending move - one with a unit at the root, or one under ``chat/``
whose unit records a platform - and must reach nest's decision on each. If it
waits for a move nest will not make, every import is refused for good; if it
misses one nest will make, an import files beside a conversation nest is about
to move.

One WhatsApp conversation, three bursts, is laid out in every combination of:
the stamp on bursts 1-2 and on burst 3, the platform burst 3 records, a media
name on burst 1, whether the export is still at its ``source_path``, and
whether burst 3 is still at the root. A group wholly under ``chat/`` that
records no platform is not read by the guard at all: nest filed it there
because nothing settled it, and only a recorded platform changes that.
Synthetic exports and archives only; no socket, no model.
"""

from __future__ import annotations

from datetime import datetime
import itertools
import json
import shutil

import pytest

from email_to_disk.archive.nest_mail import RelocationRefused, refuse_until_nested
from email_to_disk.archive.nest_sources import plan_sources
from email_to_disk.archive.units import BODY_FILENAME, UNIT_METADATA_FILENAME
from tests.test_nest_review_chat_planning import (
    UNSTAMPED,
    aged,
    daily,
    imported,
    metadata_of,
    trees,
)

STAMPS = ["stamped", "blank"]
RECORDS = [None, "whatsapp", "telegram"]
MEDIA = [None, "photo_1@12-03-2024_09-00-00.jpg", "IMG-20240312-WA0001.jpg"]
CASES = list(
    itertools.product(STAMPS, STAMPS, RECORDS, MEDIA, [False, True], ["chat/Anna", ""])
)


def refuses(settings) -> bool:
    try:
        refuse_until_nested(settings)
    except RelocationRefused:
        return True
    return False


@pytest.mark.parametrize("stamp1,stamp3,record3,media1,keep_source,under3", CASES)
def test_the_guard_waits_for_exactly_the_moves_nest_makes(
    tmp_path, settings_for, stamp1, stamp3, record3, media1, keep_source, under3
):
    """id: ADR-0012"""
    archive = tmp_path / "archive"
    units = imported(
        settings_for,
        daily("Anna", "whatsapp", datetime(2024, 3, 12, 9), 3),
        tmp_path / "x" / "Anna",
        tmp_path / "s",
    )
    shutil.rmtree(archive, ignore_errors=True)
    drop1 = UNSTAMPED if stamp1 == "blank" else ("platform",)
    drop3 = UNSTAMPED if stamp3 == "blank" else ("platform",)
    first = aged(
        units[0], archive, drop=drop1, under="chat/Anna", keep_source=keep_source
    )
    aged(units[1], archive, drop=drop1, under="chat/Anna", keep_source=keep_source)
    recorded = {"platform": record3} if record3 else {}
    aged(
        units[2], archive, drop=drop3, under=under3, keep_source=keep_source, **recorded
    )
    if media1:
        metadata = metadata_of(first)
        metadata["documents"] = [BODY_FILENAME, media1]
        (first / UNIT_METADATA_FILENAME).write_text(
            json.dumps(metadata), encoding="utf-8"
        )

    nest = trees(plan_sources(archive))
    guard = trees(plan_sources(archive, guard=True))
    refused = refuses(settings_for(archive))

    if record3 or under3 == "":
        assert guard == nest
        assert refused == bool(nest)
    else:
        assert guard == {} and not refused
    if record3 != "telegram":
        assert not any(tree.startswith("telegram/") for tree in nest.values()), nest
