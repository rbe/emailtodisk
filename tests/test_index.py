"""``index`` builds a derived SQLite view of the archive - and changes nothing.

Two properties carry this command and both are asserted here rather than
described: the database is a pure function of the tree (delete it, rebuild it,
get the same thing), and building it never writes into the mailbox. The second
is not theoretical - the ordinary read path upgrades an older ``analysis.json``
in place as a side effect, which is right for a stage that then writes to the
same folder and wrong for one whose whole contract is that it only reads.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from email_to_disk.analysis import store
from email_to_disk.analysis.schema import (
    SCHEMA_VERSION,
    ActionItem,
    EmailAnalysis,
    Event,
    EventKind,
    Participant,
    SourceRef,
)
from email_to_disk.index.build import (
    ROLE_GENERATED,
    ROLE_INPUT,
    ROLE_SIDECAR,
    STATE_ANALYSED,
    STATE_NONE,
    STATE_UNREADABLE,
    build_index,
    run_index,
)
from email_to_disk.index.schema import INDEX_VERSION, index_path
from email_to_disk.archive.provenance import (
    SIDECAR_MANIFEST_NAME,
    SidecarRecord,
    render_manifest,
)
from email_to_disk.archive.storage import UNIT_METADATA_FILENAME, ArchiveStorage
from email_to_disk.archive.annotations import Annotation, save as save_annotations

BODY = "message_body.txt"


def event(**kwargs) -> Event:
    return Event(
        date=kwargs.pop("date", "2024-03-01"),
        precision=kwargs.pop("precision", "day"),
        kind=kwargs.pop("kind", EventKind.STATEMENT),
        subtype=kwargs.pop("subtype", ""),
        description=kwargs.pop("description", "something was stated"),
        actors=kwargs.pop("actors", ()),
        source=kwargs.pop("source", SourceRef(file=BODY, quote="the quoted span")),
        confidence=kwargs.pop("confidence", 0.9),
        **kwargs,
    )


def analysis(events=(), action_items=(), **kwargs) -> EmailAnalysis:
    return EmailAnalysis(
        schema_version=kwargs.pop("schema_version", SCHEMA_VERSION),
        message_uid=kwargs.pop("message_uid", "1001"),
        sent_at=kwargs.pop("sent_at", "2024-01-15T09:30:00+01:00"),
        subject=kwargs.pop("subject", "Rueckfrage zur Rechnung"),
        language=kwargs.pop("language", "German"),
        participants=kwargs.pop(
            "participants", (Participant("Anna", "anna@example.test", "sender"),)
        ),
        gist=kwargs.pop("gist", "a short gist"),
        events=tuple(events),
        action_items=tuple(action_items),
        model=kwargs.pop("model", "gemma4:12b"),
        generated_at=kwargs.pop("generated_at", "2024-02-01T00:00:00+00:00"),
        **kwargs,
    )


def unit(base: Path, name: str, *, body: str = "the quoted span is here") -> Path:
    d = base / name
    d.mkdir(parents=True, exist_ok=True)
    (d / BODY).write_text(body, encoding="utf-8")
    return d


def metadata(unit_dir: Path, **fields) -> None:
    payload = {"kind": "mail", "subject": "a subject", "date": "2024-01-15T09:30:00"}
    payload.update(fields)
    (unit_dir / UNIT_METADATA_FILENAME).write_text(
        json.dumps(payload), encoding="utf-8"
    )


def indexed(root: Path) -> sqlite3.Connection:
    build_index(ArchiveStorage(root))
    conn = sqlite3.connect(index_path(root))
    conn.row_factory = sqlite3.Row
    return conn


# ---------------------------------------------------------------------------
# The tree is the source of truth
# ---------------------------------------------------------------------------


def test_every_unit_is_a_row_whether_or_not_it_was_analysed(tmp_path):
    """id: ADR-0008"""
    analysed = unit(tmp_path, "2024-01-15_0930_a_1001")
    store.save(analysed, analysis(events=[event()]))
    unit(tmp_path, "2024-01-16_0930_b_1002")
    broken = unit(tmp_path, "2024-01-17_0930_c_1003")
    (broken / "analysis.json").write_text("{ not json", encoding="utf-8")

    conn = indexed(tmp_path)
    states = dict(conn.execute("SELECT path, analysis_state FROM units").fetchall())

    assert states["2024-01-15_0930_a_1001"] == STATE_ANALYSED
    assert states["2024-01-16_0930_b_1002"] == STATE_NONE
    # An unreadable analysis is a different finding from no analysis, and the
    # unit is still indexed - dropping it would hide it from every count.
    assert states["2024-01-17_0930_c_1003"] == STATE_UNREADABLE


def test_rebuilding_replaces_rather_than_accumulates(tmp_path):
    """id: ADR-0008"""
    u = unit(tmp_path, "2024-01-15_0930_a_1001")
    store.save(u, analysis(events=[event(), event()]))

    first = indexed(tmp_path).execute("SELECT count(*) FROM events").fetchone()[0]
    second = indexed(tmp_path).execute("SELECT count(*) FROM events").fetchone()[0]

    assert first == second == 2


def test_a_failed_build_leaves_the_previous_index_in_place(tmp_path, monkeypatch):
    """id: ADR-0008"""
    unit(tmp_path, "2024-01-15_0930_a_1001")
    build_index(ArchiveStorage(tmp_path))
    before = index_path(tmp_path).read_bytes()

    import email_to_disk.index.build as build_module

    def explode(*args, **kwargs):
        raise RuntimeError("interrupted mid-build")

    monkeypatch.setattr(build_module, "_insert_threads", explode)
    with pytest.raises(RuntimeError):
        build_index(ArchiveStorage(tmp_path))

    assert index_path(tmp_path).read_bytes() == before


def test_the_build_runs_sqlite_in_the_temporary_folder(tmp_path, monkeypatch):
    """id: W-2026-12-14-sux"""
    archive = tmp_path / "archive"
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    unit(archive, "2024-01-15_0930_a_1001")
    import email_to_disk.index.build as build_module

    opened: list[Path] = []
    real_connect = sqlite3.connect

    def connect(path, *args, **kwargs):
        opened.append(Path(path))
        return real_connect(path, *args, **kwargs)

    monkeypatch.setattr(build_module.tempfile, "tempdir", str(scratch))
    monkeypatch.setattr(build_module.sqlite3, "connect", connect)
    build_index(ArchiveStorage(archive))

    assert opened and all(scratch in path.parents for path in opened)
    assert list(scratch.iterdir()) == []
    assert not list(archive.glob("*.building"))
    units = real_connect(index_path(archive)).execute("SELECT count(*) FROM units")
    assert units.fetchone()[0] == 1


def test_a_failed_copy_leaves_the_previous_index_in_place(tmp_path, monkeypatch):
    """id: W-2026-12-14-sux"""
    unit(tmp_path, "2024-01-15_0930_a_1001")
    build_index(ArchiveStorage(tmp_path))
    before = index_path(tmp_path).read_bytes()
    import email_to_disk.index.build as build_module

    def no_space(*args, **kwargs):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(build_module.shutil, "copyfile", no_space)
    with pytest.raises(OSError):
        build_index(ArchiveStorage(tmp_path))

    assert index_path(tmp_path).read_bytes() == before
    assert not list(tmp_path.glob("*.building"))


# ---------------------------------------------------------------------------
# Indexing must not modify the archive
# ---------------------------------------------------------------------------


def test_indexing_does_not_upgrade_an_older_analysis_in_place(tmp_path):
    """id: ADR-0008"""
    u = unit(tmp_path, "2024-01-15_0930_a_1001")
    store.save(u, analysis(events=[event()]))
    path = u / "analysis.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["schema_version"] = SCHEMA_VERSION - 1
    path.write_text(json.dumps(payload), encoding="utf-8")
    before = path.read_bytes()

    conn = indexed(tmp_path)

    # Read and understood - the migration ran in memory ...
    assert (
        conn.execute("SELECT analysis_state FROM units").fetchone()[0] == STATE_ANALYSED
    )
    assert conn.execute("SELECT count(*) FROM events").fetchone()[0] == 1
    # ... and the file on disk is byte-identical.
    assert path.read_bytes() == before


def test_nothing_in_the_mailbox_changes(tmp_path):
    """id: ADR-0008"""
    u = unit(tmp_path, "2024-01-15_0930_a_1001")
    metadata(u)
    store.save(u, analysis(events=[event()]))
    save_annotations(
        u,
        [
            Annotation(
                source_file=BODY,
                quote="the quoted span",
                note="Resolved by telephone.",
                on="2024-08-14",
                medium="phone",
                created_at="2024-08-15T10:00:00",
            )
        ],
    )

    before = {
        p.relative_to(tmp_path): p.read_bytes()
        for p in sorted(tmp_path.rglob("*"))
        if p.is_file()
    }
    build_index(ArchiveStorage(tmp_path))
    after = {
        p.relative_to(tmp_path): p.read_bytes()
        for p in sorted(tmp_path.rglob("*"))
        if p.is_file() and p.name != index_path(tmp_path).name
    }

    assert after == before


# ---------------------------------------------------------------------------
# Where a unit came from
# ---------------------------------------------------------------------------


def test_source_kind_and_id_come_from_what_acquisition_recorded(tmp_path):
    """id: ADR-0008"""
    mail = unit(tmp_path, "2024-01-15_0930_a_1001")
    metadata(mail, kind="mail", account="work")
    doc = unit(tmp_path, "2024-02-15_0930_b_i1234")
    metadata(doc, kind="document", source_path="/Users/x/Scans")
    chat = unit(tmp_path, "2024-03-15_0930_c_i5678")
    metadata(chat, kind="chat", source_path="/Users/x/WhatsApp")

    rows = dict(
        (r["path"], (r["source_kind"], r["source_id"]))
        for r in indexed(tmp_path).execute(
            "SELECT path, source_kind, source_id FROM units"
        )
    )

    assert rows["2024-01-15_0930_a_1001"] == ("mail", "work")
    assert rows["2024-02-15_0930_b_i1234"] == ("document", "/Users/x/Scans")
    assert rows["2024-03-15_0930_c_i5678"] == ("chat", "/Users/x/WhatsApp")


# ---------------------------------------------------------------------------
# Roles: a record beats a heuristic, in both directions
# ---------------------------------------------------------------------------


def test_document_roles_follow_the_records_not_the_filenames(tmp_path):
    """id: ADR-0008"""
    u = unit(tmp_path, "2024-01-15_0930_a_1001")
    (u / "Bericht.pdf").write_bytes(b"%PDF-")
    (u / "Bericht.pdf.md").write_text("extracted text", encoding="utf-8")
    (u / SIDECAR_MANIFEST_NAME).write_text(
        render_manifest(
            {"Bericht.pdf.md": SidecarRecord(source_file="Bericht.pdf", used_ocr=True)}
        ),
        encoding="utf-8",
    )
    (u / "unit_summary.md").write_text("# summary", encoding="utf-8")
    # The name render wrote before feature 29. A leftover is still ours.
    (u / "email_summary.md").write_text("# older summary", encoding="utf-8")
    (u / "annotations.json").write_text("{}", encoding="utf-8")
    metadata(u)
    store.save(u, analysis())

    rows = dict(
        (r["filename"], r["role"])
        for r in indexed(tmp_path).execute("SELECT filename, role FROM documents")
    )

    assert rows["Bericht.pdf"] == ROLE_INPUT
    assert rows[BODY] == ROLE_INPUT
    assert rows["Bericht.pdf.md"] == ROLE_SIDECAR
    assert rows["unit_summary.md"] == ROLE_GENERATED
    assert rows["email_summary.md"] == ROLE_GENERATED
    assert rows["analysis.json"] == ROLE_GENERATED
    assert rows["annotations.json"] == ROLE_GENERATED
    assert rows[UNIT_METADATA_FILENAME] == ROLE_GENERATED
    assert rows[SIDECAR_MANIFEST_NAME] == ROLE_GENERATED


def test_a_recorded_sidecar_keeps_what_the_extractor_knew(tmp_path):
    """id: ADR-0008"""
    u = unit(tmp_path, "2024-01-15_0930_a_1001")
    (u / "Scan.pdf.md").write_text("text", encoding="utf-8")
    (u / SIDECAR_MANIFEST_NAME).write_text(
        render_manifest(
            {
                "Scan.pdf.md": SidecarRecord(
                    source_file="Scan.pdf", extractor="ocr", used_ocr=True
                )
            }
        ),
        encoding="utf-8",
    )

    row = (
        indexed(tmp_path)
        .execute(
            "SELECT used_ocr, extractor, source_file FROM documents WHERE filename = 'Scan.pdf.md'"
        )
        .fetchone()
    )

    assert (row["used_ocr"], row["extractor"], row["source_file"]) == (
        1,
        "ocr",
        "Scan.pdf",
    )


def test_an_unrecorded_sidecar_has_unknown_ocr_not_false(tmp_path):
    """id: ADR-0008"""
    u = unit(tmp_path, "2024-01-15_0930_a_1001")
    (u / "Scan.pdf").write_bytes(b"%PDF-")
    (u / "Scan.pdf.md").write_text("text", encoding="utf-8")

    row = (
        indexed(tmp_path)
        .execute("SELECT used_ocr FROM documents WHERE filename = 'Scan.pdf.md'")
        .fetchone()
    )

    # Converted before the manifest existed. `report` can still derive this from
    # the sidecar's own OCR markers; a stored 0 would look like a recorded no.
    assert row["used_ocr"] is None


def test_an_imported_markdown_is_an_input_however_it_is_named(tmp_path):
    """id: ADR-0008"""
    u = unit(tmp_path, "2024-02-15_0930_b_i1234")
    (u / "Angebot.md").write_text("an offer", encoding="utf-8")
    (u / "Angebot_final.md").write_text("the final offer", encoding="utf-8")
    metadata(
        u,
        kind="document",
        source_path="/Users/x/Angebote",
        documents=["Angebot.md", "Angebot_final.md"],
    )

    rows = dict(
        (r["filename"], r["role"])
        for r in indexed(tmp_path).execute("SELECT filename, role FROM documents")
    )

    # Feature 12's exact shape: `Angebot_final.md` looks like a translation of
    # `Angebot.md` and is not. The import record settles it.
    assert rows["Angebot.md"] == ROLE_INPUT
    assert rows["Angebot_final.md"] == ROLE_INPUT


# ---------------------------------------------------------------------------
# Facts
# ---------------------------------------------------------------------------


def test_events_actors_participants_and_action_items_become_rows(tmp_path):
    """id: ADR-0008"""
    u = unit(tmp_path, "2024-01-15_0930_a_1001")
    store.save(
        u,
        analysis(
            events=[
                event(
                    kind=EventKind.PAYMENT,
                    amount=1234.5,
                    currency="EUR",
                    actors=("A. Mueller", "Anna"),
                ),
                event(kind=EventKind.DEADLINE, date="2024-04"),
            ],
            action_items=[
                ActionItem(
                    description="send the invoice",
                    owner="Anna",
                    due="2024-04-01",
                    source=SourceRef(file=BODY, quote="the quoted span"),
                )
            ],
            participants=(
                Participant("Anna", "anna@example.test", "sender"),
                Participant("Bob", "bob@example.test", "recipient"),
            ),
        ),
    )

    conn = indexed(tmp_path)
    payment = conn.execute("SELECT * FROM events WHERE kind = 'payment'").fetchone()

    assert (payment["amount"], payment["currency"]) == (1234.5, "EUR")
    assert conn.execute("SELECT count(*) FROM events").fetchone()[0] == 2
    assert sorted(r[0] for r in conn.execute("SELECT actor FROM event_actors")) == [
        "A. Mueller",
        "Anna",
    ]
    assert conn.execute("SELECT count(*) FROM participants").fetchone()[0] == 2
    assert conn.execute("SELECT count(*) FROM action_items").fetchone()[0] == 1


def test_a_citation_to_a_file_that_is_not_there_stays_visible(tmp_path):
    """id: ADR-0008"""
    u = unit(tmp_path, "2024-01-15_0930_a_1001")
    store.save(
        u,
        analysis(
            events=[
                event(source=SourceRef(file=BODY, quote="q")),
                event(source=SourceRef(file="Nowhere.pdf.md", quote="q")),
            ]
        ),
    )

    rows = dict(
        (r["source_file"], r["document_id"])
        for r in indexed(tmp_path).execute(
            "SELECT source_file, document_id FROM events"
        )
    )

    assert rows[BODY] is not None
    # The row is kept and the cited name with it: a null join is the finding.
    assert rows["Nowhere.pdf.md"] is None


def test_unrecorded_inference_locality_stays_null(tmp_path):
    """id: ADR-0008"""
    unknown = unit(tmp_path, "2024-01-15_0930_a_1001")
    store.save(unknown, analysis(inference_local=None))
    known = unit(tmp_path, "2024-01-16_0930_b_1002")
    store.save(known, analysis(inference_local=True))

    rows = dict(
        (r["path"], r["inference_local"])
        for r in indexed(tmp_path).execute("SELECT path, inference_local FROM units")
    )

    assert rows["2024-01-15_0930_a_1001"] is None
    assert rows["2024-01-16_0930_b_1002"] == 1


# ---------------------------------------------------------------------------
# Edges and search
# ---------------------------------------------------------------------------


def test_reply_edges_point_at_the_parent_unit(tmp_path):
    """id: ADR-0008"""
    parent = unit(tmp_path, "2024-01-15_0930_a_1001")
    metadata(parent, message_id="<one@example.test>")
    child = unit(tmp_path, "2024-01-16_0930_b_1002")
    metadata(child, message_id="<two@example.test>", in_reply_to=["<one@example.test>"])

    conn = indexed(tmp_path)
    rows = {
        r["path"]: (r["parent_path"], r["reason"])
        for r in conn.execute(
            """
            SELECT u.path AS path, p.path AS parent_path, t.reason AS reason
            FROM threads t
            JOIN units u ON u.id = t.unit_id
            LEFT JOIN units p ON p.id = t.parent_unit_id
            """
        )
    }

    assert rows["2024-01-16_0930_b_1002"][0] == "2024-01-15_0930_a_1001"
    assert rows["2024-01-15_0930_a_1001"][0] is None


def test_the_reported_reply_edge_count_counts_edges_not_units(tmp_path):
    """Bug 56: `threads` holds one row per unit, parent or not, and the report
    printed that row count under the label "reply edges" - so the number equalled
    the unit count in every run and could never move. Three units, one edge.

    id: ADR-0008
    """
    parent = unit(tmp_path, "2024-01-15_0930_a_1001")
    metadata(parent, message_id="<one@example.test>")
    child = unit(tmp_path, "2024-01-16_0930_b_1002")
    metadata(child, message_id="<two@example.test>", in_reply_to=["<one@example.test>"])
    orphan = unit(tmp_path, "2024-01-17_0930_c_1003")
    metadata(
        orphan, message_id="<three@example.test>", in_reply_to=["<gone@example.test>"]
    )

    stats = build_index(ArchiveStorage(tmp_path))

    assert stats.thread_rows == 3
    assert stats.reply_edges == 1
    assert stats.dangling_edges == 1


def test_a_thread_gap_is_stored_so_query_does_not_rebuild_the_graph(tmp_path):
    """Feature 19's two reasons, most specific first, recorded on the row.

    A dangling parent is also a missing ancestor of its thread; storing the
    vaguer reason on that message would make the specific branch unreachable.

    id: ADR-0008
    """
    parent = unit(tmp_path, "2024-01-15_0930_a_1001")
    metadata(
        parent, message_id="<one@example.test>", in_reply_to=["<gone@example.test>"]
    )
    child = unit(tmp_path, "2024-01-16_0930_b_1002")
    metadata(child, message_id="<two@example.test>", in_reply_to=["<one@example.test>"])
    root = unit(tmp_path, "2024-01-17_0930_c_1003")
    metadata(root, message_id="<three@example.test>")

    conn = indexed(tmp_path)
    reasons = dict(
        conn.execute(
            """
            SELECT u.path, t.uncertain_because
            FROM threads t JOIN units u ON u.id = t.unit_id
            """
        )
    )

    assert "outside the archive" in reasons["2024-01-15_0930_a_1001"]
    assert "thread references" in reasons["2024-01-16_0930_b_1002"]
    assert "outside the archive" not in reasons["2024-01-16_0930_b_1002"]
    assert reasons["2024-01-17_0930_c_1003"] == ""


def test_full_text_search_finds_a_quote_and_a_description(tmp_path):
    """id: ADR-0008"""
    u = unit(tmp_path, "2024-01-15_0930_a_1001")
    store.save(
        u,
        analysis(
            events=[
                event(
                    description="Rechnung 4711 was disputed",
                    source=SourceRef(file=BODY, quote="strittige Rechnung"),
                )
            ]
        ),
    )

    conn = indexed(tmp_path)
    if (
        not conn.execute("SELECT value FROM meta WHERE key = 'fts'").fetchone()[0]
        == "yes"
    ):
        pytest.skip("this SQLite has no FTS5")

    fields = sorted(
        r[0] for r in conn.execute("SELECT field FROM fts WHERE fts MATCH 'Rechnung'")
    )

    # The subject matches too - it is indexed alongside the facts, which is
    # what makes "from sender X, mentioning Y" one query rather than two.
    assert fields == ["description", "quote", "subject"]


# ---------------------------------------------------------------------------
# Command
# ---------------------------------------------------------------------------


def test_index_command_writes_the_database_and_reports(tmp_path, capsys, settings_for):
    """id: ADR-0008"""
    u = unit(tmp_path, "2024-01-15_0930_a_1001")
    store.save(u, analysis(events=[event()]))

    run_index(settings_for(tmp_path))

    out = capsys.readouterr().out
    assert index_path(tmp_path).exists()
    assert "units" in out and "events" in out


def test_the_index_is_stamped_with_its_version(tmp_path):
    """id: ADR-0008"""
    unit(tmp_path, "2024-01-15_0930_a_1001")
    conn = indexed(tmp_path)

    stamped = dict(conn.execute("SELECT key, value FROM meta").fetchall())

    assert stamped["index_version"] == str(INDEX_VERSION)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == INDEX_VERSION


def test_annotations_are_inserted_as_rows(tmp_path):
    """id: ADR-0008"""
    u = unit(tmp_path, "2024-01-15_0930_a_1001")
    store.save(u, analysis(events=[event()]))
    save_annotations(
        u,
        [
            Annotation(
                source_file=BODY,
                quote="the quoted span",
                note="Resolved by telephone.",
                on="2024-08-14",
                medium="phone",
                participants=("Anna",),
                created_at="2024-08-15T10:00:00",
            ),
            Annotation(
                source_file=BODY,
                quote="a span nobody cited",
                note="Dangles.",
                created_at="2024-08-15T10:00:00",
            ),
        ],
    )

    conn = indexed(tmp_path)
    rows = conn.execute(
        "SELECT quote, dangling, medium, note FROM annotations ORDER BY quote"
    ).fetchall()

    assert [(r["quote"], r["dangling"], r["medium"], r["note"]) for r in rows] == [
        ("a span nobody cited", 1, "", "Dangles."),
        ("the quoted span", 0, "phone", "Resolved by telephone."),
    ]


def test_a_build_walks_the_archive_and_reads_each_unit_metadata_once(
    tmp_path, monkeypatch
):
    """id: ADR-0008"""
    for name in ("2024-01-15_0930_a_1001", "2024-01-16_0930_b_1002"):
        metadata(unit(tmp_path, name))
    walks: list[int] = []
    reads: list[Path] = []
    walk, read = ArchiveStorage.list_unit_dirs, ArchiveStorage.load_unit_metadata

    def counted_walk(self):
        walks.append(1)
        return walk(self)

    def counted_read(unit_dir, **kwargs):
        reads.append(unit_dir)
        return read(unit_dir, **kwargs)

    monkeypatch.setattr(ArchiveStorage, "list_unit_dirs", counted_walk)
    monkeypatch.setattr(
        ArchiveStorage, "load_unit_metadata", staticmethod(counted_read)
    )
    conn = indexed(tmp_path)

    assert conn.execute("SELECT count(*) FROM units").fetchone()[0] == 2
    assert len(walks) == 1
    assert len(reads) == len(set(reads)) == 2
