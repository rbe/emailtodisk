"""L16: one end-to-end test per source kind, real acquisition, stubbed analyzer.

Each stage is tested against hand-built inputs. No test used to cross the
boundary between acquisition and the rest, which is why L1, L11, L12 and EXT-2
survived a green suite. These three runs are that boundary: the real importer
(or exporter), then convert, summarize (no model), render, index, query.

Nothing here opens a socket. IMAP is an in-memory fake; the analyzer quotes
markers that are already in the source text.
"""

from __future__ import annotations

from email.message import EmailMessage
import imaplib
import json
import re
import sqlite3
from pathlib import Path

from email_to_disk.acquire.chat.importer import run_chat_import
from email_to_disk.acquire.importer import run_import
from email_to_disk.acquire.mail_exporter import export_emails
from email_to_disk.analysis import store
from email_to_disk.analysis.pipeline import process_mailbox_timeline, render_mailbox
from email_to_disk.archive.storage import (
    BODY_FILENAME,
    MASTER_TIMELINE_FILENAME,
    TIMELINE_DIRNAME,
    UNIT_METADATA_FILENAME,
    ArchiveStorage,
    UnitKind,
)
from email_to_disk.convert.driver import run_extraction
from email_to_disk.index.build import build_index
from email_to_disk.index.query import search
from email_to_disk.index.query_spec import QuerySpec
from email_to_disk.index.schema import index_path
from email_to_disk.settings import PipelineSettings
from tests.fixtures.chat import (
    ChatExportSpec,
    ChatLine,
    ios_one_to_one,
    write_chat_export,
)
from tests.fixtures.directory import with_generated_looking_markdown, write_directory
from tests.test_analyzers import FakeProvider, patch_provider

MARKER_RE = re.compile(r"SEAM-[A-Z]+-\d+")
MAIL_DATE = "Tue, 12 Mar 2024 09:00:00 +0100"


class FakeIMAP:
    """Minimal in-memory IMAP4 stand-in keyed by UID. No socket."""

    instances: list["FakeIMAP"] = []
    messages: dict[int, bytes] = {}

    def __init__(
        self, host: str, port: int | None = None, timeout: float | None = None
    ):
        self.timeout = timeout
        self.host = host
        self.port = port
        self.messages = dict(type(self).messages)
        self.uidvalidity = 9000
        FakeIMAP.instances.append(self)

    def search(self, *args):  # pragma: no cover - guard
        raise AssertionError("sequence-number SEARCH used; UID SEARCH expected")

    def fetch(self, *args):  # pragma: no cover - guard
        raise AssertionError("sequence-number FETCH used; UID FETCH expected")

    def login(self, user, password):
        return ("OK", [b"logged in"])

    def list(self, directory=None, pattern=None):
        return ("OK", [])

    def select(self, folder, readonly=False):
        # An export must never be able to change the mailbox: EXAMINE, not
        # SELECT (review RC10).
        assert readonly, "mailbox selected read-write; the export must use EXAMINE"
        return ("OK", [str(len(self.messages)).encode()])

    def response(self, name):
        if name == "UIDVALIDITY":
            return (name, [str(self.uidvalidity).encode()])
        return (name, [None])

    def status(self, folder, items):
        return ("OK", [f'"{folder}" (UIDVALIDITY {self.uidvalidity})'.encode()])

    def uid(self, command, *args):
        args = [a for a in args if a is not None]
        command = command.upper()
        if command == "SEARCH":
            return ("OK", [" ".join(str(u) for u in sorted(self.messages)).encode()])
        if command == "FETCH":
            uid = int(args[0])
            raw = self.messages[uid]
            return ("OK", [(f"1 (UID {uid} BODY[] {{{len(raw)}}}".encode(), raw), b")"])
        raise AssertionError(f"unexpected UID command {command}")

    def close(self):
        return ("OK", [b"closed"])

    def logout(self):
        return ("BYE", [b"bye"])


def seam_echo(prompt: str) -> dict:
    """Quote every SEAM-* marker the prompt actually contains."""
    markers = sorted(set(MARKER_RE.findall(prompt)))
    return {
        "language": "German",
        "gist": "Seam fixture.",
        "participants": [],
        "events": [
            {
                "date": "2024-03-12",
                "precision": "day",
                "kind": "statement",
                "subtype": "",
                "description": f"Text names {marker}",
                "actors": [],
                "source": {"file": "unused", "quote": marker},
                "confidence": 0.9,
            }
            for marker in markers
        ],
        "action_items": [],
    }


def install_stub(monkeypatch) -> None:
    patch_provider(monkeypatch, FakeProvider(structured=seam_echo))


def mail_bytes() -> bytes:
    msg = EmailMessage()
    msg["Subject"] = "Seam mail"
    msg["From"] = "Anna Sender <anna@example.invalid>"
    msg["To"] = "Ralf <ralf@example.invalid>"
    msg["Date"] = MAIL_DATE
    msg["Message-ID"] = "<seam-mail@example.invalid>"
    msg.set_content("Please note SEAM-MAIL-1 in this body.")
    msg.add_attachment(
        b"SEAM-MAIL-2 is in the attachment.\n",
        maintype="text",
        subtype="plain",
        filename="note.txt",
    )
    return msg.as_bytes()


def run_pipeline(settings: PipelineSettings) -> None:
    run_extraction(settings)
    process_mailbox_timeline(settings)
    render_mailbox(settings)
    build_index(ArchiveStorage(settings.output_dir))


def rendered_timeline(root: Path) -> str:
    """Event text lives in ``timeline/*.md``; ``MASTER_TIMELINE.md`` is the index."""
    parts = [(root / MASTER_TIMELINE_FILENAME).read_text(encoding="utf-8")]
    shard_dir = root / TIMELINE_DIRNAME
    if shard_dir.is_dir():
        for path in sorted(shard_dir.glob("*.md")):
            parts.append(path.read_text(encoding="utf-8"))
    return "\n".join(parts)


def first_unit(root: Path) -> Path:
    units = ArchiveStorage(root).list_unit_dirs()
    assert units, "acquisition wrote no units"
    return units[0]


def analysis_of(unit_dir: Path):
    loaded = store.load(unit_dir)
    assert loaded is not None, f"no analysis.json in {unit_dir}"
    return loaded


def indexed_hits(root: Path, spec: QuerySpec):
    conn = sqlite3.connect(index_path(root))
    try:
        return search(conn, spec)
    finally:
        conn.close()


def assert_marker_survived(
    unit_dir: Path, root: Path, marker: str, *, kind: UnitKind
) -> None:
    """The recorded fact is still a fact after convert → summarize → render → index → query."""
    storage = ArchiveStorage(root)
    unit = storage.load_unit(unit_dir)
    assert unit is not None
    assert unit.kind is kind
    sources = unit.source_documents()
    assert any(marker in text for text in sources.values()), (
        f"{marker} missing from {sorted(sources)}"
    )

    analysis = analysis_of(unit_dir)
    quotes = [event.source.quote for event in analysis.events]
    assert marker in quotes, f"{marker} not quoted in {quotes}"
    event = next(e for e in analysis.events if e.source.quote == marker)
    assert event.verified, event.verification_reason
    assert event.source.file in sources

    timeline = rendered_timeline(root)
    assert marker in timeline or event.description in timeline

    hits = indexed_hits(root, QuerySpec(text=marker, source_kinds=(kind.value,)))
    assert hits.units, f"query did not find {marker} in {kind.value} units"


def test_mail_export_survives_convert_summarize_render_index_query(
    tmp_path, monkeypatch, settings_for
):
    """id: ADR-0002"""
    FakeIMAP.instances = []
    FakeIMAP.messages = {10: mail_bytes()}
    monkeypatch.setattr(imaplib, "IMAP4_SSL", FakeIMAP)
    monkeypatch.setattr(
        "email_to_disk.acquire.imap.get_imap_password", lambda username, **_: "secret"
    )
    install_stub(monkeypatch)

    archive = tmp_path / "archive"
    settings = settings_for(
        archive,
        **{
            "imap.server": "imap.example.invalid",
            "imap.username": "user@example.invalid",
            "imap.folder": "INBOX",
        },
    )
    export_emails(settings)
    run_pipeline(settings)

    unit_dir = first_unit(archive)
    assert_marker_survived(unit_dir, archive, "SEAM-MAIL-1", kind=UnitKind.MAIL)
    assert_marker_survived(unit_dir, archive, "SEAM-MAIL-2", kind=UnitKind.MAIL)

    analysis = analysis_of(unit_dir)
    addresses = {p.address.lower() for p in analysis.participants}
    assert "anna@example.invalid" in addresses
    assert "ralf@example.invalid" in addresses


def test_directory_import_survives_convert_summarize_render_index_query(
    tmp_path, monkeypatch, settings_for
):
    """EXT-2: an imported summary_*.md is a document, not pipeline output.

    id: ADR-0002
    """
    install_stub(monkeypatch)
    archive = tmp_path / "archive"
    source = write_directory(tmp_path / "documents", with_generated_looking_markdown())
    settings = settings_for(archive)

    run_import(settings, source)
    run_pipeline(settings)

    unit_dir = first_unit(archive)
    metadata = json.loads(
        (unit_dir / UNIT_METADATA_FILENAME).read_text(encoding="utf-8")
    )
    assert "summary_2021.md" in metadata["documents"]

    unit = ArchiveStorage(archive).load_unit(unit_dir)
    assert unit is not None
    assert "summary_2021.md" in unit.source_documents()
    assert "SEAM-DOC-1" in unit.source_documents()["summary_2021.md"]

    assert_marker_survived(unit_dir, archive, "SEAM-DOC-1", kind=UnitKind.DOCUMENT)
    assert_marker_survived(unit_dir, archive, "SEAM-DOC-2", kind=UnitKind.DOCUMENT)


def test_chat_import_survives_convert_summarize_render_index_query(
    tmp_path, monkeypatch, settings_for
):
    """id: ADR-0002"""
    install_stub(monkeypatch)
    spec = ios_one_to_one()
    # Distinctive marker the stub can quote; the coverage spec's text is ordinary.
    marked = ChatExportSpec(
        name=spec.name,
        kind="whatsapp",
        clock="ios",
        lines=(
            ChatLine(spec.lines[0].sent_at, "Anna", "SEAM-CHAT-1 Passt dir Freitag?"),
            spec.lines[1],
        ),
    )
    export = write_chat_export(tmp_path / marked.name, marked)
    archive = tmp_path / "archive"
    settings = settings_for(archive)

    run_chat_import(settings, export)
    run_pipeline(settings)

    unit_dir = first_unit(archive)
    metadata = json.loads(
        (unit_dir / UNIT_METADATA_FILENAME).read_text(encoding="utf-8")
    )
    assert metadata["participants"] == ["Anna", "Ralf"]
    assert BODY_FILENAME in metadata["documents"]

    assert_marker_survived(unit_dir, archive, "SEAM-CHAT-1", kind=UnitKind.CHAT)

    # Acquisition recorded who spoke. header_participants reads that list when
    # there is no envelope, so the stub analysis inherits them as headers.
    analysis = analysis_of(unit_dir)
    assert [p.name for p in analysis.participants] == ["Anna", "Ralf"]
    assert {p.provenance for p in analysis.participants} == {"headers"}

    hits = indexed_hits(
        archive, QuerySpec(sender=("Anna",), source_kinds=(UnitKind.CHAT.value,))
    )
    assert hits.units, "query --from did not find the chat speaker"
