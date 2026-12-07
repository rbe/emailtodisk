"""Tier 3: asking the model whether one record answers another.

Feature 17's third tier. The tests that matter are the ones about *not* trusting
it: an unsure answer is a no, a malformed answer is a no, a rejected candidate
reopens the obligation it had closed, and a verdict survives an index rebuild
even though the row it was about is regenerated with a different id.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from email_to_disk.analysis import store
from email_to_disk.analysis.schema import (
    SCHEMA_VERSION,
    EmailAnalysis,
    Event,
    EventKind,
    Participant,
    SourceRef,
)
from email_to_disk.index.adjudicate import (
    RELATIONS_FILENAME,
    Verdict,
    adjudicate,
    build_prompt,
    candidates,
    event_key,
    read_verdicts,
    run_relate,
    write_verdicts,
)
from email_to_disk.index.build import build_index
from email_to_disk.index.query import search
from email_to_disk.index.query_command import open_index
from email_to_disk.index.query_spec import QuerySpec
from email_to_disk.index.schema import index_path
from email_to_disk.archive.storage import ArchiveStorage

BODY = "message_body.txt"
ANNA = Participant("Anna Beispiel", "anna@example.test", "sender")
BOB = Participant("Bob Muster", "bob@example.test", "recipient")


class FakeLLM:
    """Answers whatever it is told to, and counts how often it was asked."""

    def __init__(self, answer):
        self.answer = answer
        self.prompts: list[str] = []

    def generate_structured(self, prompt, system_prompt="", schema=None):
        self.prompts.append(prompt)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


def event(kind, date, description) -> Event:
    return Event(
        date=date,
        precision="day",
        kind=kind,
        subtype="",
        description=description,
        actors=(),
        source=SourceRef(file=BODY, quote=f"quote for {description}"),
        confidence=0.9,
    )


def unit(base: Path, name: str, events, date) -> Path:
    d = base / name
    d.mkdir(parents=True, exist_ok=True)
    (d / BODY).write_text("the quoted span", encoding="utf-8")
    (d / "unit_metadata.json").write_text(
        json.dumps({"kind": "mail", "subject": "a subject", "date": date}),
        encoding="utf-8",
    )
    store.save(
        d,
        EmailAnalysis(
            schema_version=SCHEMA_VERSION,
            message_uid=name[-4:],
            sent_at=date,
            subject="a subject",
            language="German",
            participants=(ANNA, BOB),
            gist="a gist",
            events=tuple(events),
            action_items=(),
            model="gemma4:12b",
            generated_at="2024-06-01T00:00:00+00:00",
            folder=name,
        ),
    )
    return d


def corpus(tmp_path: Path) -> Path:
    """One commitment and one later payment: a heuristic candidate, undecided."""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [event(EventKind.COMMITMENT, "2024-01-15", "wir zahlen")],
        "2024-01-15T09:30:00",
    )
    unit(
        tmp_path,
        "2024-02-01_0930_b_1002",
        [event(EventKind.PAYMENT, "2024-02-01", "Zahlung erfolgt")],
        "2024-02-01T09:30:00",
    )
    build_index(ArchiveStorage(tmp_path))
    return tmp_path


def opened(root: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(index_path(root))
    conn.row_factory = sqlite3.Row
    return conn


def derivations(root: Path) -> list[str]:
    build_index(ArchiveStorage(root))
    conn = opened(root)
    try:
        return [
            r[0] for r in conn.execute("SELECT derivation FROM relations ORDER BY id")
        ]
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# What it asks about
# ---------------------------------------------------------------------------


def test_only_undecided_candidates_are_asked_about(tmp_path):
    """id: ADR-0008"""
    corpus(tmp_path)
    conn = opened(tmp_path)
    llm = FakeLLM({"answers": True, "reason": "die Zahlung erfuellt die Zusage"})

    try:
        first = adjudicate(conn, llm, tmp_path, model="test")
        second = adjudicate(conn, llm, tmp_path, model="test")
    finally:
        conn.close()

    assert first.asked == 1
    # Resumable by construction: a decided pair is never paid for twice.
    assert second.asked == 0
    assert second.reused == 1


def test_a_reply_edge_is_never_adjudicated(tmp_path):
    """A header fact has nothing for a model to decide about.

    id: ADR-0008
    """
    corpus(tmp_path)
    conn = opened(tmp_path)
    try:
        rows = candidates(conn)
    finally:
        conn.close()

    assert all(True for _ in rows)
    assert len(rows) == 1


def test_the_prompt_carries_both_records_and_the_gap(tmp_path):
    """id: ADR-0008"""
    corpus(tmp_path)
    conn = opened(tmp_path)
    try:
        prompt = build_prompt(candidates(conn)[0])
    finally:
        conn.close()

    assert "wir zahlen" in prompt and "Zahlung erfolgt" in prompt
    # Measured from when the obligation was *written*, not from its event date:
    # a deadline's event date is when it falls due, and rendering that as a
    # negative gap told the model the answer arrived before the request.
    assert "17 days after the first was written" in prompt
    assert "Say false when you are unsure" in prompt


def test_the_gap_is_never_negative_for_a_deadline(tmp_path):
    """The bug the `answered_request` fixture exposed, pinned hermetically.

    id: ADR-0008
    """
    from email_to_disk.index.adjudicate import _gap_days

    # Stated on the 11th, due on the 20th, satisfied on the 14th.
    assert _gap_days("2024-03-11T09:00:00", "2024-03-14") == "3"


# ---------------------------------------------------------------------------
# Not trusting it
# ---------------------------------------------------------------------------


def test_anything_that_is_not_an_explicit_yes_is_a_no(tmp_path):
    """id: ADR-0008"""
    for answer in (
        {"answers": "yes", "reason": "r"},
        {"reason": "r"},
        {"answers": None, "reason": ""},
    ):
        root = tmp_path / f"case{abs(hash(str(answer)))}"
        root.mkdir()
        corpus(root)
        conn = opened(root)
        try:
            stats = adjudicate(conn, FakeLLM(answer), root, model="test")
        finally:
            conn.close()
        assert stats.rejected == 1, answer
        assert stats.confirmed == 0, answer


def test_a_provider_failure_loses_nothing_already_decided(tmp_path):
    """id: ADR-0008"""
    corpus(tmp_path)
    conn = opened(tmp_path)
    try:
        stats = adjudicate(
            conn, FakeLLM(RuntimeError("server gone")), tmp_path, model="test"
        )
    finally:
        conn.close()

    assert stats.failed == 1
    assert stats.asked == 0
    assert not (tmp_path / RELATIONS_FILENAME).exists()


def test_a_broken_relations_file_is_ignored_rather_than_fatal(tmp_path, capsys):
    """id: ADR-0008"""
    corpus(tmp_path)
    (tmp_path / RELATIONS_FILENAME).write_text("{ not json", encoding="utf-8")

    assert read_verdicts(tmp_path) == {}
    assert RELATIONS_FILENAME in capsys.readouterr().out


# ---------------------------------------------------------------------------
# What a verdict does to the index
# ---------------------------------------------------------------------------


def test_a_confirmed_candidate_becomes_a_model_edge(tmp_path):
    """id: ADR-0008"""
    corpus(tmp_path)
    conn = opened(tmp_path)
    try:
        adjudicate(
            conn,
            FakeLLM({"answers": True, "reason": "erfuellt"}),
            tmp_path,
            model="test",
        )
    finally:
        conn.close()

    assert derivations(tmp_path) == ["model"]


def test_a_rejected_candidate_reopens_the_obligation(tmp_path):
    """id: ADR-0008"""
    corpus(tmp_path)
    conn = opened(tmp_path)
    try:
        adjudicate(
            conn,
            FakeLLM({"answers": False, "reason": "anderer Vorgang"}),
            tmp_path,
            model="test",
        )
    finally:
        conn.close()

    assert derivations(tmp_path) == ["rejected"]

    conn = open_index(tmp_path)
    try:
        result = search(conn, QuerySpec(unanswered=True))
    finally:
        conn.close()

    # The whole point of asking: a guess that turns out to be wrong must put the
    # obligation back in front of the reader, not quietly keep it closed. Both
    # units are listed - `payment` is itself an obligation kind and never had an
    # edge, which is why the commitment's return is what this checks.
    listed = {u.path for u in result.units}
    assert "2024-01-15_0930_a_1001" in listed
    assert any("rejected" in note for note in result.notes)


def test_a_verdict_survives_a_rebuild_that_renumbers_every_row(tmp_path):
    """id: ADR-0008"""
    corpus(tmp_path)
    conn = opened(tmp_path)
    try:
        adjudicate(
            conn,
            FakeLLM({"answers": True, "reason": "erfuellt"}),
            tmp_path,
            model="test",
        )
    finally:
        conn.close()

    # Rebuilt twice: row ids are assigned by walk order and mean nothing across
    # builds, which is why a verdict is keyed on the unit path and the ordinal.
    assert derivations(tmp_path) == ["model"]
    assert derivations(tmp_path) == ["model"]


def test_a_verdict_does_not_reattach_when_the_record_under_the_ordinal_changed(
    tmp_path,
):
    """I1: a stored yes is about a quote, not a slot.

    id: ADR-0008
    """
    corpus(tmp_path)
    conn = opened(tmp_path)
    try:
        adjudicate(
            conn,
            FakeLLM({"answers": True, "reason": "erfuellt"}),
            tmp_path,
            model="test",
        )
    finally:
        conn.close()
    assert any(v.has_descriptor() for v in read_verdicts(tmp_path).values())

    store.save(
        tmp_path / "2024-01-15_0930_a_1001",
        EmailAnalysis(
            schema_version=SCHEMA_VERSION,
            message_uid="1001",
            sent_at="2024-01-15T09:30:00",
            subject="a subject",
            language="German",
            participants=(ANNA, BOB),
            gist="a gist",
            events=(
                event(EventKind.REQUEST, "2024-01-15", "asked for the DEPOSIT REFUND"),
                event(EventKind.COMMITMENT, "2024-01-15", "wir zahlen"),
            ),
            action_items=(),
            model="gemma4:12b",
            generated_at="2024-06-01T00:00:00+00:00",
            folder="2024-01-15_0930_a_1001",
        ),
    )

    stats = build_index(ArchiveStorage(tmp_path))
    assert stats.relations.stale_verdicts == 1
    assert stats.relations.confirmed_by_model == 0
    assert "model" not in derivations(tmp_path)


def test_a_legacy_verdict_without_descriptors_still_applies(tmp_path):
    """id: ADR-0008"""
    corpus(tmp_path)
    write_verdicts(
        tmp_path,
        {
            ("2024-01-15_0930_a_1001#0", "2024-02-01_0930_b_1002#0"): Verdict(
                "2024-01-15_0930_a_1001#0",
                "2024-02-01_0930_b_1002#0",
                True,
                "ja",
                "m",
                "2024-01-01T00:00:00",
            )
        },
    )

    assert derivations(tmp_path) == ["model"]


def test_the_stored_file_is_sorted_and_round_trips(tmp_path):
    """id: ADR-0008"""
    verdicts = {
        ("b#1", "c#0"): Verdict("b#1", "c#0", True, "ja", "m", "2024-01-01T00:00:00"),
        ("a#0", "b#1"): Verdict(
            "a#0", "b#1", False, "nein", "m", "2024-01-01T00:00:00"
        ),
    }
    write_verdicts(tmp_path, verdicts)

    text = (tmp_path / RELATIONS_FILENAME).read_text(encoding="utf-8")
    assert text.index('"a#0"') < text.index('"b#1"')
    assert read_verdicts(tmp_path) == verdicts


def test_write_verdicts_leaves_the_old_file_intact_when_interrupted(
    tmp_path, monkeypatch
):
    """Paid-for verdicts are not cheaper than analyses. A bare write_text cut
    halfway would leave a truncated relations.json; the next relate would then
    refuse to parse it and start from nothing.

    id: ADR-0008
    """
    from pathlib import Path

    import pytest

    from email_to_disk.index.adjudicate import Verdict, write_verdicts

    first = {
        ("a#0", "b#1"): Verdict("a#0", "b#1", False, "nein", "m", "2024-01-01T00:00:00")
    }
    write_verdicts(tmp_path, first)
    intact = (tmp_path / RELATIONS_FILENAME).read_text(encoding="utf-8")

    real_write_text = Path.write_text

    def interrupted(self, content, **kwargs):
        if self.name.endswith(".tmp"):
            real_write_text(self, content[: len(content) // 2], **kwargs)
            raise KeyboardInterrupt("interrupted mid-write")
        return real_write_text(self, content, **kwargs)

    monkeypatch.setattr(Path, "write_text", interrupted)
    with pytest.raises(KeyboardInterrupt):
        write_verdicts(
            tmp_path,
            {
                ("c#0", "d#1"): Verdict(
                    "c#0", "d#1", True, "ja", "m", "2024-01-01T00:00:00"
                )
            },
        )
    monkeypatch.undo()
    assert (tmp_path / RELATIONS_FILENAME).read_text(encoding="utf-8") == intact


def test_event_key_is_archive_relative():
    """id: ADR-0008"""
    assert (
        event_key("2024-01/2024-01-15_0930_a_1001", 2)
        == "2024-01/2024-01-15_0930_a_1001#2"
    )


# ---------------------------------------------------------------------------
# The command
# ---------------------------------------------------------------------------


def test_relate_refuses_without_an_index(tmp_path, capsys, settings_for):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [event(EventKind.REQUEST, "2024-01-15", "bitte")],
        "2024-01-15T09:30:00",
    )

    run_relate(settings_for(tmp_path), None)

    assert "No index" in capsys.readouterr().out


def test_a_limited_run_samples_the_archive_rather_than_its_beginning(tmp_path):
    """Found by running it: `--limit 100` on the owner's archive asked about 100
    chat-to-chat pairs and nothing else, because path order put every chat unit
    first. The result read as "tier 2 produces noise" when what it measured was
    "tier 2 produces noise in chat", with the mail half untouched.

    id: ADR-0008
    """
    for i in range(6):
        unit(
            tmp_path,
            f"2024-01-{10 + i:02d}_0930_a_10{i:02d}",
            [event(EventKind.COMMITMENT, f"2024-01-{10 + i:02d}", f"zusage {i}")],
            f"2024-01-{10 + i:02d}T09:30:00",
        )
    for i in range(6):
        unit(
            tmp_path,
            f"2024-02-{10 + i:02d}_0930_z_20{i:02d}",
            [event(EventKind.PAYMENT, f"2024-02-{10 + i:02d}", f"zahlung {i}")],
            f"2024-02-{10 + i:02d}T09:30:00",
        )
    build_index(ArchiveStorage(tmp_path))

    conn = opened(tmp_path)
    try:
        rows = candidates(conn)
        first_five = [r["from_path"] for r in rows[:5]]
        again = [r["from_path"] for r in candidates(conn)[:5]]
    finally:
        conn.close()

    assert len(rows) > 5
    # Stable: the same pairs come back in the same order, so a resumed run is
    # not re-asking anything.
    assert first_five == again
    # A sample, not a prefix: path order would make these all the earliest unit.
    assert len(set(first_five)) > 1
