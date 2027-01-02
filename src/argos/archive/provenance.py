"""Why a Markdown file in a mailbox exists: a record, not a guess.

The problem this closes. Nothing on disk recorded why a ``.md`` file was there,
so every reader had to infer it from the name - and the inference is genuinely
undecidable. `Angebot_final.md` may be a translation of `Angebot.md` or an
unrelated document; `Rechnung_2.md` is a name the *exporter* produces for a
second same-named attachment and looks exactly like a derived file. Both
directions have already cost this project a bug: the name rules dropped genuine
attachments as false-positive translations (bug 19),
and the translator's complete absence of such rules made it treat its own output
as input (bugs 1 and 2). Every tightening of a
heuristic trades one silent-loss direction for the other; a record removes the
dilemma instead of rebalancing it. That is
feature 2.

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
below (bug 52, old decision 4).

**Only a positive, recognised record counts as proof.** A directory with no
manifest, a malformed one, or one written by something else are treated
identically: unknown, therefore no claim, therefore the name heuristic decides -
the same rule the translator's front matter follows. This module can currently
only *add* certainty that a file is ours. Using a manifest's *absence* of an
entry to prove a file is **not** ours needs the manifest to be complete for that
directory, which is a separate argument and belongs to
feature 12, the reader
that needs it.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import hashlib
import json
import re
from pathlib import Path

from .email_tools import normalise_filename

#: The manifests parsed inside ``manifests_read_once``, by directory.
_READ_MANIFESTS: ContextVar[dict | None] = ContextVar("read_manifests", default=None)

#: Hidden on purpose. `storage.is_pipeline_output` already refuses every
#: dotfile, so the manifest cannot be mistaken for an attachment by the stage
#: that would otherwise try to convert it.
SIDECAR_MANIFEST_NAME = ".sidecars.json"

#: Written into every manifest and matched on read, exactly as the translator's
#: front matter does. Any other value means the file is not ours to trust.
GENERATOR = "argos.convert"

#: What convert wrote until 0.17.0, under the former name of this program. An
#: archive still holds it, and without it every sidecar would look unknown.
FORMER_GENERATOR = "email-to-disk.convert"

MANIFEST_VERSION = 1

#: What one attempt ended as. An empty ``status`` is a record written before
#: the field existed: it says nothing, and must not be read as a failure.
STATUS_CONVERTED = "converted"
STATUS_SKIPPED = "skipped"
STATUS_FAILED = "failed"

#: What a run or a reading of the archive counts for an attachment whose
#: recorded failure says it holds no text. Never written into a manifest: the
#: row stays ``failed``, so nothing reads it as a sidecar written.
STATUS_NOTHING_FOUND = "nothing_found"

#: The reasons a converter gives when it read the file and found no text or
#: no speech in it. Each is a fact of the file, so reading it again gives the
#: same answer, and only ``convert --force`` does. Every other reason, such as
#: a file the decoder cannot read or a missing engine, stays a failure.
NO_TEXT_DETECTED = "OCR executed but no readable text was detected"
NO_READABLE_TEXT = "File contained no readable text"
NO_SPEECH = "no speech detected"
ONLY_SILENCE_PHRASES = "no speech detected (only phrases Whisper produces on silence)"
NO_SOUND_TRACK = "no sound track, so nothing to transcribe"
NOTHING_FOUND_REASONS = frozenset(
    {
        NO_TEXT_DETECTED,
        NO_READABLE_TEXT,
        NO_SPEECH,
        ONLY_SILENCE_PHRASES,
        NO_SOUND_TRACK,
    }
)


def found_nothing(reason: str | None) -> bool:
    """Whether a recorded failure says the file holds no text or no speech."""
    return reason in NOTHING_FOUND_REASONS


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
    bug 53.
    """
    try:
        return bool(
            OCR_MARKER.search(path.read_text(encoding="utf-8", errors="ignore"))
        )
    except OSError:
        return False


#: Audio files: a voice message or another recording with no picture. Here,
#: not in ``convert``, because a row for an audio file's sidecar is a
#: transcript whoever writes the row, and this package must not import that one.
AUDIO_SUFFIXES = (
    ".opus",
    ".ogg",
    ".oga",
    ".m4a",
    ".mp3",
    ".wav",
    ".aac",
    ".amr",
    ".caf",
    ".flac",
)


#: Video files. The audio converter transcribes their sound track and reads
#: no picture. A chat sends a video, a round video message, or a screen
#: recording in these containers.
VIDEO_SUFFIXES = (".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi")

#: The suffixes the audio converter reads: its sidecar is a transcript.
HEARD_SUFFIXES = AUDIO_SUFFIXES + VIDEO_SUFFIXES


def is_audio_name(name: str) -> bool:
    """Whether a file of this name is an audio file, such as a voice message."""
    return Path(name).suffix.lower() in AUDIO_SUFFIXES


def is_heard_name(name: str) -> bool:
    """Whether a file of this name is one the audio converter transcribes."""
    return Path(name).suffix.lower() in HEARD_SUFFIXES


@dataclass(frozen=True)
class TranscriptRecord:
    """Which engine and model heard one audio file, and what it reported.

    Kept beside the transcript and never in it: the sidecar holds the words
    alone, because a quote is verified against its bytes. ``member`` names the
    file inside a ZIP and is empty otherwise.
    """

    engine: str = ""
    engine_version: str = ""
    engine_sha256: str = ""
    model: str = ""
    model_sha256: str = ""
    vad_model: str = ""
    vad_model_sha256: str = ""
    language: str = ""
    language_pinned: bool = False
    vad: bool = False
    duration_seconds: float | None = None
    decoding: str = ""
    suspect: tuple[str, ...] = ()
    replaced_bytes: int = 0
    local: bool | None = None
    member: str = ""


_TRANSCRIPT_FIELDS = (
    "engine",
    "engine_version",
    "engine_sha256",
    "model",
    "model_sha256",
    "vad_model",
    "vad_model_sha256",
    "language",
    "language_pinned",
    "vad",
    "duration_seconds",
    "decoding",
    "suspect",
    "replaced_bytes",
    "local",
)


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
    (feature 41).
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
    #: True for a transcript of an audio file: the twin of ``used_ocr``. The
    #: fields down to ``local`` say which engine and model heard it, and are
    #: written only for such a row (feature 42).
    transcribed: bool = False
    engine: str = ""
    engine_version: str = ""
    engine_sha256: str = ""
    model: str = ""
    model_sha256: str = ""
    vad_model: str = ""
    vad_model_sha256: str = ""
    language: str = ""
    language_pinned: bool = False
    vad: bool = False
    duration_seconds: float | None = None
    decoding: str = ""
    suspect: tuple[str, ...] = ()
    replaced_bytes: int = 0
    #: Where it was computed. ``None`` is "not recorded", never "not local".
    local: bool | None = None
    #: A ZIP's transcribed members. The ZIP row's own ``transcribed`` stays False.
    transcribed_members: tuple[TranscriptRecord, ...] = ()
    #: Why the latest attempt failed, when the sidecar of an earlier success
    #: is still on disk and its row was therefore kept.
    last_error: str = ""


def transcript_fields(record: SidecarRecord | TranscriptRecord) -> dict[str, object]:
    """The transcript provenance of a row or a member, by field name."""
    return {name: getattr(record, name) for name in _TRANSCRIPT_FIELDS}


def _transcript_json(record: SidecarRecord | TranscriptRecord) -> dict[str, object]:
    fields = transcript_fields(record)
    fields["suspect"] = list(record.suspect)
    return fields


def _read_transcript(entry: dict) -> dict[str, object]:
    """Transcript fields out of one JSON mapping, every absent key defaulted."""
    duration = entry.get("duration_seconds")
    replaced = entry.get("replaced_bytes")
    suspect = entry.get("suspect")
    local = entry.get("local")
    return {
        **{
            name: str(entry.get(name, ""))
            for name in (
                "engine",
                "engine_version",
                "engine_sha256",
                "model",
                "model_sha256",
                "vad_model",
                "vad_model_sha256",
                "language",
                "decoding",
            )
        },
        "language_pinned": entry.get("language_pinned") is True,
        "vad": entry.get("vad") is True,
        "duration_seconds": (
            float(duration)
            if isinstance(duration, (int, float)) and not isinstance(duration, bool)
            else None
        ),
        "suspect": (
            tuple(str(item) for item in suspect) if isinstance(suspect, list) else ()
        ),
        "replaced_bytes": (
            replaced
            if isinstance(replaced, int) and not isinstance(replaced, bool)
            else 0
        ),
        "local": local if isinstance(local, bool) else None,
    }


def render_manifest(records: dict[str, SidecarRecord]) -> str:
    """Serialise a directory's records. Sorted, so a rewrite is a real diff.

    ``manifest_version`` is unchanged by the three fields added for
    bug 52, or by ``sha256`` and
    ``hand_edited`` from feature 41: extra keys are what every reader here
    already tolerates, and ``read_manifest`` has never gated on the version -
    bumping it would only invite one to start.
    """
    return json.dumps(
        {
            "generated_by": GENERATOR,
            "manifest_version": MANIFEST_VERSION,
            "sidecars": {
                name: _row_json(record) for name, record in sorted(records.items())
            },
        },
        indent=2,
    )


def _row_json(record: SidecarRecord) -> dict[str, object]:
    """One row. The transcript keys are written for a transcript only.

    So an OCR or text row keeps the nine keys it always had, and none of them
    is ever claimed to have been computed anywhere (``local``).
    """
    row: dict[str, object] = {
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
    if record.transcribed:
        row["transcribed"] = True
        row.update(_transcript_json(record))
    if record.transcribed_members:
        row["transcribed_members"] = [
            {"member": member.member, **_transcript_json(member)}
            for member in record.transcribed_members
        ]
    if record.last_error:
        row["last_error"] = record.last_error
    return row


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

    Inside ``manifests_read_once`` each directory's file is parsed once, and
    every call gets its own copy of that reading.
    """
    parsed = _READ_MANIFESTS.get()
    if parsed is None:
        return _parse_manifest(directory)
    key = Path(directory)
    if key not in parsed:
        parsed[key] = _parse_manifest(key)
    return dict(parsed[key])


@contextmanager
def manifests_read_once() -> Iterator[None]:
    """Parse each directory's manifest once inside the block (W-63).

    For a reader that writes no manifest, such as one index build, whose
    readers asked for each unit's manifest about five times. A manifest
    written inside the block is not seen by a later read in it.
    """
    token = _READ_MANIFESTS.set({})
    try:
        yield
    finally:
        _READ_MANIFESTS.reset(token)


def _parse_manifest(directory: Path) -> dict[str, SidecarRecord]:
    """The manifest file of ``directory``, read as ``read_manifest`` describes."""
    path = Path(directory) / SIDECAR_MANIFEST_NAME
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(payload, dict):
        return {}
    if payload.get("generated_by") not in (GENERATOR, FORMER_GENERATOR):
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
            page_count=pages
            if isinstance(pages, int) and not isinstance(pages, bool)
            else None,
            sha256=_digest_field(entry.get("sha256")),
            # Only a literal true marks a file: anything else read as "edited"
            # would make `convert --force` refuse a file nobody touched.
            hand_edited=entry.get("hand_edited") is True,
            transcribed=entry.get("transcribed") is True,
            transcribed_members=_read_members(entry.get("transcribed_members")),
            last_error=str(entry.get("last_error", "")),
            **_read_transcript(entry),
        )
    return records


def _read_members(value: object) -> tuple[TranscriptRecord, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(
        TranscriptRecord(member=str(item.get("member", "")), **_read_transcript(item))
        for item in value
        if isinstance(item, dict)
    )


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
