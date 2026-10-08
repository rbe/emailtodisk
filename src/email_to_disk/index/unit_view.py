"""One archive unit, as a dict the query UI can page to.

``query.search`` returns a page of hits; this is the follow-up for a single
path. It reads the index when one exists (participants, thread mates, the
columns already on ``units``) and ``analysis.json`` / the original body and the summary for
what the index does not store. It never writes.

Each event carries who said it, to whom, about whom and when (feature 40),
which only the index knows. The index numbers a unit's events by their place
in ``analysis.json``, so the join is the unit's path and the event's ordinal -
but only while the index read the analysis that is on disk now. An event whose
indexed row cites another file or quote, or is another kind, is left without
roles and the payload says why (``roles_note``): a party read from someone
else's record would be a wrong answer, not a missing one. No index, or no
rows, leaves the fields empty.

The excerpt is cut at ``EXCERPT_CAP`` characters so a page stays small, and
a cut nobody can see is a lost paragraph. ``unit_detail`` therefore says
whether it cut (``excerpt_truncated``), how long the whole text is
(``excerpt_chars``, characters, not bytes) and which archive-relative file
holds all of it (``excerpt_path``: the body file, or the summary when the
unit has no body text). That path is one ``unit_file`` serves, so the UI can
link to the rest instead of hiding it.

``unit_file`` serves a unit's own files, and some of them are the mail
itself: HTML written by a stranger, SVG or HTML attachments. Rendering them
must not phone anyone or run anything, so every result carries ``FILE_CSP``
for the handler to send. ``default-src 'none'`` refuses remote images, fonts,
frames and fetches (a ``<img src="http://...">`` in a mail is a read
receipt); ``img-src data:`` keeps inline images; ``style-src 'unsafe-inline'``
keeps the mail's own styling; ``sandbox`` runs even a file opened in a tab of
its own without script, in an opaque origin. The iframe's ``sandbox=""``
attribute stays: it covers the preview, the header covers the tab.

The policy has one measured hole: ``<link rel="preconnect">`` opens a
connection to the sender's host whatever the policy says (Chromium, with an
image, a stylesheet and a meta refresh in the same mail all blocked). So an
HTML file is served with every ``<link>`` and every ``<meta http-equiv>``
removed. That is a rendering, not the evidence: the bytes on disk are never
touched, and ``email.eml`` still holds the message as it arrived.
"""

from __future__ import annotations

import mimetypes
import re
import sqlite3
from pathlib import Path
from urllib.parse import quote

from email_to_disk.analysis import store
from email_to_disk.analysis.serde import event_to_dict
from email_to_disk.archive import time_frame
from email_to_disk.archive.provenance import written_sidecars
from email_to_disk.archive.storage import (
    BODY_FILENAME,
    EMAIL_SUMMARY_FILENAME,
    LEGACY_UNIT_METADATA_FILENAME,
    UNIT_METADATA_FILENAME,
    ArchiveStorage,
    _read_unit_kind,
)
from email_to_disk.archive.units import LEGACY_EMAIL_SUMMARY_FILENAME, unit_register
from email_to_disk.index.build import _document_role
from email_to_disk.index.query import open_index, thread_mates
from email_to_disk.index.schema import index_zone
from email_to_disk.index.timeline import record_statements, unstated

EXCERPT_CAP = 8000
FILE_CSP = "default-src 'none'; img-src data:; style-src 'unsafe-inline'; sandbox"

#: Tags that make a request before any policy is consulted, or that carry a
#: header-equivalent (refresh, a second policy, a Link header). Bytes, because
#: the file's encoding is the sender's; tag names are ASCII in every encoding
#: a mail can use. A `<meta charset>` has no http-equiv and is kept.
_PREVIEW_FETCHERS = re.compile(
    rb"<\s*link\b[^>]*>|<\s*meta\b[^>]*\bhttp-equiv\b[^>]*>", re.IGNORECASE
)

#: Files this pipeline writes itself, always as UTF-8 (``acquire/mime.py``,
#: the chat importer). Naming the charset for them keeps German text readable
#: when the file is opened in a tab; an attachment's bytes are the sender's and
#: get no claim about their encoding.
_UTF8_WRITTEN = frozenset({BODY_FILENAME, "message_body.html"})


def unit_detail(storage_or_root: ArchiveStorage | Path | str, path: str) -> dict:
    """Facts for one archive-relative unit path.

    Returns an ``error`` string (and ``status`` 400 or 404) when the path
    escapes the archive or names nothing. Callers map that onto HTTP; this
    function opens no socket.
    """
    root = (
        storage_or_root.base_path
        if isinstance(storage_or_root, ArchiveStorage)
        else Path(storage_or_root)
    ).resolve()
    relative, err, status = _safe_relative(path)
    if err:
        return {"error": err, "status": status}

    try:
        target = (root / relative).resolve()
    except (OSError, ValueError):
        return {"error": "Unit path is outside the archive.", "status": 400}
    try:
        target.relative_to(root)
    except ValueError:
        return {"error": "Unit path is outside the archive.", "status": 400}
    if not target.is_dir() or not _looks_like_unit(target):
        return {"error": f"No unit at {relative!r}.", "status": 404}

    canonical = str(target.relative_to(root))
    metadata = ArchiveStorage.load_unit_metadata(target)
    recorded = str((metadata or {}).get("date") or "")
    zone = (
        storage_or_root.zone
        if isinstance(storage_or_root, ArchiveStorage)
        else time_frame.DEFAULT_TIME_ZONE
    )
    body, body_chars = _read_excerpt(target / BODY_FILENAME)
    summary, summary_chars = _read_excerpt(target / EMAIL_SUMMARY_FILENAME)
    summary_name = EMAIL_SUMMARY_FILENAME
    if not summary:
        summary, summary_chars = _read_excerpt(target / LEGACY_EMAIL_SUMMARY_FILENAME)
        summary_name = LEGACY_EMAIL_SUMMARY_FILENAME
    # The excerpt is the body, else the summary; say which file it was cut from.
    if body:
        excerpt_file, excerpt_chars = BODY_FILENAME, body_chars
    elif summary:
        excerpt_file, excerpt_chars = summary_name, summary_chars
    else:
        excerpt_file, excerpt_chars = "", 0
    payload: dict = {
        "path": canonical,
        "date": recorded,
        # The declared zone's clock, with the sender's own where it differs.
        "date_shown": time_frame.shown(recorded, zone) if recorded else "",
        "subject": str((metadata or {}).get("subject") or ""),
        "source_kind": _read_unit_kind(metadata).value,
        "register": unit_register(metadata),
        "gist": "",
        "events": [],
        "participants": [],
        "body": body,
        "summary": summary,
        "excerpt": body or summary,
        "excerpt_truncated": excerpt_chars > EXCERPT_CAP,
        "excerpt_chars": excerpt_chars,
        "excerpt_cap": EXCERPT_CAP,
        "excerpt_path": f"{canonical}/{excerpt_file}" if excerpt_file else "",
        "thread_mates": [],
        "files": _unit_files(target, canonical, metadata),
        "roles_note": "",
    }

    analysis = _load_analysis(target)
    if analysis is not None:
        payload["gist"] = analysis.gist or ""
        payload["events"] = [
            {**event_to_dict(event), "ordinal": ordinal, **unstated()}
            for ordinal, event in enumerate(analysis.events)
        ]
        payload["participants"] = [
            {"name": person.name, "address": person.address, "role": person.role}
            for person in analysis.participants
        ]

    conn = open_index(root, quiet=True)
    if conn is None:
        return payload
    try:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT id, path, date, subject, source_kind, gist FROM units WHERE path = ?",
            (canonical,),
        ).fetchone()
        if row is None:
            return payload
        payload["path"] = row["path"]
        payload["date"] = row["date"] or payload["date"]
        if recorded:
            # The frame the index filed this day in, so the two agree.
            payload["date_shown"] = time_frame.shown(recorded, index_zone(conn))
        payload["subject"] = row["subject"] or payload["subject"]
        payload["source_kind"] = row["source_kind"] or payload["source_kind"]
        if not payload["gist"]:
            payload["gist"] = row["gist"] or ""
        people = conn.execute(
            "SELECT name, address, role FROM participants WHERE unit_id = ? ORDER BY id",
            (int(row["id"]),),
        ).fetchall()
        if people:
            payload["participants"] = [
                {
                    "name": person["name"] or "",
                    "address": person["address"] or "",
                    "role": person["role"] or "",
                }
                for person in people
            ]
        payload["thread_mates"] = thread_mates(conn, row["path"])
        indexed = _files_from_index(conn, int(row["id"]), canonical)
        if indexed:
            payload["files"] = indexed
        payload["roles_note"] = _attach_statements(conn, int(row["id"]), payload["events"])
    finally:
        conn.close()
    return payload


#: Why some records of a unit show nobody: the index read another analysis of it, or none.
ROLES_STALE_NOTE = (
    "The index was not built from this analysis of the unit, so a record it cannot "
    "match is shown without who said it. Rebuild it with `corpus index`."
)


def _attach_statements(conn: sqlite3.Connection, unit_id: int, events: list[dict]) -> str:
    """Fill each event from ``analysis.json`` with its roles, joined on its ordinal.

    An event is joined only to the indexed row at its ordinal that cites the
    same file and quote and is the same kind - what its attribution was
    computed from. Returns `ROLES_STALE_NOTE` when the two disagree anywhere,
    else "".
    """
    if not events:
        return ""
    indexed = {
        int(ordinal): (int(event_id), (kind or "", source_file or "", quote or ""))
        for event_id, ordinal, kind, source_file, quote in conn.execute(
            "SELECT id, ordinal, kind, source_file, quote FROM events WHERE unit_id = ?",
            (unit_id,),
        )
    }
    joined: dict[int, dict] = {}
    for event in events:
        source = event.get("source") or {}
        cites = (str(event["kind"]), str(source.get("file") or ""), str(source.get("quote") or ""))
        found = indexed.get(int(event["ordinal"]))
        if found is not None and found[1] == cites:
            joined[found[0]] = event
    for event_id, fields in record_statements(conn, joined).items():
        joined[event_id].update(fields)
    if len(joined) == len(events) == len(indexed):
        return ""
    return ROLES_STALE_NOTE


def unit_file(storage_or_root: ArchiveStorage | Path | str, path: str) -> dict:
    """Bytes for one file inside a unit, or ``error`` / ``status``.

    The path is archive-relative. ``..``, absolute paths, and files that are
    not inside a unit folder are refused. The handler maps this onto HTTP;
    this function opens no socket. ``csp`` is the Content-Security-Policy the
    handler must send with the bytes: the handler copies the keys it knows,
    so a header added here reaches the wire only if it copies this one too.
    """
    root = (
        storage_or_root.base_path
        if isinstance(storage_or_root, ArchiveStorage)
        else Path(storage_or_root)
    ).resolve()
    relative, err, status = _safe_relative(path)
    if err:
        return {"error": err, "status": status}

    try:
        target = (root / relative).resolve()
    except (OSError, ValueError):
        return {"error": "Unit path is outside the archive.", "status": 400}
    try:
        target.relative_to(root)
    except ValueError:
        return {"error": "Unit path is outside the archive.", "status": 400}
    if not target.is_file():
        return {"error": f"No file at {relative!r}.", "status": 404}
    if _unit_dir_for(root, target) is None:
        return {"error": "File is not inside a unit.", "status": 404}
    guessed, _encoding = mimetypes.guess_type(target.name)
    content_type = guessed or "application/octet-stream"
    ascii_name = target.name.encode("ascii", "replace").decode("ascii").replace('"', "'")
    disposition = (
        f'inline; filename="{ascii_name}"; filename*=UTF-8\'\'{quote(target.name)}'
    )
    try:
        body = target.read_bytes()
    except OSError:
        return {"error": f"No file at {relative!r}.", "status": 404}
    if content_type == "text/html":
        body = _PREVIEW_FETCHERS.sub(b"", body)
    if target.name in _UTF8_WRITTEN:
        content_type = f"{content_type}; charset=utf-8"
    return {
        "body": body,
        "content_type": content_type,
        "disposition": disposition,
        "csp": FILE_CSP,
        "filename": target.name,
        "path": str(target.relative_to(root)),
    }


def _safe_relative(path: str) -> tuple[str, str, int]:
    """Canonical archive-relative path, or an error and a 400/404 status."""
    raw = (path or "").strip().replace("\\", "/")
    if not raw or raw in {".", "./"}:
        return "", "No unit path.", 404
    if raw.startswith("/") or raw.startswith("~"):
        return "", "Unit path is outside the archive.", 400
    # A Windows drive prefix has no business inside an archive-relative path.
    if len(raw) >= 2 and raw[1] == ":":
        return "", "Unit path is outside the archive.", 400
    parts: list[str] = []
    for part in raw.split("/"):
        if part in ("", "."):
            continue
        if part == ".." or "\x00" in part:
            return "", "Unit path is outside the archive.", 400
        parts.append(part)
    if not parts:
        return "", "No unit path.", 404
    return "/".join(parts), "", 0


def _looks_like_unit(unit_dir: Path) -> bool:
    return (unit_dir / UNIT_METADATA_FILENAME).is_file() or (
        unit_dir / LEGACY_UNIT_METADATA_FILENAME
    ).is_file()


def _unit_dir_for(root: Path, target: Path) -> Path | None:
    current = target.parent
    while True:
        try:
            current.relative_to(root)
        except ValueError:
            return None
        if _looks_like_unit(current):
            return current
        if current == root:
            return None
        current = current.parent


def _declared_inputs(metadata: dict | None) -> frozenset[str]:
    names: list[str] = []
    for key in ("documents", "attachments"):
        for item in (metadata or {}).get(key) or []:
            text = str(item).strip()
            if text:
                names.append(text)
    return frozenset(names)


def _unit_files(unit_dir: Path, canonical: str, metadata: dict | None) -> list[dict]:
    try:
        names = sorted(path.name for path in unit_dir.iterdir() if path.is_file())
    except OSError:
        return []
    recorded = frozenset(written_sidecars(unit_dir))
    declared = _declared_inputs(metadata)
    files: list[dict] = []
    for name in names:
        role = _document_role(
            name,
            recorded_sidecars=recorded,
            declared_inputs=declared,
            sibling_names=names,
            translation_languages=(),
        )
        files.append(
            {
                "filename": name,
                "role": role,
                "kind": _file_kind(name, role),
                "path": f"{canonical}/{name}",
            }
        )
    return files


def _files_from_index(conn: sqlite3.Connection, unit_id: int, canonical: str) -> list[dict]:
    rows = conn.execute(
        "SELECT filename, role FROM documents WHERE unit_id = ? ORDER BY filename",
        (unit_id,),
    ).fetchall()
    return [
        {
            "filename": str(row[0] or ""),
            "role": str(row[1] or ""),
            "kind": _file_kind(str(row[0] or ""), str(row[1] or "")),
            "path": f"{canonical}/{row[0]}",
        }
        for row in rows
        if str(row[0] or "").strip()
    ]


_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".tif", ".tiff", ".bmp"}


def _file_kind(name: str, role: str) -> str:
    """How the workshop should show this file: body, image, pdf, not a download."""
    if name == BODY_FILENAME:
        return "body"
    if name == "message_body.html":
        return "html"
    if name == "email.eml":
        return "eml"
    suffix = Path(name).suffix.lower()
    if suffix in _IMAGE_SUFFIXES:
        return "image"
    if suffix == ".pdf":
        return "pdf"
    if role == "sidecar" or suffix == ".md":
        return "sidecar"
    if suffix in {".txt", ".csv", ".log"}:
        return "text"
    return "file"


def _read_excerpt(path: Path) -> tuple[str, int]:
    """The first ``EXCERPT_CAP`` characters of a text file, and its full length."""
    if not path.is_file():
        return "", 0
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return "", 0
    return text[:EXCERPT_CAP], len(text)


def _load_analysis(unit_dir: Path):
    try:
        return store.load(unit_dir, upgrade_in_place=False)
    except store.AnalysisStoreError:
        return None
