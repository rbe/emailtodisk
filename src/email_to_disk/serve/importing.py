"""Workshop import: the four acquisition commands, from loopback.

Same writers as the CLI. ``process`` is convert-then-summarize of only the
units this run wrote; the rest of the archive is not walked. ``prepare_import``
refuses a request that cannot start; what it returns is the import itself,
which runs as a job (``serve.import_jobs``).

serve reads documents and chats only below the folder of ``CORPUS_IMPORT_DIR``
(ADR-2026-12-22-yzx), on the host and in the container image, and it fetches
a web page only from a public address. A request that reaches serve can so
not copy any folder of the machine, or a page of the local network, into the
archive and read it back. ``make run`` mounts the folder read-only at the path
that it has on the host. So the owner types the path of the host, and the
archive records it. The commands ``import-files``, ``import-chat`` and
``import-url`` in a terminal have no such limit.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
import os
from pathlib import Path

from email_to_disk.archive.units import REGISTER_CORRESPONDENCE, REGISTER_KNOWLEDGE
from email_to_disk.run_watch import (
    STEP_ACQUIRE,
    STEP_CONVERT,
    STEP_SUMMARIZE,
    RunWatch,
)
from email_to_disk.serve.bind import container_bind_is_open
from email_to_disk.serve.subsystem import SUBSYSTEM_DIR_ENV

IMPORT_KINDS = frozenset({"imap", "files", "chat", "url"})
#: The kinds that read a folder of the machine.
_FOLDER_KINDS = frozenset({"files", "chat"})
#: The one folder that serve may import documents and chats from.
IMPORT_DIR_ENV = "CORPUS_IMPORT_DIR"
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


@dataclass(frozen=True)
class ImportPlace:
    """What this server can import, and from where."""

    kinds: frozenset[str]
    #: The one folder that documents and chats come from; None is no folder.
    folder: Path | None = None

    def body(self) -> dict:
        return {
            "available": bool(self.kinds),
            "kinds": sorted(self.kinds),
            "folder": str(self.folder) if self.folder else None,
        }


def import_place() -> ImportPlace:
    """The web and one named folder; on the host also the mailbox."""
    in_image = container_bind_is_open()
    if in_image and os.environ.get(SUBSYSTEM_DIR_ENV, "").strip():
        # The pod of OrgMe has no page Import and mounts no folder.
        return ImportPlace(frozenset())
    # The image cannot read the password of the mailbox from the Keychain.
    kinds = frozenset({"url"}) if in_image else frozenset({"url", "imap"})
    folder = os.environ.get(IMPORT_DIR_ENV, "").strip()
    if not folder:
        return ImportPlace(kinds)
    return ImportPlace(kinds | _FOLDER_KINDS, Path(folder))


def prepare_import(
    root: Path, request: ImportRequest, settings
) -> Callable[[RunWatch], dict]:
    """The import as a function of its watch. Raises ``ImportRefused`` when it cannot run here."""
    place = import_place()
    if request.kind not in place.kinds:
        raise ImportRefused(503, _not_here(request.kind, place))
    if settings is None:
        raise ImportRefused(503, "corpus serve needs pipeline settings to import.")
    here = _placed(request, place)
    job_settings = replace(settings, output_dir=Path(root))
    return lambda watch: _run_import(job_settings, here, watch)


def import_steps(request: ImportRequest) -> tuple[str, ...]:
    """The steps that this import counts its progress in."""
    if not request.process:
        return (STEP_ACQUIRE,)
    return (STEP_ACQUIRE, STEP_CONVERT, STEP_SUMMARIZE)


def _not_here(kind: str, place: ImportPlace) -> str:
    if not place.kinds:
        return "emailtodisk runs in the pod of OrgMe here and runs no import."
    if kind == "imap":
        return (
            "The container cannot read the password of the mailbox from the "
            'Keychain. Run make corpus ARGS="import-imap --archive-dir /path/to/archive" '
            "in a terminal, with the ARCHIVE_DIR of this archive. It asks for the password."
        )
    if not container_bind_is_open():
        return (
            "corpus serve reads documents and chats only below one folder, and "
            f"none is named. Set {IMPORT_DIR_ENV}=/path/to/folder and start "
            "corpus serve again."
        )
    return (
        "The container sees no folder of this machine. Start it again with "
        "make run IMPORT_DIR=/path/to/folder and the ARCHIVE_DIR of this archive."
    )


def _placed(request: ImportRequest, place: ImportPlace) -> ImportRequest:
    """The request with a source below the folder of ``place``, or ``ImportRefused`` (400)."""
    if place.folder is None or request.kind not in _FOLDER_KINDS:
        return request
    source = Path(os.path.normpath(place.folder / request.source))
    # resolve() follows a link, which the import would follow too.
    if not source.resolve().is_relative_to(place.folder.resolve()):
        raise ImportRefused(
            400, f"corpus serve reads only {place.folder} and what is in it."
        )
    if not source.exists():
        raise ImportRefused(400, f"{source} does not exist.")
    return replace(request, source=str(source))


@dataclass(frozen=True)
class _Acquired:
    created: list[str]
    #: Units that could not be read or stored, each named in the log.
    failed: int = 0


def _run_import(settings, request: ImportRequest, watch: RunWatch) -> dict:
    """Run one import and answer what it made. Raises ``ImportRefused`` with a text for a person.

    What could be imported is on disk, converted and summarized before a failure
    of a part is raised: the page shows a finished job as a success.
    """
    acquired = _acquire(settings, request, watch)
    created = acquired.created
    processed = request.process and not watch.stopped()
    faults = [_not_imported(acquired)] if acquired.failed else []
    if processed:
        try:
            faults += _process(settings, created, watch)
        except ImportRefused as refused:
            raise ImportRefused(
                refused.status, " ".join([*faults, refused.message])
            ) from refused
    if faults:
        stopped = "The import was stopped. " if watch.stopped() else ""
        raise ImportRefused(
            500,
            f"{stopped}{_units(created)} imported. {' '.join(faults)} "
            "The log names each.",
        )
    return {
        "kind": request.kind,
        "created": created,
        "processed": processed,
        "stopped": watch.stopped(),
    }


def _units(created: list[str]) -> str:
    return "1 unit was" if len(created) == 1 else f"{len(created):,} units were"


def _not_imported(acquired: _Acquired) -> str:
    return (
        f"{acquired.failed:,} could not be read or stored; "
        "run the same import again to try them again."
    )


def _acquire(settings, request: ImportRequest, watch: RunWatch) -> _Acquired:
    """The new units of one import kind.

    Every import refuses while ``corpus nest`` has something to move
    (``RelocationRefused``). The operator needs the refusal's own text: it
    names what is still to move and the command that moves it.
    """
    from email_to_disk.acquire.chat.state import ChatStateUnreadable
    from email_to_disk.archive.nest_mail import RelocationRefused

    try:
        if request.kind == "imap":
            return _Acquired(_import_imap(settings, watch))
        if request.kind == "files":
            return _import_files(settings, request, watch)
        if request.kind == "chat":
            return _import_chat(settings, request, watch)
        return _Acquired(_import_url(settings, request))
    except (ChatStateUnreadable, RelocationRefused) as exc:
        raise ImportRefused(409, exc.message) from exc


def _process(settings, created: list[str], watch: RunWatch) -> list[str]:
    """Convert and summarize the new units. Answers what failed, as sentences."""
    from email_to_disk.acquire.process import process_new_units
    from email_to_disk.convert.speech import UnknownEngine

    # The import is on disk when a later step fails; each error says so.
    units = _units(created)
    try:
        outcome = process_new_units(settings, created, watch)
    except UnknownEngine as exc:
        raise ImportRefused(
            400,
            f"{exc}. {units} imported; nothing was converted or summarized.",
        ) from exc
    if outcome.ended_because:
        raise ImportRefused(
            503,
            f"{units} imported and converted, and not all summarized. {outcome.ended_because}\n"
            "Correct that, then run make corpus "
            'ARGS="summarize --archive-dir /path/to/archive".',
        )
    faults = []
    if outcome.failed or outcome.unreadable:
        faults.append(
            f"{outcome.failed + outcome.unreadable:,} could not be summarized."
        )
    if outcome.unrendered:
        faults.append(
            f"{outcome.unrendered:,} have an analysis and no unit_summary.md; "
            "corpus render writes it."
        )
    return faults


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


def _import_files(settings, request: ImportRequest, watch: RunWatch) -> _Acquired:
    from email_to_disk.acquire.importer import run_import

    plan = run_import(
        settings,
        request.source,
        register=REGISTER_KNOWLEDGE if request.knowledge else REGISTER_CORRESPONDENCE,
        watch=watch,
    )
    return _Acquired(list(plan.created), len(plan.failed))


def _import_chat(settings, request: ImportRequest, watch: RunWatch) -> _Acquired:
    from email_to_disk.acquire.chat.importer import run_chat_import

    report = run_chat_import(
        settings, request.source, refresh=request.refresh, watch=watch
    )
    if report.refusal:
        # Another try of the same import cannot help, so it is no failed unit.
        raise ImportRefused(400, f"Nothing was imported: {report.refusal}")
    return _Acquired(list(report.created), report.failed)


def _import_url(settings, request: ImportRequest) -> list[str]:
    from email_to_disk.acquire.import_url import UrlImportError, run_url_import

    try:
        unit_dir = run_url_import(
            settings, request.source, knowledge=request.knowledge, public_only=True
        )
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
