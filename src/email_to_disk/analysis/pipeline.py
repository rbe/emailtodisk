"""Batch driver for the analysis stage.

Two entry points:

``process_mailbox_timeline``
    Analyse every message that has no stored analysis yet, verify the records,
    write one ``analysis.json`` and one ``unit_summary.md`` per message, and
    write ``MASTER_TIMELINE.md`` **once, after the loop**. The predecessor
    rewrote the whole timeline file inside the loop - an O(n^2) full-file
    rewrite per email - so progress is now reported with a counter line
    instead. A crash mid-run leaves every completed ``analysis.json`` on disk,
    so a re-run resumes cheaply rather than paying for the inference again.

``render_mailbox``
    Rebuild every rendered artifact from the stored ``analysis.json`` files
    with **no LLM calls at all**. That is the concrete payoff of extracting
    typed records instead of prose.

Both are reached through ``corpus summarize`` and ``corpus render``
(``cli.COMMANDS``); this module has no entry point of its own.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo
from pathlib import Path

from email_to_disk.analysis import review, store
from email_to_disk.analysis.analyzers.structured import (
    StructuredAnalyzer,
    action_key,
    event_key,
    system_prompt_for,
)
from email_to_disk.analysis.attribution import (
    Attribution,
    _quiet_metadata,
    attribute,
    conversation_members,
    heard_inside,
    source_of,
    unit_spans,
)
from email_to_disk.analysis.knowledge import (
    STRATEGY_KNOWLEDGE,
    is_knowledge_unit,
    knowledge_analysis,
)
from email_to_disk.analysis.progress import SHOW_OUTPUT_NOTICE
from email_to_disk.analysis.quoted_readings import (
    QuotedOriginals,
    archived_quotes_as_context,
    marker_free_readings,
)
from email_to_disk.analysis.prompts import prompt_id
from email_to_disk.analysis.render import (
    DERIVED_CONTAINS_TRANSCRIPT,
    DERIVED_TRANSCRIPT,
    DerivedFiles,
    WhoSaid,
    render_email_summary,
)
from email_to_disk.analysis.shards import write_timeline
from email_to_disk.analysis.schema import (
    MAX_ACTION_ITEMS,
    MAX_EVENTS,
    EmailAnalysis,
    EventKind,
    SourceRef,
    VerificationGrade,
    grade_for,
)
from email_to_disk.analysis.schema import worst_case_response_tokens
from email_to_disk.analysis.verify import summary_line, verify_analysis
from email_to_disk.archive import control
from email_to_disk.archive.display import fault_reason, shown_path
from email_to_disk.llm import ModelChanged, create_provider, settings_of
from email_to_disk.llm.capabilities import ignored_settings
from email_to_disk.run_watch import STEP_SUMMARIZE, UNWATCHED, RunWatch, must_stop
from email_to_disk.settings import PipelineSettings
from email_to_disk.archive.annotations import (
    AnnotationError,
    load as load_annotations,
    resolve_unit_dirs,
)
from email_to_disk.archive.corrections import corrections_path
from email_to_disk.archive.storage import (
    BODY_FILENAME,
    AnalysisUnit,
    ArchiveStorage,
)


def _translation_languages(settings: PipelineSettings) -> tuple[str, ...]:
    return tuple(
        lang
        for lang in (
            settings.translation.target_language,
            settings.translation.source_language,
        )
        if lang
    )


def _include_unverified(settings: PipelineSettings) -> bool:
    """drop_unverified is now a *rendering* choice: everything is stored either way."""
    return not settings.analysis.drop_unverified


def _write_rendered(
    unit_dir: Path,
    analysis: EmailAnalysis,
    *,
    include_unverified: bool,
    near_miss_threshold: float,
    zone: tzinfo | str,
    said: Mapping[SourceRef, Attribution] | None = None,
    derived: Mapping[str, str] | None = None,
    archive_root: str | Path | None = None,
) -> None:
    """Write one ``unit_summary.md`` at the cut the settings ask for.

    ``near_miss_threshold`` is required rather than defaulted: it is documented
    as a presentation cut that a re-render retunes, and every renderer accepted
    it while no caller here supplied it, so the constant always won and
    rendering the same archive at 0.9 and at 0.1 gave identical bytes (audit
    A1). A default here would let that come back silently. ``zone``, the
    archive's declared zone that ``Sent`` is shown in, is required for the
    same reason.

    ``said`` is who said each record (`_said_in`); None writes the summary
    without who said each record, as for a unit whose files cannot be read.
    ``derived`` is `_derived_in`: which cited files are a machine transcript.
    ``archive_root`` is what a warning about an unreadable annotations file is
    relative to.
    """
    ArchiveStorage.write_email_summary(
        unit_dir,
        render_email_summary(
            analysis,
            include_unverified=include_unverified,
            near_miss_threshold=near_miss_threshold,
            annotations=load_annotations(unit_dir, archive_root=archive_root),
            zone=zone,
            said=said,
            derived=derived,
        ),
    )


def _derived_in(unit_dir: Path, analysis: EmailAnalysis) -> dict[str, str]:
    """Which files the unit's records cite are a machine transcript of audio.

    A ZIP's sidecar that mixes machine-heard members with written text is the
    second value, ``contains_transcript`` (`attribution.heard_inside`).

    The rule is attribution's (`source_of`), read from the folder here so that
    ``render`` stays pure. Never raises: a unit that cannot be read is rendered
    unmarked.
    """
    found: dict[str, str] = {}
    cited = {r.source.file for r in (*analysis.events, *analysis.action_items)}
    for name in sorted(cited):
        try:
            if source_of(unit_dir, name)[1]:
                found[name] = DERIVED_TRANSCRIPT
            elif heard_inside(unit_dir, name):
                found[name] = DERIVED_CONTAINS_TRANSCRIPT
        except Exception:
            continue
    return found


def _said_in(
    unit: AnalysisUnit | None,
    analysis: EmailAnalysis,
    *,
    members: Mapping[str, Sequence[str]] | None,
    zone: tzinfo | str,
) -> dict[SourceRef, Attribution] | None:
    """Who said each of the unit's records, by the functions ``index`` uses (feature 40).

    ``unit`` is the unit as verification read it (``load_unit``), so a span's
    offsets are into the text each quote was checked against. ``members`` is
    `conversation_members`, computed once per run. None when the unit has no
    records, could not be read (``unit`` is None), or could not be cut: its
    summary is then rendered without the lines, never not rendered.
    """
    records = (*analysis.events, *analysis.action_items)
    if unit is None or not records:
        return None
    try:
        spans = unit_spans(
            unit_dir=unit.unit_dir,
            sources=unit.source_documents(),
            # Quietly: `load_unit` has already reported a broken file.
            metadata=_quiet_metadata(unit.unit_dir),
            analysis=analysis,
            zone=zone,
            members=members,
        )
        # A correction's said_by / said_to replaces what the text gave (feature 41).
        return {
            record.source: review.with_said(
                attribute(record.source.quote, spans.get(record.source.file)), record
            )
            for record in records
        }
    except Exception:  # one odd unit must never stop a render; it renders as before
        return None


def _unit_quietly(
    storage: ArchiveStorage, unit_dir: Path, languages: tuple[str, ...]
) -> AnalysisUnit | None:
    """The unit's text as verification read it, or None when it cannot be read."""
    try:
        return storage.load_unit(unit_dir, translation_languages=languages)
    except Exception:  # an unreadable folder renders without the lines, as before
        return None


def _is_stale(analysis: EmailAnalysis, redo_before: str | None) -> bool:
    """True when this analysis predates the cutoff and should be redone.

    Keyed on `generated_at` - when the *model* produced the record - not the
    file's mtime, which any read can refresh: loading a file from an older
    schema migrates and rewrites it in place, so mtime says "touched", not
    "analysed". An analysis carrying no timestamp counts as old, because a
    record that cannot say when it was made cannot vouch for itself.
    """
    if not redo_before:
        return False
    return (analysis.generated_at or "") < redo_before


def _sources_changed_since_analysis(
    unit: AnalysisUnit, analysis: EmailAnalysis
) -> bool:
    """True when a source file is newer than the analysis built from it.

    The complement of ``_is_stale``. That one asks "was this made before a wall
    clock instant" and is right for resuming an interrupted run; this one asks
    "have the inputs moved since", which is the question after an extractor
    improvement rewrites some sidecars and not others.

    mtime is a sound signal *here*, unlike in ``_is_stale``, because the thing
    being timestamped is an input the analysis stage only ever reads - nothing
    in this pipeline rewrites a sidecar as a side effect of reading it, and
    ``convert`` deliberately leaves a byte-identical result untouched so its
    mtime keeps meaning "the text changed" rather than "the file was visited".

    The sources are the files ``load_unit`` read: the body and ``unit.documents``.
    This check used to glob every ``*.md`` in the folder and exclude only the
    analysis stage's own names, so a translation counted as a source. The
    translate stage always writes after the analysis it translates, so every
    translated unit looked changed and was re-analysed for nothing. Asking the
    loader keeps one rule for "what the model reads".

    An analysis with no ``generated_at`` counts as changed: a record that cannot
    say when it was made cannot claim to be newer than anything.
    """
    stamp = analysis.generated_at or ""
    if not stamp:
        return True
    try:
        made_at = datetime.fromisoformat(stamp)
    except ValueError:
        return True
    if made_at.tzinfo is not None:
        made_at = made_at.astimezone().replace(tzinfo=None)

    # ``timestamps.now()`` records whole seconds on purpose, so an analysis made at
    # 10.9s is stored as 10.0s and a sidecar written at 10.1s - genuinely
    # *earlier* - reads as newer. Without this the predicate fires on every
    # message whose extraction and analysis fell in the same second, which is
    # not an edge case: it made the flag equivalent to --force in testing.
    #
    # So a source must be newer than the *end* of the recorded second. The cost
    # is that a change made within one second of the analysis is missed; in the
    # workflow this exists for - `convert` improves extraction, `summarize`
    # re-runs afterwards - the two are minutes or hours apart, and treating
    # simultaneous as unchanged is the direction that matches what actually
    # happened: the sidecar was written just *before* the analysis read it.
    deadline = made_at + timedelta(seconds=1)

    for name in (BODY_FILENAME, *unit.documents):
        source = unit.unit_dir / name
        if not source.exists():
            continue
        try:
            modified = datetime.fromtimestamp(source.stat().st_mtime)
        except OSError:
            continue
        if modified >= deadline:
            return True
    return False


def _prompt_changed_since_analysis(
    settings: PipelineSettings, analysis: EmailAnalysis
) -> bool:
    """True when this analysis was not produced by the prompt now in force.

    An empty stored hash means the file predates schema 5, so the prompt behind
    it is unknown - treated as stale, because the alternative is skipping the
    messages most likely to need redoing.
    """
    if analysis.strategy == STRATEGY_KNOWLEDGE:
        # Filed with no model call, so no prompt produced it.
        return False
    return analysis.prompt_hash != prompt_id(
        system_prompt_for(settings),
        settings.analysis.prompt_dir or None,
        settings=settings,
    )


_INTERRUPTED = False


def _install_interrupt_handler() -> None:
    """First Ctrl-C stops after the current message; a second one is immediate.

    Without this, interrupting a run aborted mid-message and skipped the
    timeline write, so MASTER_TIMELINE.md described the run before the one that
    was just interrupted. The work itself was never at risk - each analysis.json
    is written as it is produced - but the summary artifact silently was.
    """
    import signal

    def handle(signum, frame):
        global _INTERRUPTED
        if _INTERRUPTED:
            raise KeyboardInterrupt
        _INTERRUPTED = True
        print(
            "\n⏹  Stopping after the current message. Press Ctrl-C again to stop now "
            "(the timeline will not be rewritten).",
            flush=True,
        )

    try:
        signal.signal(signal.SIGINT, handle)
    except ValueError:
        # Not on the main thread - a caller embedding this; leave their handler.
        pass


def _interrupted() -> bool:
    return _INTERRUPTED


def _warn_if_schema_exceeds_token_budget(settings: PipelineSettings) -> None:
    """Say up front when a full response cannot fit in ``llm.num_predict``.

    These two numbers are configured independently and nothing related them, so
    a message rich enough to approach the schema's caps truncated by design -
    after paying for the whole generation, hours into a run. Worse, the
    truncation error advises *lowering* num_predict, which is right for a
    repeating model and exactly wrong here.
    """
    needed = worst_case_response_tokens()
    budget = settings.llm.num_predict
    if not budget or budget >= needed:
        return
    print(
        f"⚠️  llm.num_predict is {budget}, but a response filling the schema's own "
        f"limits ({MAX_EVENTS} events, {MAX_ACTION_ITEMS} action items) needs about "
        f"{needed} tokens.\n"
        f"    A message rich enough to approach those limits will truncate and fail. "
        f"Raise --num-predict to {((needed // 1024) + 1) * 1024} or more (and --timeout "
        f"with it), or lower MAX_EVENTS so the schema fits the budget.\n"
    )


def _model_changed_since_analysis(
    settings: PipelineSettings, analysis: EmailAnalysis
) -> bool:
    """True when this analysis was not produced by the model now in use.

    Unlike the prompt, the model needs no hash: ``analysis.model`` has recorded
    the name since schema 1. A stored name that is empty is unknown, and
    unknown counts as stale for the same reason it does for the prompt -
    skipping a message because we cannot tell is the one wrong answer.

    Compares the name only. A model re-quantised or re-pulled under the same
    tag will not be noticed, which is a real limit and the reason this is a
    flag rather than an automatic check: switching qwen3.5:9b for
    Qwen3.5-9B-MLX-4bit is visible here, re-pulling either of them is not.
    """
    if analysis.strategy == STRATEGY_KNOWLEDGE:
        # Filed with no model call, so no model produced it.
        return False
    return (analysis.model or "") != settings.llm.model


def _holds_kind(analysis: EmailAnalysis | None, kinds: tuple[str, ...]) -> bool:
    """Whether a stored analysis already holds a record of one of these kinds.

    Reads what is stored rather than what a re-run might produce, which is the
    whole point and also the limitation worth stating: a selection made from
    prior kinds can show ``statement -> something else`` and can never show
    ``something else -> statement``. That direction is exactly the collateral
    damage the fixture corpus catches, so the two instruments are complements
    and neither alone should bless a prompt change.
    """
    if analysis is None:
        return False
    wanted = {k.strip().lower() for k in kinds if k.strip()}
    return any(event.kind.value in wanted for event in analysis.events)


def _has_duplicate_records(analysis: EmailAnalysis) -> bool:
    """Whether the stored analysis holds the same record more than once.

    Bug 51: every copy verifies, so drop rate cannot see it. Re-running the
    unit under current code applies ``merge_results`` and frees the slots the
    repetition spent.
    """
    events = analysis.events
    actions = analysis.action_items
    return len(events) != len({event_key(event) for event in events}) or len(
        actions
    ) != len({action_key(item) for item in actions})


def _is_repair_target(analysis: EmailAnalysis | None) -> bool:
    """Units ``summarize --only-repair`` may touch.

    Missing analyses, repeated records, and a 100% verification drop. Zero
    events with nothing to verify are not a miss the model can fill; they stay
    out so this flag cannot become ``--force`` over quiet chats.
    """
    if analysis is None:
        return True
    if _has_duplicate_records(analysis):
        return True
    summary = analysis.verification
    return bool(summary.total) and summary.drop_rate >= 1.0


def select_unit_dirs(
    storage: ArchiveStorage, only_units: Sequence[str]
) -> list[Path] | None:
    """The folders ``--unit`` names, in the order given, or every unit without it.

    None means a name did not resolve: the refusal has been printed and the
    caller must stop, before a provider exists and without walking the rest of
    the archive. ``summarize --unit`` and ``summarize --explain N --unit`` both
    come through here, so the two cannot disagree about what a name means or
    which names are refused.
    """
    if not only_units:
        return storage.list_unit_dirs()
    try:
        return resolve_unit_dirs(storage, only_units)
    except AnnotationError as e:
        print(str(e))
        return None


#: When the archive does not store this many analyses one after the other, the
#: disk is full or read-only, and the run ends before it pays for more answers.
MAX_UNSAVED_IN_A_ROW = 3


@dataclass(frozen=True)
class SummarizeOutcome:
    """What a caller must tell a person who does not read the terminal."""

    #: Why the run ended before its last unit, or "". A stop that was asked for
    #: is no such reason.
    ended_because: str = ""
    #: Units with no new analysis.
    failed: int = 0
    #: Units with a new analysis whose ``unit_summary.md`` could not be written.
    unrendered: int = 0
    #: Units left alone because their ``analysis.json`` could not be read.
    unreadable: int = 0


class AnalysisNotStored(Exception):
    """The analysis of a unit was made, and ``analysis.json`` could not be written."""


class SummaryNotWritten(Exception):
    """``analysis.json`` is stored, and what is made from it could not be written."""


def _report_failed_unit(unit_dir: Path, root: Path, reason: str) -> None:
    print(f"❌ Error processing {shown_path(unit_dir, root)}: {reason}")


def _reviewed_or_stored(
    unit_dir: Path, analysis: EmailAnalysis, root: Path
) -> EmailAnalysis:
    """The analysis with the unit's corrections, or without them when they cannot be read.

    The timeline drops what it is not given, so a unit whose corrections are
    broken must still reach it.
    """
    try:
        return review.reviewed(unit_dir, analysis, archive_root=root)
    except Exception as e:  # one unit must not end the run
        _report_failed_unit(
            unit_dir, root, f"shown without its corrections: {fault_reason(e)}"
        )
        return analysis


@contextmanager
def _after_storing() -> Iterator[None]:
    """An error in this block leaves a stored analysis behind, and says so."""
    try:
        yield
    except Exception as e:
        raise SummaryNotWritten(fault_reason(e)) from e


def _store_analysis(unit_dir: Path, analysis: EmailAnalysis) -> None:
    try:
        store.save(unit_dir, analysis)
    except OSError as e:
        raise AnalysisNotStored(fault_reason(e)) from e


class _ModelOfRun:
    """The one model of a run. A knowledge-only archive never asks for it."""

    def __init__(self, settings: PipelineSettings):
        self._settings = settings
        self._llm = None
        self._checked = False

    def settings(self) -> PipelineSettings:
        """The settings with the model that would answer. Asks that model nothing."""
        if self._llm is None:
            self._llm = create_provider(self._settings.llm)
            self._settings = settings_of(self._llm, self._settings)
        return self._settings

    def open(self):
        """The model, after it answered one small question."""
        settings = self.settings()
        if not self._checked:
            for note in ignored_settings(settings.llm):
                print(f"⚠️  {note}\n")
            self._llm.check_health()
            self._checked = True
        return self._llm


def _report_no_model(error: RuntimeError) -> str:
    print(
        f"❌ Preflight check failed, aborting before processing any correspondence: {error}"
    )
    return str(error)


def process_mailbox_timeline(
    settings: PipelineSettings,
    redo_before: str | None = None,
    redo_changed_sources: bool = False,
    redo_changed_prompt: bool = False,
    redo_changed_model: bool = False,
    only_kinds: tuple[str, ...] = (),
    only_repair: bool = False,
    only_units: tuple[str, ...] = (),
    watch: RunWatch = UNWATCHED,
) -> SummarizeOutcome:
    """Analyze every exported email, then write the master timeline once.

    ``only_units`` is a restriction like ``--only-kind``, not a fifth
    staleness axis: it names which folders may be re-analysed. A missing
    folder is a refusal; the rest of the archive is not walked. Units this
    run does not touch still reach the timeline from disk.

    An error of one unit counts it as failed, and the run goes on with the next.
    """
    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    root = storage.archive_root
    unit_dirs = select_unit_dirs(storage, only_units)
    if unit_dirs is None:
        return SummarizeOutcome()
    languages = _translation_languages(settings)

    analyzer = StructuredAnalyzer()

    print(f"Found {len(unit_dirs)} unit folders.\n")
    if settings.show_output:
        print(f"{SHOW_OUTPUT_NOTICE}\n")

    _install_interrupt_handler()
    _warn_if_schema_exceeds_token_budget(settings)

    model = _ModelOfRun(settings)
    # Everyone in each chat conversation, for the summaries' `said:` lines:
    # read once per run, the first time a unit is analysed.
    members: dict[str, tuple[str, ...]] | None = None
    # The reply graph and the originals' own text, for the quoted history the
    # model is told not to extract from (bug 106): read once, like `members`.
    originals: QuotedOriginals | None = None
    analyses: list[EmailAnalysis] = []
    derived_by = DerivedFiles()

    def keep(unit_dir: Path, analysis: EmailAnalysis) -> None:
        analyses.append(analysis)
        derived_by.add(analysis, _derived_in(unit_dir, analysis))

    # Which units this run has already spoken for. Everything else is topped up
    # from disk after the loop - see the comment on that loop for why.
    included: set[Path] = set()
    analyzed = reused = failed = skipped = resummarised = reprompted = 0
    remodelled = restricted = repair_waiting = 0
    unrendered = unsaved_in_a_row = 0

    stopped_early = False
    no_model = ""
    for idx, unit_dir in enumerate(unit_dirs, 1):
        watch.report(STEP_SUMMARIZE, idx - 1, len(unit_dirs))
        # Checked between messages, which is the only place it can be: a model
        # call is a blocking HTTP request that cannot be suspended part-way.
        state = control.wait_while_paused(settings.output_dir, model_backed=True)
        if must_stop(state, watch) or _interrupted():
            stopped_early = True
            break

        try:
            ctx = storage.load_unit(unit_dir, translation_languages=languages)
            if ctx is None:
                continue

            # Checked even under --force: the user asked for a re-analysis, not for
            # an unreadable artifact to be destroyed. An analysis.json that exists
            # but cannot be read is left exactly where it is.
            existing, writable = store.load_for_update(unit_dir, archive_root=root)
            if not writable:
                print(
                    f"⏭️  Leaving {shown_path(unit_dir, root)} untouched: "
                    "its analysis.json could not be read."
                )
                skipped += 1
                # Claimed so the top-up does not read the same broken file a second
                # time and print the same complaint again; it would fail identically.
                included.add(unit_dir)
                continue

            # A *restriction*, not a fifth staleness axis, and therefore checked
            # before --force rather than after it: it says which units may be
            # re-analysed at all. Everything else keeps the analysis it has and is
            # still counted into the timeline - if unselected units were skipped
            # instead of reused, the timeline would be rewritten missing them.
            if only_kinds and not _holds_kind(existing, only_kinds):
                if existing is not None:
                    keep(unit_dir, _reviewed_or_stored(unit_dir, existing, root))
                    included.add(unit_dir)
                    reused += 1
                restricted += 1
                continue

            if only_repair and not _is_repair_target(existing):
                if existing is not None:
                    keep(unit_dir, _reviewed_or_stored(unit_dir, existing, root))
                    included.add(unit_dir)
                    reused += 1
                restricted += 1
                continue

            if existing is not None and _is_stale(existing, redo_before):
                # Produced before the cutoff: treat it as if it were not there.
                existing = None
            if (
                existing is not None
                and redo_changed_sources
                and _sources_changed_since_analysis(ctx, existing)
            ):
                resummarised += 1
                existing = None

            if (
                existing is not None
                and existing.strategy != STRATEGY_KNOWLEDGE
                and (redo_changed_prompt or redo_changed_model)
            ):
                # Both questions compare with the model that would answer now, and
                # only the AI service knows which one that is.
                try:
                    settings = model.settings()
                except RuntimeError as e:
                    no_model = _report_no_model(e)
                    stopped_early = True
                    break

            if (
                existing is not None
                and redo_changed_prompt
                and _prompt_changed_since_analysis(settings, existing)
            ):
                reprompted += 1
                existing = None

            if (
                existing is not None
                and redo_changed_model
                and _model_changed_since_analysis(settings, existing)
            ):
                remodelled += 1
                existing = None
            if existing is not None and not settings.force:
                if only_repair:
                    repair_waiting += 1
                keep(unit_dir, _reviewed_or_stored(unit_dir, existing, root))
                included.add(unit_dir)
                reused += 1
                continue

            started = datetime.now()
            if is_knowledge_unit(unit_dir, root):
                print(
                    f"[{started:%H:%M:%S}] [{idx}/{len(unit_dirs)}] "
                    f"Filing knowledge: {shown_path(unit_dir, root)}..."
                )
                analysis = _analyze_knowledge(ctx, settings)
            else:
                try:
                    llm = model.open()
                    settings = model.settings()
                except RuntimeError as e:
                    no_model = _report_no_model(e)
                    stopped_early = True
                    break
                try:
                    if members is None:
                        members = conversation_members(storage)
                    if originals is None:
                        originals = QuotedOriginals.of(storage)
                except Exception as e:
                    # One question to the whole archive, and each unit needs its answer.
                    no_model = (
                        "The conversations of the archive could not be read "
                        f"({fault_reason(e)})."
                    )
                    print(f"⏹  {no_model}")
                    stopped_early = True
                    break
                print(
                    f"[{started:%H:%M:%S}] [{idx}/{len(unit_dirs)}] "
                    f"Analyzing: {shown_path(unit_dir, root)}..."
                )
                try:
                    analysis = _analyze_one(
                        ctx,
                        llm,
                        settings,
                        analyzer,
                        members=members,
                        originals=originals,
                    )
                except ModelChanged as e:
                    print(f"⏹  {e}")
                    no_model = str(e)
                    stopped_early = True
                    break
            elapsed = (datetime.now() - started).total_seconds()
            if analysis is None:
                print(f"   {elapsed:.1f}s")
                failed += 1
                # Deliberately not claimed: under --force the unit's analysis.json is
                # still the one the last good run wrote, and the top-up puts it back
                # on the timeline rather than letting the failure erase it.
                continue

            report = analysis.verification
            marker = "⚠️ " if report.total and report.drop_rate > 0.5 else "   "
            detail = f" · verification: {summary_line(report)}" if report.total else ""
            print(f"{marker}{elapsed:.1f}s{detail}")

            keep(unit_dir, analysis)
            included.add(unit_dir)
            analyzed += 1
            unsaved_in_a_row = 0
        except AnalysisNotStored as e:
            failed += 1
            unsaved_in_a_row += 1
            _report_failed_unit(unit_dir, root, f"analysis.json not stored: {e}")
            if unsaved_in_a_row == MAX_UNSAVED_IN_A_ROW:
                no_model = (
                    f"The archive did not store the analysis of {unsaved_in_a_row} "
                    f"units in a row ({e})."
                )
                print(
                    f"⏹  {no_model} The run ends, because each further answer would be lost."
                )
                stopped_early = True
                break
        except SummaryNotWritten as e:
            unrendered += 1
            unsaved_in_a_row = 0
            _report_failed_unit(
                unit_dir,
                root,
                f"the analysis is stored, but unit_summary.md was not written: {e}",
            )
        except Exception as e:  # one unit must not end the run
            failed += 1
            _report_failed_unit(unit_dir, root, fault_reason(e))

    # A stop is a request to *this* run, not a standing state. Left behind, the
    # control file makes the next run of the same command - the one its own
    # "re-run to continue" message asks for - stop on its first iteration.
    consumed = control.honor_stop(settings.output_dir) if stopped_early else False

    # `analyses` holds only the units this run spoke for, and write_timeline
    # rebuilds the shards from it and prunes every shard it did not rebuild. So
    # anything short of a complete pass - stopped, interrupted, or a model call
    # that failed under --force - would delete the shards for months this run
    # never reached, while their analysis.json files sit intact on disk. Reading
    # the rest back makes the set complete, so pruning is right either way.
    #
    # ``--unit`` shrinks the processing list on purpose; the top-up still
    # reads every stored analysis so a one-folder run cannot empty the
    # timeline of everything it left alone.
    leftover_dirs = storage.list_unit_dirs() if only_units else unit_dirs
    for unit_dir in leftover_dirs:
        if unit_dir in included:
            continue
        leftover = store.load_quietly(unit_dir, archive_root=root)
        if leftover is not None:
            keep(unit_dir, _reviewed_or_stored(unit_dir, leftover, root))

    # Written even when stopped early, so the artifact matches what is on disk
    # rather than describing a run that was interrupted before it could say so.
    write_timeline(
        storage,
        analyses,
        include_unverified=_include_unverified(settings),
        near_miss_threshold=settings.analysis.near_miss_threshold,
        # The cheap half of what render hands the shards (manifest only); `said`
        # stays out of summarize (wave 95), so a render still adds who said it.
        derived=derived_by,
    )
    skipped_note = f", {skipped} skipped (unreadable analysis.json)" if skipped else ""
    restriction = (
        "--only-repair"
        if only_repair
        else ("--only-kind" if only_kinds else ("--unit" if only_units else ""))
    )
    restricted_note = (
        f", {restricted} left alone by {restriction}"
        if restricted and restriction
        else ""
    )
    waiting_note = (
        f", {repair_waiting} repair target(s) reused (pass --force to re-analyse "
        "duplicates and 100% drop)"
        if repair_waiting
        else ""
    )
    changed_note = (
        f", {resummarised} redone because their sources changed" if resummarised else ""
    )
    prompt_note = f", {reprompted} redone under a changed prompt" if reprompted else ""
    model_note = f", {remodelled} redone under a changed model" if remodelled else ""
    consumed_note = (
        " The stop has been consumed, so that re-run will proceed." if consumed else ""
    )
    stopped_note = (
        f"\nStopped early at message {idx} of {len(unit_dirs)}. Everything analysed is on "
        f"disk; re-run the same command to continue.{consumed_note}"
        if stopped_early
        else ""
    )
    print(stopped_note) if stopped_note else None
    print(
        f"\nFinished. {analyzed} analyzed, {reused} reused from analysis.json,"
        f" {failed} failed{skipped_note}{restricted_note}{waiting_note}"
        f"{changed_note}{prompt_note}{model_note}."
        f" Timeline written with {len(analyses)} message(s)."
    )
    if unrendered:
        print(
            f"{unrendered} message(s) analyzed without a new unit_summary.md."
            " Run 'render' to write it."
        )
    return SummarizeOutcome(no_model, failed, unrendered, skipped)


def _analyze_knowledge(ctx: AnalysisUnit, settings: PipelineSettings) -> EmailAnalysis:
    """Persist a knowledge analysis with no model call. Returns it reviewed, for the timeline."""
    analysis = knowledge_analysis(ctx)
    _store_analysis(ctx.unit_dir, analysis)
    with _after_storing():
        shown = review.reviewed(
            ctx.unit_dir, analysis, archive_root=settings.output_dir
        )
        _write_rendered(
            ctx.unit_dir,
            shown,
            include_unverified=_include_unverified(settings),
            near_miss_threshold=settings.analysis.near_miss_threshold,
            zone=settings.time_zone,
            archive_root=settings.output_dir,
        )
    return shown


def model_input(
    ctx: AnalysisUnit, analyzer, originals: QuotedOriginals | None
) -> AnalysisUnit:
    """The unit as ``summarize`` hands it to ``analyzer``: the one place that decides it.

    ``originals`` decides which quoted history the model reads as context only
    (`archived_quotes_as_context`, bug 106); only the structured strategy has a
    context block to put it in, so every other analyzer gets ``ctx`` unchanged.
    The fact tests and the prompt bench call this too, so they measure what
    ``summarize`` sends rather than a copy of it.
    """
    if getattr(analyzer, "name", "") != StructuredAnalyzer.name:
        return ctx
    return archived_quotes_as_context(ctx, originals)


def _analyze_one(
    ctx: AnalysisUnit,
    llm,
    settings: PipelineSettings,
    analyzer,
    *,
    members: Mapping[str, Sequence[str]] | None = None,
    originals: QuotedOriginals | None = None,
) -> EmailAnalysis | None:
    """Analyze, verify, and persist one email. Returns None if the model call failed.

    ``members`` is `conversation_members` for the archive, computed once per
    run, for who said each record in the summary written here. The model is
    asked about `model_input`; verification and the summary read ``ctx`` as
    loaded.
    """
    asked = model_input(ctx, analyzer, originals)
    try:
        analysis = analyzer.analyze(asked, llm, settings)
    except ModelChanged:
        raise  # true for every unit that follows, so the run ends
    except Exception as e:
        # These two are texts of this program that name the remedy. Another
        # message can quote the mail.
        reason = str(e) if isinstance(e, (RuntimeError, TypeError)) else fault_reason(e)
        _report_failed_unit(ctx.unit_dir, Path(settings.output_dir), reason)
        return None

    readings = marker_free_readings(ctx)
    analysis = verify_analysis(
        analysis,
        ctx.source_documents(),
        min_confidence=settings.analysis.min_confidence,
        fuzzy_threshold=settings.analysis.fuzzy_threshold,
        readings=readings,
    )
    # Persist before rendering: analysis.json is the artifact that makes a
    # re-run cheap, and it must exist even if rendering somehow fails. Stored
    # raw; shown, and returned for the timeline, with the unit's corrections.
    _store_analysis(ctx.unit_dir, analysis)
    with _after_storing():
        shown = review.review_unit(
            ctx.unit_dir,
            analysis,
            sources=ctx.source_documents(),
            readings=readings,
            archive_root=settings.output_dir,
        ).analysis
        _write_rendered(
            ctx.unit_dir,
            shown,
            include_unverified=_include_unverified(settings),
            near_miss_threshold=settings.analysis.near_miss_threshold,
            zone=settings.time_zone,
            said=_said_in(ctx, shown, members=members, zone=settings.time_zone),
            derived=_derived_in(ctx.unit_dir, shown),
            archive_root=settings.output_dir,
        )
    return shown


def reverify_mailbox(settings: PipelineSettings) -> int:
    """Re-run verification over stored analyses against the source files. No LLM calls.

    Verification is a pure function of the stored records and the documents
    already on disk, so improving it must not cost another pass of the model.
    This is what lets a verifier change reach an existing archive in seconds
    rather than hours - the same reasoning that keeps rendering pure, one
    layer up.

    Verification fields are rewritten, and so is ``Event.precision`` - the one
    model-authored field verification is allowed to correct, because it is a
    claim *about* another field (``date``) that can be checked against it. The
    substance is never touched: descriptions, dates, quotes, kinds and amounts
    come back exactly as the model wrote them.

    So this also repairs precision in an existing archive for free, without a
    model call.

    Returns the number of analyses rewritten.
    """
    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    threshold = settings.analysis.near_miss_threshold
    languages = _translation_languages(settings)

    rewritten = unchanged = skipped = failed = 0
    before: Counter[str] = Counter()
    after: Counter[str] = Counter()

    for unit_dir in storage.list_unit_dirs():
        try:
            analysis = store.load_quietly(
                unit_dir, archive_root=storage.archive_root, remind_reverify=False
            )
            if analysis is None:
                continue
            ctx = storage.load_unit(unit_dir, translation_languages=languages)
            if ctx is None:
                print(
                    f"   skipping {shown_path(unit_dir, storage.archive_root)}: "
                    "its source documents are gone"
                )
                skipped += 1
                continue

            for record in (*analysis.events, *analysis.action_items):
                before[
                    grade_for(
                        record.verified,
                        record.overlap,
                        threshold,
                        verification_reason=record.verification_reason,
                    ).value
                ] += 1

            checked = verify_analysis(
                analysis,
                ctx.source_documents(),
                min_confidence=settings.analysis.min_confidence,
                fuzzy_threshold=settings.analysis.fuzzy_threshold,
                readings=marker_free_readings(ctx),
            )
            for record in (*checked.events, *checked.action_items):
                after[
                    grade_for(
                        record.verified,
                        record.overlap,
                        threshold,
                        verification_reason=record.verification_reason,
                    ).value
                ] += 1

            if checked == analysis:
                unchanged += 1
                continue
            store.save(unit_dir, checked)
            rewritten += 1
        except Exception as e:  # one unit must not end the run
            failed += 1
            _report_failed_unit(unit_dir, storage.archive_root, fault_reason(e))

    if not before and not failed:
        print("No stored analyses found - nothing to re-verify.")
        return 0

    print(
        f"\nRe-verified without calling the model. {rewritten} file(s) rewritten, "
        f"{unchanged} already current, {skipped} skipped, {failed} failed."
    )
    print(f"{'grade':<14}{'before':>8}{'after':>8}")
    for grade in VerificationGrade:
        print(
            f"{grade.value:<14}{before.get(grade.value, 0):>8}{after.get(grade.value, 0):>8}"
        )
    return rewritten


def render_mailbox(settings: PipelineSettings, kinds: list[str] | None = None) -> int:
    """Rebuild summaries and the master timeline from stored analyses. No LLM calls.

    Every record is shown with who said it, to whom and when, worked out from
    the unit's files by the functions ``index`` uses (feature 40). A unit whose
    files cannot be read or cut is rendered without those lines, and counted.

    Returns the number of analyses rendered.
    """
    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    include_unverified = _include_unverified(settings)
    near_miss_threshold = settings.analysis.near_miss_threshold
    languages = _translation_languages(settings)
    unit_dirs = storage.list_unit_dirs()
    # Everyone in each chat conversation, once: one burst does not hold them all.
    members = conversation_members(storage)

    analyses: list[EmailAnalysis] = []
    said_by = WhoSaid()
    derived_by = DerivedFiles()
    unattributed = failed = 0
    for unit_dir in unit_dirs:
        stored = store.load_quietly(unit_dir, archive_root=storage.archive_root)
        if stored is None:
            continue
        shown = False
        try:
            unit = None
            if (
                stored.events
                or stored.action_items
                or corrections_path(unit_dir).exists()
            ):
                unit = _unit_quietly(storage, unit_dir, languages)
            analysis = review.review_unit(
                unit_dir,
                stored,
                sources=unit.source_documents() if unit is not None else None,
                # Only an added record is checked against them: cut no body for nothing.
                readings=marker_free_readings(unit)
                if corrections_path(unit_dir).exists()
                else None,
                archive_root=storage.archive_root,
            ).analysis
            analyses.append(analysis)
            shown = True
            said = None
            if analysis.events or analysis.action_items:
                said = _said_in(unit, analysis, members=members, zone=storage.zone)
                if said is None:
                    unattributed += 1
                else:
                    said_by.add(analysis, said)
            derived = _derived_in(unit_dir, analysis)
            derived_by.add(analysis, derived)
            _write_rendered(
                unit_dir,
                analysis,
                include_unverified=include_unverified,
                near_miss_threshold=near_miss_threshold,
                zone=storage.zone,
                said=said,
                derived=derived,
                archive_root=storage.archive_root,
            )
        except Exception as e:  # one unit must not end the run
            failed += 1
            _report_failed_unit(unit_dir, storage.archive_root, fault_reason(e))
            if not shown:
                # Without its corrections, because the timeline drops a unit
                # that it is not given.
                analyses.append(stored)

    if not analyses:
        print(
            "No analysis.json files found - nothing to render."
            " Run 'summarize' first to produce them."
        )
        return 0

    wanted: list[EventKind] | None = (
        [EventKind.coerce(k) for k in kinds] if kinds else None
    )
    written = write_timeline(
        storage,
        analyses,
        kinds=wanted,
        include_unverified=include_unverified,
        near_miss_threshold=near_miss_threshold,
        said=said_by,
        derived=derived_by,
    )
    removed = f", removed {len(written.removed)} empty" if written.removed else ""
    unread = (
        f" {unattributed} unit(s) are shown without who said each record:"
        " their files could not be read or cut."
        if unattributed
        else ""
    )
    print(
        f"Rendered {len(analyses) - failed} email summary file(s), {len(written.shards)} timeline"
        f" shard(s){removed} and {written.index.name} from stored analyses,"
        f" without calling the model.{unread}"
    )
    if failed:
        print(f"{failed} unit(s) failed and kept the summary they had.")
    return len(analyses)
