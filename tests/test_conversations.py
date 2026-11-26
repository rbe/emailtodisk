"""Absence queries: obligations with nothing after them.

The two properties that matter here are refusals. A finding must not rest on a
record whose quote was never confirmed, and a gap in the archive must not be
reported as silence. Both are tested by constructing the case rather than
hoping the fixture mailbox contains it.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from email_to_disk.analysis import store
from email_to_disk.analysis.conversations import (
    OBLIGATION_KINDS,
    build_conversations,
    format_absence,
    overdue_obligations,
    summarise_absence,
    unanswered_obligations,
)
from email_to_disk.analysis.schema import (
    SCHEMA_VERSION,
    EmailAnalysis,
    Event,
    EventKind,
    SourceRef,
    VerificationGrade,
)
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.analysis.threads import build_thread_graph, load_thread_messages

EML = (
    "Subject: {subject}\r\n"
    "From: a@example.invalid\r\n"
    "Date: Mon, 29 Jan 2024 09:00:00 +0100\r\n"
    "Message-ID: <{message_id}>\r\n"
    "{extra}"
    "\r\nBody\r\n"
)


def event(
    kind: EventKind = EventKind.DEADLINE,
    *,
    verified: bool = True,
    overlap: float = 1.0,
    date: str = "2024-02-01",
    description: str = "Frist zur Rueckmeldung",
    amount: float | None = None,
    verification_reason: str | None = None,
) -> Event:
    return Event(
        date=date,
        precision="day",
        kind=kind,
        subtype="",
        description=description,
        actors=(),
        source=SourceRef(file="message_body.txt", quote="Frist"),
        confidence=0.9,
        amount=amount,
        currency="EUR" if amount is not None else "",
        verified=verified,
        verification_reason=(
            verification_reason
            if verification_reason is not None
            else ("" if verified else "quote")
        ),
        overlap=overlap,
    )


def write_message(
    root: Path,
    folder: str,
    message_id: str,
    *,
    in_reply_to: str = "",
    events: tuple[Event, ...] = (),
    subject: str = "Betreff",
) -> Path:
    unit_dir = root / "2024-01" / folder
    unit_dir.mkdir(parents=True, exist_ok=True)
    extra = f"In-Reply-To: <{in_reply_to}>\r\n" if in_reply_to else ""
    (unit_dir / "email.eml").write_text(
        EML.format(subject=subject, message_id=message_id, extra=extra),
        encoding="utf-8",
    )
    (unit_dir / "message_body.txt").write_text(
        "Frist zur Rueckmeldung", encoding="utf-8"
    )
    store.save(
        unit_dir,
        EmailAnalysis(
            schema_version=SCHEMA_VERSION,
            message_uid="1",
            sent_at="2024-01-29T09:00:00",
            subject=subject,
            language="German",
            participants=(),
            gist="",
            events=events,
            action_items=(),
            model="stub",
            generated_at="2024-01-29T10:00:00",
            strategy="structured",
            folder=folder,
        ),
    )
    return unit_dir


def graph_and_conversations(root: Path):
    storage = ArchiveStorage(root)
    graph = build_thread_graph(load_thread_messages(storage))
    return graph, build_conversations(graph, storage)


def findings_for(root: Path, **kwargs):
    graph, conversations = graph_and_conversations(root)
    kwargs.setdefault("near_miss_threshold", 0.8)
    return unanswered_obligations(graph, conversations, **kwargs)


# ---------------------------------------------------------------------------
# The core question
# ---------------------------------------------------------------------------


def test_an_obligation_with_no_reply_is_reported(tmp_path):
    """id: ADR-0007"""
    write_message(tmp_path, "msg_a", "id-a", events=(event(),))
    findings = findings_for(tmp_path)
    assert len(findings) == 1
    assert findings[0].kind == "deadline"


def test_an_obligation_that_was_replied_to_is_not_reported(tmp_path):
    """The reply edge is a header fact, so "this was answered" needs no
    inference - which is the whole reason to build on the deterministic tier.

    id: ADR-0007
    """
    write_message(tmp_path, "msg_a", "id-a", events=(event(),))
    write_message(tmp_path, "msg_b", "id-b", in_reply_to="id-a")
    assert findings_for(tmp_path) == []


def test_only_kinds_that_create_an_expectation_are_considered(tmp_path):
    """Nobody owes a reply to a statement.

    id: ADR-0007
    """
    write_message(tmp_path, "msg_a", "id-a", events=(event(EventKind.STATEMENT),))
    write_message(tmp_path, "msg_b", "id-b", events=(event(EventKind.APPOINTMENT),))
    assert findings_for(tmp_path) == []

    write_message(tmp_path, "msg_c", "id-c", events=(event(EventKind.REQUEST),))
    assert [f.kind for f in findings_for(tmp_path)] == ["request"]


def test_every_obligation_kind_is_covered():
    """id: ADR-0007"""
    assert {k.value for k in OBLIGATION_KINDS} == {
        "deadline",
        "request",
        "commitment",
        "payment",
    }


# ---------------------------------------------------------------------------
# A finding is only as good as the record under it
# ---------------------------------------------------------------------------


def test_an_unverified_obligation_is_not_reported_by_default(tmp_path):
    """A quote that could not be found is not evidence anything was promised,
    so it cannot be evidence a promise went unanswered. Reporting it would
    manufacture alarm out of a hallucination.

    id: ADR-0007
    """
    write_message(
        tmp_path, "msg_a", "id-a", events=(event(verified=False, overlap=0.1),)
    )
    assert findings_for(tmp_path) == []


def test_lowering_the_grade_admits_weaker_records(tmp_path):
    """id: ADR-0007"""
    write_message(
        tmp_path, "msg_a", "id-a", events=(event(verified=False, overlap=0.1),)
    )
    assert findings_for(tmp_path, minimum_grade=VerificationGrade.UNSUPPORTED)


def test_a_near_miss_is_admitted_at_near_miss_but_not_at_verified(tmp_path):
    """id: ADR-0007"""
    write_message(
        tmp_path, "msg_a", "id-a", events=(event(verified=False, overlap=0.9),)
    )
    assert findings_for(tmp_path, minimum_grade=VerificationGrade.VERIFIED) == []
    assert findings_for(tmp_path, minimum_grade=VerificationGrade.NEAR_MISS)


def test_a_near_miss_reason_is_admitted_at_near_miss_whatever_its_overlap(tmp_path):
    """RV1: a one-character near-miss keeps its measured overlap, which can
    be under the cut. It is still the grounded-but-not-exact grade, so the
    alarm at ``near_miss`` must admit it and the finding must say so.

    id: ADR-0007
    """
    write_message(
        tmp_path,
        "msg_a",
        "id-a",
        events=(event(verified=False, overlap=0.3, verification_reason="near-miss"),),
    )
    assert findings_for(tmp_path, minimum_grade=VerificationGrade.VERIFIED) == []
    findings = findings_for(tmp_path, minimum_grade=VerificationGrade.NEAR_MISS)
    assert [f.grade for f in findings] == ["near_miss"]


def test_the_grade_is_carried_on_the_finding(tmp_path):
    """id: ADR-0007"""
    write_message(tmp_path, "msg_a", "id-a", events=(event(),))
    assert findings_for(tmp_path)[0].grade == "verified"


def test_an_unknown_grade_string_does_not_silently_widen_the_net():
    """Coercion falls back to the *strictest* grade: a typo must not quietly
    admit unsupported records into an alarm.

    id: ADR-0007
    """
    assert VerificationGrade.coerce("nonsense") is VerificationGrade.VERIFIED
    assert VerificationGrade.coerce("near-miss") is VerificationGrade.NEAR_MISS
    assert VerificationGrade.coerce("unsupported") is VerificationGrade.UNSUPPORTED


# ---------------------------------------------------------------------------
# A gap in the archive is not silence
# ---------------------------------------------------------------------------


def test_a_reply_to_something_outside_the_archive_is_marked_uncertain(tmp_path):
    """A thread whose other half was never exported looks exactly like a thread
    that went quiet, and the pipeline cannot tell the difference - so it says
    so rather than asserting silence.

    id: ADR-0007
    """
    write_message(
        tmp_path, "msg_a", "id-a", in_reply_to="id-never-exported", events=(event(),)
    )
    finding = findings_for(tmp_path)[0]
    assert finding.certain is False
    assert finding.uncertain_because


def test_the_message_level_reason_wins_over_the_thread_level_one(tmp_path):
    """A dangling parent is also a missing ancestor of its thread, so a naive
    ordering reports the vaguer of two true statements - and leaves the
    specific branch unreachable.

    id: ADR-0007
    """
    write_message(
        tmp_path, "msg_a", "id-a", in_reply_to="id-never-exported", events=(event(),)
    )
    assert "replies to something outside" in findings_for(tmp_path)[0].uncertain_because


def test_a_gap_elsewhere_in_the_thread_still_makes_a_finding_uncertain(tmp_path):
    """This message's own parent is present, but the conversation is known to
    be incomplete, so "nothing came after" is still not safe to assert.

    id: ADR-0007
    """
    write_message(tmp_path, "msg_a", "id-a", in_reply_to="id-missing-root")
    write_message(tmp_path, "msg_b", "id-b", in_reply_to="id-a", events=(event(),))

    finding = next(f for f in findings_for(tmp_path) if f.message_key.endswith("msg_b"))
    assert finding.certain is False
    assert "thread references" in finding.uncertain_because


def test_an_intact_thread_yields_a_certain_finding(tmp_path):
    """id: ADR-0007"""
    write_message(tmp_path, "msg_a", "id-a", events=(event(),))
    assert findings_for(tmp_path)[0].certain is True


def test_uncertain_findings_are_counted_separately(tmp_path):
    """id: ADR-0007"""
    write_message(tmp_path, "msg_a", "id-a", events=(event(),))
    write_message(
        tmp_path, "msg_b", "id-b", in_reply_to="id-missing", events=(event(),)
    )
    graph, conversations = graph_and_conversations(tmp_path)
    summary = summarise_absence(graph, conversations, near_miss_threshold=0.8)
    assert summary["unanswered"] == {
        "total": 2,
        "certain": 1,
        "uncertain": 1,
        "by_kind": {"deadline": 2},
    }


def test_a_message_without_an_analysis_still_counts_as_a_reply(tmp_path):
    """Dropping un-analysed messages would silently shorten a thread and turn
    an answered obligation into an unanswered one.

    id: ADR-0007
    """
    write_message(tmp_path, "msg_a", "id-a", events=(event(),))
    reply = tmp_path / "2024-01" / "msg_b"
    reply.mkdir(parents=True)
    (reply / "email.eml").write_text(
        EML.format(subject="Re", message_id="id-b", extra="In-Reply-To: <id-a>\r\n"),
        encoding="utf-8",
    )
    (reply / "message_body.txt").write_text("Antwort", encoding="utf-8")

    assert findings_for(tmp_path) == []


# ---------------------------------------------------------------------------
# Overdue
# ---------------------------------------------------------------------------


def test_overdue_selects_only_dates_already_past(tmp_path):
    """id: ADR-0007"""
    write_message(tmp_path, "msg_a", "id-a", events=(event(date="2024-02-01"),))
    write_message(tmp_path, "msg_b", "id-b", events=(event(date="2025-12-01"),))
    findings = findings_for(tmp_path)
    overdue = overdue_obligations(findings, as_of="2024-06-01")
    assert [f.date for f in overdue] == ["2024-02-01"]


@pytest.mark.parametrize(
    "date, as_of, overdue",
    [
        # Bug 108: a partial date is overdue only once its whole period has ended.
        ("2024-07", "2024-07-02", False),
        ("2024-07", "2024-07-31", False),
        ("2024-07", "2024-08-01", True),
        ("2024-12", "2025-01-01", True),
        ("2024", "2024-07-02", False),
        ("2024", "2024-12-31", False),
        ("2024", "2025-01-01", True),
        # A day is overdue the day after, as before - with or without a time.
        ("2024-07-12", "2024-07-12", False),
        ("2024-07-12", "2024-07-13", True),
        ("2024-07-12T09:30", "2024-07-12", False),
        ("2024-07-12T09:30", "2024-07-13", True),
    ],
)
def test_a_date_is_overdue_only_after_the_period_it_names(
    tmp_path, date, as_of, overdue
):
    """id: ADR-0007"""
    write_message(tmp_path, "msg_a", "id-a", events=(event(date=date),))
    findings = findings_for(tmp_path)
    assert len(findings) == 1
    assert bool(overdue_obligations(findings, as_of=as_of)) is overdue


def test_a_date_its_quote_contradicts_is_never_overdue_and_is_listed_marked(tmp_path):
    """Bug 107, decided: a contradicted date is not trusted for filing. The
    obligation stays listed, as an undated one is, with the model's date shown
    marked - not dropped, and not overdue by a date its own quote denies.

    id: ADR-0007
    """
    from dataclasses import replace

    contradicted = replace(event(date="2024-02-01"), date_check="contradicted")
    trusted = replace(
        event(date="2024-02-01", description="Andere Frist"), date_check="confirmed"
    )
    write_message(tmp_path, "msg_a", "id-a", events=(contradicted,))
    write_message(tmp_path, "msg_b", "id-b", events=(trusted,))
    findings = findings_for(tmp_path)
    assert len(findings) == 2

    by_description = {f.description: f for f in findings}
    shown = by_description["Frist zur Rueckmeldung"]
    assert shown.date is None  # filed as undated, like an event with no date
    assert shown.contradicted_date == "2024-02-01"
    assert by_description["Andere Frist"].date == "2024-02-01"

    overdue = overdue_obligations(findings, as_of="2024-06-01")
    assert [f.description for f in overdue] == ["Andere Frist"]

    text = format_absence(findings, as_of="2024-06-01")
    assert "due/dated: 2024-02-01 ⚠️ contradicts its quote" in text
    assert text.count("⏰ overdue") == 1


def test_an_unreadable_date_is_not_overdue(tmp_path):
    """Cannot-tell is not overdue. An ambiguous date is exactly what this
    pipeline refuses to guess at, and an alarm is a poor place to start.

    id: ADR-0007
    """
    write_message(tmp_path, "msg_a", "id-a", events=(event(date="irgendwann"),))
    write_message(tmp_path, "msg_b", "id-b", events=(event(date=""),))
    findings = findings_for(tmp_path)
    assert len(findings) == 2
    assert overdue_obligations(findings, as_of="2024-06-01") == []


def test_an_unreadable_as_of_yields_nothing_rather_than_everything(tmp_path):
    """id: ADR-0007"""
    write_message(tmp_path, "msg_a", "id-a", events=(event(date="2024-02-01"),))
    assert overdue_obligations(findings_for(tmp_path), as_of="whenever") == []


# ---------------------------------------------------------------------------
# Presentation
# ---------------------------------------------------------------------------


def test_amounts_are_carried_through_to_the_finding(tmp_path):
    """id: ADR-0007"""
    write_message(
        tmp_path, "msg_a", "id-a", events=(event(EventKind.PAYMENT, amount=1250.0),)
    )
    finding = findings_for(tmp_path)[0]
    assert (finding.amount, finding.currency) == (1250.0, "EUR")
    assert "1250 EUR" in format_absence([finding])


def test_the_empty_report_explains_what_empty_means(tmp_path):
    """ "None found" at the default grade means "none verified", which is a
    different claim and must not be read as "nothing is outstanding".

    id: ADR-0007
    """
    text = format_absence([])
    assert "none" in text.lower()
    assert "grade" in text.lower()


def test_kind_renders_as_its_value_not_the_enum_member(tmp_path):
    """EventKind is a str-Enum, so the member itself formats as
    'EventKind.PAYMENT' in both f-strings and json.dumps.

    id: ADR-0007
    """
    write_message(
        tmp_path, "msg_a", "id-a", events=(event(EventKind.PAYMENT, amount=5.0),)
    )
    finding = findings_for(tmp_path)[0]
    assert finding.kind == "payment"
    assert "EventKind" not in format_absence([finding])


def test_absence_is_deterministic(tmp_path):
    """id: ADR-0007"""
    write_message(tmp_path, "msg_a", "id-a", events=(event(),))
    write_message(tmp_path, "msg_b", "id-b", events=(event(EventKind.REQUEST),))
    first = [f.description for f in findings_for(tmp_path)]
    second = [f.description for f in findings_for(tmp_path)]
    assert first == second


def test_absence_makes_no_model_calls(tmp_path, monkeypatch):
    """id: ADR-0007"""

    def forbidden(*args, **kwargs):
        raise AssertionError("absence queries must not call a model")

    monkeypatch.setattr("email_to_disk.analysis.pipeline.create_provider", forbidden)
    write_message(tmp_path, "msg_a", "id-a", events=(event(),))
    assert len(findings_for(tmp_path)) == 1


def test_as_of_changes_the_text_report_not_only_the_json(tmp_path):
    """A flag that changes nothing a reader can see is indistinguishable from
    a flag that is broken. --as-of was computed for the JSON summary and never
    reached format_absence, so the dated report printed output byte-identical
    to the undated one.

    id: ADR-0007
    """
    write_message(tmp_path, "msg_a", "id-a", events=(event(date="2024-02-01"),))
    findings = findings_for(tmp_path)

    plain = format_absence(findings)
    dated = format_absence(findings, as_of="2024-06-01")

    assert plain != dated
    assert "overdue" in dated
    assert "2024-06-01" in dated


def test_as_of_marks_only_the_findings_actually_past_their_date(tmp_path):
    """id: ADR-0007"""
    write_message(tmp_path, "msg_a", "id-a", events=(event(date="2024-02-01"),))
    write_message(tmp_path, "msg_b", "id-b", events=(event(date="2099-01-01"),))
    findings = findings_for(tmp_path)
    assert len(findings) == 2

    text = format_absence(findings, as_of="2024-06-01")
    assert text.count("⏰ overdue") == 1
    assert "already past their own date as of 2024-06-01: 1" in text
