"""What imports before wave 102 left in an archive, found without changing it.

Wave 102 made each importer copy only what lies inside its source. The units an
older import wrote are still there, and nothing rewrites them. Three kinds, each
found from what the unit itself recorded:

- **Re-export copies.** A mail unit holding ``name_2.pdf``, ``name_3.pdf`` ...
  whose bytes equal an earlier copy (``name.pdf``): what every ``--full``
  re-export added before RC15. Decided by content, size first, so a different
  ``rechnung_2.pdf`` is never named and a file is hashed only beside one of the
  same size. ``convert`` and ``summarize`` still read them.
- **Chat files from outside the export.** An attachment the conversation names
  whose reference resolves outside the export folder (RC14). The metadata keeps
  no origin, only the copied basenames and the export folder, so the references
  are read back from the body, which keeps them as written. Only a WhatsApp body
  carries them; a file this cannot pair with a reference is counted as "cannot
  tell".
- **Document units a re-import would fork.** The identity of an ``import-files``
  unit is now computed over the files its walk finds (no hidden directory) under
  the names ``_identity_names`` gives. Where the stored digests hold fewer
  entries than ``documents``, two files of one name were collapsed into one and
  the identity would now differ. Otherwise the answer needs the source folder:
  where ``source_path`` still exists it is walked, and where it does not the
  unit is counted as "cannot tell".

Read-only: nothing is written, deleted or sent anywhere. Paths are returned
already shown relative to the archive (``display.shown_path``).
"""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
import re
from typing import Any

from email_to_disk.archive.display import shown_path
from email_to_disk.archive.identity import digest_file
from email_to_disk.archive.provenance import written_sidecars
from email_to_disk.archive.unit_kinds import traits_of
from email_to_disk.archive.units import (
    BODY_FILENAME,
    UnitKind,
    read_unit_kind,
    is_pipeline_output,
)

_COPY_NAME = re.compile(r"^(?P<stem>.+)_(?P<number>\d+)(?P<extension>\.[^.]*)?$")


@dataclass
class Leftovers:
    """What was found: paths shown relative to the archive."""

    #: ``(copy, the earlier file holding the same bytes)``.
    reexport_copies: list[tuple[str, str]] = field(default_factory=list)
    #: ``(chat unit folder, copied file)``.
    chat_outside: list[tuple[str, str]] = field(default_factory=list)
    #: Chat units holding a file no stored reference accounts for.
    chat_cannot_tell: list[str] = field(default_factory=list)
    #: ``(document unit folder, why its identity would differ)``.
    would_fork: list[tuple[str, str]] = field(default_factory=list)
    #: Document units whose answer needs the source folder, which is gone.
    fork_cannot_tell: list[str] = field(default_factory=list)

    @property
    def found(self) -> bool:
        return bool(
            self.reexport_copies
            or self.chat_outside
            or self.chat_cannot_tell
            or self.would_fork
            or self.fork_cannot_tell
        )

    def as_json(self) -> dict[str, Any]:
        return {
            "reexport_copies": [
                {"copy": c, "equals": e} for c, e in self.reexport_copies
            ],
            "chat_files_from_outside_export": [
                {"unit": u, "file": f} for u, f in self.chat_outside
            ],
            "chat_units_cannot_tell": list(self.chat_cannot_tell),
            "document_units_a_reimport_would_fork": [
                {"unit": u, "reason": r} for u, r in self.would_fork
            ],
            "document_units_cannot_tell": list(self.fork_cannot_tell),
        }


def scan_unit(
    unit_dir: Path, metadata: dict | None, archive_root: str | Path, found: Leftovers
) -> None:
    """Fold one unit into ``found``. An unreadable folder or file counts as nothing."""
    try:
        kind = read_unit_kind(metadata)
        if kind is UnitKind.MAIL:
            _reexport_copies(unit_dir, archive_root, found)
        elif kind is UnitKind.CHAT:
            _chat_outside(unit_dir, metadata or {}, archive_root, found)
        elif traits_of(kind).whole_files:
            _would_fork(unit_dir, metadata or {}, archive_root, found)
    except OSError:
        return


def _reexport_copies(
    unit_dir: Path, archive_root: str | Path, found: Leftovers
) -> None:
    sidecars = written_sidecars(unit_dir)
    files: dict[str, tuple[Path, int]] = {}
    with os.scandir(unit_dir) as entries:
        for entry in entries:
            if not entry.is_file(follow_symlinks=False):
                continue
            if is_pipeline_output(Path(entry.name)) or entry.name in sidecars:
                continue
            files[entry.name] = (
                Path(entry.path),
                entry.stat(follow_symlinks=False).st_size,
            )
    for name in sorted(files):
        match = _COPY_NAME.match(name)
        if not match or int(match["number"]) < 2:
            continue
        stem, extension, number = (
            match["stem"],
            match["extension"] or "",
            int(match["number"]),
        )
        path, size = files[name]
        for candidate in _earlier_names(files, stem, extension, number):
            other = files.get(candidate)
            if other is None or other[1] != size:
                continue
            digest = digest_file(path)
            if digest and digest == digest_file(other[0]):
                found.reexport_copies.append(
                    (shown_path(path, archive_root), shown_path(other[0], archive_root))
                )
                break


def _earlier_names(
    files: dict[str, Any], stem: str, extension: str, number: int
) -> list[str]:
    """What an earlier export could have written before ``stem_<number>``.

    ``stem`` + ``extension`` first, then ``stem_K`` + ``extension`` for 2 <= K < number,
    ascending, in the spelling the writer uses (no leading zeros). Found by looking at
    the folder, never by counting up to ``number``: a name such as
    ``Rechnung_20240115.pdf`` carries a date, not a copy count.
    """
    found: list[tuple[int, str]] = []
    if f"{stem}{extension}" in files:
        found.append((1, f"{stem}{extension}"))
    prefix = f"{stem}_"
    for name in files:
        if not (name.startswith(prefix) and name.endswith(extension)):
            continue
        digits = name[len(prefix) : len(name) - len(extension)]
        if not digits.isascii() or not digits.isdigit() or digits[0] == "0":
            continue
        if 2 <= int(digits) < number:
            found.append((int(digits), name))
    return [name for _, name in sorted(found)]


def _outside(export_dir: Path, name: str) -> bool:
    """RC14's test, the importer's own (``chat.importer.reference_outside``)."""
    from email_to_disk.acquire.chat.importer import reference_outside

    return reference_outside(export_dir, name)[0]


def _chat_outside(
    unit_dir: Path, metadata: dict, archive_root: str | Path, found: Leftovers
) -> None:
    copied = [str(d) for d in (metadata.get("documents") or []) if d != BODY_FILENAME]
    if not copied:
        return
    export = str(metadata.get("source_path") or "")
    try:
        body = (unit_dir / BODY_FILENAME).read_text(encoding="utf-8")
    except OSError:
        body = ""
    from email_to_disk.acquire.chat.whatsapp import _split_attachments

    references: dict[str, str] = {}
    for reference in _split_attachments(body)[1]:
        references.setdefault(Path(reference).name, reference)
    export_dir = Path(export).resolve() if export else None
    unexplained = False
    for name in copied:
        reference = references.get(name)
        if reference is None or export_dir is None:
            unexplained = True
        elif _outside(export_dir, reference):
            found.chat_outside.append(
                (
                    shown_path(unit_dir, archive_root),
                    shown_path(unit_dir / name, archive_root),
                )
            )
    if unexplained:
        found.chat_cannot_tell.append(shown_path(unit_dir, archive_root))


def _would_fork(
    unit_dir: Path, metadata: dict, archive_root: str | Path, found: Leftovers
) -> None:
    documents = [str(d) for d in (metadata.get("documents") or [])]
    recorded = metadata.get("document_digests")
    if (
        not documents
        or not isinstance(recorded, dict)
        or not metadata.get("message_identity")
    ):
        return
    here = shown_path(unit_dir, archive_root)
    if len(recorded) < len(documents):
        found.would_fork.append(
            (
                here,
                f"{len(documents)} files stored under {len(recorded)} names: two shared a name",
            )
        )
        return
    stated = str(metadata.get("source_path") or "")
    if not stated:
        found.fork_cannot_tell.append(here)
        return
    source = Path(stated)
    if source.is_file():
        return  # one file, named by its basename: nothing about it changed
    if not source.is_dir():
        found.fork_cannot_tell.append(here)
        return
    from email_to_disk.acquire.importer import UnitPlan, _identity_names, _unit_files

    files, _links = _unit_files(source)
    names = set(
        _identity_names(UnitPlan(title=source.name, source=source, files=files))
    )
    if names != set(recorded):
        found.would_fork.append(
            (here, "the source folder now yields different files or names")
        )
