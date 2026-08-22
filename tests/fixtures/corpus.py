"""Assemble the fact corpus from mail, chat and directory sources.

``bench_prompt.py`` used to call ``build_mailbox`` and stop. Every measured
prompt decision was therefore a decision about mail. This is the join: the
same archive root, the real importers, no network.
"""

from __future__ import annotations

from pathlib import Path

from email_to_disk.acquire.chat.importer import run_chat_import
from email_to_disk.acquire.importer import run_import
from email_to_disk.convert.driver import run_extraction
from email_to_disk.settings import PipelineSettings
from tests.fixtures.chat import FACT_SPECS, write_chat_export
from tests.fixtures.directory import fact_imported_invoice, write_directory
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
    """
    build_mailbox(archive, MailboxSpec(groups=mail_fact_groups()))
    sources.mkdir(parents=True, exist_ok=True)

    for spec in FACT_SPECS:
        export_dir = write_chat_export(sources / spec.name, spec)
        run_chat_import(settings, export_dir)

    directory = write_directory(sources / "documents", fact_imported_invoice())
    run_import(settings, directory)
    # Production order after acquire. Mail and chat write ``message_body.txt``
    # themselves; a directory ``.txt`` would be invisible to ``load_unit`` until
    # this runs. The current invoice is Markdown (feature 12) and is a no-op.
    run_extraction(settings)
    return archive


def group_for_folder(folder_name: str) -> str | None:
    """Join a unit folder back to its expectation, whatever acquired it.

    Longest match wins: ``Chat_Unterlagen`` contains the mail fragment
    ``Unterlagen``, and a first-hit walk would score the chat unit as mail.
    """
    hits = [(group, fragment) for group, fragment in SUBJECT_FOR.items() if fragment in folder_name]
    if not hits:
        return None
    return max(hits, key=lambda pair: len(pair[1]))[0]
