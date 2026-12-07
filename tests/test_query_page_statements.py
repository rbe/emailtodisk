"""The Query page says what ``corpus query`` says, so an incomplete answer admits it.

Bug 134 (the 28 September review's RW6): the page showed the notes and the
role coverage, but not the people coverage (on an empty answer too, bug 113),
the uncertain and overdue counts, or the grade ``--unanswered`` asked at; nor,
since wave 114, an obligation that is *possibly answered*, a note whose
*outcome is not stated*, or the **Refused** section. Each test builds a real
answer, renders it the CLI's way (``render_text``) and the page's way
(``query.js`` under node, fed ``render_json``), and holds the page to the
CLI's words.

Bug 128 (RW10): the date fields took any text and sent it; ``05.03.2024``
filtered nothing and ``März 2024`` matched nothing, without a word. The page
now refuses anything but ``YYYY``, ``YYYY-MM`` or ``YYYY-MM-DD`` and sends
nothing.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from html.parser import HTMLParser

import pytest

from email_to_disk.index.query_json import render_json
from email_to_disk.index.query_spec import QuerySpec
from email_to_disk.index.query_text import render_text
from email_to_disk.serve.http import STATIC_DIR
from tests.test_index_query import ask
from tests.test_query_outcomes import ANSWERS, OBLIGATION, archive, note, relate

EVIL = "<img src=x onerror=alert(1)>"

_RUN = """
const page = await import(process.argv[1]);
const cases = JSON.parse(process.argv[2]);
const out = {};
for (const [name, [fn, args]] of Object.entries(cases)) {
  try {
    out[name] = page[fn](...args);
  } catch (err) {
    out[name] = { thrown: String(err.message) };
  }
}
console.log(JSON.stringify(out));
"""


def _js(cases: dict) -> dict:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed; query.js is checked in a browser instead")
    done = subprocess.run(
        [
            node,
            "--input-type=module",
            "-e",
            _RUN,
            (STATIC_DIR / "query.js").as_uri(),
            json.dumps(cases),
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


class _Text(HTMLParser):
    """The text of each block element in a fragment, and every tag it opens."""

    BLOCKS = {"p", "li", "h3", "h4"}

    def __init__(self) -> None:
        super().__init__()
        self.blocks: list[str] = []
        self.tags: list[str] = []
        self._open = 0

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        if tag in self.BLOCKS:
            self.blocks.append("")
            self._open += 1

    def handle_endtag(self, tag):
        if tag in self.BLOCKS:
            self._open -= 1

    def handle_data(self, data):
        if self._open and self.blocks:
            self.blocks[-1] += data


def _text(fragment: str) -> _Text:
    parsed = _Text()
    parsed.feed(fragment)
    return parsed


def _answer(root, **kwargs):
    spec = QuerySpec(**kwargs)
    result = ask(root, **kwargs)
    return render_text(result, spec), render_json(result, spec)


def _printed(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines()]


def _record(payload: dict, description: str) -> dict:
    return next(
        r
        for u in payload["units"]
        for r in u["records"]
        if r["description"] == description
    )


# ---------------------------------------------------------------------------
# People coverage (bug 113 on the page)
# ---------------------------------------------------------------------------


def test_the_people_line_is_the_clis_on_an_empty_and_a_full_answer(tmp_path):
    """id: ADR-0009"""
    root = archive(tmp_path)
    empty_text, empty = _answer(root, person=("Niemand",))
    full_text, full = _answer(root, person=("anna@example.test",))
    plain_text, plain = _answer(root, text="Frist")

    assert empty["matched_units"] == 0 and full["matched_units"] == 1
    out = _js(
        {
            "empty": ["statementLines", [empty]],
            "full": ["statementLines", [full]],
            "plain": ["statementLines", [plain]],
        }
    )
    for printed, lines in ((empty_text, out["empty"]), (full_text, out["full"])):
        people = [line for line in _printed(printed) if line.startswith("People:")]
        assert len(people) == 1
        assert people[0] in lines
    # A question that names nobody goes through no mention: the CLI prints no line, nor does the page.
    assert not any(line.startswith("People:") for line in _printed(plain_text))
    assert not any(line.startswith("People:") for line in out["plain"])


# ---------------------------------------------------------------------------
# The grade, the overdue and the uncertain counts
# ---------------------------------------------------------------------------


def test_an_empty_unanswered_answer_says_the_grade_it_asked_at(tmp_path):
    """id: ADR-0009"""
    root = archive(tmp_path)
    printed, payload = _answer(root, unanswered=True, text="nirgends")

    assert payload["matched_units"] == 0
    lines = _js({"lines": ["statementLines", [payload]]})["lines"]
    first, second = printed.splitlines()[:2]
    assert first == "Nothing matched at grade verified."
    assert lines[:2] == [first, second]


def test_a_full_unanswered_answer_says_its_grade_overdue_and_uncertain_counts(tmp_path):
    """id: ADR-0009"""
    root = archive(tmp_path)
    printed, payload = _answer(root, unanswered=True, as_of="2025-01-01")
    overdue = next(
        line for line in _printed(printed) if line.startswith("Of those, already past")
    )

    payload_uncertain = dict(payload, uncertain=2)
    out = _js(
        {
            "lines": ["statementLines", [payload]],
            "uncertain": ["statementLines", [payload_uncertain]],
            "near": ["statementLines", [dict(payload, minimum_grade="near_miss")]],
        }
    )
    assert overdue in out["lines"]
    assert overdue.endswith(": 2")
    assert any(line.startswith("Asked at grade verified:") for line in out["lines"])
    assert any(line.startswith("Asked at grade near_miss:") for line in out["near"])
    assert (
        "2 marked uncertain because the thread graph is incomplete." in out["uncertain"]
    )
    assert not any("uncertain" in line for line in out["lines"])


def test_nothing_about_unanswered_is_said_of_another_question(tmp_path):
    """id: ADR-0009"""
    root = archive(tmp_path)
    _, payload = _answer(root, text="Frist")
    lines = _js({"lines": ["statementLines", [payload]]})["lines"]
    assert isinstance(lines, list)
    assert not any("grade" in line or "past their own date" in line for line in lines)


# ---------------------------------------------------------------------------
# Wave 114 on the page: possibly answered, outcome not stated, Refused
# ---------------------------------------------------------------------------


def test_a_possibly_answered_obligation_shows_its_candidate_and_its_unstated_note(
    tmp_path,
):
    """id: ADR-0009"""
    root = archive(tmp_path)
    note(root, "Resolved by telephone.")
    relate(root, 0, "heuristic", detail="shared person, 17d later")
    printed, payload = _answer(root, unanswered=True)

    html = _js({"html": ["obligationLines", [_record(payload, "bitte um Frist")]]})[
        "html"
    ]
    shown = _text(html).blocks
    cli = _printed(printed)
    candidate = next(
        line for line in cli if line.startswith("candidate, not adjudicated:")
    )
    unstated = next(line for line in cli if line.endswith("- outcome not stated"))
    assert (
        candidate
        == f'candidate, not adjudicated: {ANSWERS}#0 decision "Frist abgelehnt" (shared person, 17d later)'
    )
    assert candidate in shown
    assert unstated in shown
    assert any("possibly answered" in block for block in shown)


def test_the_refused_section_says_what_refused_each_obligation(tmp_path):
    """id: ADR-0009"""
    root = archive(tmp_path)
    relate(
        root, 0, "model", outcome="refused", detail="the reply turns the request down"
    )
    printed, payload = _answer(root, unanswered=True)

    html = _js({"html": ["refusedSection", [payload]]})["html"]
    shown = _text(html).blocks
    cli = _printed(printed)
    heading = next(line for line in cli if line.startswith("Refused - "))
    closed = next(line for line in cli if line.startswith("refused, `relate` judged:"))
    assert heading == "Refused - closed by a refusal, not answered: 1 obligation(s)"
    assert heading in shown
    assert closed in shown
    assert f'data-unit="{OBLIGATION}"' in html
    assert any("bitte um Frist" in block for block in shown)


def test_a_refusal_shows_on_an_empty_answer_and_a_note_that_refused_is_quoted(tmp_path):
    """id: ADR-0009"""
    root = archive(tmp_path)
    note(root, "Sie haben am Telefon abgelehnt.", "refused")
    printed, payload = _answer(root, unanswered=True, person=("anna@example.test",))

    assert payload["matched_units"] == 0
    out = _js(
        {
            "html": ["refusedSection", [payload]],
            "none": ["refusedSection", [{"matched_units": 0}]],
        }
    )
    closed = next(
        line
        for line in _printed(printed)
        if line.startswith("refused in an off-channel note")
    )
    assert closed in _text(out["html"]).blocks
    assert out["none"] == ""


def test_every_stranger_written_word_is_escaped(tmp_path):
    """id: ADR-0009"""
    root = archive(tmp_path)
    note(root, EVIL, "refused")
    _, refused = _answer(root, unanswered=True)
    record = {
        "description": EVIL,
        "candidates": [
            {
                "record": f"{EVIL}#0",
                "kind": "other",
                "subtype": EVIL,
                "description": EVIL,
                "detail": EVIL,
            }
        ],
        "notes": [{"note": EVIL, "on": EVIL, "medium": EVIL, "outcome": ""}],
        "possibly_answered": True,
        "uncertain_because": EVIL,
        "overdue": True,
    }
    statements = dict(
        refused,
        people_coverage={"mentions": EVIL},
        uses_mentions=True,
        overdue={"as_of": EVIL, "total": EVIL},
    )
    out = _js(
        {
            "refused": ["refusedSection", [refused]],
            "record": ["obligationLines", [record]],
            "lines": ["renderStatements", [statements]],
        }
    )
    for name in ("refused", "record", "lines"):
        assert "<img" not in out[name], name
        assert "img" not in _text(out[name]).tags, name
    assert EVIL in "".join(_text(out["record"]).blocks)


# ---------------------------------------------------------------------------
# The date fields (bug 128)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("value", ["2024", "2024-03", "2024-03-05", "2024-02-29", ""])
def test_an_iso_date_or_none_is_taken(value):
    """id: ADR-0009"""
    out = _js({"one": ["badQueryDate", [value, "Since"]]})
    assert out["one"] == ""


@pytest.mark.parametrize(
    "value",
    [
        "05.03.2024",
        "März 2024",
        "2024-02-30",
        "2023-02-29",
        "2024-13",
        "2024-03-05T10:00",
        "24-03-05",
        "2024-3",
    ],
)
def test_any_other_date_is_refused_with_the_form_it_wants(value):
    """id: ADR-0009"""
    out = _js({"one": ["badQueryDate", [value, "Said until"]]})
    assert out["one"].startswith("Said until: ")
    assert value in out["one"]
    assert "YYYY, YYYY-MM or YYYY-MM-DD" in out["one"]


@pytest.mark.parametrize(
    "value",
    [
        "2024-03-12T14",
        "2024-03-12T14:41",
        "2024-03-12T14:41:30",
        "2024-03-12 14:41:30",
        "2024-03-12",
    ],
)
def test_the_said_fields_take_a_time_to_the_second(value):
    """id: ADR-0009"""
    out = _js({"one": ["checkedDates", [{"said_since": value, "said_until": value}]]})
    assert out["one"] == {"said_since": value, "said_until": value}


@pytest.mark.parametrize(
    "value",
    [
        "2024-03-12T25:00",
        "2024-03-12T14:61",
        "2024-03-12T14:41:61",
        "2024-03-12T14:41:60",
        "2024-02-30T10:00",
        "14:41",
    ],
)
def test_the_said_fields_refuse_a_time_that_is_not_one(value):
    """id: ADR-0009"""
    out = _js({"one": ["checkedDates", [{"said_until": value}]]})
    assert (
        out["one"]["thrown"].startswith("Said until: ")
        and value in out["one"]["thrown"]
    )


def test_since_and_until_stay_days():
    """id: ADR-0009"""
    out = _js({"one": ["checkedDates", [{"since": "2024-03-12T14:41"}]]})
    assert out["one"]["thrown"].startswith("Records dated since: ")


def test_an_unreadable_date_is_never_sent_as_a_filter():
    """id: ADR-0009"""
    out = _js(
        {
            "good": [
                "checkedDates",
                [
                    {
                        "since": " 2024-03 ",
                        "until": "",
                        "said_since": "2024",
                        "said_until": "",
                    }
                ],
            ],
            "bad": [
                "checkedDates",
                [
                    {
                        "since": "2024-01",
                        "until": "05.03.2024",
                        "said_since": "",
                        "said_until": "",
                    }
                ],
            ],
        }
    )
    assert out["good"] == {"since": "2024-03", "said_since": "2024"}
    # Named for records since feature 42 §5: a passage has no date it is about.
    assert (
        "Records dated until: " in out["bad"]["thrown"]
        and "05.03.2024" in out["bad"]["thrown"]
    )
    # The payload is built through the check, and nowhere else reads the date fields.
    source = (STATIC_DIR / "query.js").read_text(encoding="utf-8")
    body = re.search(r"function queryPayload\(\) \{(.*?)\n\}", source, re.S)
    form = re.search(r"function formDates\(\) \{(.*?)\n\}", source, re.S)
    assert body is not None and form is not None
    assert "formDates()" in body.group(1)
    assert "checkedDates(values)" in form.group(1)
    assert "payload.since =" not in source and "payload.until =" not in source
    assert "payload.said_since =" not in source and "payload.said_until =" not in source
