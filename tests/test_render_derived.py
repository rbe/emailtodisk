"""``render`` marks a record whose text is a machine transcript (feature 42 §6).

``render`` is pure: the caller says which cited files are derived, the way it
says who said each record. Without the mapping every renderer is what it was.
"""

from __future__ import annotations

from email_to_disk.analysis import store
from email_to_disk.analysis.pipeline import render_mailbox
from email_to_disk.analysis.render import (
    DerivedFiles,
    format_action_item,
    format_event,
    render_email_summary,
    render_master_timeline,
)
from email_to_disk.analysis.shards import SHARD_DIRNAME
from tests.test_index_record_roles import event, item as an_item, save
from tests.test_passages import BODY, SAID, mail, sidecar

MARK = "— machine transcript of `audio_1.ogg`"


def _unit(root, with_audio: bool = True):
    unit = mail(
        root,
        "2018-06-08_0900_voice_0001",
        body="Anbei.\n",
        attachments=("audio_1.ogg",),
    )
    (unit / "audio_1.ogg").write_bytes(b"OggS")
    name = sidecar(unit, "audio_1.ogg", f"{SAID}.\n", transcribed=with_audio)
    save(
        unit,
        events=[event(SAID, file=name), event("Anbei")],
        items=[an_item(SAID, file=name)],
    )
    return unit, name


def test_the_source_line_of_a_transcript_record_ends_with_the_machine_transcript_mark(
    tmp_path,
):
    """id: ADR-0007"""
    unit, name = _unit(tmp_path)
    analysis = store.load(unit)

    page = render_email_summary(analysis, derived={name: "transcript"})

    marked = [line for line in page.split("\n") if line.startswith("  - source: ")]
    # The transcript's event and its action item, not the body's event.
    assert sum(line.endswith(MARK) for line in marked) == 2
    assert not any(MARK in line for line in marked if BODY in line)
    # Nothing else on the page moves.
    assert page.replace(f" {MARK}", "") == render_email_summary(analysis)


def test_without_a_mapping_every_renderer_is_what_it_was(tmp_path):
    """id: ADR-0007"""
    unit, name = _unit(tmp_path)
    analysis = store.load(unit)
    [record] = [e for e in analysis.events if e.source.file == name]

    assert "machine transcript" not in format_event(record)
    assert format_event(record, transcript_of="") == format_event(record)
    assert render_email_summary(analysis, derived=None) == render_email_summary(
        analysis
    )
    assert render_email_summary(analysis, derived={}) == render_email_summary(analysis)
    assert render_master_timeline(
        [analysis], derived=DerivedFiles()
    ) == render_master_timeline([analysis])
    assert MARK in format_event(record, transcript_of="audio_1.ogg")
    assert MARK in format_action_item(
        analysis.action_items[0], transcript_of="audio_1.ogg"
    )


def test_a_timeline_marks_only_the_units_it_was_told_about(tmp_path):
    """id: ADR-0007"""
    unit, name = _unit(tmp_path)
    analysis = store.load(unit)
    other = store.load(unit)

    held = render_master_timeline(
        [analysis], derived=DerivedFiles([(analysis, {name: "transcript"})])
    )
    elsewhere = render_master_timeline(
        [analysis], derived=DerivedFiles([(other, {name: "transcript"})])
    )

    assert MARK in held
    assert MARK not in elsewhere


def test_render_writes_the_mark_into_the_unit_summary_and_the_shard(
    tmp_path, settings_for
):
    """id: ADR-0007"""
    unit, name = _unit(tmp_path)

    render_mailbox(settings_for(tmp_path))

    summary = (unit / "unit_summary.md").read_text(encoding="utf-8")
    shard = (tmp_path / SHARD_DIRNAME / "2018-06.md").read_text(encoding="utf-8")
    for text in (summary, shard):
        lines = [
            line
            for line in text.split("\n")
            if line.startswith("  - source:") and name in line and SAID in line
        ]
        assert lines and all(line.endswith(MARK) for line in lines)
        assert not any(
            MARK in line
            for line in text.split("\n")
            if BODY in line and "source:" in line
        )


def test_a_sidecar_that_is_not_a_transcript_gets_no_mark(tmp_path, settings_for):
    """id: ADR-0007"""
    unit = mail(
        tmp_path,
        "2018-06-08_0900_pdf_0001",
        body="Anbei.\n",
        attachments=("brief.pdf",),
    )
    (unit / "brief.pdf").write_bytes(b"%PDF")
    name = sidecar(unit, "brief.pdf", "Die Nebenkostenabrechnung liegt bei.\n")
    save(unit, events=[event("Die Nebenkostenabrechnung liegt bei", file=name)])

    render_mailbox(settings_for(tmp_path))

    assert "machine transcript" not in (unit / "unit_summary.md").read_text(
        encoding="utf-8"
    )


def test_a_summarize_after_a_render_keeps_the_mark_in_the_timeline(
    tmp_path, settings_for, monkeypatch
):
    """id: ADR-0007"""
    from email_to_disk.analysis import pipeline

    unit, name = _unit(tmp_path)
    settings = settings_for(tmp_path)
    render_mailbox(settings)

    def no_model(_settings):
        raise AssertionError("a reused analysis opens no model")

    monkeypatch.setattr(pipeline, "create_provider", no_model)
    pipeline.process_mailbox_timeline(settings)

    shard = (tmp_path / SHARD_DIRNAME / "2018-06.md").read_text(encoding="utf-8")
    lines = [
        line
        for line in shard.split("\n")
        if line.startswith("  - source:") and name in line and SAID in line
    ]
    assert lines and all(line.endswith(MARK) for line in lines)
