"""Read/write ``analysis.json``, with a migration path.

``analysis.json`` is a *versioned artifact, not a cache*. Re-extracting a large
mailbox is hours of local inference, so a schema tweak must never be a reason
to throw the old output away. Hence:

- every file carries ``schema_version``;
- ``MIGRATIONS`` maps a version to a function that upgrades a raw dict by
  exactly one version, and ``load()`` applies them in sequence and rewrites the
  upgraded file in place;
- a file from a *newer* schema than this code understands is refused with a
  clear message rather than silently misread;
- an unreadable file raises ``AnalysisReadError`` so the batch can report it
  and carry on, instead of crashing on message 200.
"""

from __future__ import annotations

from collections.abc import Callable
import json
from pathlib import Path
from typing import Any

from email_to_disk.analysis.schema import (
    SCHEMA_VERSION,
    UNMEASURED_OVERLAP,
    EmailAnalysis,
)
from email_to_disk.analysis.serde import analysis_from_dict, analysis_to_dict
from email_to_disk.archive.display import shown_path
from email_to_disk.archive.storage import ANALYSIS_FILENAME, atomic_write_text


class AnalysisStoreError(Exception):
    """Base class for problems reading a stored analysis."""


class AnalysisReadError(AnalysisStoreError):
    """The file exists but could not be read or parsed."""


class FutureSchemaVersionError(AnalysisStoreError):
    """The file was written by a newer version of this pipeline."""


Migration = Callable[[dict[str, Any]], dict[str, Any]]

# version -> function upgrading a raw dict from that version to version+1.
#
# Ships intentionally near-empty: the machinery is here so that the *next*
# schema change is a five-line addition rather than a redesign. The one entry
# below handles pre-versioned files (no ``schema_version`` key at all, read as
# version 0), which is also what keeps the registry honestly exercised.
MIGRATIONS: dict[int, Migration] = {}


def register_migration(from_version: int) -> Callable[[Migration], Migration]:
    def decorator(func: Migration) -> Migration:
        if from_version in MIGRATIONS:
            raise ValueError(
                f"A migration from version {from_version} is already registered"
            )
        MIGRATIONS[from_version] = func
        return func

    return decorator


@register_migration(0)
def _migrate_0_to_1(data: dict[str, Any]) -> dict[str, Any]:
    """Pre-versioned file -> version 1.

    Version 0 means "no ``schema_version`` key". Fill in the fields version 1
    requires, preserving whatever was already there; ``analysis_from_dict``
    supplies the rest of the defaults.
    """
    upgraded = dict(data)
    upgraded["schema_version"] = 1
    upgraded.setdefault("participants", [])
    upgraded.setdefault("events", [])
    upgraded.setdefault("action_items", [])
    upgraded.setdefault("strategy", "prose" if upgraded.get("gist") else "structured")
    upgraded.setdefault("folder", "")
    return upgraded


@register_migration(1)
def _migrate_1_to_2(data: dict[str, Any]) -> dict[str, Any]:
    """Version 1 -> 2: records carry a verification reason, the file a summary.

    Version 1 *discarded* records that failed verification, so a v1 file holds
    only survivors. The counts reconstructed here therefore describe what is
    left, not what the model produced, and are marked ``legacy: true`` so a
    100%-verified summary from a migrated file is not mistaken for evidence
    that the model behaved. Re-run with ``--force`` to get true counts.
    """
    upgraded = dict(data)
    upgraded["schema_version"] = 2

    total = 0
    verified = 0
    unverified = 0
    for key in ("events", "action_items"):
        records = upgraded.get(key)
        if records is None:
            continue
        if not isinstance(records, list):
            print(
                f"⚠️  Migration to schema 2: '{key}' is {type(records).__name__}, not a list - ignoring it."
            )
            upgraded[key] = []
            continue
        migrated = []
        for record in records:
            if not isinstance(record, dict):
                # Junk cannot be migrated into a record. Mapping it to {} let
                # the dataclass defaults fill it in - including verified=True -
                # so a v1 file's junk became empty *verified* events that the
                # renderer printed and that inflated the verified count.
                print(
                    f"⚠️  Migration to schema 2: dropping a '{key}' entry that is not an object."
                )
                continue
            record = dict(record)
            is_verified = bool(record.get("verified", True))
            record.setdefault("verification_reason", "" if is_verified else "quote")
            total += 1
            verified += 1 if is_verified else 0
            unverified += 0 if is_verified else 1
            migrated.append(record)
        upgraded[key] = migrated

    upgraded.setdefault(
        "verification",
        {
            "total": total,
            "verified": verified,
            "unverified": unverified,
            "low_confidence": 0,
            "missing_sources": [],
            "legacy": True,
        },
    )
    return upgraded


@register_migration(2)
def _migrate_2_to_3(data: dict[str, Any]) -> dict[str, Any]:
    """Version 2 -> 3: records carry the measured overlap behind their verdict.

    The measurement needs the source files, which a migration does not have -
    it is handed a dict. So every record is marked unmeasured. A failing one
    grades UNSUPPORTED: provisional, and wrong in the safe direction. A
    verified one keeps its verdict, but that verdict may be the fuzzy
    matcher's that bug 20 replaced, which certified altered amounts and dates;
    stamping it 1.0 claimed an exact match nobody measured (bug 110). Loading
    one says to run `reverify`, which needs no model (``_remind_reverify``).
    """
    upgraded = dict(data)
    upgraded["schema_version"] = 3
    for key in ("events", "action_items"):
        records = upgraded.get(key)
        if not isinstance(records, list):
            continue
        migrated = []
        for record in records:
            if not isinstance(record, dict):
                continue
            record = dict(record)
            record.setdefault("overlap", UNMEASURED_OVERLAP)
            migrated.append(record)
        upgraded[key] = migrated
    return upgraded


@register_migration(4)
def _migrate_4_to_5(data: dict[str, Any]) -> dict[str, Any]:
    """Version 4 -> 5: record which system prompt produced the analysis.

    Left EMPTY rather than stamped with the current prompt's hash. The honest
    value for a file written before this field existed is "unknown", and
    guessing "current" would be the one wrong answer: it would make
    ``--redo-changed-prompt`` skip precisely the messages most likely to be
    stale, since they were analysed under whatever prompt was in force at the
    time. Unknown is treated as stale, which costs a re-run and never a lie.
    """
    upgraded = dict(data)
    upgraded["schema_version"] = 5
    upgraded.setdefault("prompt_hash", "")
    return upgraded


@register_migration(5)
def _migrate_5_to_6(data: dict[str, Any]) -> dict[str, Any]:
    """Version 5 -> 6: record where the inference happened.

    Left UNKNOWN rather than stamped with the provider configured now, for the
    same reason ``_migrate_4_to_5`` leaves ``prompt_hash`` empty - and with more
    at stake. ``inference_local`` stays None, which reads as "nobody recorded
    this", not False and emphatically not True: writing True here would assert
    that a file produced before the field existed was computed locally, which is
    exactly the claim this field was added to stop anyone having to guess at.
    """
    upgraded = dict(data)
    upgraded["schema_version"] = 6
    upgraded.setdefault("inference_provider", "")
    upgraded.setdefault("inference_host", "")
    upgraded.setdefault("inference_local", None)
    return upgraded


@register_migration(6)
def _migrate_6_to_7(data: dict[str, Any]) -> dict[str, Any]:
    """Version 6 -> 7: say where each participant came from.

    Every existing participant becomes ``unrecorded``, and that is the only
    honest answer available. Before this version the header-derived sender and
    recipients and whatever the model named in the text were merged into one
    list with nothing distinguishing them, so a migration cannot recover which
    an entry was - and guessing would be worse than not knowing, because the
    two are exactly the ground-truth/claim distinction the field exists to draw.

    Marking them ``headers`` because most of them probably were would assert
    ground truth for records that may have been the model's; marking them
    ``document`` would demand a quote none of them carry and fail them all. The
    third state is not a placeholder here, it is the answer. Re-run `summarize`
    to get participants that say which they are.
    """
    upgraded = dict(data)
    upgraded["schema_version"] = 7
    participants = upgraded.get("participants")
    if isinstance(participants, list):
        upgraded["participants"] = [
            {**p, "provenance": "unrecorded", "source": None}
            if isinstance(p, dict) and not p.get("provenance")
            else p
            for p in participants
        ]
    return upgraded


@register_migration(3)
def _migrate_3_to_4(data: dict[str, Any]) -> dict[str, Any]:
    """Version 3 -> 4: a payment event can carry a numeric amount.

    Nothing is inferred. An older record's amount stays None rather than being
    parsed out of its description - a number scraped from prose after the fact
    is a guess, and this pipeline's whole premise is that a fact is only as
    good as the text backing it. Re-run `summarize` to have the model fill them.
    """
    upgraded = dict(data)
    upgraded["schema_version"] = 4
    records = upgraded.get("events")
    if isinstance(records, list):
        upgraded["events"] = [
            {
                **record,
                "amount": record.get("amount"),
                "currency": record.get("currency", ""),
            }
            for record in records
            if isinstance(record, dict)
        ]
    return upgraded


def analysis_path(unit_dir: Path) -> Path:
    return Path(unit_dir) / ANALYSIS_FILENAME


class ReviewedAnalysisError(ValueError):
    """An analysis with human corrections applied was about to be stored as model output."""


def _payload(analysis: EmailAnalysis) -> dict[str, Any]:
    """What ``save`` writes for an analysis."""
    return {**analysis_to_dict(analysis), "schema_version": SCHEMA_VERSION}


def rewrite_in_current_form(
    unit_dir: Path, *, dry_run: bool = False, archive_root: str | Path | None = None
) -> bool:
    """Store an ``analysis.json`` again as ``save`` writes one now; whether it differed.

    Nothing the analysis says changes: an older file holds fields that are empty,
    and ``save`` leaves those out. A file that cannot be read is reported and kept.
    """
    target = analysis_path(unit_dir)
    try:
        analysis = load(
            unit_dir,
            upgrade_in_place=False,
            archive_root=archive_root,
            remind_reverify=False,
        )
        if analysis is None:
            return False
        stored = json.loads(target.read_text(encoding="utf-8"))
    except (AnalysisStoreError, OSError, ValueError) as e:
        print(f"⚠️  {e}")
        return False
    if stored == _payload(analysis):
        return False
    if not dry_run:
        save(unit_dir, analysis)
    return True


def save(unit_dir: Path, analysis: EmailAnalysis) -> Path:
    """Write ``analysis.json`` atomically, so an interrupt cannot truncate it.

    Refuses an analysis that ``review.apply`` has touched. Serialising it would
    drop the marks and keep the corrected values, and a human's date would be
    stored as the model's, unmarked and past withdrawing (feature 41).
    """
    if _carries_review(analysis):
        raise ReviewedAnalysisError(
            f"Refusing to write a reviewed analysis to {analysis_path(unit_dir)}: "
            "corrections are applied on the way to a reader, never stored in analysis.json."
        )
    target = analysis_path(unit_dir)
    return atomic_write_text(
        target, json.dumps(_payload(analysis), indent=2, ensure_ascii=False)
    )


def _carries_review(analysis: EmailAnalysis) -> bool:
    if analysis.gist_review:
        return True
    records = (*analysis.events, *analysis.action_items, *analysis.participants)
    return any(record.review for record in records)


def load(
    unit_dir: Path,
    *,
    upgrade_in_place: bool = True,
    archive_root: str | Path | None = None,
    remind_reverify: bool = True,
) -> EmailAnalysis | None:
    """Load ``analysis.json``, upgrading an older file on the way.

    Returns None when there is no file. Raises ``AnalysisReadError`` when there
    is one but it cannot be read — including a typed field that cannot become
    the dataclass — and ``FutureSchemaVersionError`` when it was written by a
    newer pipeline than this one.

    ``archive_root`` is what the file is named relative to in those errors, which
    a run prints as they are; without it they carry the path as given.

    ``remind_reverify`` False keeps the bug-110 reminder quiet: for `reverify`
    itself, which is what the reminder asks for.
    """
    target = analysis_path(unit_dir)
    if not target.exists():
        return None
    where = shown_path(target, archive_root) if archive_root is not None else target

    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        # ValueError: not JSON, or not UTF-8.
        # An OSError's own text repeats the absolute path just named.
        raise AnalysisReadError(
            f"Could not read {where}: {getattr(e, 'strerror', None) or e}"
        ) from e

    if not isinstance(raw, dict):
        raise AnalysisReadError(f"Could not read {where}: expected a JSON object")

    version = raw.get("schema_version", 0)
    if not isinstance(version, int) or isinstance(version, bool):
        raise AnalysisReadError(
            f"Could not read {where}: schema_version is {version!r}, expected an integer"
        )

    if version > SCHEMA_VERSION:
        raise FutureSchemaVersionError(
            f"{where} has schema_version {version}, but this build of email_to_disk "
            f"only understands up to {SCHEMA_VERSION}. Refusing to read it rather than "
            f"risk misinterpreting it - upgrade email_to_disk, or move the file aside."
        )

    migrated = version < SCHEMA_VERSION
    while version < SCHEMA_VERSION:
        migration = MIGRATIONS.get(version)
        if migration is None:
            raise AnalysisReadError(
                f"{where} has schema_version {version}, but no migration from that "
                f"version is registered (need one for every step up to {SCHEMA_VERSION})."
            )
        raw = migration(raw)
        new_version = raw.get("schema_version")
        if not isinstance(new_version, int) or new_version <= version:
            raise AnalysisReadError(
                f"Migration from schema_version {version} of {where} did not advance "
                f"the version (got {new_version!r})."
            )
        version = new_version

    try:
        analysis = analysis_from_dict(raw)
    except (TypeError, ValueError) as e:
        # JSON parsed, but a typed field could not become the dataclass
        # (participant overlap as a list, verification.total as a string).
        # Raising here is what lets load_quietly skip instead of killing
        # the batch — audit A4.
        raise AnalysisReadError(f"Could not read {where}: {e}") from e
    if migrated and upgrade_in_place:
        try:
            save(unit_dir, analysis)
        except OSError as e:
            # The file was read, and the next run upgrades it. Raising here ended
            # a whole run over one folder that cannot be written.
            print(f"⚠️  Could not write {where} in its current form: {e.strerror}")
    if remind_reverify:
        _remind_reverify(analysis, where)
    return analysis


# Whether this run has already said to run `reverify` (bug 110). Per process,
# which is per run: every command is one.
_reverify_reminded = False


def _remind_reverify(analysis: EmailAnalysis, where: object) -> None:
    """Say once per run to re-verify, when ``analysis`` holds a verdict nobody measured.

    A record stored verified with an unmeasured overlap came through the 2->3
    migration: verified before overlap existed, possibly by the fuzzy matcher
    bug 20 replaced. ``verify_analysis`` stamps every verified record 1.0, so
    nothing else writes that pair. Read from the content rather than from the
    migration, because loading upgrades the file in place and the next run
    would otherwise never hear of it.
    """
    global _reverify_reminded
    if _reverify_reminded:
        return
    unmeasured = sum(
        1
        for record in (*analysis.events, *analysis.action_items)
        if record.verified and record.overlap == UNMEASURED_OVERLAP
    )
    if not unmeasured:
        return
    _reverify_reminded = True
    print(
        f"⚠️  {where} holds {unmeasured} record(s) verified before quote matching "
        "was made exact, and possibly more files like it. Run `corpus reverify` "
        "to re-check them against their sources (no model call)."
    )


def load_quietly(
    unit_dir: Path,
    *,
    archive_root: str | Path | None = None,
    remind_reverify: bool = True,
) -> EmailAnalysis | None:
    """``load`` that reports a problem and returns None instead of raising.

    Read-only callers use this: one corrupt file must not take down a run over
    thousands of messages. **Anything that may later write must use
    ``load_for_update`` instead** - None here means "nothing usable came back",
    which is not the same as "nothing is there".
    """
    try:
        return load(
            unit_dir, archive_root=archive_root, remind_reverify=remind_reverify
        )
    except AnalysisStoreError as e:
        print(f"⚠️  Skipping stored analysis: {e}")
        return None


def load_for_update(
    unit_dir: Path, *, archive_root: str | Path | None = None
) -> tuple[EmailAnalysis | None, bool]:
    """Load a stored analysis, and say whether overwriting it is safe.

    Returns ``(analysis, writable)``. ``writable`` is False when a file exists
    but could not be read - a newer ``schema_version``, corrupt JSON, a
    permissions or mount problem.

    This exists because the distinction is load-bearing and ``load_quietly``
    cannot express it. ``load()`` refuses to *read* a newer-schema file
    precisely so it cannot be misinterpreted; a caller that then reads None as
    "not analyzed yet" and saves over it has turned the guard inside out -
    refusing to read became licence to destroy, and the artifact the store
    calls "a versioned artifact, not a cache" was replaced by a downgraded one.
    """
    try:
        return load(unit_dir, archive_root=archive_root), True
    except AnalysisStoreError as e:
        print(f"⚠️  {e}")
        return None, False


def load_all(
    unit_dirs: list[Path], *, archive_root: str | Path | None = None
) -> list[EmailAnalysis]:
    """Every readable stored analysis, in the order the directories were given."""
    found = []
    for unit_dir in unit_dirs:
        analysis = load_quietly(unit_dir, archive_root=archive_root)
        if analysis is not None:
            found.append(analysis)
    return found
