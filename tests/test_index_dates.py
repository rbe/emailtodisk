"""Where a record is filed in time: the index, `query` and the timeline share one rule.

A record's date files it only when it is a date this archive reads (ISO:
``YYYY``, ``YYYY-MM``, ``YYYY-MM-DD``, optionally a time) and its own quote does
not contradict it. Anything else counts as undated, everywhere a date is
compared or grouped, while the text the model wrote stays visible. Bugs 107,
113, 120, 130 and 133.
"""

from __future__ import annotations

from dataclasses import fields, replace

import pytest

from email_to_disk.analysis.schema import Event, EventKind
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.index import build
from email_to_disk.index.build import build_index
from email_to_disk.index.query_json import render_json
from email_to_disk.index.query_spec import QuerySpec
from email_to_disk.index.query_text import render_text
from email_to_disk.index.timeline import MONTH_CAP, timeline_window
from tests.test_index_query import ANNA, ask, corpus, event, unit


def _contradicted(monkeypatch, *descriptions: str) -> None:
    """Stand in for the date check (bug 107) until `Event.date_check` exists.

    The index reads the field through `build._date_check`; this marks the
    records with these descriptions as contradicted and leaves the rest as
    the stored field says, so the test means the same before and after the
    field lands.
    """
    real = build._date_check

    def patched(record) -> str:
        return "contradicted" if record.description in descriptions else real(record)

    monkeypatch.setattr(build, "_date_check", patched)


def _all_records(body: dict) -> list[dict]:
    return [r for month in [*body["months"], body["undated"]] for r in month["records"]]


# ---------------------------------------------------------------------------
# Bug 130: a date that is not ISO is undated, and its text stays visible
# ---------------------------------------------------------------------------


def test_an_unreadable_date_does_not_match_a_date_filter(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [ANNA],
        [
            event(date="unbekannt", description="date unknown to the model"),
            event(date="Anfang März", description="early March, no year"),
            event(date="2024-01-20", description="a dated one"),
        ],
    )
    build_index(ArchiveStorage(tmp_path))

    # "unbekannt" >= "2025-01" and "Anfang März" >= "2025-01" as text.
    assert ask(tmp_path, since="2025-01").matched_units == 0

    everything = ask(tmp_path)
    by_description = {h.description: h for u in everything.units for h in u.events}
    assert by_description["date unknown to the model"].date == "unbekannt"
    assert by_description["early March, no year"].date == "Anfang März"
    assert by_description["date unknown to the model"].date_filed == ""
    assert by_description["a dated one"].date_filed == "2024-01-20"
    printed = render_text(everything, QuerySpec())
    assert '"Anfang März" is not a date this archive reads' in printed
    records = render_json(everything, QuerySpec())["units"][0]["records"]
    assert {r["date"]: r["date_problem"] for r in records} == {
        "unbekannt": "unreadable",
        "Anfang März": "unreadable",
        "2024-01-20": "",
    }


def test_the_date_filter_note_counts_the_unreadable_dates(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [ANNA],
        [event(date="unbekannt"), event(date="2024-01-20")],
    )
    build_index(ArchiveStorage(tmp_path))

    notes = " ".join(ask(tmp_path, since="2024-01").notes)
    assert "1 with a date this archive cannot read" in notes


def test_a_non_iso_date_goes_to_the_real_undated_block(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [ANNA],
        [
            event(date="15.07.2024", description="day-first, not ISO"),
            event(date="2024-01-20", description="dated"),
        ],
    )
    build_index(ArchiveStorage(tmp_path))

    body = timeline_window(tmp_path)
    assert "undated" not in [month["key"] for month in body["months"]]
    assert body["undated"]["count"] == 1
    opened = timeline_window(tmp_path, month="undated")
    assert [r["description"] for r in opened["undated"]["records"]] == [
        "day-first, not ISO"
    ]
    assert opened["undated"]["records"][0]["date"] == "15.07.2024"
    assert opened["undated"]["records"][0]["date_problem"] == "unreadable"


# ---------------------------------------------------------------------------
# Bug 120: year-only and month-only records go with their period
# ---------------------------------------------------------------------------


def _periods(tmp_path):
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [ANNA],
        [
            event(date="2024", description="sometime in 2024"),
            event(date="2024-08", description="sometime in August"),
            event(date="2024-08-12", description="on the twelfth"),
            event(date="2023-11-02", description="the year before"),
        ],
    )
    build_index(ArchiveStorage(tmp_path))
    return tmp_path


def test_the_default_view_opens_the_latest_month_not_a_fake_one(tmp_path):
    """id: ADR-0008"""
    body = timeline_window(_periods(tmp_path))

    opened = [month["key"] for month in body["months"] if month["open"]]
    assert opened == ["2024-08"]
    assert body["undated"]["open"] is False
    assert body["undated"]["count"] == 0


def test_a_year_only_record_is_a_group_at_the_start_of_its_year(tmp_path):
    """id: ADR-0008"""
    body = timeline_window(_periods(tmp_path))

    keys = [month["key"] for month in body["months"]]
    assert keys == ["2023-11", "2024", "2024-08"]
    year = next(month for month in body["months"] if month["key"] == "2024")
    assert year["count"] == 1
    assert "month unknown" in year["label"]

    opened = timeline_window(tmp_path, month="2024")
    year = next(month for month in opened["months"] if month["key"] == "2024")
    assert year["open"] is True
    assert [r["description"] for r in year["records"]] == ["sometime in 2024"]
    assert year["records"][0]["known_to"] == "year"
    assert year["records"][0]["period"] == "2024"


def test_a_month_only_record_is_in_its_month_marked_day_unknown(tmp_path):
    """id: ADR-0008"""
    body = timeline_window(_periods(tmp_path))

    august = next(month for month in body["months"] if month["key"] == "2024-08")
    known = {r["description"]: r["known_to"] for r in august["records"]}
    assert known == {"sometime in August": "month", "on the twelfth": "day"}


def test_centering_a_year_only_record_opens_its_group(tmp_path):
    """id: ADR-0008"""
    body = timeline_window(_periods(tmp_path), path="2024-01-15_0930_a_1001", ordinal=0)

    center = next(r for r in _all_records(body) if r["center"])
    assert center["description"] == "sometime in 2024"
    assert next(m for m in body["months"] if m["key"] == "2024")["open"] is True


def test_a_capped_month_says_how_many_more_and_how_to_see_them(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-05-01_0930_a_1001",
        [ANNA],
        [
            event(date=f"2024-05-{1 + i % 28:02d}", description=f"r{i}")
            for i in range(MONTH_CAP + 5)
        ],
    )
    build_index(ArchiveStorage(tmp_path))

    body = timeline_window(tmp_path)
    may = next(month for month in body["months"] if month["key"] == "2024-05")
    assert len(may["records"]) == MONTH_CAP
    assert may["count"] == MONTH_CAP + 5
    assert may["more"] == 5
    assert f"{MONTH_CAP} of {MONTH_CAP + 5}" in body["note"]
    assert "--since 2024-05 --until 2024-05" in body["note"]


# ---------------------------------------------------------------------------
# Bug 107: a date its quote contradicts files as undated, shown and marked
# ---------------------------------------------------------------------------


def _contradiction(tmp_path, monkeypatch):
    _contradicted(monkeypatch, "quote says 12 July")
    unit(
        tmp_path,
        "2024-07-10_0930_a_1001",
        [ANNA],
        [
            event(
                date="2024-12-07",
                description="quote says 12 July",
                quote="am 12.07.2024",
            ),
            event(date="2024-07-10", description="dated and fine"),
        ],
        date="2024-07-10T09:30:00",
    )
    build_index(ArchiveStorage(tmp_path))
    return tmp_path


def test_a_contradicted_date_files_as_undated_on_the_timeline(tmp_path, monkeypatch):
    """id: ADR-0008"""
    body = timeline_window(_contradiction(tmp_path, monkeypatch))

    assert "2024-12" not in [month["key"] for month in body["months"]]
    assert body["undated"]["count"] == 1
    opened = timeline_window(tmp_path, month="undated")
    record = opened["undated"]["records"][0]
    assert record["date"] == "2024-12-07"
    assert record["date_check"] == "contradicted"
    assert record["date_problem"] == "contradicted"


def test_a_contradicted_date_does_not_match_a_date_filter(tmp_path, monkeypatch):
    """id: ADR-0008"""
    root = _contradiction(tmp_path, monkeypatch)

    assert ask(root, since="2024-12").matched_units == 0
    found = ask(root)
    hit = next(
        h
        for u in found.units
        for h in u.events
        if h.description == "quote says 12 July"
    )
    assert hit.date == "2024-12-07"
    assert hit.date_check == "contradicted"
    assert "date 2024-12-07 contradicts its quote" in render_text(found, QuerySpec())


def test_query_filters_on_the_stored_date_check(tmp_path, monkeypatch):
    """id: ADR-0008"""
    root = _contradiction(tmp_path, monkeypatch)

    contradicted = ask(root, date_checks=("contradicted",))
    assert [h.description for u in contradicted.units for h in u.events] == [
        "quote says 12 July"
    ]
    unchecked = ask(root, date_checks=("unchecked",))
    assert [h.description for u in unchecked.units for h in u.events] == [
        "dated and fine"
    ]


def test_a_contradicted_deadline_is_not_overdue(tmp_path, monkeypatch):
    """id: ADR-0008"""
    _contradicted(monkeypatch, "pay by")
    unit(
        tmp_path,
        "2024-07-10_0930_a_1001",
        [ANNA],
        [
            event(date="2024-01-01", kind=EventKind.DEADLINE, description="pay by"),
            event(date="2024-07-10", description="dated"),
        ],
        date="2024-07-10T09:30:00",
    )
    build_index(ArchiveStorage(tmp_path))

    found = ask(tmp_path, unanswered=True, as_of="2024-08-01")
    assert [h.description for u in found.units for h in u.events] == ["pay by"]
    assert found.overdue == 0


def test_a_corrected_date_is_not_judged_by_the_check_of_the_old_one():
    # A human replaced the date (feature 41): the stored check was of the old one.
    """id: ADR-0008"""
    corrected = replace(
        event(date="2024-07-12"), review="amended", review_was='{"date": "2024-12-07"}'
    )
    other_field = replace(
        event(date="2024-12-07"), review="amended", review_was='{"description": "x"}'
    )

    assert build._current_check(corrected, "contradicted") == ""
    assert build._current_check(other_field, "contradicted") == "contradicted"
    assert build._current_check(event(date="2024-07-12"), "confirmed") == "confirmed"


@pytest.mark.skipif(
    "date_check" not in {f.name for f in fields(Event)},
    reason="Event.date_check lands with the date check (bug 107, agent A)",
)
def test_the_stored_date_check_reaches_the_index(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-07-10_0930_a_1001",
        [ANNA],
        [
            replace(
                event(date="2024-12-07", description="contradicted"),
                date_check="contradicted",
            ),
            replace(
                event(date="2024-07-10", description="confirmed"),
                date_check="confirmed",
            ),
        ],
    )
    build_index(ArchiveStorage(tmp_path))

    found = ask(tmp_path)
    checks = {
        h.description: (h.date_check, h.date_filed)
        for u in found.units
        for h in u.events
    }
    assert checks == {
        "contradicted": ("contradicted", ""),
        "confirmed": ("confirmed", "2024-07-10"),
    }


# ---------------------------------------------------------------------------
# Bug 113: an empty person answer still states its denominator
# ---------------------------------------------------------------------------


def test_an_empty_person_answer_prints_people_coverage(tmp_path):
    """id: ADR-0008"""
    root = corpus(tmp_path)
    spec = QuerySpec(person=("anna@example.test",), kinds=("deadline",))

    result = ask(root, person=("anna@example.test",), kinds=("deadline",))
    printed = render_text(result, spec)

    assert result.matched_units == 0
    assert "People:" in printed
    assert "name mentions resolved" in printed


# ---------------------------------------------------------------------------
# Bug 133: a unit with no dated record is found by its send date, and
# --verified-only keeps hits that have no records
# ---------------------------------------------------------------------------


def _send_dates(tmp_path):
    unit(
        tmp_path,
        "2024-03-10_0930_a_1001",
        [ANNA],
        [],
        subject="Bescheid ohne Eintrag",
        date="2024-03-10T09:30:00",
    )
    unit(
        tmp_path,
        "2024-03-12_0930_b_1002",
        [ANNA],
        [event(date=None, description="undated")],
        subject="undated record",
        date="2024-03-12T09:30:00",
    )
    unit(
        tmp_path,
        "2024-05-01_0930_c_1003",
        [ANNA],
        [],
        subject="May, no records",
        date="2024-05-01T09:30:00",
    )
    unit(
        tmp_path,
        "2024-03-20_0930_d_1004",
        [ANNA],
        [event(date="2024-06-01", description="June")],
        subject="sent in March, about June",
        date="2024-03-20T09:30:00",
    )
    build_index(ArchiveStorage(tmp_path))
    return tmp_path


def test_a_unit_with_no_dated_record_is_found_by_its_send_date(tmp_path):
    """id: ADR-0008"""
    root = _send_dates(tmp_path)
    spec = QuerySpec(since="2024-03", until="2024-03")

    result = ask(root, since="2024-03", until="2024-03")

    by_path = {u.path: u for u in result.units}
    assert set(by_path) == {"2024-03-10_0930_a_1001", "2024-03-12_0930_b_1002"}
    assert all(u.matched_by_send_date for u in by_path.values())
    assert [h.description for h in by_path["2024-03-12_0930_b_1002"].events] == [
        "undated"
    ]
    assert any("send date" in note for note in result.notes)
    printed = render_text(result, spec)
    assert "matched by its send date" in printed
    assert render_json(result, spec)["units"][0]["matched_by_send_date"] is True


def test_a_dated_record_is_still_found_by_its_own_date(tmp_path):
    """id: ADR-0008"""
    root = _send_dates(tmp_path)

    result = ask(root, since="2024-06", until="2024-06")

    assert [u.path for u in result.units] == ["2024-03-20_0930_d_1004"]
    assert result.units[0].matched_by_send_date is False


def test_a_record_filter_does_not_reach_a_unit_with_no_records(tmp_path):
    """id: ADR-0008"""
    root = _send_dates(tmp_path)

    result = ask(root, since="2024-03", until="2024-03", kinds=("deadline",))

    assert result.matched_units == 0


def test_verified_only_keeps_a_text_hit_with_no_records(tmp_path):
    """id: ADR-0008"""
    root = _send_dates(tmp_path)
    spec = QuerySpec(text="Bescheid", verified_only=True)

    result = ask(root, text="Bescheid", verified_only=True)

    assert [u.path for u in result.units] == ["2024-03-10_0930_a_1001"]
    assert result.units[0].no_records is True
    assert "no records" in render_text(result, spec)
    assert render_json(result, spec)["units"][0]["no_records"] is True


def test_verified_only_still_drops_a_unit_whose_records_all_failed(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [ANNA],
        [event(verified=False)],
        subject="Bescheid",
    )
    build_index(ArchiveStorage(tmp_path))

    assert ask(tmp_path, text="Bescheid", verified_only=True).matched_units == 0


# ---------------------------------------------------------------------------
# Bug 108: a partial date is overdue only once its whole period has ended
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("date", "as_of", "overdue"),
    [
        ("2024-07", "2024-07-02", False),
        ("2024-07", "2024-07-31", False),
        ("2024-07", "2024-08-01", True),
        ("2024", "2024-07-02", False),
        ("2024", "2024-12-31", False),
        ("2024", "2025-01-01", True),
        ("2024-07-02", "2024-07-02", False),
        ("2024-07-02", "2024-07-03", True),
    ],
)
def test_unanswered_marks_a_period_overdue_only_after_it_ends(
    tmp_path, date, as_of, overdue
):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-06-10_0930_a_1001",
        [ANNA],
        [event(date=date, kind=EventKind.DEADLINE, description="due")],
        date="2024-06-10T09:30:00",
    )
    build_index(ArchiveStorage(tmp_path))
    spec = QuerySpec(unanswered=True, as_of=as_of)

    found = ask(tmp_path, unanswered=True, as_of=as_of)

    assert [h.description for u in found.units for h in u.events] == ["due"]
    assert found.overdue == int(overdue)
    assert ("⏰ overdue" in render_text(found, spec)) is overdue
