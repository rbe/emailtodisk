"""``report`` reads stored analysis.json files and prints aggregate figures only.

No LLM calls, writes nothing, and - the load-bearing property - never lets a
free-text field from the mailbox (subject, gist, quote, description,
participant, filename) reach the output. ``subtype`` is the one deliberate
exception.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from email_to_disk.analysis import store
from email_to_disk.analysis.report import (
    build_report,
    drop_rate_histogram,
    render_json,
    render_text,
    run_report,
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


def event(date=None, kind=EventKind.STATEMENT, **kwargs) -> Event:
    return Event(
        date=date,
        precision=kwargs.pop("precision", "unknown"),
        kind=kind,
        subtype=kwargs.pop("subtype", ""),
        description=kwargs.pop("description", "an event happened"),
        actors=kwargs.pop("actors", ()),
        source=kwargs.pop("source", SourceRef(file=BODY, quote="quote")),
        confidence=kwargs.pop("confidence", 0.9),
        **kwargs,
    )


def analysis(events=(), action_items=(), **kwargs) -> EmailAnalysis:
    return EmailAnalysis(
        schema_version=kwargs.pop("schema_version", SCHEMA_VERSION),
        message_uid=kwargs.pop("message_uid", "1001"),
        sent_at=kwargs.pop("sent_at", "2024-01-15T09:30:00+01:00"),
        subject=kwargs.pop("subject", "subject"),
        language=kwargs.pop("language", "German"),
        participants=kwargs.pop(
            "participants", (Participant("Anna", "anna@example.test", "sender"),)
        ),
        gist=kwargs.pop("gist", "gist"),
        events=tuple(events),
        action_items=tuple(action_items),
        model=kwargs.pop("model", "gemma4:12b"),
        generated_at=kwargs.pop("generated_at", "2024-02-01T00:00:00+00:00"),
        strategy=kwargs.pop("strategy", "structured"),
        folder=kwargs.pop("folder", "2024-01-15_0930_subject_1001"),
        verification=kwargs.pop("verification", VerificationSummary()),
        **kwargs,
    )


def make_dir(base: Path, name: str) -> Path:
    d = base / name
    d.mkdir(parents=True, exist_ok=True)
    return d


# ---------------------------------------------------------------------------
# Coverage
# ---------------------------------------------------------------------------


def test_coverage_counts_analysed_zero_event_and_missing_messages(tmp_path):
    with_events = make_dir(tmp_path, "2024-01-15_0930_a_1001")
    store.save(with_events, analysis(events=[event()], folder=with_events.name))

    zero_events = make_dir(tmp_path, "2024-01-16_0930_b_1002")
    store.save(zero_events, analysis(events=[], folder=zero_events.name))

    no_analysis = make_dir(tmp_path, "2024-01-17_0930_c_1003")

    data = build_report([with_events, zero_events, no_analysis])

    assert data.messages_found == 3
    assert data.messages_with_analysis == 2
    assert data.messages_no_analysis == 1
    assert data.messages_unreadable == 0
    assert data.messages_zero_events == 1


def test_corrupt_and_future_schema_files_are_counted_not_fatal(tmp_path):
    corrupt = make_dir(tmp_path, "2024-01-15_0930_a_1001")
    (corrupt / "analysis.json").write_text("{ not json", encoding="utf-8")

    future = make_dir(tmp_path, "2024-01-16_0930_b_1002")
    future_payload = json.dumps({"schema_version": SCHEMA_VERSION + 1})
    (future / "analysis.json").write_text(future_payload, encoding="utf-8")

    fine = make_dir(tmp_path, "2024-01-17_0930_c_1003")
    store.save(fine, analysis(events=[event()], folder=fine.name))

    # Must not raise.
    data = build_report([corrupt, future, fine])

    assert data.messages_unreadable == 2
    assert data.messages_with_analysis == 1
    assert data.messages_found == 3


# ---------------------------------------------------------------------------
# Drop-rate distribution
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "unverified,expected_bucket",
    [
        (0, "0%"),
        (10, "1-10%"),
        (11, "11-25%"),
        (25, "11-25%"),
        (26, "26-50%"),
        (50, "26-50%"),
        (51, "51-99%"),
        (99, "51-99%"),
        (100, "100%"),
    ],
)
def test_drop_rate_bucketing_including_edges(unverified, expected_bucket):
    summary = VerificationSummary(total=100, verified=100 - unverified, unverified=unverified)
    hist = drop_rate_histogram([summary.drop_rate])
    for label, count in hist.items():
        assert count == (1 if label == expected_bucket else 0), (label, unverified)


def test_drop_rate_distribution_excludes_messages_with_no_records(tmp_path):
    """A message with nothing to verify must not masquerade as a perfect 0%."""
    perfect = make_dir(tmp_path, "2024-01-15_0930_a_1001")
    store.save(
        perfect,
        analysis(
            events=[event()],
            verification=VerificationSummary(total=1, verified=1),
            folder=perfect.name,
        ),
    )
    nothing_extracted = make_dir(tmp_path, "2024-01-16_0930_b_1002")
    store.save(nothing_extracted, analysis(events=[], folder=nothing_extracted.name))

    data = build_report([perfect, nothing_extracted])

    assert data.drop_rates == [0.0]
    assert data.messages_zero_events == 1


def test_mean_and_median_reported_separately(tmp_path):
    dirs = []
    for i, unverified in enumerate([0, 0, 0, 100]):
        d = make_dir(tmp_path, f"2024-01-{15 + i}_0930_a_100{i}")
        store.save(
            d,
            analysis(
                events=[event()],
                verification=VerificationSummary(total=1, verified=1 - (1 if unverified else 0), unverified=1 if unverified else 0),
                folder=d.name,
            ),
        )
        dirs.append(d)

    data = build_report(dirs)
    parsed = render_json(data)
    assert parsed["verification"]["median_drop_rate"] == 0.0
    assert parsed["verification"]["mean_drop_rate"] == pytest.approx(0.25)


# ---------------------------------------------------------------------------
# Event kinds and 'other' subtypes
# ---------------------------------------------------------------------------


def test_kind_distribution_and_other_share(tmp_path):
    d = make_dir(tmp_path, "2024-01-15_0930_a_1001")
    events = [
        event(kind=EventKind.PAYMENT),
        event(kind=EventKind.PAYMENT),
        event(kind=EventKind.OTHER, subtype="reminder"),
        event(kind=EventKind.OTHER, subtype="reminder"),
        event(kind=EventKind.OTHER, subtype="follow-up"),
    ]
    store.save(d, analysis(events=events, folder=d.name))

    data = build_report([d])
    assert data.kind_counts[EventKind.PAYMENT.value] == 2
    assert data.kind_counts[EventKind.OTHER.value] == 3
    parsed = render_json(data)
    assert parsed["event_kinds"]["total"] == 5
    assert parsed["event_kinds"]["other_share"] == pytest.approx(3 / 5)
    assert parsed["other_subtypes"]["distinct"] == 2
    assert parsed["other_subtypes"]["top"]["reminder"] == 2


# ---------------------------------------------------------------------------
# Dates
# ---------------------------------------------------------------------------


def test_date_classification_iso_partial_unparseable_absent(tmp_path):
    d = make_dir(tmp_path, "2024-01-15_0930_a_1001")
    events = [
        event(date="2024-07-15", precision="day"),  # iso, full
        event(date="2024-07", precision="month"),  # iso, partial month
        event(date="2024", precision="year"),  # iso, partial year
        event(date="15.07.2024", precision="day"),  # unparseable format
        event(date="2024-13", precision="month"),  # unparseable, bad month
        event(date=None, precision="unknown"),  # absent
    ]
    store.save(d, analysis(events=events, folder=d.name))

    data = build_report([d])
    assert data.date_iso == 3
    assert data.date_unparseable == 2
    assert data.date_absent == 1


# ---------------------------------------------------------------------------
# Empty mailbox
# ---------------------------------------------------------------------------


def test_empty_mailbox_produces_sensible_message_no_crash():
    data = build_report([])
    assert data.messages_found == 0
    text = render_text(data)
    assert "No message folders found" in text
    parsed = render_json(data)
    assert parsed["coverage"]["messages_found"] == 0
    assert parsed["verification"]["aggregate_drop_rate"] == 0.0


def test_run_report_on_empty_mailbox(tmp_path, settings_for, capsys):
    settings = settings_for(tmp_path)
    run_report(settings, None)
    out = capsys.readouterr().out
    assert "No message folders found" in out


# ---------------------------------------------------------------------------
# --json matches text output
# ---------------------------------------------------------------------------


def test_json_and_text_report_the_same_numbers(tmp_path, settings_for, capsys):
    d1 = make_dir(tmp_path, "2024-01-15_0930_a_1001")
    store.save(
        d1,
        analysis(
            events=[event(kind=EventKind.PAYMENT)],
            verification=VerificationSummary(total=1, verified=1),
            folder=d1.name,
        ),
    )
    d2 = make_dir(tmp_path, "2024-01-16_0930_b_1002")
    store.save(d2, analysis(events=[], folder=d2.name))

    settings = settings_for(tmp_path)

    run_report(settings, None)
    text_out = capsys.readouterr().out

    class Args:
        json = True

    run_report(settings, Args())
    json_out = capsys.readouterr().out
    parsed = json.loads(json_out)

    assert parsed["coverage"]["messages_found"] == 2
    assert str(parsed["coverage"]["messages_found"]) in text_out
    assert parsed["coverage"]["messages_zero_events"] == 1
    assert str(parsed["event_kinds"]["counts"]["payment"]) in text_out


# ---------------------------------------------------------------------------
# Privacy: aggregate output only
# ---------------------------------------------------------------------------


def test_report_never_prints_free_text_content(tmp_path):
    marker = "ZZMARKERZZ-do-not-leak"
    allowed_subtype_marker = "ALLOWED-subtype-label"

    leaking_analysis = analysis(
        subject=marker,
        gist=marker,
        participants=(Participant(marker, f"{marker}@example.test", "sender"),),
        events=[
            Event(
                date="2024-07-15",
                precision="day",
                kind=EventKind.OTHER,
                subtype=allowed_subtype_marker,
                description=marker,
                actors=(marker,),
                source=SourceRef(file=f"{marker}.pdf.md", quote=marker),
                confidence=0.9,
            )
        ],
        action_items=[
            ActionItem(
                description=marker,
                owner=marker,
                due=None,
                source=SourceRef(file=f"{marker}.docx.md", quote=marker),
            )
        ],
        folder=marker,
    )

    dir_path = tmp_path / "2024-01-15_0930_a_1001"
    dir_path.mkdir(parents=True)
    store.save(dir_path, leaking_analysis)

    data = build_report([dir_path])
    text_output = render_text(data)
    json_output = json.dumps(render_json(data))

    assert marker not in text_output
    assert marker not in json_output
    # The one deliberate exception: subtype values are printed verbatim.
    assert allowed_subtype_marker in text_output
    assert allowed_subtype_marker in json_output
    # And the source filename itself must never appear - only its extension.
    assert f"{marker}.pdf.md" not in text_output
    assert f"{marker}.docx.md" not in text_output


# ---------------------------------------------------------------------------
# CLI wiring
# ---------------------------------------------------------------------------


def test_report_command_registered():
    from email_to_disk.cli import COMMANDS_BY_NAME

    assert "report" in COMMANDS_BY_NAME
    assert COMMANDS_BY_NAME["report"].run is run_report


def test_json_carries_the_same_grade_counts_as_the_text(tmp_path):
    """--json is what gets diffed between runs, so it must not lag the text."""
    d = tmp_path / "msg"
    d.mkdir()
    store.save(d, analysis(events=(
        event(verified=True, overlap=1.0),
        event(verified=False, overlap=0.9),
        event(verified=False, overlap=0.1),
    )))

    data = build_report([d])
    grades = render_json(data)["verification"]["grades"]

    assert grades == {"verified": 1, "near_miss": 1, "unsupported": 1}
    text = render_text(data)
    for grade, count in grades.items():
        assert f"{grade:<14}{count:>6}" in text


def test_records_resting_on_ocr_text_are_counted_separately(tmp_path):
    """OCR text is noisier than a text layer, so a fact resting on it is worth less.

    The signal is the page marker the OCR fallback writes into the sidecar
    itself - durable, unlike conversion_history.json, which is rebuilt from
    scratch on every run and cannot answer this about a past extraction.
    """
    d = tmp_path / "msg"
    d.mkdir()
    (d / "scan.pdf.md").write_text("<!-- Page 1 (OCR) -->\nscanned", encoding="utf-8")
    (d / "letter.pdf.md").write_text("clean text layer", encoding="utf-8")
    store.save(d, analysis(events=(
        event(source=SourceRef(file="scan.pdf.md", quote="q")),
        event(source=SourceRef(file="letter.pdf.md", quote="q")),
    )))

    data = build_report([d])

    assert data.records_from_ocr == 1
    assert data.records_from_text_layer == 1
    assert "from OCR text" in render_text(data)
    assert render_json(data)["verification"]["records_from_ocr"] == 1


def test_a_folder_with_no_sidecars_attributes_everything_to_the_text_layer(tmp_path):
    d = tmp_path / "msg"
    d.mkdir()
    store.save(d, analysis(events=(event(),)))

    data = build_report([d])
    assert data.records_from_ocr == 0
    assert data.records_from_text_layer == 1
