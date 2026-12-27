"""``corpus query``: open the index, parse the arguments, run the search and print."""

from __future__ import annotations

import sqlite3
from dataclasses import replace

from email_to_disk.archive.display import shown_path
from email_to_disk.index.query import search
from email_to_disk.index.query_json import render_json
from email_to_disk.index.query_spec import (
    combination_refusal,
    date_refusal,
    spec_from_args,
)
from email_to_disk.index.query_text import render_text
from email_to_disk.index.unresolved_people import (
    render_unresolved_json,
    render_unresolved_text,
    unresolved_people,
)


def open_index(archive_root, *, quiet: bool = False) -> sqlite3.Connection | None:
    """The index, or None with a printed reason. Never builds one as a side effect.

    Refusing rather than rebuilding is deliberate. `query` is the cheap command;
    silently spending an archive-wide scan because a file was missing would make
    a one-second question occasionally take a minute, and the user would have no
    idea which. The message says exactly what to run. ``quiet`` is for a
    caller that will surface the absence itself (the UI), not for hiding it.
    """
    from email_to_disk.index.schema import INDEX_VERSION, index_path

    path = index_path(archive_root)
    if not path.exists():
        if not quiet:
            print(
                f"No index at {shown_path(path, archive_root)}.\nBuild one first:  corpus index"
            )
        return None
    conn = sqlite3.connect(path)
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
    except sqlite3.Error as e:
        # Not a database, or damaged: say it as the other reasons are said.
        conn.close()
        if not quiet:
            print(
                f"The index at {shown_path(path, archive_root)} cannot be read ({e}).\n"
                "Rebuild it:  corpus index"
            )
        return None
    if version != INDEX_VERSION:
        conn.close()
        if not quiet:
            print(
                f"The index at {shown_path(path, archive_root)} was built by index version {version}, "
                f"this is version {INDEX_VERSION}.\nRebuild it:  corpus index"
            )
        return None
    return conn


def index_unavailable(archive_root) -> str:
    """Why `open_index` returns None, for a caller that says it itself (the workshop).

    A missing index and an outdated one are different findings: feature 42's
    version bump makes every existing index outdated, and "build one first"
    would tell the owner their index is gone.
    """
    from email_to_disk.index.schema import INDEX_VERSION, index_path

    path = index_path(archive_root)
    if not path.exists():
        return "No index. Build one first: corpus index"
    try:
        conn = sqlite3.connect(path)
        try:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
        finally:
            conn.close()
    except sqlite3.Error:
        return "The index could not be read. Rebuild it: corpus index"
    return (
        f"The index is out of date (built by index version {version}, this is version "
        f"{INDEX_VERSION}). Rebuild it: corpus index"
    )


def run_query(settings, args=None) -> None:
    """``corpus query``. Reads the index; ``--save`` writes ``queries.json``."""
    import json as _json

    from email_to_disk.archive.storage import ArchiveStorage
    from email_to_disk.index.saved_queries import (
        SAVED_QUERIES_FILENAME,
        canonical_name,
        get_payload,
        load_queries_document,
        put_query,
        spec_from_payload,
        write_queries_document,
    )

    storage = ArchiveStorage(settings.output_dir, zone=settings.time_zone)
    path = storage.base_path / SAVED_QUERIES_FILENAME
    save_as = str(getattr(args, "save_as", "") or "") if args is not None else ""
    load_name = str(getattr(args, "load_name", "") or "") if args is not None else ""
    list_saved = bool(getattr(args, "list_saved", False) if args is not None else False)

    if list_saved and (save_as or load_name):
        print("Choose one: --list, --save, or --load.")
        return
    if save_as and load_name:
        print("Choose one: --save or --load, not both.")
        return

    if list_saved:
        document = load_queries_document(path)
        if document is None:
            print(
                f"{SAVED_QUERIES_FILENAME} exists but is not readable JSON. "
                "Fix it by hand rather than listing a file we could not parse."
            )
            return
        names = sorted(str(name) for name in (document.get("queries") or {}))
        if not names:
            print(f"No saved queries in {shown_path(path, storage.archive_root)}.")
            return
        print("\n".join(names))
        return

    flags = spec_from_args(
        args, near_miss_threshold=settings.analysis.near_miss_threshold
    )
    if load_name:
        key = canonical_name(load_name)
        if key is None:
            print(
                "A saved query name is lowercase letters, digits and hyphens "
                f"(got {load_name!r})."
            )
            return
        if flags.holds_saved_field:
            print(
                "A loaded query already is the question. Drop the other filters, "
                "or --save a new name."
            )
            return
        document = load_queries_document(path)
        if document is None:
            print(
                f"{SAVED_QUERIES_FILENAME} exists but is not readable JSON. "
                "Fix it by hand rather than loading a file we could not parse."
            )
            return
        payload = get_payload(document, key)
        if payload is None:
            known = (
                ", ".join(sorted(str(n) for n in (document.get("queries") or {})))
                or "(none)"
            )
            print(f"No saved query {key!r}. Saved: {known}")
            return
        spec = spec_from_payload(
            payload,
            near_miss_threshold=settings.analysis.near_miss_threshold,
            limit=flags.limit,
            offset=flags.offset,
            passages=flags.passages,
            by_relevance=flags.by_relevance,
        )
        spec = replace(
            spec,
            letters_only=flags.letters_only,
            synonyms=flags.synonyms,
            forms=flags.forms,
            include_hidden=flags.include_hidden,
        )
    else:
        spec = flags
    # The files are the owner's settings, never a question's: a saved query holds none.
    spec = replace(
        spec, word_list=settings.search.word_list, word_forms=settings.search.word_forms
    )

    # A date that is not one is an error, not an answer (bug 128): nothing is
    # run or saved, and the exit status says so to a script.
    refusal = date_refusal(spec)
    if refusal:
        print(refusal)
        raise SystemExit(1)
    refusal = combination_refusal(spec)
    if refusal:
        print(refusal)
        return

    if save_as:
        key = canonical_name(save_as)
        if key is None:
            print(
                "A saved query name is lowercase letters, digits and hyphens "
                f"(got {save_as!r})."
            )
            return
        if spec.is_empty:
            print("Nothing to save: add a filter, then --save NAME.")
            return
        document = load_queries_document(path)
        if document is None:
            print(
                f"{SAVED_QUERIES_FILENAME} exists but is not readable JSON. "
                "Fix it by hand rather than overwriting a named question."
            )
            return
        write_queries_document(path, put_query(document, key, spec))
        print(f"Saved {key!r} to {shown_path(path, storage.archive_root)}.")

    conn = open_index(storage.base_path)
    if conn is None:
        return

    as_json = bool(getattr(args, "json", False))
    try:
        if bool(getattr(args, "corrections", False)):
            from email_to_disk.index.corrections_view import (
                corrections_listing,
                render_corrections_json,
                render_corrections_text,
            )

            rows = corrections_listing(conn)
            payload = render_corrections_json(rows) if as_json else None
            printed = None if as_json else render_corrections_text(rows)
        elif spec.unresolved_people:
            listing = unresolved_people(conn, spec)
            payload = render_unresolved_json(listing) if as_json else None
            printed = None if as_json else render_unresolved_text(listing, spec)
        else:
            result = search(conn, spec)
            payload = render_json(result, spec) if as_json else None
            printed = None if as_json else render_text(result, spec)
    finally:
        conn.close()

    if as_json:
        print(_json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        print(printed)
