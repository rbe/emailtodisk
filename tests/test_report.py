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
    body_outcome_for,
    build_report,
    has_analysable_text,
    drop_rate_histogram,
    render_json,
    render_text,
    run_report,
)
from email_to_disk.archive.body_outcome import BodyOutcome
from email_to_disk.archive.provenance import (
    SIDECAR_MANIFEST_NAME,
    SidecarRecord,
    TranscriptRecord,
    render_manifest,
)
from email_to_disk.archive.storage import UNIT_METADATA_FILENAME, ArchiveStorage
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
    """id: ADR-0007"""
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
    """id: ADR-0007"""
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
    """id: ADR-0007"""
    summary = VerificationSummary(
        total=100, verified=100 - unverified, unverified=unverified
    )
    hist = drop_rate_histogram([summary.drop_rate])
    for label, count in hist.items():
        assert count == (1 if label == expected_bucket else 0), (label, unverified)


def test_drop_rate_distribution_excludes_messages_with_no_records(tmp_path):
    """A message with nothing to verify must not masquerade as a perfect 0%.

    id: ADR-0007
    """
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
    """id: ADR-0007"""
    dirs = []
    for i, unverified in enumerate([0, 0, 0, 100]):
        d = make_dir(tmp_path, f"2024-01-{15 + i}_0930_a_100{i}")
        store.save(
            d,
            analysis(
                events=[event()],
                verification=VerificationSummary(
                    total=1,
                    verified=1 - (1 if unverified else 0),
                    unverified=1 if unverified else 0,
                ),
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
    """id: ADR-0007"""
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
    """id: ADR-0007"""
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


def test_dates_count_a_contradicted_date_and_one_never_checked(tmp_path):
    # Bug 107: the report is where the archive-wide count is seen, and an
    # unchecked date says the file predates the check - `reverify` sets it.
    """id: ADR-0007"""
    d = make_dir(tmp_path, "2024-01-15_0930_a_1001")
    events = [
        event(date="2024-12-07", precision="day", date_check="contradicted"),
        event(date="2024-07-12", precision="day", date_check="confirmed"),
        event(date="2024-07", precision="month", date_check="absent"),
        event(date="2024-07-13", precision="day"),  # stored before the check
        event(date="15.07.2024", precision="day"),  # not ISO: neither count
    ]
    store.save(d, analysis(events=events, folder=d.name))

    data = build_report([d])
    assert (data.date_iso, data.date_contradicted, data.date_unchecked) == (4, 1, 1)
    text = render_text(data)
    assert "contradicted by its own quote      1  (filed as undated)" in text
    assert "never checked against its quote    1  (run `corpus reverify`" in text
    dates = render_json(data)["dates"]
    assert (dates["contradicted"], dates["unchecked"]) == (1, 1)


def test_dates_say_nothing_of_the_check_when_every_date_agrees(tmp_path):
    """id: ADR-0007"""
    d = make_dir(tmp_path, "2024-01-15_0930_a_1001")
    store.save(
        d,
        analysis(
            events=[event(date="2024-07-12", precision="day", date_check="confirmed")],
            folder=d.name,
        ),
    )
    text = render_text(build_report([d]))
    assert "contradicted by its own quote" not in text
    assert "never checked" not in text


# ---------------------------------------------------------------------------
# Empty mailbox
# ---------------------------------------------------------------------------


def test_empty_mailbox_produces_sensible_message_no_crash():
    """id: ADR-0007"""
    data = build_report([])
    assert data.messages_found == 0
    text = render_text(data)
    assert "No message folders found" in text
    parsed = render_json(data)
    assert parsed["coverage"]["messages_found"] == 0
    assert parsed["verification"]["aggregate_drop_rate"] == 0.0


def test_run_report_on_empty_mailbox(tmp_path, settings_for, capsys):
    """id: ADR-0007"""
    settings = settings_for(tmp_path)
    run_report(settings, None)
    out = capsys.readouterr().out
    assert "No message folders found" in out


# ---------------------------------------------------------------------------
# --json matches text output
# ---------------------------------------------------------------------------


def test_json_and_text_report_the_same_numbers(tmp_path, settings_for, capsys):
    """id: ADR-0007"""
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
    """id: ADR-0007"""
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
    """id: ADR-0007"""
    from email_to_disk.cli import COMMANDS_BY_NAME

    assert "report" in COMMANDS_BY_NAME
    assert COMMANDS_BY_NAME["report"].run is run_report


def test_json_carries_the_same_grade_counts_as_the_text(tmp_path):
    """--json is what gets diffed between runs, so it must not lag the text.

    id: ADR-0007
    """
    d = tmp_path / "msg"
    d.mkdir()
    store.save(
        d,
        analysis(
            events=(
                event(verified=True, overlap=1.0),
                event(verified=False, overlap=0.9),
                event(verified=False, overlap=0.1),
            )
        ),
    )

    data = build_report([d])
    grades = render_json(data)["verification"]["grades"]

    assert grades == {"verified": 1, "near_miss": 1, "unsupported": 1}
    text = render_text(data)
    for grade, count in grades.items():
        assert f"{grade:<14}{count:>6}" in text


def test_a_near_miss_reason_is_counted_near_miss_whatever_its_overlap(tmp_path):
    """RV1: a one-character near-miss stores its measured overlap, which can
    be under the cut. The reason grades it, so the report must read it too or
    its counts disagree with what render shows.

    id: ADR-0007
    """
    d = tmp_path / "msg"
    d.mkdir()
    store.save(
        d,
        analysis(
            events=(
                event(verified=False, overlap=0.3, verification_reason="near-miss"),
                event(verified=False, overlap=0.3, verification_reason="quote"),
            )
        ),
    )

    grades = render_json(build_report([d]))["verification"]["grades"]

    assert grades == {"verified": 0, "near_miss": 1, "unsupported": 1}


def test_records_resting_on_ocr_text_are_counted_separately(tmp_path):
    """OCR text is noisier than a text layer, so a fact resting on it is worth less.

    The signal is the page marker the OCR fallback writes into the sidecar
    itself - durable, unlike conversion_history.json, which is rebuilt from
    scratch on every run and cannot answer this about a past extraction.

    id: ADR-0007
    """
    d = tmp_path / "msg"
    d.mkdir()
    (d / "scan.pdf.md").write_text("<!-- Page 1 (OCR) -->\nscanned", encoding="utf-8")
    (d / "letter.pdf.md").write_text("clean text layer", encoding="utf-8")
    store.save(
        d,
        analysis(
            events=(
                event(source=SourceRef(file="scan.pdf.md", quote="q")),
                event(source=SourceRef(file="letter.pdf.md", quote="q")),
            )
        ),
    )

    data = build_report([d])

    assert data.records_from_ocr == 1
    assert data.records_from_text_layer == 1
    assert "from OCR text" in render_text(data)
    assert render_json(data)["verification"]["records_from_ocr"] == 1


def test_a_folder_with_no_sidecars_attributes_everything_to_the_text_layer(tmp_path):
    """id: ADR-0007"""
    d = tmp_path / "msg"
    d.mkdir()
    store.save(d, analysis(events=(event(),)))

    data = build_report([d])
    assert data.records_from_ocr == 0
    assert data.records_from_text_layer == 1


# ---------------------------------------------------------------------------
# Extraction: what the export recovered (feature 4)
# ---------------------------------------------------------------------------


def export_metadata(unit_dir: Path, **fields) -> None:
    payload = {"uid": 1001, "subject": "s", "attachments": [], **fields}
    (unit_dir / UNIT_METADATA_FILENAME).write_text(
        json.dumps(payload), encoding="utf-8"
    )


def test_a_recorded_outcome_is_taken_from_the_record(tmp_path):
    """The extractor is the one that knows; a reader must not second-guess it.

    id: ADR-0007
    """
    d = make_dir(tmp_path, "2024-01-15_0930_a_1001")
    export_metadata(d, body_outcome="attachments_only")

    outcome, recorded = body_outcome_for(d, ArchiveStorage.load_unit_metadata(d))

    assert outcome is BodyOutcome.ATTACHMENTS_ONLY
    assert recorded is True


def test_an_archive_exported_before_this_feature_is_still_classified(tmp_path):
    """The point of deriving at all: the mailbox that most needs auditing is the
    one already on disk, and re-exporting it to answer the question is absurd.

    id: ADR-0007
    """
    d = make_dir(tmp_path, "2024-01-15_0930_a_1001")
    (d / BODY).write_text("a real body", encoding="utf-8")
    export_metadata(d, has_html_body=True, body_from_html=True)

    outcome, recorded = body_outcome_for(d, ArchiveStorage.load_unit_metadata(d))

    assert outcome is BodyOutcome.FROM_HTML
    assert recorded is False


def test_a_derived_conversion_failure_is_found_without_any_metadata(tmp_path):
    """`message_body.html` is written whenever there was HTML, so the defect is
    visible even in a folder whose export_metadata.json is gone.

    id: ADR-0007
    """
    d = make_dir(tmp_path, "2024-01-15_0930_a_1001")
    (d / "message_body.html").write_text(
        "<html><head><p>text</p></html>", encoding="utf-8"
    )

    outcome, _recorded = body_outcome_for(d, None)

    assert outcome is BodyOutcome.HTML_UNREADABLE


def test_an_empty_body_file_is_not_a_body(tmp_path):
    """Writing a zero-byte body and calling the message covered is the same
    silent success this whole section exists to stop.

    id: ADR-0007
    """
    d = make_dir(tmp_path, "2024-01-15_0930_a_1001")
    (d / BODY).write_text("", encoding="utf-8")
    export_metadata(d, attachments=["scan.pdf"])

    outcome, _recorded = body_outcome_for(d, ArchiveStorage.load_unit_metadata(d))

    assert outcome is BodyOutcome.ATTACHMENTS_ONLY


def test_a_deleted_body_is_reported_as_it_now_is(tmp_path):
    """An older record carries no body_outcome, so the derivation reads the
    folder rather than a stale field - which is what makes it a derivation.

    id: ADR-0007
    """
    d = make_dir(tmp_path, "2024-01-15_0930_a_1001")
    export_metadata(d, has_html_body=False, body_chars=900)

    outcome, _recorded = body_outcome_for(d, ArchiveStorage.load_unit_metadata(d))

    assert outcome is BodyOutcome.EMPTY


def test_a_folder_with_only_generated_markdown_has_no_analysable_text(tmp_path):
    """`load_unit` returns None for these and every later stage passes
    over them without a word - the silence this section is here to break.

    id: ADR-0007
    """
    d = make_dir(tmp_path, "2024-01-15_0930_a_1001")
    (d / "unit_summary.md").write_text("generated", encoding="utf-8")

    assert has_analysable_text(d) is False


def test_an_attachment_sidecar_counts_as_analysable_text(tmp_path):
    """id: ADR-0007"""
    d = make_dir(tmp_path, "2024-01-15_0930_a_1001")
    (d / "scan.pdf.md").write_text("converted text", encoding="utf-8")

    assert has_analysable_text(d) is True


def test_the_extraction_section_counts_every_folder_not_just_analysed_ones(tmp_path):
    """A message that produced no text is exactly the one that will never
    produce an analysis, so counting only analysed folders would hide it.

    id: ADR-0007
    """
    good = make_dir(tmp_path, "2024-01-15_0930_a_1001")
    (good / BODY).write_text("body", encoding="utf-8")
    store.save(good, analysis(events=[event()], folder=good.name))

    broken = make_dir(tmp_path, "2024-01-16_0930_b_1002")
    export_metadata(broken, body_outcome="html_unreadable", has_html_body=True)

    data = build_report([good, broken])

    assert data.messages_with_analysis == 1
    assert data.body_outcomes["text"] == 1
    assert data.body_outcomes["html_unreadable"] == 1
    assert data.messages_no_analysable_text == 1


def test_the_conversion_failure_is_named_as_a_fault_in_the_report(tmp_path):
    """id: ADR-0007"""
    d = make_dir(tmp_path, "2024-01-15_0930_a_1001")
    export_metadata(d, body_outcome="html_unreadable", has_html_body=True)

    text = render_text(build_report([d]))

    assert "HTML BUT NO TEXT" in text
    assert "floor of zero" in text


def test_a_clean_mailbox_does_not_mention_the_fault_at_all(tmp_path):
    """A warning that is printed when there is nothing wrong is noise, and noise
    is how the real one gets skipped.

    id: ADR-0007
    """
    d = make_dir(tmp_path, "2024-01-15_0930_a_1001")
    (d / BODY).write_text("body", encoding="utf-8")
    export_metadata(d, body_outcome="text")

    text = render_text(build_report([d]))

    assert "HTML BUT NO TEXT" not in text
    assert "floor of zero" not in text


def test_derived_classifications_are_declared_as_derived(tmp_path):
    """So a reader knows which figures came from the record and which this
    report reconstructed - the same discipline the inference section keeps.

    id: ADR-0007
    """
    d = make_dir(tmp_path, "2024-01-15_0930_a_1001")
    (d / BODY).write_text("body", encoding="utf-8")

    data = build_report([d])
    text = render_text(data)

    assert data.body_outcomes_derived == 1
    assert data.body_outcomes_recorded == 0
    assert "derived from the files on disk" in text


def test_the_json_report_carries_every_outcome_including_the_zero_ones(tmp_path):
    """A key that appears only when non-zero cannot be diffed across runs.

    id: ADR-0007
    """
    d = make_dir(tmp_path, "2024-01-15_0930_a_1001")
    (d / BODY).write_text("body", encoding="utf-8")

    extraction = render_json(build_report([d]))["extraction"]

    assert set(extraction["body_outcomes"]) == {o.value for o in BodyOutcome}
    assert extraction["body_outcomes"]["text"] == 1
    assert extraction["derived"] == 1


def test_ocr_provenance_is_read_from_the_record_when_there_is_one(tmp_path):
    """A sidecar can be OCR-derived without carrying a marker in its text - the
    markers are a rendering choice, the record is the extractor's own answer.

    id: ADR-0007
    """
    d = make_dir(tmp_path, "2024-01-15_0930_a_1001")
    (d / "scan.pdf.md").write_text("no markers in here", encoding="utf-8")
    (d / SIDECAR_MANIFEST_NAME).write_text(
        render_manifest(
            {"scan.pdf.md": SidecarRecord(source_file="scan.pdf", used_ocr=True)}
        ),
        encoding="utf-8",
    )
    store.save(
        d,
        analysis(
            events=[event(source=SourceRef(file="scan.pdf.md", quote="q"))],
            folder=d.name,
        ),
    )

    data = build_report([d])

    assert data.records_from_ocr == 1
    assert data.records_from_text_layer == 0


def test_a_recorded_false_does_not_hide_the_markers_in_the_sidecar(tmp_path):
    """The other direction, and the one an unrepaired archive is full of: bug 53
    fixed the *writer*, so a manifest written before it can still claim
    `used_ocr: false` about a sidecar whose own bytes say otherwise. The two
    sources of evidence union - a negative row is "nothing to add", not a veto,
    and a report is the wrong place to require a re-convert first (bug 63).

    id: ADR-0007
    """
    d = make_dir(tmp_path, "2024-01-15_0930_a_1001")
    (d / "scan.pdf.md").write_text("<!-- Page 1 (OCR) -->\ntext", encoding="utf-8")
    (d / SIDECAR_MANIFEST_NAME).write_text(
        render_manifest(
            {"scan.pdf.md": SidecarRecord(source_file="scan.pdf", used_ocr=False)}
        ),
        encoding="utf-8",
    )
    store.save(
        d,
        analysis(
            events=[event(source=SourceRef(file="scan.pdf.md", quote="q"))],
            folder=d.name,
        ),
    )

    data = build_report([d])

    assert data.records_from_ocr == 1
    assert data.records_from_text_layer == 0


def test_a_sidecar_the_record_does_not_mention_is_still_scanned(tmp_path):
    """Every sidecar written before there was a manifest. The fallback is not
    optional - it is what the whole existing archive relies on.

    id: ADR-0007
    """
    d = make_dir(tmp_path, "2024-01-15_0930_a_1001")
    (d / "scan.pdf.md").write_text("<!-- Page 1 (OCR) -->\ntext", encoding="utf-8")
    store.save(
        d,
        analysis(
            events=[event(source=SourceRef(file="scan.pdf.md", quote="q"))],
            folder=d.name,
        ),
    )

    assert build_report([d]).records_from_ocr == 1


def test_an_imported_document_unit_is_not_judged_as_a_failed_mail_export(tmp_path):
    """A document unit has no message body by construction, so classifying it
    against the body outcomes reported 'nothing at all' for a unit that was
    entirely intact. That is a wrong answer, not merely a useless one, and it is
    what the first import-to-report run actually printed.

    id: ADR-0007
    """
    d = make_dir(tmp_path, "2026-08-18_1200_Vorgang_ia1b2c3d4")
    (d / "notiz.md").write_text("Notiz", encoding="utf-8")
    (d / UNIT_METADATA_FILENAME).write_text(
        json.dumps({"kind": "document", "documents": ["notiz.md"]}), encoding="utf-8"
    )

    data = build_report([d])
    text = render_text(data)

    assert data.units_without_a_body == 1
    assert data.body_outcomes == {}
    assert "nothing at all" not in text


def test_a_mixed_archive_classifies_the_mail_and_counts_the_rest(tmp_path):
    """id: ADR-0007"""
    mail = make_dir(tmp_path, "2024-01-15_0930_a_1001")
    (mail / BODY).write_text("body", encoding="utf-8")
    export_metadata(mail, body_outcome="text")

    document = make_dir(tmp_path, "2026-08-18_1200_Vorgang_ia1b2c3d4")
    (document / "notiz.md").write_text("Notiz", encoding="utf-8")
    (document / UNIT_METADATA_FILENAME).write_text(
        json.dumps({"kind": "document", "documents": ["notiz.md"]}), encoding="utf-8"
    )

    data = build_report([mail, document])

    assert data.body_outcomes["text"] == 1
    assert data.units_without_a_body == 1
    assert "no body by construction" in render_text(data)


def test_the_report_separates_ground_truth_participants_from_quoted_ones(tmp_path):
    """The distinction is the point of schema 7, and a single count would hide
    exactly the thing worth knowing: how much of the participant list rests on
    a quote rather than on an envelope.

    id: ADR-0007
    """
    from email_to_disk.analysis.schema import Participant, ParticipantSource, SourceRef

    d = make_dir(tmp_path, "2024-01-15_0930_a_1001")
    store.save(
        d,
        analysis(
            participants=(
                Participant(
                    "Anna",
                    "anna@example.test",
                    "sender",
                    provenance=ParticipantSource.HEADERS.value,
                ),
                Participant(
                    "Nordbau",
                    "",
                    "mentioned",
                    provenance=ParticipantSource.DOCUMENT.value,
                    source=SourceRef(file=BODY, quote="Nordbau"),
                ),
                Participant(
                    "Erfunden",
                    "",
                    "mentioned",
                    provenance=ParticipantSource.DOCUMENT.value,
                    source=SourceRef(file=BODY, quote="nope"),
                    verified=False,
                    verification_reason="quote_not_found",
                ),
            ),
            folder=d.name,
        ),
    )

    data = build_report([d])
    text = render_text(data)

    assert data.participant_provenance["headers"] == 1
    assert data.participant_provenance["document"] == 2
    assert data.participants_unverified == 1
    assert "named in the text, quote verified" in text
    assert "named without text to support it" in text


def test_participants_do_not_enter_the_verification_totals_the_report_prints(tmp_path):
    """Every drop rate already stored was computed over events and action items;
    a third record type in the denominator makes the figure incomparable with
    every one already written down.

    id: ADR-0007
    """
    from email_to_disk.analysis.schema import Participant, ParticipantSource, SourceRef

    d = make_dir(tmp_path, "2024-01-15_0930_a_1001")
    store.save(
        d,
        analysis(
            participants=(
                Participant(
                    "Erfunden",
                    "",
                    "mentioned",
                    provenance=ParticipantSource.DOCUMENT.value,
                    source=SourceRef(file=BODY, quote="nope"),
                    verified=False,
                ),
            ),
            folder=d.name,
        ),
    )

    data = build_report([d])

    assert data.records_total == 0
    assert data.participants_unverified == 1


def test_the_report_counts_records_an_analysis_holds_more_than_once(tmp_path):
    """Bug 51's cost is invisible to every other figure here: each duplicate
    verifies, because the quote genuinely is in the source, so the drop rate
    and the grades both look perfect on a message that repeated one fact
    nineteen times.

    id: ADR-0007
    """
    d = make_dir(tmp_path, "2024-01-15_0930_a_1001")
    same = event(date="2024-01-15", kind=EventKind.STATEMENT)
    store.save(
        d,
        analysis(
            events=[same, same, same, event(date="2024-02-01")],
            action_items=[],
            folder=d.name,
            verification=VerificationSummary(total=4, verified=4),
        ),
    )

    data = build_report([d])
    text = render_text(data)

    assert data.records_duplicated == 2
    assert data.messages_with_duplicates == 1
    assert "Repeated records: 2" in text


def test_an_archive_with_no_repetition_says_nothing_about_it(tmp_path):
    """id: ADR-0007"""
    d = make_dir(tmp_path, "2024-01-15_0930_a_1001")
    store.save(
        d,
        analysis(
            events=[event(date="2024-01-15"), event(date="2024-02-01")], folder=d.name
        ),
    )

    data = build_report([d])

    assert data.records_duplicated == 0
    assert "Repeated records" not in render_text(data)


def test_duplicates_reach_the_json_report_too(tmp_path):
    """id: ADR-0007"""
    d = make_dir(tmp_path, "2024-01-15_0930_a_1001")
    same = event(date="2024-01-15")
    store.save(d, analysis(events=[same, same], folder=d.name))

    assert render_json(build_report([d]))["provenance"]["duplicates"]["records"] == 1


def _transcript_unit(tmp_path):
    d = make_dir(tmp_path, "2024-01-15_0930_a_1001")
    (d / "audio_1.ogg").write_bytes(b"x")
    (d / "audio_1.ogg.md").write_text("we meet on friday", encoding="utf-8")
    (d / "archive.zip.md").write_text("zipped words", encoding="utf-8")
    (d / "letter.pdf.md").write_text("clean text layer", encoding="utf-8")
    (d / "scan.pdf.md").write_text("<!-- Page 1 (OCR) -->\nscanned", encoding="utf-8")
    (d / SIDECAR_MANIFEST_NAME).write_text(
        render_manifest(
            {
                "audio_1.ogg.md": SidecarRecord(
                    source_file="audio_1.ogg", transcribed=True
                ),
                # A ZIP's row stays transcribed=False; its members are not split out.
                "archive.zip.md": SidecarRecord(
                    source_file="archive.zip",
                    transcribed_members=(TranscriptRecord(member="voice.ogg"),),
                ),
            }
        ),
        encoding="utf-8",
    )
    store.save(
        d,
        analysis(
            events=[
                event(source=SourceRef(file="audio_1.ogg.md", quote="q")),
                event(source=SourceRef(file="archive.zip.md", quote="q")),
                event(source=SourceRef(file="letter.pdf.md", quote="q")),
                event(source=SourceRef(file="scan.pdf.md", quote="q")),
            ],
            folder=d.name,
        ),
    )
    return d


def test_transcript_records_are_counted_apart_from_the_text_layer(tmp_path):
    """id: ADR-0007"""
    data = build_report([_transcript_unit(tmp_path)])

    assert data.records_from_transcript == 1
    assert data.records_from_ocr == 1
    # The ZIP sidecar counts as text layer, with the letter.
    assert data.records_from_text_layer == 2
    assert render_json(data)["verification"]["records_from_transcript"] == 1


def test_the_source_percentages_share_one_denominator(tmp_path):
    """id: ADR-0007"""
    text = render_text(build_report([_transcript_unit(tmp_path)]))

    assert "-- from a transcript" in text
    assert "(25.0% - machine-heard speech, not the audio itself)" in text
    assert "-- from OCR text" in text and "(25.0% - a noisier source" in text
    assert (
        "1 record from ZIP sidecars with audio inside: ZIP members are not split out"
        in text
    )


def test_a_sibling_audio_file_makes_its_sidecar_a_transcript_without_a_row(tmp_path):
    """id: ADR-0007"""
    d = make_dir(tmp_path, "2024-01-15_0930_a_1001")
    (d / "note.m4a").write_bytes(b"x")
    (d / "note.m4a.md").write_text("words", encoding="utf-8")
    store.save(
        d,
        analysis(
            events=[event(source=SourceRef(file="note.m4a.md", quote="q"))],
            folder=d.name,
        ),
    )

    data = build_report([d])

    assert data.records_from_transcript == 1
    assert data.records_from_text_layer == 0
