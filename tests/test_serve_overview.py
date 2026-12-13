"""The page Overview: its route, the built React page at `/`, and the classic UI at `/classic`."""

from __future__ import annotations

import json

from email_to_disk.analysis.schema import EventKind, Participant
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.index.build import build_index
from email_to_disk.index.overview import PEOPLE_SHOWN, archive_overview
from email_to_disk.index.query_command import open_index
from email_to_disk.serve import http
from email_to_disk.serve.http import dispatch
from tests.test_index_query import event, unit
from tests.test_serve import _req

ANNA = Participant("Anna Beispiel", "anna@example.test", "sender")
BOB = Participant("Bob Muster", "bob@example.test", "sender")


def _two_units(root):
    unit(
        root,
        "2024-01-15_0930_a_1001",
        [ANNA],
        [
            event(kind=EventKind.REQUEST, date="2024-01-15"),
            event(kind=EventKind.REQUEST, date="2024-03-02"),
            event(kind=EventKind.PAYMENT, date="2023-11-30"),
        ],
    )
    unit(
        root,
        "2024-02-01_1000_b_1002",
        [BOB],
        [event(kind=EventKind.REQUEST, date="2024-02-01")],
    )
    build_index(ArchiveStorage(root))
    return root


def _overview(root) -> dict:
    response = dispatch(root, _req("GET", "/api/overview"))
    assert response.status == 200
    return json.loads(response.body)


def test_the_overview_of_an_archive_with_no_index_is_not_an_error(tmp_path):
    """id: ADR-0009"""
    assert _overview(tmp_path) == {"has_index": False, "built_at": ""}


def test_the_overview_gives_the_time_span_and_the_counts(tmp_path):
    """id: ADR-0009"""
    body = _overview(_two_units(tmp_path))

    assert body["has_index"] is True
    assert body["built_at"]
    assert body["time_span"] == {"first": "2023-11-30", "last": "2024-03-02"}
    assert body["units"] == 2
    assert body["records"] == 4
    assert body["records_by_kind"] == [
        {"kind": "request", "records": 3},
        {"kind": "payment", "records": 1},
    ]


def test_the_overview_lists_people_by_their_number_of_records(tmp_path):
    """id: ADR-0009"""
    people = _overview(_two_units(tmp_path))["people"]

    assert [(row["name"], row["records"]) for row in people] == [
        ("Anna Beispiel", 3),
        ("Bob Muster", 1),
    ]
    assert people[0]["address"] == "anna@example.test"
    assert people[0]["key"] == "anna@example.test"
    assert people[0]["conversation"] == ""


def test_the_overview_lists_at_most_ten_people(tmp_path):
    """id: ADR-0009"""
    for number in range(PEOPLE_SHOWN + 2):
        sender = Participant(
            f"Person {number:02d}", f"p{number}@example.test", "sender"
        )
        unit(tmp_path, f"2024-01-{number + 1:02d}_0900_a_{number}", [sender], [event()])
    build_index(ArchiveStorage(tmp_path))

    assert len(_overview(tmp_path)["people"]) == PEOPLE_SHOWN


def test_the_overview_does_not_count_a_hidden_record(tmp_path):
    """id: ADR-0009"""
    _two_units(tmp_path)
    conn = open_index(tmp_path, quiet=True)
    conn.execute(
        "UPDATE all_events SET review = 'hidden' WHERE date_filed = '2023-11-30'"
    )

    overview = archive_overview(conn)
    conn.close()

    assert overview["records"] == 3
    assert overview["time_span"]["first"] == "2024-01-15"
    assert overview["people"][0]["records"] == 2


def test_the_overview_route_only_reads(tmp_path):
    """id: ADR-0009"""
    response = dispatch(tmp_path, _req("POST", "/api/overview", {}))

    assert response.status in {404, 405}


def test_the_root_page_names_make_build_when_the_react_page_is_not_built(
    tmp_path, monkeypatch
):
    """id: ADR-0014"""
    monkeypatch.setattr(http, "APP_DIR", tmp_path / "app")

    response = dispatch(tmp_path, _req("GET", "/"))

    assert response.status == 200
    assert response.content_type.startswith("text/html")
    assert b"make build" in response.body
    assert b'href="/classic"' in response.body


def test_the_root_page_is_the_built_react_page_with_its_assets(tmp_path, monkeypatch):
    """id: ADR-0014"""
    app = tmp_path / "app"
    (app / "assets").mkdir(parents=True)
    (app / "index.html").write_text("<!doctype html><title>built</title>", "utf-8")
    (app / "assets" / "index-abc.js").write_text("export {};", "utf-8")
    monkeypatch.setattr(http, "APP_DIR", app)

    page = dispatch(tmp_path, _req("GET", "/"))
    script = dispatch(tmp_path, _req("GET", "/app/assets/index-abc.js"))

    assert page.status == 200 and b"built" in page.body
    assert script.status == 200
    assert script.content_type.startswith("text/javascript")


def test_an_asset_path_cannot_leave_the_assets_folder(tmp_path, monkeypatch):
    """id: ADR-0014"""
    app = tmp_path / "app"
    (app / "assets").mkdir(parents=True)
    (app / "index.html").write_text("page", "utf-8")
    monkeypatch.setattr(http, "APP_DIR", app)

    for path in ("/app/assets/..%2Findex.html", "/app/assets/../index.html"):
        assert dispatch(tmp_path, _req("GET", path)).status == 404
    assert dispatch(tmp_path, _req("GET", "/app/assets/missing.js")).status == 404


def test_the_classic_ui_is_served_under_classic_and_not_under_its_old_paths(tmp_path):
    """id: ADR-0009"""
    for path in sorted(http.CLASSIC_PAGES):
        page = dispatch(tmp_path, _req("GET", path))
        assert page.status == 200, path
        assert b'href="/classic/query"' in page.body
    # /timeline, /query and /unit are pages of the React app since their slices (ADR-0014).
    for old in ("/list", "/people", "/import", "/redo"):
        assert dispatch(tmp_path, _req("GET", old)).status == 404, old


def test_the_classic_query_view_takes_a_person_from_the_address(tmp_path):
    """id: ADR-0009"""
    script = dispatch(tmp_path, _req("GET", "/static/app.js")).body.decode("utf-8")

    assert 'new URLSearchParams(location.search).get("person")' in script


def test_the_classic_query_view_opens_a_unit_from_the_address(tmp_path):
    """id: ADR-0014"""
    script = dispatch(tmp_path, _req("GET", "/static/app.js")).body.decode("utf-8")

    assert 'new URLSearchParams(location.search).get("unit")' in script
    assert "await openUnit(unit)" in script
