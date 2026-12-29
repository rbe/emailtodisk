"""An import as a job of rule 4 of rbe/orgme-contract (ADR-2026-12-22-yzx).

``start`` answers at once and a thread runs the import. One import runs at a
time. The jobs are in memory: the archive holds what an import wrote, and the
same import run again takes what is missing, so a restart loses only the report.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
import secrets
import threading
import traceback

from email_to_disk.archive import control
from email_to_disk.run_watch import RunWatch
from email_to_disk.serve.importing import ImportRefused
from email_to_disk.serve.job_output import job_output

QUEUED = "queued"
RUNNING = "running"
DONE = "done"
FAILED = "failed"

#: How many jobs of this server ``GET /jobs/{id}`` still knows.
KEPT_JOBS = 20

RunImport = Callable[[RunWatch], dict]


@dataclass
class ImportJob:
    """One import: its state, how far it is, and what it answered. A ``RunWatch``."""

    root: Path
    steps: tuple[str, ...]
    id: str = field(default_factory=lambda: secrets.token_hex(8))
    state: str = QUEUED
    step: dict | None = None
    progress: float | None = None
    result: dict | None = None
    error: str | None = None
    log: str = ""
    stopping: bool = False
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def report(
        self, step: str, done: int, total: int, part: int = 0, parts: int = 1
    ) -> None:
        with self._lock:
            self.step = {"name": step, "done": done, "total": total}
            if not total and self.progress is None:
                return  # Nothing to count yet: rule 4 says null, not 0.
            in_part = done / total if total else 0.0
            in_step = (part + in_part) / max(parts, 1)
            reached = (self.steps.index(step) + in_step) / len(self.steps)
            # Workers report out of order; the bar never goes back.
            self.progress = round(max(self.progress or 0.0, min(reached, 1.0)), 4)

    def stopped(self) -> bool:
        """A stop of this job, or of ``corpus control --stop``.

        The control file is read here because a files import does not read it.
        ``_end`` consumes the request.
        """
        if not self.stopping and control.read_state(self.root).is_stopping:
            self.stopping = True
        return self.stopping

    def note_stop(self) -> None:
        self.stopping = True

    def body(self) -> dict:
        """The answer of ``GET /jobs/{id}``: rule 4, and the step, the stop request and the log."""
        with self._lock:
            return {
                "id": self.id,
                "state": self.state,
                "progress": self.progress,
                "result": self.result,
                "error": self.error,
                "step": self.step,
                "stopping": self.stopping and self.state == RUNNING,
                "log": self.log,
            }

    def is_over(self) -> bool:
        return self.state in {DONE, FAILED}

    def request_stop(self) -> bool:
        """Ask the import to end after the item in work. False when it is over.

        ``control`` holds the request too, because mail, ``convert`` and
        ``summarize`` read it there between two items, and a paused run waits
        on that file.
        """
        with self._lock:
            if self.is_over():
                return False
            self.stopping = True
            control.write_state(self.root, control.STOPPING)
            return True

    def run(self, run_import: RunImport) -> None:
        with self._lock:
            self.state = RUNNING
        try:
            result = self._logged(run_import)
        except ImportRefused as refused:
            self._end(FAILED, error=refused.message)
        except BaseException as exc:  # noqa: BLE001 - the job must not run forever
            self._end(FAILED, error=_unexpected(exc))
        else:
            self._end(DONE, result=result)

    def _logged(self, run_import: RunImport) -> dict:
        """Run the import and keep what it printed, also when it fails."""
        with job_output() as output:
            try:
                return run_import(self)
            finally:
                self.log = output.text()

    def _end(
        self, state: str, *, result: dict | None = None, error: str | None = None
    ) -> None:
        with self._lock:
            if self.stopping:
                # A stop that no step read must not end the next run of a command.
                control.honor_stop(self.root)
            if state == DONE and not self.stopping:
                self.progress = 1.0
            self.result = result
            self.error = error
            self.state = state


def _unexpected(exc: BaseException) -> str:
    """The error for a person; the place goes to the terminal, the message to neither."""
    name = type(exc).__name__
    where = traceback.extract_tb(exc.__traceback__)[-1]
    print(
        f"corpus serve: an import failed with {name} at "
        f"{Path(where.filename).name}:{where.lineno}"
    )
    return (
        f"The import failed ({name}). What it wrote before is in the archive; run "
        "it again for the rest. The terminal running corpus serve says where it failed."
    )


class ImportJobs:
    """The imports of this server, at most one of them running."""

    def __init__(self) -> None:
        self._jobs: dict[str, ImportJob] = {}
        self._threads: dict[str, threading.Thread] = {}
        self._lock = threading.Lock()

    def start(
        self, root: Path, steps: tuple[str, ...], run_import: RunImport
    ) -> ImportJob:
        """Start the import. Raises ``ImportRefused`` (409) while one runs."""
        job = ImportJob(Path(root), steps)
        thread = threading.Thread(
            target=job.run, args=(run_import,), name="import-job", daemon=True
        )
        with self._lock:
            if self._running() is not None:
                raise ImportRefused(
                    409, "An import runs already. Wait until it ends, or stop it."
                )
            self._jobs[job.id] = job
            self._threads[job.id] = thread
            for old in list(self._jobs)[:-KEPT_JOBS]:
                del self._jobs[old], self._threads[old]
            thread.start()
        return job

    def _running(self) -> ImportJob | None:
        return next((job for job in self._jobs.values() if not job.is_over()), None)

    def running(self) -> ImportJob | None:
        with self._lock:
            return self._running()

    def leave(self) -> bool:
        """The server ends. True when an import was running.

        Its thread ends with the process, so a stop that it has not obeyed yet
        is deleted here: it must not end the next command on this archive.
        """
        job = self.running()
        if job is not None and job.stopping:
            control.honor_stop(job.root)
        return job is not None

    def find(self, job_id: str) -> ImportJob | None:
        with self._lock:
            return self._jobs.get(job_id)

    def latest(self) -> ImportJob | None:
        """The import that runs, or the last one of this server."""
        with self._lock:
            return next(reversed(self._jobs.values()), None)

    def wait(self, job_id: str, timeout: float) -> None:
        """Until the thread of this job has ended, at most ``timeout`` seconds."""
        with self._lock:
            thread = self._threads.get(job_id)
        if thread is not None:
            thread.join(timeout)


#: One server process has one archive, so its imports are one list.
JOBS = ImportJobs()
