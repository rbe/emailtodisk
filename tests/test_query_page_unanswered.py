"""Grade and As of on the Query page, as ``--grade`` and ``--as-of`` (module 6).

The page asked ``--unanswered`` at the default floor only, and a saved query
that carried a grade or an as-of date lost both when the page loaded it. The
two fields are shown with unanswered, sent under the server's own payload
names, and restored by ``fillQuery``. Checked under node, as
``test_query_page_statements.py`` checks the page.
"""

from __future__ import annotations

import json
import re

import pytest

from email_to_disk.serve.http import STATIC_DIR, dispatch
from tests.test_query_outcomes import archive
from tests.test_query_page_statements import _js
from tests.test_serve import _req


def test_grade_and_as_of_are_sent_only_with_unanswered():
    """id: ADR-0009"""
    out = _js(
        {
            "off": [
                "unansweredFilters",
                [{"unanswered": False, "grade": "unsupported", "as_of": "2024-06"}],
            ],
            "default": [
                "unansweredFilters",
                [{"unanswered": True, "grade": "verified", "as_of": " "}],
            ],
            "both": [
                "unansweredFilters",
                [{"unanswered": True, "grade": "near_miss", "as_of": " 2024-06-03 "}],
            ],
        }
    )
    assert out["off"] == {}
    assert out["default"] == {}
    assert out["both"] == {"grade": "near_miss", "as_of": "2024-06-03"}


@pytest.mark.parametrize(
    "value", ["03.06.2024", "Juni 2024", "2024-02-30", "2024-06-03T10:00"]
)
def test_an_unreadable_as_of_is_refused_and_nothing_is_sent(value):
    """id: ADR-0009"""
    out = _js(
        {
            "bad": [
                "unansweredFilters",
                [{"unanswered": True, "grade": "verified", "as_of": value}],
            ]
        }
    )
    message = out["bad"]["thrown"]
    assert message.startswith("As of: ")
    assert value in message and "YYYY, YYYY-MM or YYYY-MM-DD" in message


def test_a_grade_the_command_does_not_take_is_refused():
    """id: ADR-0009"""
    out = _js(
        {"bad": ["unansweredFilters", [{"unanswered": True, "grade": "probably"}]]}
    )
    assert "verified, near_miss, unsupported" in out["bad"]["thrown"]


def test_a_saved_query_restores_grade_and_as_of():
    """id: ADR-0009"""
    out = _js(
        {
            "kept": [
                "savedUnanswered",
                [{"unanswered": True, "grade": "unsupported", "as_of": "2024-06-03"}],
            ],
            "unset": ["savedUnanswered", [{"unanswered": True}]],
            "unknown": ["savedUnanswered", [{"grade": "probably"}]],
        }
    )
    assert out["kept"] == {"grade": "unsupported", "as_of": "2024-06-03"}
    assert out["unset"] == {"grade": "verified", "as_of": ""}
    assert out["unknown"] == {"grade": "verified", "as_of": ""}


def test_the_form_sends_and_restores_through_those_two_functions():
    """id: ADR-0009"""
    source = (STATIC_DIR / "query.js").read_text(encoding="utf-8")
    payload = re.search(r"function queryPayload\(\) \{(.*?)\n\}", source, re.S)
    fill = re.search(r"function fillQuery\(spec\) \{(.*?)\n\}", source, re.S)
    assert payload is not None and fill is not None
    assert "formUnanswered()" in payload.group(1)
    assert "savedUnanswered(spec)" in fill.group(1)
    assert '$("q-grade").value = restored.grade' in fill.group(1)
    assert '$("q-as-of").value = restored.as_of' in fill.group(1)
    page = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    block = re.search(
        r'<div class="grid" id="q-unanswered-block" hidden>(.*?)</div>', page, re.S
    )
    assert block is not None
    options = re.findall(r'<option value="([a-z_]+)"', block.group(1))
    assert options == ["verified", "near_miss", "unsupported"]
    assert 'id="q-as-of"' in block.group(1)


def test_what_the_page_sends_is_what_the_server_reads(tmp_path):
    """id: ADR-0009"""
    root = archive(tmp_path)
    sent = _js(
        {
            "f": [
                "unansweredFilters",
                [{"unanswered": True, "grade": "near_miss", "as_of": "2030-01"}],
            ]
        }
    )["f"]

    answered = dispatch(root, _req("POST", "/api/query", {"unanswered": True, **sent}))

    assert answered.status == 200, answered.body
    body = json.loads(answered.body)
    assert body["minimum_grade"] == "near_miss"
    assert body["overdue"]["as_of"] == "2030-01"
