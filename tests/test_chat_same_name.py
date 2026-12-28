"""Two conversations that share a name are two conversations to import-chat.

``read_conversation`` names a conversation after its directory, so a WhatsApp
chat "Anna" and a Telegram chat "Anna" - or two WhatsApp exports unzipped into
folders of one name - arrive under one name. Keyed by the name alone, the
second inherited the first's frozen threshold, its ``--refresh`` was refused as
"a different conversation", and a plain re-import of either counted the
other's units as bursts of its own that match nothing. A conversation is now
its name, its fingerprint and its platform wherever import-chat reads its own
past: ``chat_state.json``, the bursts it pairs and counts, and the
``--refresh`` guard. The guards that refuse on another conversation stay.

Every export is synthetic and built in a temporary directory; no socket, no model.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import json
from pathlib import Path

import pytest

from email_to_disk.acquire.chat import state as chat_state
from email_to_disk.acquire.chat.importer import (
    CHAT_STATE_FILENAME,
    conversation_fingerprint,
    read_conversation,
    refresh_agrees,
    run_chat_import,
    stored_bursts,
)
from email_to_disk.acquire.chat.segmentation import adaptive_threshold
from email_to_disk.archive.storage import UNIT_METADATA_FILENAME, ArchiveStorage
from tests.fixtures.chat import ChatExportSpec, ChatLine, write_chat_export
from tests.test_chat_platform_settling import metadata, snapshot, units, write_metadata


def conversation(
    kind: str, who: str, day: int, *, late: bool = False
) -> ChatExportSpec:
    """Three days of 'Anna', one burst a day: past the eight messages the fingerprint reads.

    ``late`` adds a reply two hours after each day's first exchange, so a one-hour
    silence threshold cuts each day in two and the three-hour one derived from these
    gaps does not.
    """
    lines: list[ChatLine] = []
    steps = (
        ((0, who), (2, "Ralf"), (120, who), (123, "Ralf"))
        if late
        else ((0, who), (3, "Ralf"), (6, who))
    )
    for offset in range(3):
        start = datetime(2024, 3, day + offset, 18, 0)
        for minute, sender in steps:
            number = len(lines) + 1
            lines.append(
                ChatLine(
                    start + timedelta(minutes=minute),
                    sender,
                    f"{who} schreibt {number}",
                    message_id=f"message{number}" if kind == "telegram" else "",
                )
            )
    return ChatExportSpec(name="Anna", kind=kind, lines=tuple(lines))


#: Two different conversations called 'Anna': from two messengers, and from one.
PAIRS = {
    "two-messengers": (("whatsapp", "Anna"), ("telegram", "Anna B")),
    "one-messenger": (("whatsapp", "Anna"), ("whatsapp", "Anna B")),
}


def exports(tmp_path: Path, pair: str) -> tuple[Path, Path]:
    """``a/Anna`` and ``b/Anna``: each arrives as conversation 'Anna'."""
    (kind_a, who_a), (kind_b, who_b) = PAIRS[pair]
    return (
        write_chat_export(tmp_path / "a" / "Anna", conversation(kind_a, who_a, 12)),
        write_chat_export(tmp_path / "b" / "Anna", conversation(kind_b, who_b, 20)),
    )


def fingerprint_of(source: Path) -> str:
    return conversation_fingerprint(read_conversation(source).messages)


def read_state(settings) -> dict:
    return json.loads(
        (Path(settings.output_dir) / CHAT_STATE_FILENAME).read_text(encoding="utf-8")
    )


def write_state(settings, state: dict) -> None:
    Path(settings.output_dir).mkdir(parents=True, exist_ok=True)
    (Path(settings.output_dir) / CHAT_STATE_FILENAME).write_text(
        json.dumps(state), encoding="utf-8"
    )


def metadata_bytes(settings, created: list[str]) -> dict[str, bytes]:
    root = Path(settings.output_dir)
    return {
        unit: (root / unit / UNIT_METADATA_FILENAME).read_bytes() for unit in created
    }


@pytest.fixture
def settings(tmp_path, settings_for):
    return settings_for(tmp_path / "archive")


# ---------------------------------------------------------------------------
# The four steps the defect was reported with
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("pair", sorted(PAIRS))
def test_both_import_both_refresh_and_neither_mentions_the_other(
    tmp_path, settings, capsys, pair
):
    """id: ADR-0005"""
    a, b = exports(tmp_path, pair)

    # 1-2. Both import, and the second derives its own threshold.
    first = run_chat_import(settings, a)
    second = run_chat_import(settings, b)
    assert (first.imported, second.imported) == (3, 3)
    assert not second.threshold_was_frozen, "not the other conversation's threshold"
    assert second.unmatched == 0
    created = {"a": first.created, "b": second.created}
    before = snapshot(settings)
    capsys.readouterr()

    # 3. A --refresh of each goes through, and has nothing to rewrite.
    for source in (a, b):
        refreshed = run_chat_import(settings, source, refresh=True)
        assert refreshed.refresh_refused == 0
        assert (refreshed.already_present, refreshed.refreshed, refreshed.imported) == (
            3,
            0,
            0,
        )
    assert snapshot(settings) == before
    out = capsys.readouterr().out
    assert "Refusing" not in out

    # 4. A plain re-import of either says nothing of the other.
    for source, mine, theirs, other in ((a, "a", "b", b), (b, "b", "a", a)):
        again = run_chat_import(settings, source)
        out = capsys.readouterr().out
        assert (again.unmatched, again.duplicates, again.already_present) == (0, 0, 3)
        assert "match no burst" not in out
        assert fingerprint_of(other)[:12] not in out
        assert all(unit not in out for unit in created[theirs])
        assert sorted(again.created) == [] and set(created[mine]) <= set(
            units(settings)
        )
    assert snapshot(settings) == before


@pytest.mark.parametrize("pair", sorted(PAIRS))
def test_each_conversation_has_its_own_entry_in_the_state_file(
    tmp_path, settings, pair
):
    """id: ADR-0005"""
    a, b = exports(tmp_path, pair)
    run_chat_import(settings, a)
    run_chat_import(settings, b)

    entries = dict(chat_state.entries_for(read_state(settings), "Anna"))

    assert len(entries) == 2
    first = entries["Anna"]
    [(key, second)] = [
        (key, record) for key, record in entries.items() if key != "Anna"
    ]
    assert key == f"Anna#{fingerprint_of(b)[:8]}" and second["conversation"] == "Anna"
    assert (first["conversation_fingerprint"], second["conversation_fingerprint"]) == (
        fingerprint_of(a),
        fingerprint_of(b),
    )
    assert (first["platform"], second["platform"]) == tuple(
        kind for kind, _who in PAIRS[pair]
    )
    assert "conversation" not in first, (
        "the first entry keeps the shape every version reads"
    )


# ---------------------------------------------------------------------------
# The guards stay
# ---------------------------------------------------------------------------


def test_a_refresh_of_an_export_never_imported_is_still_refused(
    tmp_path, settings, capsys
):
    """Nothing of it is in the archive and another 'Anna' is: the collision is said, nothing written.

    The refusal's advice is now one that works: a plain import adds it as a
    conversation of its own, and after that its --refresh goes through.

    id: ADR-0005
    """
    a, b = exports(tmp_path, "two-messengers")
    run_chat_import(settings, a)
    before = snapshot(settings)
    capsys.readouterr()

    refused = run_chat_import(settings, b, refresh=True)

    out = capsys.readouterr().out
    assert refused.refresh_refused == 3
    assert "holds a different conversation from the 3 unit(s)" in out
    assert "Import without --refresh to add these messages as new units" in out
    assert snapshot(settings) == before
    assert run_chat_import(settings, b).imported == 3
    assert run_chat_import(settings, b, refresh=True).refresh_refused == 0


def test_a_re_parse_does_not_see_another_messenger_s_conversation(tmp_path, settings):
    """It used to be refused by the other 'Anna''s fingerprint, and could not have moved
    a burst that records another messenger aside anyway: it is not this conversation.

    id: ADR-0005
    """
    a, b = exports(tmp_path, "two-messengers")
    whatsapp = run_chat_import(settings, a).created
    run_chat_import(settings, b)
    untouched = metadata_bytes(settings, whatsapp)
    whatsapp_entry = read_state(settings)["Anna"]

    report = run_chat_import(settings, b, refresh=True, reparse=True)

    assert report.refresh_refused == 0 and report.reparsed
    assert report.moved_aside == [] and report.already_present == 3
    assert metadata_bytes(settings, whatsapp) == untouched
    assert read_state(settings)["Anna"] == whatsapp_entry


def test_a_burst_recording_no_fingerprint_stays_ambiguous(tmp_path, settings):
    """No fingerprint and no platform: nothing says whose it is, so it is still counted.

    id: ADR-0005
    """
    a, b = exports(tmp_path, "two-messengers")
    for unit in run_chat_import(settings, a).created:
        recorded = metadata(settings, unit)
        recorded.pop("conversation_fingerprint")
        recorded.pop("platform")
        write_metadata(settings, unit, recorded)

    report = run_chat_import(settings, b)

    assert report.imported == 3 and report.unmatched == 3


def test_the_refresh_guard_reads_this_conversation_s_burst_for_a_shared_segment(
    tmp_path, settings_for
):
    """Path order put a same-named conversation's segment 1 first, and the guard read its opening.

    A burst recording no fingerprint, from another 'Anna', sorts before this
    conversation's: ``chat/`` before ``whatsapp/``.

    id: ADR-0005
    """
    settings = settings_for(tmp_path / "archive")
    a, b = exports(tmp_path, "one-messenger")
    run_chat_import(settings, a)
    elsewhere = settings_for(tmp_path / "elsewhere")
    [first, *_rest] = run_chat_import(elsewhere, b).created
    source = Path(elsewhere.output_dir) / first
    stray = (
        Path(settings.output_dir)
        / "chat"
        / "Anna"
        / Path(first).relative_to("whatsapp/Anna")
    )
    stray.parent.mkdir(parents=True)
    source.rename(stray)
    recorded = json.loads((stray / UNIT_METADATA_FILENAME).read_text(encoding="utf-8"))
    recorded.pop("conversation_fingerprint")
    (stray / UNIT_METADATA_FILENAME).write_text(json.dumps(recorded), encoding="utf-8")
    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    bursts = stored_bursts(storage, "Anna")
    assert bursts[0].unit_dir == stray and bursts[0].segment == 1

    agreed, rebuilt = refresh_agrees(bursts, fingerprint_of(a), "", storage.zone)

    assert (agreed, rebuilt) == (True, fingerprint_of(a))


# ---------------------------------------------------------------------------
# A state file keyed by name
# ---------------------------------------------------------------------------


def as_written_by_name(settings, entry: dict) -> None:
    """``chat_state.json`` as every version before this one wrote it: one entry, under the name."""
    write_state(
        settings,
        {
            "Anna": {
                key: entry[key]
                for key in entry
                if key not in ("platform", "conversation")
            }
        },
    )


def test_a_name_keyed_entry_keeps_its_threshold_and_another_conversation_gets_its_own(
    tmp_path, settings
):
    """id: ADR-0005"""
    a, b = exports(tmp_path, "two-messengers")
    run_chat_import(settings, a)
    legacy = dict(read_state(settings)["Anna"], threshold_seconds=7200.0)
    as_written_by_name(settings, legacy)
    by_name = read_state(settings)["Anna"]

    telegram = run_chat_import(settings, b)

    assert telegram.imported == 3 and not telegram.threshold_was_frozen
    assert read_state(settings)["Anna"] == by_name, "the frozen threshold is not lost"

    whatsapp = run_chat_import(settings, a)

    assert whatsapp.threshold_was_frozen and whatsapp.threshold == timedelta(hours=2)
    assert read_state(settings)["Anna"] == dict(by_name, platform="whatsapp")


def test_a_conversation_cut_at_the_name_s_threshold_keeps_it(tmp_path, settings):
    """Before this, every conversation under a name was cut at the one threshold there.

    A Telegram 'Anna' imported while the name's threshold was one hour is cut
    into six bursts; its own gaps would give three hours and three. Re-derived,
    its re-import would see three bursts where six are stored. It takes a copy
    instead, and the entry it copies from is left as it was.

    id: ADR-0005
    """
    whatsapp = write_chat_export(
        tmp_path / "a" / "Anna", conversation("whatsapp", "Anna", 12)
    )
    telegram = write_chat_export(
        tmp_path / "b" / "Anna", conversation("telegram", "Anna B", 20, late=True)
    )
    one_hour = {"Anna": {"threshold_seconds": 3600.0}}
    write_state(settings, one_hour)
    assert run_chat_import(settings, telegram).imported == 6
    write_state(settings, one_hour)
    run_chat_import(settings, whatsapp)
    as_written_by_name(settings, read_state(settings)["Anna"])
    by_name = read_state(settings)["Anna"]
    assert adaptive_threshold(read_conversation(telegram).messages) == timedelta(
        hours=3
    )

    again = run_chat_import(settings, telegram)

    assert again.threshold == timedelta(hours=1) and again.threshold_was_frozen
    assert (again.imported, again.changed, again.unmatched, again.already_present) == (
        0,
        0,
        0,
        6,
    )
    state = read_state(settings)
    assert state["Anna"] == by_name
    copied = state[f"Anna#{fingerprint_of(telegram)[:8]}"]
    assert copied["threshold_seconds"] == 3600.0 and copied["threshold_from"] == "Anna"
    assert (copied["conversation"], copied["platform"]) == ("Anna", "telegram")


def test_the_backfill_does_not_give_a_conversation_a_second_entry(tmp_path, settings):
    """id: ADR-0005"""
    state = {
        "Anna": {"threshold_seconds": 3600.0},
        "Anna#0123abcd": {
            "conversation": "Anna",
            "threshold_seconds": 10800.0,
            "conversation_fingerprint": "0123abcd" + "0" * 56,
        },
    }
    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)

    chat_state.fill_backfilled(storage, state, "Anna", "0123abcd" + "0" * 56)
    assert "conversation_fingerprint" not in state["Anna"]

    chat_state.fill_backfilled(storage, state, "Anna", "f" * 64)
    assert state["Anna"]["conversation_fingerprint"] == "f" * 64


# ---------------------------------------------------------------------------
# chat_state.json is never read as empty when it is only unreadable
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("broken", [b'{"Anna": {"threshold_se', b"[]", b"\xff\xfe"])
def test_an_unreadable_state_file_is_refused_and_kept(tmp_path, settings, broken):
    """id: ADR-0005"""
    a, _b = exports(tmp_path, "one-messenger")
    state_file = Path(settings.output_dir) / CHAT_STATE_FILENAME
    state_file.parent.mkdir(parents=True)
    state_file.write_bytes(broken)

    with pytest.raises(SystemExit) as refused:
        run_chat_import(settings, a)

    assert "chat_state.json exists but is not readable JSON" in str(refused.value.code)
    assert state_file.read_bytes() == broken
    assert units(settings) == []


def test_a_cut_write_of_the_state_file_keeps_the_stored_thresholds(
    tmp_path, settings, monkeypatch
):
    """id: ADR-0005"""
    storage = ArchiveStorage(settings.output_dir)
    chat_state.write_state(storage, {"Anna": {"threshold_seconds": 60}})
    real = Path.write_text

    def cut(path, data, *args, **kwargs):
        real(path, data[:5], *args, **kwargs)
        raise OSError("disk full")

    monkeypatch.setattr(Path, "write_text", cut)
    with pytest.raises(OSError):
        chat_state.write_state(storage, {"Anna": {"threshold_seconds": 120}})

    assert chat_state.load_chat_state(storage) == {"Anna": {"threshold_seconds": 60}}
