"""Workshop import: the four acquisition commands, from loopback.

Same writers as the CLI. ``process`` is convert-then-summarize of only the
units this run wrote; the rest of the archive is not walked. ``prepare_import``
refuses a request that cannot start; what it returns is the import itself,
which runs as a job (``serve.import_jobs``).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path

from email_to_disk.archive.units import REGISTER_CORRESPONDENCE, REGISTER_KNOWLEDGE
from email_to_disk.run_watch import RunWatch
from email_to_disk.serve.bind import container_bind_is_open
from email_to_disk.serve.job_output import job_output

IMPORT_KINDS = frozenset({"imap", "files", "chat", "url"})
_SOURCE_MISSING = {
    "files": "A directory path is required.",
    "chat": "A chat export path is required.",
    "url": "A https:// URL is required.",
}


class ImportRefused(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


@dataclass(frozen=True)
class ImportRequest:
    """The body of ``POST /api/import``, read once."""

    kind: str
    source: str
    process: bool
    knowledge: bool
    refresh: bool


def import_request(payload: dict) -> ImportRequest:
    """The request, or ``ImportRefused`` (400) for one that names no import."""
    kind = str(payload.get("kind") or "").strip()
    if kind not in IMPORT_KINDS:
        raise ImportRefused(400, "kind must be imap, files, chat or url.")
    source = str(payload.get("source") or "").strip()
    if not source and kind in _SOURCE_MISSING:
        raise ImportRefused(400, _SOURCE_MISSING[kind])
    return ImportRequest(
        kind=kind,
        source=source,
        process=bool(payload.get("process")),
        knowledge=bool(payload.get("knowledge")),
        refresh=bool(payload.get("refresh")),
    )


def import_runs_here() -> bool:
    """False in the container image, which has no model, no OCR, and no Keychain (ADR-0019)."""
    return not container_bind_is_open()


def prepare_import(
    root: Path, request: ImportRequest, settings
) -> Callable[[RunWatch], dict]:
    """The import as a function of its watch. Raises ``ImportRefused`` when none can run here."""
    if not import_runs_here():
        raise ImportRefused(
            503,
            "This is the container image of corpus serve. It has no model, no OCR "
            "and no Keychain, so it runs no import. Import with corpus on the Mac.",
        )
    if settings is None:
        raise ImportRefused(503, "corpus serve needs pipeline settings to import.")
    job_settings = replace(settings, output_dir=Path(root))
    return lambda watch: _run_import(job_settings, request, watch)


def _run_import(settings, request: ImportRequest, watch: RunWatch) -> dict:
    """Run one import and answer what it made. Raises ``ImportRefused`` with a text for a person."""
    with job_output() as output:
        created = _acquire(settings, request, watch)
        processed = request.process and not watch.stopped()
        if processed:
            _process(settings, created, watch)
    return {
        "kind": request.kind,
        "created": created,
        "processed": processed,
        "stopped": watch.stopped(),
        "log": output.text(),
    }


def _acquire(settings, request: ImportRequest, watch: RunWatch) -> list[str]:
    """The new units of one import kind.

    Every import refuses while ``corpus nest`` has something to move
    (``RelocationRefused``). The operator needs the refusal's own text: it
    names what is still to move and the command that moves it.
    """
    from email_to_disk.archive.nest_mail import RelocationRefused

    try:
        if request.kind == "imap":
            return _import_imap(settings, watch)
        if request.kind == "files":
            return _import_files(settings, request, watch)
        if request.kind == "chat":
            return _import_chat(settings, request, watch)
        return _import_url(settings, request)
    except RelocationRefused as exc:
        raise ImportRefused(409, exc.message) from exc


def _process(settings, created: list[str], watch: RunWatch) -> None:
    from email_to_disk.acquire.process import process_new_units
    from email_to_disk.convert.speech import UnknownEngine

    try:
        process_new_units(settings, created, watch)
    except UnknownEngine as exc:
        # The import is on disk; say so, since the answer is an error.
        units = "1 unit was" if len(created) == 1 else f"{len(created):,} units were"
        raise ImportRefused(
            400,
            f"{exc}. {units} imported; nothing was converted or summarized.",
        ) from exc


def _import_imap(settings, watch: RunWatch) -> list[str]:
    """``import-imap``. Its two refusals arrive as two different errors.

    Both raise ``SystemExit`` for the command line. ``RelocationRefused`` is
    passed up to the refusal every import kind answers with; any other exit is a
    configuration gap.
    """
    from email_to_disk.acquire.mail_exporter import export_emails
    from email_to_disk.archive.nest_mail import RelocationRefused

    try:
        created = export_emails(settings, watch)
    except RelocationRefused:
        raise
    except SystemExit as exc:
        raise ImportRefused(
            400,
            "IMAP is not configured. Set imap.server, imap.username and "
            "imap.folders in config.json.",
        ) from exc
    return list(created or [])


def _import_files(settings, request: ImportRequest, watch: RunWatch) -> list[str]:
    from email_to_disk.acquire.importer import run_import

    plan = run_import(
        settings,
        request.source,
        register=REGISTER_KNOWLEDGE if request.knowledge else REGISTER_CORRESPONDENCE,
        watch=watch,
    )
    return list(plan.created)


def _import_chat(settings, request: ImportRequest, watch: RunWatch) -> list[str]:
    from email_to_disk.acquire.chat.importer import run_chat_import

    report = run_chat_import(
        settings, request.source, refresh=request.refresh, watch=watch
    )
    return list(report.created)


def _import_url(settings, request: ImportRequest) -> list[str]:
    from email_to_disk.acquire.import_url import UrlImportError, run_url_import

    try:
        unit_dir = run_url_import(settings, request.source, knowledge=request.knowledge)
    except UrlImportError as exc:
        raise ImportRefused(400, str(exc)) from exc
    if unit_dir is None:
        return []
    from email_to_disk.archive.storage import ArchiveStorage

    return [
        ArchiveStorage(settings.output_dir, zone=settings.time_zone).relative_dir(
            unit_dir
        )
    ]
