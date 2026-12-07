"""A ZIP sidecar that holds machine-heard speech beside written text (feature 42 §6, M7-3).

Its row has ``transcribed_members``: some of what it says was heard by a
machine, some was written. It is not "a transcript" and not plain text, so a
record citing it is marked as *possibly* from a transcript, everywhere a
transcript's mark is shown, and ``report`` says how many it could not split.
"""

from __future__ import annotations

from email_to_disk.analysis import store
from email_to_disk.analysis.attribution import heard_inside, source_of
from email_to_disk.analysis.pipeline import _derived_in, render_mailbox
from email_to_disk.analysis.render import render_email_summary
from email_to_disk.analysis.report import build_report, render_json, render_text
from email_to_disk.analysis.shards import SHARD_DIRNAME
from email_to_disk.archive.provenance import TranscriptRecord
from email_to_disk.index.query import search
from email_to_disk.index.query_command import open_index
from email_to_disk.index.query_spec import QuerySpec
from email_to_disk.index.query_text import render_text as query_text
from email_to_disk.index.timeline import timeline_window
from email_to_disk.index.unit_view import unit_detail
from tests.test_index_record_roles import event, save
from tests.test_passages import SAID, indexed, mail, needs_fts, sidecar
from tests.test_transcript_marks import _js

MARK = "— may be a machine transcript (audio inside `voices.zip`)"
HEARD = (TranscriptRecord(engine="whisper.cpp", member="voice.ogg"),)


def _zip_unit(root, *, members=HEARD):
    unit = mail(
        root, "2018-06-08_0900_zip_0001", body="Anbei.\n", attachments=("voices.zip",)
    )
    (unit / "voices.zip").write_bytes(b"PK")
    name = sidecar(
        unit, "voices.zip", f"## voice.ogg\n\n{SAID}.\n", transcribed_members=members
    )
    save(unit, events=[event(SAID, file=name)])
    return unit, name


def test_attribution_names_the_third_state_and_leaves_source_of_alone(tmp_path):
    """id: ADR-0007"""
    unit, name = _zip_unit(tmp_path)
    assert heard_inside(unit, name) is True
    assert source_of(unit, name) == ("voices.zip", False)

    plain, plain_name = _zip_unit(tmp_path / "other", members=())
    assert heard_inside(plain, plain_name) is False
    assert heard_inside(unit, "missing.md") is False


def test_the_summary_source_line_says_the_zip_may_be_a_transcript(tmp_path):
    """id: ADR-0007"""
    unit, name = _zip_unit(tmp_path)
    analysis = store.load(unit)

    derived = _derived_in(unit, analysis)
    page = render_email_summary(analysis, derived=derived)

    lines = [line for line in page.split("\n") if line.startswith("  - source: ")]
    assert lines and all(line.endswith(MARK) for line in lines)
    assert "machine transcript of" not in page


def test_render_writes_the_may_be_mark_into_summary_and_shard(tmp_path, settings_for):
    """id: ADR-0007"""
    unit, name = _zip_unit(tmp_path)

    render_mailbox(settings_for(tmp_path))

    shard = (tmp_path / SHARD_DIRNAME / "2018-06.md").read_text(encoding="utf-8")
    for text in ((unit / "unit_summary.md").read_text(encoding="utf-8"), shard):
        lines = [
            line
            for line in text.split("\n")
            if line.startswith("  - source:") and name in line
        ]
        assert lines and all(line.endswith(MARK) for line in lines)


def test_the_unit_view_and_the_timeline_carry_may_be_transcript(tmp_path):
    """id: ADR-0007"""
    unit, name = _zip_unit(tmp_path)
    indexed(tmp_path)

    detail = unit_detail(tmp_path, "2018-06-08_0900_zip_0001")
    [record] = detail["events"]
    assert record["may_be_transcript"] is True and record["from_transcript"] is False
    [file] = [f for f in detail["files"] if f["filename"] == name]
    assert file["may_be_transcript"] is True and file["transcribed"] is False

    window = timeline_window(tmp_path)
    records = [
        r for month in [*window["months"], window["undated"]] for r in month["records"]
    ]
    assert [(r["may_be_transcript"], r["from_transcript"]) for r in records] == [
        (True, False)
    ]


def test_a_record_of_a_zip_without_audio_is_not_marked(tmp_path):
    """id: ADR-0007"""
    unit, name = _zip_unit(tmp_path, members=())
    indexed(tmp_path)

    [record] = unit_detail(tmp_path, "2018-06-08_0900_zip_0001")["events"]
    assert record["may_be_transcript"] is False
    assert "may be a machine transcript" not in render_email_summary(
        store.load(unit), derived=_derived_in(unit, store.load(unit))
    )


def test_query_marks_the_record_and_the_passage_of_such_a_sidecar(tmp_path):
    """id: ADR-0007"""
    _zip_unit(tmp_path)
    needs_fts(indexed(tmp_path))
    conn = open_index(tmp_path)
    try:
        spec = QuerySpec(text="Unterlagen morgen")
        result = search(conn, spec)
        text = query_text(result, spec)
        assert [h.may_be_transcript for u in result.units for h in u.events] == [True]
    finally:
        conn.close()

    lines = text.split("\n")
    [passage] = [i for i, line in enumerate(lines) if line.startswith("  » ")]
    assert "may be from a transcript" in lines[passage]
    assert any(
        "may be from a transcript" in line and "»" not in line
        for line in lines[:passage]
    )
    assert "from a transcript" not in text.replace("may be from a transcript", "")


def test_the_workshop_says_may_be_from_a_transcript():
    """id: ADR-0007"""
    out = _js(
        "corrections.js",
        {
            "record": ["reviewBadges", [{"may_be_transcript": True}]],
            "sure": [
                "reviewBadges",
                [{"from_transcript": True, "may_be_transcript": True}],
            ],
            "passage": ["passageBadges", [{"may_be_transcript": True}]],
        },
    )
    assert "may be from a transcript" in out["record"]
    assert (
        "may be from a transcript" not in out["sure"]
        and "from a transcript" in out["sure"]
    )
    assert "may be from a transcript" in out["passage"]


def test_report_says_the_zip_note_only_when_a_counted_record_cites_such_a_sidecar(
    tmp_path,
):
    """id: ADR-0007"""
    plain = mail(tmp_path, "2018-06-09_0900_body_0002", body="Nur Text.\n")
    save(plain, events=[event("Nur Text")])
    assert "ZIP" not in render_text(build_report([plain]))

    unit, _ = _zip_unit(tmp_path)
    data = build_report([plain, unit])
    text = render_text(data)
    # Still counted as text layer, as the spec says.
    assert data.records_from_text_layer == 2 and data.records_from_transcript == 0
    [note] = [line for line in text.split("\n") if "ZIP" in line]
    assert "1 record" in note and "not split out" in note
    assert render_json(data)["verification"]["records_from_zip_with_audio"] == 1
