import argparse
from dataclasses import dataclass
from getpass import getpass
import json
from pathlib import Path
from typing import Callable

from email_to_disk.analysis.report import run_report
from email_to_disk.index.build import run_index
from email_to_disk.index import form_hits
from email_to_disk.index.adjudicate import run_relate
from email_to_disk.index.query import run_query
from email_to_disk.index.people_draft import run_people
from email_to_disk.serve import run_serve
from email_to_disk.acquire.process import process_new_units
from email_to_disk.convert import print_stats_summary, run_extraction
from email_to_disk.convert.driver import (
    add_edit_options,
    edit_option_refusal,
    mark_hand_edited,
)
from email_to_disk.convert.registry import default_registry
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
from email_to_disk.archive.annotations import OUTCOMES as ANNOTATION_OUTCOMES
from email_to_disk.archive.refile import run_refile
from email_to_disk.archive.storage import (
    ArchiveStorage,
    BODY_FILENAME,
    atomic_write_text,
)
from email_to_disk.archive.units import REGISTERS
from email_to_disk.analysis.schema import VerificationGrade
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
    add_arguments as add_correct_arguments,
    run_correct,
)
from email_to_disk.analysis.explain import MAX_EXPLAIN, explain_mailbox
from email_to_disk.diag import report_diag
from email_to_disk.llm.budget import report_budget
from email_to_disk.llm.factory import PROVIDER_REGISTRY
from email_to_disk.archive import control
from email_to_disk.acquire.duplicates import dedupe_mailbox
from email_to_disk.analysis.translator import translate_markdown_exports


def export_emails(settings: PipelineSettings) -> None:
    """`import-imap`'s export, imported when it runs so other commands do not load imaplib (L9)."""
    from email_to_disk.acquire.mail_exporter import export_emails as run

    run(settings)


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
    """Copy one https:// page (and its document links) into the archive as one unit.

    The fourth acquisition command beside `import-imap`, `import-files` and
    `import-chat`. Explicit GET: never a crawl, never a config default.
    """
    from email_to_disk.acquire.import_url import (
        MAX_ATTACHMENTS,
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
            max_attachments=int(
                (getattr(args, "max_attachments", None) if args is not None else None)
                or MAX_ATTACHMENTS
            ),
            login=login,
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

    The migration half of [feature 14](../../docs/features/14-scale-sqlite-state-and-sharding.md):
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


# Option groups, and which commands actually use each one.
#
# Every command used to advertise every flag, because one shared parent parser
# was attached to all of them. That made `threads -h` list --model, --num-ctx,
# --temperature, --seed, --ocr-lang, --strategy, --min-confidence, --inplace
# and --retry-failed - nine options with no effect on it - and buried the three
# that do. Help output that lies about what a command accepts is worse than
# terse help: it is the CLI's own documentation, and a reader has no way to
# tell the working flags from the decorative ones.
#
# All flags still default to None so an unset one never clobbers config.json
# (see settings.build_overrides), and build_overrides skips attributes that are
# absent entirely - which is what makes per-command option sets safe.


def _add_output_dir(parser: argparse.ArgumentParser) -> None:
    # ``--dir`` is the former spelling and keeps working; the dest stays `dir`
    # so CLI_ARG_MAPPING and every caller reading args.dir are untouched.
    parser.add_argument(
        "--archive-dir",
        "--dir",
        dest="dir",
        type=str,
        default=None,
        help="The archive this pipeline owns: where units are written and analysed",
    )


def _add_verbose(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        default=None,
        help="Show detailed output, including every failed attachment by its path inside the archive",
    )


def _add_force(parser: argparse.ArgumentParser, what: str) -> None:
    parser.add_argument(
        "--force",
        action="store_true",
        default=None,
        help=f"Force overwrite existing {what}",
    )


def _add_llm_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--model", type=str, default=None, help="LLM model (default: gemma4:12b)"
    )
    parser.add_argument(
        "--host",
        type=str,
        default=None,
        help=(
            "LLM server URL (default: http://localhost:11434). "
            "With --remote openai and this unset, https://api.openai.com/v1"
        ),
    )
    parser.add_argument(
        "--remote",
        type=str,
        default=None,
        metavar="PROVIDER",
        choices=sorted(PROVIDER_REGISTRY),
        help=(
            "Use this provider off-machine for THIS run only. Never a default, never "
            "stored. Correspondence will leave the machine; every analysis.json records "
            "that. Not a fallback if the local model fails. Scope it: --archive-dir for "
            "one folder, --only-kind for units holding a given kind, --only-repair for "
            "the quality tail. Combine with --model "
            "(and --host for an OpenAI-compatible endpoint that is not api.openai.com)"
        ),
    )
    parser.add_argument(
        "--num-ctx",
        type=str,
        default=None,
        help="Model context window; accepts 32768 or the shorthand '32k'",
    )
    parser.add_argument(
        "--temperature",
        type=float,
        default=None,
        help=(
            "Sampling temperature; 0.0 is deterministic and is the default so "
            "re-runs reproduce the same analysis.json"
        ),
    )
    parser.add_argument(
        "--num-predict",
        type=str,
        default=None,
        help=(
            "Cap on generated tokens per call; accepts 4096 or the shorthand '4k'. "
            "Both the truncation error and --explain's incomplete-trace warning point "
            "here, so it needs to be reachable without editing config.json"
        ),
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=None,
        metavar="SECONDS",
        help=(
            "How long to wait for one generation (default: 600). Raise this whenever "
            "you raise --num-predict: a bigger token budget the clock cannot cover just "
            "moves the failure from truncation to timeout"
        ),
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Sampling seed for reproducible runs (default: 0)",
    )


def _add_analysis_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--strategy",
        type=str,
        choices=["structured", "prose"],
        default=None,
        help="Analysis strategy: typed records (default) or the original free prose",
    )
    parser.add_argument(
        "--debug-payloads",
        action="store_true",
        default=None,
        help=(
            "Print one line per model request: the calling method (and which tier of "
            "the structured fallback ladder) plus every non-content field. Message "
            "bodies are reduced to character counts and never printed"
        ),
    )
    parser.add_argument(
        "--prompt-dir",
        type=str,
        default=None,
        metavar="DIR",
        help=(
            "Directory of prompt files that override the packaged ones (currently "
            "structured_system.md). Lets a prompt variant be tried against a real "
            "archive without editing the repo; combine with --explain to read what "
            "the model makes of it"
        ),
    )
    parser.add_argument(
        "--min-confidence",
        type=float,
        default=None,
        help=(
            "Flag EVENTS the model scored below this confidence (default: 0.0, off). "
            "Events only - action items carry no confidence. Nothing is dropped: "
            "flagged records are stored and filtered at render time"
        ),
    )


def _add_translation_selection(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--files",
        nargs="+",
        default=None,
        help="Explicit list of concrete Markdown file paths to translate",
    )
    parser.add_argument(
        "--patterns",
        nargs="+",
        default=None,
        help="Inclusion glob patterns (e.g. 'summary.md' 'invoice*.md')",
    )
    parser.add_argument(
        "--exclude-patterns",
        nargs="+",
        default=None,
        help="Exclusion glob patterns (e.g. 'MASTER_TIMELINE.md' '*_German.md')",
    )
    parser.add_argument(
        "--from-lang", type=str, default=None, help="Source language (default: English)"
    )
    parser.add_argument(
        "--to-lang", type=str, default=None, help="Target language (default: German)"
    )
    parser.add_argument(
        "--inplace",
        action="store_true",
        default=None,
        help="Deprecated and ignored: translations are always written to a new file",
    )


def _add_process_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--process",
        action="store_true",
        default=False,
        help=(
            "After this import, convert and summarize only the units this run "
            "wrote. The rest of the archive is not walked. Combine with "
            "--knowledge so summarize does not call the model. Refused with "
            "--dry-run (nothing was written)"
        ),
    )


def _add_unit_restriction(
    parser: argparse.ArgumentParser, *, explain: bool = False
) -> None:
    traced = (
        ". With --explain N it names the units traced instead: exactly these, "
        "in the order given, at most N"
        if explain
        else ""
    )
    parser.add_argument(
        "--unit",
        dest="only_units",
        action="append",
        default=None,
        metavar="PATH",
        help=(
            "Only this unit (folder name or archive-relative path). Repeatable. "
            "A restriction like --only-kind: it narrows which folders may be "
            "touched, and does not change what counts as stale. Combine with "
            "--force to re-run convert or summarize on just those folders. "
            "A missing folder is a refusal; the rest of the archive is not walked"
            f"{traced}"
        ),
    )


def _add_show_output(
    parser: argparse.ArgumentParser,
    *,
    explain: bool = False,
    on_import: bool = False,
    knowledge: bool = False,
) -> None:
    if on_import:
        refused = (
            "without --process, and with --knowledge"
            if knowledge
            else "without --process"
        )
        scope = (
            "With --process: print what the model returned after each call, as "
            f"summarize --show-output does. Refused {refused}, because then this "
            "import calls no model. "
        )
    else:
        scope = (
            "Print what the model returned after each call: its reasoning first when "
            "the backend sent that separately, then the response text it parsed, "
            "unclipped. "
        )
        if explain:
            scope += (
                "With --explain, the reasoning and answer each trace captures, as "
                "EXPLAIN.json records them. "
            )
    parser.add_argument(
        "--show-output",
        dest="show_output",
        action="store_true",
        default=None,
        help=(
            f"{scope}That text is derived from your correspondence: it goes to this "
            "terminal and into any log kept of the run, and this flag writes none of "
            "it to a file. This run only - config.json and the environment cannot "
            "turn it on"
        ),
    )


def _add_extraction_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--ocr-lang",
        type=str,
        default=None,
        help="Tesseract OCR language codes (default: deu+eng)",
    )
    parser.add_argument(
        "--asr-engine",
        type=str,
        default=None,
        metavar="NAME",
        help=(
            "Speech engine that transcribes audio attachments, on this machine "
            "(default: whisper.cpp). With --force --only opus,ogg,m4a it redoes "
            "existing transcripts"
        ),
    )
    parser.add_argument(
        "--asr-model",
        type=str,
        default=None,
        metavar="PATH|hf:ORG/NAME/FILE",
        help=(
            "Speech model file, or hf:ORG/NAME/FILE from the local Hugging Face "
            "cache, for this run (default: extraction.asr_model in "
            "config.json; with neither, audio is not transcribed)"
        ),
    )
    parser.add_argument(
        "--asr-lang",
        type=str,
        default=None,
        metavar="CODE",
        help="Language of the audio, e.g. de, or 'auto' to detect it (default: auto)",
    )
    parser.add_argument(
        "--retry-failed",
        action="store_true",
        default=None,
        help="Retry only failed or unconverted attachments",
    )
    parser.add_argument(
        "--workers",
        type=str,
        default=None,
        metavar="N",
        help=(
            "Convert this many attachments concurrently, or 'auto' (default: 1). "
            "Worth raising for a scan-heavy archive - measured 1.8x faster over "
            "OCR work at 4 workers, but ~25%% SLOWER over text-layer attachments"
        ),
    )
    parser.add_argument(
        "--only",
        nargs="+",
        default=None,
        metavar="SUFFIX",
        help=(
            "Only process these file suffixes, e.g. --only pdf, or --only png jpg "
            "(default: every registered format). Accepts 'pdf' or '.pdf'"
        ),
    )


def _add_json(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--json",
        action="store_true",
        default=False,
        help="Emit as machine-readable JSON instead of plain text",
    )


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
        "Step 1 (alternative): copy a WhatsApp or Telegram export in, one unit per burst",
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
            "or local inference. --remote PROVIDER sends correspondence off this\n"
            "machine for that run only; it is not a default and will not stick.\n"
            "annotate writes annotations.json with no model calls.\n"
            "correct writes corrections.json with no model calls; render and index show them.\n"
            "refile UNIT --register knowledge files a unit that was imported as a letter.\n"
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

    # all: runs import-imap -> convert -> summarize, so it takes their options.
    _add_llm_options(sub["all"])
    _add_analysis_options(sub["all"])
    _add_extraction_options(sub["all"])
    _add_unit_restriction(sub["all"])
    _add_force(sub["all"], "conversions and analyses")
    _add_show_output(sub["all"])

    _add_force(
        sub["import-imap"], "acquisitions (re-download messages already on disk)"
    )
    _add_llm_options(sub["import-imap"])
    _add_process_option(sub["import-imap"])
    _add_show_output(sub["import-imap"], on_import=True)

    _add_extraction_options(sub["convert"])
    _add_unit_restriction(sub["convert"])
    _add_force(
        sub["convert"],
        "sidecars (re-extract attachments already converted; a hand-edited "
        "sidecar is kept unless --discard-edits)",
    )
    add_edit_options(sub["convert"])

    _add_llm_options(sub["summarize"])
    _add_analysis_options(sub["summarize"])
    _add_force(sub["summarize"], "analyses (re-run the model over every message)")
    sub["summarize"].add_argument(
        "--redo-before",
        type=str,
        default=None,
        metavar="ISO8601",
        help=(
            "Re-analyse messages whose stored analysis was generated before this "
            "instant (e.g. 2026-08-11T17:00), reusing the rest. Resumes an "
            "interrupted --force run without redoing what it already did"
        ),
    )
    sub["summarize"].add_argument(
        "--redo-changed-sources",
        action="store_true",
        default=False,
        help=(
            "Re-analyse messages whose extracted text has changed since their "
            "analysis was made, and reuse the rest. Use after a `convert` that "
            "improved extraction, so only the affected messages cost inference"
        ),
    )
    sub["summarize"].add_argument(
        "--redo-changed-prompt",
        action="store_true",
        default=False,
        help=(
            "Re-analyse messages whose stored prompt_hash is not the hash of the "
            "question now in force - the prompt text and the extraction JSON "
            "schema, since both change what is asked. An analysis written before "
            "schema 5 records no prompt at all and counts as stale"
        ),
    )
    sub["summarize"].add_argument(
        "--redo-changed-model",
        action="store_true",
        default=False,
        help=(
            "Re-analyse messages whose stored model name is not the model now "
            "configured, and reuse the rest. Compares the name, so a re-pull under "
            "the same tag is not noticed"
        ),
    )
    sub["summarize"].add_argument(
        "--only-kind",
        dest="only_kinds",
        nargs="+",
        default=None,
        metavar="KIND",
        help=(
            "Re-analyse only units whose STORED analysis already holds a record "
            "of one of these kinds, and reuse every other analysis untouched. "
            "Narrows what --force applies to, so a prompt change aimed at one "
            "kind costs those units instead of the whole archive. Note the blind "
            "spot: selecting on prior kinds can show a kind turning into "
            "something else and can never show something else turning into it"
        ),
    )
    sub["summarize"].add_argument(
        "--only-repair",
        action="store_true",
        default=False,
        help=(
            "Re-analyse only units with no analysis, repeated records (bug 51), "
            "or a 100%% verification drop, and reuse every other analysis. A "
            "restriction like --only-kind, not a fifth staleness axis. Missing "
            "analyses run without --force; duplicates and total-drop units need "
            "--force. Does not re-run units that simply extracted zero events"
        ),
    )
    _add_unit_restriction(sub["summarize"], explain=True)
    sub["summarize"].add_argument(
        "--explain",
        type=int,
        default=None,
        metavar="N",
        help=(
            f"DIAGNOSTIC: trace the model's own reasoning over the first N units in "
            f"archive order (max {MAX_EXPLAIN}) - or, with --unit, over exactly the units "
            f"named, in the order given, at most N - and write EXPLAIN.json plus "
            f"EXPLAIN.md beside each unit, with a run report at the archive root, to see "
            f"whether a system-prompt rule is being read and weighed. Runs with the "
            f"schema grammar OFF, because the model does not deliberate under it, so this "
            f"explains the PROMPT and not a run. Writes no analysis.json, summary or "
            f"timeline. SLOW: measured at ~7 minutes for one short message, so start with 1"
        ),
    )
    _add_show_output(sub["summarize"], explain=True)

    sub["query"].add_argument(
        "--person",
        action="append",
        metavar="NAME|ADDRESS",
        help=(
            "Units where this person is mentioned, as sender, recipient or as an "
            "actor the model named. Resolves through people.json and the alias "
            "table; repeat to require several people in the same unit. "
            "--said-by, --said-to and --about select records instead"
        ),
    )
    sub["query"].add_argument(
        "--from",
        dest="sender",
        action="append",
        metavar="NAME|ADDRESS",
        help="Units sent by this person (header ground truth). Repeatable",
    )
    sub["query"].add_argument(
        "--to",
        dest="recipient",
        action="append",
        metavar="NAME|ADDRESS",
        help="Units sent to this person (header ground truth). Repeatable",
    )
    sub["query"].add_argument(
        "--said-by",
        dest="said_by",
        action="append",
        metavar="NAME|ADDRESS",
        help=(
            "Records this person said or signed, not units they took part in: "
            "the author of the text each record's quote lies in, so a reply's "
            "quoted history is its own author's. Resolves like --person; repeat "
            "to require several on the same record. Says how many records in "
            "scope name no speaker it could match"
        ),
    )
    sub["query"].add_argument(
        "--said-to",
        dest="said_to",
        action="append",
        metavar="NAME|ADDRESS",
        help=(
            "Records addressed to this person: the recipients of the text the "
            "quote lies in, a chat's reply target or its members, a letter's "
            "addressee. Repeatable"
        ),
    )
    sub["query"].add_argument(
        "--about",
        dest="about",
        action="append",
        metavar="NAME|ADDRESS",
        help=(
            "Records about this person: named exactly in the record's own quote, "
            "or named as mentioned in the document it cites. Repeatable"
        ),
    )
    sub["query"].add_argument(
        "--text",
        type=str,
        default=None,
        metavar="WORDS",
        help=(
            "Units holding these words in one row: a passage of any source file "
            "(body, attachment, transcript, imported file, page), a record's "
            "description or quote, or the unit's subject or gist. Bare words are "
            "ANDed, each as a prefix (Zahlung finds Zahlungen; a word under three "
            "letters is matched whole); a passage holding a word of three or more "
            "characters only inside a longer one (Zahlung in Mietzahlung) is found "
            'by a second pass and listed as "inside a longer word" (common function '
            'words such as der, und, the get no second pass); "quoted words" are an exact phrase; a '
            "token with digits or punctuation (1.840,00) is a phrase of its parts. "
            "AND, OR, NOT and NEAR are words. With --said-by, --said-to, "
            "--said-since or --said-until the row itself must satisfy them: that "
            "person said the text. Lexical, not semantic: a hit can be shown and checked"
        ),
    )
    sub["query"].add_argument(
        "--passages",
        type=int,
        default=None,
        metavar="N",
        help=(
            "With --text, show up to N matching passages in total under each unit, in "
            "file order, those inside a longer word after the others while room "
            "remains (default 3; 0 shows none). Not saved with --save"
        ),
    )
    sub["query"].add_argument(
        "--by-relevance",
        dest="by_relevance",
        action="store_true",
        default=False,
        help=(
            "With --text, order units by their best-matching passage (bm25) instead "
            "of newest first; units found only through a record or only inside a "
            "longer word follow, newest first. Not saved with --save"
        ),
    )
    sub["query"].add_argument(
        "--letters-only",
        dest="letters_only",
        action="store_true",
        default=False,
        help=(
            "With --text and a word list (search.word_list), also list the passages "
            "that hold the word inside a longer one by letters only (übersendet for "
            "ende); by default they are counted and the words named. Listed after the "
            "compound parts, within --passages. Not saved with --save"
        ),
    )
    sub["query"].add_argument(
        "--synonyms",
        dest="synonyms",
        action="store_true",
        default=False,
        help=(
            "With --text and a word list (search.word_list) in the OpenThesaurus format "
            "(one synonym set per line), also search each typed word's synonyms from "
            "that file, as whole words or their prefixes, and list those passages apart "
            "with the synonym named (Abrechnung for Rechnung). No sense is chosen: the "
            "synonyms of every set holding the word are used, at most 25 per word, "
            "and a note says what was cut. Nothing leaves this machine. Not saved with --save"
        ),
    )
    sub["query"].add_argument(
        "--forms",
        dest="forms",
        action="store_true",
        default=False,
        help=(
            "With --text and a word forms file (search.word_forms: one lemma<TAB>form pair "
            "per line, the UniMorph shape), also search the other forms of each typed word "
            "(zahlen: zahlte, gezahlt) and its lemma, as whole words, and list those "
            "passages apart with the form and its lemma named. A form with several lemmas "
            "expands to all of them. A form the index cannot tell from another word "
            "(zählte beside zahlte) is left out and named; "
            f"at most {form_hits.MAXIMUM_FORMS} per word, and a note "
            "says what was cut. Nothing leaves this machine. Not saved with --save"
        ),
    )
    sub["query"].add_argument(
        "--kind",
        dest="kinds",
        nargs="+",
        default=None,
        metavar="KIND",
        help="Only records of these kinds (deadline, request, payment, ...)",
    )
    sub["query"].add_argument(
        "--since",
        type=str,
        default=None,
        metavar="ISO",
        help="Records dated on or after this: the date a record is about (see --said-since)",
    )
    sub["query"].add_argument(
        "--until",
        type=str,
        default=None,
        metavar="ISO",
        help=(
            "Records dated on or before this; a partial date includes the "
            "period it names (--until 2024-12 keeps December)"
        ),
    )
    sub["query"].add_argument(
        "--said-since",
        dest="said_since",
        type=str,
        default=None,
        metavar="ISO",
        help=(
            "Records said on or after this: when the text holding the quote was "
            "written or sent, by its day, or its time to the second where the "
            "source states one (2024-03-12T14:41:30), in the declared time zone. "
            "A record nothing dates cannot match, and is counted"
        ),
    )
    sub["query"].add_argument(
        "--said-until",
        dest="said_until",
        type=str,
        default=None,
        metavar="ISO",
        help=(
            "Records said on or before this; a partial date includes the period "
            "it names (--said-until 2024-12 keeps December)"
        ),
    )
    sub["query"].add_argument(
        "--source-kind",
        dest="source_kinds",
        nargs="+",
        default=None,
        choices=["mail", "document", "chat"],
        help="Only units acquired this way",
    )
    sub["query"].add_argument(
        "--register",
        dest="registers",
        nargs="+",
        default=None,
        choices=["correspondence", "knowledge"],
        help="Only units filed this way (default: both)",
    )
    sub["query"].add_argument(
        "--date-check",
        dest="date_checks",
        nargs="+",
        default=None,
        choices=["confirmed", "contradicted", "absent", "unchecked"],
        help=(
            "Only records whose quote confirms, contradicts or holds no date for "
            "the record's date, or that were never checked. A contradicted date "
            "files the record as undated"
        ),
    )
    sub["query"].add_argument(
        "--verified-only",
        action="store_true",
        default=False,
        help=(
            "Exclude records whose quote did not verify. Off by default: a "
            "search reports what is present, and hiding records makes the "
            "corpus look emptier than it is"
        ),
    )
    sub["query"].add_argument(
        "--with-quoted-copies",
        dest="with_quoted_copies",
        action="store_true",
        default=False,
        help=(
            "Also list records read from a reply's quoted history whose original "
            "message is in the archive, records read from an attachment that an "
            "earlier message carried with the same bytes, and, with --text, passages of quoted history "
            "whose original is. Both are hidden by default and counted apart, "
            "records and passages: the original is listed where it was said"
        ),
    )
    sub["query"].add_argument(
        "--include-hidden",
        dest="include_hidden",
        action="store_true",
        default=False,
        help=(
            "Also list records a correction hid (corpus correct --hide), marked. "
            "Left out by default, and counted"
        ),
    )
    sub["query"].add_argument(
        "--corrections",
        action="store_true",
        default=False,
        help=(
            "List every correction in the archive and what became of it at the last "
            "index: applied, agrees, changed, ambiguous, dangling or withdrawn"
        ),
    )
    _add_llm_options(sub["relate"])
    sub["relate"].add_argument(
        "--limit",
        type=int,
        default=50,
        metavar="N",
        help=(
            "Ask about at most N undecided candidates (0 for all). Decided pairs "
            "are stored in relations.json and never re-asked, so a run that stops "
            "early costs nothing next time"
        ),
    )

    sub["query"].add_argument(
        "--unanswered",
        action="store_true",
        default=False,
        help=(
            "Obligations with nothing after them: a request, commitment, deadline "
            "or payment that no later record answers. Defaults to verified records "
            "only - an unconfirmed quote must not invent a silence. Reports what "
            "it is computed against - units with no analysis, incomplete threads, "
            "and how much of the person model the candidate tier cannot reach"
        ),
    )
    sub["query"].add_argument(
        "--says-attached",
        dest="says_attached",
        action="store_true",
        default=False,
        help=(
            "Units whose body or subject claims an attachment while acquisition "
            "recorded none. A lexical comparison of two recorded facts, not a model "
            "call. Units that recorded no attachments list at all cannot answer the "
            "question and are excluded, and counted"
        ),
    )
    sub["query"].add_argument(
        "--unresolved-people",
        dest="unresolved_people",
        action="store_true",
        default=False,
        help=(
            "List the mention strings the person model could not reach - unknown or "
            "ambiguous - with a count and a reason, so an unreachable number can be "
            "read as merge-shaped or not. A string naming an organisation or a role "
            "(`shared`) is counted and excluded. Writes nothing: draft with `people --draft`"
        ),
    )
    sub["query"].add_argument(
        "--grade",
        choices=[g.value for g in VerificationGrade],
        default=None,
        help=(
            "Weakest verification grade an unanswered finding may rest on "
            "(default: verified). Only applies with --unanswered. "
            "Lowering it trades precision for recall"
        ),
    )
    sub["query"].add_argument(
        "--as-of",
        type=str,
        default=None,
        metavar="YYYY[-MM[-DD]]",
        help=(
            "With --unanswered, also mark obligations already past this date. "
            "Like --since and --until, any other form is refused"
        ),
    )
    sub["query"].add_argument(
        "--limit",
        type=int,
        default=25,
        metavar="N",
        help="Show at most N units (default 25)",
    )
    sub["query"].add_argument(
        "--offset",
        type=int,
        default=0,
        metavar="N",
        help="Skip the first N matched units (default 0); with --limit, pages the result",
    )
    sub["query"].add_argument(
        "--save",
        dest="save_as",
        default=None,
        metavar="NAME",
        help=(
            "Write this question to queries.json under NAME (lowercase letters, "
            "digits, hyphens) and still run it"
        ),
    )
    sub["query"].add_argument(
        "--load",
        dest="load_name",
        default=None,
        metavar="NAME",
        help="Run a question previously stored with --save. Other filters are refused",
    )
    sub["query"].add_argument(
        "--list",
        dest="list_saved",
        action="store_true",
        default=False,
        help="List saved query names from queries.json and stop",
    )
    _add_json(sub["query"])

    sub["people"].add_argument(
        "--draft",
        action="store_true",
        default=False,
        help=(
            "Write people.json from unresolved mention strings. Unknown names "
            "become stubs you revise; ambiguous names go to review and are not "
            "merged. Shared organisation/role names are omitted"
        ),
    )
    sub["people"].add_argument(
        "--add",
        action="store_true",
        default=False,
        help="Append new unknown stubs to an existing people.json (keep your edits)",
    )
    sub["people"].add_argument(
        "--force",
        dest="replace",
        action="store_true",
        default=False,
        help="Replace the people list from a fresh draft; keep the ignore list",
    )
    sub["people"].add_argument(
        "--min-mentions",
        dest="min_mentions",
        type=int,
        default=2,
        metavar="N",
        help="Skip unknown strings seen fewer than N times (default 2)",
    )
    sub["people"].add_argument(
        "--counts",
        action="store_true",
        default=False,
        help=(
            "Print how the current people.json stubs sit against mention counts, "
            "so --ignore-below has a number. Writes nothing"
        ),
    )
    sub["people"].add_argument(
        "--ignore-below",
        dest="ignore_below",
        type=int,
        default=None,
        metavar="N",
        help=(
            "Move unedited stubs (and review rows) with fewer than N mentions into "
            "ignore. Counts include names this index already resolved. Rows with "
            "extra aliases or an address stay"
        ),
    )
    sub["serve"].add_argument(
        "--bind",
        dest="bind_host",
        default="127.0.0.1",
        metavar="HOST",
        help="Listen address (default 127.0.0.1). Any non-loopback address is refused",
    )
    sub["serve"].add_argument(
        "--port",
        dest="bind_port",
        type=int,
        default=8765,
        metavar="N",
        help="Listen port (default 8765)",
    )

    sub["refile"].add_argument(
        "unit",
        nargs="?",
        default="",
        help="Unit folder name, or an archive-relative path when the name is not unique",
    )
    sub["refile"].add_argument(
        "--register",
        choices=REGISTERS,
        default=None,
        help="knowledge (handbook; summarize without a model) or correspondence (letter; queued on Redo)",
    )

    add_correct_arguments(sub["correct"])

    sub["annotate"].add_argument(
        "unit",
        nargs="?",
        default="",
        help="Unit folder name, or an archive-relative path when the name is not unique",
    )
    sub["annotate"].add_argument(
        "--file",
        dest="source_file",
        default=BODY_FILENAME,
        metavar="NAME",
        help=f"Source filename inside the unit (default: {BODY_FILENAME})",
    )
    sub["annotate"].add_argument(
        "--quote",
        dest="quote",
        default=None,
        help="Verbatim span the note attaches to",
    )
    sub["annotate"].add_argument(
        "--note",
        dest="note",
        default=None,
        help="What was resolved off-channel",
    )
    sub["annotate"].add_argument(
        "--on",
        dest="on",
        default=None,
        metavar="ISO",
        help="Date of the off-channel resolution: YYYY, YYYY-MM or YYYY-MM-DD. "
        "With --outcome and no --note, picks which note to set",
    )
    sub["annotate"].add_argument(
        "--outcome",
        dest="outcome",
        choices=ANNOTATION_OUTCOMES,
        default=None,
        help="How it ended. A note closes its obligation only when it says. "
        "Without --note, sets it on the note already against --quote",
    )
    sub["annotate"].add_argument(
        "--medium",
        dest="medium",
        default="phone",
        help="How it was resolved (phone, meeting, letter, in-person; stored as given)",
    )
    sub["annotate"].add_argument(
        "--with",
        dest="with_people",
        action="append",
        metavar="NAME",
        help="Someone who took part. Repeatable",
    )

    sub["render"].add_argument(
        "--kinds",
        nargs="+",
        default=None,
        help="Only include these event kinds in the timeline (e.g. payment deadline)",
    )
    sub["render"].add_argument(
        "--include-unverified",
        action="store_false",
        dest="drop_unverified",
        default=None,
        help="Show records whose quote could not be found in the cited source",
    )

    sub["import-files"].add_argument(
        "--from",
        dest="source",
        metavar="DIR",
        help="Directory to import. One subdirectory is one unit; a loose file is its own unit",
    )
    sub["import-files"].add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        help="Print the units that would be created and write nothing",
    )
    sub["import-files"].add_argument(
        "--max-files",
        type=int,
        default=None,
        metavar="N",
        help=(
            "Accept a subdirectory holding up to N files as one unit "
            "(default 200; above it the directory is refused, never re-split)"
        ),
    )
    sub["import-files"].add_argument(
        "--knowledge",
        action="store_true",
        default=False,
        help=(
            "File these units as knowledge: convert still runs, summarize skips "
            "obligation extraction and does not call the model"
        ),
    )
    _add_llm_options(sub["import-files"])
    _add_process_option(sub["import-files"])
    _add_show_output(sub["import-files"], on_import=True, knowledge=True)

    sub["import-chat"].add_argument(
        "--from",
        dest="source",
        metavar="PATH",
        help="A WhatsApp _chat.txt, or a Telegram export directory of messages*.html",
    )
    sub["import-chat"].add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        help=(
            "Print the segments that would be created (with --reparse, what the "
            "re-parse would do to each burst) and write nothing"
        ),
    )
    sub["import-chat"].add_argument(
        "--overlap",
        type=int,
        default=None,
        metavar="N",
        help=(
            "Messages of the previous segment to carry in as context, so a "
            "reference backwards stays readable (default 3; 0 disables)"
        ),
    )
    sub["import-chat"].add_argument(
        "--refresh",
        action="store_true",
        default=False,
        help=(
            "Rewrite, in place, the bursts already imported from this conversation "
            "whose messages now read differently (a plain import leaves them as "
            "they are and counts them). Refused when the export cannot be shown to "
            "be the same conversation. Analyses are kept, and 'summarize "
            "--redo-changed-sources' re-runs the ones whose body actually moved"
        ),
    )
    sub["import-chat"].add_argument(
        "--reparse",
        action="store_true",
        default=False,
        help=(
            "With --refresh: replace what was imported from this conversation with "
            "this parse, after a parser change or a --zone correction. Prints both "
            "fingerprints and what happens to each burst, rewrites matching bursts "
            "in place, moves bursts this parse no longer has aside (analysis "
            "included, nothing deleted) and records the new fingerprint. Add "
            "--dry-run to see the plan only"
        ),
    )
    sub["import-chat"].add_argument(
        "--zone",
        default=None,
        metavar="ZONE",
        help=(
            "The time zone the exporting phone's clock showed, for an export made "
            "outside the archive's time_zone (an IANA name such as "
            "America/New_York). Times are read in it and still written and filed "
            "in time_zone. Not remembered: give it for each import of that export"
        ),
    )
    sub["import-chat"].add_argument(
        "--date-order",
        choices=["dmy", "mdy"],
        default=None,
        help=(
            "Day/month order of a WhatsApp export whose slash dates never show "
            "it (no day above 12): dmy reads 1/3/24 as 1 March, mdy as "
            "January 3. Without it such a file is refused. A file that shows "
            "its own order is read that way, and refused if this contradicts "
            "it; dotted, dashed and ISO dates are not affected"
        ),
    )
    sub["import-chat"].add_argument(
        "--backfill-fingerprints",
        action="store_true",
        default=False,
        help=(
            "Stamp conversation_fingerprint from stored chat bodies so a later "
            "--refresh can prove sameness. Writes metadata only. No export, no "
            "body rewrite, no model"
        ),
    )
    sub["import-chat"].add_argument(
        "--backfill-media-lines",
        action="store_true",
        default=False,
        help=(
            "Record which line carried each file of chat units imported before "
            "media_lines existed, from the stored bodies (WhatsApp; a Telegram "
            "unit needs --refresh with its export). Writes metadata only. No "
            "export, no body rewrite, no model"
        ),
    )
    _add_llm_options(sub["import-chat"])
    _add_process_option(sub["import-chat"])
    _add_show_output(sub["import-chat"], on_import=True)

    sub["import-url"].add_argument(
        "url",
        nargs="?",
        default="",
        help="https:// page to copy in as one unit (document links on that page come with it)",
    )
    sub["import-url"].add_argument(
        "--knowledge",
        action="store_true",
        default=False,
        help=(
            "File this unit as knowledge: convert still runs, summarize skips "
            "obligation extraction and does not call the model"
        ),
    )
    sub["import-url"].add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        help="Fetch and print what would be copied, write nothing",
    )
    sub["import-url"].add_argument(
        "--max-attachments",
        type=int,
        default=None,
        metavar="N",
        help="Fetch at most N document links from the page (default 20)",
    )
    # Login, decided 13 and 17 November (DECISIONS.md -> Next, module 7). No
    # option takes a secret: argv is visible to every process on the machine.
    sub["import-url"].add_argument(
        "--cookies",
        default=None,
        metavar="FILE",
        help=(
            "Log in with a browser's cookie export (Netscape cookies.txt). Only the "
            "cookies for the typed URL's origin are sent, and only to that origin. "
            "The file is read, never written"
        ),
    )
    sub["import-url"].add_argument(
        "--user",
        default=None,
        metavar="NAME",
        help=(
            "Log in with HTTP Basic authorization as NAME. The password comes from "
            "IMPORT_URL_PASSWORD if set, otherwise from a prompt that does not echo; "
            "never from the command line, the URL or config.json"
        ),
    )
    sub["import-url"].add_argument(
        "--header",
        default=None,
        metavar="NAME",
        help=(
            "Send one request header, e.g. Authorization. Its value comes from "
            "IMPORT_URL_HEADER_VALUE if set, otherwise from a prompt that does not "
            "echo. The three login options combine. Whatever they send goes to the "
            "typed origin (scheme, host, port) only: a link or redirect to another "
            "origin gets none of it, and it is never stored or printed"
        ),
    )
    _add_llm_options(sub["import-url"])
    _add_process_option(sub["import-url"])
    _add_show_output(sub["import-url"], on_import=True, knowledge=True)

    _add_json(sub["report"])

    _add_json(sub["threads"])

    # The LLM options are the whole point here: a planner exists to be asked
    # "what if num_predict were 8k", and answering that must not require
    # editing config.json first.
    group = sub["control"].add_mutually_exclusive_group()
    group.add_argument(
        "--pause", action="store_true", help="Pause after the current message"
    )
    group.add_argument("--resume", action="store_true", help="Resume a paused run")
    group.add_argument(
        "--stop",
        action="store_true",
        help="Stop cleanly after the current message, writing the timeline",
    )
    group.add_argument(
        "--clear",
        action="store_true",
        help="Delete the control file (a run with no control file simply runs)",
    )
    sub["control"].add_argument(
        "--unload",
        action="store_true",
        help=(
            "Ask the server to release the model's memory. Pausing frees the GPU but "
            "not the 5-10 GB the weights hold; this is the other half. Combines with "
            "--pause, which should land first"
        ),
    )
    sub["control"].add_argument(
        "--note",
        type=str,
        default=None,
        help="Why, shown to whoever finds the run paused",
    )

    _add_llm_options(sub["budget"])
    _add_analysis_options(sub["budget"])
    sub["budget"].add_argument(
        "--no-measure",
        action="store_true",
        default=False,
        help=(
            "Skip the throughput probe. Without a measured tokens/second the "
            "timeout check and the wall-clock estimate cannot be made"
        ),
    )

    sub["diag"].add_argument(
        "--log",
        metavar="PATH",
        default=None,
        help=(
            "Digest this model-server log instead of searching the usual "
            "locations. The log is summarised as distributions, never copied"
        ),
    )
    sub["diag"].add_argument(
        "--echo",
        action="store_true",
        default=False,
        help="Print the whole bundle as well as writing it",
    )

    sub["dedupe"].add_argument(
        "--apply",
        action="store_true",
        default=False,
        help=(
            "Actually move the redundant folders into a hidden .superseded- directory. "
            "Without this the command only reports. Nothing is ever deleted, and a pair "
            "sharing a Message-ID but not a body is always left alone"
        ),
    )

    sub["reorganize"].add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        help=(
            "Print the folder moves this would make and write nothing at all - "
            "no moves, no acquisition state, no index, no render"
        ),
    )
    sub["reorganize"].add_argument(
        "--keep-layout",
        action="store_true",
        default=False,
        help=(
            "Leave every folder where it is and only rebuild the acquisition "
            "state from the tree. For an archive whose database was lost: no "
            "path changed, so relations, the index and the timeline are untouched"
        ),
    )

    sub["nest"].add_argument(
        "--dry-run",
        action="store_true",
        default=False,
        help=(
            "Print which mail units would move into their <account>/<folder>/ "
            "directory, which chat, file and web units would move into which tree, "
            "what chat/ would hold and why, which units would get their platform "
            "recorded, and what nest names without moving, and write nothing"
        ),
    )
    sub["nest"].add_argument(
        "--exports",
        default=None,
        metavar="DIR",
        help=(
            "A directory holding original WhatsApp and Telegram exports (unzipped), "
            "side by side, at most 4 directories below DIR; deeper folders are not "
            "entered, and the report counts them. Telegram is read from its HTML export "
            "(messages.html); a JSON export (result.json) is counted, not read. "
            "Each export settles the platform of the conversation whose fingerprint "
            "it has - never one that only shares its name. Read only: no symlink is "
            "followed, nothing under DIR is written, a ZIP is not opened"
        ),
    )
    sub["nest"].add_argument(
        "--date-order",
        choices=["dmy", "mdy"],
        default=None,
        help=(
            "Day/month order of a WhatsApp export under --exports whose slash dates "
            "never show it, as import-chat takes it. Without it such an export is "
            "skipped, and named; with it, an export whose dates show the other order "
            "is skipped, and named. Run without it, then with dmy, then with mdy"
        ),
    )
    sub["nest"].add_argument(
        "--platform",
        action="append",
        default=None,
        metavar="NAME=PLATFORM",
        help=(
            "Settle the unsettled conversation called NAME (at the archive root or "
            "under chat/) as whatsapp or telegram, over whatever its evidence says. "
            "Repeatable. When two conversations share NAME, nest lists each with an "
            "id and NAME#<id>=PLATFORM picks one"
        ),
    )

    _add_translation_selection(sub["translate"])
    _add_llm_options(sub["translate"])
    _add_force(sub["translate"], "translations")

    sub["config"].add_argument(
        "--out",
        type=str,
        default=None,
        metavar="PATH",
        help=f"Where to write the config (default: {DEFAULT_CONFIG_FILE})",
    )
    _add_force(sub["config"], "config file (your current settings would be lost)")

    sub["secrets"].add_argument(
        "--set",
        action="store_true",
        help="Set/replace the stored IMAP password (you'll only be prompted for the password value)",
    )
    sub["secrets"].add_argument(
        "--clear",
        action="store_true",
        help="Remove the stored IMAP password from the Keychain",
    )

    return parser


def main() -> None:
    args = build_parser().parse_args()

    migrate_plaintext_password(DEFAULT_CONFIG_FILE)
    settings = resolve_or_exit(overrides=build_overrides(args))
    COMMANDS_BY_NAME[args.command].run(settings, args)


if __name__ == "__main__":
    main()
