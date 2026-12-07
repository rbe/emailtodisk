"""Bug 128, server and CLI side: a date filter that is not a date is refused.

The index compares dates as text, so ``05.03.2024`` as ``--since`` kept every
unit and ``2024-02-30`` as ``--until`` kept every unit, with no note. The page
refused these since wave 114's module 6 work (``badQueryDate`` in query.js);
the server and ``corpus query`` now refuse them by the same rule, and run
nothing.
"""

from __future__ import annotations

import json

import pytest

from email_to_disk.index.query_spec import QuerySpec, date_refusal
from email_to_disk.index.saved_queries import SAVED_QUERIES_FILENAME
from email_to_disk.index.query_command import run_query
from tests.test_query_outcomes import archive
from tests.test_query_roles import args
from tests.test_serve import _req
from email_to_disk.serve.http import dispatch

BAD = [
    "05.03.2024",
    "März 2024",
    "2024-02-30",
    "2023-02-29",
    "2024-13",
    "2024-3",
    "24-03-05",
    "2024-03-05T10:00",
]
TIMES = [
    "2024-03-05T10",
    "2024-03-05T10:00",
    "2024-03-05T10:00:30",
    "2024-03-05 10:00:30",
]
BAD_TIMES = [
    "2024-03-05T25:00",
    "2024-03-05T10:61",
    "2024-03-05T10:00:61",
    "2024-03-05T10:00:60",
    "2024-02-30T10:00",
    "10:00",
    "2024-03-05T10:00:30+01:00",
]
GOOD = ["2024", "2024-03", "2024-03-05", "2024-02-29"]
FIELDS = [
    ("since", "--since"),
    ("until", "--until"),
    ("said_since", "--said-since"),
    ("said_until", "--said-until"),
    ("as_of", "--as-of"),
]


@pytest.mark.parametrize("value", BAD)
@pytest.mark.parametrize(
    ("field", "flag"), [f for f in FIELDS if not f[0].startswith("said_")]
)
def test_the_rule_refuses_what_is_not_a_record_date(field, flag, value):
    """id: ADR-0008"""
    message = date_refusal(QuerySpec(**{field: value}))
    assert message == (
        f"{flag} {value!r} is not a date this archive reads. Write YYYY, YYYY-MM or "
        "YYYY-MM-DD (for example 2024-03-05). Nothing was asked."
    )


@pytest.mark.parametrize("value", [*GOOD, ""])
@pytest.mark.parametrize(("field", "flag"), FIELDS)
def test_the_rule_takes_a_record_date_or_none(field, flag, value):
    """id: ADR-0008"""
    assert date_refusal(QuerySpec(**{field: value})) == ""


SAID = [f for f in FIELDS if f[0].startswith("said_")]


@pytest.mark.parametrize("value", TIMES)
@pytest.mark.parametrize(("field", "flag"), SAID)
def test_the_said_flags_take_a_time_to_the_second(field, flag, value):
    """id: ADR-0008"""
    assert date_refusal(QuerySpec(**{field: value})) == ""


@pytest.mark.parametrize("value", [*BAD[:-1], *BAD_TIMES])
@pytest.mark.parametrize(("field", "flag"), SAID)
def test_the_said_flags_refuse_what_is_neither_a_date_nor_a_time(field, flag, value):
    """id: ADR-0008"""
    assert date_refusal(QuerySpec(**{field: value})).startswith(
        f"{flag} {value!r} is not a date or time"
    )


@pytest.mark.parametrize("value", TIMES)
@pytest.mark.parametrize(("field", "flag"), [f for f in FIELDS if f not in SAID])
def test_the_other_date_flags_stay_days(field, flag, value):
    """id: ADR-0008"""
    assert date_refusal(QuerySpec(**{field: value})).startswith(
        f"{flag} {value!r} is not a date this archive reads"
    )


@pytest.mark.parametrize("value", ["05.03.2024", "März 2024", "2024-02-30", "2024-13"])
@pytest.mark.parametrize("field", ["since", "until", "said_since", "said_until"])
def test_the_server_answers_400_and_runs_nothing(tmp_path, monkeypatch, field, value):
    """id: ADR-0008"""
    root = archive(tmp_path)
    from email_to_disk.serve import http as serve_http

    ran = []
    monkeypatch.setattr(serve_http, "search", lambda *a, **k: ran.append(1))

    answered = dispatch(root, _req("POST", "/api/query", {field: value}))

    assert answered.status == 400, answered.body
    assert value in json.loads(answered.body)["error"]
    assert "YYYY-MM-DD" in json.loads(answered.body)["error"]
    assert ran == []


def test_the_server_refuses_a_bad_as_of_and_will_not_save_a_bad_date(tmp_path):
    """id: ADR-0008"""
    root = archive(tmp_path)
    asked = dispatch(
        root, _req("POST", "/api/query", {"unanswered": True, "as_of": "morgen"})
    )
    assert asked.status == 400
    assert "--as-of 'morgen'" in json.loads(asked.body)["error"]

    saved = dispatch(
        root, _req("POST", "/api/query/save", {"name": "early", "until": "2024-02-30"})
    )
    assert saved.status == 400
    assert not (root / SAVED_QUERIES_FILENAME).exists()


def test_a_good_date_still_filters(tmp_path):
    """id: ADR-0008"""
    root = archive(tmp_path)
    everything = json.loads(dispatch(root, _req("POST", "/api/query", {})).body)[
        "matched_units"
    ]
    none = json.loads(
        dispatch(root, _req("POST", "/api/query", {"since": "2999"})).body
    )
    assert everything > 0
    assert none["matched_units"] == 0


@pytest.mark.parametrize(
    ("given", "flag"),
    [
        ({"since": "05.03.2024"}, "--since"),
        ({"until": "März 2024"}, "--until"),
        ({"said_until": "2024-13"}, "--said-until"),
        ({"unanswered": True, "as_of": "2024-02-30"}, "--as-of"),
    ],
)
def test_the_command_exits_non_zero_and_runs_nothing(
    tmp_path, settings_for, capsys, monkeypatch, given, flag
):
    """id: ADR-0008"""
    root = archive(tmp_path)
    from email_to_disk.index import query_command as query_module

    ran = []
    monkeypatch.setattr(query_module, "search", lambda *a, **k: ran.append(1))

    with pytest.raises(SystemExit) as stopped:
        run_query(settings_for(root), args(**given))

    assert stopped.value.code == 1
    assert flag in capsys.readouterr().out
    assert ran == []


def test_a_saved_query_with_a_bad_date_is_refused_on_load(
    tmp_path, settings_for, capsys
):
    """A queries.json written by hand, or before the check, is not run as if it filtered.

    id: ADR-0008
    """
    root = archive(tmp_path)
    (root / SAVED_QUERIES_FILENAME).write_text(
        json.dumps({"queries": {"old": {"since": "05.03.2024"}}}), encoding="utf-8"
    )
    with pytest.raises(SystemExit):
        run_query(settings_for(root), args(load_name="old"))
    assert "--since '05.03.2024'" in capsys.readouterr().out

    loaded = dispatch(root, _req("POST", "/api/query", {"load": "old"}))
    assert loaded.status == 400
