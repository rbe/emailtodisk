"""``corpus nest``'s chat plan against the cases the 19 October review confirmed.

Old chat units carry no fingerprint, no platform and no message ids, and the
owner used both messengers under shared names. What nest may conclude from
such units:

- units under one name with no fingerprint that claim one segment twice may
  be two conversations, so they are held under ``chat/`` and no ``--platform``
  takes them as one;
- bursts written before the fingerprint join the stamped group of their name
  when their bodies open as its fingerprint, so a conversation is decided as
  one, and the import guard decides it the same way;
- ``--exports`` never reads the archive's own units;
- the export at a recorded ``source_path`` counts only when it is this
  conversation, by fingerprint;
- a media file name corroborates and never settles alone;
- the hint after a run does not promise ``import-chat`` settles a disputed one.

Every unit is written by the real chat importer and then aged by hand.
Synthetic exports and archives only; no socket, no model.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import json
from pathlib import Path
import shutil

import pytest

from email_to_disk.acquire.chat.importer import run_chat_import
from email_to_disk.archive import nest_chat
from email_to_disk.archive.nest import format_run, nest_archive
from email_to_disk.archive.nest_chat import WHY_SHARED_SEGMENT, ChatRequest
from email_to_disk.archive.nest_mail import RelocationRefused, refuse_until_nested
from email_to_disk.archive.nest_platform import PlatformRefused
from email_to_disk.archive.nest_report import hint_lines
from email_to_disk.archive.nest_sources import plan_sources
from email_to_disk.archive.units import BODY_FILENAME, UNIT_METADATA_FILENAME
from tests.fixtures.chat import ChatExportSpec, ChatLine, write_chat_export

#: What an import before waves 19 and 21 did not write.
UNSTAMPED = (
    "conversation_fingerprint",
    "platform",
    "message_id",
    "reply_edges",
    "in_reply_to",
)


def daily(
    name: str, kind: str, first: datetime, days: int, *, per_day: int = 5, tag: str = ""
) -> ChatExportSpec:
    """One burst a day, ``per_day`` messages each, so bursts 1-2 hold the 8-message opening."""
    lines = []
    for day in range(days):
        start = first + timedelta(days=day)
        for index in range(per_day):
            number = day * per_day + index + 1
            lines.append(
                ChatLine(
                    start + timedelta(minutes=3 * index),
                    name if index % 2 == 0 else "Ralf",
                    f"{tag}Tag {day + 1} Nachricht {index + 1}",
                    message_id=f"message{number}" if kind == "telegram" else "",
                )
            )
    return ChatExportSpec(name=name, kind=kind, lines=tuple(lines))


def imported(
    settings_for, spec: ChatExportSpec, export: Path, scratch: Path
) -> list[Path]:
    """The units the real importer writes for ``spec``, in segment order."""
    write_chat_export(export, spec)
    report = run_chat_import(settings_for(scratch), export)
    assert report.created
    units = [scratch / relative for relative in report.created]
    return sorted(units, key=lambda unit: metadata_of(unit)["segment"])


def aged(
    unit: Path,
    archive: Path,
    *,
    drop: tuple[str, ...],
    under: str = "",
    keep_source: bool = False,
    **values,
) -> Path:
    """``unit`` moved to ``archive/<under>/<period>/<unit>`` with ``drop`` removed and
    ``values`` set; its export gone from the path it recorded unless ``keep_source``."""
    metadata = metadata_of(unit)
    for key in drop:
        metadata.pop(key, None)
    if not keep_source:
        metadata["source_path"] = "/gone/export"
    metadata.update(values)
    target = archive / under / unit.parent.name / unit.name
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(unit, target)
    (target / UNIT_METADATA_FILENAME).write_text(json.dumps(metadata), encoding="utf-8")
    return target


def metadata_of(unit: Path) -> dict:
    return json.loads((unit / UNIT_METADATA_FILENAME).read_text(encoding="utf-8"))


def trees(plan) -> dict[str, str]:
    return {item.move.old: item.tree for item in plan.moves}


def recorded_platforms(archive: Path) -> set:
    return {
        metadata_of(path.parent).get("platform")
        for path in archive.rglob(UNIT_METADATA_FILENAME)
    }


# ── Two conversations under one name, neither with a fingerprint ───────────


def two_annas(settings_for, tmp_path: Path) -> Path:
    """A WhatsApp "Anna" from between waves 19 and 21 (message_id "") and a
    Telegram "Anna" from before wave 19 (no message_id key): both segment 1..n,
    neither with a fingerprint, both at the root."""
    archive = tmp_path / "archive"
    whatsapp = imported(
        settings_for,
        daily("Anna", "whatsapp", datetime(2024, 3, 12, 9), 3),
        tmp_path / "wa" / "Anna",
        tmp_path / "s1",
    )
    telegram = imported(
        settings_for,
        daily("Anna", "telegram", datetime(2024, 5, 1, 18), 2, tag="tg "),
        tmp_path / "tg" / "Anna",
        tmp_path / "s2",
    )
    for unit in whatsapp:
        aged(unit, archive, drop=UNSTAMPED, message_id="")
    for unit in telegram:
        aged(unit, archive, drop=UNSTAMPED)
    return archive


def test_units_with_no_fingerprint_claiming_one_segment_twice_are_held_and_claim_nothing(
    tmp_path, settings_for
):
    """The WhatsApp half's missing ids would otherwise settle both halves as
    WhatsApp and write that into the Telegram bursts.

    id: ADR-0012
    """
    archive = two_annas(settings_for, tmp_path)

    plan = plan_sources(archive)

    assert set(trees(plan).values()) == {"chat/Anna"}
    assert {item.record for item in plan.moves} == {""}
    (entry,) = plan.unsettled
    assert (entry.units, entry.why, entry.short_id) == (5, WHY_SHARED_SEGMENT, "")

    nest_archive(settings_for(archive))

    assert recorded_platforms(archive) == {None}
    assert not (archive / "whatsapp").exists() and not (archive / "telegram").exists()
    refuse_until_nested(settings_for(archive))


def test_the_guard_holds_units_claiming_one_segment_twice_as_nest_does(
    tmp_path, settings_for
):
    """Under chat/, a unit recording a platform makes the guard read the group;
    it must see the hold nest makes, or every import would wait for a nest that
    never moves them.

    id: ADR-0012
    """
    archive = two_annas(settings_for, tmp_path)
    nest_archive(settings_for(archive))
    (first, *_rest) = sorted((archive / "chat" / "Anna").glob("*/*_0001_*"))
    metadata = metadata_of(first)
    metadata["platform"] = "whatsapp"
    (first / UNIT_METADATA_FILENAME).write_text(json.dumps(metadata), encoding="utf-8")

    assert plan_sources(archive).moves == []
    assert plan_sources(archive, guard=True).moves == []
    refuse_until_nested(settings_for(archive))


@pytest.mark.parametrize("value", ["Anna=whatsapp", "Anna#abcd=telegram"])
def test_no_platform_choice_settles_units_claiming_one_segment_twice(
    tmp_path, settings_for, value
):
    """id: ADR-0012"""
    archive = two_annas(settings_for, tmp_path)

    with pytest.raises(PlatformRefused) as refused:
        nest_archive(settings_for(archive), platforms=[value])

    message = refused.value.message
    assert "No --platform can pick it: it has no fingerprint, so no id." in message
    if "#" not in value:
        assert WHY_SHARED_SEGMENT in message
    assert "Nothing was moved." in message
    assert (archive / "2024-03-12").is_dir()


# ── A conversation whose early bursts predate the fingerprint ──────────────


@pytest.mark.parametrize("platform", ["whatsapp", "telegram"])
def test_bursts_without_a_fingerprint_join_the_group_whose_opening_they_are(
    tmp_path, settings_for, platform
):
    """Bursts 1-2 from before fingerprints, burst 3 from a later plain re-import:
    one conversation, one tree.

    id: ADR-0012
    """
    archive = tmp_path / "archive"
    units = imported(
        settings_for,
        daily("Anna", platform, datetime(2024, 3, 12, 9), 3),
        tmp_path / "x" / "Anna",
        tmp_path / "s",
    )
    old = [aged(unit, archive, drop=UNSTAMPED) for unit in units[:2]]
    aged(units[2], archive, drop=("platform",))

    plan = plan_sources(archive)

    assert set(trees(plan).values()) == {f"{platform}/Anna"}
    assert plan.unsettled == []
    assert {item.record for item in plan.moves} == {platform}
    assert {item.move.old for item in plan.moves} >= {
        f"{unit.parent.name}/{unit.name}" for unit in old
    }


def test_bursts_without_a_fingerprint_stay_apart_when_two_stamped_groups_share_the_name(
    tmp_path, settings_for
):
    """Nothing then says whose opening they are.

    id: ADR-0012
    """
    archive = tmp_path / "archive"
    units = imported(
        settings_for,
        daily("Anna", "whatsapp", datetime(2024, 3, 12, 9), 3),
        tmp_path / "x" / "Anna",
        tmp_path / "s",
    )
    old = [aged(unit, archive, drop=UNSTAMPED) for unit in units[:2]]
    aged(units[2], archive, drop=("platform",))
    stranger = archive / "2024-06-01" / "2024-06-01_0900_Anna_0001_cother"
    stranger.mkdir(parents=True)
    (stranger / UNIT_METADATA_FILENAME).write_text(
        json.dumps(
            {
                "kind": "chat",
                "conversation": "Anna",
                "conversation_fingerprint": "f" * 64,
                "message_id": "chat:k:message1",
                "segment": 1,
                "date": "2024-06-01T09:00:00+02:00",
            }
        ),
        encoding="utf-8",
    )

    moved = trees(plan_sources(archive))

    assert {moved[f"{unit.parent.name}/{unit.name}"] for unit in old} == {"chat/Anna"}
    assert moved[f"{units[2].parent.name}/{units[2].name}"] == "whatsapp/Anna"
    assert moved["2024-06-01/2024-06-01_0900_Anna_0001_cother"] == "telegram/Anna"


def test_the_guard_rejoins_as_nest_does_and_waits_for_no_move_nest_will_not_make(
    tmp_path, settings_for
):
    """All under chat/: burst 3 records WhatsApp (import-chat --refresh wrote
    it), burst 1 names a Telegram photo. Joined, the conversation disagrees and
    stays; read apart, burst 3 alone would look movable to the guard.

    id: ADR-0012
    """
    archive = tmp_path / "archive"
    units = imported(
        settings_for,
        daily("Anna", "whatsapp", datetime(2024, 3, 12, 9), 3),
        tmp_path / "x" / "Anna",
        tmp_path / "s",
    )
    shutil.rmtree(archive, ignore_errors=True)
    first = aged(units[0], archive, drop=UNSTAMPED, under="chat/Anna")
    aged(units[1], archive, drop=UNSTAMPED, under="chat/Anna")
    aged(units[2], archive, drop=(), under="chat/Anna", platform="whatsapp")
    metadata = metadata_of(first)
    metadata["documents"] = [BODY_FILENAME, "photo_1@12-03-2024_09-00-00.jpg"]
    (first / UNIT_METADATA_FILENAME).write_text(json.dumps(metadata), encoding="utf-8")

    plan = plan_sources(archive)

    assert plan.moves == []
    (entry,) = plan.unsettled
    assert entry.units == 3 and entry.disputed
    assert plan_sources(archive, guard=True).moves == []
    refuse_until_nested(settings_for(archive))


# ── --exports never reads the archive ──────────────────────────────────────


def test_exports_over_the_folder_holding_the_archive_reads_none_of_its_units(
    tmp_path, settings_for
):
    """A unit's body parses as a WhatsApp export whose fingerprint is the
    conversation's own; read, it would confirm a Telegram chat as WhatsApp.

    id: ADR-0012
    """
    home = tmp_path / "home"
    archive = home / "Archive"
    units = imported(
        settings_for,
        daily("Anna", "telegram", datetime(2024, 3, 2, 18), 1, per_day=10),
        tmp_path / "tg" / "Anna",
        tmp_path / "s",
    )
    (unit,) = [
        aged(
            unit, archive, drop=("platform", "message_id", "reply_edges", "in_reply_to")
        )
        for unit in units
    ]
    shutil.copytree(unit, home / "Backup" / unit.parent.name / unit.name)
    (home / "loose").mkdir()
    shutil.copy(unit / BODY_FILENAME, home / "loose" / BODY_FILENAME)

    plan = plan_sources(archive, request=ChatRequest(exports=home, exports_shown="~"))

    assert set(trees(plan).values()) == {"chat/Anna"}
    assert plan.exports.found == []
    assert (
        "Archive",
        "is the archive itself, which nest never reads as an export.",
    ) in plan.exports.skipped

    itself = plan_sources(
        archive, request=ChatRequest(exports=archive, exports_shown="Archive")
    )

    assert set(trees(itself).values()) == {"chat/Anna"}
    assert itself.exports.found == []


# ── The export at the recorded source path ─────────────────────────────────


def test_the_export_at_the_source_path_counts_only_when_it_is_this_conversation(
    tmp_path, settings_for
):
    """One working folder, reused: Bob's Telegram export was imported from it,
    then Carol's WhatsApp export. It holds Carol's now, which says nothing about
    Bob - and the answer for the folder is not reused for him.

    id: ADR-0012
    """
    work = tmp_path / "work"
    archive = tmp_path / "archive"
    bob = imported(
        settings_for,
        daily("Bob", "telegram", datetime(2024, 3, 2, 18), 1),
        work,
        tmp_path / "s1",
    )
    shutil.rmtree(work)
    carol = imported(
        settings_for,
        daily("Carol", "whatsapp", datetime(2025, 1, 5, 9), 1),
        work,
        tmp_path / "s2",
    )
    for unit in bob + carol:
        assert metadata_of(unit)["source_path"] == str(work)
        aged(
            unit,
            archive,
            drop=("platform", "message_id", "reply_edges", "in_reply_to"),
            keep_source=True,
        )

    plan = plan_sources(archive)

    # Both are named after the folder: a WhatsApp export by its parent
    # directory, this Telegram one by its own. Told apart by fingerprint.
    bob_old = {f"{unit.parent.name}/{unit.name}" for unit in bob}
    moved = trees(plan)
    assert {moved[unit] for unit in bob_old} == {"chat/work"}
    assert {tree for unit, tree in moved.items() if unit not in bob_old} == {
        "whatsapp/work"
    }
    assert {item.why for item in plan.moves if item.tree == "whatsapp/work"} == {
        "WhatsApp, by the export at its source path"
    }


def test_the_guard_reads_the_export_at_a_source_path_only_where_a_move_may_wait(
    tmp_path, settings_for, monkeypatch
):
    """Dave, at the root, is settled by his export, so the guard reads it and
    plans nest's move; Carol, under chat/ and recording no platform, has no
    move to wait for, and her export is left unread.

    id: ADR-0012
    """
    archive = tmp_path / "archive"
    carol = imported(
        settings_for,
        daily("Carol", "whatsapp", datetime(2025, 1, 5, 9), 1),
        tmp_path / "one" / "Carol",
        tmp_path / "s1",
    )
    dave = imported(
        settings_for,
        daily("Dave", "whatsapp", datetime(2025, 2, 5, 9), 1),
        tmp_path / "two" / "Dave",
        tmp_path / "s2",
    )
    for unit in carol:
        aged(
            unit,
            archive,
            drop=("platform", "message_id"),
            under="chat/Carol",
            keep_source=True,
        )
    for unit in dave:
        aged(unit, archive, drop=("platform", "message_id"), keep_source=True)
    read: list[str] = []
    real = nest_chat.read_export

    def counted(source, **kwargs):
        read.append(source.name)
        return real(source, **kwargs)

    monkeypatch.setattr(nest_chat, "read_export", counted)

    guard = plan_sources(archive, guard=True)

    assert set(read) == {"Dave"}
    assert trees(guard).items() <= trees(plan_sources(archive)).items()
    assert {(item.tree, item.why) for item in guard.moves} == {
        ("whatsapp/Dave", "WhatsApp, by the export at its source path")
    }
    with pytest.raises(RelocationRefused):
        refuse_until_nested(settings_for(archive))


# ── Media names corroborate, never decide ──────────────────────────────────


def test_a_whatsapp_file_sent_through_telegram_does_not_settle_the_chat_as_whatsapp(
    tmp_path, settings_for
):
    """Telegram keeps a document's name, and a captioned message gets no
    placeholder: the WhatsApp file name is the only evidence left.

    id: ADR-0012
    """
    start = datetime(2024, 3, 2, 18, 0)
    spec = ChatExportSpec(
        name="Anna",
        kind="telegram",
        lines=(
            ChatLine(start, "Anna", "Kommst du heute?", message_id="message1"),
            ChatLine(
                start.replace(minute=2),
                "Ralf",
                "Hier das Bild von gestern",
                attachments=("files/IMG-20240301-WA0007.jpg",),
                message_id="message2",
            ),
        ),
    )
    archive = tmp_path / "archive"
    for unit in imported(settings_for, spec, tmp_path / "tg" / "Anna", tmp_path / "s"):
        assert "IMG-20240301-WA0007.jpg" in metadata_of(unit)["documents"]
        aged(
            unit, archive, drop=("platform", "message_id", "reply_edges", "in_reply_to")
        )

    plan = plan_sources(archive)

    assert set(trees(plan).values()) == {"chat/Anna"}
    assert {item.record for item in plan.moves} == {""}
    assert (
        "a file keeps its name when it is sent through the other messenger"
        in plan.unsettled[0].why
    )


# ── The hint after a run ───────────────────────────────────────────────────


def test_the_hint_points_a_disputed_conversation_at_platform_not_at_import_chat(
    tmp_path, settings_for
):
    """import-chat would add one more claim to a disagreement and settle nothing.

    id: ADR-0012
    """
    archive = tmp_path / "archive"
    for relative, conversation, recorded in (
        (
            "2024-03-03/2024-03-03_1000_Club_0001_ccl1",
            "Club",
            {"platform": "whatsapp", "message_id": "chat:d:message7"},
        ),
        ("2024-03-04/2024-03-04_1000_Quiet_0001_cq1", "Quiet", {}),
    ):
        unit = archive / relative
        unit.mkdir(parents=True)
        metadata = {
            "kind": "chat",
            "conversation": conversation,
            "conversation_fingerprint": f"{conversation.casefold()}0fp",
            "segment": 1,
            "date": f"{relative[:10]}T10:00:00+01:00",
            **recorded,
        }
        (unit / UNIT_METADATA_FILENAME).write_text(
            json.dumps(metadata), encoding="utf-8"
        )

    lines = hint_lines(plan_sources(archive))
    text = format_run(nest_archive(settings_for(archive), dry_run=True), dry_run=True)

    assert any(
        "the next nest moves it when none of its other evidence disagrees" in line
        for line in lines
    )
    assert '    corpus nest --platform "Club#club0fp=..."' in lines
    assert not any("Quiet#" in line for line in lines), (
        "Quiet has no evidence to disagree with"
    )
    assert '    corpus nest --platform "Club#club0fp=..."' in text
