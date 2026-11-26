"""A line a command prints names a file in the archive by its path from the archive.

The same attachment used to read four ways from one line to the next: absolute,
relative to a stream, ``<folder>/<unit>``, or the bare file name cut at sixty
characters. One rule now (``archive.display.shown_path``): relative to
``--archive-dir``, ``/``-separated, never shortened. These pin it from the
command side; ``test_shown_path.py`` pins the helper.

Every archive here is built in a temporary directory, every model is a fake and
nothing opens a socket.
"""

from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path

from email_to_disk.acquire.chat.importer import run_chat_import
from email_to_disk.analysis import translator
from email_to_disk.analysis.explain import explain_mailbox
from email_to_disk.analysis.pipeline import process_mailbox_timeline, render_mailbox
from email_to_disk.analysis.translator import translate_markdown_exports
from email_to_disk.archive import corrections
from email_to_disk.archive.storage import UNIT_METADATA_FILENAME, ArchiveStorage
from email_to_disk.cli import build_parser, run_import, run_query
from email_to_disk.index.schema import INDEX_FILENAME
from tests.test_analyzers import FakeProvider, patch_provider
from tests.test_call_progress import BODY_SENTINEL, quoting_the_body
from tests.test_explain import ThinkingProvider
from tests.test_translator import FakeProvider as TranslatingProvider

#: Longer than the sixty characters the progress line used to keep.
LONG_SUBJECT = "Rueckfrage_zur_Rechnung_vom_Dezember_mit_einem_sehr_langen_Betreff"
UNIT_NAME = f"2024-02-01_0930_{LONG_SUBJECT}_1001"
#: A unit inside a stream, as every IMAP unit is: the stream root is not the archive.
UNIT_PATH = f"work/INBOX/2024-02-01/{UNIT_NAME}"


def stream_unit(root: Path) -> Path:
    unit_dir = root / UNIT_PATH
    unit_dir.mkdir(parents=True)
    (unit_dir / "message_body.txt").write_text(
        f"Hallo Ralf,\n\nbitte zahle bis Freitag. Referenz {BODY_SENTINEL}.\n\nAnna",
        encoding="utf-8",
    )
    return unit_dir


# ---------------------------------------------------------------------------
# summarize
# ---------------------------------------------------------------------------


def test_summarize_names_the_unit_by_its_path_from_the_archive_without_cutting_it(
    tmp_path, settings_for, monkeypatch, capsys
):
    """id: ADR-0004"""
    assert len(UNIT_NAME) > 60, "the name has to outgrow the old truncation"
    root = tmp_path / "archive"
    stream_unit(root)
    patch_provider(monkeypatch, FakeProvider(structured=quoting_the_body))

    process_mailbox_timeline(settings_for(root))

    out = capsys.readouterr().out
    assert f"Analyzing: {UNIT_PATH}..." in out
    assert str(root) not in out


def test_a_unit_whose_analysis_fails_is_named_the_same_way(
    tmp_path, settings_for, monkeypatch, capsys
):
    """id: ADR-0004"""
    root = tmp_path / "archive"
    stream_unit(root)

    def refuses(prompt: str) -> dict:
        raise RuntimeError("the model went away")

    patch_provider(monkeypatch, FakeProvider(structured=refuses))

    process_mailbox_timeline(settings_for(root))

    out = capsys.readouterr().out
    assert f"❌ Error processing {UNIT_PATH}: the model went away" in out
    assert str(root) not in out


def test_an_unreadable_analysis_is_named_by_its_path_in_the_archive(
    tmp_path, settings_for, monkeypatch, capsys
):
    """id: ADR-0004"""
    root = tmp_path / "archive"
    unit_dir = stream_unit(root)
    (unit_dir / "analysis.json").write_text("{not json", encoding="utf-8")
    patch_provider(monkeypatch, FakeProvider(structured=quoting_the_body))

    process_mailbox_timeline(settings_for(root))

    out = capsys.readouterr().out
    assert f"Could not read {UNIT_PATH}/analysis.json" in out
    assert f"Leaving {UNIT_PATH} untouched" in out
    assert str(root) not in out


def test_a_correction_file_that_cannot_be_read_is_named_by_its_path_in_the_archive(
    tmp_path, settings_for, capsys
):
    """id: ADR-0004"""
    root = tmp_path / "archive"
    unit_dir = stream_unit(root)
    (unit_dir / "corrections.json").write_text("{not json", encoding="utf-8")
    (unit_dir / "analysis.json").write_text(
        json.dumps({"schema_version": 6, "events": [], "action_items": []}),
        encoding="utf-8",
    )

    render_mailbox(settings_for(root))

    out = capsys.readouterr().out
    assert f"Ignoring {UNIT_PATH}/corrections.json" in out
    assert str(root) not in out


def test_without_an_archive_root_a_warning_keeps_the_path_it_was_given(
    tmp_path, capsys
):
    """id: ADR-0004"""
    unit_dir = tmp_path / "unit"
    unit_dir.mkdir()
    (unit_dir / "corrections.json").write_text("{not json", encoding="utf-8")

    assert corrections.load(unit_dir) == []

    assert f"Ignoring {unit_dir / 'corrections.json'}" in capsys.readouterr().out


def test_explain_names_the_unit_and_the_file_it_asks_about_by_their_archive_paths(
    tmp_path, settings_for, monkeypatch, capsys
):
    """id: ADR-0004"""
    root = tmp_path / "archive"
    stream_unit(root)
    monkeypatch.setattr(
        "email_to_disk.analysis.explain.create_provider",
        lambda *a, **k: ThinkingProvider(),
    )

    assert explain_mailbox(settings_for(root), 1) == 0

    out = capsys.readouterr().out
    assert f"Explaining: {UNIT_PATH}..." in out
    assert f"asking about {UNIT_PATH}/message_body.txt..." in out
    assert "Written beside each unit and to EXPLAIN.md." in out
    assert str(root) not in out


# ---------------------------------------------------------------------------
# import-files
# ---------------------------------------------------------------------------


def import_args(source: Path, *extra: str):
    return build_parser().parse_args(["import-files", "--from", str(source), *extra])


def a_directory_of_documents(tmp_path: Path) -> Path:
    source = tmp_path / "docs"
    (source / "Vertrag").mkdir(parents=True)
    (source / "Vertrag" / "vertrag.txt").write_text(
        "Der Vertrag laeuft bis Ende Juni.", encoding="utf-8"
    )
    return source


def test_import_files_names_the_new_unit_from_the_archive_root(
    tmp_path, settings_for, capsys
):
    """id: ADR-0004"""
    source = a_directory_of_documents(tmp_path)
    archive = tmp_path / "archive"

    run_import(settings_for(archive), import_args(source))

    out = capsys.readouterr().out
    (line,) = [
        line for line in out.splitlines() if line.startswith("  Imported Vertrag -> ")
    ]
    shown = line.removeprefix("  Imported Vertrag -> ")
    unit_dir = ArchiveStorage(archive).list_unit_dirs()[0]
    assert shown == unit_dir.relative_to(archive.resolve()).as_posix()
    assert not shown.startswith("/")
    # The source is outside the archive and the opening line names which archive.
    assert f"Importing from '{source}' into '{archive.resolve()}'." in out


def test_a_knowledge_import_is_filed_under_the_path_it_was_imported_to(
    tmp_path, settings_for, capsys
):
    """id: ADR-0004"""
    source = a_directory_of_documents(tmp_path)
    archive = tmp_path / "archive"

    run_import(settings_for(archive), import_args(source, "--knowledge", "--process"))

    out = capsys.readouterr().out
    unit_dir = ArchiveStorage(archive).list_unit_dirs()[0]
    shown = unit_dir.relative_to(archive.resolve()).as_posix()
    assert f"Imported Vertrag -> {shown}" in out
    assert f"Filing knowledge: {shown}..." in out


# ---------------------------------------------------------------------------
# import-chat
# ---------------------------------------------------------------------------

CHAT = (
    "12.03.24, 14:32 - Anna: Hallo\n"
    "12.03.24, 14:40 - Bob: ok\n"
    "12.03.24, 14:41 - Anna: Danke\n"
)


def test_import_chat_names_a_unit_it_cannot_read_by_its_path_in_the_archive(
    tmp_path, settings_for, capsys
):
    """id: ADR-0004"""
    export = tmp_path / "exports" / "Chat Anna"
    export.mkdir(parents=True)
    (export / "_chat.txt").write_text(CHAT, encoding="utf-8")
    settings = settings_for(tmp_path / "archive")
    run_chat_import(settings, export)
    (unit_dir,) = ArchiveStorage(settings.output_dir).list_unit_dirs()
    (unit_dir / UNIT_METADATA_FILENAME).write_text("{oops", encoding="utf-8")
    shown = unit_dir.relative_to(Path(settings.output_dir).resolve()).as_posix()
    capsys.readouterr()

    run_chat_import(settings, export)

    out = capsys.readouterr().out
    assert f"failed to parse {shown}/{UNIT_METADATA_FILENAME}" in out
    assert str(settings.output_dir) not in out.replace(f"'{export}'", "")


# ---------------------------------------------------------------------------
# translate
# ---------------------------------------------------------------------------


def test_translate_names_each_source_by_its_archive_path_and_the_output_by_name(
    tmp_path, settings_for, monkeypatch, capsys
):
    """id: ADR-0004"""
    root = tmp_path / "archive"
    unit_dir = stream_unit(root)
    (unit_dir / "report.pdf.md").write_text("Hello.\n", encoding="utf-8")
    monkeypatch.setattr(
        translator, "create_provider", lambda llm_settings: TranslatingProvider()
    )

    translate_markdown_exports(settings_for(root))

    out = capsys.readouterr().out
    assert f"Translating: {UNIT_PATH}/report.pdf.md -> report.pdf_German.md" in out
    assert str(root) not in out


# ---------------------------------------------------------------------------
# query
# ---------------------------------------------------------------------------


def test_query_names_the_missing_index_from_the_archive_root(
    tmp_path, settings_for, capsys
):
    """id: ADR-0004"""
    root = tmp_path / "archive"
    root.mkdir()

    run_query(settings_for(root), None)

    out = capsys.readouterr().out
    assert f"No index at {INDEX_FILENAME}." in out
    assert str(root) not in out


# ---------------------------------------------------------------------------
# Where a stream sits inside the archive
# ---------------------------------------------------------------------------


def test_a_stream_handle_names_its_holding_area_from_the_archive_not_from_itself(
    tmp_path, capsys
):
    """id: ADR-0004"""
    archive = tmp_path / "archive"
    stream = ArchiveStorage(archive / "work" / "INBOX", archive_root=archive)
    unit = stream.create_unit_dir(datetime(2024, 2, 1, 9, 30), "Vertrag", "7")
    (unit / "email.eml").write_bytes(b"x")
    relative = stream.relative_dir(unit)

    holding = stream.supersede_unit_dirs([relative], "uidvalidity-9000")

    assert holding == stream.base_path / ".superseded-uidvalidity-9000"
    out = capsys.readouterr().out
    assert "into work/INBOX/.superseded-uidvalidity-9000/." in out
    assert str(archive) not in out


def test_a_handle_without_an_archive_root_is_its_own_root(tmp_path):
    """id: ADR-0004"""
    assert ArchiveStorage(tmp_path / "a").archive_root == (tmp_path / "a").resolve()
