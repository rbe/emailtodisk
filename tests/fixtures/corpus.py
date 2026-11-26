"""Assemble the fact corpus from mail, chat and directory sources.

``bench_prompt.py`` used to call ``build_mailbox`` and stop. Every measured
prompt decision was therefore a decision about mail. This is the join: the
same archive root, the real importers, no network.
"""

from __future__ import annotations

import hashlib
from dataclasses import replace
from pathlib import Path
from collections.abc import Callable

from email_to_disk.acquire.chat.importer import run_chat_import
from email_to_disk.acquire.importer import run_import
from email_to_disk.convert.driver import run_extraction
from email_to_disk.settings import PipelineSettings
from tests.fixtures.chat import FACT_SPECS, write_chat_export
from tests.fixtures.directory import fact_documents, write_directory
from tests.fixtures.expectations import EXPECTATIONS, SUBJECT_FOR
from tests.fixtures.mailbox import MailboxSpec, build_mailbox


def mail_fact_groups() -> frozenset[str]:
    return frozenset(e.group for e in EXPECTATIONS if e.source == "mail")


def materialise_fact_corpus(
    archive: Path, sources: Path, settings: PipelineSettings
) -> Path:
    """Write every fact fixture into ``archive`` via the real acquisition path.

    ``sources`` holds the chat exports and the directory tree; it must sit
    *outside* the archive. ``list_unit_dirs`` treats any directory whose name
    contains an underscore as a unit, so a source folder left in the tree
    would be walked as one.

    ``settings`` usually come from the operator's ``config.json`` (the bench
    and the fact tests want the model they actually run), and with it their
    mail accounts. The corpus has no IMAP stream: its mail is written at the
    root, which a configured account's ``<account>/<folder>/`` rule would have
    every import refuse as mail still to be nested. So it is built as if no
    account were configured; nothing else in ``settings`` changes.
    """
    settings = replace(settings, imap=type(settings.imap)(), accounts=())
    build_mailbox(archive, MailboxSpec(groups=mail_fact_groups()))
    sources.mkdir(parents=True, exist_ok=True)

    for spec in FACT_SPECS:
        export_dir = write_chat_export(sources / spec.name, spec)
        run_chat_import(settings, export_dir)

    directory = write_directory(sources / "documents", fact_documents())
    run_import(settings, directory)
    # Production order after acquire. Mail and chat write ``message_body.txt``
    # themselves; a directory ``.txt`` would be invisible to ``load_unit`` until
    # this runs. Both documents are Markdown (feature 12), so it is a no-op.
    run_extraction(settings)
    return archive


def as_summarize_asks(storage, analyzer) -> Callable:
    """``unit -> unit`` as ``summarize`` hands it to the analyzer, for whichever package is loaded.

    Bug 106 (review RV4) made ``summarize`` move quoted history whose original
    is in the archive into a context block *before* calling the analyzer
    (`pipeline.model_input`), not inside it. The fact tests and the bench call
    the analyzer themselves, so without this they would measure a model
    reading the reply the way it read it before the fix, and
    ``quoted_original_in_archive`` would fail for the instrument's sake. The
    pipeline's own function is called, not a copy, so the two cannot drift.

    Against a package from before the fix (``bench_prompt.py --src`` on main)
    the import fails and the unit is handed over unchanged - which is exactly
    what that package's ``summarize`` did.
    """
    try:
        from email_to_disk.analysis.pipeline import model_input
        from email_to_disk.analysis.quoted_readings import QuotedOriginals
    except ImportError:
        return lambda unit: unit
    originals = QuotedOriginals.of(storage)
    return lambda unit: model_input(unit, analyzer, originals)


def fixture_fingerprints() -> dict[str, str]:
    """A digest of each fact group's *input*, keyed by group.

    What a bench diff needs to call a fixture shared: the same name in both
    records is not enough once the corpus is edited, and the text the model
    reads is not the right thing to hash either - a change that rewrites how a
    reply's quoted history reaches the model (RV4) changes that text, and it is
    the treatment, not a different fixture. So: the raw ``.eml`` bytes for
    mail, the export spec for chat, the file contents for a directory import.
    Nothing here depends on the package under test.
    """
    from tests.fixtures.mailbox import build_messages

    digests: dict = {}

    def feed(group: str | None, data: bytes) -> None:
        if group is not None:
            digests.setdefault(group, hashlib.sha256()).update(data)

    for group in sorted(mail_fact_groups()):
        for message in build_messages(MailboxSpec(groups=frozenset({group}))):
            feed(group, message.raw)
    for spec in FACT_SPECS:
        feed(group_for_folder(spec.name), repr(spec).encode("utf-8"))
    for relative, content in sorted(fact_documents().files.items()):
        feed(
            group_for_folder(relative.split("/")[0]),
            f"{relative}\n{content}".encode("utf-8"),
        )
    return {group: digest.hexdigest()[:16] for group, digest in sorted(digests.items())}


def group_for_folder(folder_name: str) -> str | None:
    """Join a unit folder back to its expectation, whatever acquired it.

    Longest match wins: ``Chat_Unterlagen`` contains the mail fragment
    ``Unterlagen``, and a first-hit walk would score the chat unit as mail.
    """
    hits = [
        (group, fragment)
        for group, fragment in SUBJECT_FOR.items()
        if fragment in folder_name
    ]
    if not hits:
        return None
    return max(hits, key=lambda pair: len(pair[1]))[0]
