import argparse
from dataclasses import dataclass
from getpass import getpass
import json
from pathlib import Path
from collections.abc import Sequence
from typing import Callable

from email_to_disk.analysis.report import run_report
from email_to_disk.index.build import run_index
from email_to_disk.index.adjudicate import run_relate
from email_to_disk.index.query_command import run_query
from email_to_disk.index.people_draft import run_people
from email_to_disk.serve import run_serve
from email_to_disk.secrets import (
    KeychainSecretProvider,
    SERVICE_NAME,
    migrate_plaintext_password,
)
from email_to_disk.settings import (
    DEFAULT_CONFIG_FILE,
    PipelineSettings,
    build_overrides,
    default_config_document,
    resolve_or_exit,
)
from email_to_disk.archive.refile import run_refile
from email_to_disk.archive.upgrade import run_upgrade
from email_to_disk.archive.storage import (
    ArchiveStorage,
    BODY_FILENAME,
    atomic_write_text,
)
from email_to_disk.cli_options import (
    _COMMAND_OPTIONS,
    _add_output_dir,
    _add_verbose,
)
from email_to_disk.analysis.threads import (
    build_thread_graph,
    format_report,
    load_thread_messages,
    summarise,
)
from email_to_disk.analysis.pipeline import (
    process_mailbox_timeline,
    render_mailbox,
    reverify_mailbox,
)
from email_to_disk.analysis.correct import (
    run_correct,
)
from email_to_disk.analysis.explain import explain_mailbox
from email_to_disk.diag import report_diag
from email_to_disk.llm.budget import report_budget
from email_to_disk.archive import control
from email_to_disk.acquire.duplicates import dedupe_mailbox
from email_to_disk.analysis.translator import translate_markdown_exports


def export_emails(settings: PipelineSettings) -> None:
    """`import-imap`'s export, imported when it runs so other commands do not load imaplib (L9)."""
    from email_to_disk.acquire.mail_exporter import export_emails as run

    run(settings)


# The convert stage loads MarkItDown, pytesseract and pdf2image. The commands
# that need it import it when they run, so `corpus query` or `corpus serve`
# start without it. Tests patch the two names below.


def process_new_units(
    settings: PipelineSettings, unit_dirs: Sequence[str | Path | None]
) -> None:
    from email_to_disk.acquire.process import process_new_units as run

    run(settings, unit_dirs)


def run_extraction(
    settings: PipelineSettings,
    *,
    only: list[str] | None = None,
    only_units: tuple[str, ...] = (),
    discard_edits: bool = False,
) -> None:
    from email_to_disk.convert.driver import run_extraction as run

    run(settings, only=only, only_units=only_units, discard_edits=discard_edits)


def run_export(
    settings: PipelineSettings, args: argparse.Namespace | None = None
) -> None:
    if _refuse_show_output_without_model(args):
        return
    created = export_emails(settings)
    run_process_imported(settings, args, created)


def run_import(
    settings: PipelineSettings, args: argparse.Namespace | None = None
) -> None:
    """Copy a directory of documents into the archive as analysis units.

    `import-files` is to a directory what `import-imap` is to IMAP: it reads a
    place the pipeline does not own and writes only inside one it does.
    Everything after it - convert, summarize, render - is the same code either
    way.
    """
    from email_to_disk.acquire.importer import (
        MAX_FILES_PER_UNIT,
        run_import as _run_import,
    )

    if _refuse_process_on_dry_run(args) or _refuse_show_output_without_model(args):
        return
    source = getattr(args, "source", None) if args is not None else None
    if not source:
        print(
            "import-files needs a source: corpus import-files --from /path/to/documents"
        )
        return
    plan = _run_import(
        settings,
        source,
        dry_run=bool(getattr(args, "dry_run", False)),
        max_files=int(getattr(args, "max_files", None) or MAX_FILES_PER_UNIT),
        register="knowledge"
        if args is not None and getattr(args, "knowledge", False)
        else "correspondence",
    )
    run_process_imported(settings, args, plan.created)


def run_import_chat(
    settings: PipelineSettings, args: argparse.Namespace | None = None
) -> None:
    """Copy a chat export into the archive as one unit per burst of conversation.

    The third acquisition command beside `import-imap` and `import-files`, and
    the same contract: it reads a place the pipeline does not own and writes
    only inside one it does.
    """
    from email_to_disk.acquire.chat.importer import (
        DEFAULT_OVERLAP,
        refuse_media_lines_backfill,
        run_chat_import,
        run_fingerprint_backfill,
        run_media_lines_backfill,
    )

    if _refuse_process_on_dry_run(args) or _refuse_show_output_without_model(args):
        return
    if args is not None and getattr(args, "backfill_media_lines", False):
        refusal = refuse_media_lines_backfill(
            refresh=bool(getattr(args, "refresh", False)),
            reparse=bool(getattr(args, "reparse", False)),
            process=bool(getattr(args, "process", False)),
            source=getattr(args, "source", None),
            fingerprints=bool(getattr(args, "backfill_fingerprints", False)),
        )
        if refusal:
            print(refusal)
            return
        run_media_lines_backfill(
            settings, dry_run=bool(getattr(args, "dry_run", False))
        )
        return
    backfill = (
        bool(getattr(args, "backfill_fingerprints", False))
        if args is not None
        else False
    )
    if backfill:
        if getattr(args, "refresh", False) or getattr(args, "reparse", False):
            print(
                "--backfill-fingerprints cannot be combined with --refresh or --reparse."
            )
            return
        if getattr(args, "process", False):
            print("--process and --backfill-fingerprints cannot be combined.")
            return
        if getattr(args, "source", None):
            print(
                "--backfill-fingerprints reads the archive, not an export; omit --from."
            )
            return
        run_fingerprint_backfill(
            settings, dry_run=bool(getattr(args, "dry_run", False))
        )
        return

    source = getattr(args, "source", None) if args is not None else None
    if not source:
        print("import-chat needs a source: corpus import-chat --from /path/to/export")
        return
    report = run_chat_import(
        settings,
        source,
        dry_run=bool(getattr(args, "dry_run", False)),
        overlap=int(getattr(args, "overlap", None) or DEFAULT_OVERLAP),
        refresh=bool(getattr(args, "refresh", False)),
        date_order=getattr(args, "date_order", None),
        zone=getattr(args, "zone", None),
        reparse=bool(getattr(args, "reparse", False)),
    )
    run_process_imported(settings, args, report.created)


def run_import_url(
    settings: PipelineSettings, args: argparse.Namespace | None = None
) -> None:
    """Copy one https:// page (its images, documents and same-origin linked pages) into the archive as one unit holding one WARC file.

    The fourth acquisition command beside `import-imap`, `import-files` and
    `import-chat`. Explicit GET: never a crawl, never a config default.
    """
    from email_to_disk.acquire.import_url import (
        MAX_FILES,
        MAX_TOTAL_BYTES,
        UrlImportError,
        https_url,
        run_url_import,
    )
    from email_to_disk.acquire.url_login import LoginRefused, login_from_options
    import os

    if _refuse_process_on_dry_run(args) or _refuse_show_output_without_model(args):
        return
    url = getattr(args, "url", None) if args is not None else None
    if not url:
        print("import-url needs a URL: corpus import-url https://example.com/page")
        return
    try:
        # The URL is checked before a password is asked for: a typo should not cost one.
        https_url(url)
        login = login_from_options(
            cookies=getattr(args, "cookies", None),
            user=getattr(args, "user", None),
            header=getattr(args, "header", None),
            env=os.environ,
        )
        unit_dir = run_url_import(
            settings,
            url,
            dry_run=bool(getattr(args, "dry_run", False))
            if args is not None
            else False,
            knowledge=bool(getattr(args, "knowledge", False))
            if args is not None
            else False,
            max_files=int(
                (getattr(args, "max_files", None) if args is not None else None)
                or MAX_FILES
            ),
            max_bytes=int(
                (getattr(args, "max_bytes", None) if args is not None else None)
                or MAX_TOTAL_BYTES
            ),
            login=login,
            render=not bool(getattr(args, "no_browser", False)),
        )
    except (UrlImportError, LoginRefused) as exc:
        print(f"import-url refused: {exc}")
        return
    run_process_imported(settings, args, [unit_dir] if unit_dir is not None else [])


def _refuse_process_on_dry_run(args: argparse.Namespace | None) -> bool:
    if args is None:
        return False
    if getattr(args, "process", False) and getattr(args, "dry_run", False):
        print("--process and --dry-run cannot be combined.")
        return True
    return False


def _refuse_show_output_without_model(args: argparse.Namespace | None) -> bool:
    """``--show-output`` on an import that will call no model is refused, not ignored.

    Only ``--process`` reaches the model, and a ``--knowledge`` import files
    every unit it writes without one. Either way the flag would parse and do
    nothing, which is the defect that produced ``--only``.
    """
    if args is None or not getattr(args, "show_output", None):
        return False
    if not getattr(args, "process", False):
        print(
            "--show-output needs --process: without it this import calls no model, "
            "so there is no model output to show."
        )
        return True
    if getattr(args, "knowledge", False):
        print(
            "--show-output and --knowledge cannot be combined: knowledge units are "
            "filed without a model call, so there is no model output to show."
        )
        return True
    return False


def run_process_imported(
    settings: PipelineSettings,
    args: argparse.Namespace | None,
    unit_dirs: list | tuple | None,
) -> None:
    """``--process``: convert and summarize only the units this import wrote."""
    if args is None or not getattr(args, "process", False):
        return
    from email_to_disk.convert.speech import UnknownEngine

    try:
        process_new_units(settings, unit_dirs or ())
    except UnknownEngine as e:
        print(str(e))
        raise SystemExit(1) from None


def run_convert(
    settings: PipelineSettings, args: argparse.Namespace | None = None
) -> None:
    # --only narrows re-extraction to the formats that actually changed. It
    # matters most with --force: redoing every attachment to pick up a
    # PDF-only improvement re-runs OCR over the whole archive for nothing.
    # --unit is the same class of restriction, for folders rather than
    # suffixes: both must match when both are set.
    only = list(getattr(args, "only", None) or []) if args is not None else []
    only_units = (
        tuple(getattr(args, "only_units", None) or ()) if args is not None else ()
    )
    # Per-run actions on hand-edited sidecars (feature 41), like --only: not
    # settings. Absent on `all`, which forwards its own args here.
    discard_edits = (
        bool(getattr(args, "discard_edits", False)) if args is not None else False
    )
    mark_edited = (
        tuple(getattr(args, "mark_edited", None) or ()) if args is not None else ()
    )
    from email_to_disk.convert.driver import edit_option_refusal, mark_hand_edited

    refusal = edit_option_refusal(
        settings,
        only=only,
        only_units=only_units,
        discard_edits=discard_edits,
        mark_edited=mark_edited,
    )
    if refusal:
        print(refusal)
        return
    if mark_edited:
        mark_hand_edited(settings, mark_edited)
        return
    from email_to_disk.convert.speech import UnknownEngine

    try:
        run_extraction(
            settings,
            only=only or None,
            only_units=only_units,
            discard_edits=discard_edits,
        )
    except UnknownEngine as e:
        # Exit 1, so `all` does not go on to summarize units nothing converted.
        print(str(e))
        raise SystemExit(1) from None


def run_summarize(
    settings: PipelineSettings, args: argparse.Namespace | None = None
) -> None:
    # --explain diverts the command entirely rather than adding to it: it writes
    # no analysis.json, no summary and no timeline, so there is nothing to
    # combine it with. Checked first for that reason. --unit is the exception:
    # it chooses which units are traced, as it chooses which are analysed.
    only_units = (
        tuple(getattr(args, "only_units", None) or ()) if args is not None else ()
    )
    explain = getattr(args, "explain", None) if args is not None else None
    if explain is not None:
        explain_mailbox(settings, explain, only_units=only_units)
        return

    # --redo-before resumes an interrupted --force run: reuse what that run
    # already produced, redo what predates it. Keyed on the analysis's own
    # generated_at, not file mtime, which a schema migration silently refreshes.
    redo_before = getattr(args, "redo_before", None) if args is not None else None
    # --redo-changed-sources is the complement: not "made before an instant"
    # but "built from inputs that have since moved", which is what an extractor
    # improvement leaves behind.
    redo_changed = (
        bool(getattr(args, "redo_changed_sources", False))
        if args is not None
        else False
    )
    # --redo-changed-prompt is the third staleness axis: not "made before an
    # instant" and not "built from moved inputs", but "produced by a prompt that
    # is no longer the prompt". Twelve prompt iterations over 434 messages is
    # what makes the difference between this and --force worth having.
    redo_prompt = (
        bool(getattr(args, "redo_changed_prompt", False)) if args is not None else False
    )
    # --redo-changed-model is the fourth axis. Nothing flags a model swap
    # otherwise, so choosing a different quantisation after a long run would
    # otherwise mean --force over the whole archive again.
    redo_model = (
        bool(getattr(args, "redo_changed_model", False)) if args is not None else False
    )
    # --only-kind is not a fifth staleness axis. The four above ask "is this
    # analysis out of date"; this one asks "may this unit be touched at all",
    # so it narrows what --force applies to instead of widening what counts as
    # stale. A prompt change aimed at one kind then costs the units that hold
    # that kind rather than the whole archive.
    only_kinds = (
        tuple(getattr(args, "only_kinds", None) or ()) if args is not None else ()
    )
    only_repair = (
        bool(getattr(args, "only_repair", False)) if args is not None else False
    )
    if only_kinds and only_repair:
        print("Choose one restriction: --only-kind or --only-repair, not both.")
        return
    process_mailbox_timeline(
        settings,
        redo_before=redo_before,
        redo_changed_sources=redo_changed,
        redo_changed_prompt=redo_prompt,
        redo_changed_model=redo_model,
        only_kinds=only_kinds,
        only_repair=only_repair,
        only_units=only_units,
    )


def run_render(
    settings: PipelineSettings, args: argparse.Namespace | None = None
) -> None:
    """Rebuild MASTER_TIMELINE.md and every unit_summary.md from stored analysis.json files.

    Makes no LLM calls: rendering is pure, so the timeline can be regenerated,
    re-sorted, or filtered by event kind without repeating hours of inference.
    """
    kinds = list(getattr(args, "kinds", None) or []) if args is not None else []
    render_mailbox(settings, kinds=kinds or None)


def run_reverify(
    settings: PipelineSettings, args: argparse.Namespace | None = None
) -> None:
    """Re-check stored records against their sources. Makes no LLM calls.

    Verification is pure, so improving it should not cost another pass of the
    model over the whole archive.
    """
    reverify_mailbox(settings)


def run_translate(
    settings: PipelineSettings, args: argparse.Namespace | None = None
) -> None:
    translate_markdown_exports(settings)


def run_threads(
    settings: PipelineSettings, args: argparse.Namespace | None = None
) -> None:
    """Reconstruct conversations from threading headers. No LLM calls, writes nothing.

    Reads ``export_metadata.json`` where it exists and falls back to the stored
    ``email.eml``, so an archive exported before those headers were captured is
    covered by the same local scan - no re-export, no network. Unanswered
    obligations live on ``query --unanswered``: that command already answers at
    the record level what a header-only "no children" scan answers at the
    message level.
    """
    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    graph = build_thread_graph(load_thread_messages(storage))
    payload = summarise(graph)

    if args is not None and getattr(args, "json", False):
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return

    print(format_report(graph))


def run_config(
    settings: PipelineSettings, args: argparse.Namespace | None = None
) -> None:
    """Write a config.json holding every setting at its default value.

    Refuses to overwrite an existing file unless --force: a config holds a
    server, a folder and an output path that took effort to get right, and
    silently replacing them with defaults would be a small disaster in a
    command whose whole purpose is convenience.
    """
    path = Path(getattr(args, "out", None) or DEFAULT_CONFIG_FILE)
    force = bool(getattr(args, "force", False))

    if path.exists() and not force:
        print(
            f"{path} already exists. Showing what a default config looks like instead;"
        )
        print(
            "pass --force to overwrite the file (your current settings would be lost).\n"
        )
        print(json.dumps(default_config_document(), indent=2))
        return

    try:
        atomic_write_text(path, json.dumps(default_config_document(), indent=2) + "\n")
    except OSError as e:
        print(f"❌ Could not write {path}: {e}")
        return

    print(f"Wrote {path} with every setting at its default.")
    print("Edit imap.server, imap.username, imap.folders and output_dir.")
    print("INBOX is exported only when you name it. The password is not stored here -")
    print("run 'corpus secrets' to put it in the Keychain.")


def run_annotate(
    settings: PipelineSettings, args: argparse.Namespace | None = None
) -> None:
    """``corpus annotate``. Writes annotations.json; no model calls.

    With ``--note`` it writes a note (``--outcome`` optional). With
    ``--outcome`` and no ``--note`` it sets the outcome of the note already
    against that quote, found by unit, ``--file`` and ``--quote`` and narrowed
    by ``--on``, so a note written before outcomes existed is not retyped.
    """
    from email_to_disk.archive.annotations import (
        AnnotationError,
        add,
        find_unit_dir,
        is_dangling,
        set_outcome,
    )
    from email_to_disk.archive.display import shown_path

    token = str(getattr(args, "unit", "") or "") if args is not None else ""
    source_file = (
        str(getattr(args, "source_file", None) or BODY_FILENAME)
        if args is not None
        else BODY_FILENAME
    )
    quote = str(getattr(args, "quote", "") or "") if args is not None else ""
    note = str(getattr(args, "note", "") or "") if args is not None else ""
    given_on = getattr(args, "on", None) if args is not None else None
    on = str(given_on or "")
    outcome = str(getattr(args, "outcome", "") or "") if args is not None else ""
    medium = (
        str(getattr(args, "medium", None) or "phone") if args is not None else "phone"
    )
    with_people = (
        tuple(
            str(person).strip()
            for person in (getattr(args, "with_people", None) or ())
            if str(person).strip()
        )
        if args is not None
        else ()
    )
    if not token:
        print("annotate needs a unit: corpus annotate UNIT --quote '...' --note '...'")
        return
    if not quote:
        print("annotate needs --quote (the verbatim span the note attaches to).")
        return
    if not note and not outcome:
        print(
            "annotate needs --note (what was resolved off-channel), "
            "or --outcome to say how a note already written ended."
        )
        return
    if not note and with_people:
        print(
            "--with describes a new note; setting the outcome of one already "
            "written changes nothing else about it. Give --note to write a new one."
        )
        return

    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    try:
        unit_dir = find_unit_dir(storage, token)
        if note:
            written = add(
                unit_dir,
                source_file=source_file,
                quote=quote,
                note=note,
                on=on,
                medium=medium,
                participants=with_people,
                outcome=outcome,
            )
        else:
            written = set_outcome(
                unit_dir,
                source_file=source_file,
                quote=quote,
                outcome=outcome,
                on=None if given_on is None else on,
            )
    except AnnotationError as e:
        print(str(e))
        return

    shown = shown_path(unit_dir, settings.output_dir)
    if note:
        print(f"Noted against {shown}.")
    else:
        print(f"Set the outcome of the note against {shown}.")
    if written.outcome:
        print(f"Outcome: {written.outcome}.")
    else:
        print(
            "Outcome not stated: the note is shown, but it does not close the "
            "obligation until `annotate --outcome` says how it ended."
        )
    print("`query --unanswered` will see it after `corpus index`.")
    if is_dangling(unit_dir, source_file, quote, archive_root=settings.output_dir):
        print("⚠️  No event or action item cites that quote; the note is stored anyway.")


def run_stats(
    settings: PipelineSettings, args: argparse.Namespace | None = None
) -> None:
    from email_to_disk.convert.driver import print_stats_summary
    from email_to_disk.convert.registry import default_registry

    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    history = storage.load_history(default_registry().suffixes())
    print_stats_summary(history, storage=storage, verbose=settings.verbose)


def run_all(settings: PipelineSettings, args: argparse.Namespace | None = None) -> None:
    """import-imap -> convert -> summarize. Translation is opt-in (it doubles LLM cost); run the 'translate' command explicitly.

    Forwards ``args`` into convert and summarize so a flag those stages honour
    (``--only``, ``--force`` already via settings) is not silently dropped here.
    C3 was ``all --only pdf`` parsing and doing nothing.
    """
    export_emails(settings)
    run_convert(settings, args)
    run_summarize(settings, args)


def run_control(
    settings: PipelineSettings, args: argparse.Namespace | None = None
) -> None:
    """Pause, resume or stop a run that is already going, from another terminal.

    ``--unload`` combines with the exclusive state flags: ``--clear --unload``
    both clears and unloads; ``--stop --unload`` both stops and unloads.
    """
    note = getattr(args, "note", None) or "" if args is not None else ""
    pause = bool(args is not None and getattr(args, "pause", False))
    resume = bool(args is not None and getattr(args, "resume", False))
    stop = bool(args is not None and getattr(args, "stop", False))
    clear = bool(args is not None and getattr(args, "clear", False))
    unload = bool(args is not None and getattr(args, "unload", False))

    if pause:
        control.write_state(settings.output_dir, control.PAUSED, note)
        print("Paused. The current message finishes first, then the run waits.")
        if not unload:
            print(
                "This frees the GPU but not its memory: the model stays loaded in the\n"
                "server until its keep-alive expires. Add --unload to release it."
            )
    elif resume:
        control.write_state(settings.output_dir, control.RUNNING, note)
        print("Resumed.")
    elif stop:
        control.write_state(settings.output_dir, control.STOPPING, note)
        print(
            "Stopping after the current message. Everything analysed stays on disk;\n"
            "re-run the same summarize command to continue where it left off."
        )
    elif clear:
        print(
            "Control file removed."
            if control.clear(settings.output_dir)
            else "No control file."
        )

    if unload:
        if pause:
            print(
                "\nThe unload below runs now, so it may interrupt the message still in\n"
                "flight. That costs that one message, which the next run redoes.\n"
            )
        elif stop:
            print(
                "\nThe unload below runs now, so it may interrupt the message still in\n"
                "flight. --stop asked that message to finish first.\n"
            )
        _unload_model(settings)
        return

    if not (pause or resume or stop or clear):
        print(f"Run state: {control.format_status(settings.output_dir)}")


def _unload_model(settings: PipelineSettings) -> None:
    """Release the model's memory. The other half of --pause.

    Warns when the run is not paused, because unloading under a live run hits a
    request in flight: the pause takes effect only after the current message, so
    "pause then unload" needs the pause to have landed first.
    """
    from email_to_disk.llm import create_provider

    state = control.read_state(settings.output_dir)
    if state.state == control.RUNNING:
        print(
            "⚠️  The run is not paused. Unloading now interrupts whatever generation is\n"
            "    in flight - pause first, wait for the ⏸ line, then unload.\n"
        )

    try:
        print(create_provider(settings.llm).unload())
    except NotImplementedError as e:
        print(f"❌ {e}")
    except RuntimeError as e:
        print(f"❌ {e}")


def run_budget(
    settings: PipelineSettings, args: argparse.Namespace | None = None
) -> None:
    """Check that schema, context, token cap, timeout and machine agree."""
    measure = not bool(getattr(args, "no_measure", False)) if args is not None else True
    report_budget(settings, measure=measure)


def run_diag(
    settings: PipelineSettings, args: argparse.Namespace | None = None
) -> None:
    """Write a bounded, redacted bundle describing this machine and archive."""
    log_path = getattr(args, "log", None) if args is not None else None
    echo = bool(getattr(args, "echo", False)) if args is not None else False
    report_diag(settings, log_path=log_path, echo=echo)


def run_dedupe(
    settings: PipelineSettings, args: argparse.Namespace | None = None
) -> None:
    """Report message folders exported more than once; --apply moves the extras aside."""
    apply = bool(getattr(args, "apply", False)) if args is not None else False
    dedupe_mailbox(settings, apply=apply)


def run_reorganize(
    settings: PipelineSettings, args: argparse.Namespace | None = None
) -> None:
    """``corpus reorganize``. Moves folders and rederives state; no model calls.

    The migration half of feature 14:
    month folders become day folders, and each stream's acquisition state is
    rebuilt from the units on disk rather than carried over.
    """
    from email_to_disk.archive.reorganize import format_stats, reorganize_archive

    dry_run = bool(getattr(args, "dry_run", False)) if args is not None else False
    keep_layout = (
        bool(getattr(args, "keep_layout", False)) if args is not None else False
    )
    if dry_run and keep_layout:
        print(
            "--dry-run and --keep-layout cannot be combined: --dry-run already writes nothing."
        )
        return

    stats = reorganize_archive(settings, dry_run=dry_run, keep_layout=keep_layout)
    print(format_stats(stats, dry_run=dry_run, keep_layout=keep_layout))


def run_nest(
    settings: PipelineSettings, args: argparse.Namespace | None = None
) -> None:
    """``corpus nest`` (alias ``nest-mail``). The one-time migration to one tree per source.

    Every import refuses until it has run (ACQ-1, bug 88, and the owner's
    choice of one migration): mail moves with its acquisition store into
    ``<account>/<folder>/`` - from the archive root, ``<account>/<period>/``,
    ``<folder>/``, or the directory an account had before a label was added -
    and chat, files and web units move from dated folders at the archive root
    into ``whatsapp/``, ``telegram/``, ``files/`` and ``web/``, each by what
    it records. A chat whose platform nothing settles goes to ``chat/``, and
    moves on once ``--exports``, ``--platform`` or a recorded platform settles
    it. Whatever has no tree at all is named, not moved. No IMAP, no model.
    """
    from email_to_disk.archive.nest import format_run, nest_archive

    dry_run = bool(getattr(args, "dry_run", False)) if args is not None else False
    exports = getattr(args, "exports", None) if args is not None else None
    date_order = getattr(args, "date_order", None) if args is not None else None
    platforms = list(getattr(args, "platform", None) or []) if args is not None else []
    if date_order and exports is None:
        print(
            "--date-order reads the WhatsApp exports under --exports; without "
            "--exports there is nothing for it to read. Nothing was moved."
        )
        raise SystemExit(1)
    if exports is not None and not Path(exports).expanduser().is_dir():
        print(f"--exports {exports} is not a directory. Nothing was moved.")
        raise SystemExit(1)
    run = nest_archive(
        settings,
        dry_run=dry_run,
        exports=exports,
        date_order=date_order,
        platforms=platforms,
    )
    print(format_run(run, dry_run=dry_run))


def run_secrets(
    settings: PipelineSettings, args: argparse.Namespace | None = None
) -> None:
    """Manage the Keychain-stored IMAP password: set, clear, or (if neither flag is given) an interactive mini-menu."""
    set_password = bool(getattr(args, "set", False)) if args is not None else False
    clear = bool(getattr(args, "clear", False)) if args is not None else False

    username = (
        settings.imap.username
        or input("IMAP username/account to manage in Keychain: ").strip()
    )

    keychain = KeychainSecretProvider()
    if not keychain.is_available():
        print("The macOS Keychain ('security' binary) is not available on this system.")
        return

    if not set_password and not clear:
        print(
            f"\nKeychain secret management for account '{username}' (service '{SERVICE_NAME}')"
        )
        print("1) Set/replace password")
        print("2) Clear stored password")
        print("3) Show status (whether a password is stored)")
        choice = input("Select an option [1-3]: ").strip()
        if choice == "3":
            existing = keychain.get(SERVICE_NAME, username)
            print(
                "A password IS stored in the Keychain."
                if existing
                else "No password stored in the Keychain."
            )
            return
        set_password = choice == "1"
        clear = choice == "2"

    if set_password:
        password = getpass(f"New IMAP password for '{username}': ")
        if not password:
            print("No password entered; nothing changed.")
            return
        if keychain.set(SERVICE_NAME, username, password):
            print("Password saved to Keychain.")
        else:
            print("Failed to save password to Keychain.")
    elif clear:
        if keychain.delete(SERVICE_NAME, username):
            print("Password removed from Keychain (or was already absent).")
        else:
            print("Failed to remove password from Keychain.")


@dataclass(frozen=True)
class Command:
    name: str
    help: str
    run: Callable[[PipelineSettings, argparse.Namespace | None], None]
    #: Older spellings of ``name`` that still dispatch here. They are not in
    #: COMMANDS, so ``corpus --help`` lists the real name once; argparse
    #: reports whichever spelling was typed in ``args.command``, which is why
    #: COMMANDS_BY_NAME holds both.
    aliases: tuple[str, ...] = ()


COMMANDS: tuple[Command, ...] = (
    Command(
        "all",
        "Run import-imap -> convert -> summarize in order (translate is opt-in, see 'translate')",
        run_all,
    ),
    Command(
        "import-imap",
        "Step 1: acquire messages from an IMAP folder",
        run_export,
        aliases=("export",),
    ),
    Command(
        "import-files",
        "Step 1 (alternative): copy a directory of documents in as analysis units",
        run_import,
        aliases=("import",),
    ),
    Command(
        "import-chat",
        "Step 1 (alternative): copy an export of WhatsApp, Telegram, Signal or Messages (SMS) in, one unit per burst",
        run_import_chat,
    ),
    Command(
        "import-url",
        "Step 1 (alternative): copy one https:// page and its document links in as one unit",
        run_import_url,
    ),
    Command(
        "convert",
        "Step 2: extract attachments (PDF/Office/images/text) to Markdown",
        run_convert,
    ),
    Command(
        "summarize",
        "Step 3: analyze units into analysis.json and build the timeline",
        run_summarize,
    ),
    Command(
        "render",
        "Rebuild summaries and the sharded timeline from analysis.json (no LLM calls)",
        run_render,
    ),
    Command(
        "report",
        "Report on stored analysis.json files: coverage, verification, event mix (no LLM calls, writes nothing)",
        run_report,
    ),
    Command(
        "index",
        "Build the derived SQLite query index from the archive (no LLM calls, changes nothing in the archive)",
        run_index,
    ),
    Command(
        "query",
        "Ask the index about people, facts, dates and text (no LLM calls; --save writes queries.json)",
        run_query,
    ),
    Command(
        "people",
        "Draft or revise people.json from unresolved mentions (no LLM calls; then index)",
        run_people,
    ),
    Command(
        "serve",
        "Loopback UI: people queue, list, query, import, redo and record corrections (writes people.json / queries.json / reanalyze.json / corrections.json; import and convert/summarize on a listed unit cost those commands)",
        run_serve,
    ),
    Command(
        "annotate",
        "Note an off-channel resolution against a quoted span (no LLM calls; writes annotations.json)",
        run_annotate,
    ),
    Command(
        "correct",
        "Correct, hide or add a record, or list and withdraw corrections (no LLM calls; writes corrections.json, never analysis.json)",
        run_correct,
    ),
    Command(
        "refile",
        "File an existing unit as knowledge or correspondence (no LLM calls; writes unit_metadata.json, then index)",
        run_refile,
    ),
    Command(
        "relate",
        "Ask the model whether a candidate record answers an obligation (LLM calls; resumable)",
        run_relate,
    ),
    Command(
        "reverify",
        "Re-check stored records against their sources (no LLM calls)",
        run_reverify,
    ),
    Command(
        "threads",
        "Reconstruct conversations from threading headers (no LLM calls, writes nothing)",
        run_threads,
    ),
    Command(
        "control",
        "Pause, resume or stop a running summarize from another terminal",
        run_control,
    ),
    Command(
        "budget",
        "Check that the schema, context window, token cap, timeout and machine agree (one short model call)",
        run_budget,
    ),
    Command(
        "diag",
        "Write a redacted bundle of machine, settings, archive and backend-log state (no LLM calls, reads only)",
        run_diag,
    ),
    Command(
        "dedupe",
        "Find messages exported more than once under different UIDs (dry run; --apply moves the extras aside)",
        run_dedupe,
    ),
    Command(
        "reorganize",
        "Migrate the folder layout to day shards and rebuild the derived acquisition state from the tree (no LLM calls, no IMAP; refused until nest has nothing left to move)",
        run_reorganize,
    ),
    Command(
        "nest",
        "One-time migration every import waits for: IMAP mail into its <account>/<folder>/ directory, and chat, files and web units from dated folders at the archive root into whatsapp/, telegram/, files/ and web/; a chat whose platform nothing settles into chat/, until --exports, --platform or a recorded platform settles it (no LLM calls, no IMAP)",
        run_nest,
        aliases=("nest-mail",),
    ),
    Command(
        "upgrade",
        "Rewrite the JSON files of older units to what the pipeline writes now: a fetched page gets kind webpage, and analysis.json loses its empty fields (no LLM calls, no network)",
        run_upgrade,
    ),
    Command(
        "translate",
        "Translate Markdown exports to another language (not part of 'all')",
        run_translate,
    ),
    Command(
        "config",
        "Write a config.json with every setting at its default value",
        run_config,
    ),
    Command("stats", "Show attachment extraction statistics history", run_stats),
    Command(
        "secrets", "Manage the stored IMAP password in the macOS Keychain", run_secrets
    ),
)
COMMANDS_BY_NAME: dict[str, Command] = {
    spelling: cmd for cmd in COMMANDS for spelling in (cmd.name, *cmd.aliases)
}

# The only commands that do not operate on a mailbox directory: 'config' writes
# a settings file and 'secrets' talks to the Keychain. Everything else takes
# --dir and -v, and build_parser derives that by excluding these rather than by
# listing the ones that do - see the note there.
_NO_MAILBOX_COMMANDS = frozenset({"config", "secrets"})


def build_parser() -> argparse.ArgumentParser:
    """The full CLI parser: every command carries only the flags it uses.

    Split out of ``main`` so the wiring is testable. It was not, and
    ``convert --only`` shipped existing on ``run_extraction`` and on the
    standalone entry point while failing on ``corpus convert`` with
    "unrecognized arguments" - a gap no test could reach.
    """
    parser = argparse.ArgumentParser(
        prog="corpus",
        description="corpus: build a searchable, provenance-carrying archive of correspondence and documents",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Run 'corpus <command> --help' for a command's own options.\n"
            "\n"
            "import-imap, import-url, convert, summarize, translate and relate cost network, disk\n"
            "or local inference. --remote sends correspondence off this\n"
            "machine for that run only; it is not a default and will not stick.\n"
            "annotate writes annotations.json with no model calls.\n"
            "correct writes corrections.json with no model calls; render and index show them.\n"
            "refile UNIT --register knowledge files a unit that was imported as a letter.\n"
            "upgrade rewrites unit_metadata.json and analysis.json of older units (try --dry-run first).\n"
            "render, report, reverify, threads, index, query, people, serve, refile, dedupe, reorganize,\n"
            "nest, control, stats and config read what is already there and make no model\n"
            "calls. people --draft writes people.json stubs to revise; people --counts and\n"
            "--ignore-below trim junk stubs. serve is loopback-only (queue, list, query, redo).\n"
            "Redo convert/summarize on a listed unit is convert --unit / summarize --unit --force.\n"
            "File as knowledge on an open unit is refile.\n"
            "query --save writes queries.json. reorganize and nest\n"
            "also move unit folders and rewrite derived state; every import refuses\n"
            "until nest (formerly nest-mail) has nothing left to move.\n"
            "budget makes exactly one short call, to measure this machine's speed."
        ),
    )
    subparsers = parser.add_subparsers(
        dest="command", metavar="<command>", required=True
    )
    # Keyed on the real name only: an alias shares the parser object, so
    # everything below wires one command once whatever it used to be called.
    sub = {
        cmd.name: subparsers.add_parser(
            cmd.name,
            aliases=cmd.aliases,
            help=cmd.help,
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
        for cmd in COMMANDS
    }

    # Derived by exclusion, not by listing. The allow-list this replaces was a
    # hand-maintained tuple, so every new command silently shipped without
    # --dir and -v until someone tried them - the same way --only shipped
    # unwired (918a20b). These two commands genuinely have no mailbox to point
    # at; everything else does, including whatever gets added next.
    for name in (cmd.name for cmd in COMMANDS if cmd.name not in _NO_MAILBOX_COMMANDS):
        _add_output_dir(sub[name])
        _add_verbose(sub[name])

    for name, wire in _COMMAND_OPTIONS.items():
        wire(sub[name])

    return parser


def main() -> None:
    args = build_parser().parse_args()

    migrate_plaintext_password(DEFAULT_CONFIG_FILE)
    settings = resolve_or_exit(overrides=build_overrides(args))
    COMMANDS_BY_NAME[args.command].run(settings, args)


if __name__ == "__main__":
    main()
