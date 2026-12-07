"""Named QuerySpec files: a question you can ask again.

``query`` used to forget the filters when the process exited. ``--save`` /
``--load`` keep them in ``queries.json`` so a UI can later click the same
object. Limit stays an invocation setting; combining --load with extra
filters is refused so two questions cannot silently intersect.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.index.build import build_index
from email_to_disk.index.query_command import run_query
from email_to_disk.index.query_spec import QuerySpec
from email_to_disk.index.saved_queries import (
    SAVED_QUERIES_FILENAME,
    canonical_name,
    spec_from_payload,
    spec_to_payload,
)
from email_to_disk.analysis.schema import EventKind, Participant
from tests.test_index_query import event, unit


def args(**kwargs):
    values = {
        "person": None,
        "sender": None,
        "recipient": None,
        "text": "",
        "kinds": None,
        "since": "",
        "until": "",
        "source_kinds": None,
        "registers": None,
        "verified_only": False,
        "unanswered": False,
        "says_attached": False,
        "unresolved_people": False,
        "grade": "",
        "as_of": "",
        "limit": 25,
        "offset": 0,
        "json": False,
        "save_as": None,
        "load_name": None,
        "list_saved": False,
    }
    values.update(kwargs)
    return SimpleNamespace(**values)


def test_a_handle_is_lowercase_letters_digits_hyphens():
    """id: ADR-0008"""
    assert canonical_name("Payments-2024") == "payments-2024"
    assert canonical_name("menu 1") is None
    assert canonical_name("") is None


def test_empty_filters_are_omitted_from_the_payload():
    """id: ADR-0008"""
    spec = QuerySpec(kinds=("payment",), since="2024-01", limit=10)
    payload = spec_to_payload(spec)
    assert payload == {"kinds": ["payment"], "since": "2024-01"}
    round_trip = spec_from_payload(payload, near_miss_threshold=0.8, limit=50)
    assert round_trip.kinds == ("payment",)
    assert round_trip.since == "2024-01"
    assert round_trip.limit == 50
    assert round_trip.offset == 0
    assert round_trip.person == ()

    paged = spec_from_payload(payload, near_miss_threshold=0.8, limit=25, offset=25)
    assert paged.offset == 25
    assert paged.limit == 25
    assert "offset" not in payload


def test_save_then_load_asks_the_same_question(tmp_path, settings_for, capsys):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Anna Beispiel", "anna@example.test", "sender")],
        [event(kind=EventKind.PAYMENT, quote="the quoted span")],
    )
    unit(
        tmp_path,
        "2024-02-15_0930_b_1002",
        [Participant("Bob Beispiel", "bob@example.test", "sender")],
        [event()],
    )
    build_index(ArchiveStorage(tmp_path))
    settings = settings_for(tmp_path)

    run_query(settings, args(kinds=("payment",), save_as="payments"))
    out = capsys.readouterr().out
    assert "Saved 'payments'" in out
    path = tmp_path / SAVED_QUERIES_FILENAME
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored["queries"]["payments"] == {"kinds": ["payment"]}

    run_query(settings, args(load_name="payments", json=True))
    payload = json.loads(capsys.readouterr().out)
    assert payload["matched_units"] == 1


def test_save_refuses_an_empty_question(tmp_path, settings_for, capsys):
    """id: ADR-0008"""
    settings = settings_for(tmp_path)
    run_query(settings, args(save_as="empty"))
    assert "Nothing to save" in capsys.readouterr().out
    assert not (tmp_path / SAVED_QUERIES_FILENAME).exists()


def test_save_refuses_two_absence_questions(tmp_path, settings_for, capsys):
    """id: ADR-0008"""
    settings = settings_for(tmp_path)
    run_query(
        settings,
        args(unanswered=True, says_attached=True, save_as="both"),
    )
    assert "separate questions" in capsys.readouterr().out
    assert not (tmp_path / SAVED_QUERIES_FILENAME).exists()


def test_load_refuses_extra_filters(tmp_path, settings_for, capsys):
    """id: ADR-0008"""
    (tmp_path / SAVED_QUERIES_FILENAME).write_text(
        json.dumps({"queries": {"payments": {"kinds": ["payment"]}}}),
        encoding="utf-8",
    )
    run_query(settings_for(tmp_path), args(load_name="payments", kinds=("statement",)))
    assert "already is the question" in capsys.readouterr().out


def test_list_prints_names_without_the_index(tmp_path, settings_for, capsys):
    """id: ADR-0008"""
    (tmp_path / SAVED_QUERIES_FILENAME).write_text(
        json.dumps(
            {
                "queries": {
                    "payments": {"kinds": ["payment"]},
                    "anna": {"person": ["Anna"]},
                }
            }
        ),
        encoding="utf-8",
    )
    run_query(settings_for(tmp_path), args(list_saved=True))
    assert capsys.readouterr().out.splitlines() == ["anna", "payments"]


def test_the_flags_are_wired_to_query():
    """id: ADR-0008"""
    from email_to_disk.cli import build_parser

    parsed = build_parser().parse_args(
        ["query", "--kind", "payment", "--save", "Payments-2024"]
    )
    assert parsed.save_as == "Payments-2024"
    loaded = build_parser().parse_args(["query", "--load", "payments", "--list"])
    assert loaded.load_name == "payments"
    assert loaded.list_saved is True
    paged = build_parser().parse_args(["query", "--kind", "payment", "--offset", "25"])
    assert paged.offset == 25
    assert paged.limit == 25
