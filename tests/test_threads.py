"""Conversation reconstruction from threading headers.

The fixture mailbox has one clean 4-message chain. Everything that makes real
mail hard - absent In-Reply-To, truncated References, dangling parents, cycles,
duplicate and missing Message-IDs - is constructed here, because the point of
this module is surviving those and a corpus that never exhibits them proves
nothing.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from email_to_disk.archive.storage import UNIT_METADATA_FILENAME, ArchiveStorage
from email_to_disk.analysis.threads import (
    LINK_CYCLE,
    LINK_DANGLING,
    LINK_IN_REPLY_TO,
    LINK_REFERENCES,
    LINK_ROOT,
    ThreadMessage,
    build_thread_graph,
    format_report,
    load_thread_messages,
    summarise,
)


def msg(key: str, message_id: str = "", **kwargs) -> ThreadMessage:
    return ThreadMessage(
        key=key,
        message_id=message_id,
        in_reply_to=tuple(kwargs.pop("in_reply_to", ())),
        references=tuple(kwargs.pop("references", ())),
        subject=kwargs.pop("subject", ""),
        sender=kwargs.pop("sender", ""),
        sent_at=kwargs.pop("sent_at", ""),
    )


# ---------------------------------------------------------------------------
# Parent resolution
# ---------------------------------------------------------------------------


def test_in_reply_to_is_preferred_over_references():
    """In-Reply-To names the direct parent; References names the whole chain.
    Taking the chain's tail when a direct pointer exists would attach a reply
    to its grandparent whenever a client sends both.

    id: ADR-0007
    """
    graph = build_thread_graph(
        [
            msg("a", "id-a"),
            msg("b", "id-b", references=["id-a"]),
            msg("c", "id-c", in_reply_to=["id-b"], references=["id-a", "id-b"]),
        ]
    )
    assert graph.parents["c"].parent_key == "b"
    assert graph.parents["c"].reason == LINK_IN_REPLY_TO


def test_references_tail_is_used_when_in_reply_to_is_absent():
    """References is ordered oldest-to-newest, so its last entry is the nearest
    ancestor - and clients that truncate drop from the front, so the tail is
    also the part most likely to have survived.

    id: ADR-0007
    """
    graph = build_thread_graph(
        [
            msg("a", "id-a"),
            msg("b", "id-b", references=["id-a"]),
            msg("c", "id-c", references=["id-a", "id-b"]),
        ]
    )
    assert graph.parents["c"].parent_key == "b"
    assert graph.parents["c"].reason == LINK_REFERENCES


def test_a_message_naming_nothing_is_a_root():
    """id: ADR-0007"""
    graph = build_thread_graph([msg("a", "id-a")])
    assert graph.parents["a"].reason == LINK_ROOT
    assert graph.parents["a"].parent_key == ""


# ---------------------------------------------------------------------------
# Degrading gracefully
# ---------------------------------------------------------------------------


def test_a_reply_to_a_message_outside_the_archive_is_dangling_not_a_root():
    """The distinction is the whole point: "this reply's parent is missing" and
    "this message started a conversation" are different facts, and collapsing
    them would silently invent a root.

    id: ADR-0007
    """
    graph = build_thread_graph([msg("b", "id-b", in_reply_to=["id-never-exported"])])
    link = graph.parents["b"]
    assert link.reason == LINK_DANGLING
    assert link.parent_key == ""
    assert link.parent_id == "id-never-exported"
    assert link.present is False


def test_replies_sharing_an_absent_ancestor_still_group_together():
    """Two replies to a message this archive never exported are still one
    conversation. Grouping on named identifiers rather than on resolved edges
    is what makes a missing ancestor a visible gap instead of a split.

    id: ADR-0007
    """
    graph = build_thread_graph(
        [
            msg("b", "id-b", in_reply_to=["id-missing"]),
            msg("c", "id-c", in_reply_to=["id-missing"]),
        ]
    )
    assert len(graph.threads) == 1
    assert graph.threads[0].size() == 2
    assert graph.threads[0].missing_ancestors == {"id-missing"}


def test_truncated_references_still_group_into_one_conversation():
    """Some clients keep only the root in References. The chain is broken but
    the conversation is not.

    id: ADR-0007
    """
    graph = build_thread_graph(
        [
            msg("a", "id-a"),
            msg("b", "id-b", in_reply_to=["id-a"], references=["id-a"]),
            msg("c", "id-c", in_reply_to=["id-b"], references=["id-a"]),
            msg("d", "id-d", in_reply_to=["id-c"], references=["id-a"]),
        ]
    )
    assert len(graph.threads) == 1
    assert graph.threads[0].size() == 4


def test_a_cycle_is_broken_rather_than_hung_on():
    """Clients that rewrite identifiers can leave two messages each naming the
    other. One edge is demoted and marked; the corpus is not refused.

    id: ADR-0007
    """
    graph = build_thread_graph(
        [
            msg("a", "id-a", in_reply_to=["id-b"]),
            msg("b", "id-b", in_reply_to=["id-a"]),
        ]
    )
    reasons = {graph.parents["a"].reason, graph.parents["b"].reason}
    assert LINK_CYCLE in reasons
    assert graph.roots(), "breaking the cycle must leave a reachable root"
    assert len(graph.threads) == 1


def test_a_three_message_cycle_also_terminates():
    """id: ADR-0007"""
    graph = build_thread_graph(
        [
            msg("a", "id-a", in_reply_to=["id-c"]),
            msg("b", "id-b", in_reply_to=["id-a"]),
            msg("c", "id-c", in_reply_to=["id-b"]),
        ]
    )
    assert any(link.reason == LINK_CYCLE for link in graph.parents.values())
    assert graph.roots()


def test_a_message_citing_itself_does_not_become_its_own_parent():
    """id: ADR-0007"""
    graph = build_thread_graph([msg("a", "id-a", in_reply_to=["id-a"])])
    assert graph.parents["a"].parent_key != "a"


def test_a_message_citing_itself_is_a_root_not_a_dangling_gap():
    """Audit ACQ-8: In-Reply-To naming this message was dangling, present=False,
    while missing_ancestors correctly said nothing was missing.

    id: ADR-0007
    """
    graph = build_thread_graph([msg("a", "id-a", in_reply_to=["id-a"])])
    link = graph.parents["a"]
    assert link.reason == LINK_ROOT
    assert link.parent_key == ""
    assert link.present is False
    assert summarise(graph)["gaps"]["missing_ancestors"] == []
    assert summarise(graph)["edges"]["dangling"] == 0


# ---------------------------------------------------------------------------
# Identity is never fabricated
# ---------------------------------------------------------------------------


def test_a_message_without_a_message_id_is_kept_and_gets_no_synthetic_one():
    """Absent header, absent edge. Inventing an identifier here would create a
    second, incompatible notion of "the same message".

    id: ADR-0007
    """
    graph = build_thread_graph([msg("a", ""), msg("b", "id-b")])
    assert graph.messages["a"].message_id == ""
    assert summarise(graph)["messages"]["without_message_id"] == 1


def test_a_message_without_a_message_id_can_still_be_a_child():
    """id: ADR-0007"""
    graph = build_thread_graph(
        [
            msg("a", "id-a"),
            msg("b", "", in_reply_to=["id-a"]),
        ]
    )
    assert graph.parents["b"].parent_key == "a"


def test_duplicate_message_ids_are_reported_not_silently_merged():
    """An id that identifies two messages breaks the assumption every edge
    rests on, so it is surfaced rather than hidden behind first-wins.

    id: ADR-0007
    """
    graph = build_thread_graph(
        [
            msg("a", "shared-id"),
            msg("b", "shared-id"),
            msg("c", "id-c", in_reply_to=["shared-id"]),
        ]
    )
    assert "shared-id" in graph.duplicate_ids
    assert graph.parents["c"].parent_key == "a"  # first wins, deterministically
    assert graph.duplicate_ids["shared-id"][0] == "a"
    assert set(graph.duplicate_ids["shared-id"]) == {"a", "b"}
    report = format_report(graph)
    assert "kept a" in report
    assert "also b" in report


# ---------------------------------------------------------------------------
# Derived questions
# ---------------------------------------------------------------------------


def test_unanswered_reports_messages_nobody_replied_to():
    """id: ADR-0007"""
    graph = build_thread_graph(
        [
            msg("a", "id-a"),
            msg("b", "id-b", in_reply_to=["id-a"]),
            msg("lonely", "id-lonely"),
        ]
    )
    assert graph.unanswered() == ["b", "lonely"]


def test_reply_latency_is_measured_between_a_child_and_its_parent():
    """id: ADR-0007"""
    graph = build_thread_graph(
        [
            msg("a", "id-a", sent_at="2024-01-29T09:00:00"),
            msg("b", "id-b", in_reply_to=["id-a"], sent_at="2024-01-30T10:15:00"),
        ]
    )
    latencies = graph.reply_latencies()
    assert len(latencies) == 1
    assert latencies[0][2] == pytest.approx(25.25 * 3600)


def test_an_edge_with_an_unusable_date_is_omitted_not_counted_as_zero():
    """A zero would quietly drag every average toward it.

    id: ADR-0007
    """
    graph = build_thread_graph(
        [
            msg("a", "id-a", sent_at=""),
            msg("b", "id-b", in_reply_to=["id-a"], sent_at="2024-01-30T10:15:00"),
            msg("c", "id-c", in_reply_to=["id-b"], sent_at="not a date"),
        ]
    )
    assert graph.reply_latencies() == []


def test_a_negative_latency_is_kept_because_it_means_the_clocks_disagree():
    """id: ADR-0007"""
    graph = build_thread_graph(
        [
            msg("a", "id-a", sent_at="2024-01-30T10:00:00"),
            msg("b", "id-b", in_reply_to=["id-a"], sent_at="2024-01-29T09:00:00"),
        ]
    )
    assert graph.reply_latencies()[0][2] < 0


def test_reconstruction_is_deterministic():
    """id: ADR-0007"""
    messages = [
        msg("a", "id-a"),
        msg("b", "id-b", in_reply_to=["id-a"]),
        msg("c", "id-c", in_reply_to=["id-a"]),
    ]
    first = summarise(build_thread_graph(messages))
    second = summarise(build_thread_graph(list(reversed(messages))))
    assert first == second


# ---------------------------------------------------------------------------
# Loading from disk, including the backfill path
# ---------------------------------------------------------------------------


EML = (
    "Subject: {subject}\r\n"
    "From: {sender}\r\n"
    "Date: Mon, 29 Jan 2024 09:00:00 +0100\r\n"
    "Message-ID: <{message_id}>\r\n"
    "{extra}"
    "\r\nBody\r\n"
)


def write_message(
    root: Path, folder: str, message_id: str, in_reply_to: str = "", **kw
) -> Path:
    unit_dir = root / "2024-01" / folder
    unit_dir.mkdir(parents=True, exist_ok=True)
    extra = f"In-Reply-To: <{in_reply_to}>\r\n" if in_reply_to else ""
    (unit_dir / "email.eml").write_text(
        EML.format(
            subject=kw.get("subject", "Betreff"),
            sender=kw.get("sender", "a@example.invalid"),
            message_id=message_id,
            extra=extra,
        ),
        encoding="utf-8",
    )
    (unit_dir / "message_body.txt").write_text("Body", encoding="utf-8")
    return unit_dir


def test_threading_is_backfilled_from_the_stored_eml(tmp_path):
    """The backfill story: an archive exported before export_metadata.json
    carried these headers still yields a conversation graph from a local scan -
    no IMAP, no re-export, no network.

    id: ADR-0007
    """
    write_message(tmp_path, "msg_a", "id-a")
    write_message(tmp_path, "msg_b", "id-b", in_reply_to="id-a")

    graph = build_thread_graph(load_thread_messages(ArchiveStorage(tmp_path)))

    assert len(graph.threads) == 1
    assert graph.threads[0].size() == 2
    child = next(k for k in graph.messages if k.endswith("msg_b"))
    assert graph.parents[child].reason == LINK_IN_REPLY_TO


def test_export_metadata_wins_over_the_eml_when_present(tmp_path):
    """id: ADR-0007"""
    unit_dir = write_message(tmp_path, "msg_a", "id-from-eml")
    (unit_dir / UNIT_METADATA_FILENAME).write_text(
        '{"message_id": "id-from-metadata", "in_reply_to": [], "references": [],'
        ' "subject": "From metadata", "date": "2024-01-29T09:00:00"}',
        encoding="utf-8",
    )

    messages = load_thread_messages(ArchiveStorage(tmp_path))

    assert messages[0].message_id == "id-from-metadata"
    assert messages[0].subject == "From metadata"


def test_a_corrupt_metadata_file_falls_back_rather_than_failing_the_scan(tmp_path):
    """id: ADR-0007"""
    unit_dir = write_message(tmp_path, "msg_a", "id-from-eml")
    (unit_dir / UNIT_METADATA_FILENAME).write_text("{ not json", encoding="utf-8")

    messages = load_thread_messages(ArchiveStorage(tmp_path))

    assert messages[0].message_id == "id-from-eml"


def test_metadata_with_wrong_field_types_is_treated_as_absent(tmp_path):
    """id: ADR-0007"""
    unit_dir = write_message(tmp_path, "msg_a", "id-from-eml")
    (unit_dir / UNIT_METADATA_FILENAME).write_text(
        '{"message_id": 42, "in_reply_to": "not-a-list", "references": null}',
        encoding="utf-8",
    )

    messages = load_thread_messages(ArchiveStorage(tmp_path))

    assert messages[0].message_id == "id-from-eml"


def test_an_unreadable_eml_does_not_abort_the_scan(tmp_path):
    """id: ADR-0007"""
    write_message(tmp_path, "msg_a", "id-a")
    broken = tmp_path / "2024-01" / "msg_broken"
    broken.mkdir(parents=True)
    (broken / "email.eml").write_bytes(b"\xff\xfe not a message at all")
    (broken / "message_body.txt").write_text("Body", encoding="utf-8")

    messages = load_thread_messages(ArchiveStorage(tmp_path))

    assert len(messages) == 2


def test_report_renders_without_a_provider_and_writes_nothing(tmp_path):
    """id: ADR-0007"""
    write_message(tmp_path, "msg_a", "id-a")
    write_message(tmp_path, "msg_b", "id-b", in_reply_to="id-a")
    before = {p for p in tmp_path.rglob("*")}

    graph = build_thread_graph(load_thread_messages(ArchiveStorage(tmp_path)))
    text = format_report(graph)

    assert "Conversations" in text
    assert {p for p in tmp_path.rglob("*")} == before, "threads must write nothing"


def test_empty_mailbox_reports_cleanly(tmp_path):
    """id: ADR-0007"""
    graph = build_thread_graph(load_thread_messages(ArchiveStorage(tmp_path)))
    assert summarise(graph)["conversations"]["total"] == 0
    assert "Conversations" in format_report(graph)
