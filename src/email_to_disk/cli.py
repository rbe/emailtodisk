import argparse
from dataclasses import dataclass
from getpass import getpass
import json
from pathlib import Path
from typing import Callable

from email_to_disk.analysis.report import run_report
from email_to_disk.mail_exporter import export_emails
from email_to_disk.extractors import print_stats_summary, run_extraction
from email_to_disk.secrets import KeychainSecretProvider, SERVICE_NAME, migrate_plaintext_password
from email_to_disk.settings import (
    DEFAULT_CONFIG_FILE,
    PipelineSettings,
    build_overrides,
    default_config_document,
)
from email_to_disk.storage import MailboxStorage, atomic_write_text
from email_to_disk.analysis.conversations import (
    build_conversations,
    format_absence,
    summarise_absence,
    unanswered_obligations,
)
from email_to_disk.analysis.schema import VerificationGrade
from email_to_disk.threads import (
    build_thread_graph,
    format_report,
    load_thread_messages,
    summarise,
)
from email_to_disk.timeline_summarizer import process_mailbox_timeline, render_mailbox
from email_to_disk.analysis.pipeline import reverify_mailbox
from email_to_disk.translator import translate_markdown_exports


def run_export(settings: PipelineSettings, args: argparse.Namespace | None = None) -> None:
    export_emails(settings)


def run_convert(settings: PipelineSettings, args: argparse.Namespace | None = None) -> None:
    # --only narrows re-extraction to the formats that actually changed. It
    # matters most with --force: redoing every attachment to pick up a
    # PDF-only improvement re-runs OCR over the whole archive for nothing.
    only = list(getattr(args, "only", None) or []) if args is not None else []
    run_extraction(settings, only=only or None)


def run_summarize(settings: PipelineSettings, args: argparse.Namespace | None = None) -> None:
    # --redo-before resumes an interrupted --force run: reuse what that run
    # already produced, redo what predates it. Keyed on the analysis's own
    # generated_at, not file mtime, which a schema migration silently refreshes.
    redo_before = getattr(args, "redo_before", None) if args is not None else None
    # --redo-changed-sources is the complement: not "made before an instant"
    # but "built from inputs that have since moved", which is what an extractor
    # improvement leaves behind.
    redo_changed = bool(getattr(args, "redo_changed_sources", False)) if args is not None else False
    process_mailbox_timeline(
        settings, redo_before=redo_before, redo_changed_sources=redo_changed
    )


def run_render(settings: PipelineSettings, args: argparse.Namespace | None = None) -> None:
    """Rebuild MASTER_TIMELINE.md and every email_summary.md from stored analysis.json files.

    Makes no LLM calls: rendering is pure, so the timeline can be regenerated,
    re-sorted, or filtered by event kind without repeating hours of inference.
    """
    kinds = list(getattr(args, "kinds", None) or []) if args is not None else []
    render_mailbox(settings, kinds=kinds or None)


def run_reverify(settings: PipelineSettings, args: argparse.Namespace | None = None) -> None:
    """Re-check stored records against their sources. Makes no LLM calls.

    Verification is pure, so improving it should not cost another pass of the
    model over the whole archive.
    """
    reverify_mailbox(settings)


def run_translate(settings: PipelineSettings, args: argparse.Namespace | None = None) -> None:
    translate_markdown_exports(settings)


def run_threads(settings: PipelineSettings, args: argparse.Namespace | None = None) -> None:
    """Reconstruct conversations from threading headers. No LLM calls, writes nothing.

    Reads ``export_metadata.json`` where it exists and falls back to the stored
    ``email.eml``, so an archive exported before those headers were captured is
    covered by the same local scan - no re-export, no network.
    """
    storage = MailboxStorage(settings.output_dir)
    graph = build_thread_graph(load_thread_messages(storage))

    # Absence needs the extracted facts as well as the headers, so it is opt-in:
    # `threads` alone stays a pure header scan that works on an archive with no
    # analyses at all.
    grade = VerificationGrade.coerce(getattr(args, "grade", None) or "verified")
    as_of = getattr(args, "as_of", None) or "" if args is not None else ""
    want_absence = bool(getattr(args, "absence", False)) if args is not None else False

    payload = summarise(graph)
    conversations = None
    if want_absence:
        conversations = build_conversations(graph, storage)
        payload["absence"] = summarise_absence(
            graph,
            conversations,
            near_miss_threshold=settings.analysis.near_miss_threshold,
            minimum_grade=grade,
            as_of=as_of,
        )

    if args is not None and getattr(args, "json", False):
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return

    print(format_report(graph))
    if conversations is not None:
        findings = unanswered_obligations(
            graph,
            conversations,
            near_miss_threshold=settings.analysis.near_miss_threshold,
            minimum_grade=grade,
        )
        print(format_absence(findings, as_of=as_of))


def run_config(settings: PipelineSettings, args: argparse.Namespace | None = None) -> None:
    """Write a config.json holding every setting at its default value.

    Refuses to overwrite an existing file unless --force: a config holds a
    server, a folder and an output path that took effort to get right, and
    silently replacing them with defaults would be a small disaster in a
    command whose whole purpose is convenience.
    """
    path = Path(getattr(args, "out", None) or DEFAULT_CONFIG_FILE)
    force = bool(getattr(args, "force", False))

    if path.exists() and not force:
        print(f"{path} already exists. Showing what a default config looks like instead;")
        print("pass --force to overwrite the file (your current settings would be lost).\n")
        print(json.dumps(default_config_document(), indent=2))
        return

    try:
        atomic_write_text(path, json.dumps(default_config_document(), indent=2) + "\n")
    except OSError as e:
        print(f"❌ Could not write {path}: {e}")
        return

    print(f"Wrote {path} with every setting at its default.")
    print("Edit imap.server, imap.username, imap.folder and output_dir to match your account.")
    print(f"The password is not stored here - run 'email-pipeline secrets' to put it in the Keychain.")


def run_stats(settings: PipelineSettings, args: argparse.Namespace | None = None) -> None:
    storage = MailboxStorage(settings.output_dir)
    history = storage.load_history()
    print_stats_summary(history, storage=storage, verbose=settings.verbose)


def run_all(settings: PipelineSettings, args: argparse.Namespace | None = None) -> None:
    """export -> convert -> summarize. Translation is opt-in (it doubles LLM cost); run the 'translate' command explicitly."""
    export_emails(settings)
    run_extraction(settings)
    process_mailbox_timeline(settings)


def run_secrets(settings: PipelineSettings, args: argparse.Namespace | None = None) -> None:
    """Manage the Keychain-stored IMAP password: set, clear, or (if neither flag is given) an interactive mini-menu."""
    set_password = bool(getattr(args, "set", False)) if args is not None else False
    clear = bool(getattr(args, "clear", False)) if args is not None else False

    username = settings.imap.username or input("IMAP username/account to manage in Keychain: ").strip()

    keychain = KeychainSecretProvider()
    if not keychain.is_available():
        print("The macOS Keychain ('security' binary) is not available on this system.")
        return

    if not set_password and not clear:
        print(f"\nKeychain secret management for account '{username}' (service '{SERVICE_NAME}')")
        print("1) Set/replace password")
        print("2) Clear stored password")
        print("3) Show status (whether a password is stored)")
        choice = input("Select an option [1-3]: ").strip()
        if choice == "3":
            existing = keychain.get(SERVICE_NAME, username)
            print("A password IS stored in the Keychain." if existing else "No password stored in the Keychain.")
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


COMMANDS: tuple[Command, ...] = (
    Command("all", "Run export -> convert -> summarize in order (translate is opt-in, see 'translate')", run_all),
    Command("export", "Step 1: download emails via IMAP", run_export),
    Command("convert", "Step 2: extract attachments (PDF/Office/images/text) to Markdown", run_convert),
    Command("summarize", "Step 3: analyze emails and build MASTER_TIMELINE.md", run_summarize),
    Command("render", "Rebuild summaries and MASTER_TIMELINE.md from analysis.json (no LLM calls)", run_render),
    Command("report", "Report on stored analysis.json files: coverage, verification, event mix (no LLM calls, writes nothing)", run_report),
    Command("reverify", "Re-check stored records against their sources (no LLM calls)", run_reverify),
    Command("threads", "Reconstruct conversations from threading headers (no LLM calls, writes nothing)", run_threads),
    Command("translate", "Translate Markdown exports to another language (not part of 'all')", run_translate),
    Command("config", "Write a config.json with every setting at its default value", run_config),
    Command("stats", "Show attachment extraction statistics history", run_stats),
    Command("secrets", "Manage the stored IMAP password in the macOS Keychain", run_secrets),
)
COMMANDS_BY_NAME: dict[str, Command] = {cmd.name: cmd for cmd in COMMANDS}


def _add_common_arguments(parser: argparse.ArgumentParser) -> None:
    """All flags default to None so an unset flag never overrides config.json (see settings.build_overrides)."""
    parser.add_argument(
        "--files",
        nargs="+",
        default=None,
        help="Explicit list of concrete Markdown file paths to translate",
    )
    parser.add_argument(
        "--dir", type=str, default=None, help="Override output mailbox directory"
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
        "--model", type=str, default=None, help="LLM model for summarization/translation (default: gemma4:12b)"
    )
    parser.add_argument(
        "--num-ctx",
        type=str,
        default=None,
        help="Model context window; accepts 32768 or the shorthand '32k' (default: 16k)",
    )
    parser.add_argument(
        "--temperature",
        type=float,
        default=None,
        help="Sampling temperature; 0.0 is deterministic and is the default so re-runs reproduce the same analysis.json",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=None,
        help="Sampling seed for reproducible runs (default: 0)",
    )
    parser.add_argument(
        "--from-lang", type=str, default=None, help="Source language for translation (default: English)"
    )
    parser.add_argument(
        "--to-lang",
        type=str,
        default=None,
        help="Target language for summarization/translation (default: German)",
    )
    parser.add_argument(
        "--ocr-lang", type=str, default=None, help="Tesseract OCR language codes (default: deu+eng)"
    )
    parser.add_argument(
        "--strategy",
        type=str,
        default=None,
        choices=["structured", "prose"],
        help="Analysis strategy: typed records (default) or the original free prose",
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
    parser.add_argument(
        "--keep-unverified",
        action="store_false",
        dest="drop_unverified",
        default=None,
        help="Show records whose quote is absent from the cited source (they are always stored)",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        default=None,
        help="Force overwrite existing conversions, summaries, or translations",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        default=None,
        help="Show detailed output including full absolute paths for failed attachments",
    )
    parser.add_argument(
        "--retry-failed",
        action="store_true",
        default=None,
        help="Retry only failed or unconverted attachments during extraction step",
    )
    parser.add_argument(
        "--inplace",
        action="store_true",
        default=None,
        help="Deprecated and ignored: translations are always written to a new file",
    )


def interactive_menu(settings: PipelineSettings) -> None:
    print("\nEmailToDisk Pipeline Menu")
    for idx, cmd in enumerate(COMMANDS, start=1):
        print(f"{idx}) {cmd.help}")
    print("q) Quit")

    choice = input(f"\nSelect an option [1-{len(COMMANDS)}, q]: ").strip().lower()

    if choice in ("q", "quit", "exit"):
        return

    try:
        index = int(choice) - 1
        if index < 0 or index >= len(COMMANDS):
            raise ValueError
    except ValueError:
        if choice:
            print(f"Invalid selection: {choice!r}")
        return

    COMMANDS[index].run(settings, None)


def build_parser() -> argparse.ArgumentParser:
    """The full CLI parser, including every per-command flag.

    Split out of ``main`` so the wiring is testable. It was not, and
    ``convert --only`` shipped existing on ``run_extraction`` and on the
    standalone entry point while failing on ``email-pipeline convert`` with
    "unrecognized arguments" - a gap no test could reach.
    """
    common_parser = argparse.ArgumentParser(add_help=False)
    _add_common_arguments(common_parser)

    parser = argparse.ArgumentParser(
        description="EmailToDisk Pipeline CLI",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        parents=[common_parser],
    )

    subparsers = parser.add_subparsers(dest="command", help="Available steps")
    subparser_by_name = {
        cmd.name: subparsers.add_parser(cmd.name, parents=[common_parser], help=cmd.help)
        for cmd in COMMANDS
    }
    subparser_by_name["summarize"].add_argument(
        "--redo-before",
        type=str,
        default=None,
        metavar="ISO8601",
        help=(
            "Re-analyse messages whose stored analysis was generated before this "
            "instant (e.g. 2026-08-11T17:00), reusing the rest. Resumes an "
            "interrupted --force run without redoing what it already did."
        ),
    )
    subparser_by_name["convert"].add_argument(
        "--workers",
        type=str,
        default=None,
        metavar="N",
        help=(
            "Convert this many attachments concurrently, or 'auto' (default: 1). "
            "Helps most on OCR-heavy archives, where the work is in Tesseract "
            "and Poppler rather than in Python"
        ),
    )
    subparser_by_name["convert"].add_argument(
        "--only",
        nargs="+",
        default=None,
        metavar="SUFFIX",
        help=(
            "Only process these file suffixes, e.g. --only pdf, or --only png jpg "
            "(default: every registered format). Accepts 'pdf' or '.pdf'"
        ),
    )
    subparser_by_name["config"].add_argument(
        "--out",
        type=str,
        default=None,
        metavar="PATH",
        help=f"Where to write the config (default: {DEFAULT_CONFIG_FILE})",
    )
    subparser_by_name["render"].add_argument(
        "--kinds",
        nargs="+",
        default=None,
        help="Only include these event kinds in the timeline (e.g. payment deadline)",
    )
    subparser_by_name["render"].add_argument(
        "--include-unverified",
        action="store_false",
        dest="drop_unverified",
        default=None,
        help="Show records whose quote could not be found in the cited source",
    )
    for name in ("report", "threads"):
        subparser_by_name[name].add_argument(
            "--json",
            action="store_true",
            default=False,
            help="Emit as machine-readable JSON instead of plain text",
        )
    subparser_by_name["summarize"].add_argument(
        "--redo-changed-sources",
        action="store_true",
        default=False,
        help=(
            "Re-analyse messages whose extracted text has changed since their "
            "analysis was made, and reuse the rest. Use after a `convert` that "
            "improved extraction, so only the affected messages cost inference"
        ),
    )
    subparser_by_name["threads"].add_argument(
        "--absence",
        action="store_true",
        default=False,
        help=(
            "Also report obligations nothing in the archive answers. Needs "
            "analysis.json files; plain 'threads' is a header-only scan"
        ),
    )
    subparser_by_name["threads"].add_argument(
        "--grade",
        choices=[g.value for g in VerificationGrade],
        default=None,
        help=(
            "Weakest verification grade an absence finding may rest on "
            "(default: verified). Lowering it trades precision for recall"
        ),
    )
    subparser_by_name["threads"].add_argument(
        "--as-of",
        type=str,
        default=None,
        metavar="ISO8601",
        help="Also count unanswered obligations already past this date",
    )
    subparser_by_name["secrets"].add_argument(
        "--set",
        action="store_true",
        help="Set/replace the stored IMAP password (you'll only be prompted for the password value)",
    )
    subparser_by_name["secrets"].add_argument(
        "--clear", action="store_true", help="Remove the stored IMAP password from the Keychain"
    )

    return parser


def main() -> None:
    args = build_parser().parse_args()

    migrate_plaintext_password(DEFAULT_CONFIG_FILE)
    settings = PipelineSettings.resolve(overrides=build_overrides(args))

    if args.command in COMMANDS_BY_NAME:
        COMMANDS_BY_NAME[args.command].run(settings, args)
    else:
        interactive_menu(settings)


if __name__ == "__main__":
    main()
