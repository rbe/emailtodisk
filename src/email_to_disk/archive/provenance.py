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
which a mailbox-root file would not, and unlike `conversion_history.json` it is
merged rather than rebuilt, so it can answer a question about a past extraction.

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
import json
import re
from pathlib import Path

#: Hidden on purpose. `storage.is_pipeline_output` already refuses every
#: dotfile, so the manifest cannot be mistaken for an attachment by the stage
#: that would otherwise try to convert it.
SIDECAR_MANIFEST_NAME = ".sidecars.json"

#: Written into every manifest and matched on read, exactly as the translator's
#: front matter does. Any other value means the file is not ours to trust.
GENERATOR = "email-to-disk.convert"

MANIFEST_VERSION = 1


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
    """What one extraction recorded about the file it wrote.

    ``used_ocr`` is the field with a reader waiting for it: `report` currently
    re-derives OCR provenance by scanning each sidecar's text for the
    ``<!-- Page N (OCR) -->`` markers the OCR path leaves behind, which works
    but asks the artifact to remember something the extractor knew outright.
    """

    source_file: str
    extractor: str = ""
    used_ocr: bool = False
    generated_at: str = ""


def render_manifest(records: dict[str, SidecarRecord]) -> str:
    """Serialise a directory's records. Sorted, so a rewrite is a real diff."""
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
        records[name] = SidecarRecord(
            source_file=str(entry.get("source_file", "")),
            extractor=str(entry.get("extractor", "")),
            used_ocr=bool(entry.get("used_ocr", False)),
            generated_at=str(entry.get("generated_at", "")),
        )
    return records


def merged_manifest(
    directory: Path, records: dict[str, SidecarRecord]
) -> dict[str, SidecarRecord]:
    """This run's records on top of what the directory already recorded.

    Merged rather than replaced because a run converts what it was asked to
    convert: a manifest that dropped every sidecar this run did not touch would
    lose provenance each time someone converted a single file, which is exactly
    the "rebuilt from scratch" property that makes `conversion_history.json`
    unable to answer a question about a past extraction.
    """
    merged = read_manifest(directory)
    merged.update(records)
    return merged


def recorded_sidecar(directory: Path, name: str) -> SidecarRecord | None:
    """This directory's record for one Markdown file, if it has one."""
    return read_manifest(directory).get(name)
