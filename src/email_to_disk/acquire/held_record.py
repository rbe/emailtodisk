"""A record that another subsystem hands over a second time joins the unit that holds it.

``rbe/reelbox`` can send a video first, and again when it has its transcript.
The unit is found by the bytes of its recordings and images, inside
``files/<source>/`` only (ADR-2026-12-18-65v). Its folder and its recordings
stay. New transcripts are added, a transcript of other words replaces the older
one unless a person edited that, and the origin is recorded.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from email_to_disk.acquire.importer import UnitPlan, _digests, _safe_name, origin_fields
from email_to_disk.archive import time_frame
from email_to_disk.archive.email_tools import EmailTools, normalise_filename
from email_to_disk.archive.identity import digest_file, identity_for_documents
from email_to_disk.archive.provenance import read_manifest, sidecar_digest
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.archive.units import recorded_origin, write_json_document


#: Files that can say what a recording says. They do not tell two records apart.
TEXT_SUFFIXES = frozenset({".txt", ".vtt", ".srt"})


def held_digests(metadata: dict) -> dict[str, str]:
    """Name in the unit folder -> digest, from the two lists that an import records in one order."""
    documents = metadata.get("documents")
    digests = metadata.get("document_digests")
    if not isinstance(documents, list) or not isinstance(digests, dict):
        return {}
    return {
        name: digest
        for name, digest in zip(documents, digests.values())
        if isinstance(name, str) and isinstance(digest, str) and digest
    }


def _media(digests: dict[str, str]) -> set[str]:
    return {
        digest
        for name, digest in digests.items()
        if Path(name).suffix.lower() not in TEXT_SUFFIXES
    }


def _holds(unit_dir: Path, held: dict[str, str], wanted: dict[str, str]) -> bool:
    """Whether the folder has the same recordings and images, and each other file of ``wanted``."""
    present = {
        name: digest for name, digest in held.items() if (unit_dir / name).is_file()
    }
    return _media(present) == _media(wanted) and set(wanted.values()) <= set(
        present.values()
    )


def holding_unit(storage: ArchiveStorage, unit: UnitPlan, tree: Path) -> Path | None:
    """The unit below ``tree`` with the same recordings and images as ``unit``, or None."""
    wanted = {
        name: digest
        for name, digest in _digests(unit).items()
        if name not in unit.transcript_of
    }
    if not _media(wanted) or "" in wanted.values():
        return None
    root = storage.base_path / tree
    for unit_dir in storage.list_unit_dirs():
        if root not in unit_dir.parents:
            continue
        metadata = ArchiveStorage.load_unit_metadata(
            unit_dir, archive_root=storage.archive_root
        )
        if _holds(unit_dir, held_digests(metadata or {}), wanted):
            return unit_dir
    return None


def join_unit(storage: ArchiveStorage, unit: UnitPlan, unit_dir: Path) -> None:
    """Add to ``unit_dir`` what ``unit`` brings and the folder does not hold yet."""
    metadata = ArchiveStorage.load_unit_metadata(unit_dir) or {}
    held = held_digests(metadata)
    names = {digest: name for name, digest in held.items()}
    digests = _digests(unit)
    recorded = metadata.get("transcripts")
    transcripts = dict(recorded) if isinstance(recorded, dict) else {}
    for path in unit.files:
        announced = unit.transcript_of.get(path.name)
        if announced is None:
            continue
        recording = names[digests[announced]]
        name = _place_transcript(unit_dir, path, held, recording, transcripts)
        transcripts[name] = recording
        _remove_own_sidecar(unit_dir, name)
    _record_join(storage, unit, unit_dir, metadata, transcripts)


def _place_transcript(
    unit_dir: Path,
    path: Path,
    held: dict[str, str],
    recording: str,
    transcripts: dict[str, str],
) -> str:
    """Bring one transcript into the unit, over the older one of its kind. Answers its name there.

    A transcript that a person edited in the unit stays.
    """
    digest = digest_file(path)
    for name, known in held.items():
        if known == digest and transcripts.get(name, recording) == recording:
            return name
    for name, heard in transcripts.items():
        if heard == recording and Path(name).suffix == path.suffix:
            if _is_as_recorded(unit_dir / name, held.get(name)):
                _copy_whole(path, unit_dir / name)
            return name
    # A join that stopped before it was recorded has left the file here.
    left = unit_dir / _safe_name(path.name)
    if left.name not in held and left.is_file() and digest_file(left) == digest:
        return left.name
    target = EmailTools.unique_path(unit_dir, left.name)
    _copy_whole(path, target)
    return target.name


def _is_as_recorded(path: Path, digest: str | None) -> bool:
    return not path.is_file() or digest_file(path) == digest


def _copy_whole(source: Path, target: Path) -> None:
    """Copy, so that a stop leaves the old file or the new one and never a part."""
    waiting = target.with_name(f".{target.name}.tmp")
    try:
        shutil.copy2(source, waiting)
        waiting.replace(target)
    finally:
        waiting.unlink(missing_ok=True)


def _joined_origin(metadata: dict, unit: UnitPlan, zone) -> dict:
    """The origin and the date to record. A unit that names another address keeps its own."""
    held = recorded_origin(metadata)
    if held.get("url") and unit.origin.get("url", held["url"]) != held["url"]:
        return {}
    fields = origin_fields({**held, **unit.origin})
    if unit.published is None:
        return fields
    return {
        **fields,
        "date": time_frame.stamp_in(unit.published, zone),
        "date_synthesised": False,
    }


def _remove_own_sidecar(unit_dir: Path, transcript: str) -> None:
    """Delete the text that ``convert`` made of a file before it was known as a transcript.

    The words would stand in the unit twice. A sidecar that a person edited stays.
    """
    sidecar = ArchiveStorage.sidecar_path_for(unit_dir / transcript)
    row = read_manifest(unit_dir).get(normalise_filename(sidecar.name))
    if row is None or row.hand_edited or not sidecar.is_file():
        return
    if row.sha256 and row.sha256 == sidecar_digest(sidecar):
        sidecar.unlink()


def _record_join(
    storage: ArchiveStorage,
    unit: UnitPlan,
    unit_dir: Path,
    metadata: dict,
    transcripts: dict[str, str],
) -> None:
    documents = list(metadata.get("documents") or [])
    digests = dict(metadata.get("document_digests") or {})
    keys = dict(zip(documents, digests))
    documents += [name for name in transcripts if name not in documents]
    for name in transcripts:
        if (unit_dir / name).is_file():
            digests[keys.get(name, name)] = digest_file(unit_dir / name)
    identity = identity_for_documents(digests)
    joined = {
        **metadata,
        "documents": documents,
        "document_digests": digests,
        "message_identity": identity,
        "content_digest": identity.removeprefix("sha256:"),
        **({"transcripts": transcripts} if transcripts else {}),
        **_joined_origin(metadata, unit, storage.zone),
    }
    if joined != metadata:
        write_json_document(ArchiveStorage.unit_metadata_path(unit_dir), joined)
