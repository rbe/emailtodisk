"""Rendering is pure: same analyses in, byte-identical Markdown out, no model.

The whole point of extracting typed records is that the timeline can be
rebuilt, re-sorted and filtered for free. These tests pin that down, including
the "zero provider calls" part of the claim.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta
import os
import re
import time
from pathlib import Path

import pytest

from email_to_disk.analysis import store
from email_to_disk.analysis.pipeline import render_mailbox, reverify_mailbox
from email_to_disk.analysis.render import (
    _code_span,
    _date_sort_key,
    _escaped,
    format_action_item,
    format_event,
    parse_date,
    render_email_summary,
    render_master_timeline,
)
from email_to_disk.analysis.schema import (
    SCHEMA_VERSION,
    ActionItem,
    EmailAnalysis,
    Event,
    EventKind,
    Participant,
    SourceRef,
    VerificationSummary,
)

BODY = "message_body.txt"


def event(date, kind, description, **kwargs) -> Event:
    return Event(
        date=date,
        precision=kwargs.pop(
            "precision", "day" if date and len(date) == 10 else "month"
        ),
        kind=kind,
        subtype=kwargs.pop("subtype", ""),
        description=description,
        actors=kwargs.pop("actors", ()),
        source=kwargs.pop(
            "source", SourceRef(file=BODY, quote=f"quote for {description}")
        ),
        confidence=kwargs.pop("confidence", 0.9),
        **kwargs,
    )


def analysis(
    folder: str, sent_at: str, subject: str, events=(), **kwargs
) -> EmailAnalysis:
    return EmailAnalysis(
        schema_version=SCHEMA_VERSION,
        message_uid=kwargs.pop("message_uid", folder.rsplit("_", 1)[-1]),
        sent_at=sent_at,
        subject=subject,
        language=kwargs.pop("language", "German"),
        participants=kwargs.pop(
            "participants", (Participant("Anna", "anna@example.test", "sender"),)
        ),
        gist=kwargs.pop("gist", f"Kurzfassung von {subject}."),
        events=tuple(events),
        action_items=kwargs.pop("action_items", ()),
        model=kwargs.pop("model", "gemma4:12b"),
        generated_at=kwargs.pop("generated_at", "2024-02-01T00:00:00+00:00"),
        strategy=kwargs.pop("strategy", "structured"),
        folder=folder,
        **kwargs,
    )


@pytest.fixture
def corpus() -> list[EmailAnalysis]:
    return [
        analysis(
            "2024-01-15_0930_Rechnung_1001",
            "2024-01-15T09:30:00+01:00",
            "Rechnung 4711",
            [
                event(
                    "2024-02-01", EventKind.PAYMENT, "Zahlung faellig", actors=("Anna",)
                ),
                event(
                    None, EventKind.STATEMENT, "Undatierte Aussage", precision="unknown"
                ),
            ],
        ),
        analysis(
            "2024-01-18_1145_Projekt_1002",
            "2024-01-18T11:45:00+01:00",
            "Projektunterlagen",
            [
                event(
                    "2024-07", EventKind.DEADLINE, "Abgabe im Juli", precision="month"
                ),
                event("2024-07-15", EventKind.APPOINTMENT, "Termin Mitte Juli"),
                event(
                    "2024", EventKind.DECISION, "Entscheidung im Jahr", precision="year"
                ),
            ],
        ),
    ]


# ---------------------------------------------------------------------------
# Purity and determinism
# ---------------------------------------------------------------------------


def test_master_timeline_is_byte_identical_across_renders(corpus):
    """id: ADR-0007"""
    assert render_master_timeline(corpus) == render_master_timeline(corpus)


def test_email_summary_is_byte_identical_across_renders(corpus):
    """id: ADR-0007"""
    assert render_email_summary(corpus[0]) == render_email_summary(corpus[0])


def test_master_timeline_does_not_depend_on_input_ordering(corpus):
    """id: ADR-0007"""
    assert render_master_timeline(corpus) == render_master_timeline(
        list(reversed(corpus))
    )


# ---------------------------------------------------------------------------
# Ordering and filtering
# ---------------------------------------------------------------------------


def test_partial_dates_sort_to_the_start_of_the_period_they_name(corpus):
    """id: ADR-0007"""
    output = render_master_timeline(corpus)
    positions = [
        output.index(f"### {d}")
        for d in ("2024", "2024-02-01", "2024-07", "2024-07-15")
    ]
    assert positions == sorted(positions)


def test_undated_events_get_their_own_section(corpus):
    """id: ADR-0007"""
    output = render_master_timeline(corpus)
    assert "## Undated Events" in output
    assert output.index("## Timeline") < output.index("## Undated Events")
    # An undated event must not be wedged into the chronology.
    assert output.index("Zahlung faellig") < output.index("## Undated Events")
    assert output.index("Undatierte Aussage") > output.index("## Undated Events")


def test_timeline_can_be_filtered_by_kind(corpus):
    """id: ADR-0007"""
    output = render_master_timeline(corpus, kinds=[EventKind.PAYMENT])

    assert "Zahlung faellig" in output
    assert "Abgabe im Juli" not in output
    assert "Undatierte Aussage" not in output
    assert "**Events:** 1" in output


def test_filtering_accepts_plain_strings(corpus):
    """id: ADR-0007"""
    assert render_master_timeline(corpus, kinds=["deadline"]) == render_master_timeline(
        corpus, kinds=[EventKind.DEADLINE]
    )


def test_every_event_carries_its_source_quote(corpus):
    """id: ADR-0007"""
    output = render_master_timeline(corpus)
    assert output.count(f"source: `{BODY}`") == 5


def test_a_day_has_one_heading_and_the_time_stands_at_the_record():
    """id: ADR-0007"""
    one = analysis(
        "2024-01-15_0930_X_1001",
        "2024-01-15T09:30:00+01:00",
        "X",
        [
            event("2024-02-01T14:00", EventKind.APPOINTMENT, "Treffen"),
            event("2024-02-01", EventKind.REQUEST, "Bitte"),
            event("2024-02", EventKind.STATEMENT, "Im Februar"),
        ],
    )

    timeline = render_master_timeline([one]).partition("## Messages")[0]

    headings = [line for line in timeline.split("\n") if line.startswith("### ")]
    assert headings == ["### 2024-02", "### 2024-02-01"]
    assert timeline.count("\n\n### ") == 2  # an empty line before each heading
    assert "\n- Bitte\n" in timeline
    assert "\n- **14:00** Treffen\n" in timeline


def test_a_stated_amount_is_shown_on_any_kind():
    """id: ADR-0007"""
    owed = replace(
        event("2024-02-01", EventKind.DEADLINE, "Kaution"),
        amount=1299.5,
        currency="EUR",
    )
    assert "\n  - amount: 1299.50 EUR\n" in format_event(owed)
    rate = replace(owed, amount=0.3254, currency="")
    assert "\n  - amount: 0.3254\n" in format_event(rate)
    assert "amount" not in format_event(replace(owed, amount=None))


# ---------------------------------------------------------------------------
# Per-email summary
# ---------------------------------------------------------------------------


def test_email_summary_covers_gist_participants_events_and_actions():
    """id: ADR-0007"""
    one = analysis(
        "2024-01-15_0930_Rechnung_1001",
        "2024-01-15T09:30:00+01:00",
        "Rechnung 4711",
        [event("2024-02-01", EventKind.PAYMENT, "Zahlung faellig")],
        action_items=(
            ActionItem(
                description="Rechnung pruefen",
                owner="Ralf",
                due="2024-01-31",
                source=SourceRef(file=BODY, quote="Bitte pruefen"),
            ),
        ),
    )
    output = render_email_summary(one)

    assert output.startswith("# Rechnung 4711")
    for heading in ("## Gist", "## Participants", "## Events", "## Action Items"):
        assert heading in output
    assert "Zahlung faellig" in output
    assert "Rechnung pruefen" in output
    assert "owner: Ralf" in output


def test_prose_strategy_summary_is_the_model_text_verbatim():
    """id: ADR-0007"""
    prose = "### 1. Who Wrote What to Whom\n- **Sender:** Anna\n"
    one = analysis(
        "2024-01-15_0930_Rechnung_1001",
        "2024-01-15T09:30:00+01:00",
        "Rechnung 4711",
        gist=prose,
        strategy="prose",
    )
    assert render_email_summary(one) == prose


def test_flagged_records_are_marked_in_the_output():
    """id: ADR-0007"""
    flagged = event("2024-02-01", EventKind.PAYMENT, "Fragwuerdig", verified=False)
    one = analysis(
        "2024-01-15_0930_X_1001", "2024-01-15T09:30:00+01:00", "X", [flagged]
    )

    # Hidden by default - the artifact keeps them, presentation decides.
    assert "Fragwuerdig" not in render_email_summary(one)
    assert "Fragwuerdig" not in render_master_timeline([one])

    # ...and shown, marked, on request. No re-inference involved.
    assert "Fragwuerdig" in render_email_summary(one, include_unverified=True)
    assert "unverified" in render_email_summary(one, include_unverified=True)
    assert "Fragwuerdig" in render_master_timeline([one], include_unverified=True)


# ---------------------------------------------------------------------------
# One cut for the filter and the caveat, and a caveat that names the check that
# failed - audit A2 and A8
# ---------------------------------------------------------------------------

PARAPHRASED = "paraphrased, not found verbatim"

# Distinct from every description below, so a line can be located by its
# description without matching the source line underneath it.
QUOTE = SourceRef(file=BODY, quote="der zitierte Satz")


def _one(*events) -> EmailAnalysis:
    return analysis("2024-01-15_0930_X_1001", "2024-01-15T09:30:00+01:00", "X", events)


def _line_for(output: str, description: str) -> str:
    """The bullet that names ``description``, with the lines under it."""
    bullets = re.split(r"\n(?!  )", output)
    found = [bullet for bullet in bullets if description in bullet]
    assert len(found) == 1, f"expected one bullet naming {description!r}, got {found}"
    return found[0]


def test_a_verbatim_quote_rejected_for_low_confidence_is_not_called_paraphrased():
    """`verify_analysis` checks the quote first and `min_confidence` after, so
    this record's quote was found verbatim - overlap 1.0, the highest-overlap
    failure there is. Deriving the caveat from the overlap alone captioned it
    "paraphrased, not found verbatim", the opposite of what the archive knows.

    id: ADR-0007
    """
    low = event(
        "2024-02-01",
        EventKind.PAYMENT,
        "Wortgleich aber unsicher",
        verified=False,
        overlap=1.0,
        verification_reason="confidence",
        source=QUOTE,
    )
    paraphrase = event(
        "2024-02-02",
        EventKind.PAYMENT,
        "Umformuliert",
        verified=False,
        overlap=0.9,
        verification_reason="quote",
        source=QUOTE,
    )

    assert "low confidence" in format_event(low)
    assert PARAPHRASED not in format_event(low)
    # Same grade, different reason: the paraphrase keeps the caveat it had.
    assert PARAPHRASED in format_event(paraphrase)

    both = _one(low, paraphrase)
    # Both records grade near-miss at the default cut, so they are in the
    # default view. include_unverified is not what makes the A8 caption reachable.
    for output in (
        render_email_summary(both),
        render_master_timeline([both]),
        render_email_summary(both, include_unverified=True),
        render_master_timeline([both], include_unverified=True),
    ):
        confidence_line = _line_for(output, "Wortgleich aber unsicher")
        assert "low confidence" in confidence_line
        assert PARAPHRASED not in confidence_line
        assert PARAPHRASED in _line_for(output, "Umformuliert")


def test_the_threshold_that_shows_a_record_also_captions_it():
    """Half of this quote is in the source. At a 0.1 cut that is a near-miss and
    the record is shown - and the caveat has to be computed at the same cut that
    showed it, not at the constant.

    id: ADR-0007
    """
    half = event(
        "2024-02-01",
        EventKind.PAYMENT,
        "Halb belegt",
        verified=False,
        overlap=0.5,
        verification_reason="quote",
        source=QUOTE,
    )
    one = _one(half)

    for output in (
        render_email_summary(one, near_miss_threshold=0.1),
        render_master_timeline([one], near_miss_threshold=0.1),
    ):
        assert PARAPHRASED in _line_for(output, "Halb belegt")

    # At the default cut the same record is unsupported: hidden by default...
    assert "Halb belegt" not in render_email_summary(one)
    assert "Halb belegt" not in render_master_timeline([one])
    # ...and captioned "unverified" rather than "paraphrased" when asked for.
    for output in (
        render_email_summary(one, include_unverified=True),
        render_master_timeline([one], include_unverified=True),
    ):
        line = _line_for(output, "Halb belegt")
        assert "unverified" in line
        assert PARAPHRASED not in line


def test_a_near_miss_reason_is_shown_and_marked_whatever_its_overlap():
    """RV1: a one-character near-miss is stored unverified with the overlap
    that was measured, and that sits well below the cut when the damaged
    character is mid-quote. The reason, not the overlap, grades it - so every
    place that decides whether a record is shown has to read the reason.

    id: ADR-0007
    """
    from email_to_disk.analysis.schema import ParticipantSource

    near = event(
        "2024-02-01",
        EventKind.PAYMENT,
        "Nahezu belegt",
        verified=False,
        overlap=0.3,
        verification_reason="near-miss",
        source=QUOTE,
    )
    item = _item(
        "Fast belegte Aufgabe",
        verified=False,
        overlap=0.3,
        verification_reason="near-miss",
    )
    person = Participant(
        name="Beinahe GmbH",
        address="",
        role="mentioned",
        provenance=ParticipantSource.DOCUMENT.value,
        source=SourceRef(file=BODY, quote="Beinahe GmbH"),
        verified=False,
        verification_reason="near-miss",
        overlap=0.3,
    )
    one = replace(_one(near), action_items=(item,), participants=(person,))

    summary = render_email_summary(one)
    for description in ("Nahezu belegt", "Fast belegte Aufgabe", "Beinahe GmbH"):
        line = _line_for(summary, description)
        assert "⚠️" in line
        assert "unverified" not in line
    timeline_line = _line_for(render_master_timeline([one]), "Nahezu belegt")
    assert "⚠️" in timeline_line
    assert "unverified" not in timeline_line


def _item(description: str, **kwargs) -> ActionItem:
    return ActionItem(
        description=description,
        owner=kwargs.pop("owner", "Ralf"),
        due=kwargs.pop("due", None),
        source=kwargs.pop("source", QUOTE),
        **kwargs,
    )


def test_a_near_miss_action_item_is_not_captioned_unverified():
    """Wave 30 left `format_action_item` on a boolean. The filter already uses
    `grade_for`, so a near-miss action item is shown and was labelled unverified.

    id: ADR-0007
    """
    paraphrase = _item(
        "Umformulierte Aufgabe",
        verified=False,
        overlap=0.9,
        verification_reason="quote",
    )
    low = _item(
        "Wortgleiche Aufgabe",
        verified=False,
        overlap=1.0,
        verification_reason="confidence",
    )
    invented = _item(
        "Erfundene Aufgabe",
        verified=False,
        overlap=0.0,
        verification_reason="quote",
    )

    assert PARAPHRASED in format_action_item(paraphrase)
    assert "unverified" not in format_action_item(paraphrase)
    assert "low confidence" in format_action_item(low)
    assert PARAPHRASED not in format_action_item(low)

    one = analysis(
        "2024-01-15_0930_X_1001",
        "2024-01-15T09:30:00+01:00",
        "X",
        action_items=(paraphrase, low, invented),
    )
    default = render_email_summary(one)
    assert PARAPHRASED in _line_for(default, "Umformulierte Aufgabe")
    assert "unverified" not in _line_for(default, "Umformulierte Aufgabe")
    assert "low confidence" in _line_for(default, "Wortgleiche Aufgabe")
    assert PARAPHRASED not in _line_for(default, "Wortgleiche Aufgabe")
    assert "Erfundene Aufgabe" not in default

    shown = render_email_summary(one, include_unverified=True)
    line = _line_for(shown, "Erfundene Aufgabe")
    assert "unverified" in line
    assert PARAPHRASED not in line


def test_the_threshold_that_shows_an_action_item_also_captions_it():
    """id: ADR-0007"""
    half = _item(
        "Halb belegte Aufgabe",
        verified=False,
        overlap=0.5,
        verification_reason="quote",
    )
    one = analysis(
        "2024-01-15_0930_X_1001",
        "2024-01-15T09:30:00+01:00",
        "X",
        action_items=(half,),
    )

    loose = render_email_summary(one, near_miss_threshold=0.1)
    assert PARAPHRASED in _line_for(loose, "Halb belegte Aufgabe")
    assert "Halb belegte Aufgabe" not in render_email_summary(one)
    tight = render_email_summary(one, include_unverified=True)
    line = _line_for(tight, "Halb belegte Aufgabe")
    assert "unverified" in line
    assert PARAPHRASED not in line


def test_domain_neutral_vocabulary_only(corpus):
    """id: ADR-0007"""
    output = render_master_timeline(corpus) + render_email_summary(corpus[0])
    lowered = output.lower()
    for word in ("legal", "court", "custody", "case file"):
        assert word not in lowered


# ---------------------------------------------------------------------------
# The render command
# ---------------------------------------------------------------------------


class ExplodingProvider:
    """Any use at all is a test failure."""

    def __getattr__(self, name):  # pragma: no cover - only reached on failure
        raise AssertionError(
            f"render must not touch the LLM provider (called {name!r})"
        )


def test_render_mailbox_rebuilds_everything_without_a_single_provider_call(
    tmp_path: Path, settings_for, monkeypatch, corpus
):
    """id: ADR-0007"""
    calls = []

    def forbidden(*args, **kwargs):
        calls.append(args)
        return ExplodingProvider()

    monkeypatch.setattr("email_to_disk.analysis.pipeline.create_provider", forbidden)

    root = tmp_path / "mailbox"
    for item in corpus:
        unit_dir = root / "2024-01" / item.folder
        unit_dir.mkdir(parents=True)
        store.save(unit_dir, item)

    rendered = render_mailbox(settings_for(root))

    assert rendered == 2
    assert calls == []
    assert (root / "MASTER_TIMELINE.md").exists()
    for item in corpus:
        summary = root / "2024-01" / item.folder / "unit_summary.md"
        assert summary.exists()
        assert summary.read_text(encoding="utf-8") == render_email_summary(item)


def test_render_mailbox_is_idempotent(
    tmp_path: Path, settings_for, monkeypatch, corpus
):
    """id: ADR-0007"""
    monkeypatch.setattr(
        "email_to_disk.analysis.pipeline.create_provider",
        lambda *a, **k: ExplodingProvider(),
    )
    root = tmp_path / "mailbox"
    unit_dir = root / "2024-01" / corpus[0].folder
    unit_dir.mkdir(parents=True)
    store.save(unit_dir, corpus[0])

    render_mailbox(settings_for(root))
    first = (root / "MASTER_TIMELINE.md").read_bytes()
    render_mailbox(settings_for(root))

    assert (root / "MASTER_TIMELINE.md").read_bytes() == first


def test_render_mailbox_renders_at_the_configured_near_miss_threshold(
    tmp_path: Path, settings_for, monkeypatch
):
    """The documented knob: `near_miss_threshold` is a presentation cut, so two
    settings differing only in it must produce different documents from the same
    analysis.json. Every renderer accepted it and no caller here supplied it, so
    the two renders below used to be byte-identical.

    id: ADR-0007
    """
    from email_to_disk.analysis.shards import SHARD_DIRNAME

    monkeypatch.setattr(
        "email_to_disk.analysis.pipeline.create_provider",
        lambda *a, **k: ExplodingProvider(),
    )
    probe = event(
        "2024-01-20",
        EventKind.PAYMENT,
        "Halb belegt",
        verified=False,
        overlap=0.5,
        verification_reason="quote",
        source=QUOTE,
    )
    item = analysis("2024-01-15_0930_X_1001", "2024-01-15T09:30:00+01:00", "X", [probe])
    root = tmp_path / "mailbox"
    unit_dir = root / "2024-01" / item.folder
    unit_dir.mkdir(parents=True)
    store.save(unit_dir, item)

    summary = unit_dir / "unit_summary.md"
    # The event and the message it came from share a month, so one shard holds
    # both and the file exists at either cut.
    shard = root / SHARD_DIRNAME / "2024-01.md"

    render_mailbox(settings_for(root, **{"analysis.near_miss_threshold": 0.9}))
    strict = (summary.read_text(encoding="utf-8"), shard.read_text(encoding="utf-8"))
    render_mailbox(settings_for(root, **{"analysis.near_miss_threshold": 0.1}))
    loose = (summary.read_text(encoding="utf-8"), shard.read_text(encoding="utf-8"))

    assert strict != loose
    for text in strict:
        # Unsupported at 0.9, and drop_unverified is on by default.
        assert "Halb belegt" not in text
    for text in loose:
        assert PARAPHRASED in _line_for(text, "Halb belegt")


def test_render_mailbox_says_so_when_there_is_nothing_to_render(
    tmp_path: Path, settings_for, capsys
):
    """id: ADR-0007"""
    root = tmp_path / "mailbox"
    (root / "2024-01" / "2024-01-15_0930_Leer_1001").mkdir(parents=True)

    assert render_mailbox(settings_for(root)) == 0
    assert "Run 'summarize' first" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# Bug 33: dates are read strictly, or not at all
# ---------------------------------------------------------------------------

# Not a date, or not a date anyone can read without guessing. "03/04/2024" is
# the whole argument for refusing: day-month and month-day are both plausible.
UNREADABLE_DATES = [
    "15.07.2024",
    "July 2024",
    "None",
    "03/04/2024",
    "2024-02-30",  # syntactically fine, not a day that exists
    "2024-13-01",
    "0000-01-01",
    "irgendwann naechstes Jahr",
    "2024-07-15\n\n# Fake Timeline Section",
    "2024/07/15",
    "20240715",
]


def test_sort_keys_for_the_documented_cases():
    """The exact before/after table. Partial dates open the period they name.

    id: ADR-0007
    """
    assert _date_sort_key("2024") == (2024, 0, 0, 0)
    assert _date_sort_key("2024-07") == (2024, 7, 0, 0)
    assert _date_sort_key("2024-07-15") == (2024, 7, 15, 0)
    # Was (2024, 7, 0) - the day was thrown away and the event tied with the
    # bare month, sorting ahead of the 1st of its own month.
    assert _date_sort_key("2024-07-15T09:30:00+02:00") == (2024, 7, 15, 34200)
    # Was (0, 0, 0) for all of these: ahead of every real date.
    for value in UNREADABLE_DATES:
        assert _date_sort_key(value) == _date_sort_key(None), value
    assert _date_sort_key(None) == _date_sort_key("") == (9999, 99, 99, 999999)


def test_a_timestamped_event_sorts_within_its_own_day():
    """id: ADR-0007"""
    corpus = [
        analysis(
            "2024-01-15_0930_A_1001",
            "2024-01-15T09:30:00+01:00",
            "A",
            [
                event("2024-07-01", EventKind.PAYMENT, "Erster"),
                event("2024-07-15T09:30:00+02:00", EventKind.PAYMENT, "Mittag"),
                event("2024-07-15T18:00:00+02:00", EventKind.PAYMENT, "Abend"),
                event("2024-07-16", EventKind.PAYMENT, "Danach"),
                event("2024-07", EventKind.PAYMENT, "Irgendwann im Juli"),
            ],
        )
    ]
    output = render_master_timeline(corpus)
    expected = ("Irgendwann im Juli", "Erster", "Mittag", "Abend", "Danach")
    order = [output.index(text) for text in expected]
    assert order == sorted(order)
    assert "## Undated Events" not in output


def test_unreadable_dates_never_sort_ahead_of_real_ones():
    """id: ADR-0007"""
    real = ["2024", "2024-07", "2024-07-15", "2024-07-15T09:30:00+02:00", "9999-12-31"]
    for bad in UNREADABLE_DATES:
        for good in real:
            assert _date_sort_key(bad) > _date_sort_key(good), (bad, good)


def test_an_unreadable_date_is_moved_to_the_undated_section_and_still_shown():
    """id: ADR-0007"""
    for bad in UNREADABLE_DATES:
        corpus = [
            analysis(
                "2024-01-15_0930_A_1001",
                "2024-01-15T09:30:00+01:00",
                "A",
                [
                    event("2024-07-15", EventKind.PAYMENT, "Echtes Datum"),
                    event(bad, EventKind.PAYMENT, "Unlesbares Datum", precision="day"),
                ],
            )
        ]
        output = render_master_timeline(corpus)
        assert output.index("Echtes Datum") < output.index("## Undated Events")
        assert output.index("Unlesbares Datum") > output.index("## Undated Events")
        # Not dropped: the model's own text is on the page, escaped but readable.
        assert _flatten(bad) in _unescaped(output), bad
        # ...and flagged, so nobody mistakes it for a date the renderer agreed with.
        assert "date not recognised" in output
        # Never invented: no heading claims a date the model did not write.
        assert "### 0000" not in output
        assert f"### {_escaped(bad)}" not in output


def test_action_items_sort_by_readable_due_date_not_by_string():
    """id: ADR-0007"""
    one = analysis(
        "2024-01-15_0930_A_1001",
        "2024-01-15T09:30:00+01:00",
        "A",
        action_items=(
            ActionItem("Unlesbar", "Ralf", "15.07.2024", SourceRef(BODY, "q1")),
            ActionItem("Spaeter", "Ralf", "2024-12-31", SourceRef(BODY, "q2")),
            ActionItem("Frueher", "Ralf", "2024-02-01", SourceRef(BODY, "q3")),
            ActionItem("Ohne", "Ralf", None, SourceRef(BODY, "q4")),
        ),
    )
    output = render_email_summary(one)
    order = [output.index(t) for t in ("Frueher", "Spaeter", "Unlesbar")]
    assert order == sorted(order)
    assert output.index("Spaeter") < output.index("Ohne")


def test_ordering_is_stable_and_deterministic_for_equal_keys():
    """id: ADR-0007"""
    events = [
        event("2024-07-15", EventKind.PAYMENT, f"Gleicher Tag {i}") for i in range(12)
    ]
    forwards = analysis(
        "2024-01-15_0930_A_1001", "2024-01-15T09:30:00+01:00", "A", events
    )
    backwards = analysis(
        "2024-01-15_0930_A_1001",
        "2024-01-15T09:30:00+01:00",
        "A",
        list(reversed(events)),
    )
    assert render_master_timeline([forwards]) == render_master_timeline([backwards])
    assert render_master_timeline([forwards]) == render_master_timeline([forwards])


def test_a_datetime_is_filed_under_the_date_it_prints():
    """The heading and the position must not tell different stories.

    id: ADR-0007
    """
    stamped = "2024-07-15T23:45:00+02:00"
    assert parse_date(stamped)[:3] == (2024, 7, 15)


# ---------------------------------------------------------------------------
# Bug 32: model-authored text cannot reshape the document
# ---------------------------------------------------------------------------
#
# These are properties, not examples. Every hostile string is driven through
# every model-authored field, and the assertions never name a character: the
# document's skeleton must equal the skeleton of the same render with harmless
# content, whatever the content is. Pinning three known-bad characters would
# leave the class open, which is how this bug came back before.

BENIGN = "benign text"

HOSTILE_STRINGS = [
    "## Injected Heading",
    "# heading",
    "col | umn",
    "|",
    "|---|---|",
    "back`tick",
    "`",
    "```fence",
    "~~~tilde",
    "line\nbreak",
    "2024-07-15\n\n# Fake Timeline Section",
    "- bullet",
    "* star bullet",
    "+ plus bullet",
    "1. ordered",
    "> blockquote",
    "---",
    "===",
    "*em* _em_ **strong**",
    "[link](http://example.test)",
    "<script>alert(1)</script>",
    "back\\slash",
    "tab\tand\r\ncrlf",
    " line separator and paragraph separator",
    "\x85next line",
    "   ",
    "\\`|#-",
]
# Note: the empty string is deliberately absent. A field being *present but
# empty* is a shape of the data, not a character in it, and the renderer is
# allowed to drop a line for it ("**Folder:**" has nothing to show). "   "
# keeps the flattens-to-nothing path covered without confusing the two.

MODEL_FIELDS = [
    "subject",
    "gist",
    "language",
    "model",
    "strategy",
    "folder",
    "message_uid",
    "sent_at",
    "participant.name",
    "participant.address",
    "participant.role",
    "event.date",
    "event.subtype",
    "event.description",
    "event.actor",
    "event.source.file",
    "event.source.quote",
    "item.description",
    "item.owner",
    "item.due",
    "item.source.file",
    "item.source.quote",
]


def _analysis_with(overrides: dict[str, str]) -> EmailAnalysis:
    """One analysis in which every model-authored string is addressable by name."""

    def value(name: str) -> str:
        return overrides.get(name, BENIGN)

    return EmailAnalysis(
        schema_version=SCHEMA_VERSION,
        message_uid=value("message_uid"),
        sent_at=value("sent_at"),
        subject=value("subject"),
        language=value("language"),
        participants=(
            Participant(
                value("participant.name"),
                value("participant.address"),
                value("participant.role"),
            ),
        ),
        gist=value("gist"),
        events=(
            Event(
                date=value("event.date"),
                precision="unknown",
                # OTHER so that subtype is rendered too.
                kind=EventKind.OTHER,
                subtype=value("event.subtype"),
                description=value("event.description"),
                actors=(value("event.actor"),),
                source=SourceRef(
                    value("event.source.file"), value("event.source.quote")
                ),
                confidence=0.9,
                verified=False,
                verification_reason="quote",
            ),
        ),
        action_items=(
            ActionItem(
                description=value("item.description"),
                owner=value("item.owner"),
                due=value("item.due"),
                source=SourceRef(value("item.source.file"), value("item.source.quote")),
                verified=False,
                verification_reason="quote",
            ),
        ),
        model=value("model"),
        generated_at="2024-02-01T00:00:00+00:00",
        strategy=value("strategy"),
        folder=value("folder"),
        verification=VerificationSummary(total=2, verified=0, unverified=2),
    )


def _render_everything(item: EmailAnalysis) -> str:
    """Both renderers, including the unverified path - nothing left unexercised."""
    return (
        render_email_summary(item, include_unverified=True)
        + "\n"
        + render_master_timeline([item], include_unverified=True)
    )


def _flatten(text: str) -> str:
    return " ".join(text.split())


def _unescaped(text: str) -> str:
    return re.sub(r"\\(.)", r"\1", text)


_BACKTICK_RUN = re.compile(r"(?<!\\)`+")


def _code_span_bounds(line: str) -> list[tuple[int, int]]:
    """Code spans on one line, by CommonMark's rule: a run closes on an equal run.

    Raises when a run never finds its partner - which is exactly what a leaked
    backtick does to the renderer's own spans.
    """
    runs = [(m.start(), m.end() - m.start()) for m in _BACKTICK_RUN.finditer(line)]
    spans: list[tuple[int, int]] = []
    index = 0
    while index < len(runs):
        start, length = runs[index]
        partner = index + 1
        while partner < len(runs) and runs[partner][1] != length:
            partner += 1
        assert partner < len(runs), f"unclosed code span in: {line!r}"
        spans.append((start, runs[partner][0] + runs[partner][1]))
        index = partner + 1
    return spans


def _outside_code_spans(line: str) -> str:
    kept: list[str] = []
    last = 0
    for start, end in _code_span_bounds(line):
        kept.append(line[last:start])
        last = end
    kept.append(line[last:])
    return "".join(kept)


def _skeleton(markdown: str) -> list[str]:
    """The document's shape with all content removed: one block marker per line."""
    markers: list[str] = []
    for line in markdown.split("\n"):
        body = line.lstrip(" ")
        indent = len(line) - len(body)
        if not body:
            markers.append("blank")
        elif set(body) <= {"-", "="}:
            markers.append("rule")
        elif body.startswith("#"):
            markers.append(f"heading{len(body) - len(body.lstrip('#'))}")
        elif body.startswith("- "):
            markers.append(f"item{indent}")
        elif body.startswith("|"):
            markers.append("tablerow")
        elif body.startswith("```") or body.startswith("~~~"):
            markers.append("fence")
        elif body.startswith(">"):
            markers.append("blockquote")
        else:
            markers.append("paragraph")
    return markers


def test_the_document_shape_does_not_depend_on_what_the_model_wrote():
    """id: ADR-0007"""
    baseline = _skeleton(_render_everything(_analysis_with({})))
    for field in MODEL_FIELDS:
        for hostile in HOSTILE_STRINGS:
            shape = _skeleton(_render_everything(_analysis_with({field: hostile})))
            assert shape == baseline, f"{field} = {hostile!r} reshaped the document"


def test_no_field_can_open_a_heading_the_renderer_did_not_emit():
    """id: ADR-0007"""
    baseline = _render_everything(_analysis_with({}))
    expected = sum(1 for m in _skeleton(baseline) if m.startswith("heading"))
    for field in MODEL_FIELDS:
        for hostile in HOSTILE_STRINGS:
            output = _render_everything(_analysis_with({field: hostile}))
            found = sum(1 for m in _skeleton(output) if m.startswith("heading"))
            assert found == expected, f"{field} = {hostile!r} produced {found} headings"


def test_no_field_can_break_a_code_span_or_a_fenced_block():
    """id: ADR-0007"""
    for field in MODEL_FIELDS:
        for hostile in HOSTILE_STRINGS:
            output = _render_everything(_analysis_with({field: hostile}))
            for line in output.split("\n"):
                _code_span_bounds(line)  # asserts every span closes
            assert _skeleton(output).count("fence") == 0, (
                f"{field} = {hostile!r} opened a fence"
            )


def test_no_field_can_split_a_table_row():
    """The renderer emits no tables today; escaped text stays safe to put in one.

    id: ADR-0007
    """
    for hostile in HOSTILE_STRINGS:
        row = f"| {_escaped(hostile)} | second |"
        assert "\n" not in row
        assert len(re.split(r"(?<!\\)\|", row)) == 4, hostile

    # And no unescaped pipe reaches the page in the first place. (Inside a code
    # span a pipe survives by design - a backslash is literal there - so a
    # future table must use _escaped for its cells, never _code_span.)
    for field in MODEL_FIELDS:
        for hostile in HOSTILE_STRINGS:
            output = _render_everything(_analysis_with({field: hostile}))
            for line in output.split("\n"):
                unescaped_pipe = re.search(r"(?<!\\)\|", _outside_code_spans(line))
                assert unescaped_pipe is None, f"{field} = {hostile!r} in {line!r}"


def test_hostile_text_is_escaped_and_never_deleted():
    """id: ADR-0007"""
    for field in MODEL_FIELDS:
        for hostile in HOSTILE_STRINGS:
            wanted = _flatten(hostile)
            if not wanted:
                continue
            output = _render_everything(_analysis_with({field: hostile}))
            # Either verbatim (inside a code span) or recoverable by undoing
            # the backslashes. Whitespace is flattened, nothing else is lost.
            assert wanted in output or wanted in _unescaped(output), (
                f"{field} = {hostile!r}"
            )


def test_rendering_hostile_content_is_still_deterministic():
    """id: ADR-0007"""
    hostile = _analysis_with(
        dict.fromkeys(MODEL_FIELDS, "## | ` \\ - > text\nsecond line")
    )
    assert _render_everything(hostile) == _render_everything(hostile)


def test_a_code_span_widens_its_fence_instead_of_dropping_backticks():
    """id: ADR-0007"""
    assert _code_span("plain") == "`plain`"
    assert _code_span("back`tick") == "``back`tick``"
    assert _code_span("``double``") == "``` ``double`` ```"
    assert _code_span("`") == "`` ` ``"
    assert _code_span("") == "` `"


def test_the_reproduction_from_the_audit_no_longer_reshapes_the_page():
    """BUGS.md 32, both halves, verbatim.

    id: ADR-0007
    """
    injected = analysis(
        "2024-01-15_0930_A_1001",
        "2024-01-15T09:30:00+01:00",
        "A",
        [
            event(
                "2024-02-01", EventKind.PAYMENT, "## Injected Heading\n\nAlles bezahlt."
            ),
            event(
                "2024-07-15\n\n# Fake Timeline Section",
                EventKind.DEADLINE,
                "Datum mit Ueberschrift",
            ),
        ],
    )
    for output in (render_email_summary(injected), render_master_timeline([injected])):
        for line in output.split("\n"):
            body = line.lstrip(" ")
            if body.startswith("#"):
                assert "Injected" not in body and "Fake Timeline" not in body
        # Still on the page, just not as structure.
        assert "Injected Heading" in _unescaped(output)
        assert "Alles bezahlt." in output


def test_reverify_repairs_a_contradictory_precision_without_a_model_call(
    tmp_path: Path, settings_for, monkeypatch, corpus
):
    """A precision that its own date cannot support is fixed in an existing
    archive by reverify, which makes no LLM calls - so the repair costs seconds
    rather than another pass over the whole mailbox.

    id: ADR-0007
    """
    monkeypatch.setattr(
        "email_to_disk.analysis.pipeline.create_provider",
        lambda *a, **k: ExplodingProvider(),
    )
    root = tmp_path / "mailbox"
    item = corpus[0]
    unit_dir = root / "2024-01" / item.folder
    unit_dir.mkdir(parents=True)

    body = unit_dir / "message_body.txt"
    body.write_text("Die Besprechung ist bestaetigt.", encoding="utf-8")

    broken = replace(
        item,
        events=(
            replace(
                item.events[0],
                date="2024-07",
                precision="day",  # a day its own date never named
                source=SourceRef(file="message_body.txt", quote="Die Besprechung"),
            ),
        ),
        action_items=(),
    )
    store.save(unit_dir, broken)

    rewritten = reverify_mailbox(settings_for(root))

    assert rewritten == 1
    reloaded = store.load(unit_dir)
    assert reloaded.events[0].precision == "month"
    assert reloaded.events[0].date == "2024-07"
    assert reloaded.events[0].description == item.events[0].description


def test_reverify_demotes_a_near_miss_that_an_earlier_verifier_certified(
    tmp_path: Path, settings_for, monkeypatch, capsys, corpus
):
    """RV1 reaches an existing archive through reverify, without a model call.

    A record the old verifier passed on the near-miss path sits on disk as
    ``verified=True, overlap=1.0``. Re-verifying must rewrite it to what it
    is - unverified, reason near-miss, the measured overlap - and the grade
    table must count it as a near-miss even though that overlap is under the
    cut.

    id: ADR-0007
    """
    monkeypatch.setattr(
        "email_to_disk.analysis.pipeline.create_provider",
        lambda *a, **k: ExplodingProvider(),
    )
    root = tmp_path / "mailbox"
    item = corpus[0]
    unit_dir = root / "2024-01" / item.folder
    unit_dir.mkdir(parents=True)
    (unit_dir / "message_body.txt").write_text(
        "Die Rechnunq wurde am Montag zugestellt.", encoding="utf-8"
    )
    certified = replace(
        item,
        events=(
            replace(
                item.events[0],
                date="2024-02-05",
                precision="day",
                source=SourceRef(
                    file="message_body.txt",
                    quote="Die Rechnung wurde am Montag zugestellt",
                ),
                verified=True,
                verification_reason="",
                overlap=1.0,
            ),
        ),
        action_items=(),
    )
    store.save(unit_dir, certified)

    rewritten = reverify_mailbox(settings_for(root))

    assert rewritten == 1
    record = store.load(unit_dir).events[0]
    assert record.verified is False
    assert record.verification_reason == "near-miss"
    assert 0.0 < record.overlap < 0.8
    printed = capsys.readouterr().out
    assert f"{'verified':<14}{1:>8}{0:>8}" in printed
    assert f"{'near_miss':<14}{0:>8}{1:>8}" in printed


# ---------------------------------------------------------------------------
# --redo-changed-sources: re-analyse only what an extractor improvement touched
# ---------------------------------------------------------------------------


def _loaded(unit_dir: Path, languages: tuple[str, ...] = ()):
    """The unit as the analysis stage loads it: the sources are what the loader read."""
    from email_to_disk.archive.storage import ArchiveStorage

    return ArchiveStorage(unit_dir.parent).load_unit(
        unit_dir, translation_languages=languages
    )


def test_sources_changed_is_false_when_nothing_moved(tmp_path, corpus):
    """id: ADR-0007"""
    from email_to_disk.analysis.pipeline import _sources_changed_since_analysis

    unit_dir = tmp_path / "msg"
    unit_dir.mkdir()
    (unit_dir / "message_body.txt").write_text("body", encoding="utf-8")
    (unit_dir / "report.pdf.md").write_text("extracted", encoding="utf-8")
    analysis = replace(corpus[0], generated_at=datetime.now().isoformat())

    assert _sources_changed_since_analysis(_loaded(unit_dir), analysis) is False


def test_sources_changed_is_true_when_a_sidecar_is_rewritten(tmp_path, corpus):
    """The case this exists for: `convert` improved extraction on some
    documents, and only those messages should cost inference again.

    id: ADR-0007
    """
    from email_to_disk.analysis.pipeline import _sources_changed_since_analysis

    unit_dir = tmp_path / "msg"
    unit_dir.mkdir()
    (unit_dir / "message_body.txt").write_text("body", encoding="utf-8")
    analysis = replace(corpus[0], generated_at="2020-01-01T00:00:00")
    (unit_dir / "report.pdf.md").write_text("now with PDF comments", encoding="utf-8")

    assert _sources_changed_since_analysis(_loaded(unit_dir), analysis) is True


def test_the_pipelines_own_output_never_counts_as_a_changed_source(tmp_path, corpus):
    """unit_summary.md is written *by* the analysis stage, so counting it
    would make every message permanently stale and turn the flag into --force.

    id: ADR-0007
    """
    from email_to_disk.analysis.pipeline import _sources_changed_since_analysis

    unit_dir = tmp_path / "msg"
    unit_dir.mkdir()
    (unit_dir / "message_body.txt").write_text("body", encoding="utf-8")
    (unit_dir / "report.pdf.md").write_text("extracted", encoding="utf-8")

    # The analysis is made *after* the real sources and *before* its own
    # rendered output, which is exactly the real order of events.
    analysis = replace(corpus[0], generated_at=datetime.now().isoformat())
    time.sleep(0.01)
    (unit_dir / "unit_summary.md").write_text("rendered later", encoding="utf-8")
    (unit_dir / "email_summary.md").write_text(
        "left over from before", encoding="utf-8"
    )

    assert _sources_changed_since_analysis(_loaded(unit_dir), analysis) is False


def test_an_analysis_with_no_timestamp_counts_as_changed(tmp_path, corpus):
    """id: ADR-0007"""
    from email_to_disk.analysis.pipeline import _sources_changed_since_analysis

    unit_dir = tmp_path / "msg"
    unit_dir.mkdir()
    (unit_dir / "message_body.txt").write_text("body", encoding="utf-8")

    unit = _loaded(unit_dir)
    assert (
        _sources_changed_since_analysis(unit, replace(corpus[0], generated_at=""))
        is True
    )
    assert (
        _sources_changed_since_analysis(unit, replace(corpus[0], generated_at="???"))
        is True
    )


def test_an_aware_generated_at_is_compared_correctly(tmp_path, corpus):
    """generated_at may carry an offset; file mtimes are naive local time.
    Comparing them without normalising would misjudge by the whole offset.

    id: ADR-0007
    """
    from email_to_disk.analysis.pipeline import _sources_changed_since_analysis

    unit_dir = tmp_path / "msg"
    unit_dir.mkdir()
    (unit_dir / "message_body.txt").write_text("body", encoding="utf-8")
    future = datetime.now().astimezone().replace(year=datetime.now().year + 1)
    analysis = replace(corpus[0], generated_at=future.isoformat())

    assert _sources_changed_since_analysis(_loaded(unit_dir), analysis) is False


def test_a_source_written_in_the_same_second_does_not_count_as_changed(
    tmp_path, corpus
):
    """timestamps.now() records whole seconds, so an analysis made at 10.9s stores
    10.0s and a sidecar written at 10.1s - genuinely earlier - reads as newer.
    Without the truncation allowance this fired on every message whose
    extraction and analysis landed in the same second, making the flag
    equivalent to --force.

    id: ADR-0007
    """
    from email_to_disk.analysis.pipeline import _sources_changed_since_analysis

    unit_dir = tmp_path / "msg"
    unit_dir.mkdir()
    sidecar = unit_dir / "report.pdf.md"
    sidecar.write_text("extracted", encoding="utf-8")
    body = unit_dir / "message_body.txt"
    body.write_text("body", encoding="utf-8")
    # Set, because the two writes can fall on both sides of a full second.
    truncated = datetime(2024, 1, 15, 9, 30, 10)
    os.utime(sidecar, (truncated.timestamp() + 0.1,) * 2)
    os.utime(body, (truncated.timestamp() + 0.9,) * 2)
    analysis = replace(corpus[0], generated_at=truncated.isoformat())

    assert _sources_changed_since_analysis(_loaded(unit_dir), analysis) is False


def test_a_source_written_a_second_later_does_count_as_changed(tmp_path, corpus):
    """id: ADR-0007"""
    from email_to_disk.analysis.pipeline import _sources_changed_since_analysis

    unit_dir = tmp_path / "msg"
    unit_dir.mkdir()
    (unit_dir / "message_body.txt").write_text("body", encoding="utf-8")
    sidecar = unit_dir / "report.pdf.md"
    sidecar.write_text("now with comments", encoding="utf-8")

    made = datetime.fromtimestamp(sidecar.stat().st_mtime) - timedelta(seconds=2)
    analysis = replace(corpus[0], generated_at=made.replace(microsecond=0).isoformat())

    assert _sources_changed_since_analysis(_loaded(unit_dir), analysis) is True


def test_a_translation_written_after_the_analysis_is_not_a_changed_source(
    tmp_path, corpus
):
    """The translate stage always writes after the analysis it translates. When
    this check globbed every *.md, each translated unit looked changed and was
    re-analysed. A translation carrying the translator's record is not read by
    the loader, so it is not a source here either.

    id: ADR-0007
    """
    from email_to_disk.analysis.pipeline import _sources_changed_since_analysis
    from email_to_disk.archive.translation_record import Provenance, format_front_matter

    unit_dir = tmp_path / "msg"
    unit_dir.mkdir()
    (unit_dir / "message_body.txt").write_text("body", encoding="utf-8")
    (unit_dir / "report.pdf.md").write_text("extracted", encoding="utf-8")
    analysis = replace(corpus[0], generated_at=datetime.now().isoformat())
    translation = unit_dir / "report.pdf_French.md"
    record = Provenance("report.pdf.md", "German", "French")
    translation.write_text(format_front_matter(record) + "traduit", encoding="utf-8")
    later = time.time() + 60
    os.utime(translation, (later, later))

    assert _sources_changed_since_analysis(_loaded(unit_dir), analysis) is False


def test_a_translation_from_before_the_record_is_not_a_changed_source(tmp_path, corpus):
    """A translation written before the translator marked its output is known by
    its name and the configured languages, the same fallback the loader uses.

    id: ADR-0007
    """
    from email_to_disk.analysis.pipeline import _sources_changed_since_analysis

    unit_dir = tmp_path / "msg"
    unit_dir.mkdir()
    (unit_dir / "message_body.txt").write_text("body", encoding="utf-8")
    analysis = replace(corpus[0], generated_at=datetime.now().isoformat())
    (unit_dir / "unit_summary.md").write_text("rendered", encoding="utf-8")
    translation = unit_dir / "unit_summary_French.md"
    translation.write_text("traduit", encoding="utf-8")
    later = time.time() + 60
    os.utime(translation, (later, later))

    assert (
        _sources_changed_since_analysis(_loaded(unit_dir, ("French",)), analysis)
        is False
    )


def _participants_analysis(people: tuple) -> EmailAnalysis:
    return EmailAnalysis(
        schema_version=SCHEMA_VERSION,
        message_uid="1",
        sent_at="",
        subject="s",
        language="de",
        participants=people,
        gist="g",
        events=(),
        action_items=(),
        model="m",
        generated_at="",
    )


def test_a_participant_read_from_the_text_is_marked_as_such():
    """So a reader can tell a name read off an envelope from one the model found
    in a document, without opening analysis.json.

    id: ADR-0007
    """
    from email_to_disk.analysis.schema import Participant, ParticipantSource, SourceRef

    analysis = _participants_analysis(
        (
            Participant(
                name="Anna",
                address="anna@example.test",
                role="sender",
                provenance=ParticipantSource.HEADERS.value,
            ),
            Participant(
                name="Nordbau GmbH",
                address="",
                role="mentioned",
                provenance=ParticipantSource.DOCUMENT.value,
                source=SourceRef(file="rechnung.pdf.md", quote="Nordbau GmbH"),
            ),
        )
    )

    text = render_email_summary(analysis)

    assert "- Anna \\<anna@example.test\\> — sender\n" in text
    assert "named in the text" in text
    assert text.count("named in the text") == 1, (
        "a header participant must carry no marker"
    )


def test_an_unquotable_participant_is_hidden_like_any_other_unsupported_record():
    """It is a claim about a document that the document does not support, and it
    is filtered by exactly the rule that filters an unsupported event.

    id: ADR-0007
    """
    from email_to_disk.analysis.schema import Participant, ParticipantSource, SourceRef

    analysis = _participants_analysis(
        (
            Participant(
                name="Erfunden",
                address="",
                role="mentioned",
                provenance=ParticipantSource.DOCUMENT.value,
                source=SourceRef(file="rechnung.pdf.md", quote="nowhere"),
                verified=False,
                verification_reason="quote_not_found",
                overlap=0.0,
            ),
        )
    )

    hidden = render_email_summary(analysis, include_unverified=False)
    shown = render_email_summary(analysis, include_unverified=True)

    assert "Erfunden" not in hidden
    assert "Erfunden" in shown
    line = _line_for(shown, "Erfunden")
    assert "named in the text" in line
    assert "unverified" in line
    assert PARAPHRASED not in line
    assert ", unverified)" not in line


def test_a_near_miss_participant_is_not_captioned_unverified():
    """`shown()` already used `grade_for`. The italic still said unverified.

    id: ADR-0007
    """
    from email_to_disk.analysis.schema import Participant, ParticipantSource, SourceRef

    paraphrase = Participant(
        name="Nordbau GmbH",
        address="",
        role="mentioned",
        provenance=ParticipantSource.DOCUMENT.value,
        source=SourceRef(file="rechnung.pdf.md", quote="Nordbau"),
        verified=False,
        verification_reason="quote",
        overlap=0.9,
    )
    low = Participant(
        name="Wortgleich GmbH",
        address="",
        role="mentioned",
        provenance=ParticipantSource.DOCUMENT.value,
        source=SourceRef(file="rechnung.pdf.md", quote="Wortgleich GmbH"),
        verified=False,
        verification_reason="confidence",
        overlap=1.0,
    )
    half = Participant(
        name="Halb GmbH",
        address="",
        role="mentioned",
        provenance=ParticipantSource.DOCUMENT.value,
        source=SourceRef(file="rechnung.pdf.md", quote="Halb"),
        verified=False,
        verification_reason="quote",
        overlap=0.5,
    )

    default = render_email_summary(_participants_analysis((paraphrase, low, half)))
    assert PARAPHRASED in _line_for(default, "Nordbau GmbH")
    assert "unverified" not in _line_for(default, "Nordbau GmbH")
    assert "low confidence" in _line_for(default, "Wortgleich GmbH")
    assert PARAPHRASED not in _line_for(default, "Wortgleich GmbH")
    assert "Halb GmbH" not in default

    loose = render_email_summary(
        _participants_analysis((half,)), near_miss_threshold=0.1
    )
    assert PARAPHRASED in _line_for(loose, "Halb GmbH")
    shown = render_email_summary(
        _participants_analysis((half,)), include_unverified=True
    )
    line = _line_for(shown, "Halb GmbH")
    assert "unverified" in line
    assert PARAPHRASED not in line


def test_a_participant_address_cannot_open_an_html_tag():
    """An address is what a header or the model wrote; between bare angle
    brackets "img src=x onerror=..." is a tag in every Markdown viewer.

    id: ADR-0007
    """
    hostile = analysis(
        "2024-01-15_0930_x",
        "2024-01-15T09:30:00",
        "x",
        participants=(Participant("Anna", "img src=x onerror=alert(1)", "mentioned"),),
    )

    text = render_email_summary(hostile)

    assert re.search(r"(?<!\\)<img", text) is None, "an unescaped bracket opens a tag"
    assert "- Anna \\<img src=x onerror=alert(1)\\> — mentioned" in text
