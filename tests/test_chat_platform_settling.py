"""A re-imported chat export settles its conversation's platform, and never splits it.

Most old chat units record no platform and their exports are gone, so
``corpus nest`` files them under ``chat/<conversation>/``. An export imported
again names its messenger for certain: every stored burst of that
conversation - found by fingerprint, never by name - gains the platform, a
burst saying the other messenger refuses the import, and bursts still under
``chat/`` stop it with ``RelocationRefused`` until ``nest`` has moved them,
so no new burst is filed in a second tree.

Every export is built here from ``tests.fixtures.chat``, in a temporary
directory. Nothing reads a real one; no socket, no model.
"""

from __future__ import annotations

import json
import shutil
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from email_to_disk.acquire.chat.importer import (
    CHAT_STATE_FILENAME,
    StoredBurst,
    run_chat_import,
)
from email_to_disk.archive.layout import chat_tree, unsettled_chat_tree
from email_to_disk.archive.nest_mail import RelocationRefused
from email_to_disk.archive.storage import (
    BODY_FILENAME,
    UNIT_METADATA_FILENAME,
    ArchiveStorage,
)
from email_to_disk.cli import build_parser, run_import_chat
from tests.fixtures.chat import (
    ChatExportSpec,
    ChatLine,
    telegram_one_to_one_with_replies,
    write_chat_export,
)

KINDS = ("whatsapp", "telegram")


def conversation(kind: str, days: int) -> ChatExportSpec:
    """One burst a day, three messages each: past the eight the fingerprint reads by day three."""
    lines: list[ChatLine] = []
    for day in range(days):
        start = datetime(2024, 3, 12 + day, 9, 0)
        for minute, sender in ((0, "Anna"), (3, "Ralf"), (6, "Anna")):
            number = len(lines) + 1
            lines.append(
                ChatLine(
                    start + timedelta(minutes=minute),
                    sender,
                    f"Tag {day + 1}, Zeile {number}",
                    message_id=f"message{number}" if kind == "telegram" else "",
                )
            )
    return ChatExportSpec(name="Anna", kind=kind, lines=tuple(lines))


def export_of(tmp_path: Path, kind: str, days: int = 3) -> Path:
    """``exports/<kind>/Anna``: either messenger's export arrives as conversation 'Anna'."""
    directory = tmp_path / "exports" / kind / "Anna"
    if directory.exists():
        shutil.rmtree(directory)
    return write_chat_export(directory, conversation(kind, days))


def units(settings) -> list[str]:
    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    return sorted(
        Path(storage.relative_dir(unit)).as_posix() for unit in storage.list_unit_dirs()
    )


def metadata(settings, relative: str) -> dict:
    path = Path(settings.output_dir) / relative / UNIT_METADATA_FILENAME
    return json.loads(path.read_text(encoding="utf-8"))


def write_metadata(settings, relative: str, recorded: dict) -> None:
    path = Path(settings.output_dir) / relative / UNIT_METADATA_FILENAME
    path.write_text(json.dumps(recorded, indent=2), encoding="utf-8")


def snapshot(settings) -> dict[str, bytes]:
    """Every file in the archive, ``chat_state.json`` and hidden areas included."""
    root = Path(settings.output_dir)
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def as_unsettled(settings, gone: Path, *, fingerprints: bool = True) -> list[str]:
    """What ``nest`` leaves of an old conversation: ``chat/<conversation>/``, no messenger named.

    No ``platform``, no ``message_id`` key (units before wave 19 had none), and
    an export no longer at its absolute ``source_path``: nothing ``nest`` could
    settle the platform by, so it stays where it is and the import guard lets
    the import through. ``fingerprints=False`` is an archive from before wave 21.
    """
    root = Path(settings.output_dir)
    moved: list[str] = []
    for relative in units(settings):
        parts = Path(relative).parts
        recorded = metadata(settings, relative)
        target = Path(unsettled_chat_tree(recorded["conversation"]), *parts[2:])
        (root / target).parent.mkdir(parents=True, exist_ok=True)
        (root / relative).rename(root / target)
        for key in ("platform", "message_id"):
            recorded.pop(key, None)
        if not fingerprints:
            recorded.pop("conversation_fingerprint", None)
        recorded["source_path"] = str(gone)
        write_metadata(settings, target.as_posix(), recorded)
        moved.append(target.as_posix())
    for tree in KINDS:
        shutil.rmtree(root / tree, ignore_errors=True)
    return sorted(moved)


def without_platform(recorded: dict) -> dict:
    return {key: value for key, value in recorded.items() if key != "platform"}


# ---------------------------------------------------------------------------
# Under chat/: recorded, and the import stops for nest
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize(
    "flags",
    [{}, {"refresh": True}, {"refresh": True, "reparse": True}],
    ids=["import", "refresh", "reparse"],
)
@pytest.mark.parametrize("days", [3, 4], ids=["same-export", "grown-export"])
def test_bursts_under_chat_record_the_platform_and_the_import_stops_for_nest(
    tmp_path, settings_for, kind, flags, days
):
    """id: ADR-0005"""
    settings = settings_for(tmp_path / "archive")
    run_chat_import(settings, export_of(tmp_path, kind))
    stored = as_unsettled(settings, tmp_path / "deleted-export")
    before = {relative: metadata(settings, relative) for relative in stored}
    bodies = {
        relative: (Path(settings.output_dir) / relative / BODY_FILENAME).read_bytes()
        for relative in stored
    }
    state = (Path(settings.output_dir) / CHAT_STATE_FILENAME).read_bytes()

    with pytest.raises(RelocationRefused) as refused:
        run_chat_import(settings, export_of(tmp_path, kind, days), **flags)

    assert refused.value.code == 1
    message = refused.value.message
    assert message.splitlines()[0] == (
        f"3 earlier burst(s) of 'Anna' now record platform {kind}; run 'corpus nest' "
        f"to move them to {kind}/Anna/, then re-run this import."
    )
    assert [line.strip() for line in message.splitlines()[1:4]] == stored
    assert units(settings) == stored, "no new burst, in any tree"
    for relative in stored:
        after = metadata(settings, relative)
        assert after["platform"] == kind
        assert without_platform(after) == before[relative], "that key and nothing else"
        assert (
            Path(settings.output_dir) / relative / BODY_FILENAME
        ).read_bytes() == bodies[relative]
    assert (Path(settings.output_dir) / CHAT_STATE_FILENAME).read_bytes() == state


def test_through_the_command_line_the_refusal_exits_1(tmp_path, settings_for, capsys):
    """id: ADR-0005"""
    settings = settings_for(tmp_path / "archive")
    run_chat_import(settings, export_of(tmp_path, "whatsapp"))
    stored = as_unsettled(settings, tmp_path / "deleted-export")
    args = build_parser().parse_args(
        ["import-chat", "--from", str(export_of(tmp_path, "whatsapp", days=4))]
    )
    capsys.readouterr()

    with pytest.raises(SystemExit) as exited:
        run_import_chat(settings, args)

    assert exited.value.code == 1
    assert isinstance(exited.value, RelocationRefused)
    out = capsys.readouterr().out
    assert "run 'corpus nest' to move them to whatsapp/Anna/" in out
    assert f"\n    {stored[0]}\n" in out, "a path is named from the archive root"
    assert units(settings) == stored


def test_an_archive_from_before_fingerprints_is_shown_to_be_this_conversation_by_its_bodies(
    tmp_path, settings_for
):
    """id: ADR-0005"""
    settings = settings_for(tmp_path / "archive")
    run_chat_import(settings, export_of(tmp_path, "whatsapp"))
    stored = as_unsettled(settings, tmp_path / "deleted-export", fingerprints=False)

    with pytest.raises(RelocationRefused):
        run_chat_import(settings, export_of(tmp_path, "whatsapp"))

    assert [metadata(settings, relative).get("platform") for relative in stored] == [
        "whatsapp"
    ] * 3
    assert all("conversation_fingerprint" not in metadata(settings, r) for r in stored)


def test_bursts_whose_opening_cannot_be_shown_to_be_this_one_are_left_alone(
    tmp_path, settings_for, capsys
):
    """Two fingerprint-less bursts claiming one segment may be two conversations.

    The reconstruction cannot say whose opening it read, so nothing is
    recorded on a maybe: the import goes on, and says what it left.

    id: ADR-0005
    """
    settings = settings_for(tmp_path / "archive")
    run_chat_import(settings, export_of(tmp_path, "whatsapp"))
    stored = as_unsettled(settings, tmp_path / "deleted-export", fingerprints=False)
    root = Path(settings.output_dir)
    copy = stored[0].replace("_0001_", "_0001_copy_")
    shutil.copytree(root / stored[0], root / copy)
    before = snapshot(settings)
    capsys.readouterr()

    report = run_chat_import(settings, export_of(tmp_path, "whatsapp"))

    assert all("platform" not in metadata(settings, r) for r in [*stored, copy])
    assert snapshot(settings) == before
    out = capsys.readouterr().out
    assert "4 burst(s) under 'Anna' record neither a platform nor a fingerprint" in out
    assert "the name holds more than one conversation (or one burst twice)" in out
    assert "stamps a fingerprint from their bodies" not in out, (
        "backfill skips such a name"
    )
    assert "two places" not in out, "nothing new was filed"
    assert report.platform_recorded == []


# ---------------------------------------------------------------------------
# Already in their tree: recorded, and the import goes on
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("flags", [{}, {"refresh": True}], ids=["import", "refresh"])
def test_bursts_already_in_their_tree_record_the_platform_and_the_import_goes_on(
    tmp_path, settings_for, kind, flags, capsys
):
    """id: ADR-0005"""
    settings = settings_for(tmp_path / "archive")
    run_chat_import(settings, export_of(tmp_path, kind))
    stored = units(settings)
    for relative in stored:
        recorded = metadata(settings, relative)
        recorded.pop("platform")
        write_metadata(settings, relative, recorded)
    capsys.readouterr()

    report = run_chat_import(settings, export_of(tmp_path, kind, days=4), **flags)

    assert [metadata(settings, relative).get("platform") for relative in stored] == [
        kind
    ] * 3
    assert report.imported == 1
    [new] = report.created
    assert Path(new).parts[:2] == chat_tree(kind, "Anna").parts
    assert sorted(units(settings)) == sorted([*stored, new])
    assert metadata(settings, new)["platform"] == kind
    assert (
        f"Recorded platform {kind} on 3 burst(s) imported before it was recorded"
        in (capsys.readouterr().out)
    )
    assert sorted(report.platform_recorded) == stored


# ---------------------------------------------------------------------------
# Another conversation under the same name
# ---------------------------------------------------------------------------


def test_a_same_named_conversation_from_the_other_messenger_is_untouched(
    tmp_path, settings_for
):
    """id: ADR-0005"""
    settings = settings_for(tmp_path / "archive")
    telegram_export = write_chat_export(
        tmp_path / "exports" / "telegram" / "Anna", telegram_one_to_one_with_replies()
    )
    run_chat_import(settings, telegram_export)
    [telegram_burst] = units(settings)
    run_chat_import(settings, export_of(tmp_path, "whatsapp"))
    stored = as_unsettled(settings, tmp_path / "deleted-export")
    [other] = [r for r in stored if Path(r).name == Path(telegram_burst).name]
    whatsapp_bursts = [r for r in stored if r != other]
    assert len(whatsapp_bursts) == 3
    assert metadata(settings, other)["conversation"] == "Anna", (
        "the same name, another chat"
    )
    untouched = (
        Path(settings.output_dir) / other / UNIT_METADATA_FILENAME
    ).read_bytes()

    with pytest.raises(RelocationRefused) as refused:
        run_chat_import(settings, export_of(tmp_path, "whatsapp"))

    assert (
        "3 earlier burst(s) of 'Anna' now record platform whatsapp"
        in refused.value.message
    )
    assert other not in refused.value.message
    assert (
        Path(settings.output_dir) / other / UNIT_METADATA_FILENAME
    ).read_bytes() == untouched
    assert "platform" not in metadata(settings, other)
    assert {metadata(settings, r)["platform"] for r in whatsapp_bursts} == {"whatsapp"}


# ---------------------------------------------------------------------------
# A burst that says the other messenger
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("flags", [{}, {"refresh": True}], ids=["import", "refresh"])
def test_a_burst_recording_the_other_platform_refuses_and_nothing_is_written(
    tmp_path, settings_for, capsys, flags
):
    """id: ADR-0005"""
    settings = settings_for(tmp_path / "archive")
    run_chat_import(settings, export_of(tmp_path, "whatsapp"))
    first, second, _third = units(settings)
    contradicting = metadata(settings, first)
    contradicting["platform"] = "telegram"
    write_metadata(settings, first, contradicting)
    unrecorded = metadata(settings, second)
    unrecorded.pop("platform")
    write_metadata(settings, second, unrecorded)
    before = snapshot(settings)
    capsys.readouterr()

    report = run_chat_import(settings, export_of(tmp_path, "whatsapp", days=4), **flags)

    assert snapshot(settings) == before, (
        "nothing written: not the new burst, not the platform"
    )
    out = capsys.readouterr().out
    assert (
        "Refusing to import 'Anna': this export is whatsapp, and 1 burst(s) already "
        "imported from this conversation say otherwise:"
    ) in out
    assert f"    {first}  (records platform telegram)" in out
    assert report.platform_refused == [first]
    assert (report.imported, report.created, report.platform_recorded) == (0, [], [])


# ---------------------------------------------------------------------------
# A dry run
# ---------------------------------------------------------------------------


def test_a_dry_run_writes_nothing_and_says_what_it_would_record(
    tmp_path, settings_for, capsys
):
    """id: ADR-0005"""
    settings = settings_for(tmp_path / "archive")
    run_chat_import(settings, export_of(tmp_path, "whatsapp"))
    stored = as_unsettled(settings, tmp_path / "deleted-export")
    before = snapshot(settings)
    capsys.readouterr()

    report = run_chat_import(
        settings, export_of(tmp_path, "whatsapp", days=4), dry_run=True
    )

    assert snapshot(settings) == before
    out = capsys.readouterr().out
    assert (
        "Would record platform whatsapp on 3 burst(s) of this conversation that record "
        "none (unit_metadata.json only)."
    ) in out
    assert (
        "'corpus nest' has to move them to whatsapp/Anna/ first, then this import is re-run."
        in out
    )
    assert "Dry run: nothing was written, and this import would create no unit" in out
    assert report.awaiting_nest == stored
    assert report.platform_recorded == []


# ---------------------------------------------------------------------------
# Where a burst sits
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("relative", "recorded", "expected"),
    [
        ("whatsapp/Anna/2024-03-12/2024-03-12_0900_Anna_0001_c1", "", ("unrecorded",)),
        (
            "chat/Anna/2024-03-12/2024-03-12_0900_Anna_0001_c1",
            "",
            ("unrecorded", "unnested"),
        ),
        ("2024-03-12/2024-03-12_0900_Anna_0001_c1", "", ("unrecorded", "unnested")),
        (
            "chat/Anna/2024-03-12/2024-03-12_0900_Anna_0001_c1",
            "whatsapp",
            ("unnested",),
        ),
        (
            "whatsapp/Older-Name/2024-03-12/2024-03-12_0900_Anna_0001_c1",
            "",
            ("unrecorded",),
        ),
        (
            "telegram/Anna/2024-03-12/2024-03-12_0900_Anna_0001_c1",
            "",
            ("contradicting",),
        ),
        (
            "whatsapp/Anna/2024-03-12/2024-03-12_0900_Anna_0001_c1",
            "Telegram",
            ("contradicting",),
        ),
    ],
    ids=[
        "home",
        "chat",
        "root",
        "chat-recorded",
        "other-name",
        "other-tree",
        "other-record",
    ],
)
def test_where_a_burst_sits_and_what_it_records_decide_what_settling_takes(
    tmp_path, relative, recorded, expected
):
    """id: ADR-0005"""
    from email_to_disk.acquire.chat.settling import plan_settlement

    storage = ArchiveStorage(tmp_path / "archive")
    unit_dir = storage.base_path / relative
    unit_dir.mkdir(parents=True)
    burst = StoredBurst(
        unit_dir,
        {"kind": "chat", "conversation": "Anna", "platform": recorded},
        "",
        "",
        0,
    )

    settlement = plan_settlement(
        storage, "whatsapp", chat_tree("whatsapp", "Anna"), [burst], []
    )

    found = tuple(
        name
        for name, bursts in (
            ("unrecorded", settlement.unrecorded),
            ("contradicting", [b for b, _why in settlement.contradicting]),
            ("unnested", settlement.unnested),
        )
        if burst in bursts
    )
    assert found == expected
