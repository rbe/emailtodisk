"""The workshop's side of feature 41: Correct, Hide, Restore, Undo and Withdraw.

``corrections.js`` renders what review did to a record and decides what a
write sends; it is executed under node, as ``who.js`` is, so a stranger's text
is checked to stay text and a refusal-prone payload is checked not to be
sent. The rest are the wiring a browser relies on: the unit view and the
timeline use it, and Redo shows what convert kept.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from html.parser import HTMLParser

import pytest

from email_to_disk.serve.http import STATIC_DIR, dispatch
from tests.test_serve import _req

EVIL = "<img src=x onerror=alert(1)>"


def _static(name: str) -> str:
    return (STATIC_DIR / name).read_text(encoding="utf-8")


_RUN = """
const c = await import(process.argv[1]);
const cases = JSON.parse(process.argv[2]);
const out = {};
for (const [name, [fn, args]] of Object.entries(cases)) out[name] = c[fn](...args);
console.log(JSON.stringify(out));
"""


def _run(cases: dict) -> dict:
    node = shutil.which("node")
    if node is None:
        pytest.skip(
            "node is not installed; corrections.js is checked in a browser instead"
        )
    done = subprocess.run(
        [
            node,
            "--input-type=module",
            "-e",
            _RUN,
            (STATIC_DIR / "corrections.js").as_uri(),
            json.dumps(cases),
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


class _Markup(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tags: list[str] = []
        self.text = ""
        self.attributes: list[str] = []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        self.attributes.extend(value or "" for _, value in attrs)

    def handle_data(self, data):
        self.text += data


def _parsed(html: str) -> _Markup:
    parser = _Markup()
    parser.feed(html)
    return parser


def _entry(number, action, state, index, record="event", **extra):
    return {
        "number": number,
        "record": record,
        "action": action,
        "state": state,
        "index": index,
        **extra,
    }


EVENT = {
    "ordinal": 2,
    "review": "amended",
    "review_was": {"date": EVIL, "kind": "deadline"},
    "from_edited_text": True,
    "kind": "payment",
    "date": "2024-03-15",
    "precision": "day",
    "subtype": EVIL,
    "description": EVIL,
    "amount": 250.0,
    "currency": "EUR",
    "actors": ["Schmidt, Anna", EVIL],
    "roles": {"speaker": [{"person": EVIL}], "addressee": [{"value": "Bob Muster"}]},
}


def test_the_workshop_serves_the_module_and_both_views_use_it(tmp_path):
    """id: ADR-0009"""
    script = dispatch(tmp_path, _req("GET", "/static/corrections.js"))
    assert script.status == 200 and script.content_type.startswith("text/javascript")
    for view in ("query.js", "timeline.js"):
        text = _static(view)
        assert 'from "./corrections.js"' in text, view
        assert "reviewClick(event" in text and "reviewSubmit(event" in text, view
    page = dispatch(tmp_path, _req("GET", "/classic")).body.decode("utf-8")
    assert 'id="unit-status"' in page
    # No inline handlers: every listener is added from a module.
    module = _static("corrections.js")
    assert (
        "onclick" not in module and "alert(" not in module and "confirm(" not in module
    )


def test_a_strangers_text_stays_text_in_every_piece_the_page_renders():
    """id: ADR-0009"""
    entries = [
        _entry(
            1,
            "amend",
            "applied",
            2,
            reason=EVIL,
            quote=EVIL,
            source_file=EVIL,
            set={"description": EVIL},
        )
    ]
    out = _run(
        {
            "badges": ["reviewBadges", [EVENT]],
            "gist": ["reviewBadges", [{"review": "amended"}, {"gistWas": EVIL}]],
            "actions": ["reviewActions", [EVENT, "event", entries]],
            "list": ["correctionsList", [entries, EVIL]],
            "card": ["cardAttrs", [EVIL, "event", 2]],
        }
    )
    out["form"] = _run({"form": ["correctForm", [EVENT, _fields("event")]]})["form"]
    for name, html in out.items():
        markup = _parsed(html if name != "card" else f"<li {html}></li>")
        assert "img" not in markup.tags, name
        assert not any(value.startswith("x onerror") for value in markup.attributes), (
            name
        )
    assert EVIL in _parsed(out["badges"]).text
    assert (
        "amended by review" in out["badges"]
        and "from hand-corrected text" in out["badges"]
    )
    assert f"was: “{EVIL}”" in _parsed(out["gist"]).text
    assert (
        EVIL in _parsed(out["form"]).attributes
    )  # the prefilled value, as an attribute value


def _fields(record: str, compact: bool = False) -> list[dict]:
    return _run({"f": ["correctionFields", [record, {"compact": compact}]]})["f"]


def test_correct_offers_the_records_own_fields():
    """id: ADR-0009"""
    assert [f["name"] for f in _fields("event", compact=True)] == [
        "date",
        "kind",
        "subtype",
        "description",
    ]
    assert [f["name"] for f in _fields("event")] == [
        "date",
        "precision",
        "kind",
        "subtype",
        "description",
        "amount",
        "currency",
        "payment_direction",
        "payment_state",
        "decision_outcome",
        "actors",
        "said_by",
        "said_to",
    ]
    assert [f["name"] for f in _fields("action_item")] == [
        "description",
        "owner",
        "due",
        "said_by",
        "said_to",
    ]
    assert [f["name"] for f in _fields("gist")] == ["gist"]


def test_only_what_the_reader_changed_is_sent():
    """id: ADR-0009"""
    fields = _fields("event")
    same = {
        "date": "2024-03-15",
        "precision": "day",
        "kind": "payment",
        "subtype": EVIL,
        "description": EVIL,
        "amount": "250,00",
        "currency": "EUR",
        "actors": f"Schmidt, Anna; {EVIL}",
        "said_by": EVIL,
        "said_to": "Bob Muster",
        "reason": "ignored here",
    }
    changed = dict(same, date="2024-05-15", actors="Schmidt, Anna", amount="")
    out = _run(
        {
            "same": ["changedValues", [fields, EVENT, same]],
            "changed": ["changedValues", [fields, EVENT, changed]],
        }
    )
    assert out["same"] == {}
    # A name with a comma stays one name; an emptied amount is sent to clear it.
    assert out["changed"] == {
        "date": "2024-05-15",
        "actors": ["Schmidt, Anna"],
        "amount": "",
    }


def test_restore_undo_and_withdraw_name_the_correction_behind_the_record():
    """id: ADR-0009"""
    entries = [
        _entry(1, "amend", "applied", 2),
        _entry(2, "amend", "withdrawn", 2),
        _entry(3, "amend", "changed", 2),
        _entry(4, "amend", "agrees", 2),
        _entry(5, "hide", "dangling", None),
        _entry(6, "hide", "applied", 0),
        _entry(7, "add", "applied", 4),
        _entry(8, "amend", "applied", None, record="gist"),
    ]
    out = _run(
        {
            "undo": ["findCorrection", [entries, "event", 2, "amend"]],
            "restore": ["findCorrection", [entries, "event", 0, "hide"]],
            "no_index_is_not_zero": [
                "findCorrection",
                [[_entry(5, "hide", "applied", None)], "event", 0, "hide"],
            ],
            "gist": ["findCorrection", [entries, "gist", None, "amend"]],
            "amended": [
                "reviewActions",
                [{"ordinal": 2, "review": "amended"}, "event", entries],
            ],
            "hidden": [
                "reviewActions",
                [{"ordinal": 0, "review": "hidden"}, "event", entries],
            ],
            "added": [
                "reviewActions",
                [{"ordinal": 4, "review": "added"}, "event", entries],
            ],
            "timeline": [
                "reviewActions",
                [{"ordinal": 2, "review": "amended"}, "event", None],
            ],
            "list": ["correctionsList", [entries, "u"]],
        }
    )
    assert out["undo"] == {"number": 3, "count": 2}
    assert out["restore"] == {"number": 6, "count": 1}
    assert out["no_index_is_not_zero"] is None
    assert out["gist"] == {"number": 8, "count": 1}

    assert re.findall(r">([^<>]+)</button>", out["amended"]) == [
        "Correct",
        "Hide",
        "Undo",
    ]
    assert (
        'data-review-number="3"' in out["amended"]
        and "the latest of 2" in out["amended"]
    )
    assert (
        "Restore" in out["hidden"]
        and 'data-review-number="6"' in out["hidden"]
        and "Correct" not in out["hidden"]
    )
    assert "Withdraw" in out["added"] and 'data-review-number="7"' in out["added"]
    assert "Correct" not in out["added"] and "Hide" not in out["added"]
    # The timeline's payload carries no corrections: no Undo there.
    assert "Correct" in out["timeline"] and "Undo" not in out["timeline"]
    # Every entry is listed; only active ones can be withdrawn; trouble is tinted.
    listed = out["list"]
    assert listed.count("<li ") == len(entries)
    assert listed.count('data-review-act="withdraw"') == len(entries) - 1
    assert "state-dangling" in listed and "state-changed" in listed


def test_redo_shows_what_convert_kept():
    """id: ADR-0009"""
    redo = _static("redo.js")
    assert "body.message" in redo
    assert "whileBusy(button, () => redoAction(" in redo
