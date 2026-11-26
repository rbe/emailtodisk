"""A note says how the obligation ended, and when (module 5; bug 124, RW5).

Decided 16 November: a note closes its obligation only when it states an
outcome, so a note written before the field existed must be able to get one
without being retyped, from the command line and from the workshop. The note's
date was free text; it is now an ISO date on write, while a note already
stored with another date still loads.
"""

from __future__ import annotations

import json
import shutil
import subprocess

import pytest

from email_to_disk.analysis.schema import EventKind
from email_to_disk.archive.annotations import (
    OUTCOMES,
    Annotation,
    AnnotationError,
    add,
    annotations_path,
    load,
    save,
    set_outcome,
)
from email_to_disk.cli import build_parser, run_annotate
from email_to_disk.serve.http import STATIC_DIR, ServeRequest, dispatch
from tests.test_index_query import ANNA, BODY, event, unit

QUOTE = "the quoted span"
UNIT = "2024-01-15_0930_a_1001"


def _unit(tmp_path, nested: str = ""):
    base = tmp_path / nested if nested else tmp_path
    return unit(
        base,
        UNIT,
        [ANNA],
        [event(kind=EventKind.REQUEST, description="bitte um Frist")],
    )


def _cli(tmp_path, settings_for, *argv):
    args = build_parser().parse_args(["annotate", *argv])
    run_annotate(settings_for(tmp_path), args)


def _annotate(root, payload):
    return dispatch(
        root,
        ServeRequest(
            "POST",
            "/api/annotate",
            json.dumps(payload).encode("utf-8"),
            {"Host": "127.0.0.1:8765"},
            "127.0.0.1",
            8765,
        ),
    )


# ---------------------------------------------------------------------------
# The field
# ---------------------------------------------------------------------------


def test_the_vocabulary_is_the_three_decided_words():
    """id: ADR-0008"""
    assert OUTCOMES == ("responded", "fulfilled", "refused")


def test_outcome_round_trips_through_the_file(tmp_path):
    """id: ADR-0008"""
    d = _unit(tmp_path)
    note = Annotation(
        source_file=BODY,
        quote=QUOTE,
        note="Sie haben am Telefon abgelehnt.",
        on="2024-08-14",
        outcome="refused",
        outcome_at="2024-08-15T10:00:00",
        created_at="2024-08-15T10:00:00",
    )
    save(d, [note])

    assert load(d) == [note]
    stored = json.loads(annotations_path(d).read_text(encoding="utf-8"))
    assert stored["annotations"][0]["outcome"] == "refused"


def test_a_note_written_before_the_field_reads_as_not_stated(tmp_path):
    """id: ADR-0008"""
    d = _unit(tmp_path)
    annotations_path(d).write_text(
        json.dumps(
            {
                "schema_version": 1,
                "annotations": [
                    {
                        "source_file": BODY,
                        "quote": QUOTE,
                        "note": "Resolved by telephone.",
                        "on": "2024-08-14",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    (note,) = load(d)
    assert (note.note, note.outcome, note.outcome_at) == (
        "Resolved by telephone.",
        "",
        "",
    )


def test_an_outcome_outside_the_vocabulary_is_refused_on_write(tmp_path):
    """id: ADR-0008"""
    d = _unit(tmp_path)
    with pytest.raises(AnnotationError, match="not an outcome"):
        add(d, source_file=BODY, quote=QUOTE, note="Done.", outcome="answered")
    with pytest.raises(AnnotationError, match="not an outcome"):
        save(
            d,
            [
                Annotation(
                    source_file=BODY, quote=QUOTE, note="Done.", outcome="answered"
                )
            ],
        )
    assert not annotations_path(d).exists()


def test_an_unknown_outcome_in_the_file_loads_as_not_stated_and_blocks_a_write(
    tmp_path, capsys
):
    """A hand edit is never silently dropped: read past with a warning, but a
    write that would rewrite the file without it is refused.

    id: ADR-0008
    """
    d = _unit(tmp_path)
    path = annotations_path(d)
    text = json.dumps(
        {
            "schema_version": 2,
            "annotations": [
                {
                    "source_file": BODY,
                    "quote": QUOTE,
                    "note": "Typed by hand.",
                    "outcome": "done",
                },
                {
                    "source_file": BODY,
                    "quote": QUOTE,
                    "note": "Another.",
                    "outcome": "fulfilled",
                },
            ],
        }
    )
    path.write_text(text, encoding="utf-8")

    notes = load(d)
    assert [(n.note, n.outcome) for n in notes] == [
        ("Typed by hand.", ""),
        ("Another.", "fulfilled"),
    ]
    warned = capsys.readouterr().out
    assert "'done'" in warned and "not stated" in warned

    with pytest.raises(AnnotationError, match="nothing was written"):
        add(d, source_file=BODY, quote=QUOTE, note="New.")
    with pytest.raises(AnnotationError, match="nothing was written"):
        set_outcome(
            d, source_file=BODY, quote=QUOTE, note="Another.", outcome="refused"
        )
    assert path.read_text(encoding="utf-8") == text


# ---------------------------------------------------------------------------
# The date (RW5)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("on", ["2024", "2024-06", "2024-06-03", ""])
def test_an_iso_date_or_none_is_taken(tmp_path, on):
    """id: ADR-0008"""
    d = _unit(tmp_path)
    assert add(d, source_file=BODY, quote=QUOTE, note="Done.", on=on).on == on


@pytest.mark.parametrize(
    "on",
    [
        "05.03.2024",
        "März 2024",
        "2024-02-30",
        "2024-13",
        "2024-06-03T10:00",
        "24-06-03",
        "soon",
    ],
)
def test_any_other_date_is_refused_and_nothing_written(tmp_path, on):
    """id: ADR-0008"""
    d = _unit(tmp_path)
    with pytest.raises(AnnotationError, match="YYYY, YYYY-MM or YYYY-MM-DD"):
        add(d, source_file=BODY, quote=QUOTE, note="Done.", on=on)
    assert not annotations_path(d).exists()


def test_a_stored_note_with_a_bad_date_still_loads_and_survives_a_write(tmp_path):
    """id: ADR-0008"""
    d = _unit(tmp_path)
    annotations_path(d).write_text(
        json.dumps(
            {
                "annotations": [
                    {
                        "source_file": BODY,
                        "quote": QUOTE,
                        "note": "Old.",
                        "on": "Anfang März",
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    assert [n.on for n in load(d)] == ["Anfang März"]
    add(d, source_file=BODY, quote=QUOTE, note="New.", on="2024-03-05")
    assert [n.on for n in load(d)] == ["Anfang März", "2024-03-05"]


# ---------------------------------------------------------------------------
# Setting the outcome on a note already written
# ---------------------------------------------------------------------------


def test_set_outcome_keeps_everything_else_about_the_note(tmp_path):
    """id: ADR-0008"""
    d = _unit(tmp_path)
    original = add(
        d,
        source_file=BODY,
        quote=QUOTE,
        note="Resolved by telephone.",
        on="2024-08-14",
        medium="phone",
        participants=["Anna"],
        created_at="2024-08-15T10:00:00",
    )
    assert original.outcome == ""

    changed = set_outcome(d, source_file=BODY, quote=QUOTE, outcome="fulfilled")

    (stored,) = load(d)
    assert stored == changed
    assert stored.outcome == "fulfilled"
    assert stored.outcome_at
    assert (
        stored.note,
        stored.on,
        stored.medium,
        stored.participants,
        stored.created_at,
    ) == (
        "Resolved by telephone.",
        "2024-08-14",
        "phone",
        ("Anna",),
        "2024-08-15T10:00:00",
    )


def test_set_outcome_refuses_no_note_and_two_notes(tmp_path):
    """id: ADR-0008"""
    d = _unit(tmp_path)
    with pytest.raises(AnnotationError, match="No note against that quote"):
        set_outcome(d, source_file=BODY, quote=QUOTE, outcome="responded")
    add(d, source_file=BODY, quote=QUOTE, note="Called.", on="2024-08-14")
    add(d, source_file=BODY, quote=QUOTE, note="Wrote back.", on="2024-08-20")
    before = annotations_path(d).read_bytes()

    with pytest.raises(AnnotationError, match="2 notes .*2024-08-14, 2024-08-20"):
        set_outcome(d, source_file=BODY, quote=QUOTE, outcome="responded")
    assert annotations_path(d).read_bytes() == before

    set_outcome(d, source_file=BODY, quote=QUOTE, on="2024-08-20", outcome="refused")
    assert [(n.note, n.outcome) for n in load(d)] == [
        ("Called.", ""),
        ("Wrote back.", "refused"),
    ]


def test_adding_the_same_note_with_an_outcome_sets_it_without_a_second_entry(tmp_path):
    """id: ADR-0008"""
    d = _unit(tmp_path)
    add(d, source_file=BODY, quote=QUOTE, note="Called.", on="2024-08-14")
    add(
        d,
        source_file=BODY,
        quote=QUOTE,
        note="Called.",
        on="2024-08-14",
        outcome="responded",
    )
    add(d, source_file=BODY, quote=QUOTE, note="Called.", on="2024-08-14")

    assert [(n.note, n.outcome) for n in load(d)] == [("Called.", "responded")]


# ---------------------------------------------------------------------------
# corpus annotate
# ---------------------------------------------------------------------------


def test_cli_sets_the_outcome_of_an_existing_note_without_retyping_it(
    tmp_path, settings_for, capsys
):
    """id: ADR-0008"""
    d = _unit(tmp_path, nested="2024-01")
    add(
        d, source_file=BODY, quote=QUOTE, note="Resolved by telephone.", on="2024-08-14"
    )
    capsys.readouterr()

    _cli(tmp_path, settings_for, UNIT, "--quote", QUOTE, "--outcome", "fulfilled")

    out = capsys.readouterr().out
    assert [(n.note, n.outcome) for n in load(d)] == [
        ("Resolved by telephone.", "fulfilled")
    ]
    (said,) = [line for line in out.splitlines() if line.startswith("Set the outcome")]
    assert said == f"Set the outcome of the note against 2024-01/{UNIT}."
    assert "Outcome: fulfilled." in out
    # Every path annotate prints is archive-relative, including a warning
    # from reading the unit's analysis to check the quote is cited.
    assert str(tmp_path) not in out


def test_cli_writes_a_new_note_with_its_outcome(tmp_path, settings_for, capsys):
    """id: ADR-0008"""
    d = _unit(tmp_path)
    _cli(
        tmp_path,
        settings_for,
        UNIT,
        "--quote",
        QUOTE,
        "--note",
        "Abgelehnt.",
        "--outcome",
        "refused",
    )

    assert [(n.note, n.outcome) for n in load(d)] == [("Abgelehnt.", "refused")]
    assert "Outcome: refused." in capsys.readouterr().out


def test_cli_says_when_a_new_note_states_no_outcome(tmp_path, settings_for, capsys):
    """id: ADR-0008"""
    _unit(tmp_path)
    _cli(tmp_path, settings_for, UNIT, "--quote", QUOTE, "--note", "Called.")
    assert "Outcome not stated" in capsys.readouterr().out


def test_cli_refuses_a_date_it_cannot_read(tmp_path, settings_for, capsys):
    """id: ADR-0008"""
    d = _unit(tmp_path)
    _cli(
        tmp_path,
        settings_for,
        UNIT,
        "--quote",
        QUOTE,
        "--note",
        "Called.",
        "--on",
        "05.03.2024",
    )

    out = capsys.readouterr().out
    assert "YYYY, YYYY-MM or YYYY-MM-DD" in out
    assert "Traceback" not in out
    assert not annotations_path(d).exists()


def test_cli_outcome_takes_only_the_three_words():
    """id: ADR-0008"""
    with pytest.raises(SystemExit):
        build_parser().parse_args(
            ["annotate", UNIT, "--quote", QUOTE, "--outcome", "answered"]
        )


def test_cli_refuses_with_when_only_setting_an_outcome(tmp_path, settings_for, capsys):
    """A flag that parses and does nothing is the defect that produced --only.

    id: ADR-0008
    """
    d = _unit(tmp_path)
    add(d, source_file=BODY, quote=QUOTE, note="Called.")
    _cli(
        tmp_path,
        settings_for,
        UNIT,
        "--quote",
        QUOTE,
        "--outcome",
        "responded",
        "--with",
        "Anna",
    )

    assert "--with" in capsys.readouterr().out
    assert [(n.outcome, n.participants) for n in load(d)] == [("", ())]


def test_cli_with_neither_note_nor_outcome_says_what_it_needs(
    tmp_path, settings_for, capsys
):
    """id: ADR-0008"""
    _unit(tmp_path)
    _cli(tmp_path, settings_for, UNIT, "--quote", QUOTE)
    assert "--outcome" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# The workshop's note form
# ---------------------------------------------------------------------------


def test_workshop_note_carries_its_outcome(tmp_path):
    """id: ADR-0008"""
    d = _unit(tmp_path)
    response = _annotate(
        tmp_path,
        {
            "path": UNIT,
            "source_file": BODY,
            "quote": QUOTE,
            "note": "Abgelehnt.",
            "outcome": "refused",
        },
    )
    assert response.status == 200, response.body
    assert json.loads(response.body)["outcome"] == "refused"
    assert [(n.note, n.outcome) for n in load(d)] == [("Abgelehnt.", "refused")]


@pytest.mark.parametrize(
    "extra", [{"on": "05.03.2024"}, {"on": "März 2024"}, {"outcome": "answered"}]
)
def test_workshop_refuses_a_bad_date_or_outcome_server_side(tmp_path, extra):
    """The form checks the date too, but the server is the rule.

    id: ADR-0008
    """
    d = _unit(tmp_path)
    response = _annotate(
        tmp_path,
        {"path": UNIT, "source_file": BODY, "quote": QUOTE, "note": "Called.", **extra},
    )
    assert response.status == 400
    assert not annotations_path(d).exists()


def test_workshop_sets_the_outcome_of_the_note_it_shows(tmp_path):
    """id: ADR-0008"""
    d = _unit(tmp_path)
    add(d, source_file=BODY, quote=QUOTE, note="Called.", on="2024-08-14")
    add(d, source_file=BODY, quote=QUOTE, note="Wrote back.", on="2024-08-14")

    response = _annotate(
        tmp_path,
        {
            "set_outcome": True,
            "path": UNIT,
            "source_file": BODY,
            "quote": QUOTE,
            "on": "2024-08-14",
            "note": "Wrote back.",
            "outcome": "responded",
        },
    )
    assert response.status == 200, response.body
    assert [(n.note, n.outcome) for n in load(d)] == [
        ("Called.", ""),
        ("Wrote back.", "responded"),
    ]

    cleared = _annotate(
        tmp_path,
        {
            "set_outcome": True,
            "path": UNIT,
            "source_file": BODY,
            "quote": QUOTE,
            "on": "2024-08-14",
            "note": "Wrote back.",
            "outcome": "",
        },
    )
    assert cleared.status == 200, cleared.body
    assert [n.outcome for n in load(d)] == ["", ""]


def test_the_timeline_hands_the_page_each_notes_outcome(tmp_path):
    """The page can only offer to set an outcome it is told about.

    id: ADR-0008
    """
    from email_to_disk.archive.storage import ArchiveStorage
    from email_to_disk.index.build import build_index
    from email_to_disk.index.timeline import timeline_window

    d = _unit(tmp_path)
    add(d, source_file=BODY, quote=QUOTE, note="Called.", on="2024-08-14")
    add(
        d,
        source_file=BODY,
        quote=QUOTE,
        note="Abgelehnt.",
        on="2024-08-20",
        outcome="refused",
    )
    build_index(ArchiveStorage(tmp_path))

    body = timeline_window(tmp_path, path=UNIT, ordinal=0)
    center = next(r for m in body["months"] for r in m["records"] if r["center"])
    assert sorted((n["note"], n["outcome"]) for n in center["notes"]) == [
        ("Abgelehnt.", "refused"),
        ("Called.", ""),
    ]


_RUN = """
const t = await import(process.argv[1]);
const cases = JSON.parse(process.argv[2]);
const out = {};
for (const [name, [fn, args]] of Object.entries(cases)) out[name] = t[fn](...args);
console.log(JSON.stringify(out));
"""


def _js(cases: dict) -> dict:
    node = shutil.which("node")
    if node is None:
        pytest.skip(
            "node is not installed; timeline.js is checked in a browser instead"
        )
    done = subprocess.run(
        [
            node,
            "--input-type=module",
            "-e",
            _RUN,
            (STATIC_DIR / "timeline.js").as_uri(),
            json.dumps(cases),
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


RECORD = {"path": UNIT, "source_file": BODY, "quote": QUOTE}


def test_the_form_offers_the_outcome_and_checks_the_date():
    """id: ADR-0008"""
    out = _js(
        {
            "form": ["renderNoteForm", [RECORD]],
            "good": ["badNoteDate", ["2024-06"]],
            "empty": ["badNoteDate", [""]],
            "german": ["badNoteDate", ["05.03.2024"]],
            "time": ["badNoteDate", ["2024-06-03T10:00"]],
        }
    )
    form = out["form"]
    assert 'name="outcome"' in form
    for value in ("", *OUTCOMES):
        assert f'<option value="{value}"' in form
    assert "not stated" in form
    assert (out["good"], out["empty"]) == ("", "")
    assert "YYYY-MM-DD" in out["german"] and "YYYY-MM-DD" in out["time"]


def test_a_stored_note_shows_its_outcome_or_says_it_has_none():
    """id: ADR-0008"""
    evil = "<img src=x onerror=alert(1)>"
    out = _js(
        {
            "unstated": [
                "renderNote",
                [{"note": evil, "on": "2024-08-14", "outcome": ""}, RECORD],
            ],
            "refused": [
                "renderNote",
                [
                    {"note": "Abgelehnt.", "on": "2024-08-14", "outcome": "refused"},
                    RECORD,
                ],
            ],
            "older": ["renderNote", [{"note": "Called.", "on": ""}, RECORD]],
        }
    )
    assert "outcome not stated" in out["unstated"]
    assert "<img" not in out["unstated"]
    assert '<option value="refused" selected>' in out["refused"]
    assert "outcome not stated" not in out["refused"]
    # An index that does not carry the outcome cannot say a note lacks one.
    assert "outcome not stated" not in out["older"]
    assert "data-set-outcome" not in out["older"]


def test_an_edge_says_how_it_is_known_and_a_refusal_is_never_shown_as_an_answer():
    """The workshop says what `query --unanswered` says: a candidate closes nothing.

    id: ADR-0008
    """
    edge = {
        "direction": "out",
        "type": "fulfilment",
        "path": UNIT,
        "ordinal": 1,
        "description": "x",
    }
    out = _js(
        {
            "reply": [
                "renderEdge",
                [{**edge, "derivation": "reply-edge", "outcome": "responded"}],
            ],
            "model": [
                "renderEdge",
                [{**edge, "derivation": "model", "outcome": "fulfilled"}],
            ],
            "candidate": [
                "renderEdge",
                [{**edge, "derivation": "heuristic", "outcome": ""}],
            ],
            "refused": [
                "renderEdge",
                [{**edge, "derivation": "model", "outcome": "refused"}],
            ],
        }
    )
    assert "in a reply" in out["reply"] and "fulfilment to" in out["reply"]
    assert "confirmed by relate" in out["model"]
    assert "candidate, not adjudicated" in out["candidate"]
    assert "refused to" in out["refused"] and "fulfilment" not in out["refused"]


def test_the_timeline_hands_the_page_each_edges_outcome(tmp_path):
    """id: ADR-0008"""
    import sqlite3

    from email_to_disk.archive.storage import ArchiveStorage
    from email_to_disk.index.build import build_index
    from email_to_disk.index.timeline import timeline_window

    _unit(tmp_path)
    build_index(ArchiveStorage(tmp_path))
    conn = sqlite3.connect(tmp_path / ".index.sqlite3")
    event_id = conn.execute("SELECT id FROM events").fetchone()[0]
    conn.execute(
        "INSERT INTO relations (from_event, to_event, type, derivation, detail, outcome) "
        "VALUES (?, ?, 'response', 'model', '', 'refused')",
        (event_id, event_id),
    )
    conn.commit()
    conn.close()

    body = timeline_window(tmp_path, path=UNIT, ordinal=0)
    center = next(r for m in body["months"] for r in m["records"] if r["center"])
    assert {edge["outcome"] for edge in center["edges"]} == {"refused"}
