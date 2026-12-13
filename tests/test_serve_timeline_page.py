"""The timeline in `corpus serve`: the page Timeline of the React app."""

from __future__ import annotations

from email_to_disk.serve import http
from email_to_disk.serve.http import dispatch
from tests.test_serve import _req


def test_timeline_is_a_page_of_the_react_app(tmp_path, monkeypatch):
    """id: ADR-0014"""
    app = tmp_path / "app"
    app.mkdir()
    (app / "index.html").write_text("<!doctype html><title>app</title>", "utf-8")
    monkeypatch.setattr(http, "APP_DIR", app)

    response = dispatch(tmp_path, _req("GET", "/timeline"))

    assert response.status == 200
    assert b"<title>app</title>" in response.body
