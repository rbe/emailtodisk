"""``query`` answers feature 17's four example queries from the index.

Three of the four are structured joins and one has a lexical clause, which is
why this is a command and not a search box. The tests that matter are not "does
it find the row" but the two honesty properties: a person query says how much of
the corpus it cannot reach, and an unverified record is shown and marked rather
than quietly dropped.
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
from email_to_disk.index.build import build_index
from email_to_disk.index.people import MANUAL_PEOPLE_FILENAME
from email_to_disk.index.query import search, thread_mates
from email_to_disk.index.query_command import open_index, run_query
from email_to_disk.index.query_json import render_json
from email_to_disk.index.query_spec import QuerySpec
from email_to_disk.index.query_text import render_text
from email_to_disk.index.schema import index_path
from email_to_disk.archive.storage import ArchiveStorage

BODY = "message_body.txt"


def event(**kwargs) -> Event:
    return Event(
        date=kwargs.pop("date", "2024-03-01"),
        precision="day",
        kind=kwargs.pop("kind", EventKind.STATEMENT),
        subtype=kwargs.pop("subtype", ""),
        description=kwargs.pop("description", "something was stated"),
        actors=tuple(kwargs.pop("actors", ())),
        source=SourceRef(file=BODY, quote=kwargs.pop("quote", "the quoted span")),
        confidence=0.9,
        amount=kwargs.pop("amount", None),
        currency=kwargs.pop("currency", ""),
        verified=kwargs.pop("verified", True),
        verification_reason=kwargs.pop("verification_reason", ""),
        overlap=kwargs.pop("overlap", -1.0),
    )


def unit(
    base: Path,
    name: str,
    participants=(),
    events=(),
    subject="a subject",
    date="2024-01-15T09:30:00",
    message_id="",
    in_reply_to=(),
    references=(),
) -> Path:
    d = base / name
    d.mkdir(parents=True, exist_ok=True)
    (d / BODY).write_text("the quoted span", encoding="utf-8")
    payload = {"kind": "mail", "subject": subject, "date": date}
    if message_id:
        payload["message_id"] = message_id
    if in_reply_to:
        payload["in_reply_to"] = list(in_reply_to)
    if references:
        payload["references"] = list(references)
    (d / "unit_metadata.json").write_text(json.dumps(payload), encoding="utf-8")
    store.save(
        d,
        EmailAnalysis(
            schema_version=SCHEMA_VERSION,
            message_uid=name[-4:],
            sent_at=date,
            subject=subject,
            language="German",
            participants=tuple(participants),
            gist="a gist",
            events=tuple(events),
            action_items=(),
            model="gemma4:12b",
            generated_at="2024-02-01T00:00:00+00:00",
        ),
    )
    return d


ANNA = Participant("Anna Beispiel", "anna@example.test", "sender")
BOB = Participant("Bob Muster", "bob@example.test", "recipient")


def corpus(tmp_path: Path) -> Path:
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [ANNA, BOB],
        [
            event(
                description="Rechnung 4711 ist strittig",
                kind=EventKind.PAYMENT,
                amount=250.0,
                currency="EUR",
            )
        ],
        subject="Rueckfrage",
    )
    unit(
        tmp_path,
        "2024-02-15_0930_b_1002",
        [BOB, Participant("Anna Beispiel", "anna@example.test", "recipient")],
        [
            event(
                description="Termin am Freitag",
                kind=EventKind.APPOINTMENT,
                date="2024-02-20",
            )
        ],
        subject="Termin",
        date="2024-02-15T09:30:00",
    )
    build_index(ArchiveStorage(tmp_path))
    return tmp_path


def ask(root: Path, **kwargs):
    conn = open_index(root)
    try:
        return search(conn, QuerySpec(**kwargs))
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# The four example queries
# ---------------------------------------------------------------------------


def test_from_a_sender_mentioning_something(tmp_path):
    """id: ADR-0008"""
    root = corpus(tmp_path)

    result = ask(root, sender=("anna@example.test",), text="Rechnung 4711")

    assert [u.path for u in result.units] == ["2024-01-15_0930_a_1001"]


def test_sent_to_a_recipient(tmp_path):
    """id: ADR-0008"""
    root = corpus(tmp_path)

    result = ask(root, recipient=("bob@example.test",))

    assert result.matched_units == 2


def test_what_a_person_talked_about_and_when(tmp_path):
    """id: ADR-0008"""
    root = corpus(tmp_path)

    result = ask(root, person=("Anna Beispiel",))

    # Newest first, so "and when" reads off the top.
    assert [u.path for u in result.units] == [
        "2024-02-15_0930_b_1002",
        "2024-01-15_0930_a_1001",
    ]


def test_several_people_in_the_same_unit(tmp_path):
    """id: ADR-0008"""
    root = corpus(tmp_path)

    both = ask(root, person=("Anna Beispiel", "Bob Muster"))
    only_one = ask(root, person=("Anna Beispiel", "Nobody At All"))

    assert both.matched_units == 2
    # Filters intersect: adding a term narrows, never widens.
    assert only_one.matched_units == 0


# ---------------------------------------------------------------------------
# Filters
# ---------------------------------------------------------------------------


def test_kind_and_date_filters_narrow_to_the_records_that_match(tmp_path):
    """id: ADR-0008"""
    root = corpus(tmp_path)

    result = ask(root, kinds=("appointment",), since="2024-02-01")

    assert result.matched_units == 1
    assert [e.kind for u in result.units for e in u.events] == ["appointment"]


def test_a_date_filter_says_how_many_records_it_cannot_reach(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [ANNA],
        [event(date=None), event(date="2024-03-01")],
    )
    build_index(ArchiveStorage(tmp_path))

    result = ask(tmp_path, since="2024-01-01")

    # An event the model could not date is not "before" or "after" anything, and
    # a query that silently omitted it would understate the archive.
    # The unit holds a dated record, so its undated one has no send date to fall back on.
    assert any(
        "1 record(s) in the archive count as undated (1 with no date)" in note
        and "cannot match a date filter" in note
        for note in result.notes
    )


def test_until_a_partial_month_includes_that_month(tmp_path):
    """Audit I3: --since 2024-01 --until 2024-12 used to drop December.

    id: ADR-0008
    """
    unit(
        tmp_path,
        "2024-11-30_0930_a_1001",
        [ANNA],
        [event(date="2024-11-30", description="november")],
        date="2024-11-30T09:30:00",
    )
    unit(
        tmp_path,
        "2024-12-15_0930_b_1002",
        [ANNA],
        [event(date="2024-12-15", description="december")],
        date="2024-12-15T09:30:00",
    )
    unit(
        tmp_path,
        "2025-01-01_0930_c_1003",
        [ANNA],
        [event(date="2025-01-01", description="january")],
        date="2025-01-01T09:30:00",
    )
    build_index(ArchiveStorage(tmp_path))

    result = ask(tmp_path, since="2024-01", until="2024-12")
    dates = sorted(e.date for u in result.units for e in u.events)
    assert dates == ["2024-11-30", "2024-12-15"]


def test_until_a_day_includes_times_on_that_day(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-12-15_0930_a_1001",
        [ANNA],
        [event(date="2024-12-15T09:30", description="morning")],
        date="2024-12-15T09:30:00",
    )
    unit(
        tmp_path,
        "2024-12-16_0930_b_1002",
        [ANNA],
        [event(date="2024-12-16", description="next day")],
        date="2024-12-16T09:30:00",
    )
    build_index(ArchiveStorage(tmp_path))

    result = ask(tmp_path, until="2024-12-15")
    dates = [e.date for u in result.units for e in u.events]
    assert "2024-12-15T09:30" in dates
    assert "2024-12-16" not in dates


def test_unverified_records_are_shown_and_marked_unless_excluded(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [ANNA],
        [
            event(description="unsupported claim", verified=False),
            event(description="supported claim"),
        ],
    )
    build_index(ArchiveStorage(tmp_path))

    shown = ask(tmp_path)
    strict = ask(tmp_path, verified_only=True)

    assert sorted(e.description for u in shown.units for e in u.events) == [
        "supported claim",
        "unsupported claim",
    ]
    assert [e.description for u in strict.units for e in u.events] == [
        "supported claim"
    ]
    assert "~" in render_text(shown, QuerySpec())


# ---------------------------------------------------------------------------
# Honesty
# ---------------------------------------------------------------------------


def test_a_person_query_reports_what_it_cannot_reach(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [ANNA],
        [event(actors=("die Sachbearbeiterin",))],
    )
    build_index(ArchiveStorage(tmp_path))

    result = ask(tmp_path, person=("Anna Beispiel",))
    printed = render_text(result, QuerySpec(person=("Anna Beispiel",)))

    assert result.coverage.unresolved == 1
    # Feature 17's whole warning: an incomplete person answer that does not say
    # it is incomplete will be believed.
    assert "unresolved and unreachable" in printed


def test_an_unmerged_string_matches_literally_and_says_so(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [ANNA],
        [event(actors=("die Sachbearbeiterin",))],
    )
    build_index(ArchiveStorage(tmp_path))

    result = ask(tmp_path, person=("die Sachbearbeiterin",))

    assert result.matched_units == 1
    assert any("not a resolved person" in note for note in result.notes)


def test_an_ambiguous_name_includes_everyone_and_says_so(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Anna", "one@example.test", "sender")],
    )
    unit(
        tmp_path,
        "2024-02-15_0930_b_1002",
        [Participant("Anna", "two@example.test", "sender")],
    )
    build_index(ArchiveStorage(tmp_path))

    result = ask(tmp_path, person=("Anna",))

    assert result.matched_units == 2
    assert any("names 2 people" in note for note in result.notes)


def test_a_manual_merge_makes_two_addresses_one_person(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Andrea", "work@example.test", "sender")],
    )
    unit(
        tmp_path,
        "2024-02-15_0930_b_1002",
        [Participant("Andrea", "private@example.test", "sender")],
    )
    (tmp_path / MANUAL_PEOPLE_FILENAME).write_text(
        json.dumps(
            {
                "people": [
                    {
                        "name": "Andrea Müller",
                        "aliases": ["work@example.test", "private@example.test"],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    build_index(ArchiveStorage(tmp_path))

    result = ask(tmp_path, person=("work@example.test",))

    assert result.matched_units == 2
    assert not any("names 2 people" in note for note in result.notes)


# ---------------------------------------------------------------------------
# The command
# ---------------------------------------------------------------------------


def test_query_refuses_rather_than_building_an_index_behind_your_back(
    tmp_path, capsys, settings_for
):
    """id: ADR-0008"""
    unit(tmp_path, "2024-01-15_0930_a_1001", [ANNA])

    run_query(settings_for(tmp_path), None)

    out = capsys.readouterr().out
    assert "No index" in out and "corpus index" in out
    assert not index_path(tmp_path).exists()


def test_query_json_carries_the_coverage_numbers(tmp_path):
    """id: ADR-0008"""
    root = corpus(tmp_path)
    spec = QuerySpec(person=("Anna Beispiel",))

    payload = render_json(ask(root, person=("Anna Beispiel",)), spec)

    assert payload["matched_units"] == 2
    assert set(payload["people_coverage"]) == {
        "mentions",
        "resolved",
        "ambiguous",
        "shared",
        "unresolved",
    }
    assert payload["units"][0]["records"][0]["kind"]
    assert payload["offset"] == 0
    assert payload["limit"] == 25
    assert payload["units"][0]["participants"]
    assert "thread_mates" in payload["units"][0]
    assert payload["units"][0]["gist"] == "a gist"


def test_offset_pages_matched_units_without_changing_the_count(tmp_path):
    """id: ADR-0008"""
    for i in range(30):
        day = i + 1
        unit(
            tmp_path,
            f"2024-01-{day:02d}_0930_u_{1000 + i}",
            [ANNA],
            [event(date=f"2024-01-{day:02d}")],
            date=f"2024-01-{day:02d}T09:30:00",
        )
    build_index(ArchiveStorage(tmp_path))

    first = ask(tmp_path, offset=0, limit=25)
    second = ask(tmp_path, offset=25, limit=25)

    assert first.matched_units == 30
    assert second.matched_units == 30
    assert first.shown_units == 25
    assert second.shown_units == 5
    first_paths = [u.path for u in first.units]
    second_paths = [u.path for u in second.units]
    assert first_paths != second_paths
    assert not set(first_paths) & set(second_paths)
    assert len(set(first_paths) | set(second_paths)) == 30
    payload = render_json(second, QuerySpec(offset=25, limit=25))
    assert payload["offset"] == 25
    assert payload["limit"] == 25
    assert payload["shown_units"] == 5


def test_thread_mates_are_the_parent_and_child(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [ANNA],
        [event()],
        message_id="<a@example.test>",
    )
    unit(
        tmp_path,
        "2024-01-16_0930_b_1002",
        [ANNA],
        [event()],
        date="2024-01-16T09:30:00",
        message_id="<b@example.test>",
        in_reply_to=["<a@example.test>"],
    )
    build_index(ArchiveStorage(tmp_path))
    conn = open_index(tmp_path)
    try:
        assert thread_mates(conn, "2024-01-15_0930_a_1001") == [
            "2024-01-16_0930_b_1002"
        ]
        assert thread_mates(conn, "2024-01-16_0930_b_1002") == [
            "2024-01-15_0930_a_1001"
        ]
        assert thread_mates(conn, "no-such-unit") == []
        payload = render_json(search(conn, QuerySpec()), QuerySpec())
    finally:
        conn.close()
    by_path = {row["path"]: row["thread_mates"] for row in payload["units"]}
    assert by_path["2024-01-15_0930_a_1001"] == ["2024-01-16_0930_b_1002"]
    assert by_path["2024-01-16_0930_b_1002"] == ["2024-01-15_0930_a_1001"]


def test_thread_mates_without_a_threads_table_are_empty(tmp_path):
    """id: ADR-0008"""
    conn = sqlite3.connect(tmp_path / "bare.sqlite")
    conn.execute("CREATE TABLE units (id INTEGER PRIMARY KEY, path TEXT)")
    conn.execute("INSERT INTO units (path) VALUES ('2024-01-15_0930_a_1001')")
    assert thread_mates(conn, "2024-01-15_0930_a_1001") == []
    conn.close()


def test_nothing_matched_is_a_sentence_not_an_empty_screen(tmp_path):
    """id: ADR-0008"""
    root = corpus(tmp_path)

    printed = render_text(
        ask(root, text="nothing like this exists"), QuerySpec(text="x")
    )

    assert printed.startswith("Nothing matched.")


# ---------------------------------------------------------------------------
# Absence: --unanswered carries feature 19's two refusals
# ---------------------------------------------------------------------------


def test_unanswered_defaults_to_verified_and_says_what_empty_means(tmp_path):
    """An unconfirmed quote is not evidence a promise went unanswered.

    id: ADR-0008
    """
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [ANNA],
        [
            event(
                kind=EventKind.REQUEST,
                description="bitte um Frist",
                verified=False,
                overlap=0.1,
            )
        ],
    )
    build_index(ArchiveStorage(tmp_path))

    result = ask(tmp_path, unanswered=True)
    printed = render_text(result, QuerySpec(unanswered=True))

    assert result.matched_units == 0
    assert "grade verified" in printed
    assert "lower --grade" in printed


def test_lowering_the_grade_admits_an_unverified_obligation(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [ANNA],
        [
            event(
                kind=EventKind.REQUEST,
                description="bitte um Frist",
                verified=False,
                overlap=0.1,
            )
        ],
    )
    build_index(ArchiveStorage(tmp_path))

    at_verified = ask(tmp_path, unanswered=True)
    at_unsupported = ask(tmp_path, unanswered=True, grade="unsupported")

    assert at_verified.matched_units == 0
    assert [e.description for u in at_unsupported.units for e in u.events] == [
        "bitte um Frist"
    ]
    assert [e.grade for u in at_unsupported.units for e in u.events] == ["unsupported"]


def test_a_near_miss_is_admitted_at_near_miss_but_not_at_verified(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [ANNA],
        [
            event(
                kind=EventKind.DEADLINE,
                description="Frist",
                verified=False,
                overlap=0.9,
            )
        ],
    )
    build_index(ArchiveStorage(tmp_path))

    assert ask(tmp_path, unanswered=True).matched_units == 0
    result = ask(tmp_path, unanswered=True, grade="near_miss")
    assert [e.grade for u in result.units for e in u.events] == ["near_miss"]


def test_a_near_miss_reason_is_admitted_at_near_miss_whatever_its_overlap(tmp_path):
    """RV1: the index stores the reason, so the SQL floor and the grade on the
    hit read it the way ``grade_for`` does - a one-character near-miss with an
    overlap under the cut is still a near-miss, and a plain failure beside it
    with the same overlap is not.

    id: ADR-0008
    """
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [ANNA],
        [
            event(
                kind=EventKind.DEADLINE,
                description="Frist fast wortgleich",
                verified=False,
                verification_reason="near-miss",
                overlap=0.3,
            ),
            event(
                kind=EventKind.DEADLINE,
                description="Frist erfunden",
                verified=False,
                verification_reason="quote",
                overlap=0.3,
            ),
        ],
    )
    build_index(ArchiveStorage(tmp_path))

    assert ask(tmp_path, unanswered=True).matched_units == 0
    result = ask(tmp_path, unanswered=True, grade="near_miss")
    assert [(e.description, e.grade) for u in result.units for e in u.events] == [
        ("Frist fast wortgleich", "near_miss")
    ]
    wide = ask(tmp_path, unanswered=True, grade="unsupported")
    assert sorted((e.description, e.grade) for u in wide.units for e in u.events) == [
        ("Frist erfunden", "unsupported"),
        ("Frist fast wortgleich", "near_miss"),
    ]


def test_as_of_marks_only_the_records_already_past_their_date(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [ANNA],
        [event(kind=EventKind.DEADLINE, description="past", date="2024-02-01")],
    )
    unit(
        tmp_path,
        "2024-01-16_0930_b_1002",
        [ANNA],
        [event(kind=EventKind.DEADLINE, description="future", date="2099-01-01")],
        date="2024-01-16T09:30:00",
    )
    build_index(ArchiveStorage(tmp_path))

    spec = QuerySpec(unanswered=True, as_of="2024-06-01")
    result = ask(tmp_path, unanswered=True, as_of="2024-06-01")
    printed = render_text(result, spec)
    overdue = [e.description for u in result.units for e in u.events if e.overdue]

    assert result.overdue == 1
    assert overdue == ["past"]
    assert printed.count("⏰ overdue") == 1
    assert "as of 2024-06-01: 1" in printed


def test_an_unreadable_as_of_marks_nothing_and_says_so(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [ANNA],
        [event(kind=EventKind.DEADLINE, description="past", date="2024-02-01")],
    )
    build_index(ArchiveStorage(tmp_path))

    result = ask(tmp_path, unanswered=True, as_of="whenever")
    printed = render_text(result, QuerySpec(unanswered=True, as_of="whenever"))

    assert result.overdue == 0
    assert "not a readable date" in printed


def test_a_dangling_parent_marks_the_finding_uncertain(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [ANNA],
        [event(kind=EventKind.REQUEST, description="bitte um Frist")],
        message_id="<a@example.test>",
        in_reply_to=["<gone@example.test>"],
    )
    build_index(ArchiveStorage(tmp_path))

    result = ask(tmp_path, unanswered=True)
    printed = render_text(result, QuerySpec(unanswered=True))
    hit = result.units[0].events[0]

    assert hit.uncertain_because
    assert "outside the archive" in hit.uncertain_because
    assert "⚠️ uncertain" in printed
    assert "outside the archive" in printed


def test_a_gap_elsewhere_in_the_thread_still_makes_a_finding_uncertain(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [ANNA],
        [],
        message_id="<a@example.test>",
        in_reply_to=["<gone@example.test>"],
    )
    unit(
        tmp_path,
        "2024-01-16_0930_b_1002",
        [ANNA],
        [event(kind=EventKind.COMMITMENT, description="I will send it")],
        date="2024-01-16T09:30:00",
        message_id="<b@example.test>",
        in_reply_to=["<a@example.test>"],
    )
    build_index(ArchiveStorage(tmp_path))

    result = ask(tmp_path, unanswered=True)
    hit = result.units[0].events[0]

    assert "thread references" in hit.uncertain_because
    assert "outside the archive" not in hit.uncertain_because
