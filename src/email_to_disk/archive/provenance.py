"""Why a Markdown file in a mailbox exists: a record, not a guess.

The problem this closes. Nothing on disk recorded why a ``.md`` file was there,
so every reader had to infer it from the name - and the inference is genuinely
undecidable. `Angebot_final.md` may be a translation of `Angebot.md` or an
unrelated document; `Rechnung_2.md` is a name the *exporter* produces for a
second same-named attachment and looks exactly like a derived file. Both
directions have already cost this project a bug: the name rules dropped genuine
attachments as false-positive translations ([bug 19](../../../docs/bugs/extraction.md)),
and the translator's complete absence of such rules made it treat its own output
as input ([bugs 1 and 2](../../../docs/bugs/translator.md)). Every tightening of a
heuristic trades one silent-loss direction for the other; a record removes the
dilemma instead of rebalancing it. That is
[feature 2](../../../docs/features/02-sidecar-provenance-tracking.md).

**The record is beside the sidecars, not inside them.** The translator writes
its provenance into the file it produces, as front matter, and for translations
that is right - a translation is prose and a header is at home in it. Extraction
sidecars cannot take the same treatment, for two reasons that are not matters of
taste:

1. **A sidecar's bytes are the model's input.** Prepending a header would put
   `generated_by:` in front of the text every extraction is performed on, and in
   front of the quotes every verification is checked against.
2. **A sidecar's mtime is load-bearing.** `convert` deliberately leaves a
   byte-identical result untouched so that its mtime keeps meaning "the text
   changed" rather than "the file was visited" - which is the entire signal
   `summarize --redo-changed-sources` runs on. Rewriting every sidecar to add a
   header would tell that flag every message needs re-analysing, which on this
   corpus is hours of local inference bought with nothing.

So the record is a small manifest per directory. It travels with the folder if
the folder is copied - the failure this idea's page specifically worried about -
which a mailbox-root file would not, and unlike the retired
`conversion_history.json` it is merged rather than rebuilt, so it can answer a
question about a past extraction. It is now the *only* record of one: that file
named absolute paths and was rewritten wholesale every run, and everything it
uniquely held (`status`, `error_message`, `page_count`) lives on the record
below ([bug 52](../../../docs/bugs/extraction.md), DECISIONS #4).

**Only a positive, recognised record counts as proof.** A directory with no
manifest, a malformed one, or one written by something else are treated
identically: unknown, therefore no claim, therefore the name heuristic decides -
the same rule the translator's front matter follows. This module can currently
only *add* certainty that a file is ours. Using a manifest's *absence* of an
entry to prove a file is **not** ours needs the manifest to be complete for that
directory, which is a separate argument and belongs to
[feature 12](../../../docs/features/12-text-and-markdown-as-input.md), the reader
that needs it.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import re
from pathlib import Path

from .email_tools import normalise_filename

#: Hidden on purpose. `storage.is_pipeline_output` already refuses every
#: dotfile, so the manifest cannot be mistaken for an attachment by the stage
#: that would otherwise try to convert it.
SIDECAR_MANIFEST_NAME = ".sidecars.json"

#: Written into every manifest and matched on read, exactly as the translator's
#: front matter does. Any other value means the file is not ours to trust.
GENERATOR = "email-to-disk.convert"

MANIFEST_VERSION = 1

#: What one attempt ended as. An empty ``status`` is a record written before
#: the field existed: it says nothing, and must not be read as a failure.
STATUS_CONVERTED = "converted"
STATUS_SKIPPED = "skipped"
STATUS_FAILED = "failed"


#: The marker the OCR fallback writes into a sidecar it produced, matching both
#: the plain form and the one recording a corrected rotation ("(OCR, rotated
#: 90deg)"). It lives in the sidecar's own bytes, which makes it the one piece of
#: OCR evidence that survives everything else being rebuilt.
OCR_MARKER = re.compile(r"<!--\s*Page\s+\d+\s+\(OCR[^)]*\)\s*-->")


def sidecar_shows_ocr(path: Path) -> bool:
    """Whether this sidecar's own text says it came from OCR.

    Used when an extraction is *skipped* - the sidecar is already there, so the
    extractor produced no result to read ``used_ocr`` from, and the only honest
    answer is the one the file itself carries. Reading it is what stops a
    backfill recording a negative it never measured; see
    [bug 53](../../../docs/bugs/extraction.md).
    """
    try:
        return bool(OCR_MARKER.search(path.read_text(encoding="utf-8", errors="ignore")))
    except OSError:
        return False


@dataclass(frozen=True)
class SidecarRecord:
    """What one extraction recorded about the file it wrote - or tried to.

    ``used_ocr`` is the field with a reader waiting for it: `report` currently
    re-derives OCR provenance by scanning each sidecar's text for the
    ``<!-- Page N (OCR) -->`` markers the OCR path leaves behind, which works
    but asks the artifact to remember something the extractor knew outright.

    ``status``, ``error_message`` and ``page_count`` are what the retired
    `conversion_history.json` held that nothing else did. Every field has a
    default, so a manifest written before they existed still reads - and an
    empty ``status`` is exactly that case, not a claim of any outcome.

    A **failed** attempt is recorded under the name it *meant* to write, so the
    reason survives in the folder it happened in rather than in one file at the
    archive root. That is a record of an attempt and not a claim that the name
    is ours: ``written_sidecars`` is what turns a record into such a claim.

    ``sha256`` is the digest of the bytes `convert` left in the sidecar, and is
    how a hand-corrected sidecar is told from `convert`'s own output
    ([feature 41](../../../docs/features/41-a-correction-a-re-run-cannot-erase.md)).
    Empty means no digest was ever taken - a row written before the field
    existed - which is *not* a claim that the file was edited: the first
    `convert` to see it records the bytes it finds as the baseline.
    ``hand_edited`` is the owner's own word for a file corrected before that
    baseline existed (`convert --mark-edited`).
    """

    source_file: str
    extractor: str = ""
    used_ocr: bool = False
    generated_at: str = ""
    status: str = ""
    error_message: str = ""
    page_count: int | None = None
    sha256: str = ""
    hand_edited: bool = False


def render_manifest(records: dict[str, SidecarRecord]) -> str:
    """Serialise a directory's records. Sorted, so a rewrite is a real diff.

    ``manifest_version`` is unchanged by the three fields added for
    [bug 52](../../../docs/bugs/extraction.md), or by ``sha256`` and
    ``hand_edited`` from feature 41: extra keys are what every reader here
    already tolerates, and ``read_manifest`` has never gated on the version -
    bumping it would only invite one to start.
    """
    return json.dumps(
        {
            "generated_by": GENERATOR,
            "manifest_version": MANIFEST_VERSION,
            "sidecars": {
                name: {
                    "source_file": record.source_file,
                    "extractor": record.extractor,
                    "used_ocr": record.used_ocr,
                    "generated_at": record.generated_at,
                    "status": record.status,
                    "error_message": record.error_message,
                    "page_count": record.page_count,
                    "sha256": record.sha256,
                    "hand_edited": record.hand_edited,
                }
                for name, record in sorted(records.items())
            },
        },
        indent=2,
    )


def read_manifest(directory: Path) -> dict[str, SidecarRecord]:
    """Every sidecar this directory's manifest claims, or {} when it makes no claim.

    Empty covers all four unusable cases - no manifest, unreadable, not JSON,
    written by something else - because they are the same finding: nothing here
    is proof of anything, so the caller must fall back to its heuristic. An
    entry that is not a mapping is dropped individually rather than discarding
    the whole manifest with it.

    Keys come back NFC (``normalise_filename``), whatever spelling the JSON
    holds, so a caller comparing against a ``path.name`` from ``iterdir`` is
    comparing the same form. Two keys that differ only in normalisation are one
    directory entry, so the later row wins rather than both being kept.
    """
    path = Path(directory) / SIDECAR_MANIFEST_NAME
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(payload, dict) or payload.get("generated_by") != GENERATOR:
        return {}
    entries = payload.get("sidecars")
    if not isinstance(entries, dict):
        return {}

    records: dict[str, SidecarRecord] = {}
    for name, entry in entries.items():
        if not isinstance(name, str) or not isinstance(entry, dict):
            continue
        pages = entry.get("page_count")
        records[normalise_filename(name)] = SidecarRecord(
            source_file=str(entry.get("source_file", "")),
            extractor=str(entry.get("extractor", "")),
            used_ocr=bool(entry.get("used_ocr", False)),
            generated_at=str(entry.get("generated_at", "")),
            status=str(entry.get("status", "")),
            error_message=str(entry.get("error_message", "")),
            # A page count is a measurement or it is absent; a bool is neither,
            # and `isinstance(True, int)` would otherwise let one through.
            page_count=pages if isinstance(pages, int) and not isinstance(pages, bool) else None,
            sha256=_digest_field(entry.get("sha256")),
            # Only a literal true marks a file: anything else read as "edited"
            # would make `convert --force` refuse a file nobody touched.
            hand_edited=entry.get("hand_edited") is True,
        )
    return records


def _digest_field(value: object) -> str:
    """A recorded digest, or "" for anything that cannot be one.

    A value that is not a hex SHA-256 would never match a file, so keeping it
    would declare every such sidecar edited; reading it as absent makes it a
    legacy row instead, which the next `convert` baselines.
    """
    if isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value.lower()):
        return value.lower()
    return ""


def written_sidecars(directory: Path) -> dict[str, SidecarRecord]:
    """The records that are proof this directory holds a sidecar we wrote.

    Two narrowings of ``read_manifest``, and every reader that classifies a
    file wants both:

    - **A failure is not a claim.** It is keyed by the name the attempt meant
      to write, and nothing was written under it. Counting it would let a
      failed `broken.pdf` decide what a later, unrelated `broken.pdf.md` is -
      and the failure may be precisely that the name was already the user's own
      document, which is the false manifest row that once made `--force`
      entitled to delete it.
    - **The file has to be there.** A record of a path that does not exist
      cannot make anything an input.

    ``read_manifest`` stays the raw reading, for the one caller that wants the
    failures: reconstructing the archive-wide view `stats` prints.
    """
    directory = Path(directory)
    return {
        name: record
        for name, record in read_manifest(directory).items()
        if record.status != STATUS_FAILED and (directory / name).exists()
    }


def merged_manifest(
    directory: Path, records: dict[str, SidecarRecord]
) -> dict[str, SidecarRecord]:
    """This run's records on top of what the directory already recorded.

    Merged rather than replaced because a run converts what it was asked to
    convert: a manifest that dropped every sidecar this run did not touch would
    lose provenance each time someone converted a single file, which is exactly
    the "rebuilt from scratch" property that left `conversion_history.json`
    unable to answer a question about a past extraction.

    A later success therefore merges over the failed row it left behind, which
    is how the reason for a failure stops being reported once it is fixed.
    """
    merged = read_manifest(directory)
    merged.update(
        {normalise_filename(name): record for name, record in records.items()}
    )
    return merged


def recorded_sidecar(directory: Path, name: str) -> SidecarRecord | None:
    """This directory's record for one Markdown file, if it has one."""
    return read_manifest(directory).get(normalise_filename(name))


def sidecar_digest(path: Path) -> str:
    """SHA-256 hex of the file's bytes, or "" when it cannot be read.

    The bytes on disk rather than the text `convert` meant to write: that is
    what a later reading compares against, whatever the platform did to line
    endings on the way out.
    """
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return ""


def is_hand_edited(record: SidecarRecord | None, path: Path) -> bool:
    """Whether a human changed this sidecar after `convert` wrote it.

    True when the owner said so (``hand_edited``), or when a digest was
    recorded and the file no longer has it. A record with no digest is **not**
    edited: it predates the digest, and treating it as edited would make
    `convert --force` refuse the whole of an older archive (feature 41,
    decision 6). Whether the file exists is the caller's question: a missing
    or unreadable one has no digest, so a recorded one reads as changed.
    """
    if record is None:
        return False
    if record.hand_edited:
        return True
    return bool(record.sha256) and sidecar_digest(path) != record.sha256


def hand_edited_sidecars(directory: Path) -> set[str]:
    """The sidecar names this directory's manifest records that are edited now.

    Only files that exist: a row for a file since deleted describes nothing a
    reader could show. Names are NFC, as ``read_manifest`` returns them.
    """
    directory = Path(directory)
    return {
        name
        for name, record in read_manifest(directory).items()
        if (directory / name).is_file() and is_hand_edited(record, directory / name)
    }
