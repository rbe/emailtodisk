"""A stored chat body nobody can read back stops neither the import guard nor nest.

Every import runs ``refuse_until_nested`` first, and the guard computes the
fingerprint of each chat group it reads from the opening bodies, as nest does
for every group. A ``message_body.txt`` that is not UTF-8 once raised out of
that computation, so every import died with a traceback. Such a body is
unreadable: the guard and nest decide exactly as they do when the body is
missing. (A line whose stamp is no date raised too; it is read as text now,
see ``tests/test_unreadable_archive_files.py``.)

Synthetic archives only; no socket, no model.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import pytest

from email_to_disk.acquire.chat.importer import opening_messages_from_units
from email_to_disk.archive.nest_mail import RelocationRefused, refuse_until_nested
from email_to_disk.archive.nest_sources import plan_sources
from email_to_disk.archive.units import BODY_FILENAME
from tests.test_nest_review_chat_planning import UNSTAMPED, aged, daily, imported

SPOILED = {
    "not utf-8": b"\xff\xfe\x00bad \xc3\x28 body\n",
}


def two_bursts(
    settings_for, tmp_path: Path, label: str, under: str, record: str | None
) -> list[Path]:
    """Two fingerprintless WhatsApp bursts of "Anna" in ``tmp_path/label``."""
    archive = tmp_path / label / "archive"
    units = imported(
        settings_for,
        daily("Anna", "whatsapp", datetime(2024, 3, 12, 9), 2),
        tmp_path / label / "export" / "Anna",
        tmp_path / label / "scratch",
    )
    extra = {"platform": record} if record else {}
    return [aged(unit, archive, drop=UNSTAMPED, under=under, **extra) for unit in units]


def outcome(settings_for, archive: Path) -> tuple:
    """What the guard and nest decide, in terms that do not name ``archive``."""
    try:
        refuse_until_nested(settings_for(archive))
        guard = "pass"
    except RelocationRefused as refused:
        guard = refused.message
    plan = plan_sources(archive)
    return (
        guard,
        sorted(
            (item.move.old, item.move.new, item.tree, item.why) for item in plan.moves
        ),
        plan.named,
        plan.unsettled,
    )


@pytest.mark.parametrize("spoiled", sorted(SPOILED))
def test_a_body_that_cannot_be_read_back_leaves_no_opening(
    tmp_path, settings_for, spoiled
):
    """id: ADR-0005"""
    units = two_bursts(settings_for, tmp_path, "one", "", None)
    assert opening_messages_from_units(dict(enumerate(units, start=1)))
    (units[0] / BODY_FILENAME).write_bytes(SPOILED[spoiled])
    assert opening_messages_from_units(dict(enumerate(units, start=1))) is None


@pytest.mark.parametrize("spoiled", sorted(SPOILED))
@pytest.mark.parametrize("record", [None, "telegram"])
@pytest.mark.parametrize("under", ["", "chat/Anna"])
def test_the_guard_and_nest_treat_it_as_a_missing_body(
    tmp_path, settings_for, under, record, spoiled
):
    """id: ADR-0005"""
    bad = two_bursts(settings_for, tmp_path, "bad", under, record)
    (bad[0] / BODY_FILENAME).write_bytes(SPOILED[spoiled])
    gone = two_bursts(settings_for, tmp_path, "gone", under, record)
    (gone[0] / BODY_FILENAME).unlink()

    seen = outcome(settings_for, tmp_path / "bad" / "archive")

    assert seen == outcome(settings_for, tmp_path / "gone" / "archive")
    # A unit at the root, or one recording a platform nest would act on, still
    # stops the import with the guard's own message; under chat/ with none it passes.
    if under and record is None:
        assert seen[0] == "pass"
    else:
        assert seen[0].startswith("ERROR: ") and "corpus nest" in seen[0]
