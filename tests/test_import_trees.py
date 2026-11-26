"""Each import kind files under a tree of its own; mail is unchanged.

``whatsapp/<conversation>/``, ``telegram/<chat>/``, ``files/<source folder>/``
and ``web/<host>/`` beside ``<account>/<folder>/`` - the rule is
``archive.layout``. These tests drive the real importers and check where a
unit lands, that the walk every later stage uses (``list_unit_dirs``) finds
it, that what an import reports is archive-relative with the tree in it, and
that a re-import still recognises what it wrote.

Every export, folder and page is built here. Nothing opens a socket: the URL
fetcher is injected.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import json
from pathlib import Path
import shutil

import pytest

from email_to_disk.acquire.chat import importer as chat_importer
from email_to_disk.acquire.chat.importer import run_chat_import
from email_to_disk.acquire.chat.messages import ChatConversation, ChatMessage
from email_to_disk.acquire.import_url import Fetched, UrlImportError, run_url_import
from email_to_disk.acquire.importer import run_import
from email_to_disk.analysis import store
from email_to_disk.analysis.knowledge import STRATEGY_KNOWLEDGE
from email_to_disk.archive.annotations import resolve_unit_dirs
from email_to_disk.archive.conversion import ConversionHistory
from email_to_disk.archive.refile import refile_unit
from email_to_disk.archive.storage import (
    BODY_FILENAME,
    UNIT_METADATA_FILENAME,
    ArchiveStorage,
)
from email_to_disk.archive.units import REGISTER_CORRESPONDENCE, REGISTER_KNOWLEDGE
from email_to_disk.cli import build_parser, run_import_chat, run_import_url
from tests.fixtures.chat import telegram_one_to_one_with_replies, write_chat_export


def storage_of(settings) -> ArchiveStorage:
    return ArchiveStorage(settings.output_dir, zone=settings.time_zone)


def units(settings) -> list[str]:
    """Every unit the walk finds, archive-relative with ``/``."""
    storage = storage_of(settings)
    return sorted(
        Path(storage.relative_dir(unit)).as_posix() for unit in storage.list_unit_dirs()
    )


def metadata(settings, relative: str) -> dict:
    path = Path(settings.output_dir) / relative / UNIT_METADATA_FILENAME
    return json.loads(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# ArchiveStorage.create_unit_dir(..., tree=)
# ---------------------------------------------------------------------------


class TestCreateUnitDirTree:
    def test_a_tree_puts_the_day_and_the_unit_below_it(self, tmp_path):
        """id: ADR-0005"""
        storage = ArchiveStorage(tmp_path)

        made = storage.create_unit_dir(
            datetime(2024, 3, 12, 9, 0),
            "Vertrag",
            "7",
            tree=Path("files") / "Steuer-2023",
        )
        again = storage.create_unit_dir(
            datetime(2024, 3, 12, 9, 0), "Vertrag", "8", tree="files/Steuer-2023"
        )

        root = tmp_path.resolve()
        assert (
            made
            == root
            / "files"
            / "Steuer-2023"
            / "2024-03-12"
            / "2024-03-12_0900_Vertrag_7"
        )
        assert again.parent == made.parent
        assert storage.list_unit_dirs() == [made, again]

    def test_without_a_tree_the_unit_is_where_it_always_was(self, tmp_path):
        """What the IMAP export relies on: its handle is already ``<account>/<folder>``.

        id: ADR-0005
        """
        made = ArchiveStorage(tmp_path).create_unit_dir(
            datetime(2024, 3, 12, 9, 0), "Vertrag", "7"
        )

        assert made == tmp_path.resolve() / "2024-03-12" / "2024-03-12_0900_Vertrag_7"

    @pytest.mark.parametrize(
        "tree",
        ["/elsewhere", "../outside", "files/../../outside", Path("web") / ".." / ".."],
    )
    def test_a_tree_that_leaves_the_archive_is_refused(self, tmp_path, tree):
        """id: ADR-0005"""
        archive = tmp_path / "archive"
        storage = ArchiveStorage(archive)

        with pytest.raises(ValueError, match="stay inside it"):
            storage.create_unit_dir(
                datetime(2024, 3, 12, 9, 0), "Vertrag", "7", tree=tree
            )

        assert sorted(p.name for p in tmp_path.iterdir()) == ["archive"]
        assert not any(archive.iterdir())


# ---------------------------------------------------------------------------
# import-chat
# ---------------------------------------------------------------------------

CHAT = (
    "12.03.24, 14:32 - Anna: Hallo\n"
    "12.03.24, 14:40 - Bob: ok\n"
    "12.03.24, 14:41 - Anna: Danke\n"
)


def write_whatsapp(directory: Path, text: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "_chat.txt").write_text(text, encoding="utf-8")
    return directory


def long_chat(messages: int) -> str:
    """One burst of ``messages`` lines a minute apart: more than the fingerprint reads."""
    start = datetime(2024, 3, 12, 14, 0)
    return "".join(
        f"{start + timedelta(minutes=i):%d.%m.%y, %H:%M} - {'Anna' if i % 2 else 'Bob'}: Zeile {i}\n"
        for i in range(messages)
    )


class TestChatTrees:
    def test_a_whatsapp_conversation_lands_under_its_slug_and_the_walk_finds_it(
        self, tmp_path, settings_for, capsys
    ):
        """``_`` would hide the tree from ``iter_unit_dirs``; the umlaut is kept.

        id: ADR-0005
        """
        settings = settings_for(tmp_path / "archive")
        export = write_whatsapp(tmp_path / "exports" / "Anna_Müller", CHAT)

        report = run_chat_import(settings, export)

        [unit] = units(settings)
        assert unit.startswith("whatsapp/Anna-Müller/2024-03-12/2024-03-12_1432_")
        assert report.imported == 1
        assert report.created == [unit]
        recorded = metadata(settings, unit)
        assert recorded["platform"] == "whatsapp"
        assert recorded["conversation"] == "Anna_Müller"
        assert (
            "New bursts are filed under whatsapp/Anna-Müller/."
            in capsys.readouterr().out
        )

    def test_a_re_import_is_already_present(self, tmp_path, settings_for):
        """id: ADR-0005"""
        settings = settings_for(tmp_path / "archive")
        export = write_whatsapp(tmp_path / "exports" / "Anna_Müller", CHAT)
        run_chat_import(settings, export)
        before = units(settings)

        report = run_chat_import(settings, export)

        assert (report.imported, report.already_present, report.created) == (0, 1, [])
        assert units(settings) == before

    def test_a_telegram_chat_lands_under_telegram(self, tmp_path, settings_for):
        """id: ADR-0005"""
        settings = settings_for(tmp_path / "archive")
        export = write_chat_export(
            tmp_path / "exports" / "Gruppe_Haus", telegram_one_to_one_with_replies()
        )

        report = run_chat_import(settings, export)

        [unit] = units(settings)
        assert unit.startswith("telegram/Gruppe-Haus/2024-03-12/")
        assert report.created == [unit]
        assert metadata(settings, unit)["platform"] == "telegram"

    def test_a_conversation_no_parser_named_is_refused_before_anything_is_written(
        self, tmp_path, settings_for, monkeypatch
    ):
        """id: ADR-0005"""
        settings = settings_for(tmp_path / "archive")
        export = write_whatsapp(tmp_path / "exports" / "Chat", CHAT)
        nameless = ChatConversation(
            name="Chat",
            messages=[
                ChatMessage(
                    sent_at=datetime(2024, 3, 12, 14, 32), sender="Anna", text="Hallo"
                )
            ],
        )
        monkeypatch.setattr(
            chat_importer, "read_conversation", lambda *a, **k: nameless
        )

        with pytest.raises(ValueError, match="Not a chat platform"):
            run_chat_import(settings, export)

        assert units(settings) == []

    def test_a_stored_burst_gains_the_platform_on_any_re_import_and_is_rewritten_where_it_is(
        self, tmp_path, settings_for
    ):
        """A burst is found by its metadata, not its path: one filed under
        another directory of its platform's tree is still the one ``--refresh``
        rewrites, in place - ``nest`` would not move it, so nothing waits for
        it - and a burst written before ``platform`` existed gains it on any
        re-import, a plain one included, since the export settles it.

        id: ADR-0005
        """
        settings = settings_for(tmp_path / "archive")
        export = write_whatsapp(tmp_path / "exports" / "Anna_Müller", long_chat(9))
        run_chat_import(settings, export)
        [first] = units(settings)
        root = Path(settings.output_dir)
        elsewhere = "whatsapp/Older-Name/" + first.split("/", 2)[2]
        (root / elsewhere).parent.mkdir(parents=True)
        (root / first).rename(root / elsewhere)
        shutil.rmtree(root / "whatsapp" / "Anna-Müller")
        stored = metadata(settings, elsewhere)
        stored.pop("platform")
        (root / elsewhere / UNIT_METADATA_FILENAME).write_text(
            json.dumps(stored), encoding="utf-8"
        )

        plain = run_chat_import(settings, export)
        assert metadata(settings, elsewhere).get("platform") == "whatsapp"
        assert (plain.already_present, plain.platform_recorded) == (1, [elsewhere])

        touched = run_chat_import(settings, export, refresh=True)
        assert (touched.metadata_refreshed, touched.imported) == (0, 0), (
            "nothing left to say"
        )
        assert units(settings) == [elsewhere]

        write_whatsapp(export, long_chat(10))
        grown = run_chat_import(settings, export, refresh=True)
        assert (grown.refreshed, grown.imported, grown.created) == (1, 0, [elsewhere])
        assert units(settings) == [elsewhere]
        assert "Zeile 9" in (root / elsewhere / BODY_FILENAME).read_text(
            encoding="utf-8"
        )


# ---------------------------------------------------------------------------
# import-files
# ---------------------------------------------------------------------------


def a_source_folder(tmp_path: Path) -> Path:
    """``Steuer_2023/`` with one loose file and one subdirectory: two units."""
    source = tmp_path / "in" / "Steuer_2023"
    (source / "Belege").mkdir(parents=True)
    (source / "Bescheid.txt").write_text("Der Bescheid vom 3. Mai.", encoding="utf-8")
    (source / "Belege" / "a.txt").write_text("Beleg eins", encoding="utf-8")
    (source / "Belege" / "b.txt").write_text("Beleg zwei", encoding="utf-8")
    return source


class TestFilesTree:
    def test_a_loose_file_and_a_subdirectory_share_the_source_folder_s_tree(
        self, tmp_path, settings_for
    ):
        """id: ADR-0005"""
        settings = settings_for(tmp_path / "archive")
        source = a_source_folder(tmp_path)

        plan = run_import(settings, source)

        assert units(settings) == sorted(Path(p).as_posix() for p in plan.created)
        assert len(plan.created) == 2
        assert {Path(p).parts[:2] for p in plan.created} == {("files", "Steuer-2023")}
        recorded = {
            metadata(settings, p)["title"]: metadata(settings, p) for p in plan.created
        }
        assert recorded["Bescheid"]["source_path"] == str(
            source.resolve() / "Bescheid.txt"
        )
        assert recorded["Belege"]["source_path"] == str(source.resolve() / "Belege")

    def test_a_re_import_is_already_present_and_another_folder_name_does_not_split_it(
        self, tmp_path, settings_for, capsys
    ):
        """id: ADR-0005"""
        settings = settings_for(tmp_path / "archive")
        source = a_source_folder(tmp_path)
        run_import(settings, source)
        before = units(settings)
        copy = shutil.copytree(source, tmp_path / "in" / "Kopie")
        capsys.readouterr()

        again = run_import(settings, source)
        elsewhere = run_import(settings, copy)

        assert again.created == [] and elsewhere.created == []
        assert capsys.readouterr().out.count("Already imported") == 4
        assert units(settings) == before

    def test_from_dot_is_named_and_recorded_from_the_resolved_folder(
        self, tmp_path, settings_for, monkeypatch
    ):
        """``--from .`` once recorded ``source_path`` as a bare ``Bescheid.txt``.

        id: ADR-0005
        """
        settings = settings_for(tmp_path / "archive")
        source = a_source_folder(tmp_path)
        monkeypatch.chdir(source)

        plan = run_import(settings, ".")

        assert {Path(p).parts[:2] for p in plan.created} == {("files", "Steuer-2023")}
        paths = {metadata(settings, p)["source_path"] for p in plan.created}
        assert paths == {
            str(source.resolve() / "Bescheid.txt"),
            str(source.resolve() / "Belege"),
        }
        assert all(Path(p).is_absolute() for p in paths)

    def test_a_dry_run_names_the_tree_and_writes_nothing(
        self, tmp_path, settings_for, capsys
    ):
        """id: ADR-0005"""
        settings = settings_for(tmp_path / "archive")

        run_import(settings, a_source_folder(tmp_path), dry_run=True)

        assert (
            "2 unit(s) would be created under files/Steuer-2023/."
            in capsys.readouterr().out
        )
        assert units(settings) == []


# ---------------------------------------------------------------------------
# import-url
# ---------------------------------------------------------------------------

REQUESTED = "https://WWW.Example.org:8443/info/regeln"
FINAL = "https://cdn.example.net/assets/regeln.html"
PAGE = b"<!doctype html><html><head><title>Hausordnung</title></head><body>Ruhe ab 22 Uhr.</body></html>"


def redirected_fetcher(url: str) -> Fetched:
    """The requested page, served after a redirect to another host."""
    if url != REQUESTED:
        raise UrlImportError(f"unexpected fetch {url}")
    return Fetched(url=FINAL, body=PAGE, content_type="text/html; charset=utf-8")


class TestWebTree:
    def test_the_unit_is_filed_under_the_requested_host_not_the_redirect_s(
        self, tmp_path, settings_for
    ):
        """id: ADR-0005"""
        settings = settings_for(tmp_path / "archive")

        unit_dir = run_url_import(settings, REQUESTED, fetcher=redirected_fetcher)

        [unit] = units(settings)
        assert unit.startswith("web/www.example.org/")
        assert Path(storage_of(settings).relative_dir(unit_dir)).as_posix() == unit
        recorded = metadata(settings, unit)
        assert (recorded["source_url"], recorded["source_url_final"]) == (
            REQUESTED,
            FINAL,
        )

    def test_a_re_import_is_already_present(self, tmp_path, settings_for, capsys):
        """id: ADR-0005"""
        settings = settings_for(tmp_path / "archive")
        run_url_import(settings, REQUESTED, fetcher=redirected_fetcher)
        [unit] = units(settings)
        capsys.readouterr()

        assert run_url_import(settings, REQUESTED, fetcher=redirected_fetcher) is None

        assert f"Already imported: Hausordnung ({unit})" in capsys.readouterr().out
        assert units(settings) == [unit]

    def test_a_dry_run_names_the_tree(self, tmp_path, settings_for, capsys):
        """id: ADR-0005"""
        settings = settings_for(tmp_path / "archive")

        run_url_import(settings, REQUESTED, dry_run=True, fetcher=redirected_fetcher)

        assert "would be created under web/www.example.org/." in capsys.readouterr().out
        assert units(settings) == []


# ---------------------------------------------------------------------------
# --knowledge: the same trees, and refile moves nothing
# ---------------------------------------------------------------------------


class TestKnowledgeUsesTheSameTrees:
    def test_a_knowledge_import_lands_in_the_kind_s_tree_and_refile_moves_nothing(
        self, tmp_path, settings_for
    ):
        """id: ADR-0005"""
        settings = settings_for(tmp_path / "archive")
        files = run_import(
            settings, a_source_folder(tmp_path), register=REGISTER_KNOWLEDGE
        )
        page = run_url_import(
            settings, REQUESTED, knowledge=True, fetcher=redirected_fetcher
        )
        page_relative = Path(storage_of(settings).relative_dir(page)).as_posix()
        before = units(settings)

        assert {Path(p).parts[:2] for p in files.created} == {("files", "Steuer-2023")}
        assert page_relative.startswith("web/www.example.org/")
        assert {metadata(settings, u)["register"] for u in before} == {
            REGISTER_KNOWLEDGE
        }

        result = refile_unit(settings, page_relative, REGISTER_CORRESPONDENCE)

        assert Path(result.path).as_posix() == page_relative
        assert metadata(settings, page_relative)["register"] == REGISTER_CORRESPONDENCE
        assert units(settings) == before


# ---------------------------------------------------------------------------
# --process: the new units are found under their trees
# ---------------------------------------------------------------------------


def resolving_stages(monkeypatch, settings, seen: dict[str, list[Path]]) -> None:
    """Stand in for convert and summarize, resolving ``--unit`` as both stages do."""

    def stage(name: str):
        def run(_settings, *args, only_units=(), **kwargs):
            seen[name] = resolve_unit_dirs(storage_of(settings), only_units)
            # What convert returns; the summarize stage's result is not read.
            return ConversionHistory()

        return run

    monkeypatch.setattr(
        "email_to_disk.acquire.process.run_extraction", stage("convert")
    )
    monkeypatch.setattr(
        "email_to_disk.acquire.process.process_mailbox_timeline", stage("summarize")
    )


class TestProcessFindsTheNewUnits:
    def test_import_chat_process_names_units_under_whatsapp(
        self, tmp_path, settings_for, monkeypatch
    ):
        """id: ADR-0005"""
        settings = settings_for(tmp_path / "archive")
        export = write_whatsapp(tmp_path / "exports" / "Anna_Müller", CHAT)
        seen: dict[str, list[Path]] = {}
        resolving_stages(monkeypatch, settings, seen)

        run_import_chat(
            settings,
            build_parser().parse_args(
                ["import-chat", "--from", str(export), "--process"]
            ),
        )

        expected = storage_of(settings).list_unit_dirs()
        assert len(expected) == 1
        assert seen == {"convert": expected, "summarize": expected}
        assert units(settings)[0].startswith("whatsapp/Anna-Müller/")

    def test_import_url_knowledge_process_converts_and_files_the_page_under_web(
        self, tmp_path, settings_for, monkeypatch
    ):
        """The real convert and the model-free knowledge summary, on the new unit only.

        id: ADR-0005
        """
        settings = settings_for(tmp_path / "archive")
        monkeypatch.setattr(
            "email_to_disk.acquire.import_url.fetch_https",
            lambda url, **_k: redirected_fetcher(url),
        )

        def no_provider(*_a, **_k):
            raise AssertionError("knowledge must not create a provider")

        monkeypatch.setattr(
            "email_to_disk.analysis.pipeline.create_provider", no_provider
        )

        run_import_url(
            settings,
            build_parser().parse_args(
                ["import-url", REQUESTED, "--knowledge", "--process"]
            ),
        )

        [unit] = units(settings)
        assert unit.startswith("web/www.example.org/")
        unit_dir = Path(settings.output_dir).resolve() / unit
        assert any(p.name.endswith(".html.md") for p in unit_dir.iterdir())
        analysis = store.load(unit_dir)
        assert analysis is not None and analysis.strategy == STRATEGY_KNOWLEDGE
