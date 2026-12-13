"""``shared/openapi.json`` names each route of ``corpus serve`` under ``/api`` (ADR-2026-12-13-r22).

The routes are Python and the contract file is JSON. These tests read both
and fail when one names a route that the other does not.
"""

from __future__ import annotations

import json
from pathlib import Path
import re

from email_to_disk.index.webpage_view import ROUTE as WEBPAGE_ROUTE
from email_to_disk.serve import http as serve_http

REPOSITORY = Path(__file__).resolve().parent.parent
CONTRACT_FILE = REPOSITORY / "shared" / "openapi.json"
SERVE_SOURCES = (REPOSITORY / "src" / "email_to_disk" / "serve").glob("*.py")
API_LITERAL = re.compile(r'"(/api/[a-z/-]*[a-z])"')


def _operations() -> set[tuple[str, str]]:
    paths = json.loads(CONTRACT_FILE.read_text(encoding="utf-8"))["paths"]
    return {
        (method.upper(), path)
        for path, item in paths.items()
        for method in item
        if method in {"get", "post", "put", "patch", "delete"}
    }


def _api_paths_in_the_code() -> set[str]:
    found = {WEBPAGE_ROUTE}
    for source in SERVE_SOURCES:
        found.update(API_LITERAL.findall(source.read_text(encoding="utf-8")))
    return found


def _answered(method: str, path: str) -> bool:
    return any(route.answers(method, path) for route in serve_http._ROUTES)


def test_the_contract_file_names_each_api_path_of_the_code():
    """id: ADR-2026-12-13-r22"""
    described = {path for _, path in _operations() if path.startswith("/api")}
    assert described == _api_paths_in_the_code()


def test_the_server_answers_each_operation_of_the_contract_file():
    """id: ADR-2026-12-13-r22"""
    missing = sorted(op for op in _operations() if not _answered(*op))
    assert missing == []


def test_each_exact_api_route_is_in_the_contract_file():
    """id: ADR-2026-12-13-r22"""
    operations = _operations()
    exact = {
        (route.method, path)
        for route in serve_http._ROUTES
        for path in route.paths
        if path == "/health" or path.startswith("/api")
    }
    assert exact - operations == set()
