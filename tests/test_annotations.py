"""Off-channel resolution notes: a second class of evidence, never verified.

Keyed on ``(source_file, quote)``, stored in ``annotations.json`` beside the
unit, never mixed into ``analysis.json`` or the event stream.
"""

from __future__ import annotations

import json
import sqlite3

import pytest

from email_to_disk.analysis import store
from email_to_disk.analysis.pipeline import _write_rendered
from email_to_disk.analysis.render import (
    DEFAULT_NEAR_MISS_THRESHOLD,
    format_event,
    render_email_summary,
    render_master_timeline,
)
from email_to_disk.analysis.schema import (
    SCHEMA_VERSION,
    ActionItem,
    EmailAnalysis,
    EventKind,
    SourceRef,
)
from email_to_disk.archive.annotations import (
    SCHEMA_VERSION as ANNOTATIONS_SCHEMA,
    Annotation,
    AnnotationError,
    add,
    find_unit_dir,
    is_dangling,
    load,
    save,
)
from email_to_disk.archive.storage import (
    ANALYSIS_OUTPUT_NAMES,
    ANNOTATIONS_FILENAME,
    PIPELINE_OUTPUT_NAMES,
    ArchiveStorage,
)
from email_to_disk.archive.units import ANNOTATIONS_FILENAME as UNITS_NAME
from email_to_disk.cli import build_parser, run_annotate
from email_to_disk.index.build import build_index, format_stats
from email_to_disk.index.query_json import render_json
from email_to_disk.index.query_spec import QuerySpec
from email_to_disk.index.query_text import render_text
from email_to_disk.index.schema import INDEX_VERSION, index_path
from tests.test_index_query import ANNA, BODY, ask, event, unit


# ---------------------------------------------------------------------------
# Filename constants
# ---------------------------------------------------------------------------


def test_annotations_filename_is_pipeline_output_not_analysis_output():
    """id: ADR-0007"""
    assert ANNOTATIONS_FILENAME == "annotations.json"
    assert UNITS_NAME == ANNOTATIONS_FILENAME
    assert ANNOTATIONS_FILENAME in PIPELINE_OUTPUT_NAMES
    assert ANNOTATIONS_FILENAME not in ANALYSIS_OUTPUT_NAMES


def test_index_version_is_twenty():
    """id: ADR-0007"""
    assert INDEX_VERSION == 21
    assert ANNOTATIONS_SCHEMA == 2


# ---------------------------------------------------------------------------
# Load / save / add
# ---------------------------------------------------------------------------


def test_round_trip_save_load(tmp_path):
    """id: ADR-0007"""
    d = tmp_path / "2024-01-15_0930_a_1001"
    d.mkdir()
    note = Annotation(
        source_file=BODY,
        quote="the quoted span",
        note="Resolved by telephone.",
        on="2024-08-14",
        medium="phone",
        participants=("Anna",),
        created_at="2024-08-15T10:00:00",
    )

    save(d, [note])
    assert load(d) == [note]


def test_identical_add_is_noop_different_note_appends(tmp_path):
    """id: ADR-0007"""
    d = tmp_path / "2024-01-15_0930_a_1001"
    d.mkdir()
    first = add(
        d,
        source_file=BODY,
        quote="the quoted span",
        note="Resolved by telephone.",
        on="2024-08-14",
        medium="phone",
    )
    again = add(
        d,
        source_file=BODY,
        quote="the quoted span",
        note="Resolved by telephone.",
        on="2024-08-14",
        medium="meeting",
    )
    second = add(
        d,
        source_file=BODY,
        quote="the quoted span",
        note="Also confirmed in person.",
        on="2024-08-14",
    )

    assert again == first
    loaded = load(d)
    assert loaded == [first, second]
    assert "." not in first.created_at.split("T")[-1]


def test_refuse_empty_quote_or_note(tmp_path):
    """id: ADR-0007"""
    d = tmp_path / "2024-01-15_0930_a_1001"
    d.mkdir()
    with pytest.raises(AnnotationError, match="quote"):
        add(d, source_file=BODY, quote="  ", note="Resolved by telephone.")
    with pytest.raises(AnnotationError, match="note"):
        add(d, source_file=BODY, quote="the quoted span", note="")
    assert not (d / ANNOTATIONS_FILENAME).exists()


def test_corrupt_file_load_warns_add_refuses(tmp_path, capsys):
    """id: ADR-0007"""
    d = tmp_path / "2024-01-15_0930_a_1001"
    d.mkdir()
    path = d / ANNOTATIONS_FILENAME
    path.write_text("{ not json", encoding="utf-8")
    before = path.read_bytes()

    assert load(d) == []
    warned = capsys.readouterr().out
    assert "Ignoring" in warned
    assert ANNOTATIONS_FILENAME in warned

    with pytest.raises(AnnotationError):
        add(d, source_file=BODY, quote="the quoted span", note="Resolved by telephone.")
    assert path.read_bytes() == before


def test_wrong_shape_is_corrupt(tmp_path, capsys):
    """id: ADR-0007"""
    d = tmp_path / "2024-01-15_0930_a_1001"
    d.mkdir()
    path = d / ANNOTATIONS_FILENAME
    path.write_text("[]", encoding="utf-8")

    assert load(d) == []
    assert "Ignoring" in capsys.readouterr().out
    with pytest.raises(AnnotationError):
        save(d, [])
    assert path.read_text(encoding="utf-8") == "[]"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def test_annotate_cli_writes_notes_not_analysis(tmp_path, settings_for, capsys):
    """id: ADR-0007"""
    d = unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [ANNA],
        [event(kind=EventKind.REQUEST, description="bitte um Frist")],
    )
    analysis_bytes = (d / "analysis.json").read_bytes()
    args = build_parser().parse_args(
        [
            "annotate",
            d.name,
            "--quote",
            "the quoted span",
            "--note",
            "Resolved by telephone.",
            "--on",
            "2024-08-14",
            "--medium",
            "phone",
            "--with",
            "Anna",
        ]
    )
    run_annotate(settings_for(tmp_path), args)

    out = capsys.readouterr().out
    assert "Noted against" in out
    assert "index" in out
    assert (d / ANNOTATIONS_FILENAME).exists()
    assert (d / "analysis.json").read_bytes() == analysis_bytes
    assert not index_path(tmp_path).exists()
    notes = load(d)
    assert len(notes) == 1
    assert notes[0].quote == "the quoted span"
    assert notes[0].note == "Resolved by telephone."
    assert notes[0].on == "2024-08-14"
    assert notes[0].medium == "phone"
    assert notes[0].participants == ("Anna",)
    assert not is_dangling(d, BODY, "the quoted span")


def test_annotate_cli_warns_when_dangling_and_still_stores(
    tmp_path, settings_for, capsys
):
    """id: ADR-0007"""
    d = unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [ANNA],
        [event(kind=EventKind.REQUEST)],
    )
    args = build_parser().parse_args(
        [
            "annotate",
            d.name,
            "--quote",
            "a span nobody cited",
            "--note",
            "Resolved by telephone.",
        ]
    )
    run_annotate(settings_for(tmp_path), args)

    out = capsys.readouterr().out
    assert "No event or action item" in out
    notes = load(d)
    assert notes[0].quote == "a span nobody cited"
    assert is_dangling(d, BODY, "a span nobody cited")


def test_annotate_cli_prints_error_without_traceback(tmp_path, settings_for, capsys):
    """id: ADR-0007"""
    args = build_parser().parse_args(
        ["annotate", "no_such_unit_here", "--quote", "x", "--note", "y"]
    )
    run_annotate(settings_for(tmp_path), args)
    out = capsys.readouterr().out
    assert "No unit named" in out
    assert "Traceback" not in out


# ---------------------------------------------------------------------------
# Unit resolution
# ---------------------------------------------------------------------------


def test_find_unit_dir_by_folder_name_and_relative_path(tmp_path):
    """id: ADR-0007"""
    nested = tmp_path / "2024-01" / "2024-01-15_0930_a_1001"
    nested.mkdir(parents=True)
    storage = ArchiveStorage(tmp_path)

    assert find_unit_dir(storage, "2024-01-15_0930_a_1001") == nested
    assert find_unit_dir(storage, "2024-01/2024-01-15_0930_a_1001") == nested


def test_find_unit_dir_ambiguous_and_missing(tmp_path):
    """id: ADR-0007"""
    (tmp_path / "2024-01" / "shared_name_x").mkdir(parents=True)
    (tmp_path / "2024-02" / "shared_name_x").mkdir(parents=True)
    storage = ArchiveStorage(tmp_path)

    with pytest.raises(AnnotationError, match="2 units"):
        find_unit_dir(storage, "shared_name_x")
    picked = find_unit_dir(storage, "2024-02/shared_name_x")
    assert picked == tmp_path / "2024-02" / "shared_name_x"
    with pytest.raises(AnnotationError, match="No unit named"):
        find_unit_dir(storage, "does_not_exist")
    with pytest.raises(AnnotationError, match="No unit at"):
        find_unit_dir(storage, "2024-01/missing_unit_y")


def _index_listing(root, *paths):
    """An index file whose ``units`` table lists ``paths``, as ``corpus index`` writes them."""
    conn = sqlite3.connect(index_path(root))
    conn.execute(
        "CREATE TABLE units (id INTEGER PRIMARY KEY, path TEXT NOT NULL UNIQUE)"
    )
    conn.executemany("INSERT INTO units (path) VALUES (?)", [(p,) for p in paths])
    conn.execute(f"PRAGMA user_version = {INDEX_VERSION}")
    conn.commit()
    conn.close()


def _no_walk(*_args, **_kwargs):
    raise AssertionError("find_unit_dir listed every unit folder")


def test_find_unit_dir_by_relative_path_lists_no_folders(tmp_path, monkeypatch):
    """id: ADR-0007"""
    nested = tmp_path / "acct" / "2024-01" / "2024-01-15_0930_a_1001"
    nested.mkdir(parents=True)
    storage = ArchiveStorage(tmp_path)
    monkeypatch.setattr(storage, "list_unit_dirs", _no_walk)

    assert find_unit_dir(storage, "acct/2024-01/2024-01-15_0930_a_1001") == nested
    with pytest.raises(AnnotationError, match="No unit at"):
        find_unit_dir(storage, "acct/2024-01/../2024-01/2024-01-15_0930_a_1001")
    with pytest.raises(AnnotationError, match="No unit at"):
        find_unit_dir(storage, "acct/2024-01/2024-01-15_0930_a_1001/attachments")


def test_find_unit_dir_by_name_reads_the_index_and_lists_no_folders(
    tmp_path, monkeypatch
):
    """id: ADR-0007"""
    nested = tmp_path / "2024-01" / "2024-01-15_0930_a_1001"
    nested.mkdir(parents=True)
    (tmp_path / "2024-01" / "2024-01-15_0930_a_1002").mkdir()
    _index_listing(
        tmp_path, "2024-01/2024-01-15_0930_a_1001", "2024-01/2024-01-15_0930_a_1002"
    )
    storage = ArchiveStorage(tmp_path)
    monkeypatch.setattr(storage, "list_unit_dirs", _no_walk)

    assert find_unit_dir(storage, "2024-01-15_0930_a_1001") == nested


def test_find_unit_dir_lists_folders_when_the_index_is_behind(tmp_path):
    """id: ADR-0007"""
    moved = tmp_path / "2024-02" / "2024-01-15_0930_a_1001"
    moved.mkdir(parents=True)
    added = tmp_path / "2024-03" / "2024-03-01_1200_b_2001"
    added.mkdir(parents=True)
    (tmp_path / "2024-04" / "shared_name_x").mkdir(parents=True)
    (tmp_path / "2024-05" / "shared_name_x").mkdir(parents=True)
    _index_listing(tmp_path, "2024-01/2024-01-15_0930_a_1001", "2024-04/shared_name_x")
    storage = ArchiveStorage(tmp_path)

    assert find_unit_dir(storage, "2024-01-15_0930_a_1001") == moved
    assert find_unit_dir(storage, "2024-03-01_1200_b_2001") == added
    with pytest.raises(AnnotationError, match="No unit named"):
        find_unit_dir(storage, "shared%name_x")


# ---------------------------------------------------------------------------
# query --unanswered
# ---------------------------------------------------------------------------


def test_unanswered_excludes_a_matching_quote_not_a_different_one(tmp_path):
    """id: ADR-0007"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [ANNA],
        [event(kind=EventKind.REQUEST, description="bitte um Frist")],
    )
    other = unit(
        tmp_path,
        "2024-01-16_0930_b_1002",
        [ANNA],
        [
            event(
                kind=EventKind.REQUEST,
                description="still open",
                quote="a different span",
            )
        ],
        date="2024-01-16T09:30:00",
    )
    (other / BODY).write_text("a different span", encoding="utf-8")
    add(
        tmp_path / "2024-01-15_0930_a_1001",
        source_file=BODY,
        quote="the quoted span",
        note="Resolved by telephone.",
        on="2024-08-14",
        medium="phone",
        # Decided 16 November: a note closes its obligation only when it says how.
        outcome="responded",
    )
    add(
        tmp_path / "2024-01-16_0930_b_1002",
        source_file=BODY,
        quote="not this obligation",
        note="A dangling note closes nothing.",
    )
    build_index(ArchiveStorage(tmp_path))

    spec = QuerySpec(unanswered=True)
    result = ask(tmp_path, unanswered=True)
    printed = render_text(result, spec)
    payload = render_json(result, spec)

    assert [e.description for u in result.units for e in u.events] == ["still open"]
    assert result.off_channel == 1
    assert any("off-channel note" in note for note in result.notes)
    assert "off-channel note" in printed
    assert payload["off_channel"] == 1


def test_action_items_stay_out_of_unanswered(tmp_path):
    """Leave-alone: --unanswered is still events of obligation kinds only.

    id: ADR-0007
    """
    d = tmp_path / "2024-01-15_0930_a_1001"
    d.mkdir()
    (d / BODY).write_text("the quoted span", encoding="utf-8")
    (d / "unit_metadata.json").write_text(
        json.dumps(
            {"kind": "mail", "subject": "a subject", "date": "2024-01-15T09:30:00"}
        ),
        encoding="utf-8",
    )
    store.save(
        d,
        EmailAnalysis(
            schema_version=SCHEMA_VERSION,
            message_uid="1001",
            sent_at="2024-01-15T09:30:00",
            subject="a subject",
            language="German",
            participants=(ANNA,),
            gist="a gist",
            events=(),
            action_items=(
                ActionItem(
                    description="call them",
                    owner="Anna",
                    due="2024-08-01",
                    source=SourceRef(file=BODY, quote="the quoted span"),
                ),
            ),
            model="gemma4:12b",
            generated_at="2024-02-01T00:00:00+00:00",
        ),
    )
    add(d, source_file=BODY, quote="the quoted span", note="Done by phone.")
    build_index(ArchiveStorage(tmp_path))

    result = ask(tmp_path, unanswered=True)
    assert result.matched_events == 0
    assert result.off_channel == 0


# ---------------------------------------------------------------------------
# Render
# ---------------------------------------------------------------------------


def _analysis_with(*events, action_items=(), strategy="structured") -> EmailAnalysis:
    return EmailAnalysis(
        schema_version=SCHEMA_VERSION,
        message_uid="1001",
        sent_at="2024-01-15T09:30:00",
        subject="a subject",
        language="German",
        participants=(ANNA,),
        gist="a gist",
        events=tuple(events),
        action_items=tuple(action_items),
        model="gemma4:12b",
        generated_at="2024-02-01T00:00:00+00:00",
        strategy=strategy,
        folder="2024-01-15_0930_a_1001",
    )


def test_render_caption_and_dangling_section():
    """id: ADR-0007"""
    shown = event(kind=EventKind.REQUEST, description="bitte um Frist")
    hidden_item = ActionItem(
        description="call them",
        owner="Anna",
        due=None,
        source=SourceRef(file=BODY, quote="some other span"),
    )
    notes = (
        Annotation(
            source_file=BODY,
            quote="the quoted span",
            note="Resolved by telephone.",
            on="2024-08-14",
            medium="phone",
            participants=("Anna",),
        ),
        Annotation(
            source_file=BODY,
            quote="nobody cited this",
            note="A leftover.",
            medium="letter",
        ),
    )
    analysis = _analysis_with(shown, action_items=(hidden_item,))
    caption = format_event(shown, annotations=notes)
    rendered = render_email_summary(analysis, annotations=notes)

    assert "human" in caption and "off-channel" in caption
    assert "phone" in caption and "2024-08-14" in caption
    assert "Anna" in caption
    assert "Resolved by telephone." in caption
    assert "human" in rendered and "off-channel" in rendered
    assert "## Off-channel notes" in rendered
    assert "A leftover." in rendered
    assert "nobody cited this" in rendered
    # Timeline is left alone this wave: it does not take annotations.
    assert "off-channel" not in render_master_timeline([analysis])


def test_prose_summary_stays_verbatim_with_annotations():
    """id: ADR-0007"""
    analysis = _analysis_with(strategy="prose")
    notes = (
        Annotation(
            source_file=BODY, quote="the quoted span", note="Resolved by telephone."
        ),
    )
    assert render_email_summary(analysis, annotations=notes) == analysis.gist


# ---------------------------------------------------------------------------
# Summarize/render must not delete the notes
# ---------------------------------------------------------------------------


def test_write_rendered_and_store_save_leave_annotations(tmp_path):
    """id: ADR-0007"""
    d = unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [ANNA],
        [event(kind=EventKind.REQUEST)],
    )
    add(d, source_file=BODY, quote="the quoted span", note="Resolved by telephone.")
    before = (d / ANNOTATIONS_FILENAME).read_bytes()
    analysis = store.load(d, upgrade_in_place=False)

    store.save(d, analysis)
    assert (d / ANNOTATIONS_FILENAME).read_bytes() == before

    _write_rendered(
        d,
        analysis,
        include_unverified=False,
        near_miss_threshold=DEFAULT_NEAR_MISS_THRESHOLD,
        zone="Europe/Berlin",
    )
    assert (d / ANNOTATIONS_FILENAME).read_bytes() == before
    summary = (d / "unit_summary.md").read_text(encoding="utf-8")
    assert "off-channel" in summary


# ---------------------------------------------------------------------------
# Index
# ---------------------------------------------------------------------------


def test_index_warns_and_skips_unreadable_annotations(tmp_path, capsys):
    """id: ADR-0007"""
    d = unit(tmp_path, "2024-01-15_0930_a_1001", [ANNA], [event()])
    (d / ANNOTATIONS_FILENAME).write_text("{ not json", encoding="utf-8")
    stats = build_index(ArchiveStorage(tmp_path))
    out = capsys.readouterr().out

    assert stats.annotations == 0
    assert "Ignoring" in out
    printed = format_stats(stats, index_path(tmp_path))
    assert "annotations" in printed
