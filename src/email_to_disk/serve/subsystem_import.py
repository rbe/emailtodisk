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
from urllib.parse import quote

from email_to_disk.archive import layout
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


def announcement(payload: dict) -> dict:
    """The checked body of ``POST /import``, or ImportProblem 400."""
    source = payload.get("source")
    title = payload.get("title")
    if not is_plain_name(source):
        raise ImportProblem(400, "source must name the giving subsystem.")
    if not isinstance(title, str) or not title.strip():
        raise ImportProblem(400, "title must be a text.")
    return {
        "source": source,
        "title": title.strip()[:MAX_TITLE_CHARS],
        "files": announced_files(payload),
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
    if not raw.strip().isdigit():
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
    partial = target.with_name(f".{name}.part")
    if copy_body(stream, partial, length) != length:
        partial.unlink(missing_ok=True)
        raise ImportProblem(400, "The body ended before Content-Length bytes.")
    partial.replace(target)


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
    relative_dir = file_unit(root, folder / manifest["source"], settings)
    shutil.rmtree(folder, ignore_errors=True)
    return {"title": manifest["title"], "href": unit_href(relative_dir)}


def file_unit(root: Path, source_root: Path, settings) -> str:
    """Copy the one unit under source_root into ``files/<source>/``. Answers its archive path.

    A record that the archive already holds is not copied again: the answer
    names the unit that holds it.
    """
    from dataclasses import replace

    from email_to_disk.acquire.importer import (
        existing_identities,
        import_unit,
        plan_import,
        unit_identity,
    )

    job = replace(settings, output_dir=Path(root))
    try:
        refuse_until_nested(job)
    except RelocationRefused as exc:
        raise ImportProblem(409, exc.message) from exc
    plan = plan_import(source_root)
    if len(plan.units) != 1:
        raise ImportProblem(409, "The waiting files do not form one unit.")
    unit = plan.units[0]
    storage = ArchiveStorage(Path(root), zone=settings.time_zone)
    known = existing_identities(storage)
    status, unit_dir = import_unit(
        storage,
        unit,
        1,
        known,
        tree=layout.files_tree(source_root.name),
        register=REGISTER_KNOWLEDGE,
    )
    if unit_dir is not None:
        return storage.relative_dir(unit_dir)
    return known[unit_identity(unit)]
