"""Workshop import: the four acquisition commands, from loopback.

Same writers as the CLI. ``process`` is convert-then-summarize of only the
units this run wrote — the rest of the archive is not walked. An import
refused until ``corpus nest`` has run answers 409 with the refusal's text.
"""

from __future__ import annotations

from contextlib import redirect_stdout
from dataclasses import replace
from io import StringIO
from pathlib import Path

from email_to_disk.archive.units import REGISTER_CORRESPONDENCE, REGISTER_KNOWLEDGE


def run_workshop_import(root: Path, payload: dict, settings) -> dict:
    """Run one import kind. Raises ``ImportRefused`` for a 400-class problem.

    Every import refuses while ``corpus nest`` has something to move
    (``RelocationRefused``). That is a conflict with the archive, not a bad
    request, and the operator needs the refusal's own text: it names what is
    still to move and the command that moves it.
    """
    from email_to_disk.archive.nest_mail import RelocationRefused

    if settings is None:
        raise ImportRefused(
            503,
            "corpus serve needs pipeline settings to import.",
        )
    kind = str(payload.get("kind") or "").strip()
    if kind not in {"imap", "files", "chat", "url"}:
        raise ImportRefused(400, "kind must be imap, files, chat or url.")
    process = bool(payload.get("process"))
    knowledge = bool(payload.get("knowledge"))
    refresh = bool(payload.get("refresh"))
    source = str(payload.get("source") or "").strip()
    job = replace(settings, output_dir=Path(root))
    log = StringIO()
    created: list[str] = []
    with redirect_stdout(log):
        try:
            if kind == "imap":
                created = _import_imap(job)
            elif kind == "files":
                created = _import_files(job, source, knowledge)
            elif kind == "chat":
                created = _import_chat(job, source, refresh)
            else:
                created = _import_url(job, source, knowledge)
        except RelocationRefused as exc:
            raise ImportRefused(409, exc.message) from exc
        if process:
            from email_to_disk.acquire.process import process_new_units

            from email_to_disk.convert.speech import UnknownEngine

            try:
                process_new_units(job, created)
            except UnknownEngine as exc:
                # The import is on disk; say so, since the answer is an error.
                units = (
                    "1 unit was"
                    if len(created) == 1
                    else f"{len(created):,} units were"
                )
                raise ImportRefused(
                    400,
                    f"{exc}. {units} imported; nothing was converted or summarized.",
                ) from exc
    return {
        "kind": kind,
        "created": created,
        "processed": process,
        "log": log.getvalue(),
    }


class ImportRefused(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def _import_imap(settings) -> list[str]:
    """``import-imap``. Its two refusals arrive as two different errors.

    Both raise ``SystemExit`` for the command line. ``RelocationRefused`` is
    passed up to the 409 every import kind answers with; any other exit is a
    configuration gap.
    """
    from email_to_disk.acquire.mail_exporter import export_emails
    from email_to_disk.archive.nest_mail import RelocationRefused

    try:
        created = export_emails(settings)
    except RelocationRefused:
        raise
    except SystemExit as exc:
        raise ImportRefused(
            400,
            "IMAP is not configured. Set imap.server, imap.username and "
            "imap.folders in config.json.",
        ) from exc
    return list(created or [])


def _import_files(settings, source: str, knowledge: bool) -> list[str]:
    if not source:
        raise ImportRefused(400, "A directory path is required.")
    from email_to_disk.acquire.importer import run_import

    plan = run_import(
        settings,
        source,
        register=REGISTER_KNOWLEDGE if knowledge else REGISTER_CORRESPONDENCE,
    )
    return list(plan.created)


def _import_chat(settings, source: str, refresh: bool) -> list[str]:
    if not source:
        raise ImportRefused(400, "A chat export path is required.")
    from email_to_disk.acquire.chat.importer import run_chat_import

    report = run_chat_import(settings, source, refresh=refresh)
    return list(report.created)


def _import_url(settings, url: str, knowledge: bool) -> list[str]:
    if not url:
        raise ImportRefused(400, "A https:// URL is required.")
    from email_to_disk.acquire.import_url import UrlImportError, run_url_import

    try:
        unit_dir = run_url_import(settings, url, knowledge=knowledge)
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
