"""Where a sentence came from, in query and the workshop (feature 42 §6).

A record whose quote lies in a machine transcript says so beside "from
hand-corrected text": in the unit view's and the timeline's JSON, in the
query's text output and in the workshop's JavaScript. A passage found by
``--text`` carries its own mark, and a transcript's passage the manifest
flags is marked as possibly not speech.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from email_to_disk.acquire.chat.importer import run_chat_import
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.index.query import search
from email_to_disk.index.query_command import open_index
from email_to_disk.index.query_spec import QuerySpec
from email_to_disk.index.query_text import render_text
from email_to_disk.index.timeline import timeline_window
from email_to_disk.index.unit_view import unit_detail
from email_to_disk.serve.http import STATIC_DIR
from tests.fixtures.chat import (
    WHATSAPP_VOICE_FILE,
    whatsapp_voice_note,
    write_chat_export,
)
from tests.test_passages import SAID, indexed, needs_fts, sidecar
from tests.test_index_record_roles import event, item, mail, save

_RUN = """
const c = await import(process.argv[1]);
const cases = JSON.parse(process.argv[2]);
const out = {};
for (const [name, [fn, args]] of Object.entries(cases)) out[name] = c[fn](...args);
console.log(JSON.stringify(out));
"""


def _js(module: str, cases: dict) -> dict:
    node = shutil.which("node")
    if node is None:
        pytest.skip(
            "node is not installed; the workshop is checked in a browser instead"
        )
    done = subprocess.run(
        [
            node,
            "--input-type=module",
            "-e",
            _RUN,
            (STATIC_DIR / module).as_uri(),
            json.dumps(cases),
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _voice_archive(
    tmp_path: Path, settings_for, *, suspect: tuple[str, ...] = ()
) -> tuple[Path, Path, str]:
    root = tmp_path / "box"
    run_chat_import(
        settings_for(root),
        write_chat_export(tmp_path / "export" / "voice", whatsapp_voice_note()),
    )
    [unit] = ArchiveStorage(root).list_unit_dirs()
    name = sidecar(
        unit, WHATSAPP_VOICE_FILE, f"{SAID}.\n", transcribed=True, suspect=suspect
    )
    save(unit, events=[event(SAID, file=name)])
    return root, unit, name


def _plain_archive(tmp_path: Path) -> Path:
    unit = mail(tmp_path, "2018-06-08_0900_plain_0001", body="Die Miete ist da.\n")
    save(unit, events=[event("Die Miete ist da")])
    return tmp_path


def test_the_unit_view_marks_a_record_read_from_a_transcript(tmp_path, settings_for):
    """id: ADR-0008"""
    root, unit, _ = _voice_archive(tmp_path, settings_for)
    indexed(root)

    [record] = unit_detail(root, ArchiveStorage(root).relative_to_root(unit))["events"]

    assert record["from_transcript"] is True
    assert record["from_edited_text"] is False


def test_the_unit_view_marks_an_action_item_read_from_a_transcript(
    tmp_path, settings_for
):
    """id: ADR-0014"""
    root, unit, name = _voice_archive(tmp_path, settings_for)
    save(unit, events=[event(SAID, file=name)], items=[item(SAID, file=name)])
    indexed(root)

    detail = unit_detail(root, ArchiveStorage(root).relative_to_root(unit))
    [action] = detail["action_items"]

    assert action["from_transcript"] is True
    assert action["from_edited_text"] is False


def test_the_unit_view_does_not_mark_a_record_of_a_mail_body(tmp_path):
    """id: ADR-0008"""
    root = _plain_archive(tmp_path)
    indexed(root)

    [record] = unit_detail(root, "2018-06-08_0900_plain_0001")["events"]

    assert record["from_transcript"] is False


def test_the_timeline_marks_a_record_read_from_a_transcript(tmp_path, settings_for):
    """id: ADR-0008"""
    root, _, _ = _voice_archive(tmp_path, settings_for)
    indexed(root)

    window = timeline_window(root)
    records = [
        r for month in [*window["months"], window["undated"]] for r in month["records"]
    ]

    assert [r["from_transcript"] for r in records] == [True]


def test_query_text_marks_a_transcript_record_and_each_passage_of_one(
    tmp_path, settings_for
):
    """id: ADR-0008"""
    root, _, _ = _voice_archive(tmp_path, settings_for, suspect=(SAID,))
    needs_fts(indexed(root))
    conn = open_index(root)
    try:
        spec = QuerySpec(text="Unterlagen morgen")
        text = render_text(search(conn, spec), spec)
    finally:
        conn.close()

    lines = text.split("\n")
    [passage] = [i for i, line in enumerate(lines) if line.startswith("  » ")]
    # The record's own marks line, and the passage's mark under its line.
    assert any(
        "from a transcript" in line and "»" not in line for line in lines[:passage]
    )
    assert (
        "from a transcript" in lines[passage]
        and "possibly not speech" in lines[passage]
    )


def test_a_passage_of_a_transcript_not_flagged_is_not_marked_possibly_not_speech(
    tmp_path, settings_for
):
    """id: ADR-0008"""
    root, _, _ = _voice_archive(tmp_path, settings_for)
    needs_fts(indexed(root))
    conn = open_index(root)
    try:
        spec = QuerySpec(text="Unterlagen morgen")
        text = render_text(search(conn, spec), spec)
    finally:
        conn.close()

    [line] = [line for line in text.split("\n") if line.startswith("  » ")]
    assert "from a transcript" in line and "possibly not speech" not in line


def test_a_passage_of_a_mail_body_carries_no_transcript_mark(tmp_path):
    """id: ADR-0008"""
    root = _plain_archive(tmp_path)
    needs_fts(indexed(root))
    conn = open_index(root)
    try:
        spec = QuerySpec(text="Miete")
        text = render_text(search(conn, spec), spec)
    finally:
        conn.close()

    assert "from a transcript" not in text.replace("from a transcript flagged", "")


def test_the_workshop_badges_say_from_a_transcript_beside_hand_corrected_text():
    """id: ADR-0008"""
    out = _js(
        "corrections.js",
        {
            "both": [
                "reviewBadges",
                [{"from_transcript": True, "from_edited_text": True}],
            ],
            "neither": ["reviewBadges", [{}]],
        },
    )

    assert (
        "from a transcript" in out["both"] and "from hand-corrected text" in out["both"]
    )
    assert out["neither"] == ""


def test_a_query_hit_passage_gets_its_own_badge_in_the_workshop():
    """id: ADR-0008"""
    hit = {
        "passages": [
            {
                "snippet": "Hallo",
                "file": "a.ogg.md",
                "from_transcript": True,
                "suspect": True,
                "roles": {},
            }
        ]
    }
    plain = {"passages": [{"snippet": "Hallo", "file": "a.md", "roles": {}}]}

    out = _js(
        "query.js",
        {"marked": ["passageWho", [hit]], "plain": ["passageWho", [plain]]},
    )

    assert (
        "from a transcript" in out["marked"] and "possibly not speech" in out["marked"]
    )
    assert (
        "from a transcript" not in out["plain"]
        and "possibly not speech" not in out["plain"]
    )


def test_the_workshop_record_lists_carry_the_review_badges():
    """id: ADR-0008"""
    record = {
        "kind": "event",
        "description": "Unterlagen",
        "quote": "Ich bringe die Unterlagen morgen vorbei",
        "from_transcript": True,
        # The key the query's JSON uses; the unit view and timeline say from_edited_text.
        "from_hand_corrected_text": True,
        "date": "2024-01-15",
    }
    hit = {"path": "u1", "records": [record]}
    shown = _js(
        "query.js",
        {
            "records": ["renderRecordHits", [[hit], True]],
            "matched": ["matchedRecords", [hit]],
            "plain": [
                "renderRecordHits",
                [
                    [
                        {
                            "path": "u2",
                            "records": [{"kind": "event", "description": "x"}],
                        }
                    ],
                    True,
                ],
            ],
        },
    )
    for name in ("records", "matched"):
        assert "from a transcript" in shown[name], name
        assert "from hand-corrected text" in shown[name], name
    assert "review-line" not in shown["plain"]
