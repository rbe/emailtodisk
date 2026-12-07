"""The workshop shows who said each record, to whom, about whom and when (feature 40, step 7).

The timeline, the unit view and a query hit read the same two index tables
(``statements``, ``record_roles``), so a record must read the same in all
three: the timeline's records and the unit view's events carry exactly the
fields a query hit's JSON carries. The unit view joins ``analysis.json`` to the
index on the event's ordinal, and only where the indexed row is the same
record: a party read from someone else's record would be a wrong answer, not a
missing one. An index whose tables say nothing leaves every field empty, which
the browser shows as it showed records before they had roles.

Every name in the who-line was written by a stranger. The last tests run
``who.js`` itself (when node is on the machine) on a display name that is
markup, and read what comes out as HTML.
"""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
import subprocess
from dataclasses import replace
from html.parser import HTMLParser
from pathlib import Path

import pytest

from email_to_disk.analysis import store
from email_to_disk.analysis.schema import EventKind
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.index.build import build_index
from email_to_disk.index.query import search
from email_to_disk.index.query_command import open_index
from email_to_disk.index.query_json import render_json
from email_to_disk.index.query_spec import QuerySpec
from email_to_disk.index.schema import index_path
from email_to_disk.index.timeline import timeline_window, unstated
from email_to_disk.index.unit_view import ROLES_STALE_NOTE, unit_detail
from email_to_disk.serve.http import STATIC_DIR, ServeRequest, dispatch
from tests.test_query_roles import (
    ANNA_HEADER,
    FIRST,
    PROMISE,
    RALF_HEADER,
    REPLY,
    REQUEST,
    mail,
)

#: What feature 40 adds to a record, in the names a query hit's JSON uses.
STATED = (
    "roles",
    "said_at",
    "said_at_shown",
    "said_at_original",
    "said_at_precision",
    "said_at_evidence",
    "passed_on_at",
    "location",
    "span_kind",
    "quoted_from",
    "quoted_copy",
    "copy_of",
)

#: A timeline record's fields from before records had roles.
TIMELINE_FIELDS = (
    "path",
    "ordinal",
    "date",
    "kind",
    "subtype",
    "description",
    "verified",
    "subject",
    "source_kind",
    "source_file",
    "quote",
    "center",
    "notes",
    "edges",
    # Feature 41: what a correction did, and whether the text was corrected by hand.
    "review",
    "review_was",
    "from_edited_text",
    # Feature 42: whether the quote is in a machine transcript.
    "from_transcript",
    "may_be_transcript",
    # Bugs 107, 120, 130: what files it in time, and why a date does not.
    "date_filed",
    "known_to",
    "period",
    "date_check",
    "date_problem",
)

ROLES = ("speaker", "signer", "addressee", "passed_on_by", "about")


def thread(root: Path, *, index: bool = True) -> Path:
    """Anna asks Ralf for a contract; he promises it from a UTC server, quoting her.

    The reply's second record is a quoted copy of Anna's request, whose
    original is the first message.
    """
    mail(
        root,
        FIRST,
        sender=ANNA_HEADER,
        to=RALF_HEADER,
        date="Wed, 10 Jan 2024 08:00:00 +0100",
        iso="2024-01-10T08:00:00+01:00",
        message_id="<a@example.test>",
        body=f"Hallo Ralf,\n\n{REQUEST}.\n\nAnna\n",
        records=[(EventKind.REQUEST, REQUEST, "2024-01-31")],
    )
    mail(
        root,
        REPLY,
        sender=RALF_HEADER,
        to=ANNA_HEADER,
        date="Mon, 15 Jan 2024 08:30:00 +0000",
        iso="2024-01-15T08:30:00+00:00",
        message_id="<b@example.test>",
        in_reply_to="<a@example.test>",
        body=(
            f"Hallo Anna,\n\n{PROMISE}.\n\nRalf\n\n"
            "Am 10.01.2024 um 08:00 schrieb Anna Beispiel <anna@example.test>:\n"
            f"> Hallo Ralf,\n>\n> {REQUEST}.\n>\n> Anna\n"
        ),
        records=[
            (EventKind.COMMITMENT, PROMISE, "2024-01-19"),
            (EventKind.REQUEST, REQUEST, "2024-01-31"),
        ],
    )
    if index:
        build_index(ArchiveStorage(root))
    return root


def timeline_records(root: Path, **kwargs) -> dict[tuple[str, int], dict]:
    window = timeline_window(root, **kwargs)
    return {
        (record["path"], record["ordinal"]): record
        for month in [*window["months"], window["undated"]]
        for record in month["records"]
    }


def stated(record: dict) -> dict:
    return {field: record[field] for field in STATED}


def persons(record: dict, role: str) -> list[tuple[str, str]]:
    return [(party["person"], party["evidence"]) for party in record["roles"][role]]


def empty_the_tables(root: Path) -> None:
    """The index as a build before records had roles left it: both tables empty."""
    conn = sqlite3.connect(index_path(root))
    conn.execute("DELETE FROM statements")
    conn.execute("DELETE FROM record_roles")
    conn.commit()
    conn.close()


def drop_the_tables(root: Path) -> None:
    conn = sqlite3.connect(index_path(root))
    conn.execute("DROP TABLE statements")
    conn.execute("DROP TABLE record_roles")
    conn.commit()
    conn.close()


# ---------------------------------------------------------------------------
# The timeline
# ---------------------------------------------------------------------------


def test_a_timeline_record_says_who_said_it_to_whom_and_when(tmp_path):
    """id: ADR-0009"""
    records = timeline_records(thread(tmp_path), month="2024-01")

    request = records[(FIRST, 0)]
    assert request["roles"]["speaker"] == [
        {
            "value": ANNA_HEADER,
            "person": "Anna Beispiel",
            "resolved": True,
            "evidence": "headers",
            "resolution": "address",
            "disputed": False,
            "cue": f"From: {ANNA_HEADER}",
        }
    ]
    assert persons(request, "addressee") == [("Ralf Owner", "headers")]
    assert [role for role in request["roles"]] == list(ROLES)
    assert (request["said_at"], request["said_at_shown"]) == (
        "2024-01-10T08:00:00",
        "2024-01-10 08:00:00",
    )
    assert (request["location"], request["span_kind"], request["copy_of"]) == (
        "quote",
        "own",
        "",
    )

    # The declared zone's clock, and the sender's own where it differs.
    promise = records[(REPLY, 0)]
    assert persons(promise, "speaker") == [("Ralf Owner", "headers")]
    assert (
        promise["said_at_shown"]
        == "2024-01-15 09:30:00 (sent 2024-01-15 08:30:00 +00:00)"
    )

    # Anna's words inside Ralf's reply are hers, to the minute the attribution line states.
    copy = records[(REPLY, 1)]
    assert persons(copy, "speaker") == [("Anna Beispiel", "quoted-header")]
    assert copy["roles"]["addressee"] == []
    assert copy["said_at_shown"] == "2024-01-10 08:00"
    assert (
        copy["span_kind"],
        copy["quoted_copy"],
        copy["copy_of"],
        copy["quoted_from"],
    ) == (
        "quoted",
        True,
        f"{FIRST}#0",
        FIRST,
    )


def test_a_record_reads_the_same_on_the_timeline_as_in_a_query_hit(tmp_path):
    """id: ADR-0009"""
    root = thread(tmp_path)
    spec = QuerySpec(with_quoted_copies=True)
    conn = open_index(root)
    try:
        payload = render_json(search(conn, spec), spec)
    finally:
        conn.close()
    hits = {
        (unit["path"], record["ordinal"]): record
        for unit in payload["units"]
        for record in unit["records"]
    }

    records = timeline_records(root, month="2024-01")

    assert set(records) == set(hits) and len(records) == 3
    for key, record in records.items():
        assert stated(record) == {field: hits[key][field] for field in STATED}, key


def test_the_centered_window_carries_roles_too(tmp_path):
    """id: ADR-0009"""
    records = timeline_records(thread(tmp_path), path=REPLY, ordinal=0)

    assert records[(REPLY, 0)]["center"] is True
    assert persons(records[(REPLY, 0)], "addressee") == [("Anna Beispiel", "headers")]
    assert records[(REPLY, 1)]["copy_of"] == f"{FIRST}#0"


@pytest.mark.parametrize("emptied", [empty_the_tables, drop_the_tables])
def test_an_index_that_says_nothing_shows_the_timeline_as_before(tmp_path, emptied):
    """id: ADR-0009"""
    root = thread(tmp_path)
    before = timeline_records(root, month="2024-01")
    emptied(root)

    after = timeline_records(root, month="2024-01")

    assert set(after) == set(before)
    for key, record in after.items():
        assert stated(record) == unstated()
        assert {field: record[field] for field in TIMELINE_FIELDS} == {
            field: before[key][field] for field in TIMELINE_FIELDS
        }
        assert set(record) == {*TIMELINE_FIELDS, *STATED}


# ---------------------------------------------------------------------------
# The unit view
# ---------------------------------------------------------------------------


def test_each_event_in_a_unit_carries_its_roles_joined_on_its_ordinal(tmp_path):
    """id: ADR-0009"""
    detail = unit_detail(thread(tmp_path), REPLY)

    promise, copy = detail["events"]
    assert detail["roles_note"] == ""
    assert (promise["ordinal"], copy["ordinal"]) == (0, 1)
    assert promise["source"]["quote"] == PROMISE
    assert persons(promise, "speaker") == [("Ralf Owner", "headers")]
    assert persons(promise, "addressee") == [("Anna Beispiel", "headers")]
    assert (
        promise["said_at_shown"]
        == "2024-01-15 09:30:00 (sent 2024-01-15 08:30:00 +00:00)"
    )
    assert persons(copy, "speaker") == [("Anna Beispiel", "quoted-header")]
    assert (copy["quoted_copy"], copy["copy_of"]) == (True, f"{FIRST}#0")


def test_a_unit_s_events_read_the_same_as_its_timeline_records(tmp_path):
    """id: ADR-0009"""
    root = thread(tmp_path)
    records = timeline_records(root, month="2024-01")

    for event in unit_detail(root, REPLY)["events"]:
        assert stated(event) == stated(records[(REPLY, event["ordinal"])])


def test_without_an_index_the_events_carry_empty_fields(tmp_path):
    """id: ADR-0009"""
    detail = unit_detail(thread(tmp_path, index=False), REPLY)

    assert [stated(event) for event in detail["events"]] == [unstated(), unstated()]
    assert detail["roles_note"] == ""
    assert [event["description"] for event in detail["events"]] == [
        PROMISE[:24],
        REQUEST[:24],
    ]


@pytest.mark.parametrize("emptied", [empty_the_tables, drop_the_tables])
def test_an_index_that_says_nothing_leaves_the_events_empty(tmp_path, emptied):
    """id: ADR-0009"""
    root = thread(tmp_path)
    emptied(root)

    detail = unit_detail(root, REPLY)

    assert [stated(event) for event in detail["events"]] == [unstated(), unstated()]
    assert detail["roles_note"] == ""


def test_an_analysis_rewritten_after_the_index_gets_no_other_record_s_roles(tmp_path):
    """The index's ordinal 0 is Ralf's promise. Reordered on disk, ordinal 0 is
    Anna's quoted request, and Ralf's roles on it would be a wrong answer.

    id: ADR-0009
    """
    root = thread(tmp_path)
    unit = root / REPLY
    analysis = store.load(unit)
    store.save(unit, replace(analysis, events=tuple(reversed(analysis.events))))

    detail = unit_detail(root, REPLY)

    assert [event["source"]["quote"] for event in detail["events"]] == [
        REQUEST,
        PROMISE,
    ]
    assert [stated(event) for event in detail["events"]] == [unstated(), unstated()]
    assert detail["roles_note"] == ROLES_STALE_NOTE


def test_a_record_added_after_the_index_is_the_only_one_left_empty(tmp_path):
    """id: ADR-0009"""
    root = thread(tmp_path)
    unit = root / REPLY
    analysis = store.load(unit)
    extra = replace(analysis.events[0], description="added later")
    store.save(unit, replace(analysis, events=(*analysis.events, extra)))

    detail = unit_detail(root, REPLY)

    promise, copy, added = detail["events"]
    assert persons(promise, "speaker") == [("Ralf Owner", "headers")]
    assert copy["copy_of"] == f"{FIRST}#0"
    assert stated(added) == unstated()
    assert detail["roles_note"] == ROLES_STALE_NOTE


# ---------------------------------------------------------------------------
# Through the workshop's HTTP layer
# ---------------------------------------------------------------------------


def _req(method: str, path: str, body: dict | None = None) -> ServeRequest:
    raw = json.dumps(body).encode("utf-8") if body is not None else b""
    return ServeRequest(
        method, path, raw, {"Host": "127.0.0.1:8765"}, "127.0.0.1", 8765
    )


def _query(root: Path, payload: dict) -> dict:
    response = dispatch(root, _req("POST", "/api/query", payload))
    assert response.status == 200, response.body
    return json.loads(response.body)


def _listed(body: dict) -> list[tuple[str, int]]:
    return [
        (unit["path"], record["ordinal"])
        for unit in body["units"]
        for record in unit["records"]
    ]


def test_the_query_form_s_keys_ask_records_who_said_them(tmp_path):
    """id: ADR-0009"""
    root = thread(tmp_path)

    by_anna = _query(root, {"said_by": ["Anna Beispiel"]})
    with_copies = _query(
        root, {"said_by": ["Anna Beispiel"], "with_quoted_copies": True}
    )
    to_anna = _query(root, {"said_to": ["anna@example.test"]})
    both = _query(root, {"said_by": ["Anna Beispiel", "Ralf Owner"]})
    since = _query(root, {"said_since": "2024-01-12", "with_quoted_copies": True})
    until = _query(root, {"said_until": "2024-01-12", "with_quoted_copies": True})

    assert _listed(by_anna) == [(FIRST, 0)]
    assert persons(by_anna["units"][0]["records"][0], "speaker") == [
        ("Anna Beispiel", "headers")
    ]
    assert by_anna["quoted_copies_hidden"] == 1
    assert by_anna["role_coverage"]["said_by"]["records"] == 2
    assert sorted(_listed(with_copies)) == [(FIRST, 0), (REPLY, 1)]
    assert _listed(to_anna) == [(REPLY, 0)]
    # Several names narrow: nobody's record has both as its speaker.
    assert both["matched_units"] == 0
    assert _listed(since) == [(REPLY, 0)]
    assert sorted(_listed(until)) == [(FIRST, 0), (REPLY, 1)]


def test_the_unit_and_the_timeline_carry_roles_through_the_workshop(tmp_path):
    """id: ADR-0009"""
    root = thread(tmp_path)

    unit = dispatch(root, _req("GET", f"/api/unit?path={REPLY}"))
    window = dispatch(
        root, _req("POST", "/api/timeline", {"path": REPLY, "ordinal": 1})
    )

    assert unit.status == 200 and window.status == 200
    events = json.loads(unit.body)["events"]
    assert persons(events[0], "speaker") == [("Ralf Owner", "headers")]
    assert events[1]["copy_of"] == f"{FIRST}#0"
    center = next(
        record
        for month in json.loads(window.body)["months"]
        for record in month["records"]
        if record["center"]
    )
    assert persons(center, "speaker") == [("Anna Beispiel", "quoted-header")]


def _static(name: str) -> str:
    return (STATIC_DIR / name).read_text(encoding="utf-8")


def test_the_page_asks_by_role_and_when_and_shows_the_denominators(tmp_path):
    """id: ADR-0009"""
    page = dispatch(tmp_path, _req("GET", "/classic/query"))
    script = dispatch(tmp_path, _req("GET", "/static/who.js"))

    assert page.status == 200 and script.status == 200
    html = page.body.decode("utf-8")
    for field in (
        "q-said-by",
        "q-said-to",
        "q-about",
        "q-said-since",
        "q-said-until",
        "q-with-copies",
    ):
        assert f'id="{field}"' in html, field
    assert 'id="query-coverage"' in html
    query = _static("query.js")
    for key in (
        "said_by",
        "said_to",
        "about",
        "said_since",
        "said_until",
        "with_quoted_copies",
    ):
        assert key in query, key
    assert "role_coverage" in _static("who.js") and "quoted_copies_hidden" in query
    # Several names are split on ";" only: "Schmidt, Anna" is one name.
    names = re.search(r"function namesIn\(id\) \{(.*?)\n\}", query, re.S)
    assert names is not None
    assert '.split(";")' in names.group(1) and '","' not in names.group(1)
    assert "whoLine(row, { links: true })" in query
    assert "whoLine(record" in _static("timeline.js")
    assert "innerHTML" not in _static("who.js")


# ---------------------------------------------------------------------------
# who.js, executed: a stranger's name is text, never markup
# ---------------------------------------------------------------------------

EVIL = "<img src=x onerror=alert(1)>"

_RENDER = """
const who = await import(process.argv[1]);
const records = JSON.parse(process.argv[2]);
console.log(JSON.stringify(records.map((record) => who.whoLine(record, { links: true }))));
"""


class _Markup(HTMLParser):
    """Every tag and attribute in a rendered line, and its text."""

    def __init__(self) -> None:
        super().__init__()
        self.tags: list[tuple[str, tuple[str, ...]]] = []
        self.text = ""
        self.attributes: list[str] = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, tuple(name for name, _ in attrs)))
        self.attributes.extend(value or "" for _, value in attrs)

    def handle_data(self, data):
        self.text += data


def _render(records: list[dict]) -> list[str]:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed; who.js is checked in a browser instead")
    done = subprocess.run(
        [
            node,
            "--input-type=module",
            "-e",
            _RENDER,
            (STATIC_DIR / "who.js").as_uri(),
            json.dumps(records),
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def _party(**fields) -> dict:
    return {
        "value": "",
        "person": "",
        "resolved": False,
        "evidence": "headers",
        "resolution": "unknown",
        "disputed": False,
        "cue": "",
        **fields,
    }


def test_a_name_that_is_markup_is_rendered_as_text(tmp_path):
    """id: ADR-0009"""
    hostile = {
        **unstated(),
        "location": "quote",
        "span_kind": "quoted",
        "roles": {
            "speaker": [
                _party(
                    value=f'"{EVIL}" <evil@example.test>',
                    person=EVIL,
                    resolved=True,
                    cue=f'From: "{EVIL}" <evil@example.test>',
                )
            ],
            "signer": [_party(value='x" onmouseover="alert(2)', evidence="letter")],
            "addressee": [_party(value="</p><script>alert(3)</script>", disputed=True)],
            "passed_on_by": [_party(value="<b>Bob</b>")],
            "about": [_party(value="<svg onload=alert(4)>", evidence="quote")],
        },
        "said_at_shown": "2024-01-10 08:00 <i>x</i>",
        "said_at_evidence": "headers<u>",
        "copy_of": f'{EVIL}"#0',
        "quoted_copy": True,
    }
    unreadable = {
        **unstated(),
        "location": "quote",
        "said_at_original": "<b>7. Juni</b>",
    }

    lines = _render([hostile, unreadable, unstated()])

    for line in lines[:2]:
        markup = _Markup()
        markup.feed(line)
        assert {tag for tag, _ in markup.tags} <= {"p", "span", "button"}, markup.tags
        assert {name for _, names in markup.tags for name in names} <= {
            "class",
            "title",
            "type",
            "data-open-unit",
        }
    markup = _Markup()
    markup.feed(lines[0])
    for written in (
        EVIL,
        "</p><script>alert(3)</script>",
        "<svg onload=alert(4)>",
        "<b>Bob</b>",
    ):
        assert written in markup.text, written
    assert 'x" onmouseover="alert(2)' in markup.text
    assert f'From: "{EVIL}" <evil@example.test>' in " ".join(markup.attributes)
    assert "disputed" in markup.text and "quoted copy of" in markup.text
    assert "<b>7. Juni</b>" in lines[1].replace("&lt;", "<").replace("&gt;", ">")
    assert "<b>" not in lines[1]
    # An index that says nothing about a record adds nothing to its card.
    assert lines[2] == ""


def test_a_copy_read_from_the_same_attachment_says_so_and_not_quoted(tmp_path):
    """id: ADR-0008"""
    quoted = {
        **unstated(),
        "location": "quote",
        "span_kind": "quoted",
        "copy_of": "a#0",
        "quoted_copy": True,
    }
    attachment = {
        **unstated(),
        "location": "quote",
        "span_kind": "document",
        "copy_of": "a#0",
        "quoted_copy": True,
    }

    lines = _render([quoted, attachment])

    texts = []
    for line in lines:
        markup = _Markup()
        markup.feed(line)
        texts.append(markup.text)
    assert "quoted copy of" in texts[0]
    assert "read from the same attachment" in texts[1]
    assert "quoted copy of" not in texts[1]
