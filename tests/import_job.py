"""Start an import job of ``corpus serve`` in a test and wait for its end."""

from __future__ import annotations

import json
from pathlib import Path

from email_to_disk.serve.http import ServeRequest, dispatch
from email_to_disk.serve.import_jobs import JOBS

#: Longer than any import of a test; a job that hangs fails its test instead.
PATIENCE_SECONDS = 30


def call(root: Path, method: str, path: str, payload: dict | None = None, **context):
    """``(status, body)`` of one request of the workshop."""
    request = ServeRequest(
        method=method,
        path=path,
        body=json.dumps(payload or {}).encode("utf-8"),
        headers={"Host": "127.0.0.1:8447"},
    )
    response = dispatch(root, request, **context)
    return response.status, json.loads(response.body)


def started_import(root: Path, payload: dict, settings) -> str:
    status, body = call(root, "POST", "/api/import", payload, settings=settings)
    assert status == 202, body
    return body["id"]


def ended_job(root: Path, job_id: str) -> dict:
    """The body of ``GET /jobs/{id}`` after the job has ended."""
    JOBS.wait(job_id, PATIENCE_SECONDS)
    status, body = call(root, "GET", f"/jobs/{job_id}")
    assert status == 200, body
    assert body["state"] in {"done", "failed"}, body
    return body


def finished_import(root: Path, payload: dict, settings) -> dict:
    return ended_job(root, started_import(root, payload, settings))
