"""Human corrections (feature 41): the file, the overlay, and who reads which.

``corrections.json`` sits beside ``analysis.json`` and is applied on the way to
every reader that shows records. Nothing that writes ``analysis.json`` reads
it, and ``store.save`` refuses an analysis it has touched.
"""

from __future__ import annotations

import argparse
import json
import re
import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest

from email_to_disk.analysis import review, store
from email_to_disk.analysis.correct import (
    build_correction,
    describe_outcomes,
    run_correct,
)
from email_to_disk.analysis.pipeline import process_mailbox_timeline, render_mailbox
from email_to_disk.analysis.render import render_email_summary, render_master_timeline
from email_to_disk.analysis import report
from email_to_disk.analysis.schema import (
    SCHEMA_VERSION,
    ActionItem,
    EmailAnalysis,
    EventKind,
    Participant,
    ParticipantSource,
    SourceRef,
)
from email_to_disk.archive import corrections
from email_to_disk.archive.corrections import Correction, CorrectionError
from email_to_disk.archive.provenance import (
    SidecarRecord,
    render_manifest,
    sidecar_digest,
)
from email_to_disk.archive.storage import (
    ANALYSIS_OUTPUT_NAMES,
    PIPELINE_OUTPUT_NAMES,
    ArchiveStorage,
)
from email_to_disk.archive.units import CORRECTIONS_FILENAME
from email_to_disk.index.build import build_index, format_stats
from email_to_disk.index.corrections_view import (
    corrections_listing,
    render_corrections_text,
)
from email_to_disk.index.query_json import render_json
from email_to_disk.index.query_spec import QuerySpec
from email_to_disk.index.query_text import render_text
from email_to_disk.index.schema import index_path
from email_to_disk.index.unit_view import unit_detail
from email_to_disk.serve.http import dispatch
from email_to_disk.settings import PipelineSettings
from tests.test_analyzers import FakeProvider, patch_provider
from tests.test_index_query import BODY, ask, event, unit

UNIT = "2024-01-15_0930_a_1001"
QUOTE = "the quoted span"


def settings_for_root(root: Path) -> PipelineSettings:
    """Hermetic settings for a test archive, as conftest's ``settings_for`` builds them."""
    return PipelineSettings.resolve(
        config_file=None, env={}, overrides={"output_dir": str(root)}
    )


def analysis_with(*events, items=(), participants=(), gist="A gist.") -> EmailAnalysis:
    return EmailAnalysis(
        schema_version=SCHEMA_VERSION,
        message_uid="1001",
        sent_at="2024-01-15T09:30:00",
        subject="a subject",
        language="en",
        participants=tuple(participants),
        gist=gist,
        events=tuple(events),
        action_items=tuple(items),
        model="m",
        generated_at="2024-01-15T10:00:00",
        folder=UNIT,
    )


def amend(**values) -> Correction:
    was = values.pop("was", {})
    return Correction(
        record="event",
        source_file=BODY,
        quote=QUOTE,
        action="amend",
        values=values,
        was=was,
    )


def hide(**kwargs) -> Correction:
    return Correction(
        record=kwargs.pop("record", "event"),
        source_file=kwargs.pop("source_file", BODY),
        quote=kwargs.pop("quote", QUOTE),
        action="hide",
        was=kwargs.pop("was", {}),
    )


# ---------------------------------------------------------------------------
# The file
# ---------------------------------------------------------------------------


def test_corrections_json_is_ours_and_never_an_analysis_output():
    """id: ADR-0007"""
    assert CORRECTIONS_FILENAME == "corrections.json"
    assert CORRECTIONS_FILENAME in PIPELINE_OUTPUT_NAMES
    assert CORRECTIONS_FILENAME not in ANALYSIS_OUTPUT_NAMES


def test_add_list_and_withdraw_keep_every_entry(tmp_path):
    """id: ADR-0007"""
    first, number = corrections.add(
        tmp_path, amend(date="2024-03-15", was={"date": "2024-05-15"})
    )
    assert number == 1 and first.created_at
    again, same = corrections.add(
        tmp_path, amend(date="2024-03-15", was={"date": "2024-05-15"})
    )
    assert same == 1 and again == first
    _second, number = corrections.add(tmp_path, hide())
    assert number == 2

    withdrawn = corrections.withdraw(tmp_path, 1, at="2024-06-01T10:00:00")
    assert withdrawn.withdrawn_at == "2024-06-01T10:00:00"
    stored = corrections.load(tmp_path)
    assert [item.active for item in stored] == [False, True]
    assert json.loads((tmp_path / CORRECTIONS_FILENAME).read_text())["corrections"][0][
        "set"
    ] == {"date": "2024-03-15"}
    with pytest.raises(CorrectionError, match="already withdrawn"):
        corrections.withdraw(tmp_path, 1)
    with pytest.raises(CorrectionError, match="no correction 3"):
        corrections.withdraw(tmp_path, 3)


def test_a_corrupt_file_is_ignored_when_read_and_refused_when_written(tmp_path, capsys):
    """id: ADR-0007"""
    (tmp_path / CORRECTIONS_FILENAME).write_text("{not json", encoding="utf-8")
    assert corrections.load(tmp_path) == []
    assert "Ignoring" in capsys.readouterr().out
    with pytest.raises(CorrectionError):
        corrections.add(tmp_path, hide())
    assert (tmp_path / CORRECTIONS_FILENAME).read_text() == "{not json"


def test_an_unreadable_entry_refuses_the_file_rather_than_renumbering_it(tmp_path):
    """id: ADR-0007"""
    (tmp_path / CORRECTIONS_FILENAME).write_text(
        json.dumps({"schema_version": 1, "corrections": [{"record": "nonsense"}, {}]}),
        encoding="utf-8",
    )
    with pytest.raises(CorrectionError, match="entry 1"):
        corrections.load_strict(tmp_path)


# ---------------------------------------------------------------------------
# The overlay
# ---------------------------------------------------------------------------


def test_an_amend_replaces_the_value_and_keeps_what_it_replaced():
    """id: ADR-0007"""
    analysis = analysis_with(event(date="2024-05-15"))
    result = review.apply(
        analysis,
        [amend(date="2024-03-15", precision="day", was={"date": "2024-05-15"})],
    )

    shown = result.analysis.events[0]
    assert shown.date == "2024-03-15"
    assert shown.review == review.REVIEW_AMENDED
    # The precision was set to what it already was, so only the date was replaced.
    assert review.was_values(shown) == {"date": "2024-05-15"}
    assert shown.verified is True  # the grade it had; a correction never grants one
    assert [o.state for o in result.outcomes] == [review.STATE_APPLIED]
    assert analysis.events[0].date == "2024-05-15"


def test_a_correction_never_makes_an_unsupported_record_verified():
    """id: ADR-0007"""
    analysis = analysis_with(
        event(verified=False, verification_reason="quote", overlap=0.1)
    )
    shown = review.apply(
        analysis, [amend(description="A better description.")]
    ).analysis.events[0]
    assert shown.verified is False
    assert shown.verification_reason == "quote"


def test_the_model_now_saying_it_is_agrees_and_changes_nothing():
    """id: ADR-0007"""
    analysis = analysis_with(event(date="2024-03-15"))
    result = review.apply(
        analysis, [amend(date="2024-03-15", was={"date": "2024-05-15"})]
    )
    assert result.outcomes[0].state == review.STATE_AGREES
    assert result.analysis.events[0].review == ""


def test_a_record_moved_by_a_re_analysis_is_changed_and_the_human_still_wins():
    """id: ADR-0007"""
    analysis = analysis_with(event(date="2024-07-01"))
    result = review.apply(
        analysis, [amend(date="2024-03-15", was={"date": "2024-05-15"})]
    )
    assert result.outcomes[0].state == review.STATE_CHANGED
    assert result.analysis.events[0].date == "2024-03-15"
    assert review.was_values(result.analysis.events[0]) == {"date": "2024-07-01"}


def test_was_tells_two_records_on_one_sentence_apart():
    """id: ADR-0007"""
    analysis = analysis_with(
        event(kind=EventKind.DEADLINE, date="2024-05-15"),
        event(kind=EventKind.PAYMENT, date="2024-05-15", amount=10.0),
    )
    result = review.apply(
        analysis,
        [amend(date="2024-03-15", was={"date": "2024-05-15", "kind": "deadline"})],
    )
    assert result.outcomes[0].state == review.STATE_APPLIED
    assert result.outcomes[0].index == 0
    assert [e.date for e in result.analysis.events] == ["2024-03-15", "2024-05-15"]


def test_two_records_and_no_was_is_ambiguous_and_applies_to_neither():
    """id: ADR-0007"""
    analysis = analysis_with(
        event(kind=EventKind.DEADLINE), event(kind=EventKind.PAYMENT)
    )
    result = review.apply(analysis, [hide()])
    assert result.outcomes[0].state == review.STATE_AMBIGUOUS
    assert not any(review.is_hidden(e) for e in result.analysis.events)


def test_a_quote_nothing_cites_is_dangling():
    """id: ADR-0007"""
    analysis = analysis_with(event(quote="another span"))
    result = review.apply(analysis, [hide()])
    assert result.outcomes[0].state == review.STATE_DANGLING
    assert result.analysis.events == analysis.events


def test_a_hidden_record_stays_in_place_flagged():
    """id: ADR-0007"""
    analysis = analysis_with(event(quote="first"), event(), event(quote="third"))
    shown = review.apply(analysis, [hide(was={"kind": "statement"})]).analysis
    assert [e.review for e in shown.events] == ["", review.REVIEW_HIDDEN, ""]
    assert [e.source.quote for e in review.visible(shown.events)] == ["first", "third"]


def test_withdrawn_corrections_do_not_apply():
    """id: ADR-0007"""
    analysis = analysis_with(event())
    withdrawn = replace(hide(), withdrawn_at="2024-06-01T10:00:00")
    result = review.apply(analysis, [withdrawn])
    assert result.outcomes == ()
    assert result.analysis is analysis


def test_matching_is_against_the_model_not_against_another_correction():
    """id: ADR-0007"""
    analysis = analysis_with(event(date="2024-05-15"))
    result = review.apply(
        analysis,
        [
            amend(date="2024-03-15", was={"date": "2024-05-15"}),
            amend(description="Second correction", was={"date": "2024-05-15"}),
        ],
    )
    assert [o.state for o in result.outcomes] == [
        review.STATE_APPLIED,
        review.STATE_APPLIED,
    ]
    shown = result.analysis.events[0]
    assert (shown.date, shown.description) == ("2024-03-15", "Second correction")


def test_a_gist_and_an_action_item_and_a_document_participant():
    """id: ADR-0007"""
    named = Participant(
        "Wrong Person",
        "",
        "mentioned",
        provenance=ParticipantSource.DOCUMENT.value,
        source=SourceRef(BODY, QUOTE),
    )
    item = ActionItem(
        description="Pay it",
        owner="Anna",
        due="2024-05-15",
        source=SourceRef(BODY, QUOTE),
    )
    analysis = analysis_with(items=[item], participants=[named], gist="Wrong gist.")
    result = review.apply(
        analysis,
        [
            Correction(
                "gist",
                "",
                "",
                "amend",
                {"gist": "Right gist."},
                {"gist": "Wrong gist."},
            ),
            Correction(
                "action_item",
                BODY,
                QUOTE,
                "amend",
                {"due": "2024-03-15"},
                {"due": "2024-05-15"},
            ),
            hide(record="participant"),
        ],
    )
    shown = result.analysis
    assert (shown.gist, shown.gist_review, shown.gist_was) == (
        "Right gist.",
        "amended",
        "Wrong gist.",
    )
    assert shown.action_items[0].due == "2024-03-15"
    assert review.is_hidden(shown.participants[0])


def test_corrections_json_is_bookkeeping_in_the_index_and_the_workshop(tmp_path):
    """id: ADR-0007"""
    unit_dir = unit(tmp_path, UNIT, events=[event()])
    corrections.add(unit_dir, hide())
    _stats, conn = _indexed(tmp_path)
    assert conn.execute(
        "SELECT role FROM documents WHERE filename = ?", (CORRECTIONS_FILENAME,)
    ).fetchall() == [("generated",)]
    roles = {f["filename"]: f["role"] for f in unit_detail(tmp_path, UNIT)["files"]}
    assert roles[CORRECTIONS_FILENAME] == "generated"


def test_a_hidden_document_participant_names_nobody_in_attribution():
    """id: ADR-0007"""
    from email_to_disk.analysis.attribution import named_in

    named = Participant(
        "Wrong Person",
        "",
        "sender",
        provenance=ParticipantSource.DOCUMENT.value,
        source=SourceRef(BODY, QUOTE),
    )
    analysis = analysis_with(participants=[named])
    assert [n.name for n in named_in(analysis, BODY)] == ["Wrong Person"]
    shown = review.apply(analysis, [hide(record="participant")]).analysis
    assert named_in(shown, BODY) == ()


def test_an_added_record_is_dropped_when_its_quote_has_left_the_text():
    """id: ADR-0007"""
    analysis = analysis_with()
    added = Correction(
        "event", BODY, QUOTE, "add", {"kind": "deadline", "description": "Due"}
    )
    kept = review.apply(analysis, [added], sources={BODY: f"before {QUOTE} after"})
    assert kept.analysis.events[0].review == review.REVIEW_ADDED
    assert kept.analysis.events[0].verified is True
    gone = review.apply(analysis, [added], sources={BODY: "rewritten text"})
    assert gone.analysis.events == ()
    assert gone.outcomes[0].state == review.STATE_DANGLING


def test_store_refuses_to_write_a_reviewed_analysis(tmp_path):
    """id: ADR-0007"""
    shown = review.apply(analysis_with(event()), [hide()]).analysis
    with pytest.raises(store.ReviewedAnalysisError):
        store.save(tmp_path, shown)
    assert not store.analysis_path(tmp_path).exists()


# ---------------------------------------------------------------------------
# Writing one: what build_correction refuses and fills in
# ---------------------------------------------------------------------------


def test_build_fills_was_and_derives_precision():
    """id: ADR-0007"""
    analysis = analysis_with(event(date="2024-05-15"))
    made = build_correction(
        analysis,
        record="event",
        action="amend",
        source_file=BODY,
        quote=QUOTE,
        values={"date": "2024-03"},
    )
    assert dict(made.values) == {"date": "2024-03", "precision": "month"}
    assert dict(made.was) == {"date": "2024-05-15", "precision": "day"}


def test_build_widens_was_until_the_record_is_told_apart():
    """id: ADR-0007"""
    analysis = analysis_with(
        event(kind=EventKind.DEADLINE, date="2024-05-15"),
        event(kind=EventKind.PAYMENT, date="2024-05-15"),
    )
    with pytest.raises(CorrectionError, match="--pick"):
        build_correction(
            analysis,
            record="event",
            action="amend",
            source_file=BODY,
            quote=QUOTE,
            values={"date": "2024-03-15"},
        )
    made = build_correction(
        analysis,
        record="event",
        action="amend",
        source_file=BODY,
        quote=QUOTE,
        values={"date": "2024-03-15"},
        pick=2,
    )
    assert made.was["kind"] == "payment"
    assert review.apply(analysis, [made]).outcomes[0].index == 1


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"date": "15.03.2024"}, "not an ISO date"),
        ({"kind": "litigation"}, "not one of"),
        ({"colour": "red"}, "cannot set colour"),
        ({"description": ""}, "cannot be empty"),
        ({"amount": "lots"}, "not a number"),
    ],
)
def test_build_refuses_values_review_could_not_use(values, message):
    """id: ADR-0007"""
    with pytest.raises(CorrectionError, match=message):
        build_correction(
            analysis_with(event()),
            record="event",
            action="amend",
            source_file=BODY,
            quote=QUOTE,
            values=values,
        )


def test_build_refuses_a_quote_no_record_cites_and_a_no_op():
    """id: ADR-0007"""
    analysis = analysis_with(event(date="2024-05-15"))
    with pytest.raises(CorrectionError, match="No event cites"):
        build_correction(
            analysis, record="event", action="hide", source_file=BODY, quote="nope"
        )
    with pytest.raises(CorrectionError, match="already says"):
        build_correction(
            analysis,
            record="event",
            action="amend",
            source_file=BODY,
            quote=QUOTE,
            values={"date": "2024-05-15"},
        )


def test_build_refuses_an_added_quote_that_is_not_verbatim_in_the_file():
    """id: ADR-0007"""
    analysis = analysis_with()
    sources = {BODY: "Bitte zahlen Sie bis 15.03.2024."}
    with pytest.raises(CorrectionError, match="word for word"):
        build_correction(
            analysis,
            record="event",
            action="add",
            source_file=BODY,
            quote="zahlen bis 15.03",
            values={"kind": "payment", "description": "Payment due"},
            sources=sources,
        )
    made = build_correction(
        analysis,
        record="event",
        action="add",
        source_file=BODY,
        quote="zahlen Sie bis 15.03.2024",
        values={"kind": "payment", "description": "Payment due", "date": "2024-03-15"},
        sources=sources,
    )
    assert made.action == "add"


def test_build_refuses_to_amend_a_participant_or_a_header_participant():
    """id: ADR-0007"""
    header = Participant("Anna", "anna@example.test", "sender", provenance="headers")
    analysis = analysis_with(participants=[header])
    with pytest.raises(CorrectionError, match="only be hidden"):
        build_correction(
            analysis,
            record="participant",
            action="amend",
            source_file=BODY,
            quote=QUOTE,
            values={"name": "Bob"},
        )
    with pytest.raises(CorrectionError, match="envelope"):
        build_correction(analysis, record="participant", action="hide", position=0)


# ---------------------------------------------------------------------------
# Readers: what shows records reads them reviewed
# ---------------------------------------------------------------------------


def test_render_hides_a_hidden_record_and_marks_an_amended_one():
    """id: ADR-0007"""
    analysis = analysis_with(
        event(quote="first", description="Kept and amended", date="2024-05-15"),
        event(description="Should not exist"),
    )
    shown = review.apply(
        analysis,
        [
            Correction(
                "event",
                BODY,
                "first",
                "amend",
                {"date": "2024-03-15"},
                {"date": "2024-05-15"},
            ),
            hide(),
        ],
    ).analysis
    text = render_email_summary(shown, include_unverified=True)
    assert "Should not exist" not in text
    assert "Kept and amended" in text
    assert "*amended by review* (was: date `2024-05-15`)" in text
    timeline = render_master_timeline([shown], include_unverified=True)
    assert "Should not exist" not in timeline
    assert "2024-03-15" in timeline


def test_a_hidden_record_stays_hidden_after_summarize_force(
    tmp_path, settings_for, monkeypatch
):
    """id: ADR-0007"""
    unit_dir = unit(tmp_path, UNIT, events=[event(description="Should not exist")])
    corrections.add(unit_dir, hide(was={"kind": "statement"}))
    model_says = {
        "language": "en",
        "gist": "Re-analysed.",
        "participants": [],
        "events": [
            {
                "date": "2024-03-01",
                "precision": "day",
                "kind": "statement",
                "subtype": "",
                "description": "Should not exist",
                "actors": [],
                "source": {"file": BODY, "quote": QUOTE},
                "confidence": 0.9,
            }
        ],
        "action_items": [],
    }
    patch_provider(monkeypatch, FakeProvider(structured=lambda prompt: model_says))

    settings = settings_for(tmp_path, force=True)
    process_mailbox_timeline(settings)

    stored = store.load(unit_dir)
    assert stored.gist == "Re-analysed."
    assert [e.description for e in stored.events] == ["Should not exist"]
    assert stored.events[0].review == ""
    summary = (unit_dir / "unit_summary.md").read_text(encoding="utf-8")
    assert "Should not exist" not in summary
    assert not any(
        "Should not exist" in path.read_text(encoding="utf-8")
        for path in (tmp_path / "timeline").glob("*.md")
    )

    render_mailbox(settings)
    assert "Should not exist" not in (unit_dir / "unit_summary.md").read_text(
        encoding="utf-8"
    )


def test_the_workshop_unit_view_shows_the_reviewed_records(tmp_path):
    """id: ADR-0007"""
    unit_dir = unit(tmp_path, UNIT, events=[event(date="2024-05-15")], subject="s")
    corrections.add(unit_dir, amend(date="2024-03-15", was={"date": "2024-05-15"}))
    payload = unit_detail(tmp_path, UNIT)
    shown = payload["events"][0]
    assert shown["date"] == "2024-03-15"
    assert shown["review"] == "amended"
    assert shown["review_was"] == {"date": "2024-05-15"}


def test_report_counts_corrections_apart_and_keeps_the_model_figures(tmp_path):
    """id: ADR-0007"""
    unit_dir = unit(
        tmp_path,
        UNIT,
        events=[event(), event(quote="other", verified=False, overlap=0.1)],
    )
    corrections.add(unit_dir, hide())
    corrections.add(
        unit_dir,
        Correction("event", BODY, "missing", "hide"),
    )
    data = report.build_report([unit_dir])
    # The hidden record still counts here: these figures measure the model.
    assert data.grade_counts["verified"] == 1 and data.grade_counts["unsupported"] == 1
    assert data.review_states == {"applied": 1, "dangling": 1}
    assert data.review_records == {"hidden": 1}
    assert report.render_json(data)["review"]["records"]["hidden"] == 1
    assert "records hidden" in report.render_text(data)


def test_correct_cli_writes_lists_and_withdraws(tmp_path, settings_for, capsys):
    """id: ADR-0007"""
    unit_dir = unit(tmp_path, UNIT, events=[event(date="2024-05-15")])
    settings = settings_for(tmp_path)
    before = store.analysis_path(unit_dir).read_bytes()

    def run(**kwargs):
        defaults = dict(
            unit=UNIT,
            record="event",
            source_file=BODY,
            quote=QUOTE,
            assignments=None,
            hide=False,
            add=False,
            pick=None,
            reason="",
            list=False,
            withdraw=None,
        )
        run_correct(settings, argparse.Namespace(**{**defaults, **kwargs}))
        return capsys.readouterr().out

    out = run(assignments=["date=2024-03-15"], reason="OCR read 03 as 05")
    assert "Correction 1" in out and "(applied)" in out
    assert store.analysis_path(unit_dir).read_bytes() == before
    listed = run(list=True)
    assert re.search(r"1\s+applied\s+event\s+amend date=2024-03-15", listed)
    assert "OCR read 03 as 05" in listed
    assert "Withdrew correction 1" in run(withdraw=1)
    assert "withdrawn" in run(list=True)
    assert "No event cites" in run(quote="not there", hide=True)
    assert (
        describe_outcomes(unit_dir, store.load(unit_dir))[0].split()[1] == "withdrawn"
    )


# ---------------------------------------------------------------------------
# The index (version 12)
# ---------------------------------------------------------------------------


def _indexed(tmp_path):
    stats = build_index(ArchiveStorage(tmp_path))
    return stats, sqlite3.connect(index_path(tmp_path))


def test_a_hidden_record_is_in_the_index_flagged_and_out_of_every_default_view(
    tmp_path,
):
    """id: ADR-0007"""
    unit_dir = unit(
        tmp_path,
        UNIT,
        events=[
            event(description="Real one", quote="first"),
            event(description="Should not exist"),
        ],
    )
    corrections.add(unit_dir, hide())
    stats, conn = _indexed(tmp_path)

    assert [r[0] for r in conn.execute("SELECT description FROM events")] == [
        "Real one"
    ]
    assert conn.execute(
        "SELECT description, review FROM all_events WHERE review = 'hidden'"
    ).fetchall() == [("Should not exist", "hidden")]
    assert conn.execute("SELECT state FROM corrections").fetchall() == [("applied",)]
    assert stats.events == 1 and stats.hidden == 1
    assert "review: 1 correction(s) — 1 applied" in format_stats(
        stats, index_path(tmp_path)
    )

    found = ask(tmp_path, text="Should not exist")
    assert found.matched_events == 0
    everything = ask(tmp_path, kinds=("statement",))
    assert [h.description for u in everything.units for h in u.events] == ["Real one"]
    assert any("--include-hidden" in note for note in everything.notes)
    shown = ask(tmp_path, kinds=("statement",), include_hidden=True)
    hits = {h.description: h for u in shown.units for h in u.events}
    assert hits["Should not exist"].review == "hidden"
    assert "hidden by review" in render_text(
        shown, QuerySpec(kinds=("statement",), include_hidden=True)
    )


def test_an_amended_record_is_indexed_with_what_it_replaced(tmp_path):
    """id: ADR-0007"""
    unit_dir = unit(tmp_path, UNIT, events=[event(date="2024-05-15")])
    corrections.add(unit_dir, amend(date="2024-03-15", was={"date": "2024-05-15"}))
    _stats, conn = _indexed(tmp_path)
    date, review_mark, was = conn.execute(
        "SELECT date, review, review_was FROM events"
    ).fetchone()
    assert (date, review_mark, json.loads(was)) == (
        "2024-03-15",
        "amended",
        {"date": "2024-05-15"},
    )
    result = ask(tmp_path, since="2024-03-01", until="2024-03-31")
    hit = result.units[0].events[0]
    assert hit.review_was == {"date": "2024-05-15"}
    assert "amended by review (was: date 2024-05-15)" in render_text(
        result, QuerySpec(since="2024-03-01", until="2024-03-31")
    )
    assert (
        render_json(result, QuerySpec())["units"][0]["records"][0]["review"]
        == "amended"
    )


def test_a_correction_whose_quote_is_gone_is_dangling_and_listed(tmp_path):
    """id: ADR-0007"""
    unit_dir = unit(tmp_path, UNIT, events=[event()])
    corrections.add(unit_dir, hide(quote="a sentence a re-analysis no longer cites"))
    stats, conn = _indexed(tmp_path)
    assert conn.execute("SELECT state, record_id FROM corrections").fetchall() == [
        ("dangling", None)
    ]
    assert "1 dangling" in format_stats(stats, index_path(tmp_path))
    rows = corrections_listing(conn)
    assert [(r.path, r.number, r.state) for r in rows] == [(UNIT, 1, "dangling")]
    assert "dangling" in render_corrections_text(rows)


def test_a_changed_correction_is_listed_for_re_check(tmp_path):
    """id: ADR-0007"""
    unit_dir = unit(tmp_path, UNIT, events=[event(date="2024-07-01")])
    corrections.add(unit_dir, amend(date="2024-03-15", was={"date": "2024-05-15"}))
    stats, _conn = _indexed(tmp_path)
    assert stats.recheck == [f"{UNIT} #1"]
    assert f"re-check: {UNIT} #1" in format_stats(stats, index_path(tmp_path))


def test_a_hidden_obligation_is_not_unanswered(tmp_path):
    """id: ADR-0007"""
    unit_dir = unit(
        tmp_path, UNIT, events=[event(kind=EventKind.REQUEST, description="Send it")]
    )
    build_index(ArchiveStorage(tmp_path))
    assert ask(tmp_path, unanswered=True).matched_events == 1
    corrections.add(unit_dir, hide(was={"kind": "request"}))
    build_index(ArchiveStorage(tmp_path))
    assert ask(tmp_path, unanswered=True).matched_events == 0


def test_a_hand_edited_sidecar_marks_its_document_and_its_records(tmp_path):
    """id: ADR-0007"""
    unit_dir = unit(tmp_path, UNIT, events=[])
    (unit_dir / "report.pdf").write_bytes(b"%PDF-1.4")
    (unit_dir / "report.pdf.md").write_text("zahlbar bis 15.05.2024", encoding="utf-8")
    (unit_dir / ".sidecars.json").write_text(
        render_manifest(
            {
                "report.pdf.md": SidecarRecord(
                    source_file="report.pdf",
                    status="converted",
                    sha256=sidecar_digest(unit_dir / "report.pdf.md"),
                )
            }
        ),
        encoding="utf-8",
    )
    (unit_dir / "report.pdf.md").write_text("zahlbar bis 15.03.2024", encoding="utf-8")
    stored = store.load(unit_dir)
    cited = event(quote="zahlbar bis 15.03.2024", kind=EventKind.PAYMENT)
    store.save(
        unit_dir,
        replace(
            stored,
            events=(
                replace(
                    cited, source=SourceRef("report.pdf.md", "zahlbar bis 15.03.2024")
                ),
            ),
        ),
    )

    stats, conn = _indexed(tmp_path)
    assert conn.execute(
        "SELECT filename FROM documents WHERE edited = 1"
    ).fetchall() == [("report.pdf.md",)]
    assert stats.edited_documents == 1
    hit = ask(tmp_path, kinds=("payment",)).units[0].events[0]
    assert hit.from_edited_text is True
    payload = unit_detail(tmp_path, UNIT)
    assert {f["filename"]: f["edited"] for f in payload["files"]}[
        "report.pdf.md"
    ] is True
    assert payload["events"][0]["from_edited_text"] is True


# ---------------------------------------------------------------------------
# The workshop: POST /api/correct
# ---------------------------------------------------------------------------


def _post(root, path, body):
    from tests.test_serve import _req

    response = dispatch(root, _req("POST", path, body))
    return response.status, json.loads(response.body)


def test_the_workshop_hides_restores_and_corrects_by_position(tmp_path):
    """id: ADR-0007"""
    unit_dir = unit(
        tmp_path,
        UNIT,
        events=[
            event(quote="first", date="2024-05-15"),
            event(description="Should not exist"),
        ],
    )
    build_index(ArchiveStorage(tmp_path))
    before = store.analysis_path(unit_dir).read_bytes()

    status, body = _post(
        tmp_path,
        "/api/correct",
        {"path": UNIT, "record": "event", "position": 1, "action": "hide"},
    )
    assert status == 200 and body["state"] == "applied" and body["number"] == 1
    assert "render" in body["note"]
    detail = unit_detail(tmp_path, UNIT)
    assert [e["review"] for e in detail["events"]] == ["", "hidden"]
    assert detail["corrections"][0]["index"] == 1
    assert (
        ask(tmp_path, text="Should not exist").matched_events == 0
    )  # the index was rebuilt

    status, body = _post(
        tmp_path,
        "/api/correct",
        {
            "path": UNIT,
            "record": "event",
            "position": 0,
            "action": "amend",
            "set": {"date": "2024-03-15"},
        },
    )
    assert status == 200 and body["number"] == 2
    assert unit_detail(tmp_path, UNIT)["events"][0]["date"] == "2024-03-15"

    status, body = _post(tmp_path, "/api/correct", {"path": UNIT, "withdraw": 1})
    assert status == 200 and body["withdrawn"] == 1
    assert [e["review"] for e in unit_detail(tmp_path, UNIT)["events"]] == [
        "amended",
        "",
    ]
    assert store.analysis_path(unit_dir).read_bytes() == before


def test_the_workshop_refuses_what_the_command_line_refuses(tmp_path):
    """id: ADR-0007"""
    unit(tmp_path, UNIT, events=[event(date="2024-05-15")])
    assert (
        _post(
            tmp_path,
            "/api/correct",
            {"path": "nope", "record": "event", "position": 0, "action": "hide"},
        )[0]
        == 404
    )
    status, body = _post(
        tmp_path,
        "/api/correct",
        {
            "path": UNIT,
            "record": "event",
            "position": 0,
            "action": "amend",
            "set": {"date": "15.03.2024"},
        },
    )
    assert status == 400 and "ISO date" in body["error"]
    assert (
        _post(
            tmp_path,
            "/api/correct",
            {"path": UNIT, "record": "event", "position": 7, "action": "hide"},
        )[0]
        == 400
    )
    status, body = _post(
        tmp_path,
        "/api/correct",
        {"path": UNIT, "record": "event", "position": 0, "action": "add"},
    )
    assert status == 400 and "--add" in body["error"]
    assert not (tmp_path / UNIT / CORRECTIONS_FILENAME).exists()


# ---------------------------------------------------------------------------
# Who said it (said_by / said_to) and records the model missed (add)
# ---------------------------------------------------------------------------


def test_said_by_replaces_the_speaker_with_evidence_review_everywhere(tmp_path):
    """id: ADR-0007"""
    unit_dir = unit(tmp_path, UNIT, events=[event(kind=EventKind.REQUEST)])
    corrections.add(
        unit_dir,
        Correction(
            "event",
            BODY,
            QUOTE,
            "amend",
            {"said_by": "Clara Klein", "said_to": ["Dora Dorn"]},
        ),
    )
    shown = review.reviewed(unit_dir, store.load(unit_dir))
    assert review.said_overrides(shown.events[0]) == {
        "said_by": "Clara Klein",
        "said_to": ["Dora Dorn"],
    }
    assert shown.events[0].review == "amended"

    _stats, conn = _indexed(tmp_path)
    roles = conn.execute(
        "SELECT role, name, evidence FROM record_roles WHERE role IN ('speaker', 'addressee') ORDER BY role"
    ).fetchall()
    assert roles == [
        ("addressee", "Dora Dorn", "review"),
        ("speaker", "Clara Klein", "review"),
    ]

    render_mailbox(settings_for_root(tmp_path))
    summary = (unit_dir / "unit_summary.md").read_text(encoding="utf-8")
    assert (
        "  - said by: Clara Klein (review)\n  - said to: Dora Dorn (review)\n"
        in summary
    )


def test_an_added_record_reaches_every_view_marked(tmp_path):
    """id: ADR-0007"""
    unit_dir = unit(tmp_path, UNIT, events=[])
    analysis = store.load(unit_dir)
    made = build_correction(
        analysis,
        record="event",
        action="add",
        source_file=BODY,
        quote=QUOTE,
        values={
            "kind": "deadline",
            "description": "Missed by the model",
            "date": "2024-04-01",
        },
        sources={BODY: QUOTE},
    )
    corrections.add(unit_dir, made)

    render_mailbox(settings_for_root(tmp_path))
    assert "*added by review*" in (unit_dir / "unit_summary.md").read_text(
        encoding="utf-8"
    )
    _stats, conn = _indexed(tmp_path)
    assert conn.execute("SELECT description, review FROM events").fetchall() == [
        ("Missed by the model", "added")
    ]
    assert conn.execute("SELECT state FROM corrections").fetchall() == [("applied",)]
    data = report.build_report([unit_dir])
    assert data.review_records == {"added": 1} and data.records_total == 0

    (unit_dir / BODY).write_text("the text was replaced", encoding="utf-8")
    _stats, conn = _indexed(tmp_path)
    assert conn.execute("SELECT count(*) FROM all_events").fetchone()[0] == 0
    assert conn.execute("SELECT state FROM corrections").fetchall() == [("dangling",)]


# ---------------------------------------------------------------------------
# The split, enforced: a reader added later must say which side it is on
# ---------------------------------------------------------------------------

#: Every module that reads ``analysis.json`` through the store, and whether it
#: shows records (reviewed) or writes analysis.json / checks what a model
#: record cites (raw). A new reader fails this test until it is listed here.
READERS = {
    "analysis/pipeline.py": "both",  # writes raw; renders and builds the timeline reviewed
    "analysis/report.py": "reviewed",
    "analysis/correct.py": "raw",  # writes corrections against the model's records
    "archive/annotations.py": "raw",  # whether a model record cites a quote
    "index/build.py": "reviewed",
    "index/unit_view.py": "reviewed",
    "serve/corrections.py": "raw",  # the workshop's writes, as analysis/correct.py
}

_LOAD = re.compile(r"\bstore\.(load|load_quietly|load_all|load_for_update)\(")


def test_every_reader_of_analysis_json_is_on_one_side_of_the_split():
    """id: ADR-0007"""
    root = Path(__file__).resolve().parent.parent / "src" / "email_to_disk"
    readers = {
        str(path.relative_to(root)): path.read_text(encoding="utf-8")
        for path in root.rglob("*.py")
        if path.name != "store.py" and _LOAD.search(path.read_text(encoding="utf-8"))
    }
    assert set(readers) == set(READERS), (
        "list the new reader in READERS, raw or reviewed"
    )
    for name, side in READERS.items():
        if side in ("reviewed", "both"):
            assert "review." in readers[name], (
                f"{name} shows records but never applies review"
            )
