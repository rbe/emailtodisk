"""Rule 16 of rbe/orgme-contract: another OrgMe subsystem hands one record over.

``POST /import`` announces the record and its files, ``PUT
/import/{id}/files/{name}`` takes the bytes of one file, and ``POST
/import/{id}/done`` files the record as one unit, as ``import-files`` files
one subfolder (ADR-2026-12-18-65v). Nothing here runs a model or reaches the
network: the unit waits for ``convert`` and ``summarize`` like any import.

The files wait in ``.orgme-imports/<id>/`` of the archive. The archive walk
passes over a hidden folder, so a waiting file is never read as a unit. An
import that is not done after ``IMPORT_TTL_SECONDS`` is deleted at the next
announcement; no timer runs.
"""

from __future__ import annotations

import json
import re
import secrets
import shutil
import time
from pathlib import Path
from typing import BinaryIO
from urllib.parse import quote, urlsplit

from email_to_disk.archive import layout, time_frame
from email_to_disk.archive.nest_mail import RelocationRefused, refuse_until_nested
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.archive.units import REGISTER_KNOWLEDGE

#: The folder of the waiting imports, inside the archive.
STAGING_DIR = ".orgme-imports"
MANIFEST_NAME = "manifest.json"
#: The most files of one record (rule 15 of rbe/orgme-contract).
MAX_FILES = 20
#: An import that is not done after this many seconds is deleted (rule 16).
IMPORT_TTL_SECONDS = 3600
MAX_NAME_CHARS = 255
MAX_TITLE_CHARS = 200
#: The fields of ``origin`` (rule 15 of rbe/orgme-contract) and their most characters.
ORIGIN_LIMITS = {"url": 2000, "author": 200, "published": 40}
#: The bytes read from the socket at a time.
CHUNK_BYTES = 1_048_576
IMPORT_ID = re.compile(r"[0-9a-f]{32}")
UNSAFE_IN_FOLDER_NAME = re.compile(r'[/\\:\x00*?"<>|]')


class ImportProblem(Exception):
    """A request of rule 16 that cannot be done, with its status."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def is_plain_name(name: object) -> bool:
    """A file name without a folder: no ``/``, no ``\\``, no NUL, and no ``.`` at the start."""
    return (
        isinstance(name, str)
        and 0 < len(name) <= MAX_NAME_CHARS
        and not name.startswith(".")
        and not any(char in name for char in "/\\\x00")
    )


def unit_folder_name(title: str) -> str:
    """The folder of the unit: the title without the characters a folder name cannot hold."""
    name = UNSAFE_IN_FOLDER_NAME.sub("_", title).strip().lstrip(".").strip()
    return name[:MAX_TITLE_CHARS] or "import"


def staging_root(root: Path) -> Path:
    return Path(root) / STAGING_DIR


def announced_origin(payload: dict, zone) -> dict[str, str]:
    """The known fields of ``origin`` of an announcement, or ImportProblem 400."""
    origin = payload.get("origin")
    if origin is None:
        return {}
    if not isinstance(origin, dict):
        raise ImportProblem(400, "origin must be an object.")
    found = {}
    for key, limit in ORIGIN_LIMITS.items():
        value = origin.get(key)
        if value is None:
            continue
        if not isinstance(value, str) or not 0 < len(value.strip()) <= limit:
            raise ImportProblem(400, f"origin.{key} must be a text.")
        found[key] = " ".join(value.split())
    if "url" in found and not is_web_address(found["url"]):
        raise ImportProblem(400, "origin.url must be an http or https address.")
    if "published" in found and not is_moment(found["published"], zone):
        raise ImportProblem(400, "origin.published must be a day or a moment.")
    return found


def is_moment(text: str, zone) -> bool:
    """A day or a moment that the time zone of the archive can show."""
    try:
        moment = time_frame.parse(text, zone)
        return moment is not None and bool(time_frame.stamp_in(moment, zone))
    except (OverflowError, ValueError):
        return False


def is_web_address(url: str) -> bool:
    """An ``http`` or ``https`` address with a host and without a user name."""
    try:
        parts = urlsplit(url)
        return (
            parts.scheme in ("http", "https")
            and bool(parts.hostname)
            and "@" not in parts.netloc
        )
    except ValueError:
        return False


def announced_transcripts(files: list) -> dict[str, str]:
    """``transcriptOf`` of each file that has one, or ImportProblem 400."""
    names = {item["name"] for item in files}
    found = {
        item["name"]: item["transcriptOf"]
        for item in files
        if item.get("transcriptOf") is not None
    }
    for name, recording in found.items():
        if (
            not isinstance(recording, str)
            or recording not in names
            or recording in found
        ):
            raise ImportProblem(
                400, f"transcriptOf of {name} must name a recording of this record."
            )
    kinds = {
        (recording, Path(name).suffix.lower()) for name, recording in found.items()
    }
    if len(kinds) < len(found):
        raise ImportProblem(
            400, "A recording can have one transcript of each kind, such as one .txt."
        )
    return found


def announced_files(payload: dict) -> list[dict]:
    """The ``files`` of an announcement, each ``{name, size}``, or ImportProblem 400."""
    files = payload.get("files")
    if not isinstance(files, list) or not 0 < len(files) <= MAX_FILES:
        raise ImportProblem(400, f"files must list 1 to {MAX_FILES} files.")
    names = set()
    for item in files:
        if not isinstance(item, dict) or not is_plain_name(item.get("name")):
            raise ImportProblem(400, "Each file needs a plain name.")
        size = item.get("size")
        if isinstance(size, bool) or not isinstance(size, int) or size < 0:
            raise ImportProblem(400, "Each file needs a size of 0 or more bytes.")
        if item["name"] in names:
            raise ImportProblem(400, f"The file {item['name']} is named twice.")
        names.add(item["name"])
    return [{"name": item["name"], "size": item["size"]} for item in files]


def announcement(payload: dict, zone=time_frame.DEFAULT_TIME_ZONE) -> dict:
    """The checked body of ``POST /import``, or ImportProblem 400."""
    source = payload.get("source")
    title = payload.get("title")
    if not is_plain_name(source) or source == MANIFEST_NAME:
        # The manifest of the import stands beside the folder of the source.
        raise ImportProblem(400, "source must name the giving subsystem.")
    if not isinstance(title, str) or not title.strip():
        raise ImportProblem(400, "title must be a text.")
    return {
        "source": source,
        "title": title.strip()[:MAX_TITLE_CHARS],
        "files": announced_files(payload),
        "transcript_of": announced_transcripts(payload["files"]),
        "origin": announced_origin(payload, zone),
    }


def remove_stale_imports(root: Path, now: float) -> None:
    """Delete each waiting import that was announced more than IMPORT_TTL_SECONDS ago."""
    folder = staging_root(root)
    if not folder.is_dir():
        return
    for entry in folder.iterdir():
        manifest = entry / MANIFEST_NAME
        try:
            announced = json.loads(manifest.read_text(encoding="utf-8"))["announced"]
        except (OSError, ValueError, KeyError, TypeError):
            announced = entry.stat().st_mtime
        if now - float(announced) > IMPORT_TTL_SECONDS:
            shutil.rmtree(entry, ignore_errors=True)


def start_import(root: Path, payload: dict, now: float | None = None) -> dict:
    """``POST /import``: keep the announcement and answer its id."""
    record = announcement(payload)
    moment = time.time() if now is None else now
    remove_stale_imports(root, moment)
    import_id = secrets.token_hex(16)
    folder = staging_root(root) / import_id
    unit_folder(folder, record).mkdir(parents=True)
    manifest = {**record, "announced": moment}
    (folder / MANIFEST_NAME).write_text(json.dumps(manifest), encoding="utf-8")
    return {"id": import_id}


def unit_folder(folder: Path, record: dict) -> Path:
    """Where the files of the record wait: ``<source>/<title>/``, the shape of one import-files unit."""
    return folder / record["source"] / unit_folder_name(record["title"])


def waiting_import(root: Path, import_id: str) -> tuple[Path, dict]:
    """The folder and the manifest of a waiting import, or ImportProblem 404."""
    folder = staging_root(root) / import_id
    if not IMPORT_ID.fullmatch(import_id) or not folder.is_dir():
        raise ImportProblem(404, "No import with this id is waiting.")
    try:
        manifest = json.loads((folder / MANIFEST_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ImportProblem(404, "No import with this id is waiting.") from exc
    return folder, manifest


def announced_size(manifest: dict, name: str) -> int:
    for item in manifest["files"]:
        if item["name"] == name:
            return int(item["size"])
    raise ImportProblem(404, f"The import did not announce the file {name}.")


def body_length(raw: str, size: int) -> int:
    """The Content-Length of a file upload, which must equal the announced size."""
    if not (raw.strip().isascii() and raw.strip().isdigit()):
        raise ImportProblem(411, "Send the file with a Content-Length.")
    if int(raw) != size:
        raise ImportProblem(
            400, f"Content-Length is {int(raw)}, but the import announced {size} bytes."
        )
    return size


def receive_file(
    root: Path, import_id: str, name: str, content_length: str, stream: BinaryIO
) -> None:
    """``PUT /import/{id}/files/{name}``: write the body to disk while it is read."""
    folder, manifest = waiting_import(root, import_id)
    length = body_length(content_length, announced_size(manifest, name))
    target = unit_folder(folder, manifest) / name
    # Its length does not depend on the name, which may use all 255 characters.
    partial = target.with_name(f".{secrets.token_hex(8)}.part")
    try:
        if copy_body(stream, partial, length) != length:
            raise ImportProblem(400, "The body ended before Content-Length bytes.")
        partial.replace(target)
    finally:
        partial.unlink(missing_ok=True)


def copy_body(stream: BinaryIO, target: Path, length: int) -> int:
    """Copy at most length bytes of stream to target. Answers the bytes copied."""
    copied = 0
    with target.open("wb") as out:
        while copied < length:
            chunk = stream.read(min(CHUNK_BYTES, length - copied))
            if not chunk:
                break
            out.write(chunk)
            copied += len(chunk)
    return copied


def missing_files(folder: Path, manifest: dict) -> list[str]:
    """The announced files that are not on disk with their announced size."""
    where = unit_folder(folder, manifest)
    return [
        item["name"]
        for item in manifest["files"]
        if not (where / item["name"]).is_file()
        or (where / item["name"]).stat().st_size != item["size"]
    ]


def unit_href(relative_dir: str) -> str:
    """The unit page of the UI package, relative to its mount place."""
    return "unit?path=" + quote(relative_dir, safe="")


def finish_import(root: Path, import_id: str, settings) -> dict:
    """``POST /import/{id}/done``: file the record as one unit and answer its page."""
    folder, manifest = waiting_import(root, import_id)
    missing = missing_files(folder, manifest)
    if missing:
        raise ImportProblem(409, "These files are missing: " + ", ".join(missing))
    if settings is None:
        raise ImportProblem(503, "corpus serve needs pipeline settings to import.")
    relative_dir = file_unit(root, folder, manifest, settings)
    shutil.rmtree(folder, ignore_errors=True)
    return {"title": manifest["title"], "href": unit_href(relative_dir)}


def file_unit(root: Path, folder: Path, manifest: dict, settings) -> str:
    """Copy the one waiting unit into ``files/<source>/``. Answers its archive path.

    A record whose recordings and images a unit of the same source holds joins
    that unit (``acquire.held_record``). A record that the archive already holds
    elsewhere is not copied again. The answer names the unit that holds it.
    """
    from dataclasses import replace

    from email_to_disk.acquire.importer import (
        existing_identities,
        import_unit,
        plan_import,
        unit_identity,
    )

    from email_to_disk.acquire.held_record import holding_unit, join_unit

    source_root = folder / manifest["source"]
    job = replace(settings, output_dir=Path(root))
    try:
        refuse_until_nested(job)
    except RelocationRefused as exc:
        raise ImportProblem(409, exc.message) from exc
    plan = plan_import(source_root)
    if len(plan.units) != 1:
        raise ImportProblem(409, "The waiting files do not form one unit.")
    origin = manifest.get("origin") or {}
    unit = replace(
        plan.units[0],
        origin=origin,
        transcript_of=manifest.get("transcript_of") or {},
        published=time_frame.parse(origin.get("published"), settings.time_zone),
    )
    storage = ArchiveStorage(Path(root), zone=settings.time_zone)
    tree = layout.files_tree(source_root.name)
    held = holding_unit(storage, unit, tree)
    if held is not None:
        join_unit(storage, unit, held)
        return storage.relative_dir(held)
    known = existing_identities(storage)
    status, unit_dir = import_unit(
        storage,
        unit,
        1,
        known,
        tree=tree,
        register=REGISTER_KNOWLEDGE,
    )
    if unit_dir is not None:
        return storage.relative_dir(unit_dir)
    return known[unit_identity(unit)]
