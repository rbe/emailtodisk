"""The query in `corpus serve`: the page Query of the React app."""

from __future__ import annotations

import json

from email_to_disk.serve import http
from email_to_disk.serve.http import dispatch
from tests.test_query_outcomes import archive
from tests.test_serve import _req


def test_query_is_a_page_of_the_react_app(tmp_path, monkeypatch):
    """id: ADR-0014"""
    app = tmp_path / "app"
    app.mkdir()
    (app / "index.html").write_text("<!doctype html><title>app</title>", "utf-8")
    monkeypatch.setattr(http, "APP_DIR", app)

    response = dispatch(tmp_path, _req("GET", "/query"))

    assert response.status == 200
    assert b"<title>app</title>" in response.body


def test_the_server_reads_the_grade_and_the_day_that_the_page_sends(tmp_path):
    """The names are those of `ui/src/query/form.ts`.

    id: ADR-0009
    """
    asked = {"unanswered": True, "grade": "near_miss", "as_of": "2030-01"}

    answered = dispatch(archive(tmp_path), _req("POST", "/api/query", asked))

    assert answered.status == 200, answered.body
    body = json.loads(answered.body)
    assert body["minimum_grade"] == "near_miss"
    assert body["overdue"]["as_of"] == "2030-01"
