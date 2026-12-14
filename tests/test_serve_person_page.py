"""The page of one person in `corpus serve`: the page Person of the React app."""

from __future__ import annotations

from email_to_disk.serve import http
from email_to_disk.serve.http import dispatch
from tests.test_serve import _req


def test_person_is_a_page_of_the_react_app(tmp_path, monkeypatch):
    """id: ADR-0014"""
    app = tmp_path / "app"
    app.mkdir()
    (app / "index.html").write_text("<!doctype html><title>app</title>", "utf-8")
    monkeypatch.setattr(http, "APP_DIR", app)

    response = dispatch(tmp_path, _req("GET", "/person?name=Anna"))

    assert response.status == 200
    assert b"<title>app</title>" in response.body
