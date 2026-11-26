"""Read-only report over stored ``analysis.json`` files. No LLM calls, writes nothing.

This is the instrument for judging whether extraction is any good, over a
mailbox that may hold thousands of sensitive messages. Two rules follow from
that:

1. **Reuse, don't reparse.** Coverage and corruption handling go through
   ``store.analysis_path`` / ``store.load_quietly`` so a corrupt or
   future-schema ``analysis.json`` is counted the same way every other reader
   in this codebase counts it, instead of this module inventing its own
   failure mode.
2. **Aggregate output only.** Nothing free-text from the mailbox - subject,
   gist, quote, description, participant name/address, actors, or a filename
   - may reach a line of output. ``subtype`` is the one deliberate exception:
   it is a short model-authored category label and the whole point of the
   "other subtypes" section. Source filenames are reduced to an extension
   bucket (``_source_kind``) rather than ever being printed verbatim.
"""

from __future__ import annotations

import argparse
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
import json
from pathlib import Path
import re
import statistics
from typing import Any

from email_to_disk.analysis import review, store
from email_to_disk.analysis.analyzers.structured import action_key, event_key
from email_to_disk.analysis.attribution import heard_inside, source_of
from email_to_disk.analysis.quoted_readings import marker_free_readings
from email_to_disk.archive import corrections
from email_to_disk.archive.body_outcome import (
    ALARMING,
    BodyOutcome,
    classify_body,
    parse_outcome,
)
from email_to_disk.analysis.schema import (
    DATE_CHECK_CONTRADICTED,
    VerificationGrade,
    grade_for,
)
from email_to_disk.settings import AnalysisSettings
from email_to_disk.analysis.schema import (
    EmailAnalysis,
    EventKind,
    ParticipantSource,
    parse_date,
)
from email_to_disk.settings import PipelineSettings
from email_to_disk.archive.email_tools import normalise_filename
from email_to_disk.archive.provenance import sidecar_shows_ocr, written_sidecars
from email_to_disk.archive.storage import (
    BODY_FILENAME,
    ArchiveStorage,
    UnitKind,
    _read_unit_kind,
    analysable_inputs,
)
from email_to_disk.archive.leftovers import Leftovers, scan_unit
from email_to_disk.archive.translation_record import read_provenance

# Buckets match the shape a real run showed: most messages perfect, a small
# tail at 100%. Boundaries are inclusive on the upper edge so an exact 10%,
# 25%, 50%, 99% or 100% drop rate lands unambiguously in one bucket.
DROP_RATE_BUCKETS: tuple[tuple[str, Callable[[float], bool]], ...] = (
    ("0%", lambda r: r <= 0.0),
    ("1-10%", lambda r: 0.0 < r <= 0.10),
    ("11-25%", lambda r: 0.10 < r <= 0.25),
    ("26-50%", lambda r: 0.25 < r <= 0.50),
    ("51-99%", lambda r: 0.50 < r < 1.0),
    ("100%", lambda r: r >= 1.0),
)

_ISO_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ISO_MONTH = re.compile(r"^\d{4}-\d{2}$")
_ISO_YEAR = re.compile(r"^\d{4}$")

_SUBTYPES_SHOWN = 10


@dataclass
class ReportData:
    """Aggregate counts folded over every readable ``analysis.json``. No content."""

    messages_found: int = 0
    messages_with_analysis: int = 0
    messages_no_analysis: int = 0
    messages_unreadable: int = 0
    messages_zero_events: int = 0

    records_total: int = 0
    records_verified: int = 0
    grade_counts: Counter = field(default_factory=Counter)
    records_from_ocr: int = 0
    #: Records citing a machine transcript of audio (feature 42). A ZIP's
    #: sidecar is not one: its members are not split out, so it counts below.
    records_from_transcript: int = 0
    records_from_text_layer: int = 0
    #: Of those, the records citing a ZIP's sidecar that holds machine-heard
    #: members beside written text: counted as text layer, but possibly speech.
    records_from_zip_with_audio: int = 0
    # One entry per message that had at least one record to verify - messages
    # with none are excluded here (they are already visible as
    # messages_zero_events) so they cannot masquerade as a perfect 0% score.
    drop_rates: list[float] = field(default_factory=list)

    kind_counts: Counter = field(default_factory=Counter)
    other_subtypes: Counter = field(default_factory=Counter)

    date_iso: int = 0
    date_unparseable: int = 0
    date_absent: int = 0
    #: Of the ISO dates: contradicted by their own quote (bug 107), and never
    #: checked because the file predates the check (`reverify` sets it).
    date_contradicted: int = 0
    date_unchecked: int = 0

    source_kinds: Counter = field(default_factory=Counter)

    # What the export recovered, per message folder - asked of every folder,
    # including the ones with no analysis yet, because a message that never
    # produced text is exactly the one that will never produce an analysis.
    body_outcomes: Counter = field(default_factory=Counter)
    body_outcomes_recorded: int = 0
    body_outcomes_derived: int = 0
    #: Units with no body by construction. A document unit is a folder of files
    #: and has no message body to have recovered, so classifying one against the
    #: body outcomes would report "nothing at all" for a unit that is entirely
    #: intact - a wrong answer, not merely a useless one.
    units_without_a_body: int = 0
    # Folders that offer no text to the analysis stage at all: no body and no
    # attachment sidecar. `load_unit` returns None for these and every
    # later stage passes over them without a word.
    messages_no_analysable_text: int = 0

    schema_versions: Counter = field(default_factory=Counter)
    models: Counter = field(default_factory=Counter)
    strategies: Counter = field(default_factory=Counter)
    legacy_count: int = 0

    # Where the facts were computed. Three buckets, not two: an analysis written
    # before schema 6 recorded nothing, and "unknown" must not be folded in with
    # "local" - the whole point of the field is that nobody has to guess.
    inference_local: int = 0
    inference_remote: int = 0
    inference_unknown: int = 0
    inference_hosts: Counter = field(default_factory=Counter)
    # The other two records a model writes: relation verdicts and translations,
    # bucketed the same way, "local" / "remote" / "unknown" (bug 94).
    verdict_inference: Counter = field(default_factory=Counter)
    translation_inference: Counter = field(default_factory=Counter)

    # Where each participant came from, and how the quoted ones fared. Counted
    # separately from `records_total` on purpose: every drop rate already stored
    # in this archive was computed over events and action items, and folding a
    # third record type into that denominator would silently change what the
    # number means (see verify._checked_participants).
    participant_provenance: Counter = field(default_factory=Counter)
    participants_unverified: int = 0

    # Records a stored analysis holds more than once. Until bug 51 the dedupe
    # only ran when a message happened to be split into several chunks, so an
    # archive analysed before the fix carries them - and nothing else in this
    # report can show it, because every duplicate verifies.
    records_duplicated: int = 0
    messages_with_duplicates: int = 0

    # Human corrections (feature 41), counted apart. Every figure above is the
    # model's own output read raw, so a hidden record still counts against its
    # verification rate and an amended one keeps its model values there: the
    # rate measures the model, and a correction must not flatter it.
    review_states: Counter = field(default_factory=Counter)
    review_records: Counter = field(default_factory=Counter)
    corrections_withdrawn: int = 0

    #: What imports before wave 102 left (``archive.leftovers``); named, not only counted.
    leftovers: Leftovers = field(default_factory=Leftovers)


def _classify_date(date: str | None) -> str:
    """ "iso" | "unparseable" | "absent". Partial ISO ("2024-07", "2024") counts as iso.

    Delegates to ``parse_date`` rather than re-deriving the rules, which it used
    to do with three regexes and ``date.fromisoformat``. That duplicate was
    wrong the moment a record could carry a time: ``date.fromisoformat`` rejects
    "2024-07-15T14:30", so a perfectly readable timestamped date was counted as
    **unparseable** — a quality regression that would really have been an
    instrument failure, and precisely the risk
    [feature 30](../../../docs/features/30-time-of-day-on-records.md) named before
    it was built.
    """
    if not date or not date.strip():
        return "absent"
    return "iso" if parse_date(date.strip()) is not None else "unparseable"


def _source_kind(filename: str) -> str:
    """Reduce a source filename to an extension bucket - never the filename itself."""
    name = (filename or "").strip()
    if not name:
        return "(unnamed)"
    if name == BODY_FILENAME:
        return "message body"
    parts = name.split(".")
    if len(parts) >= 3 and parts[-1].lower() == "md":
        # Attachment sidecar naming: "report.pdf.md" -> the original was a pdf.
        return f"attachment (.{parts[-2].lower()})"
    if len(parts) >= 2:
        return f"attachment (.{parts[-1].lower()})"
    return "attachment (no extension)"


#: Written beside `message_body.txt` whenever the message had an HTML part, so
#: its presence answers "was there HTML?" for a folder whose metadata is gone.
_HTML_BODY_FILENAME = "message_body.html"


def body_outcome_for(unit_dir: Path, metadata: dict | None) -> tuple[BodyOutcome, bool]:
    """What this folder's export recovered, and whether the export said so.

    Returns ``(outcome, recorded)``. A folder written since this feature carries
    the verdict; every folder written before it is *derived* from the files that
    are there - the body, `message_body.html`, and the attachment list - which
    is sound because those are the same three facts the extractor classified
    from. That is why this is a derivation and not an "unknown" bucket: unlike
    where an analysis was computed, nothing here has to be guessed.

    The derivation deliberately does not trust `body_chars` from an older
    record: the field did not exist then, and a folder whose body file was
    deleted by hand should read as it now is.
    """
    metadata = metadata or {}
    recorded = parse_outcome(metadata.get("body_outcome"))
    if recorded is not None:
        return recorded, True

    body_file = unit_dir / BODY_FILENAME
    try:
        body_chars = body_file.stat().st_size if body_file.exists() else 0
    except OSError:
        body_chars = 0
    has_html = (
        bool(metadata.get("has_html_body")) or (unit_dir / _HTML_BODY_FILENAME).exists()
    )
    attachments = metadata.get("attachments")
    return (
        classify_body(
            body_chars=body_chars,
            has_html_body=has_html,
            body_from_html=bool(metadata.get("body_from_html")),
            attachment_count=len(attachments) if isinstance(attachments, list) else 0,
        ),
        False,
    )


def has_analysable_text(
    unit_dir: Path,
    translation_languages: Iterable[str] = (),
    archive_root: str | Path | None = None,
) -> bool:
    """Whether any stage would find text here: `load_unit` would not return None.

    Not a copy of `load_unit`'s test but the same one, `analysable_inputs`,
    stopped at the first input (bug 104: a copy kept by name and by file size
    drifted on a `NOTES.MD`, on a body with no UTF-8 in it and on a directory
    named `notes.md`). Lazy, so a folder with a body reads only the body, and
    a folder without one reads its Markdown inputs until the first.

    A folder that cannot be read counts as holding no text; `load_unit` raises
    there, so no stage reads it either.
    """
    metadata = ArchiveStorage.load_unit_metadata(unit_dir, archive_root=archive_root)
    try:
        return (
            next(
                analysable_inputs(
                    unit_dir, translation_languages, metadata, archive_root
                ),
                None,
            )
            is not None
        )
    except OSError:
        return False


def build_report(
    unit_dirs: list[Path],
    *,
    near_miss_threshold: float = AnalysisSettings().near_miss_threshold,
    translation_languages: Iterable[str] = (),
    archive_root: str | Path | None = None,
) -> ReportData:
    """Fold every message folder's stored analysis into aggregate counts.

    ``archive_root`` is only what a warning about an unreadable file is
    relative to.

    Existence and readability are checked directly via ``store.analysis_path``
    / ``store.load_quietly`` rather than ``store.load_all`` so a corrupt or
    future-schema file can be counted separately from "never analyzed" -
    both look like "no analysis" to ``load_all``, but they are different
    findings and want different lines in the report.
    """
    data = ReportData(messages_found=len(unit_dirs))

    for unit_dir in unit_dirs:
        metadata = ArchiveStorage.load_unit_metadata(
            unit_dir, archive_root=archive_root
        )
        scan_unit(
            unit_dir,
            metadata,
            archive_root if archive_root is not None else unit_dir.parent,
            data.leftovers,
        )
        if _read_unit_kind(metadata) is UnitKind.MAIL:
            outcome, recorded = body_outcome_for(unit_dir, metadata)
            data.body_outcomes[outcome.value] += 1
            if recorded:
                data.body_outcomes_recorded += 1
            else:
                data.body_outcomes_derived += 1
        else:
            data.units_without_a_body += 1
        if not has_analysable_text(unit_dir, translation_languages, archive_root):
            data.messages_no_analysable_text += 1

        path = store.analysis_path(unit_dir)
        if not path.exists():
            data.messages_no_analysis += 1
            continue
        analysis = store.load_quietly(unit_dir, archive_root=archive_root)
        if analysis is None:
            data.messages_unreadable += 1
            continue
        data.messages_with_analysis += 1
        _fold_analysis(
            data,
            analysis,
            near_miss_threshold,
            _ocr_derived_sources(unit_dir),
            _transcript_sources(unit_dir, analysis),
            _zip_heard_sources(unit_dir, analysis),
        )
        _fold_review(
            data, unit_dir, analysis, tuple(translation_languages), archive_root
        )

    return data


def _fold_review(
    data: ReportData,
    unit_dir: Path,
    analysis: EmailAnalysis,
    translation_languages: tuple[str, ...],
    archive_root: str | Path | None = None,
) -> None:
    written = corrections.load(unit_dir, archive_root=archive_root)
    if not written:
        return
    data.corrections_withdrawn += sum(1 for item in written if not item.active)
    # An added record's quote is checked against the text again, as index and
    # render check it, so the three agree on whether it still applies.
    sources = None
    readings = None
    if any(item.active and item.action == corrections.ACTION_ADD for item in written):
        # zone=None: the handle only reads this unit's text, and files no date.
        unit = ArchiveStorage(
            unit_dir.parent, zone=None, archive_root=archive_root
        ).load_unit(unit_dir, translation_languages)
        sources = unit.source_documents() if unit is not None else {}
        readings = marker_free_readings(unit)
    result = review.apply(analysis, written, sources=sources, readings=readings)
    for outcome in result.outcomes:
        data.review_states[outcome.state] += 1
    shown = result.analysis
    for record in (*shown.events, *shown.action_items, *shown.participants):
        if record.review:
            data.review_records[record.review] += 1
    if shown.gist_review:
        data.review_records[shown.gist_review] += 1


def _ocr_derived_sources(unit_dir: Path) -> set[str]:
    """Names of this folder's sidecars whose text came from OCR, not a text layer.

    Two sources of evidence, unioned rather than ranked. A recorded
    ``used_ocr`` is the extractor's own answer at the time
    ([feature 2](../../../docs/features/02-sidecar-provenance-tracking.md)) and
    counts even when the sidecar carries no marker - the markers are a
    rendering choice. The marker scan is how this was derived before there were
    manifests, and it counts for every ``.md`` in the folder, including one the
    manifest mentions.

    Including one the manifest mentions is the point: a *presence* test would
    let a row saying ``used_ocr: false`` suppress markers sitting in the file's
    own bytes. Only the writer of such a row was repaired
    ([bug 53](../../../docs/bugs/extraction.md)), so an archive converted
    before that repair still has them, and a report is the wrong place to
    require a re-convert first ([bug 63](../../../docs/bugs/extraction.md)).
    A recorded False therefore does not out-vote the bytes; it only means
    "nothing to add". Failed rows are excluded upstream by
    ``provenance.written_sidecars``, which measured nothing either way.
    """
    ocr: set[str] = set()
    for name, record in written_sidecars(unit_dir).items():
        if record.used_ocr:
            ocr.add(normalise_filename(name))

    try:
        entries = list(unit_dir.iterdir())
    except OSError:
        return ocr
    for path in entries:
        if path.suffix.lower() != ".md":
            continue
        try:
            if sidecar_shows_ocr(path):
                ocr.add(normalise_filename(path.name))
        except OSError:
            continue
    return ocr


def _transcript_sources(unit_dir: Path, analysis: EmailAnalysis) -> set[str]:
    """Normalised names of the cited sidecars that are a machine transcript of audio.

    The rule is attribution's (`source_of`): a row that says ``transcribed``,
    or a source with an audio suffix. A ZIP's row is neither, so a ZIP sidecar
    is not in this set.
    """
    found: set[str] = set()
    for record in (*analysis.events, *analysis.action_items):
        name = record.source.file
        if normalise_filename(name) in found:
            continue
        if source_of(unit_dir, name)[1]:
            found.add(normalise_filename(name))
    return found


def _zip_heard_sources(unit_dir: Path, analysis: EmailAnalysis) -> set[str]:
    """Normalised names of the cited sidecars that mix machine-heard speech with written text.

    A ZIP's sidecar whose row lists ``transcribed_members`` (`heard_inside`).
    """
    found: set[str] = set()
    for record in (*analysis.events, *analysis.action_items):
        name = record.source.file
        if normalise_filename(name) not in found and heard_inside(unit_dir, name):
            found.add(normalise_filename(name))
    return found


def _fold_analysis(
    data: ReportData,
    analysis: EmailAnalysis,
    near_miss_threshold: float,
    ocr_sources: set[str] | None = None,
    transcript_sources: set[str] | None = None,
    zip_heard_sources: set[str] | None = None,
) -> None:
    if not analysis.events:
        data.messages_zero_events += 1

    summary = analysis.verification
    data.records_total += summary.total
    data.records_verified += summary.verified
    if summary.total > 0:
        data.drop_rates.append(summary.drop_rate)

    ocr_sources = ocr_sources or set()
    transcript_sources = transcript_sources or set()
    for record in (*analysis.events, *analysis.action_items):
        cited = normalise_filename(record.source.file)
        if cited in transcript_sources:
            data.records_from_transcript += 1
        elif cited in ocr_sources:
            data.records_from_ocr += 1
        else:
            data.records_from_text_layer += 1
            if cited in (zip_heard_sources or ()):
                data.records_from_zip_with_audio += 1
        data.grade_counts[
            grade_for(
                record.verified,
                record.overlap,
                near_miss_threshold,
                verification_reason=record.verification_reason,
            ).value
        ] += 1

    for event in analysis.events:
        data.kind_counts[event.kind.value] += 1
        if event.kind == EventKind.OTHER:
            data.other_subtypes[event.subtype or "(empty)"] += 1
        data.source_kinds[_source_kind(event.source.file)] += 1
        bucket = _classify_date(event.date)
        if bucket == "iso":
            data.date_iso += 1
            if event.date_check == DATE_CHECK_CONTRADICTED:
                data.date_contradicted += 1
            elif not event.date_check:
                data.date_unchecked += 1
        elif bucket == "unparseable":
            data.date_unparseable += 1
        else:
            data.date_absent += 1

    for item in analysis.action_items:
        data.source_kinds[_source_kind(item.source.file)] += 1

    duplicated = (
        len(analysis.events)
        - len({event_key(e) for e in analysis.events})
        + len(analysis.action_items)
        - len({action_key(a) for a in analysis.action_items})
    )
    if duplicated:
        data.records_duplicated += duplicated
        data.messages_with_duplicates += 1

    for participant in analysis.participants:
        data.participant_provenance[participant.provenance] += 1
        if (
            participant.provenance == ParticipantSource.DOCUMENT.value
            and not participant.verified
        ):
            data.participants_unverified += 1

    data.schema_versions[analysis.schema_version] += 1
    data.models[analysis.model or "(unknown)"] += 1
    data.strategies[analysis.strategy or "(unknown)"] += 1
    if analysis.inference_local is None:
        data.inference_unknown += 1
    elif analysis.inference_local:
        data.inference_local += 1
    else:
        data.inference_remote += 1
    if analysis.inference_host:
        data.inference_hosts[analysis.inference_host] += 1
    if analysis.verification.legacy:
        data.legacy_count += 1


def _locality_bucket(local: bool | None) -> str:
    return "unknown" if local is None else ("local" if local else "remote")


def fold_other_inference(
    data: ReportData, verdicts: Iterable, markdown_files: Iterable[Path]
) -> None:
    """Count where relation verdicts and translations were computed (bug 94).

    ``relate --remote`` and ``translate --remote`` send quotes and whole
    documents to a hosted model and write no ``analysis.json``, so the
    Inference section has to read their own records too. A Markdown file that
    is not a translation by record is passed over.
    """
    for verdict in verdicts:
        data.verdict_inference[_locality_bucket(verdict.inference_local)] += 1
    for path in markdown_files:
        provenance = read_provenance(path)
        if provenance is not None:
            data.translation_inference[
                _locality_bucket(provenance.inference_local)
            ] += 1


def drop_rate_histogram(drop_rates: list[float]) -> Counter:
    hist: Counter = Counter({label: 0 for label, _ in DROP_RATE_BUCKETS})
    for rate in drop_rates:
        for label, predicate in DROP_RATE_BUCKETS:
            if predicate(rate):
                hist[label] += 1
                break
    return hist


def _pct(numerator: int, denominator: int) -> float:
    return (numerator / denominator * 100) if denominator else 0.0


def _bar(count: int, total: int, width: int = 24) -> str:
    if total <= 0 or count <= 0:
        return ""
    filled = max(1, round(width * count / total))
    return "#" * filled


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------


#: How each outcome reads. The benign ones are stated as facts about the mail,
#: because they are: a bare attachment forward has no body and never did.
_OUTCOME_LABELS: tuple[tuple[BodyOutcome, str], ...] = (
    (BodyOutcome.TEXT, "plain text body"),
    (BodyOutcome.FROM_HTML, "converted from HTML"),
    (BodyOutcome.ATTACHMENTS_ONLY, "attachments only, no body"),
    (BodyOutcome.EMPTY, "nothing at all"),
    (BodyOutcome.HTML_UNREADABLE, "HTML BUT NO TEXT"),
)


def _extraction_lines(data: ReportData) -> list[str]:
    """The extraction section. Alarming last and named, benign classes plain.

    Ordering is deliberate: the reader should reach the fault after seeing what
    normal looks like, and the fault should be the last thing on screen in this
    section rather than a row in a table it scrolls past.
    """
    total = sum(data.body_outcomes.values())
    if not total:
        if data.units_without_a_body:
            return [
                f"  {data.units_without_a_body} unit(s) have no message body by "
                f"construction (imported documents).",
                "  Nothing to classify: this section is about what a mail export recovered.",
            ]
        return ["No message folders to classify."]

    lines = []
    for outcome, label in _OUTCOME_LABELS:
        count = data.body_outcomes.get(outcome.value, 0)
        if outcome in ALARMING and not count:
            continue
        # The marker trails the row rather than leading it: an emoji is two
        # terminal cells wide, so a leading one shifts its whole row out of the
        # column every other row sits in.
        mark = "  ⚠️" if outcome in ALARMING and count else ""
        lines.append(f"  {label:<26}{count:>6}  ({_pct(count, total):5.1f}%){mark}")

    if data.body_outcomes.get(BodyOutcome.HTML_UNREADABLE.value, 0):
        lines.append(
            "  An HTML body that yields no text is a conversion failure, not a"
        )
        lines.append("  property of the mail - that count has a floor of zero.")

    lines.append("")
    if data.units_without_a_body:
        lines.append(
            f"  {'no body by construction':<26}{data.units_without_a_body:>6}"
            f"  (imported documents; not classified above)"
        )
    lines.append(
        f"  {'no analysable text at all':<26}{data.messages_no_analysable_text:>6}"
        f"  (skipped silently by every later stage)"
    )
    if data.body_outcomes_derived:
        lines.append(
            f"  ({data.body_outcomes_derived} of {total} derived from the files on "
            f"disk; exported before this was recorded)"
        )
    return lines


def render_text(data: ReportData) -> str:
    """Plain-text report, readable in an 80-column terminal. No colour."""
    lines: list[str] = ["EmailToDisk analysis report", "=" * 60]

    if data.messages_found == 0:
        lines.append("")
        lines.append("No message folders found under this mailbox directory.")
        return "\n".join(lines)

    lines += ["", "Coverage", "-" * 60]
    lines.append(f"Unit folders found:         {data.messages_found:>6}")
    lines.append(f"  with stored analysis:     {data.messages_with_analysis:>6}")
    lines.append(f"  no analysis.json yet:     {data.messages_no_analysis:>6}")
    lines.append(f"  unreadable / corrupt:     {data.messages_unreadable:>6}")
    lines.append(
        f"Messages with zero events:  {data.messages_zero_events:>6}  (read these manually)"
    )

    lines += ["", "Extraction (what acquisition recovered)", "-" * 60]
    lines += _extraction_lines(data)

    lines += ["", "Verification", "-" * 60]
    if data.records_total == 0:
        lines.append("No records to verify yet.")
    else:
        dropped = data.records_total - data.records_verified
        lines.append(
            f"Total records: {data.records_total} "
            f"({data.records_verified} verified, {dropped} dropped, "
            f"{_pct(dropped, data.records_total):.1f}% aggregate drop rate)"
        )
        if not data.drop_rates:
            lines.append(
                "No message had any records to compute a per-message rate from."
            )
        else:
            mean_rate = statistics.mean(data.drop_rates) * 100
            median_rate = statistics.median(data.drop_rates) * 100
            lines.append(f"Messages with records to verify: {len(data.drop_rates)}")
            lines.append(f"  mean per-message drop rate:   {mean_rate:5.1f}%")
            lines.append(f"  median per-message drop rate: {median_rate:5.1f}%")
            lines.append("Drop-rate distribution:")
        if data.drop_rates:
            hist = drop_rate_histogram(data.drop_rates)
            total_msgs = len(data.drop_rates)
            for label, _pred in DROP_RATE_BUCKETS:
                count = hist[label]
                bar = _bar(count, total_msgs)
                lines.append(
                    f"  {label:<8}{count:>6}  ({_pct(count, total_msgs):5.1f}%)  {bar}"
                )

    total_graded = sum(data.grade_counts.values())
    if total_graded:
        lines.append("Grades (a failing record is not one thing):")
        for grade in VerificationGrade:
            n = data.grade_counts.get(grade.value, 0)
            lines.append(
                f"  {grade.value:<14}{n:>6}  ({100 * n / total_graded:>5.1f}%)"
            )
        lines.append(
            "  (an unmeasured overlap grades unsupported until 'reverify' runs)"
        )

    lines += ["", "Event kinds", "-" * 60]
    total_events = sum(data.kind_counts.values())
    if total_events == 0:
        lines.append("No events extracted yet.")
    else:
        for kind in EventKind:
            count = data.kind_counts.get(kind.value, 0)
            lines.append(
                f"  {kind.value:<12}{count:>6}  ({_pct(count, total_events):5.1f}%)"
            )
        other = data.kind_counts.get(EventKind.OTHER.value, 0)
        lines.append(f"'other' share: {_pct(other, total_events):.1f}%")
        if data.other_subtypes:
            lines.append("")
            lines.append(f"Other subtypes ({len(data.other_subtypes)} distinct):")
            for subtype, count in data.other_subtypes.most_common(_SUBTYPES_SHOWN):
                lines.append(f"  {subtype:<24}{count:>6}")

    lines += ["", "Dates (events)", "-" * 60]
    total_dates = data.date_iso + data.date_unparseable + data.date_absent
    if total_dates == 0:
        lines.append("No events to classify.")
    else:
        lines.append(
            f"  ISO-parseable  {data.date_iso:>6}  ({_pct(data.date_iso, total_dates):5.1f}%)"
        )
        if data.date_contradicted:
            lines.append(
                f"  -- contradicted by its own quote {data.date_contradicted:>6}"
                "  (filed as undated)"
            )
        if data.date_unchecked:
            lines.append(
                f"  -- never checked against its quote {data.date_unchecked:>4}"
                "  (run `corpus reverify`, no model call)"
            )
        lines.append(
            f"  unparseable    {data.date_unparseable:>6}  "
            f"({_pct(data.date_unparseable, total_dates):5.1f}%)"
        )
        lines.append(
            f"  absent         {data.date_absent:>6}  ({_pct(data.date_absent, total_dates):5.1f}%)"
        )

    lines += ["", "Sources", "-" * 60]
    if not data.source_kinds:
        lines.append("No records to attribute yet.")
    else:
        for kind, count in data.source_kinds.most_common():
            lines.append(f"  {kind:<24}{count:>6}")
        attributed = (
            data.records_from_ocr
            + data.records_from_transcript
            + data.records_from_text_layer
        )
        if attributed:
            lines.append(
                f"  {'-- from OCR text':<24}{data.records_from_ocr:>6}  "
                f"({100 * data.records_from_ocr / attributed:.1f}% - a noisier source "
                f"than a real text layer)"
            )
            lines.append(
                f"  {'-- from a transcript':<24}{data.records_from_transcript:>6}  "
                f"({100 * data.records_from_transcript / attributed:.1f}% - machine-heard "
                f"speech, not the audio itself)"
            )
            if data.records_from_zip_with_audio:
                n = data.records_from_zip_with_audio
                lines.append(
                    f"     (text layer includes {n} {'record' if n == 1 else 'records'} from "
                    "ZIP sidecars with audio inside: ZIP members are not split out)"
                )

    lines += ["", "Provenance", "-" * 60]
    versions = ", ".join(str(v) for v in sorted(data.schema_versions))
    lines.append(f"Schema version(s) present: {versions or '(none)'}")
    lines.append(f"Migrated / legacy analyses: {data.legacy_count}")
    lines.append("Models:")
    for model, count in data.models.most_common():
        lines.append(f"  {model:<24}{count:>6}")
    lines.append("Strategies:")
    for strategy, count in data.strategies.most_common():
        lines.append(f"  {strategy:<24}{count:>6}")

    # The local-only guarantee, asked of the archive rather than assumed of the
    # gate. Enforcement and evidence are different claims, and only the second
    # can answer "which of my correspondence left this machine".
    if data.records_duplicated:
        lines.append(
            f"Repeated records: {data.records_duplicated} in "
            f"{data.messages_with_duplicates} message(s)  ⚠️"
        )
        lines.append(
            "  The model returned the same record more than once and it was stored."
        )
        lines.append(
            "  Every copy verifies, so no drop rate shows it. Re-run those with"
        )
        lines.append("  'summarize --force' to clear them (bug 51).")

    total_participants = sum(data.participant_provenance.values())
    if total_participants:
        lines.append("Participants:")
        for source in ParticipantSource:
            count = data.participant_provenance.get(source.value, 0)
            note = {
                ParticipantSource.HEADERS: "  (ground truth, never asked of the model)",
                ParticipantSource.DOCUMENT: "  (named in the text, quote verified)",
                ParticipantSource.UNRECORDED: "  (written before schema 7)",
            }[source]
            lines.append(f"  {source.value:<24}{count:>6}{note}")
        if data.participants_unverified:
            lines.append(
                f"  {'of those, unquotable':<24}{data.participants_unverified:>6}"
                f"  ⚠️  named without text to support it"
            )

    lines.append("Inference:")
    lines.append(f"  {'on this machine':<24}{data.inference_local:>6}")
    lines.append(
        f"  {'unrecorded':<24}{data.inference_unknown:>6}  (written before schema 6)"
    )
    if data.inference_remote:
        lines.append(
            f"  {'OFF THIS MACHINE':<24}{data.inference_remote:>6}  "
            f"⚠️  these facts were computed elsewhere"
        )
    for host, count in data.inference_hosts.most_common(_SUBTYPES_SHOWN):
        lines.append(f"    via {host:<34}{count:>4}")
    for label, counts in (
        ("relation verdicts", data.verdict_inference),
        ("translations", data.translation_inference),
    ):
        if not sum(counts.values()):
            continue
        line = (
            f"  {label:<24}{counts['local']:>6} on this machine, "
            f"{counts['unknown']} unrecorded"
        )
        if counts["remote"]:
            line += f", {counts['remote']} OFF THIS MACHINE ⚠️"
        lines.append(line)

    corrections_total = sum(data.review_states.values())
    if corrections_total or data.corrections_withdrawn:
        lines += [
            "",
            "Review (human corrections, counted apart from the figures above)",
            "-" * 60,
        ]
        lines.append(f"  {'corrections':<24}{corrections_total:>6}")
        for state in review.STATES:
            count = data.review_states.get(state, 0)
            if count:
                lines.append(f"    {state:<22}{count:>6}")
        if data.corrections_withdrawn:
            lines.append(f"  {'withdrawn':<24}{data.corrections_withdrawn:>6}")
        for mark in (review.REVIEW_AMENDED, review.REVIEW_HIDDEN, review.REVIEW_ADDED):
            lines.append(
                f"  {'records ' + mark:<24}{data.review_records.get(mark, 0):>6}"
            )

    lines += _leftover_lines(data.leftovers)
    return "\n".join(lines)


def _leftover_lines(found: Leftovers) -> list[str]:
    """The section on what older imports left. Empty when there is nothing to say."""
    if not found.found:
        return []
    lines = [
        "",
        "Left by imports before wave 102 (nothing is changed or deleted)",
        "-" * 60,
    ]
    if found.reexport_copies:
        lines.append(
            f"{len(found.reexport_copies)} attachment(s) are copies of an earlier file in the "
            "same unit, left by --full re-exports."
        )
        lines.append(
            "  convert and summarize still read them; deleting them is your call."
        )
        lines += [
            f"  {copy}  (same bytes as {first})"
            for copy, first in found.reexport_copies
        ]
    if found.chat_outside:
        lines.append(
            f"{len(found.chat_outside)} chat file(s) were copied from outside their export:"
        )
        lines += [f"  {name}" for _unit, name in found.chat_outside]
    if found.chat_cannot_tell:
        lines.append(
            f"{len(found.chat_cannot_tell)} chat unit(s) hold a file the stored body does not "
            "name: cannot tell whether it came from outside the export."
        )
        lines += _first_few(found.chat_cannot_tell)
    if found.would_fork:
        lines.append(
            f"{len(found.would_fork)} document unit(s) would get a different identity on "
            "re-import, so re-importing the source would add a second unit:"
        )
        lines += [f"  {unit}  ({why})" for unit, why in found.would_fork]
    if found.fork_cannot_tell:
        lines.append(
            f"{len(found.fork_cannot_tell)} document unit(s): cannot tell without the source "
            "folder whether a hidden directory or a shared name changed their identity."
        )
        lines += _first_few(found.fork_cannot_tell)
    return lines


#: A "cannot tell" list names this many units in the text; ``--json`` carries them all.
CANNOT_TELL_SHOWN = 10


def _first_few(units: list[str]) -> list[str]:
    """An archive whose sources moved can hold thousands of these; the text names a few."""
    lines = [f"  {unit}" for unit in units[:CANNOT_TELL_SHOWN]]
    if len(units) > CANNOT_TELL_SHOWN:
        lines.append(
            f"  … and {len(units) - CANNOT_TELL_SHOWN} more (all of them in report --json)"
        )
    return lines


def render_json(data: ReportData) -> dict[str, Any]:
    """Same figures as ``render_text``, as plain data - diffable across runs."""
    total_events = sum(data.kind_counts.values())
    total_dates = data.date_iso + data.date_unparseable + data.date_absent
    dropped = data.records_total - data.records_verified
    hist = drop_rate_histogram(data.drop_rates)

    return {
        "coverage": {
            "messages_found": data.messages_found,
            "messages_with_analysis": data.messages_with_analysis,
            "messages_no_analysis": data.messages_no_analysis,
            "messages_unreadable": data.messages_unreadable,
            "messages_zero_events": data.messages_zero_events,
        },
        "verification": {
            "records_total": data.records_total,
            "records_verified": data.records_verified,
            "records_dropped": dropped,
            "aggregate_drop_rate": (dropped / data.records_total)
            if data.records_total
            else 0.0,
            "messages_with_records": len(data.drop_rates),
            "mean_drop_rate": statistics.mean(data.drop_rates)
            if data.drop_rates
            else 0.0,
            "median_drop_rate": statistics.median(data.drop_rates)
            if data.drop_rates
            else 0.0,
            "drop_rate_histogram": {
                label: hist[label] for label, _pred in DROP_RATE_BUCKETS
            },
            "grades": {
                grade.value: data.grade_counts.get(grade.value, 0)
                for grade in VerificationGrade
            },
            "records_from_ocr": data.records_from_ocr,
            "records_from_transcript": data.records_from_transcript,
            "records_from_text_layer": data.records_from_text_layer,
            "records_from_zip_with_audio": data.records_from_zip_with_audio,
        },
        "event_kinds": {
            "counts": {
                kind.value: data.kind_counts.get(kind.value, 0) for kind in EventKind
            },
            "total": total_events,
            "other_share": _pct(
                data.kind_counts.get(EventKind.OTHER.value, 0), total_events
            )
            / 100,
        },
        "other_subtypes": {
            "distinct": len(data.other_subtypes),
            "top": dict(data.other_subtypes.most_common(_SUBTYPES_SHOWN)),
        },
        "dates": {
            "iso": data.date_iso,
            "unparseable": data.date_unparseable,
            "absent": data.date_absent,
            "total": total_dates,
            "contradicted": data.date_contradicted,
            "unchecked": data.date_unchecked,
        },
        "sources": dict(data.source_kinds),
        "extraction": {
            "body_outcomes": {
                outcome.value: data.body_outcomes.get(outcome.value, 0)
                for outcome in BodyOutcome
            },
            "recorded": data.body_outcomes_recorded,
            "derived": data.body_outcomes_derived,
            "no_analysable_text": data.messages_no_analysable_text,
            "units_without_a_body": data.units_without_a_body,
        },
        "provenance": {
            "schema_versions": [int(v) for v in sorted(data.schema_versions)],
            "legacy_count": data.legacy_count,
            "models": dict(data.models),
            "strategies": dict(data.strategies),
            "duplicates": {
                "records": data.records_duplicated,
                "messages": data.messages_with_duplicates,
            },
            "participants": {
                **{
                    s.value: data.participant_provenance.get(s.value, 0)
                    for s in ParticipantSource
                },
                "unverified_document": data.participants_unverified,
            },
            "inference": {
                "local": data.inference_local,
                "remote": data.inference_remote,
                "unknown": data.inference_unknown,
                "hosts": dict(data.inference_hosts),
                "verdicts": {
                    b: data.verdict_inference[b] for b in ("local", "remote", "unknown")
                },
                "translations": {
                    b: data.translation_inference[b]
                    for b in ("local", "remote", "unknown")
                },
            },
        },
        "review": {
            "corrections": {
                state: data.review_states.get(state, 0) for state in review.STATES
            },
            "withdrawn": data.corrections_withdrawn,
            "records": {
                mark: data.review_records.get(mark, 0)
                for mark in (
                    review.REVIEW_AMENDED,
                    review.REVIEW_HIDDEN,
                    review.REVIEW_ADDED,
                )
            },
        },
        "leftovers": data.leftovers.as_json(),
    }


def run_report(
    settings: PipelineSettings, args: argparse.Namespace | None = None
) -> None:
    """``corpus report``. Reads stored analyses, no LLM calls, writes nothing.

    ``--dir`` already scopes this to any subdirectory of the mailbox - e.g. one
    month folder - since ``ArchiveStorage`` walks whatever directory it is
    given; no separate scoping flag is needed.
    """
    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    unit_dirs = storage.list_unit_dirs()
    data = build_report(
        unit_dirs,
        near_miss_threshold=settings.analysis.near_miss_threshold,
        # So a translation sidecar is not mistaken for an analysable input when
        # its source sidecar has since been deleted - the same allowance
        # `load_unit` makes, with the same setting behind it.
        translation_languages=(settings.translation.target_language,),
        archive_root=storage.archive_root,
    )
    # Imported here, not at the top: `index` sits above `analysis`, and only
    # this command needs the verdicts file.
    from email_to_disk.index.adjudicate import read_verdicts

    fold_other_inference(
        data,
        read_verdicts(storage.archive_root).values(),
        storage.find_markdown_files(),
    )

    as_json = bool(getattr(args, "json", False)) if args is not None else False
    if as_json:
        print(json.dumps(render_json(data), indent=2))
    else:
        print(render_text(data))
