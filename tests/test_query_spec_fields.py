"""The facts per ``QuerySpec`` field, from which the field lists are computed.

A new filter is one field with its metadata. The saved question, the payload
reader of the browser page, the command line, ``is_empty`` and the record-only
and date checks read the lists computed from those facts.
"""

from __future__ import annotations

from dataclasses import fields

from email_to_disk.cli import build_parser
from email_to_disk.index.query_spec import (
    LIST_FIELD_NAMES,
    QUALIFIER,
    QUESTION,
    QUESTION_FIELDS,
    SAVED_FIELDS,
    SETTING,
    QuerySpec,
    spec_from_args,
)
from email_to_disk.index.saved_queries import spec_from_payload, spec_to_payload
from email_to_disk.serve.http import _value_problem


def test_each_field_names_its_part():
    """id: ADR-0008"""
    parts = {f.name: f.metadata["part"] for f in fields(QuerySpec)}
    assert set(parts.values()) == {QUESTION, QUALIFIER, SETTING}
    assert [f.name for f in SAVED_FIELDS] == [
        name for name, part in parts.items() if part in (QUESTION, QUALIFIER)
    ]


def test_a_question_field_alone_makes_the_spec_not_empty():
    """id: ADR-0008"""
    for spec_field in QUESTION_FIELDS:
        value = _set_value(spec_field.default)
        assert not QuerySpec(**{spec_field.name: value}).is_empty, spec_field.name


def test_a_qualifier_alone_keeps_the_spec_empty_but_is_saved():
    """id: ADR-0008"""
    for spec_field in SAVED_FIELDS:
        if spec_field.metadata["part"] != QUALIFIER:
            continue
        spec = QuerySpec(**{spec_field.name: _set_value(spec_field.default)})
        assert spec.is_empty, spec_field.name
        assert spec.holds_saved_field, spec_field.name
        assert spec_field.name in spec_to_payload(spec)


def test_a_setting_is_never_saved():
    """id: ADR-0008"""
    for spec_field in fields(QuerySpec):
        if spec_field.metadata["part"] != SETTING:
            continue
        value = _changed_value(spec_field.default)
        spec = QuerySpec(**{spec_field.name: value})
        assert spec_to_payload(spec) == {}, spec_field.name
        assert not spec.holds_saved_field, spec_field.name


def test_every_saved_field_survives_a_round_trip_through_the_payload():
    """id: ADR-0008"""
    spec = QuerySpec(**{f.name: _set_value(f.default) for f in SAVED_FIELDS})
    again = spec_from_payload(spec_to_payload(spec), near_miss_threshold=0.8, limit=25)
    assert again == spec


def test_every_saved_field_is_an_option_of_corpus_query():
    """id: ADR-0008"""
    args = build_parser().parse_args(["query"])
    assert [f.name for f in SAVED_FIELDS if not hasattr(args, f.name)] == []
    assert spec_from_args(args) == QuerySpec()


def test_the_browser_page_reads_each_list_filter_as_a_list():
    """id: ADR-0008"""
    assert LIST_FIELD_NAMES == {
        f.name for f in SAVED_FIELDS if isinstance(f.default, tuple)
    }
    for name in LIST_FIELD_NAMES:
        assert _value_problem({name: [{"not": "text"}]}) == (
            f"{name} must be text or a list of text."
        )


def _set_value(default):
    if isinstance(default, tuple):
        return ("2024",)
    if isinstance(default, bool):
        return True
    return "2024"


def _changed_value(default):
    if isinstance(default, bool):
        return not default
    if isinstance(default, (int, float)):
        return default + 1
    return "changed"
