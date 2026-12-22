"""corpus serve: loopback gate, people workshop, QuerySpec. No live socket."""

from __future__ import annotations

import json

import pytest

from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.index.build import build_index
from email_to_disk.index.people import MANUAL_PEOPLE_FILENAME
from email_to_disk.analysis.schema import Participant
from email_to_disk.serve.bind import BindNotAllowed, listen_address
from email_to_disk.serve.http import ServeRequest, dispatch
from tests.test_index_query import event, unit


def _req(method, path, body=None, headers=None, host="127.0.0.1", port=8765):
    hdrs = {"Host": f"{host}:{port}"}
    if headers:
        hdrs.update(headers)
    raw = b""
    if body is not None:
        raw = json.dumps(body).encode("utf-8")
    return ServeRequest(method, path, raw, hdrs)


def _archive(tmp_path):
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Anna Beispiel", "anna@example.test", "sender")],
        [
            event(actors=("Menu 1",)),
            event(actors=("Menu 1",)),
            event(actors=("die Sachbearbeiterin",)),
            event(actors=("die Sachbearbeiterin",)),
            event(actors=("die Sachbearbeiterin",)),
        ],
    )
    build_index(ArchiveStorage(tmp_path))
    (tmp_path / MANUAL_PEOPLE_FILENAME).write_text(
        json.dumps(
            {
                "people": [
                    {"name": "Menu 1", "aliases": ["Menu 1"]},
                    {
                        "name": "die Sachbearbeiterin",
                        "aliases": ["die Sachbearbeiterin"],
                    },
                ],
                "review": [],
                "ignore": [],
            }
        ),
        encoding="utf-8",
    )
    return tmp_path


def test_non_loopback_bind_is_refused(monkeypatch):
    """id: ADR-0009"""
    monkeypatch.delenv("CORPUS_SERVE_CONTAINER", raising=False)
    try:
        listen_address("0.0.0.0", 8765)
    except BindNotAllowed as exc:
        assert "0.0.0.0" in str(exc)
        assert "loopback" in str(exc).lower()
    else:
        raise AssertionError("0.0.0.0 must not bind")
    try:
        listen_address("192.168.1.4", 80)
    except BindNotAllowed:
        pass
    else:
        raise AssertionError("LAN bind must not succeed")
    host, port = listen_address("127.0.0.1", 8765)
    assert host == "127.0.0.1"
    assert port == 8765
    listen_address("localhost", 8765)
    listen_address("::1", 8765)


def test_foreign_host_header_is_forbidden(tmp_path):
    """id: ADR-0009"""
    root = _archive(tmp_path)
    response = dispatch(
        root,
        _req("GET", "/api/people", headers={"Host": "example.com"}),
    )
    assert response.status == 403


def test_cross_origin_post_is_forbidden(tmp_path):
    """id: ADR-0009"""
    root = _archive(tmp_path)
    response = dispatch(
        root,
        _req(
            "POST",
            "/api/people/ignore",
            {"name": "Menu 1"},
            headers={"Origin": "http://evil.example"},
        ),
    )
    assert response.status == 403
    payload = json.loads((root / MANUAL_PEOPLE_FILENAME).read_text(encoding="utf-8"))
    names = {row["name"] for row in payload["people"]}
    assert "Menu 1" in names


def test_people_queue_keep_and_ignore(tmp_path):
    """id: ADR-0009"""
    root = _archive(tmp_path)
    listed = dispatch(root, _req("GET", "/api/people"))
    assert listed.status == 200
    body = json.loads(listed.body)
    names = {item["name"] for item in body["queue_items"]}
    assert names == {"Menu 1", "die Sachbearbeiterin"}
    assert body["queue"] == len(body["queue_items"])
    assert body["has_index"] is True
    assert "index" not in body

    kept = dispatch(
        root,
        _req("POST", "/api/people/keep", {"name": "die Sachbearbeiterin"}),
    )
    assert kept.status == 200
    ignored = dispatch(root, _req("POST", "/api/people/ignore", {"name": "Menu 1"}))
    assert ignored.status == 200
    payload = json.loads((root / MANUAL_PEOPLE_FILENAME).read_text(encoding="utf-8"))
    people = payload["people"]
    assert len(people) == 1
    assert people[0]["name"] == "die Sachbearbeiterin"
    assert people[0]["kept"] is True
    assert "Menu 1" in payload["ignore"]
    after = json.loads(dispatch(root, _req("GET", "/api/people")).body)
    assert after["queue"] == 0


def test_editor_saves_notes_and_moves_status(tmp_path):
    """id: ADR-0009"""
    root = _archive(tmp_path)
    dispatch(root, _req("POST", "/api/people/keep", {"name": "Menu 1"}))
    saved = dispatch(
        root,
        _req(
            "POST",
            "/api/people/save",
            {
                "name": "Menu 1",
                "aliases": ["Menu 1"],
                "notes": "not a person — OCR",
                "display": "Menu 1",
            },
        ),
    )
    assert saved.status == 200, saved.body
    payload = json.loads((root / MANUAL_PEOPLE_FILENAME).read_text(encoding="utf-8"))
    person = next(row for row in payload["people"] if row["name"] == "Menu 1")
    assert person["notes"] == "not a person — OCR"
    moved = dispatch(
        root,
        _req("POST", "/api/people/status", {"name": "Menu 1", "status": "ignore"}),
    )
    assert moved.status == 200, moved.body
    payload = json.loads((root / MANUAL_PEOPLE_FILENAME).read_text(encoding="utf-8"))
    assert "Menu 1" in payload["ignore"]
    assert all(row["name"] != "Menu 1" for row in payload["people"])


def test_same_origin_post_is_allowed(tmp_path):
    """id: ADR-0009"""
    root = _archive(tmp_path)
    response = dispatch(
        root,
        _req(
            "POST",
            "/api/people/ignore",
            {"name": "Menu 1"},
            headers={"Origin": "https://127.0.0.1:8765"},
        ),
    )
    assert response.status == 200


def test_query_is_clickable_queryspec(tmp_path):
    """id: ADR-0009"""
    root = _archive(tmp_path)
    response = dispatch(
        root,
        _req("POST", "/api/query", {"text": "quoted"}),
    )
    assert response.status == 200
    body = json.loads(response.body)
    assert body["matched_units"] >= 1
    assert "records" in body["units"][0]
    assert body["units"][0]["gist"] == "a gist"
    assert "offset" in body

    saved = dispatch(
        root,
        _req("POST", "/api/query/save", {"name": "quoted-span", "text": "quoted"}),
    )
    assert saved.status == 200
    listed = dispatch(root, _req("GET", "/api/queries"))
    assert "quoted-span" in json.loads(listed.body)["names"]


def test_query_pages_and_opens_a_unit(tmp_path):
    """id: ADR-0009"""
    from tests.test_index_query import corpus

    root = corpus(tmp_path)
    first = dispatch(root, _req("POST", "/api/query", {"limit": 1, "offset": 0}))
    assert first.status == 200, first.body
    page0 = json.loads(first.body)
    second = dispatch(root, _req("POST", "/api/query", {"limit": 1, "offset": 1}))
    page1 = json.loads(second.body)
    assert page0["matched_units"] == page1["matched_units"]
    assert page0["units"][0]["path"] != page1["units"][0]["path"]
    path = page0["units"][0]["path"]
    detail = dispatch(root, _req("GET", f"/api/unit?path={path}"))
    assert detail.status == 200, detail.body
    body = json.loads(detail.body)
    assert body["path"] == path
    assert body["body"] == "the quoted span"
    assert "summary" in body
    assert "excerpt" in body
    kinds = {row["filename"]: row["kind"] for row in body["files"]}
    assert kinds["message_body.txt"] == "body"
    refused = dispatch(root, _req("GET", "/api/unit?path=../outside"))
    assert refused.status == 400


def test_two_absence_questions_are_refused(tmp_path):
    """id: ADR-0009"""
    root = _archive(tmp_path)
    response = dispatch(
        root,
        _req(
            "POST",
            "/api/query",
            {"unanswered": True, "says_attached": True},
        ),
    )
    assert response.status == 400
    assert b"separate questions" in response.body


def _workshop_js(root):
    chunks = []
    for name in (
        "util.js",
        "lookups.js",
        "people.js",
        "who.js",
        "query.js",
        "import.js",
        "redo.js",
        "timeline.js",
        "app.js",
    ):
        response = dispatch(root, _req("GET", f"/static/{name}"))
        assert response.status == 200, name
        chunks.append(response.body.decode("utf-8"))
    return "\n".join(chunks)


def test_workshop_page_is_packaged(tmp_path):
    """id: ADR-0009"""
    response = dispatch(tmp_path, _req("GET", "/classic"))
    assert response.status == 200
    assert b"People" in response.body
    assert b"Previous" in response.body
    assert b"These are two different people" in response.body
    assert b"Address" in response.body
    assert b'type="module"' in response.body
    css = dispatch(tmp_path, _req("GET", "/static/app.css"))
    assert css.status == 200
    assert css.content_type.startswith("text/css")
    listed = dispatch(tmp_path, _req("GET", "/classic/list"))
    assert listed.status == 200
    text = _workshop_js(tmp_path)
    assert "ArrowLeft" in text
    assert "ArrowRight" in text
    assert "state.cursor" in text
    assert "state.people.index" not in text
    assert "state.picked" in text
    assert "All on this message" in text
    assert b"merge-filter" in response.body
    assert b"merge-target" not in response.body
    assert b"stays on that" not in response.body
    assert b"editor-notes" in response.body
    assert b"editor-bucket" in response.body
    assert b"editor-identities" in response.body
    assert b"editor-add-alias" in response.body
    assert b"Apply status" in response.body
    assert "renderMergeList" in text
    assert "previousName !== item.name" not in text
    assert '$("merge-panel").hidden = true' not in text
    assert "showMergePanel(false)" not in text
    assert "if (!wasOpen)" in text
    assert "function reloadView" in text
    assert 'if (!$("merge-panel").hidden) $("merge-filter").focus()' in text
    assert "who-name" in text
    assert "state.stayName" not in text
    assert "/api/people/detach" in text
    assert "listMergeSides" in text
    assert "editorMergeCandidates" in text
    assert 'row.kind === "review"' in text
    assert b"Stubs and review spellings" in response.body
    assert b'id="card-quotes"' in response.body
    assert b"editor-quotes" not in response.body
    assert "editor-quotes" not in text
    assert b"q-person-filter" in response.body
    assert b"q-role-sender" in response.body
    assert b"q-role-recipient" in response.body
    assert b"q-role-mentioned" in response.body
    assert b'id="q-kinds"' in response.body
    assert b'id="q-sources"' in response.body
    assert b'id="q-registers"' in response.body
    assert b"q-grain-documents" in response.body
    assert b"q-grain-records" in response.body
    assert b"q-grain-knowledge" in response.body
    assert b"q-register-block" in response.body
    assert b"The shelf is on the right" in response.body
    assert b'name="kind"' not in response.body
    assert b"Previous page" in response.body
    assert b"query-pager" in response.body
    assert b"query-results" in response.body
    assert b"pane-detail" in response.body
    assert b"more-filters" in response.body
    assert b"Saved queries" in response.body
    assert b'type="submit"' in response.body
    assert b"minmax(16rem, 22rem)" in css.body
    assert b"nav-import" in response.body
    assert b"imp-process" in response.body
    assert b"Import mail" in response.body
    assert b"imp-url-path" in response.body
    assert b"q-sender" not in response.body
    assert "openUnit" in text
    assert "/api/refile" in text
    assert "unit-refile-knowledge" in text
    assert "File as knowledge" in text
    assert "File as correspondence" in text
    assert "showModal" in text
    assert "htmlFile && !bodyText" in text
    assert "hitHeading" in text
    assert "formatWhen" in text
    assert 'target="_blank"' not in text
    assert "bindChipsOnce" in text
    assert "syncChipPressed" in text
    assert "root.dataset.bound" in text
    assert "actTopic" in text
    assert 'row.kind !== "topic"' in text
    assert "/api/file" in text
    assert "/api/import" in text
    assert "q-role-sender" in text
    assert "renderRecordHits" in text
    assert 'payload.registers = ["correspondence"]' in text
    assert 'payload.registers = ["knowledge"]' in text
    assert "await runQuery()" in text
    assert "/api/timeline" in text
    assert "/api/annotate" in text
    assert "data-save-note" in text
    assert "no quote to attach a note to" in text
    assert "loadTimeline" in text
    assert b"shell" in response.body
    assert b"pane-detail" in response.body
    assert b"unit-modal" in response.body
    assert b"unit-close" in response.body
    assert b"topic-actions" in response.body
    assert b"btn-topic-place" not in response.body
    assert b"keep-add" in response.body
    assert b"keep-address-row" in response.body
    assert b"picked-summary" in response.body
    assert b"This is that person" in response.body
    assert b"Person or place" not in response.body
    assert b"mentioned, sender, or recipient" in response.body
    assert b"nav-redo" in response.body
    assert "loadRedo" in text
    assert b"nav-timeline" in response.body
    assert b"timeline-spine" in response.body
    assert b"nav-redo" in response.body
    assert b"btn-reanalyze" in response.body
    assert b"editor-status-line" in response.body
    assert "90vw" in dispatch(tmp_path, _req("GET", "/static/app.css")).body.decode(
        "utf-8"
    )
    redo = dispatch(tmp_path, _req("GET", "/classic/redo"))
    assert redo.status == 200
    assert b"Convert" in redo.body
    assert b"Summarize" in redo.body
    timeline = dispatch(tmp_path, _req("GET", "/classic/timeline"))
    assert timeline.status == 200
    assert b"timeline-spine" in timeline.body
    imported = dispatch(tmp_path, _req("GET", "/classic/import"))
    assert imported.status == 200
    assert b"Import mail" in imported.body
    assert b"imp-files-path" in imported.body


def test_query_sender_is_the_header_not_a_mention(tmp_path):
    """The people picker can ask sender/recipient; that is not the mention join.

    id: ADR-0009
    """
    root = _archive(tmp_path)
    by_sender = dispatch(
        root, _req("POST", "/api/query", {"sender": "anna@example.test"})
    )
    by_mention = dispatch(root, _req("POST", "/api/query", {"person": "Menu 1"}))
    assert by_sender.status == 200, by_sender.body
    assert by_mention.status == 200, by_mention.body
    sender_hits = json.loads(by_sender.body)
    mention_hits = json.loads(by_mention.body)
    assert sender_hits["matched_units"] >= 1
    assert mention_hits["matched_units"] >= 1


def test_empty_query_lists_the_shelf(tmp_path):
    """id: ADR-0009"""
    root = _archive(tmp_path)
    response = dispatch(root, _req("POST", "/api/query", {}))
    assert response.status == 200, response.body
    body = json.loads(response.body)
    assert body["matched_units"] >= 1
    assert body["units"]


def test_workshop_knowledge_register_hides_mail(tmp_path):
    """id: ADR-0009"""
    from email_to_disk.archive.units import UNIT_METADATA_FILENAME

    root = _archive(tmp_path)
    folder = unit(root, "2024-02-01_handbook_k1", events=(), subject="Opening hours")
    meta_path = folder / UNIT_METADATA_FILENAME
    payload = json.loads(meta_path.read_text(encoding="utf-8"))
    payload["kind"] = "document"
    payload["register"] = "knowledge"
    meta_path.write_text(json.dumps(payload), encoding="utf-8")
    build_index(ArchiveStorage(root))
    letters = json.loads(
        dispatch(
            root, _req("POST", "/api/query", {"registers": ["correspondence"]})
        ).body
    )
    books = json.loads(
        dispatch(root, _req("POST", "/api/query", {"registers": ["knowledge"]})).body
    )
    assert letters["matched_units"] >= 1
    assert all(row["subject"] != "Opening hours" for row in letters["units"])
    assert books["matched_units"] == 1
    assert books["units"][0]["subject"] == "Opening hours"


def test_workshop_import_files_writes_only_inside_the_archive(tmp_path, settings_for):
    """id: ADR-0009"""
    root = tmp_path / "archive"
    root.mkdir()
    source = tmp_path / "docs"
    source.mkdir()
    (source / "hours.txt").write_text(
        "Opening hours eight to sixteen.", encoding="utf-8"
    )
    response = dispatch(
        root,
        _req(
            "POST",
            "/api/import",
            {
                "kind": "files",
                "source": str(source),
                "knowledge": True,
                "process": False,
            },
        ),
        settings=settings_for(root),
    )
    assert response.status == 200, response.body
    body = json.loads(response.body)
    assert body["kind"] == "files"
    assert len(body["created"]) == 1
    assert not body["processed"]
    refused = dispatch(
        root,
        _req("POST", "/api/import", {"kind": "files", "source": ""}),
        settings=settings_for(root),
    )
    assert refused.status == 400


def test_workshop_import_imap_uses_the_exporter(tmp_path, settings_for, monkeypatch):
    """id: ADR-0009"""
    seen: list[str] = []

    def fake_export(settings):
        seen.append(str(settings.output_dir))
        return ["acct/folder/2024-01-15_0930_a_1001"]

    monkeypatch.setattr(
        "email_to_disk.acquire.mail_exporter.export_emails",
        fake_export,
    )
    root = tmp_path / "archive"
    root.mkdir()
    response = dispatch(
        root,
        _req("POST", "/api/import", {"kind": "imap", "process": False}),
        settings=settings_for(root),
    )
    assert response.status == 200, response.body
    body = json.loads(response.body)
    assert body["created"] == ["acct/folder/2024-01-15_0930_a_1001"]
    assert seen


def test_lookups_are_the_python_vocabulary(tmp_path):
    """id: ADR-0009"""
    from email_to_disk.analysis.schema import EventKind
    from email_to_disk.archive.units import REGISTERS, UnitKind
    from email_to_disk.index.people_edit import PERSON_STATUSES, TOPIC_KINDS

    response = dispatch(tmp_path, _req("GET", "/api/lookups"))
    assert response.status == 200
    body = json.loads(response.body)
    assert [row["value"] for row in body["event_kinds"]] == [
        member.value for member in EventKind
    ]
    assert {row["value"] for row in body["source_kinds"]} == {
        member.value for member in UnitKind
    }
    assert [row["value"] for row in body["registers"]] == list(REGISTERS)
    assert "email" not in {row["value"] for row in body["source_kinds"]}
    assert [row["value"] for row in body["topic_kinds"]] == list(TOPIC_KINDS)
    assert [row["value"] for row in body["person_statuses"]] == [
        value for value, _label in PERSON_STATUSES
    ]


def test_the_flag_is_wired_to_the_command():
    """id: ADR-0009"""
    from email_to_disk.cli import build_parser

    parsed = build_parser().parse_args(
        ["serve", "--bind", "127.0.0.1", "--port", "9000"]
    )
    assert parsed.bind_host == "127.0.0.1"
    assert parsed.bind_port == 9000


def test_serve_bind_dest_is_not_llm_host():
    """`--bind` must not clobber llm.host via CLI_ARG_MAPPING (the --force trap).

    id: ADR-0009
    """
    from email_to_disk.cli import build_parser
    from email_to_disk.settings import CLI_ARG_MAPPING

    parsed = build_parser().parse_args(["serve", "--bind", "localhost"])
    assert parsed.bind_host == "localhost"
    assert "bind_host" not in CLI_ARG_MAPPING
    assert not hasattr(parsed, "host")


def _review_archive(tmp_path):
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Anna", "one@example.test", "sender")],
        [event(actors=("Anna",)), event(actors=("Anna",))],
    )
    unit(
        tmp_path,
        "2024-02-15_0930_b_1002",
        [Participant("Anna", "two@example.test", "sender")],
        [event(actors=("Anna",)), event(actors=("Anna",))],
    )
    build_index(ArchiveStorage(tmp_path))
    (tmp_path / MANUAL_PEOPLE_FILENAME).write_text(
        json.dumps(
            {
                "people": [],
                "review": [{"value": "Anna", "resolution": "ambiguous", "mentions": 4}],
                "ignore": [],
            }
        ),
        encoding="utf-8",
    )
    return tmp_path


def test_review_attach_writes_one_person(tmp_path):
    """id: ADR-0009"""
    root = _review_archive(tmp_path)
    listed = json.loads(dispatch(root, _req("GET", "/api/people")).body)
    assert listed["queue_items"][0]["kind"] == "review"
    assert any(row["status"] == "review" for row in listed["directory"])
    card = json.loads(dispatch(root, _req("GET", "/api/people/card?name=Anna")).body)
    addresses = {row["address"] for row in card["identities"]}
    assert addresses == {"one@example.test", "two@example.test"}
    attached = dispatch(
        root,
        _req(
            "POST",
            "/api/people/attach",
            {"name": "Anna", "address": "one@example.test"},
        ),
    )
    assert attached.status == 200
    payload = json.loads((root / MANUAL_PEOPLE_FILENAME).read_text(encoding="utf-8"))
    assert payload["review"] == []
    assert "one@example.test" in payload["people"][0]["aliases"]
    assert payload["people"][0]["kept"] is True


def test_keep_accepts_several_addresses(tmp_path):
    """id: ADR-0009"""
    root = _archive(tmp_path)
    kept = dispatch(
        root,
        _req(
            "POST",
            "/api/people/keep",
            {
                "name": "die Sachbearbeiterin",
                "address": "one@example.test",
                "addresses": ["two@example.test"],
            },
        ),
    )
    assert kept.status == 200
    payload = json.loads((root / MANUAL_PEOPLE_FILENAME).read_text(encoding="utf-8"))
    person = next(
        row for row in payload["people"] if row["name"] == "die Sachbearbeiterin"
    )
    assert "one@example.test" in person["aliases"]
    assert "two@example.test" in person["aliases"]


def test_detach_drops_an_alias_through_the_workshop(tmp_path):
    """id: ADR-0009"""
    root = _archive(tmp_path)
    saved = dispatch(
        root,
        _req(
            "POST",
            "/api/people/save",
            {
                "name": "die Sachbearbeiterin",
                "aliases": ["die Sachbearbeiterin", "Anna B"],
            },
        ),
    )
    assert saved.status == 200
    detached = dispatch(
        root,
        _req(
            "POST",
            "/api/people/detach",
            {"name": "die Sachbearbeiterin", "alias": "Anna B"},
        ),
    )
    assert detached.status == 200
    payload = json.loads((root / MANUAL_PEOPLE_FILENAME).read_text(encoding="utf-8"))
    person = next(
        row for row in payload["people"] if row["name"] == "die Sachbearbeiterin"
    )
    assert "Anna B" not in person["aliases"]
    assert any(row["name"] == "Anna B" for row in payload["people"])


def test_review_distinct_leaves_the_spelling_unresolved(tmp_path):
    """id: ADR-0009"""
    root = _review_archive(tmp_path)
    response = dispatch(
        root,
        _req("POST", "/api/people/distinct", {"name": "Anna"}),
    )
    assert response.status == 200
    payload = json.loads((root / MANUAL_PEOPLE_FILENAME).read_text(encoding="utf-8"))
    assert payload["review"] == []
    assert payload["people"] == []
    assert payload["distinct"] == ["Anna"]
    after = json.loads(dispatch(root, _req("GET", "/api/people")).body)
    assert after["queue"] == 0
    assert after["distinct"] == 1


def test_review_merge_into_an_existing_person(tmp_path):
    """id: ADR-0009"""
    root = _review_archive(tmp_path)
    payload = json.loads((root / MANUAL_PEOPLE_FILENAME).read_text(encoding="utf-8"))
    payload["people"] = [{"name": "Anna B", "aliases": ["Anna B", "one@example.test"]}]
    (root / MANUAL_PEOPLE_FILENAME).write_text(json.dumps(payload), encoding="utf-8")
    merged = dispatch(
        root,
        _req("POST", "/api/people/merge", {"source": "Anna", "target": "Anna B"}),
    )
    assert merged.status == 200, merged.body
    saved = json.loads((root / MANUAL_PEOPLE_FILENAME).read_text(encoding="utf-8"))
    assert saved["review"] == []
    assert "Anna" in saved["people"][0]["aliases"]


def test_status_moves_review_to_a_stub_through_the_workshop(tmp_path):
    """id: ADR-0009"""
    root = _review_archive(tmp_path)
    payload = json.loads((root / MANUAL_PEOPLE_FILENAME).read_text(encoding="utf-8"))
    payload["people"] = [{"name": "Anna B", "aliases": ["Anna B"], "kept": True}]
    (root / MANUAL_PEOPLE_FILENAME).write_text(json.dumps(payload), encoding="utf-8")
    moved = dispatch(
        root,
        _req("POST", "/api/people/status", {"name": "Anna", "status": "stub"}),
    )
    assert moved.status == 200, moved.body
    saved = json.loads((root / MANUAL_PEOPLE_FILENAME).read_text(encoding="utf-8"))
    assert saved["review"] == []
    stub = next(row for row in saved["people"] if row["name"] == "Anna")
    assert stub.get("kept") is not True
    merged = dispatch(
        root,
        _req("POST", "/api/people/merge", {"source": "Anna", "target": "Anna B"}),
    )
    assert merged.status == 200, merged.body
    after = json.loads((root / MANUAL_PEOPLE_FILENAME).read_text(encoding="utf-8"))
    person = next(row for row in after["people"] if row["name"] == "Anna B")
    assert "Anna" in person["aliases"]
    assert not any(row["name"] == "Anna" for row in after["people"])


def test_reanalyze_add_remove_and_convert(tmp_path, settings_for):
    """id: ADR-0009"""
    root = _archive(tmp_path)
    selected = root / "2024-01-15_0930_a_1001"
    (selected / "scan.txt").write_text("ocr junk a", encoding="utf-8")
    other = unit(root, "2024-02-15_0930_b_1002", events=[event()])
    (other / "scan.txt").write_text("ocr junk b", encoding="utf-8")
    other_bytes = (other / "scan.txt").read_bytes()

    added = dispatch(
        root,
        _req(
            "POST",
            "/api/reanalyze",
            {"path": "2024-01-15_0930_a_1001", "reason": "ocr junk"},
        ),
    )
    assert added.status == 200, added.body
    assert json.loads(added.body)["units"] == [
        {"path": "2024-01-15_0930_a_1001", "reason": "ocr junk"}
    ]
    listed = dispatch(root, _req("GET", "/api/reanalyze"))
    assert json.loads(listed.body)["units"][0]["reason"] == "ocr junk"

    refused = dispatch(
        root,
        _req("POST", "/api/reanalyze/convert", {"path": "2024-01-15_0930_a_1001"}),
    )
    assert refused.status == 503

    converted = dispatch(
        root,
        _req("POST", "/api/reanalyze/convert", {"path": "2024-01-15_0930_a_1001"}),
        settings=settings_for(root),
    )
    assert converted.status == 200, converted.body
    assert (selected / "scan.txt.md").exists()
    assert not (other / "scan.txt.md").exists()
    assert (other / "scan.txt").read_bytes() == other_bytes

    gone = dispatch(
        root,
        _req("POST", "/api/reanalyze/remove", {"path": "2024-01-15_0930_a_1001"}),
    )
    assert json.loads(gone.body)["units"] == []


def test_reanalyze_refuses_dotdot(tmp_path):
    """id: ADR-0009"""
    root = _archive(tmp_path)
    response = dispatch(root, _req("POST", "/api/reanalyze", {"path": "../outside"}))
    assert response.status == 400


def test_reanalyze_summarize_passes_only_that_unit(tmp_path, settings_for, monkeypatch):
    """id: ADR-0009"""
    root = _archive(tmp_path)
    seen: dict = {}
    monkeypatch.setattr(
        "email_to_disk.analysis.pipeline.process_mailbox_timeline",
        lambda settings, **kwargs: seen.update(
            only_units=kwargs.get("only_units"), force=settings.force
        ),
    )
    response = dispatch(
        root,
        _req("POST", "/api/reanalyze/summarize", {"path": "2024-01-15_0930_a_1001"}),
        settings=settings_for(root),
    )
    assert response.status == 200, response.body
    assert seen["only_units"] == ("2024-01-15_0930_a_1001",)
    assert seen["force"] is True


def test_reanalyze_missing_unit_is_404(tmp_path, settings_for):
    """id: ADR-0009"""
    root = _archive(tmp_path)
    response = dispatch(
        root,
        _req("POST", "/api/reanalyze/convert", {"path": "does_not_exist"}),
        settings=settings_for(root),
    )
    assert response.status == 404


def test_workshop_refile_knowledge_moves_the_unit_off_documents(
    tmp_path, settings_for, monkeypatch
):
    """id: ADR-0009"""
    root = _archive(tmp_path)
    monkeypatch.setattr(
        "email_to_disk.analysis.pipeline.create_provider",
        lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("no provider")),
    )
    refused = dispatch(
        root,
        _req(
            "POST",
            "/api/refile",
            {"path": "2024-01-15_0930_a_1001", "register": "knowledge"},
        ),
    )
    assert refused.status == 503
    response = dispatch(
        root,
        _req(
            "POST",
            "/api/refile",
            {"path": "2024-01-15_0930_a_1001", "register": "knowledge"},
        ),
        settings=settings_for(root),
    )
    assert response.status == 200, response.body
    body = json.loads(response.body)
    assert body["register"] == "knowledge"
    assert body["summarized"] is True
    letters = json.loads(
        dispatch(
            root, _req("POST", "/api/query", {"registers": ["correspondence"]})
        ).body
    )
    books = json.loads(
        dispatch(root, _req("POST", "/api/query", {"registers": ["knowledge"]})).body
    )
    detail = json.loads(
        dispatch(root, _req("GET", "/api/unit?path=2024-01-15_0930_a_1001")).body
    )
    assert letters["matched_units"] == 0
    assert books["matched_units"] == 1
    assert detail["register"] == "knowledge"
    assert detail["events"] == []


def test_workshop_refile_correspondence_queues_redo(
    tmp_path, settings_for, monkeypatch
):
    """id: ADR-0009"""
    root = _archive(tmp_path)
    monkeypatch.setattr(
        "email_to_disk.analysis.pipeline.create_provider",
        lambda *_a, **_k: (_ for _ in ()).throw(AssertionError("no provider")),
    )
    dispatch(
        root,
        _req(
            "POST",
            "/api/refile",
            {"path": "2024-01-15_0930_a_1001", "register": "knowledge"},
        ),
        settings=settings_for(root),
    )
    response = dispatch(
        root,
        _req(
            "POST",
            "/api/refile",
            {"path": "2024-01-15_0930_a_1001", "register": "correspondence"},
        ),
        settings=settings_for(root),
    )
    assert response.status == 200, response.body
    body = json.loads(response.body)
    assert body["queued_redo"] is True
    listed = json.loads(dispatch(root, _req("GET", "/api/reanalyze")).body)
    assert listed["units"][0]["path"] == "2024-01-15_0930_a_1001"
    assert listed["units"][0]["reason"] == "filed as correspondence"


def test_workshop_refile_missing_unit_is_404(tmp_path, settings_for):
    """id: ADR-0009"""
    root = _archive(tmp_path)
    response = dispatch(
        root,
        _req(
            "POST", "/api/refile", {"path": "does_not_exist", "register": "knowledge"}
        ),
        settings=settings_for(root),
    )
    assert response.status == 404


def test_place_status_leaves_the_queue_and_stays_queryable(tmp_path):
    """id: ADR-0009"""
    root = _archive(tmp_path)
    response = dispatch(
        root,
        _req("POST", "/api/people/status", {"name": "Menu 1", "status": "place"}),
    )
    assert response.status == 200, response.body
    body = json.loads(response.body)
    assert body["state"]["topics"] == 1
    names = {item["name"] for item in body["state"]["queue_items"]}
    assert "Menu 1" not in names
    stored = json.loads((root / MANUAL_PEOPLE_FILENAME).read_text(encoding="utf-8"))
    assert stored["topics"][0]["name"] == "Menu 1"
    assert stored["topics"][0]["kind"] == "place"
    queried = dispatch(root, _req("POST", "/api/query", {"person": "Menu 1"}))
    assert queried.status == 200, queried.body
    payload = json.loads(queried.body)
    assert payload["matched_units"] >= 1
    assert any("place" in note for note in payload["notes"])
    hit = payload["units"][0]
    assert any(row["address"] == "anna@example.test" for row in hit["participants"])


def test_open_unit_serves_an_attachment(tmp_path):
    """id: ADR-0009"""
    folder = unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Anna Beispiel", "anna@example.test", "sender")],
        [event()],
    )
    (folder / "invoice.pdf").write_bytes(b"%PDF-1.4 test")
    build_index(ArchiveStorage(tmp_path))
    detail = dispatch(tmp_path, _req("GET", "/api/unit?path=2024-01-15_0930_a_1001"))
    assert detail.status == 200, detail.body
    files = json.loads(detail.body)["files"]
    assert any(row["filename"] == "invoice.pdf" for row in files)
    served = dispatch(
        tmp_path, _req("GET", "/api/file?path=2024-01-15_0930_a_1001/invoice.pdf")
    )
    assert served.status == 200
    assert served.body == b"%PDF-1.4 test"
    assert served.content_type == "application/pdf"
    refused = dispatch(tmp_path, _req("GET", "/api/file?path=../outside.pdf"))
    assert refused.status == 400


# Pinned as text, not imported: a change to this value is a change to what a
# mail or an attachment may load from the workshop's origin, and should be read.
_FILE_POLICY = "default-src 'none'; img-src data:; style-src 'unsafe-inline'; sandbox"


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("message_body.html", b'<img src="http://127.0.0.1:9913/pixel.gif?open=1">'),
        (
            "scan.svg",
            b'<svg xmlns="http://www.w3.org/2000/svg"><script>1</script></svg>',
        ),
        ("invoice.pdf", b"%PDF-1.4 test"),
    ],
)
def test_api_file_forbids_remote_loads_and_scripts_on_every_file(
    tmp_path, name, content
):
    """RW1/RW3: opening a mail must not tell the sender, and a file opened in its own tab
    must not run script with the workshop's origin.

    id: ADR-0009
    """
    folder = unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Anna Beispiel", "anna@example.test", "sender")],
        [event()],
    )
    (folder / name).write_bytes(content)

    served = dispatch(
        tmp_path, _req("GET", f"/api/file?path=2024-01-15_0930_a_1001/{name}")
    )

    assert served.status == 200
    assert served.body == content
    assert served.extra_headers["Content-Security-Policy"] == _FILE_POLICY
    # The dispatch result is not the wire: what the handler sends is what counts.
    from email_to_disk.serve.http import response_headers

    sent = dict(response_headers(served))
    assert sent["Content-Security-Policy"] == _FILE_POLICY
    assert sent["X-Content-Type-Options"] == "nosniff"


def test_the_html_preview_frames_stay_sandboxed(tmp_path):
    """The header stops loads; the attribute stops script. Both stay.

    id: ADR-0009
    """
    text = _workshop_js(tmp_path)
    frames = [line for line in text.splitlines() if "<iframe" in line]
    assert (
        sum('sandbox=""' in line for line in frames) >= 2
    )  # Message tab and Contents tab
    # A stored web page may open a link to the live web in a new tab, as the owner
    # decided on 10 December 2026, and nothing more: still no script, no same origin.
    webpage = 'sandbox="allow-popups allow-popups-to-escape-sandbox"'
    assert [line for line in frames if webpage in line and "webpageHref" in line]
    assert not [
        line
        for line in frames
        if "sandbox=" in line and 'sandbox=""' not in line and webpage not in line
    ]


def test_unit_api_says_when_the_body_is_cut(tmp_path):
    """RW2: a long body is cut for the Message tab, and the API says so and where the rest is.

    id: ADR-0009
    """
    folder = unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Anna Beispiel", "anna@example.test", "sender")],
        [event()],
    )
    long_body = "".join(f"line {n:05d}\n" for n in range(4000))
    (folder / "message_body.txt").write_text(long_body, encoding="utf-8")

    detail = json.loads(
        dispatch(tmp_path, _req("GET", "/api/unit?path=2024-01-15_0930_a_1001")).body
    )

    assert detail["excerpt_truncated"] is True
    assert detail["excerpt_chars"] == len(long_body)
    assert detail["excerpt_path"] == "2024-01-15_0930_a_1001/message_body.txt"
    assert len(detail["body"]) == detail["excerpt_cap"] < len(long_body)
    full = dispatch(tmp_path, _req("GET", f"/api/file?path={detail['excerpt_path']}"))
    assert full.body.decode("utf-8") == long_body

    (folder / "message_body.txt").write_text("short", encoding="utf-8")
    short = json.loads(
        dispatch(tmp_path, _req("GET", "/api/unit?path=2024-01-15_0930_a_1001")).body
    )
    assert short["excerpt_truncated"] is False
    assert short["excerpt_chars"] == 5
    assert short["body"] == "short"


def test_message_tab_marks_the_cut_and_links_to_the_full_text(tmp_path):
    """The suite does not run JS: pin that the note, its link and the fields it reads exist,
    and that no slice cuts text without saying so.

    id: ADR-0009
    """
    text = _workshop_js(tmp_path)
    assert "text.slice(0, 8000)" not in text
    assert "slice(0, 8000)" not in text
    assert "detail.excerpt_truncated" in text
    assert "detail.excerpt_chars" in text
    assert "detail.excerpt_path" in text
    assert "Showing the first" in text
    assert "characters" in text
    assert "Open the full text" in text
    assert "data-full-text" in text
    # The note's link goes through /api/file, and the Contents tab cut is marked the same way.
    assert 'href="${escapeHtml(fileHref(path))}" data-full-text' in text
    assert "fullTextNote(PREVIEW_CHARS, text.length, row.path)" in text
    assert 'target="_blank"' not in text


# -- the container exception of the bind gate ----------------------------------------


def test_wildcard_bind_is_refused_when_the_container_variable_is_unset(monkeypatch):
    """id: ADR-0019"""
    monkeypatch.delenv("CORPUS_SERVE_CONTAINER", raising=False)
    with pytest.raises(BindNotAllowed) as refused:
        listen_address("0.0.0.0", 8765)
    assert "CORPUS_SERVE_CONTAINER" in str(refused.value)
    assert "no override" not in str(refused.value).lower()


def test_wildcard_bind_is_accepted_when_the_container_variable_is_one(monkeypatch):
    """id: ADR-0019"""
    monkeypatch.setenv("CORPUS_SERVE_CONTAINER", "1")
    assert listen_address("0.0.0.0", 8765) == ("0.0.0.0", 8765)
    assert listen_address("127.0.0.1", 8765) == ("127.0.0.1", 8765)


@pytest.mark.parametrize(
    "host", ["192.168.1.5", "example.com", "::", "0.0.0.1", "[::]"]
)
def test_another_address_is_refused_even_with_the_container_variable(monkeypatch, host):
    """id: ADR-0019"""
    monkeypatch.setenv("CORPUS_SERVE_CONTAINER", "1")
    with pytest.raises(BindNotAllowed):
        listen_address(host, 8765)


def test_serve_names_no_port_without_a_port_argument():
    """Arguments such as --archive-dir do not fix a port, so serve chooses it.

    id: ADR-0019
    """
    from email_to_disk.cli import build_parser

    parsed = build_parser().parse_args(["serve", "--archive-dir", "/archive"])
    assert parsed.bind_port is None


def test_serve_on_the_host_listens_on_8447_and_ignores_the_variable_port(monkeypatch):
    """id: ADR-0019"""
    from email_to_disk.serve.bind import default_bind_port

    monkeypatch.delenv("CORPUS_SERVE_CONTAINER", raising=False)
    monkeypatch.setenv("PORT", "9000")
    assert default_bind_port() == 8447


@pytest.mark.parametrize("value, port", [(None, 8443), ("", 8443), ("9000", "9000")])
def test_serve_in_the_image_listens_on_port_else_8443(monkeypatch, value, port):
    """id: ADR-0019"""
    from email_to_disk.serve.bind import default_bind_port

    monkeypatch.setenv("CORPUS_SERVE_CONTAINER", "1")
    if value is None:
        monkeypatch.delenv("PORT", raising=False)
    else:
        monkeypatch.setenv("PORT", value)
    assert default_bind_port() == port


def test_serve_binds_the_wildcard_without_a_bind_argument_in_the_image(monkeypatch):
    """Arguments replace the CMD of the image, so the default must hold the bind.

    id: ADR-0019
    """
    from email_to_disk.serve.bind import default_bind_host

    monkeypatch.setenv("CORPUS_SERVE_CONTAINER", "1")
    assert default_bind_host() == "0.0.0.0"
    monkeypatch.delenv("CORPUS_SERVE_CONTAINER")
    assert default_bind_host() == "127.0.0.1"


@pytest.mark.parametrize("value", ["true", "", "0", "yes", " 1", "11"])
def test_a_container_variable_other_than_one_does_not_open_the_wildcard(
    monkeypatch, value
):
    """id: ADR-0019"""
    monkeypatch.setenv("CORPUS_SERVE_CONTAINER", value)
    with pytest.raises(BindNotAllowed):
        listen_address("0.0.0.0", 8765)


@pytest.mark.parametrize(
    "origin, host",
    [
        ("https://127.0.0.1:8447", "127.0.0.1:8447"),
        ("https://localhost:8447", "localhost:8447"),
        ("https://LocalHost:8447", "localhost:8447"),
        ("https://[::1]:8447", "[::1]:8447"),
        ("https://127.0.0.1", "127.0.0.1:443"),
        ("https://127.0.0.1:443", "127.0.0.1"),
        ("https://127.0.0.1", "127.0.0.1"),
    ],
)
def test_an_origin_with_the_host_and_port_of_the_request_is_this_server(origin, host):
    """id: ADR-0019"""
    from email_to_disk.serve.bind import origin_is_this_server

    assert origin_is_this_server(origin, host=host)


@pytest.mark.parametrize(
    "origin, host",
    [
        ("", "127.0.0.1:8447"),
        ("null", "127.0.0.1:8447"),
        ("http://127.0.0.1:8447", "127.0.0.1:8447"),
        ("https://127.0.0.1:9999", "127.0.0.1:8447"),
        ("https://127.0.0.1", "127.0.0.1:8447"),
        ("https://localhost:8447", "127.0.0.1:8447"),
        ("https://127.0.0.1:8447", "localhost:8447"),
        ("https://192.168.1.5:8447", "127.0.0.1:8447"),
        ("https://user@127.0.0.1:8447", "127.0.0.1:8447"),
        ("https://127.0.0.1:8447@evil.example", "127.0.0.1:8447"),
        ("https://127.0.0.1:8447/path", "127.0.0.1:8447"),
        ("https://127.0.0.1:8447, https://127.0.0.1:8447", "127.0.0.1:8447"),
        ("https://127.0.0.1:8447", ""),
        ("https://127.0.0.1:8447", "user@127.0.0.1:8447"),
        ("https://127.0.0.1:8447", "127.0.0.1:8447, 127.0.0.1:8447"),
        ("https://127.0.0.1:", "127.0.0.1:"),
        ("https://127.0.0.1:99999", "127.0.0.1:99999"),
        ("https://[::1", "[::1"),
    ],
)
def test_another_or_malformed_origin_is_not_this_server(origin, host):
    """id: ADR-0020"""
    from email_to_disk.serve.bind import origin_is_this_server

    assert not origin_is_this_server(origin, host=host)


def test_a_non_loopback_host_header_is_refused_on_the_wildcard_bind(tmp_path):
    """id: ADR-0019"""
    request = ServeRequest(
        "GET",
        "/api/overview",
        headers={"Host": "192.168.1.5:8765"},
    )
    assert dispatch(tmp_path, request).status == 403
