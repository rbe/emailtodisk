"""An import of the workshop is a job: its state, its progress, and its stop. No socket, no IMAP."""

from __future__ import annotations

from datetime import datetime
import threading

import pytest

from email_to_disk.acquire import importer
from email_to_disk.analysis import pipeline
from email_to_disk.analysis.pipeline import SummarizeOutcome
from email_to_disk.archive import control
from email_to_disk.convert import driver
from email_to_disk.run_watch import STEP_ACQUIRE, STEP_CONVERT, STEP_SUMMARIZE
from email_to_disk.serve import job_output as output_module
from email_to_disk.serve.import_jobs import JOBS, ImportJob
from email_to_disk.serve.job_output import job_output, mark_server_thread
from tests.fixtures.chat import ChatExportSpec, ChatLine, write_chat_export
from tests.import_job import (
    PATIENCE_SECONDS,
    call,
    ended_job,
    finished_import,
    started_import,
)

EXPORT_EMAILS = "email_to_disk.acquire.mail_exporter.export_emails"
CREATED = ["acct/folder/2024-01-15_0930_a_1001"]


@pytest.fixture
def archive(tmp_path):
    root = tmp_path / "archive"
    root.mkdir()
    return root


@pytest.fixture
def scans(tmp_path, import_folder):
    """A folder of three example documents: three units."""
    folder = tmp_path / "Scans"
    folder.mkdir()
    for name in ("a", "b", "c"):
        (folder / f"{name}.txt").write_text(f"Example text {name}.", encoding="utf-8")
    return folder


class HeldExport:
    """A mail export that reports 1 of 4 messages and waits until the test lets it end."""

    def __init__(self) -> None:
        self.reported = threading.Event()
        self.may_end = threading.Event()

    def __call__(self, settings, watch) -> list[str]:
        print("Processed UID 1")
        watch.report(STEP_ACQUIRE, 1, 4)
        self.reported.set()
        assert self.may_end.wait(PATIENCE_SECONDS)
        return CREATED


@pytest.fixture
def held_import(archive, settings_for, monkeypatch):
    """A running mail import: ``(id, export)``. It has ended when the test has."""
    export = HeldExport()
    monkeypatch.setattr(EXPORT_EMAILS, export)
    job_id = started_import(
        archive, {"kind": "imap", "process": False}, settings_for(archive)
    )
    assert export.reported.wait(PATIENCE_SECONDS)
    yield job_id, export
    export.may_end.set()
    JOBS.wait(job_id, PATIENCE_SECONDS)


def test_a_running_import_answers_its_progress_and_then_its_result(
    archive, held_import
):
    """id: ADR-2026-12-22-yzx"""
    job_id, export = held_import

    status, running = call(archive, "GET", f"/jobs/{job_id}")

    assert status == 200
    assert running == {
        "id": job_id,
        "state": "running",
        "progress": 0.25,
        "result": None,
        "error": None,
        "step": {"name": "acquire", "done": 1, "total": 4},
        "stopping": False,
        "log": "",
    }
    export.may_end.set()
    ended = ended_job(archive, job_id)
    assert (ended["state"], ended["progress"], ended["error"]) == ("done", 1.0, None)
    assert ended["result"] == {
        "kind": "imap",
        "created": CREATED,
        "processed": False,
        "stopped": False,
    }
    assert ended["log"] == "Processed UID 1\n"


def test_the_page_finds_the_import_that_runs(archive, held_import):
    """id: ADR-2026-12-22-yzx"""
    status, body = call(archive, "GET", "/api/import")

    assert (status, body["available"], body["job"]) == (200, True, held_import[0])


def test_a_second_import_is_refused_while_one_runs(archive, held_import, settings_for):
    """id: ADR-2026-12-22-yzx"""
    status, body = call(
        archive, "POST", "/api/import", {"kind": "imap"}, settings=settings_for(archive)
    )

    assert status == 409
    assert "An import runs already" in body["error"]


@pytest.mark.parametrize(
    "path",
    [
        "/api/reanalyze/convert",
        "/api/reanalyze/summarize",
        "/api/refile",
        "/import/0123456789abcdef/done",
    ],
)
def test_a_write_that_works_on_units_is_refused_while_an_import_runs(
    archive, held_import, settings_for, path
):
    """id: ADR-2026-12-22-yzx"""
    job_id, export = held_import
    settings = settings_for(archive)

    status, body = call(archive, "POST", path, {"path": "x"}, settings=settings)

    assert status == 409
    assert "An import runs." in body["error"]
    export.may_end.set()
    ended_job(archive, job_id)
    after, _ = call(archive, "POST", path, {"path": "x"}, settings=settings)
    assert after != 409


def test_a_saved_query_and_a_person_stay_writable_while_an_import_runs(
    archive, held_import
):
    """id: ADR-2026-12-22-yzx"""
    saved, _ = call(
        archive, "POST", "/api/query/save", {"name": "letters", "spec": {"text": "x"}}
    )

    assert saved == 200
    assert (archive / "queries.json").is_file()
    marked, body = call(archive, "POST", "/api/annotate", {"path": "no/such/unit"})
    assert marked != 409, body


def test_a_stopped_files_import_keeps_what_it_wrote_and_goes_on_later(
    archive, scans, settings_for, monkeypatch
):
    """The stop arrives while the first unit is written; two units are left for the next run.

    id: ADR-2026-12-22-yzx
    """
    real = importer.import_unit
    stops = []

    def stopping_after_the_first(*args, **kwargs):
        if not stops:
            job = JOBS.running()
            assert job is not None
            stops.append(call(archive, "POST", f"/jobs/{job.id}/stop"))
        return real(*args, **kwargs)

    monkeypatch.setattr(importer, "import_unit", stopping_after_the_first)
    payload = {"kind": "files", "source": str(scans), "process": True}
    settings = settings_for(archive)

    first = ended_job(archive, started_import(archive, payload, settings))

    status, body = stops[0]
    assert status == 200
    assert body["stopping"] is True
    assert first["state"] == "done"
    assert first["result"]["stopped"] is True
    assert first["result"]["processed"] is False
    assert len(first["result"]["created"]) == 1
    assert first["progress"] < 1
    assert not control.control_path(archive).exists()

    payload["process"] = False
    second = ended_job(archive, started_import(archive, payload, settings))
    assert len(second["result"]["created"]) == 2
    assert second["result"]["stopped"] is False


def test_a_stop_during_convert_runs_no_summarize(
    archive, scans, settings_for, monkeypatch
):
    """``convert`` deletes the stop request it obeys; the job must not go on to the model.

    id: ADR-2026-12-22-yzx
    """
    (scans / "table.csv").write_text("day,sum\n1,2\n", encoding="utf-8")
    real = driver._extract_or_pass_over

    def stopping(*args, **kwargs):
        job = JOBS.running()
        assert job is not None
        job.request_stop()
        return real(*args, **kwargs)

    def no_model(*args, **kwargs):
        raise AssertionError("summarize ran after the stop")

    monkeypatch.setattr(driver, "_extract_or_pass_over", stopping)
    monkeypatch.setattr(
        "email_to_disk.acquire.process.process_mailbox_timeline", no_model
    )

    job = ended_job(
        archive,
        started_import(
            archive,
            {"kind": "files", "source": str(scans), "process": True},
            settings_for(archive),
        ),
    )

    assert job["state"] == "done", job["error"]
    assert job["result"]["stopped"] is True
    assert job["step"]["name"] == STEP_CONVERT
    assert not control.control_path(archive).exists()


def test_a_stop_of_corpus_control_ends_the_job_before_summarize(
    archive, scans, settings_for, monkeypatch
):
    """id: ADR-2026-12-22-yzx"""
    real = importer.import_unit

    def stopped_in_a_terminal(*args, **kwargs):
        control.write_state(archive, control.STOPPING)
        return real(*args, **kwargs)

    def no_model(*args, **kwargs):
        raise AssertionError("summarize ran after the stop")

    monkeypatch.setattr(importer, "import_unit", stopped_in_a_terminal)
    monkeypatch.setattr(
        "email_to_disk.acquire.process.process_mailbox_timeline", no_model
    )
    (scans / "table.csv").write_text("day,sum\n1,2\n", encoding="utf-8")
    payload = {"kind": "files", "source": str(scans), "process": True}

    job = ended_job(archive, started_import(archive, payload, settings_for(archive)))

    assert job["state"] == "done", job["error"]
    assert job["result"]["stopped"] is True


def test_a_stop_holds_when_another_command_deletes_the_request(
    archive, scans, settings_for, monkeypatch
):
    """id: ADR-2026-12-22-yzx"""
    real = pipeline._analyze_knowledge
    analyzed = []

    def stop_then_lose_the_request(*args, **kwargs):
        job = JOBS.running()
        assert job is not None
        job.request_stop()
        control.clear(archive)
        analyzed.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(pipeline, "_analyze_knowledge", stop_then_lose_the_request)
    payload = {
        "kind": "files",
        "source": str(scans),
        "knowledge": True,
        "process": True,
    }

    job = ended_job(archive, started_import(archive, payload, settings_for(archive)))

    assert job["result"]["stopped"] is True
    assert len(analyzed) == 1


def test_a_server_that_ends_leaves_no_stop_for_the_next_command(archive, held_import):
    """id: ADR-2026-12-22-yzx"""
    call(archive, "POST", f"/jobs/{held_import[0]}/stop")
    assert control.control_path(archive).exists()

    assert JOBS.leave() is True

    assert not control.control_path(archive).exists()


def test_an_import_of_knowledge_reports_its_three_steps(archive, scans, settings_for):
    """Knowledge needs no model, so all three steps run here as they do on the Mac.

    id: ADR-2026-12-22-yzx
    """
    job = ended_job(
        archive,
        started_import(
            archive,
            {
                "kind": "files",
                "source": str(scans),
                "knowledge": True,
                "process": True,
            },
            settings_for(archive),
        ),
    )

    assert job["state"] == "done", job["error"]
    assert job["result"]["processed"] is True
    assert job["step"] == {"name": STEP_SUMMARIZE, "done": 2, "total": 3}
    assert job["progress"] == 1.0
    assert (archive / "MASTER_TIMELINE.md").is_file()


def test_an_unexpected_failure_names_its_type_and_not_its_message(
    archive, settings_for, monkeypatch, capsys
):
    """id: ADR-2026-12-22-yzx"""

    def broken(settings, watch):
        print("Processed UID 1")
        raise OSError("mail of anna@example.test")

    monkeypatch.setattr(EXPORT_EMAILS, broken)

    job = ended_job(
        archive, started_import(archive, {"kind": "imap"}, settings_for(archive))
    )

    assert (job["state"], job["result"]) == ("failed", None)
    assert "The import failed (OSError)" in job["error"]
    assert job["log"] == "Processed UID 1\n"
    terminal = capsys.readouterr().out
    assert "an import failed with OSError at test_serve_import_jobs.py:" in terminal
    assert "anna@example.test" not in job["error"] + terminal


@pytest.mark.parametrize(
    "payload",
    [{"kind": "fax"}, {"kind": "files"}, {"kind": "chat"}, {"kind": "url"}],
)
def test_a_request_that_names_no_import_starts_no_job(archive, settings_for, payload):
    """id: ADR-2026-12-22-yzx"""
    before = JOBS.latest()

    status, _ = call(
        archive, "POST", "/api/import", payload, settings=settings_for(archive)
    )

    assert status == 400
    assert JOBS.latest() is before


@pytest.fixture
def container(monkeypatch):
    """``corpus serve`` as the image starts it, with no folder of the host."""
    monkeypatch.setenv("CORPUS_SERVE_CONTAINER", "1")
    monkeypatch.delenv("CORPUS_IMPORT_DIR", raising=False)
    monkeypatch.delenv("ORGME_SUBSYSTEM_DIR", raising=False)
    return monkeypatch


def _place(root):
    body = call(root, "GET", "/api/import")[1]
    return body["available"], body["kinds"], body["folder"]


def test_the_host_imports_every_kind_and_reads_one_named_folder(archive, monkeypatch):
    """id: ADR-2026-12-22-yzx"""
    monkeypatch.delenv("CORPUS_SERVE_CONTAINER", raising=False)
    monkeypatch.setenv("CORPUS_IMPORT_DIR", "/somewhere")

    assert _place(archive) == (
        True,
        ["chat", "files", "imap", "url"],
        "/somewhere",
    )


@pytest.mark.parametrize("kind", ["files", "chat"])
def test_the_host_without_a_folder_reads_no_folder_of_the_machine(
    archive, settings_for, monkeypatch, kind
):
    """A request that reaches serve cannot copy any folder into the archive.

    id: ADR-2026-12-22-yzx
    """
    monkeypatch.delenv("CORPUS_SERVE_CONTAINER", raising=False)
    monkeypatch.delenv("CORPUS_IMPORT_DIR", raising=False)

    status, body = call(
        archive,
        "POST",
        "/api/import",
        {"kind": kind, "source": "/etc"},
        settings=settings_for(archive),
    )

    assert status == 503
    assert "CORPUS_IMPORT_DIR=/path/to/folder" in body["error"]
    assert _place(archive) == (True, ["imap", "url"], None)


@pytest.mark.parametrize("source", ["/etc", "../other", "link"])
def test_the_host_refuses_a_source_that_is_not_in_its_folder(
    archive, tmp_path, settings_for, monkeypatch, source
):
    """id: ADR-2026-12-22-yzx"""
    monkeypatch.delenv("CORPUS_SERVE_CONTAINER", raising=False)
    folder = tmp_path / "Akten"
    folder.mkdir()
    (tmp_path / "other").mkdir()
    (folder / "link").symlink_to(tmp_path / "other")
    monkeypatch.setenv("CORPUS_IMPORT_DIR", str(folder))

    status, body = call(
        archive,
        "POST",
        "/api/import",
        {"kind": "files", "source": source},
        settings=settings_for(archive),
    )

    assert status == 400
    assert "reads only" in body["error"]


def test_a_web_page_on_a_private_address_is_refused_before_any_fetch(
    archive, settings_for, monkeypatch
):
    """serve fetches only from a public address; the terminal has no such limit.

    id: ADR-2026-12-22-yzx
    """

    def no_fetch(*args, **kwargs):
        raise AssertionError("the refusal comes before any fetch")

    monkeypatch.setattr("email_to_disk.acquire.import_url.fetch_https", no_fetch)

    for source in (
        "https://127.0.0.1:8447/",
        "https://192.168.1.10/",
        "https://[::1]/",
    ):
        job = finished_import(
            archive, {"kind": "url", "source": source}, settings_for(archive)
        )

        assert job["state"] == "failed", source
        assert "only from a public address" in job["error"]
        assert "corpus import-url" in job["error"]


@pytest.mark.parametrize(
    "kind, words",
    [
        ("imap", 'make corpus ARGS="import-imap --archive-dir'),
        ("files", "make run IMPORT_DIR="),
        ("chat", "make run IMPORT_DIR="),
    ],
)
def test_the_container_without_a_folder_imports_only_web_pages(
    archive, settings_for, container, kind, words
):
    """The refusal names what the owner runs instead.

    id: ADR-2026-12-22-yzx
    """
    status, body = call(
        archive,
        "POST",
        "/api/import",
        {"kind": kind, "source": "/x"},
        settings=settings_for(archive),
    )

    assert status == 503
    assert words in body["error"]
    assert _place(archive) == (True, ["url"], None)


def test_the_container_imports_converts_and_summarizes_from_its_folder(
    archive, tmp_path, settings_for, container
):
    """id: ADR-2026-12-22-yzx"""
    summarized = []
    container.setattr(
        "email_to_disk.acquire.process.process_mailbox_timeline",
        lambda settings, only_units, **_: (
            summarized.extend(only_units) or SummarizeOutcome()
        ),
    )
    folder = tmp_path / "Akten"
    (folder / "2024").mkdir(parents=True)
    (folder / "2024" / "note.txt").write_text("Example text", encoding="utf-8")
    container.setenv("CORPUS_IMPORT_DIR", str(folder))

    job = finished_import(
        archive,
        {"kind": "files", "source": str(folder / "2024"), "process": True},
        settings_for(archive),
    )

    assert job["state"] == "done", job
    assert job["progress"] == 1.0
    (unit,) = job["result"]["created"]
    assert (archive / unit / "note.txt").is_file()
    assert summarized == [unit]
    assert "Convert and summarize 1 new unit(s) only." in job["log"]
    assert _place(archive) == (True, ["chat", "files", "url"], str(folder))


@pytest.mark.parametrize(
    "source, words",
    [
        ("/etc", "reads only"),
        ("../other", "reads only"),
        ("missing", "does not exist"),
        ("link", "reads only"),
    ],
)
def test_the_container_refuses_a_source_that_is_not_in_its_folder(
    archive, tmp_path, settings_for, container, source, words
):
    """id: ADR-2026-12-22-yzx"""
    folder = tmp_path / "Akten"
    folder.mkdir()
    (tmp_path / "other").mkdir()
    (folder / "link").symlink_to(tmp_path / "other")
    container.setenv("CORPUS_IMPORT_DIR", str(folder))

    status, body = call(
        archive,
        "POST",
        "/api/import",
        {"kind": "files", "source": source},
        settings=settings_for(archive),
    )

    assert status == 400
    assert words in body["error"]


def test_the_pod_of_orgme_runs_no_import(archive, settings_for, container):
    """id: ADR-2026-12-22-yzx"""
    container.setenv("ORGME_SUBSYSTEM_DIR", str(archive))
    container.setenv("CORPUS_IMPORT_DIR", str(archive))

    status, body = call(
        archive,
        "POST",
        "/api/import",
        {"kind": "url", "source": "https://example.org/"},
        settings=settings_for(archive),
    )

    assert status == 503
    assert "pod of OrgMe" in body["error"]
    assert _place(archive) == (False, [], None)


def test_an_unknown_job_is_not_found_and_an_ended_one_cannot_be_stopped(
    archive, settings_for, monkeypatch
):
    """id: ADR-2026-12-22-yzx"""
    assert call(archive, "GET", "/jobs/none")[0] == 404
    assert call(archive, "POST", "/jobs/none/stop")[0] == 404
    assert call(archive, "POST", "/jobs/none")[0] == 404
    monkeypatch.setattr(EXPORT_EMAILS, lambda settings, watch: [])
    job_id = started_import(archive, {"kind": "imap"}, settings_for(archive))
    ended_job(archive, job_id)

    assert call(archive, "POST", f"/jobs/{job_id}/stop")[0] == 409
    assert not control.control_path(archive).exists()


def test_the_progress_counts_steps_and_folders_and_never_goes_back(tmp_path):
    """id: ADR-2026-12-22-yzx"""
    job = ImportJob(tmp_path, (STEP_ACQUIRE, STEP_CONVERT))
    job.report(STEP_ACQUIRE, 0, 0)
    assert job.body()["progress"] is None

    job.report(STEP_ACQUIRE, 1, 2, part=1, parts=2)
    assert job.body()["progress"] == 0.375
    job.report(STEP_ACQUIRE, 0, 2, part=1, parts=2)
    assert job.body()["progress"] == 0.375
    job.report(STEP_CONVERT, 1, 2)
    assert job.body()["progress"] == 0.75


def test_the_log_keeps_the_last_lines_and_leaves_the_server_its_terminal(
    monkeypatch, capsys
):
    """id: ADR-2026-12-22-yzx"""
    monkeypatch.setattr(output_module, "KEPT_LINES", 2)
    logs = []

    def request_thread():
        mark_server_thread()
        print("a line of the server")

    def job_thread():
        with job_output() as output:
            for number in range(4):
                print("message", number)
            request = threading.Thread(target=request_thread)
            request.start()
            request.join()
            logs.append(output.text())

    job = threading.Thread(target=job_thread)
    job.start()
    job.join()

    assert logs == ["message 2\nmessage 3\n"]
    assert capsys.readouterr().out == "a line of the server\n"


def test_an_import_without_the_ai_service_says_what_is_missing(
    archive, tmp_path, settings_for, import_folder
):
    """The import is not reported as summarized.

    id: ADR-2026-12-22-yzx
    """
    scans = tmp_path / "scans"
    scans.mkdir()
    (scans / "note.txt").write_text("Example text", encoding="utf-8")
    settings = settings_for(archive)
    payload = {"kind": "files", "source": str(scans), "process": True}

    job = ended_job(archive, started_import(archive, payload, settings))

    assert (job["state"], job["result"]) == ("failed", None)
    assert "1 unit was imported and converted, and not all summarized." in job["error"]
    assert "corpus has no access to the AI service" in job["error"]
    assert "summarize --archive-dir" in job["error"]
    (unit,) = archive.rglob("note.txt")
    status, body = call(
        archive,
        "POST",
        "/api/reanalyze/summarize",
        {"path": str(unit.parent.relative_to(archive))},
        settings=settings,
    )
    assert status == 503
    assert "Nothing was summarized." in body["error"]


def test_a_stop_of_corpus_control_ends_a_files_import_and_is_consumed(
    archive, scans, settings_for, monkeypatch
):
    """Without ``process`` no later step reads the request, so the job must.

    id: ADR-2026-12-22-yzx
    """
    real = importer.import_unit

    def stopped_in_a_terminal(*args, **kwargs):
        control.write_state(archive, control.STOPPING)
        return real(*args, **kwargs)

    monkeypatch.setattr(importer, "import_unit", stopped_in_a_terminal)
    payload = {"kind": "files", "source": str(scans), "process": False}

    job = finished_import(archive, payload, settings_for(archive))

    assert job["state"] == "done", job["error"]
    assert job["result"]["stopped"] is True
    assert len(job["result"]["created"]) == 1
    assert not control.control_path(archive).exists()


def test_a_chat_import_with_an_unreadable_state_file_fails_with_the_reason(
    archive, import_folder, settings_for
):
    """id: ADR-2026-12-22-yzx"""
    lines = tuple(
        ChatLine(datetime(2024, 3, 12, 18, minute), "Anna", f"Text {minute}")
        for minute in range(3)
    )
    export = write_chat_export(
        import_folder / "Anna",
        ChatExportSpec(name="Anna", kind="whatsapp", lines=lines),
    )
    (archive / "chat_state.json").write_text('{"Anna": ', encoding="utf-8")

    job = finished_import(
        archive, {"kind": "chat", "source": str(export)}, settings_for(archive)
    )

    assert job["state"] == "failed"
    assert job["error"] == (
        "chat_state.json exists but is not readable JSON. Fix it by hand."
    )
