"""The analysis side of one declared zone (DECISIONS #32 (a)).

A stored send time now comes in three shapes: a mail's, with the sender's own
offset; a chat burst's or an imported file's, in the declared zone; and a
legacy naive one written before the decision, which is read in the declared
zone. Every reader here orders them as instants, files them by the declared
zone's day and month, and shows the sender's own clock only where it differs.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from types import SimpleNamespace

from email_to_disk.analysis import store
from email_to_disk.analysis.analyzers.structured import build_extraction_prompt
from email_to_disk.analysis.conversations import build_conversations
from email_to_disk.analysis.pipeline import render_mailbox
from email_to_disk.analysis.render import render_email_summary, render_master_timeline
from email_to_disk.analysis.schema import SCHEMA_VERSION, EmailAnalysis, Participant
from email_to_disk.analysis.shards import build_shards
from email_to_disk.analysis.threads import build_thread_graph, load_thread_messages
from email_to_disk.archive.storage import UNIT_METADATA_FILENAME, ArchiveStorage

# In instant order. As text they sort UTC_LATE, LEGACY, CHAT, KATHMANDU.
LEGACY = "2024-03-13T23:40:00"  # naive, pre-#32: Berlin wall time, 22:40 UTC
CHAT = "2024-03-14T00:10:00+01:00"  # already in the declared zone: 23:10 UTC
KATHMANDU = "2024-03-14T05:00:00+05:45"  # 23:15 UTC
UTC_LATE = "2024-03-13T23:30:00+00:00"  # a UTC server's stamp: 23:30 UTC

STAMPS = {"legacy": LEGACY, "chat": CHAT, "kathmandu": KATHMANDU, "utc": UTC_LATE}
INSTANT_ORDER = ["legacy", "chat", "kathmandu", "utc"]


def analysis(folder: str, sent_at: str) -> EmailAnalysis:
    return EmailAnalysis(
        schema_version=SCHEMA_VERSION,
        message_uid=folder,
        sent_at=sent_at,
        subject=f"about {folder}",
        language="German",
        participants=(Participant("Anna", "anna@example.test", "sender"),),
        gist=f"gist of {folder}",
        events=(),
        action_items=(),
        model="gemma4:12b",
        generated_at="2024-06-01T00:00:00",
        folder=folder,
    )


def folder(name: str) -> str:
    """A unit folder name: `list_unit_dirs` takes a directory with a `_` for one."""
    return f"2024-03-13_0000_{name}_1"


def archive(root: Path, zone: str = "Europe/Berlin") -> ArchiveStorage:
    """Four units in one thread: ``legacy`` is the root, the others reply to it."""
    for name, stamp in STAMPS.items():
        unit = root / folder(name)
        unit.mkdir(parents=True)
        (unit / "message_body.txt").write_text(f"body of {name}", encoding="utf-8")
        metadata = {
            "kind": "mail",
            "subject": f"about {name}",
            "date": stamp,
            "message_id": f"<{name}@example.test>",
            "in_reply_to": [] if name == "legacy" else ["<legacy@example.test>"],
            "references": [],
        }
        (unit / UNIT_METADATA_FILENAME).write_text(
            json.dumps(metadata), encoding="utf-8"
        )
        store.save(unit, analysis(folder(name), stamp))
    return ArchiveStorage(root, zone=zone)


def messages_order(document: str) -> list[str]:
    return [line for line in document.splitlines() if line.startswith("### [")]


def test_a_thread_is_ordered_by_the_instant_on_a_mixed_archive(tmp_path):
    """id: ADR-0007"""
    storage = archive(tmp_path)
    graph = build_thread_graph(load_thread_messages(storage))

    [conversation] = build_conversations(graph, storage)

    assert conversation.message_keys == [folder(name) for name in INSTANT_ORDER]
    latencies = {child: seconds for child, _parent, seconds in graph.reply_latencies()}
    assert latencies == {
        folder("chat"): 1800.0,
        folder("kathmandu"): 2100.0,
        folder("utc"): 3000.0,
    }


def test_the_messages_section_is_in_sending_order_with_the_senders_clock_where_it_differs():
    """id: ADR-0007"""
    document = render_master_timeline([analysis(n, s) for n, s in STAMPS.items()])

    assert messages_order(document) == [
        "### [2024-03-13 23:40:00] about legacy",
        "### [2024-03-14 00:10:00] about chat",
        "### [2024-03-14 00:15:00 (sent 2024-03-14 05:00:00 +05:45)] about kathmandu",
        "### [2024-03-14 00:30:00 (sent 2024-03-13 23:30:00 +00:00)] about utc",
    ]


def test_another_declared_zone_moves_the_clock_it_is_shown_in():
    """id: ADR-0007"""
    document = render_master_timeline(
        [analysis("utc", UTC_LATE)], zone="America/New_York"
    )
    assert (
        "### [2024-03-13 19:30:00 (sent 2024-03-13 23:30:00 +00:00)] about utc"
        in document
    )


def test_the_unit_summary_says_when_in_the_declared_zone():
    """id: ADR-0007"""
    summary = render_email_summary(analysis("utc", UTC_LATE))
    assert (
        "- **Sent:** 2024-03-14 00:30:00 (sent 2024-03-13 23:30:00 +00:00)" in summary
    )
    legacy = render_email_summary(analysis("legacy", LEGACY))
    assert "- **Sent:** 2024-03-13 23:40:00" in legacy


def test_a_message_is_shelved_under_the_month_it_was_sent_in_the_declared_zone():
    """id: ADR-0007"""
    last_night_of_march = analysis(
        "late", "2024-03-31T22:30:00+00:00"
    )  # 00:30 on 1 April

    berlin = {s.key: s for s in build_shards([last_night_of_march])}
    new_york = {
        s.key: s for s in build_shards([last_night_of_march], zone="America/New_York")
    }

    assert [k for k, s in berlin.items() if s.messages] == ["2024-04"]
    assert [k for k, s in new_york.items() if s.messages] == ["2024-03"]


def test_the_prompt_shows_the_writers_own_clock_in_the_shape_it_always_had():
    """It resolves "morgen": the sender's day, not the archive's.

    id: ADR-0007
    """
    mail = build_extraction_prompt(
        SimpleNamespace(subject="s", sent_at=UTC_LATE, date_str=""), "body.txt", "x"
    )
    assert "Message timestamp: 2024-03-13T23:30:00\n" in mail
    assert "+00:00" not in mail

    legacy = build_extraction_prompt(
        SimpleNamespace(subject="s", sent_at=LEGACY, date_str=""), "body.txt", "x"
    )
    assert "Message timestamp: 2024-03-13T23:40:00\n" in legacy


def test_render_writes_summaries_in_the_configured_zone(tmp_path, settings_for):
    """id: ADR-0007"""
    archive(tmp_path)
    render_mailbox(settings_for(tmp_path, time_zone="America/New_York"))

    summary = (tmp_path / folder("utc") / "unit_summary.md").read_text(encoding="utf-8")
    assert (
        "- **Sent:** 2024-03-13 19:30:00 (sent 2024-03-13 23:30:00 +00:00)" in summary
    )


def test_the_machines_own_zone_changes_nothing(tmp_path, settings_for, monkeypatch):
    """id: ADR-0007"""
    storage = archive(tmp_path)
    render_mailbox(settings_for(tmp_path))
    berlin_machine = (tmp_path / "MASTER_TIMELINE.md").read_text(encoding="utf-8")
    shards = sorted(p.name for p in (tmp_path / "timeline").iterdir())

    monkeypatch.setenv("TZ", "America/New_York")
    time.tzset()
    try:
        render_mailbox(settings_for(tmp_path))
        graph = build_thread_graph(load_thread_messages(storage))
        [conversation] = build_conversations(graph, storage)
    finally:
        monkeypatch.undo()
        time.tzset()

    assert (tmp_path / "MASTER_TIMELINE.md").read_text(
        encoding="utf-8"
    ) == berlin_machine
    assert sorted(p.name for p in (tmp_path / "timeline").iterdir()) == shards
    assert conversation.message_keys == [folder(name) for name in INSTANT_ORDER]
