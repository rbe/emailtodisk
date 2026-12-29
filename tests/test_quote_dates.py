"""Bug 107: an event's date is checked against the dates its own quote states.

Pure data and tmp_path only: no model, no network. The reverify test replaces
the provider factory with one that fails on any use.
"""

from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path

import pytest

from email_to_disk.analysis import store
from email_to_disk.analysis.pipeline import reverify_mailbox
from email_to_disk.analysis.quote_dates import dates_in, date_check
from email_to_disk.analysis.render import (
    CONTRADICTED_DATE_MARKER,
    UNDATED_SECTION_TITLE,
    render_email_summary,
    render_master_timeline,
)
from email_to_disk.analysis.schema import (
    SCHEMA_VERSION,
    EmailAnalysis,
    Event,
    EventKind,
    SourceRef,
    filed_date,
)
from email_to_disk.analysis.serde import (
    analysis_from_dict,
    analysis_to_dict,
    event_from_dict,
)
from email_to_disk.analysis.verify import verify_analysis

BODY = "message_body.txt"


def _read(quote: str) -> list[tuple]:
    return [(d.year, d.month, d.day) for d in dates_in(quote)]


# ---------------------------------------------------------------------------
# The reader: which forms are read, and which are deliberately not
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "quote, expected",
    [
        ("am 12.07.2024", [(2024, 7, 12)]),
        ("am 12.7.2024", [(2024, 7, 12)]),
        ("am 12. 07. 2024", [(2024, 7, 12)]),
        ("am 2024-07-12 um 10 Uhr", [(2024, 7, 12)]),
        ("bis zum 12.07. bitte", [(None, 7, 12)]),
        ("am 12.07.24", [(None, 7, 12)]),  # a two-digit year names no century
        ("am 12. Juli 2024", [(2024, 7, 12)]),
        ("am 12. Juli", [(None, 7, 12)]),
        ("am 3. März 2025", [(2025, 3, 3)]),
        ("am 3. Maerz 2025", [(2025, 3, 3)]),
        ("am 9. Jän. 2025", [(2025, 1, 9)]),
        ("on July 12, 2024", [(2024, 7, 12)]),
        ("on July 12th", [(None, 7, 12)]),
        ("on 12 July 2024", [(2024, 7, 12)]),
        ("on the 12th of July 2024", [(2024, 7, 12)]),
        ("im Juli 2024", [(2024, 7, None)]),
        ("in July, 2024", [(2024, 7, None)]),
        (
            "am 12.07.2024 oder spaetestens am 19.07.2024",
            [(2024, 7, 12), (2024, 7, 19)],
        ),
    ],
)
def test_the_listed_forms_are_read(quote, expected):
    """id: ADR-0007"""
    assert _read(quote) == expected


@pytest.mark.parametrize(
    "quote",
    [
        "am 7/12/24",  # slash: day-month or month-day is a coin flip
        "am 07/12/2024",
        "im Juli",  # a month name alone
        "you may send it",
        "im Jahr 2024",  # a bare year
        "Betrag 1.250.000 EUR",
        "Version 3.2.1",
        "um 12.30. Uhr",  # month 30 is a clock time, not a date
        "am 31.02.2024",  # no such day
        "Julius Caesar 12",
        "Rechnung 4711",
    ],
)
def test_forms_not_read_yield_no_date(quote):
    """id: ADR-0007"""
    assert _read(quote) == []


# ---------------------------------------------------------------------------
# The comparison, at the event's precision
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "date, quote, verdict",
    [
        # The bug: the model read 12.07. as December 7th.
        ("2024-12-07", "am 12.07.2024", "contradicted"),
        ("2024-07-12", "am 12.07.2024", "confirmed"),
        ("2024-07-12", "am 12.12.2024", "contradicted"),
        # At the event's precision: a month event is confirmed by a day in it.
        ("2024-07", "am 12.07.2024", "confirmed"),
        ("2024-08", "am 12.07.2024", "contradicted"),
        ("2024", "am 12.07.2024", "confirmed"),
        ("2023", "am 12.07.2024", "contradicted"),
        # A yearless date agrees when day and month agree.
        ("2024-07-12", "bis zum 12.07.", "confirmed"),
        ("2025-07-12", "bis zum 12.07.", "confirmed"),
        ("2024-07-13", "bis zum 12.07.", "contradicted"),
        # A year event shares no part with a yearless date: no evidence either way.
        ("2024", "bis zum 12.07.", "absent"),
        # A coarser quote agrees on the parts it states.
        ("2024-07-12", "im Juli 2024", "confirmed"),
        ("2024-12-07", "im Juli 2024", "contradicted"),
        ("2024-07-12T09:30", "am 12. Juli 2024 um 9:30", "confirmed"),
        ("2024-07-12", "on July 12, 2024", "confirmed"),
        ("2024-12-07", "on July 12, 2024", "contradicted"),
        # Several dates: confirmed if any agrees, contradicted only if none does.
        ("2024-07-19", "am 12.07.2024 oder am 19.07.2024", "confirmed"),
        ("2024-07-20", "am 12.07.2024 oder am 19.07.2024", "contradicted"),
        # No date the reader understands, or no date on the event.
        ("2024-07-12", "Die Besprechung ist bestaetigt.", "absent"),
        ("2024-12-07", "am 7/12/24", "absent"),  # slash dates never flag
        (None, "am 12.07.2024", "absent"),
        ("irgendwann", "am 12.07.2024", "absent"),
        # One end of a range or list can confirm, never contradict.
        ("2024-07-12", "vom 12. bis 14. Juli 2024", "absent"),
        ("2024-07-14", "vom 12. bis 14. Juli 2024", "confirmed"),
        ("2024-07-12", "am 12.-14.07.2024", "absent"),
        ("2024-07-03", "am 3., 4. und 5. Juli", "absent"),
        ("2024-07-12", "July 12-14, 2024", "confirmed"),
        ("2024-07-13", "July 12-14, 2024", "absent"),
        # "bis" as a deadline, not a range: still read.
        ("2024-12-07", "Zahlung bis 12.07.2024", "contradicted"),
    ],
)
def test_date_check(date, quote, verdict):
    """id: ADR-0007"""
    assert date_check(date, quote) == verdict


# ---------------------------------------------------------------------------
# verify sets it; serde keeps it; an old file reads as never checked
# ---------------------------------------------------------------------------


def _event(date, quote, **kwargs) -> Event:
    return Event(
        date=date,
        precision=kwargs.pop("precision", "day"),
        kind=kwargs.pop("kind", EventKind.APPOINTMENT),
        subtype="",
        description=kwargs.pop("description", "Termin"),
        actors=(),
        source=SourceRef(file=BODY, quote=quote),
        confidence=0.9,
        **kwargs,
    )


def _analysis(
    *events: Event, folder: str = "2024-07-01_0900_Termin_1"
) -> EmailAnalysis:
    return EmailAnalysis(
        schema_version=SCHEMA_VERSION,
        message_uid="1",
        sent_at="2024-07-01T09:00:00+02:00",
        subject="Termin",
        language="German",
        participants=(),
        gist="Ein Termin.",
        events=tuple(events),
        action_items=(),
        model="test",
        generated_at="2024-07-01T10:00:00+00:00",
        folder=folder,
    )


SOURCE = "Der Termin ist am 12.07.2024. Die Besprechung ist bestaetigt."


def test_verify_sets_date_check_on_every_event_and_a_contradiction_stays_verified():
    """id: ADR-0007"""
    checked = verify_analysis(
        _analysis(
            _event("2024-12-07", "Der Termin ist am 12.07.2024"),
            _event("2024-07-12", "Der Termin ist am 12.07.2024"),
            _event("2024-07-12", "Die Besprechung ist bestaetigt"),
            _event(
                "2024-07-12", "am 13.07.2024 nicht im Text"
            ),  # unverified, still checked
        ),
        {BODY: SOURCE},
    )
    assert [e.date_check for e in checked.events] == [
        "contradicted",
        "confirmed",
        "absent",
        "contradicted",
    ]
    contradicted = checked.events[0]
    assert contradicted.verified is True
    assert contradicted.date == "2024-12-07"  # kept as the model wrote it
    assert [e.verified for e in checked.events] == [True, True, True, False]


def test_date_check_round_trips_and_an_older_record_reads_as_never_checked():
    """id: ADR-0007"""
    stored = replace(_event("2024-12-07", "am 12.07.2024"), date_check="contradicted")
    payload = analysis_to_dict(_analysis(stored))
    assert payload["events"][0]["date_check"] == "contradicted"
    assert analysis_from_dict(payload).events[0].date_check == "contradicted"

    del payload["events"][0]["date_check"]
    assert analysis_from_dict(payload).events[0].date_check == ""
    assert event_from_dict({"date_check": "whatever"}).date_check == ""


def test_an_analysis_without_date_check_loads_unchanged_from_disk(tmp_path: Path):
    """No schema bump: a schema-7 file written before the field reads as "" and
    is not rewritten by loading - only reverify fills it in.

    id: ADR-0007
    """
    payload = analysis_to_dict(_analysis(_event("2024-12-07", "am 12.07.2024")))
    assert "date_check" not in payload["events"][0]
    target = tmp_path / "analysis.json"
    target.write_text(json.dumps(payload), encoding="utf-8")
    before = target.read_text(encoding="utf-8")

    loaded = store.load(tmp_path)

    assert loaded.events[0].date_check == ""
    assert target.read_text(encoding="utf-8") == before


# ---------------------------------------------------------------------------
# Render: marked where shown, filed as undated in the timeline
# ---------------------------------------------------------------------------


def _contradicted() -> EmailAnalysis:
    return verify_analysis(
        _analysis(
            _event(
                "2024-12-07",
                "Der Termin ist am 12.07.2024",
                description="Falsch gelesen",
            ),
            _event(
                "2024-07-12",
                "Der Termin ist am 12.07.2024",
                description="Richtig gelesen",
            ),
        ),
        {BODY: SOURCE},
    )


def test_a_contradicted_date_is_shown_marked_in_the_unit_summary():
    """id: ADR-0007"""
    text = render_email_summary(_contradicted())
    wrong = next(line for line in text.splitlines() if "Falsch gelesen" in line)
    right = next(line for line in text.splitlines() if "Richtig gelesen" in line)
    assert f"**2024-12-07** {CONTRADICTED_DATE_MARKER}" in wrong
    assert CONTRADICTED_DATE_MARKER == "⚠️ contradicts its quote"
    assert CONTRADICTED_DATE_MARKER not in right
    assert "**2024-07-12**" in right


def test_a_contradicted_date_files_as_undated_in_the_timeline():
    """id: ADR-0007"""
    analysis = _contradicted()
    assert filed_date(analysis.events[0]) is None
    assert filed_date(analysis.events[1]) == "2024-07-12"

    text = render_master_timeline([analysis])
    timeline, undated = text.split(f"## {UNDATED_SECTION_TITLE}")
    assert "### 2024-12-07" not in text  # no heading for a date the quote contradicts
    assert "Falsch gelesen" not in timeline
    assert "Falsch gelesen" in undated
    assert f"**2024-12-07** {CONTRADICTED_DATE_MARKER}" in undated
    assert "### 2024-07-12" in timeline and "Richtig gelesen" in timeline


# ---------------------------------------------------------------------------
# reverify fills it for a stored archive, with no model call
# ---------------------------------------------------------------------------


class _ExplodingProvider:
    def __getattr__(self, name):  # pragma: no cover - only reached on failure
        raise AssertionError(
            f"reverify must not touch the LLM provider (called {name!r})"
        )


def test_reverify_rewrites_an_analysis_whose_only_change_is_date_check(
    tmp_path: Path, settings_for, monkeypatch
):
    """id: ADR-0007"""
    monkeypatch.setattr(
        "email_to_disk.analysis.pipeline.create_provider",
        lambda *a, **k: _ExplodingProvider(),
    )
    root = tmp_path / "mailbox"
    folder = "2024-07-01_0900_Termin_1"
    unit_dir = root / "2024-07" / folder
    unit_dir.mkdir(parents=True)
    (unit_dir / BODY).write_text(SOURCE, encoding="utf-8")

    # Everything verify would write, except date_check: as a file written
    # before bug 107's fix looks once loaded.
    current = verify_analysis(
        _analysis(_event("2024-12-07", "Der Termin ist am 12.07.2024"), folder=folder),
        {BODY: SOURCE},
    )
    stale = replace(
        current, events=tuple(replace(e, date_check="") for e in current.events)
    )
    store.save(unit_dir, stale)

    assert reverify_mailbox(settings_for(root)) == 1
    reloaded = store.load(unit_dir)
    assert reloaded.events[0].date_check == "contradicted"
    assert reloaded.events[0].verified is True
    assert reloaded.events[0].date == "2024-12-07"

    # And a second pass has nothing left to do.
    assert reverify_mailbox(settings_for(root)) == 0


# ---------------------------------------------------------------------------
# date_check is stored, never asked of the model: prompt_id does not move
# ---------------------------------------------------------------------------


def _keys(node) -> set[str]:
    """Every property name anywhere in a JSON Schema blob."""
    found: set[str] = set()
    if isinstance(node, dict):
        found.update(
            node.get("properties", {})
            if isinstance(node.get("properties"), dict)
            else {}
        )
        for value in node.values():
            found |= _keys(value)
    elif isinstance(node, list):
        for value in node:
            found |= _keys(value)
    return found


def test_date_check_is_in_the_stored_schema_and_not_in_what_the_model_answers():
    """id: ADR-0007"""
    from email_to_disk.analysis.extraction_schema import (
        ANALYSIS_JSON_SCHEMA,
        EXTRACTION_JSON_SCHEMA,
    )

    assert (
        "date_check"
        in ANALYSIS_JSON_SCHEMA["properties"]["events"]["items"]["properties"]
    )
    assert "date_check" not in _keys(EXTRACTION_JSON_SCHEMA)


def test_the_stored_schema_is_not_an_ingredient_of_prompt_id(monkeypatch):
    """Adding a stored field (date_check) re-analyses nothing: prompt_id digests
    the extraction schema, not ANALYSIS_JSON_SCHEMA. Checked by hand for this
    change too: extraction_schema_id and the default prompt_id are identical at
    HEAD and with this module applied.

    id: ADR-0007
    """
    from email_to_disk.analysis import extraction_schema, prompts

    before = (prompts.extraction_schema_id(), prompts.prompt_id("unchanging"))
    events = extraction_schema.ANALYSIS_JSON_SCHEMA["properties"]["events"]["items"]
    monkeypatch.setitem(
        events["properties"], "another_stored_field", {"type": "string"}
    )
    assert (prompts.extraction_schema_id(), prompts.prompt_id("unchanging")) == before


def test_a_date_a_human_amended_is_not_marked_with_the_models_verdict():
    """The stored date_check is about the model's date. Once a correction
    replaces that date, the verdict no longer describes what is shown, so the
    reviewed record carries none - it is the human's date, filed as such.

    id: ADR-0007
    """
    from email_to_disk.analysis import review
    from email_to_disk.archive.corrections import Correction

    analysis = _contradicted()
    quote = analysis.events[0].source.quote
    fix = Correction(
        record="event",
        source_file=BODY,
        quote=quote,
        action="amend",
        values={"date": "2024-07-12"},
        was={"date": "2024-12-07"},
    )
    shown = review.apply(analysis, [fix]).analysis
    amended = next(e for e in shown.events if e.review == "amended")
    assert amended.date == "2024-07-12"
    assert amended.date_check == ""
    assert CONTRADICTED_DATE_MARKER not in render_email_summary(shown)
