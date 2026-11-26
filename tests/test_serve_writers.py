"""One writer at a time in the workshop (review RW4).

The server is threaded. Before the write lock, concurrent people saves each
read ``people.json``, changed it and wrote it back, so all but one change could
be lost, and two index builds collided on one temporary file. Tests call
``dispatch`` from threads, which is exactly what the HTTP wrapper does.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path

from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.index.build import build_index
from email_to_disk.index.people import MANUAL_PEOPLE_FILENAME
from email_to_disk.index.schema import index_path
from email_to_disk.serve.http import ServeRequest, dispatch
from tests.test_index_query import event, unit

NAMES = [f"Person {n}" for n in range(8)]
STATIC = (
    Path(__file__).resolve().parents[1] / "src" / "email_to_disk" / "serve" / "static"
)


def request(method: str, path: str, body: dict | None = None) -> ServeRequest:
    raw = json.dumps(body).encode("utf-8") if body is not None else b""
    return ServeRequest(
        method, path, raw, {"Host": "127.0.0.1:8765"}, "127.0.0.1", 8765
    )


def archive(root: Path) -> Path:
    unit(root, "2024-01-15_0930_a_1001", [], [event(actors=(name,)) for name in NAMES])
    build_index(ArchiveStorage(root))
    (root / MANUAL_PEOPLE_FILENAME).write_text(
        json.dumps(
            {
                "people": [{"name": name, "aliases": [name]} for name in NAMES],
                "review": [],
                "ignore": [],
            }
        ),
        encoding="utf-8",
    )
    return root


def all_at_once(work) -> list:
    """Run ``work(i)`` on eight threads released together."""
    start = threading.Barrier(len(NAMES))
    results: list = [None] * len(NAMES)

    def run(i: int) -> None:
        start.wait()
        results[i] = work(i)

    threads = [threading.Thread(target=run, args=(i,)) for i in range(len(NAMES))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return results


def test_eight_concurrent_people_saves_all_land(tmp_path):
    """id: ADR-0009"""
    root = archive(tmp_path)

    responses = all_at_once(
        lambda i: dispatch(
            root, request("POST", "/api/people/ignore", {"name": NAMES[i]})
        )
    )

    assert [response.status for response in responses] == [200] * len(NAMES)
    document = json.loads((root / MANUAL_PEOPLE_FILENAME).read_text(encoding="utf-8"))
    assert sorted(document["ignore"]) == sorted(NAMES)
    assert document["people"] == []


def test_concurrent_index_builds_all_succeed_and_leave_one_index(tmp_path):
    """id: ADR-0009"""
    root = archive(tmp_path)

    responses = all_at_once(lambda i: dispatch(root, request("POST", "/api/index", {})))

    assert [response.status for response in responses] == [200] * len(NAMES)
    assert index_path(root).is_file()
    assert not list(root.glob("*.building"))


def test_a_query_is_not_made_to_wait_for_a_writer(tmp_path):
    """Reads stay concurrent: a query POST does not take the write lock.

    id: ADR-0009
    """
    import email_to_disk.serve.http as http

    root = archive(tmp_path)
    with http._WRITE_LOCK:  # a long write in progress
        answered = dispatch(root, request("POST", "/api/query", {}))
    assert answered.status == 200


def test_a_write_button_is_disabled_while_its_request_is_in_flight():
    """id: ADR-0009"""
    util = (STATIC / "util.js").read_text(encoding="utf-8")
    assert "export function whileBusy(button, work)" in util
    assert "button.disabled = true" in util
    timeline = (STATIC / "timeline.js").read_text(encoding="utf-8")
    assert "whileBusy(save, () => saveNote(form))" in timeline
    redo = (STATIC / "redo.js").read_text(encoding="utf-8")
    assert "whileBusy(button, () => redoAction(" in redo
    imports = (STATIC / "import.js").read_text(encoding="utf-8")
    assert imports.count("whileBusy(event.currentTarget") == 4
