"""A chat re-import finds a burst by where it begins, and a parser fix is applied on request.

Four findings meet here, all about what a second import of one conversation
does to the first:

- [bug 86](../docs/bugs/index-and-chat.md): a parser correction changes the
  opening messages, so ``--refresh`` called the same export "a different
  conversation" and no fix could reach an archive already imported. The
  acceptance check written on the bug is ``TestBug86`` below, verbatim in
  intent: (a) a refresh alone still refuses, and says why; (b) the re-parse
  rewrites, moves the misdated bursts aside and records the new digest; (c) a
  plain refresh afterwards has nothing to change.
- review [RC6](../docs/AUDIT-2026-09-28.md#rc6): "Segment i of N" was part of
  every body, so a grown conversation re-imported added a second copy of its
  history.
- review [RC21](../docs/AUDIT-2026-09-28.md#rc21): Telegram's offsets were
  dropped, so the autumn's repeated hour came out in the wrong order.
- DECISIONS #32 for chat: a line is read in the zone the phone showed
  (``--zone`` for an export made abroad) and written in the archive's.

Every export is built here, in a temporary directory. Nothing reads a real one.
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import time

import pytest

from email_to_disk.acquire.chat import importer
from email_to_disk.acquire.chat.importer import (
    CHAT_STATE_FILENAME,
    ImportReport,
    conversation_fingerprint,
    message_lines,
    read_conversation,
    run_chat_import,
)
from email_to_disk.acquire.chat.messages import ChatConversation, ChatMessage
from email_to_disk.archive.layout import WHATSAPP
from email_to_disk.archive.storage import (
    ANALYSIS_FILENAME,
    BODY_FILENAME,
    UNIT_METADATA_FILENAME,
    ArchiveStorage,
)


@pytest.fixture
def settings(tmp_path, settings_for):
    return settings_for(tmp_path / "box")


def storage_of(settings) -> ArchiveStorage:
    return ArchiveStorage(settings.output_dir, zone=settings.time_zone)


def units(settings) -> list[str]:
    storage = storage_of(settings)
    return sorted(storage.relative_dir(unit) for unit in storage.list_unit_dirs())


def snapshot(settings) -> dict[str, bytes]:
    """Every file in the archive, hidden holding areas included."""
    root = Path(settings.output_dir)
    if not root.exists():
        return {}
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def metadata(settings, relative: str) -> dict:
    path = Path(settings.output_dir) / relative / UNIT_METADATA_FILENAME
    return json.loads(path.read_text(encoding="utf-8"))


def body(settings, relative: str) -> str:
    return (Path(settings.output_dir) / relative / BODY_FILENAME).read_text(
        encoding="utf-8"
    )


def chat_state(settings) -> dict:
    return json.loads(
        (Path(settings.output_dir) / CHAT_STATE_FILENAME).read_text(encoding="utf-8")
    )


def write_whatsapp(directory: Path, text: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "_chat.txt").write_text(text, encoding="utf-8")
    return directory


def as_written_before(settings) -> None:
    """Make every unit look as the tree before this change wrote it.

    The header carried the total, and ``date``/``ended_at`` had no offset.
    Both still have to be read, since every archive imported so far is this.
    """
    storage = storage_of(settings)
    for unit_dir in storage.list_unit_dirs():
        meta_path = unit_dir / UNIT_METADATA_FILENAME
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        body_path = unit_dir / BODY_FILENAME
        lines = body_path.read_text(encoding="utf-8").split("\n")
        index, total = meta["segment"], meta["segments_total"]
        assert lines[1].startswith(f"# Segment {index}: ")
        lines[1] = lines[1].replace(
            f"# Segment {index}: ", f"# Segment {index} of {total}: "
        )
        body_path.write_text("\n".join(lines), encoding="utf-8")
        meta["date"], meta["ended_at"] = meta["date"][:19], meta["ended_at"][:19]
        meta.pop("source_zone")
        meta_path.write_text(json.dumps(meta, indent=2), encoding="utf-8")


# ---------------------------------------------------------------------------
# Bug 86: a parser correction, applied on request
# ---------------------------------------------------------------------------

#: The export bug 86 was found with. A pasted appointment list inside Anna's
#: message: before wave 86 each pasted date line became a message of its own,
#: sender-less and dated days later (RC5).
BUG_86_EXPORT = (
    "12.03.24, 14:32 - Anna: Termine:\n"
    "15.03.24 10:00 Zahnarzt\n"
    "20.03.24 08:30 Treffen\n"
    "Bitte bestaetigen\n"
    "12.03.24, 14:40 - Bob: ok\n"
    "13.03.24, 09:00 - Anna: Danke\n"
)


def old_parse() -> ChatConversation:
    """What the parser before wave 86 read from ``BUG_86_EXPORT``: five messages."""
    conversation = ChatConversation(name="Chat Anna", platform=WHATSAPP)
    conversation.messages.extend(
        [
            ChatMessage(
                sent_at=datetime(2024, 3, 12, 14, 32), sender="Anna", text="Termine:"
            ),
            ChatMessage(
                sent_at=datetime(2024, 3, 15, 10, 0), sender="", text="Zahnarzt"
            ),
            ChatMessage(
                sent_at=datetime(2024, 3, 20, 8, 30),
                sender="",
                text="Treffen\nBitte bestaetigen",
            ),
            ChatMessage(sent_at=datetime(2024, 3, 12, 14, 40), sender="Bob", text="ok"),
            ChatMessage(
                sent_at=datetime(2024, 3, 13, 9, 0), sender="Anna", text="Danke"
            ),
        ]
    )
    return conversation


#: The two bursts the old parse made of pasted lines.
MISDATED = (
    "whatsapp/Chat-Anna/2024-03-15/2024-03-15_1000_Chat_Anna_0002_",
    "whatsapp/Chat-Anna/2024-03-20/2024-03-20_0830_Chat_Anna_0003_",
)


@pytest.fixture
def imported_before_wave_86(tmp_path, settings, monkeypatch):
    """Bug 86's archive: the export imported by the old parser, and analysed.

    Four units, the old digest in every unit and in ``chat_state.json``, and
    an ``analysis.json`` in each - the thing a wrong move would orphan.
    """
    source = write_whatsapp(tmp_path / "exports" / "Chat Anna", BUG_86_EXPORT)
    with monkeypatch.context() as patch:
        patch.setattr(
            importer, "read_conversation", lambda *args, **kwargs: old_parse()
        )
        run_chat_import(settings, source)
    as_written_before(settings)
    for relative in units(settings):
        (Path(settings.output_dir) / relative / ANALYSIS_FILENAME).write_text(
            "{}", encoding="utf-8"
        )
    return source


class TestBug86:
    def test_the_fixture_is_the_archive_the_bug_describes(
        self, settings, imported_before_wave_86
    ):
        """id: ADR-0005"""
        old = conversation_fingerprint(old_parse().messages)
        new = conversation_fingerprint(
            read_conversation(imported_before_wave_86).messages
        )

        # The digests in the bug's own evidence, to twelve characters.
        assert (old[:12], new[:12]) == ("b21c2bd293c1", "03124e386631")
        assert len(units(settings)) == 4
        assert [u for u in units(settings) if u.startswith(MISDATED)] == [
            u for u in units(settings) if "_0002_" in u or "_0003_" in u
        ]
        assert chat_state(settings)["Chat Anna"]["conversation_fingerprint"] == old

    def test_a_refresh_alone_still_refuses_and_names_the_re_parse(
        self, settings, imported_before_wave_86, capsys
    ):
        """(a) What must not change: a refusal still writes nothing.

        id: ADR-0005
        """
        before = snapshot(settings)
        capsys.readouterr()

        report = run_chat_import(settings, imported_before_wave_86, refresh=True)

        out = capsys.readouterr().out
        assert report.refresh_refused == 4
        assert "holds a different conversation" in out
        assert "stored fingerprint(s) b21c2bd293c1, this export 03124e386631" in out
        assert "because the parser changed" in out and "--refresh --reparse" in out
        assert snapshot(settings) == before

    def test_the_re_parse_rewrites_moves_aside_and_records_the_new_digest(
        self, settings, imported_before_wave_86
    ):
        """(b) The bursts are rewritten in place, the two misdated ones go
        aside with their analyses, and the new digest replaces the old one.

        id: ADR-0005
        """
        first = units(settings)[0]
        misdated = [u for u in units(settings) if u.startswith(MISDATED)]
        new = conversation_fingerprint(
            read_conversation(imported_before_wave_86).messages
        )
        old = conversation_fingerprint(old_parse().messages)

        report = run_chat_import(
            settings, imported_before_wave_86, refresh=True, reparse=True
        )

        assert report.reparsed and report.refreshed == 2 and report.imported == 0
        assert sorted(report.moved_aside) == misdated
        remaining = units(settings)
        assert len(remaining) == 2 and not [
            u for u in remaining if u.startswith(MISDATED)
        ]
        # Rewritten in place: same folder, analysis kept for --redo-changed-sources.
        assert first in remaining
        assert (Path(settings.output_dir) / first / ANALYSIS_FILENAME).exists()
        assert (
            "[2024-03-12 14:32] Anna: Termine:\n15.03.24 10:00 Zahnarzt\n20.03.24 08:30 Treffen\n"
            "Bitte bestaetigen\n[2024-03-12 14:40] Bob: ok\n"
        ) in body(settings, first)
        # Moved, never deleted, and the analysis went with its unit.
        [holding] = Path(settings.output_dir).glob(".superseded-reparse-*")
        for relative in misdated:
            assert (holding / relative / ANALYSIS_FILENAME).exists()
            assert (holding / relative / BODY_FILENAME).exists()
        state = chat_state(settings)["Chat Anna"]
        assert state["conversation_fingerprint"] == new
        assert state["replaced_fingerprint"] == old
        assert state["reparsed_at"]
        assert {
            metadata(settings, u)["conversation_fingerprint"] for u in remaining
        } == {new}

    def test_after_the_re_parse_a_plain_refresh_has_nothing_to_change(
        self, settings, imported_before_wave_86
    ):
        """(c)

        id: ADR-0005
        """
        run_chat_import(settings, imported_before_wave_86, refresh=True, reparse=True)
        before = snapshot(settings)

        report = run_chat_import(settings, imported_before_wave_86, refresh=True)

        assert report.refresh_refused == 0
        assert (report.refreshed, report.metadata_refreshed, report.imported) == (
            0,
            0,
            0,
        )
        assert report.already_present == 2
        assert snapshot(settings) == before

    def test_a_dry_run_prints_the_plan_and_writes_nothing(
        self, settings, imported_before_wave_86, capsys
    ):
        """id: ADR-0005"""
        before = snapshot(settings)
        capsys.readouterr()

        report = run_chat_import(
            settings, imported_before_wave_86, refresh=True, reparse=True, dry_run=True
        )

        out = capsys.readouterr().out
        assert "stored fingerprint(s) b21c2bd293c1, this export 03124e386631" in out
        assert "2 burst(s) in this parse; 4 imported before." in out
        assert "2024-03-12 14:32  1 -> 2 message(s), rewritten in place" in out
        assert f"moved aside: {MISDATED[0]}" in out
        assert "and its analysis, outside this export" in out
        assert "Dry run: nothing was written." in out
        assert snapshot(settings) == before
        assert report.refreshed == 0 and report.moved_aside == []

    def test_a_digest_that_outlived_its_units_is_replaced(
        self, settings, imported_before_wave_86
    ):
        """The bug's fourth step: every unit deleted and imported again, and
        the old digest in ``chat_state.json`` still refused the refresh,
        because ``remember_fingerprint`` only ever fills a gap.

        id: ADR-0005
        """
        for relative in units(settings):
            shutil.rmtree(Path(settings.output_dir) / relative)
        run_chat_import(settings, imported_before_wave_86)
        assert (
            run_chat_import(
                settings, imported_before_wave_86, refresh=True
            ).refresh_refused
            == 2
        )

        reparsed = run_chat_import(
            settings, imported_before_wave_86, refresh=True, reparse=True
        )
        after = run_chat_import(settings, imported_before_wave_86, refresh=True)

        assert reparsed.moved_aside == [] and reparsed.refreshed == 0
        assert after.refresh_refused == 0 and after.already_present == 2

    def test_reparse_is_given_with_refresh(
        self, settings, imported_before_wave_86, capsys
    ):
        """id: ADR-0005"""
        before = snapshot(settings)
        capsys.readouterr()

        run_chat_import(settings, imported_before_wave_86, reparse=True)

        assert "given with --refresh" in capsys.readouterr().out
        assert snapshot(settings) == before


class TestAReparseStillRefusesAnotherConversation:
    """The guard's other half: a re-parse corrects how one conversation was
    read. It must not become a way to overwrite a different one that happens
    to have been unpacked under the same folder name."""

    def test_nobody_who_spoke_before_speaks_now(self, tmp_path, settings, capsys):
        """id: ADR-0005"""
        write_whatsapp(
            tmp_path / "a" / "chat",
            "12.03.24, 14:32 - Anna: hallo\n12.03.24, 14:40 - Bob: ok\n",
        )
        run_chat_import(settings, tmp_path / "a" / "chat")
        other = write_whatsapp(
            tmp_path / "b" / "chat",
            "04.06.24, 08:15 - Bea: Miete ist raus\n04.06.24, 08:16 - Timo: danke\n",
        )
        before = snapshot(settings)
        capsys.readouterr()

        report = run_chat_import(settings, other, refresh=True, reparse=True)

        out = capsys.readouterr().out
        assert "Refusing --reparse for 'chat'" in out and "Anna, Bob" in out
        assert report.refresh_refused == 1
        assert snapshot(settings) == before

    def test_a_stored_parse_it_begins_none_of(self, tmp_path, settings, capsys):
        """Anna speaks in both, so the participants pass. What gives it away is
        that this export begins its own bursts and none of the other's.

        id: ADR-0005
        """
        write_whatsapp(
            tmp_path / "a" / "chat",
            "12.03.24, 14:32 - Anna: hallo\n12.03.24, 14:40 - Bob: ok\n",
        )
        run_chat_import(settings, tmp_path / "a" / "chat")
        other = write_whatsapp(
            tmp_path / "b" / "chat",
            "04.06.24, 08:15 - Anna: Miete ist raus\n04.06.24, 08:16 - Carla: danke\n",
        )
        run_chat_import(
            settings, other
        )  # the refusal's own advice: import it as new units
        assert len(units(settings)) == 2
        before = snapshot(settings)
        capsys.readouterr()

        report = run_chat_import(settings, other, refresh=True, reparse=True)

        out = capsys.readouterr().out
        assert "Refusing --reparse for 'chat'" in out
        assert "another conversation unpacked under the same folder name" in out
        assert report.refresh_refused == 2
        assert snapshot(settings) == before


# ---------------------------------------------------------------------------
# RC6: a burst is found by where it begins, not by "Segment i of N"
# ---------------------------------------------------------------------------


def three_bursts(directory: Path, *, fourth: bool = False) -> Path:
    days = [(12, "Anna", "erste"), (13, "Bob", "zweite"), (14, "Anna", "dritte")]
    if fourth:
        days.append((15, "Bob", "vierte"))
    lines = []
    for day, who, word in days:
        lines += [
            f"{day}.03.24, 09:00 - {who}: {word} a",
            f"{day}.03.24, 09:05 - {who}: {word} b",
        ]
    return write_whatsapp(directory, "\n".join(lines) + "\n")


class TestRC6:
    def test_an_archive_under_the_old_header_is_not_imported_again(
        self, tmp_path, settings
    ):
        """The first run of this version meets bodies that say "Segment 2 of 3".
        Compared whole, every one of them would be new, and the archive would
        double one last time.

        id: ADR-0005
        """
        run_chat_import(settings, three_bursts(tmp_path / "chat"))
        as_written_before(settings)
        before = units(settings)

        report = run_chat_import(settings, three_bursts(tmp_path / "chat", fourth=True))

        assert (report.imported, report.already_present, report.changed) == (1, 3, 0)
        assert len(units(settings)) == 4 and set(before) < set(units(settings))

    def test_the_copies_an_earlier_re_import_made_are_counted_and_a_re_parse_moves_them(
        self, tmp_path, settings, capsys
    ):
        """What RC6 left behind: "Adding one day took 5 units to 11". Each
        burst sits in the archive twice, the copy made under the new total.
        The analysed copy is the one kept.

        id: ADR-0005
        """
        source = three_bursts(tmp_path / "chat")
        run_chat_import(settings, source)
        as_written_before(settings)
        storage = storage_of(settings)
        originals = units(settings)
        for relative in originals:
            original = Path(settings.output_dir) / relative
            (original / ANALYSIS_FILENAME).write_text("{}", encoding="utf-8")
            copy = original.with_name(original.name[:-9] + "cffffffff")
            shutil.copytree(original, copy)
            (copy / ANALYSIS_FILENAME).unlink()
            text = (copy / BODY_FILENAME).read_text(encoding="utf-8")
            (copy / BODY_FILENAME).write_text(
                text.replace(" of 3: ", " of 4: "), encoding="utf-8"
            )
        assert len(storage.list_unit_dirs()) == 6
        capsys.readouterr()

        plain = run_chat_import(settings, source)

        assert (plain.imported, plain.already_present) == (0, 3)
        assert (plain.unmatched, plain.duplicates) == (3, 3)
        assert "3 of them a second copy of one that does" in capsys.readouterr().out
        assert len(storage.list_unit_dirs()) == 6

        report = run_chat_import(settings, source, refresh=True, reparse=True)

        assert units(settings) == originals
        assert sorted(report.moved_aside) == sorted(
            u[:-9] + "cffffffff" for u in originals
        )


# ---------------------------------------------------------------------------
# RC21: Telegram states its offsets, and the repeated hour keeps its order
# ---------------------------------------------------------------------------


def telegram_line(ident: str, title: str, sender: str, text: str) -> str:
    return (
        f'<div class="message default clearfix" id="{ident}"><div class="body">'
        f'<div class="pull_right date details" title="{title}">x</div>'
        f'<div class="from_name">{sender}</div><div class="text">{text}</div></div></div>'
    )


def test_the_repeated_autumn_hour_keeps_its_order(tmp_path, settings):
    """On 27 October 2024 Berlin went from 03:00 back to 02:00, so 02:20
    happened twice. Telegram says which: +02:00 is the first, +01:00 the
    second. With the offset dropped, "nach der Umstellung" sorted before a
    message written half an hour earlier.

    id: ADR-0005
    """
    source = tmp_path / "Telegram Anna"
    source.mkdir()
    (source / "messages.html").write_text(
        "<html><body>"
        + telegram_line(
            "message1", "27.10.2024 02:10:00 UTC+02:00", "Anna", "vor der Umstellung"
        )
        + telegram_line(
            "message2", "27.10.2024 02:50:00 UTC+02:00", "Bob", "kurz vor drei"
        )
        + telegram_line(
            "message3", "27.10.2024 02:20:00 UTC+01:00", "Anna", "nach der Umstellung"
        )
        + "</body></html>",
        encoding="utf-8",
    )

    conversation = read_conversation(source)
    run_chat_import(settings, source)

    assert [m.text for m in conversation.messages] == [
        "vor der Umstellung",
        "kurz vor drei",
        "nach der Umstellung",
    ]
    [unit] = units(settings)
    assert message_lines(body(settings, unit)).lstrip("\n") == (
        "[2024-10-27 02:10] Anna: vor der Umstellung\n"
        "[2024-10-27 02:50] Bob: kurz vor drei\n"
        "[2024-10-27 02:20] Anna: nach der Umstellung\n"
    )
    stored = metadata(settings, unit)
    assert (stored["date"], stored["ended_at"]) == (
        "2024-10-27T02:10:00+02:00",
        "2024-10-27T02:20:00+01:00",
    )


# ---------------------------------------------------------------------------
# DECISIONS #32: read on the phone's clock, written on the archive's
# ---------------------------------------------------------------------------

#: One conversation, as a phone in Berlin and a phone in New York exported it.
#: On 12 March 2024 New York was already on summer time (UTC-4) and Berlin not
#: yet (UTC+1): five hours apart, so 20:30 there was 01:30 the next day here -
#: the day the archive files it under is not the day the phone showed.
IN_BERLIN = "13.03.24, 01:30 - Anna: Bist du gelandet?\n13.03.24, 01:45 - Ralf: Ja, gerade eben\n"
IN_NEW_YORK = "12.03.24, 20:30 - Anna: Bist du gelandet?\n12.03.24, 20:45 - Ralf: Ja, gerade eben\n"


class TestTheExportsClock:
    def test_an_export_made_abroad_is_written_on_the_archive_s_clock(
        self, tmp_path, settings
    ):
        """id: ADR-0005"""
        source = write_whatsapp(tmp_path / "ny" / "Chat Ralf", IN_NEW_YORK)

        run_chat_import(settings, source, zone="America/New_York")

        [unit] = units(settings)
        assert unit.startswith(
            "whatsapp/Chat-Ralf/2024-03-13/2024-03-13_0130_Chat_Ralf_0001_"
        )
        assert message_lines(body(settings, unit)).lstrip("\n") == (
            "[2024-03-13 01:30] Anna: Bist du gelandet?\n[2024-03-13 01:45] Ralf: Ja, gerade eben\n"
        )
        stored = metadata(settings, unit)
        assert stored["date"] == "2024-03-13T01:30:00+01:00"
        assert stored["ended_at"] == "2024-03-13T01:45:00+01:00"
        assert stored["subject"] == "Chat Ralf 2024-03-13"
        assert stored["source_zone"] == "America/New_York"

    def test_and_matches_the_same_conversation_exported_at_home(
        self, tmp_path, settings
    ):
        """The point of writing on one clock: the second export is the same
        conversation, not a new one beside it.

        id: ADR-0005
        """
        run_chat_import(
            settings,
            write_whatsapp(tmp_path / "ny" / "Chat Ralf", IN_NEW_YORK),
            zone="America/New_York",
        )

        report = run_chat_import(
            settings, write_whatsapp(tmp_path / "home" / "Chat Ralf", IN_BERLIN)
        )

        assert (report.imported, report.already_present) == (0, 1)
        assert len(units(settings)) == 1
        assert conversation_fingerprint(
            read_conversation(
                tmp_path / "ny" / "Chat Ralf", zone="America/New_York"
            ).messages
        ) == conversation_fingerprint(
            read_conversation(tmp_path / "home" / "Chat Ralf").messages
        )

    def test_the_zone_is_not_remembered(self, tmp_path, settings):
        """It is a property of one export. The same file read without it is
        read on the archive's clock, which is a different conversation.

        id: ADR-0005
        """
        source = write_whatsapp(tmp_path / "ny" / "Chat Ralf", IN_NEW_YORK)
        run_chat_import(settings, source, zone="America/New_York")
        before = snapshot(settings)

        forgotten = run_chat_import(settings, source, refresh=True)
        again = run_chat_import(settings, source, refresh=True, zone="America/New_York")

        assert forgotten.refresh_refused == 1
        assert again.refresh_refused == 0 and again.already_present == 1
        assert snapshot(settings) == before

    def test_an_unknown_zone_is_refused_before_anything_is_written(
        self, tmp_path, settings, capsys
    ):
        """id: ADR-0005"""
        source = write_whatsapp(tmp_path / "Chat Ralf", IN_BERLIN)

        report = run_chat_import(settings, source, zone="Mars/Olympus_Mons")

        assert "is not a time zone this machine knows" in capsys.readouterr().out
        assert report.imported == 0 and snapshot(settings) == {}

    def test_the_cli_passes_zone_and_reparse(self, tmp_path, settings, monkeypatch):
        """id: ADR-0005"""
        from email_to_disk.cli import build_parser, run_import_chat

        seen: dict = {}

        def fake(settings, source, **options):
            seen.update(options)
            return ImportReport()

        monkeypatch.setattr(importer, "run_chat_import", fake)
        args = build_parser().parse_args(
            [
                "import-chat",
                "--from",
                str(tmp_path),
                "--zone",
                "America/New_York",
                "--refresh",
                "--reparse",
            ]
        )
        run_import_chat(settings, args)

        assert (seen["zone"], seen["reparse"], seen["refresh"]) == (
            "America/New_York",
            True,
            True,
        )


@contextmanager
def machine_zone(name: str):
    """Run as if the machine's own clock were ``name``. POSIX only."""
    previous = os.environ.get("TZ")
    os.environ["TZ"] = name
    time.tzset()
    try:
        yield
    finally:
        if previous is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = previous
        time.tzset()


@pytest.mark.skipif(not hasattr(time, "tzset"), reason="needs POSIX tzset")
def test_the_machine_s_own_zone_changes_nothing(tmp_path, settings_for):
    """RP2's root, for chat: the same export imported on machines in three
    zones files and writes identically.

    id: ADR-0005
    """
    seen = []
    for name in ("Europe/Berlin", "America/New_York", "Asia/Kathmandu"):
        settings = settings_for(tmp_path / name.replace("/", "_"))
        with machine_zone(name):
            run_chat_import(
                settings,
                three_bursts(tmp_path / name.replace("/", "_") / "src" / "chat"),
            )
        seen.append(
            [
                (u, message_lines(body(settings, u)), metadata(settings, u)["date"])
                for u in units(settings)
            ]
        )

    assert seen[0] == seen[1] == seen[2]
    assert seen[0][0][2] == "2024-03-12T09:00:00+01:00"
