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

from email_to_disk.analysis import review, store
from email_to_disk.analysis.attribution import heard_inside, source_of
from email_to_disk.analysis.serde import action_item_to_dict, event_to_dict
from email_to_disk.archive import corrections
from email_to_disk.archive import time_frame
from email_to_disk.archive.provenance import hand_edited_sidecars, written_sidecars
from email_to_disk.archive.storage import (
    BODY_FILENAME,
    EMAIL_SUMMARY_FILENAME,
    EML_FILENAME,
    LEGACY_UNIT_METADATA_FILENAME,
    UNIT_METADATA_FILENAME,
    ArchiveStorage,
    read_unit_kind,
)
from email_to_disk.archive.units import (
    ANALYSIS_FILENAME,
    ANNOTATIONS_FILENAME,
    CORRECTIONS_FILENAME,
    LEGACY_EMAIL_SUMMARY_FILENAME,
    recorded_input_names,
    recorded_origin,
    unit_register,
)
from email_to_disk.index.build import _document_role
from email_to_disk.index.file_span import CHUNK_BYTES, FileSpan
from email_to_disk.index.query import thread_mates
from email_to_disk.index.query_command import open_index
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
#: the chat importer, the summary and the records), plus the sidecars
#: ``convert`` recorded writing. Naming the charset for them keeps German text
#: readable when the file is opened in a tab; an attachment's bytes are the
#: sender's and get no claim about their encoding.
_UTF8_WRITTEN = frozenset(
    {
        BODY_FILENAME,
        "message_body.html",
        EMAIL_SUMMARY_FILENAME,
        LEGACY_EMAIL_SUMMARY_FILENAME,
        ANALYSIS_FILENAME,
        ANNOTATIONS_FILENAME,
        CORRECTIONS_FILENAME,
        UNIT_METADATA_FILENAME,
        LEGACY_UNIT_METADATA_FILENAME,
    }
)

#: C0 controls and DEL. A CR or LF in a header value ends the header (bug 135).
_CONTROL_CHARACTERS = re.compile(r"[\x00-\x1f\x7f]")


def content_disposition(name: str) -> str:
    """``inline`` with the name in both RFC 6266 forms, safe for one header line.

    A control character in a file name - the name is the sender's - is
    replaced, so it cannot end the header and start another. ``filename`` is
    the ASCII fallback, with no quote or backslash to escape; ``filename*`` is
    the RFC 5987 form that keeps a non-ASCII name exact.
    """
    clean = _CONTROL_CHARACTERS.sub("_", name)
    fallback = (
        clean.encode("ascii", "replace")
        .decode("ascii")
        .replace('"', "'")
        .replace("\\", "_")
    )
    return f"inline; filename=\"{fallback}\"; filename*=UTF-8''{quote(clean, safe='')}"


def unit_detail(storage_or_root: ArchiveStorage | Path | str, path: str) -> dict:
    """Facts for one archive-relative unit path.

    Returns an ``error`` string (and ``status`` 400 or 404) when the path
    escapes the archive or names nothing. Callers map that onto HTTP; this
    function opens no socket.

    Each file says whether it is a sidecar corrected by hand (feature 41),
    read from the folder rather than the index: the edit is made in an editor,
    and no index is rebuilt when it is saved.
    """
    payload = _unit_detail(storage_or_root, path)
    if "error" in payload:
        return payload
    root = (
        storage_or_root.base_path
        if isinstance(storage_or_root, ArchiveStorage)
        else Path(storage_or_root)
    ).resolve()
    unit_dir = root / payload["path"]
    edited = hand_edited_sidecars(unit_dir)
    # Whether a file is a machine transcript is read from the folder too, by
    # the rule attribution uses (a manifest row that says so, or an audio source).
    heard = {
        item["filename"]
        for item in payload["files"]
        if source_of(unit_dir, item["filename"])[1]
    }
    # A ZIP's sidecar that mixes machine-heard members with written text: not a
    # transcript, but possibly one (`heard_inside`).
    mixed = {
        item["filename"]
        for item in payload["files"]
        if item["filename"] not in heard and heard_inside(unit_dir, item["filename"])
    }
    for item in payload["files"]:
        if item["kind"] in _FETCHED_AS_TEXT and _too_large(unit_dir / item["filename"]):
            item["kind"] = "file"
        item["edited"] = item["filename"] in edited
        item["transcribed"] = item["filename"] in heard
        item["may_be_transcript"] = item["filename"] in mixed
    for record in (*payload["events"], *payload["action_items"]):
        cited = (record.get("source") or {}).get("file")
        record["from_edited_text"] = cited in edited
        record["from_transcript"] = cited in heard
        record["may_be_transcript"] = cited in mixed
    return payload


def _unit_detail(storage_or_root: ArchiveStorage | Path | str, path: str) -> dict:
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
        "source_kind": read_unit_kind(metadata).value,
        "origin": recorded_origin(metadata),
        "register": unit_register(metadata),
        "gist": "",
        "events": [],
        "action_items": [],
        "corrections": [],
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

    reviewed = _load_reviewed(target)
    if reviewed is not None:
        analysis = reviewed.analysis
        payload["gist"] = analysis.gist or ""
        payload["gist_review"] = analysis.gist_review
        payload["gist_was"] = analysis.gist_was
        payload["strategy"] = analysis.strategy
        # Hidden records stay in the lists, flagged, so the page can offer Restore.
        payload["events"] = [
            {
                **event_to_dict(event),
                "ordinal": ordinal,
                "review": event.review,
                "review_was": review.was_values(event),
                **unstated(),
            }
            for ordinal, event in enumerate(analysis.events)
        ]
        payload["action_items"] = [
            {
                **action_item_to_dict(item),
                "ordinal": ordinal,
                "review": item.review,
                "review_was": review.was_values(item),
            }
            for ordinal, item in enumerate(analysis.action_items)
        ]
        payload["participants"] = [
            {"name": person.name, "address": person.address, "role": person.role}
            for person in analysis.participants
            if not review.is_hidden(person)
        ]
        payload["corrections"] = _corrections_payload(target, reviewed.outcomes)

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
        payload["roles_note"] = _attach_statements(
            conn, int(row["id"]), payload["events"]
        )
    finally:
        conn.close()
    return payload


#: Why some records of a unit show nobody: the index read another analysis of it, or none.
ROLES_STALE_NOTE = (
    "The index was not built from this analysis of the unit, so a record it cannot "
    "match is shown without who said it. Rebuild it with `corpus index`."
)


def _attach_statements(
    conn: sqlite3.Connection, unit_id: int, events: list[dict]
) -> str:
    """Fill each event from ``analysis.json`` with its roles, joined on its ordinal.

    An event is joined only to the indexed row at its ordinal that cites the
    same file and quote and is the same kind - what its attribution was
    computed from. Returns `ROLES_STALE_NOTE` when the two disagree anywhere,
    else "".
    """
    if not events:
        return ""
    # Every row, hidden ones too: the page lists a hidden event (to offer
    # Restore), and leaving its row out would read as an index built from
    # another analysis.
    indexed = {
        int(ordinal): (int(event_id), (kind or "", source_file or "", quote or ""))
        for event_id, ordinal, kind, source_file, quote in conn.execute(
            "SELECT id, ordinal, kind, source_file, quote FROM all_events WHERE unit_id = ?",
            (unit_id,),
        )
    }
    joined: dict[int, dict] = {}
    for event in events:
        source = event.get("source") or {}
        cites = (
            str(event["kind"]),
            str(source.get("file") or ""),
            str(source.get("quote") or ""),
        )
        found = indexed.get(int(event["ordinal"]))
        if found is not None and found[1] == cites:
            joined[found[0]] = event
    for event_id, fields in record_statements(conn, joined).items():
        joined[event_id].update(fields)
    if len(joined) == len(events) == len(indexed):
        return ""
    return ROLES_STALE_NOTE


def unit_file_target(
    storage_or_root: ArchiveStorage | Path | str, path: str
) -> tuple[Path, Path, dict]:
    """The archive root and the file at ``path``, or a refusal (``error``, ``status``).

    The path is archive-relative. ``..``, absolute paths, and files that are
    not inside a unit folder are refused, after links are resolved.
    """
    root = (
        storage_or_root.base_path
        if isinstance(storage_or_root, ArchiveStorage)
        else Path(storage_or_root)
    ).resolve()
    relative, err, status = _safe_relative(path)
    if err:
        return root, root, {"error": err, "status": status}
    outside = {"error": "Unit path is outside the archive.", "status": 400}
    try:
        target = (root / relative).resolve()
    except (OSError, ValueError):
        return root, root, outside
    try:
        target.relative_to(root)
    except ValueError:
        return root, root, outside
    try:
        found = target.is_file()
    except OSError:  # A name longer than the file system allows.
        found = False
    if not found:
        return root, root, {"error": f"No file at {relative!r}.", "status": 404}
    if _unit_dir_for(root, target) is None:
        return root, root, {"error": "File is not inside a unit.", "status": 404}
    return root, target, {}


def unit_file(
    storage_or_root: ArchiveStorage | Path | str,
    path: str,
    range_header: str | None = None,
) -> dict:
    """Bytes for one file inside a unit, or ``error`` / ``status``.

    ``body`` is the bytes, or for more than one chunk a ``FileSpan`` that the
    caller reads while it sends, so a video is never held in memory.

    A single ``Range: bytes=`` header yields just that window (``range`` is
    ``(start, end, size)``, read by seeking, not by loading the file);
    ``unsatisfiable`` marks a window past the end.

    The path is archive-relative. ``..``, absolute paths, and files that are
    not inside a unit folder are refused. The handler maps this onto HTTP;
    this function opens no socket. ``csp`` is the Content-Security-Policy the
    handler must send with the bytes: the handler copies the keys it knows,
    so a header added here reaches the wire only if it copies this one too.
    """
    root, target, refusal = unit_file_target(storage_or_root, path)
    if refusal:
        return refusal
    relative = _safe_relative(path)[0]
    content_type = AUDIO_TYPES.get(target.suffix.lower())
    if content_type is None:
        guessed, _encoding = mimetypes.guess_type(target.name)
        content_type = guessed or "application/octet-stream"
    disposition = content_disposition(target.name)
    result = {
        "content_type": content_type,
        "disposition": disposition,
        "csp": FILE_CSP,
        "filename": target.name,
        "path": str(target.relative_to(root)),
    }
    # HTML is rewritten before it is sent, so its bytes are not the file's:
    # a range over them would not mean what the client thinks.
    if content_type != "text/html":
        result["accept_ranges"] = "bytes"
        try:
            size = target.stat().st_size
        except OSError:
            return {"error": f"No file at {relative!r}.", "status": 404}
        window = parse_byte_range(range_header, size)
        if window == "unsatisfiable":
            return {"unsatisfiable": True, "size": size, **result}
        if window is not None:
            start, end = window
            try:
                body = _file_body(target, start, end - start + 1)
            except OSError:
                return {"error": f"No file at {relative!r}.", "status": 404}
            return {
                **result,
                "body": body,
                "range": (start, end, size),
                "content_type": _with_charset(target, content_type),
            }
    try:
        if content_type == "text/html":
            body = _PREVIEW_FETCHERS.sub(b"", target.read_bytes())
        else:
            body = _file_body(target, 0, size)
    except OSError:
        return {"error": f"No file at {relative!r}.", "status": 404}
    return {**result, "body": body, "content_type": _with_charset(target, content_type)}


def _file_body(target: Path, start: int, length: int) -> bytes | FileSpan:
    """``length`` bytes from ``start``. Raises ``OSError`` for an unreadable file."""
    with target.open("rb") as handle:
        if length > CHUNK_BYTES:
            return FileSpan(target, start, length)
        handle.seek(start)
        return handle.read(length)


def _with_charset(target: Path, content_type: str) -> str:
    if target.name in _UTF8_WRITTEN or target.name in written_sidecars(target.parent):
        return f"{content_type}; charset=utf-8"
    return content_type


#: Audio the workshop plays. Spelled out because the platform's table differs
#: between machines (.opus, .amr and .caf are often missing from it).
AUDIO_TYPES = {
    ".ogg": "audio/ogg",
    ".oga": "audio/ogg",
    ".opus": "audio/ogg",
    ".m4a": "audio/mp4",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".aac": "audio/aac",
    ".flac": "audio/flac",
    ".amr": "audio/amr",
    ".caf": "audio/x-caf",
}

#: ASCII digits only (a number longer than 18 digits is no range, not an
#: error) and only space or tab as whitespace, as the HTTP grammar has it.
_RANGE = re.compile(
    r"[ \t]*bytes[ \t]*=[ \t]*([0-9]{0,18})[ \t]*-[ \t]*([0-9]{0,18})[ \t]*",
    re.IGNORECASE | re.ASCII,
)


def parse_byte_range(header: str | None, size: int) -> tuple[int, int] | str | None:
    """One ``Range: bytes=`` window as inclusive ``(start, end)``.

    ``None`` means serve the whole file: no header, a malformed one, or several
    ranges (a player that needs a multipart answer is not one we serve).
    ``"unsatisfiable"`` means the window lies past the end (answer 416).
    """
    if not header:
        return None
    found = _RANGE.fullmatch(header)
    if not found:
        return None
    first, last = found.groups()
    if not first and not last:
        return None
    if not first:  # bytes=-n: the last n bytes
        length = int(last)
        if length == 0 or size == 0:
            return "unsatisfiable"
        return max(size - length, 0), size - 1
    start = int(first)
    end = int(last) if last else size - 1
    if last and end < start:
        return None
    if start >= size:
        return "unsatisfiable"
    return start, min(end, size - 1)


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
    return recorded_input_names(metadata)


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


def _files_from_index(
    conn: sqlite3.Connection, unit_id: int, canonical: str
) -> list[dict]:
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


#: The kinds that the page fetches as text; kind ``file`` is a download link.
_FETCHED_AS_TEXT = frozenset({"sidecar", "text", "eml"})
_TEXT_FILE_SUFFIXES = frozenset(
    {".txt", ".csv", ".log", ".ics", ".vcf", ".vtt", ".srt", ".xml", ".json"}
)
#: A larger text is a download: the page would hold all of it.
TEXT_PREVIEW_BYTES = 5 * 1024 * 1024

_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".tif", ".tiff", ".bmp"}


def _file_kind(name: str, role: str) -> str:
    """How the workshop should show this file: body, image, pdf, not a download."""
    if name == BODY_FILENAME:
        return "body"
    if name == "message_body.html":
        return "html"
    if name == EML_FILENAME:
        return "eml"
    suffix = Path(name).suffix.lower()
    if suffix in _IMAGE_SUFFIXES:
        return "image"
    if suffix in AUDIO_TYPES:
        return "audio"
    if suffix == ".pdf":
        return "pdf"
    if suffix == ".warc":
        return "webpage"
    if role == "sidecar" or suffix == ".md":
        return "sidecar"
    if suffix in _TEXT_FILE_SUFFIXES:
        return "text"
    return "file"


def _too_large(path: Path) -> bool:
    try:
        return path.stat().st_size > TEXT_PREVIEW_BYTES
    except OSError:
        return False


def _read_excerpt(path: Path) -> tuple[str, int]:
    """The first ``EXCERPT_CAP`` characters of a text file, and its full length."""
    if not path.is_file():
        return "", 0
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return "", 0
    return text[:EXCERPT_CAP], len(text)


def _load_reviewed(unit_dir: Path) -> review.Review | None:
    """The unit's analysis as a reader sees it, with its corrections applied."""
    try:
        analysis = store.load(unit_dir, upgrade_in_place=False)
    except store.AnalysisStoreError:
        return None
    return review.review_unit(unit_dir, analysis) if analysis is not None else None


def _corrections_payload(
    unit_dir: Path, outcomes: tuple[review.Outcome, ...]
) -> list[dict]:
    """Every entry in ``corrections.json`` with its state now, and the record it landed on.

    ``index`` is the record's ordinal in ``events`` / ``action_items`` (None
    for a gist, or when nothing matched), which is how the page finds the
    correction to withdraw when a record's Restore or Undo is pressed.
    """
    by_number = {outcome.number: outcome for outcome in outcomes}
    listed: list[dict] = []
    for number, item in enumerate(corrections.load(unit_dir), start=1):
        outcome = by_number.get(number)
        listed.append(
            {
                "number": number,
                "record": item.record,
                "action": item.action,
                "source_file": item.source_file,
                "quote": item.quote,
                "set": dict(item.values),
                "was": dict(item.was),
                "reason": item.reason,
                "created_at": item.created_at,
                "withdrawn_at": item.withdrawn_at,
                "state": "withdrawn"
                if not item.active
                else (outcome.state if outcome else "dangling"),
                "index": outcome.index if outcome is not None else None,
            }
        )
    return listed
