"""The tools of ``corpus serve`` for the OrgMe assistant (contract rule 17, ADR-2026-12-22-z3g)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urlencode

import pytest

from email_to_disk.analysis.schema import EventKind, Participant
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.index.build import build_index
from email_to_disk.serve import assistant_changes
from email_to_disk.serve.assistant_reads import ANSWER_CHARS, TEXT_CHARS
from email_to_disk.serve.assistant_tools import FOREIGN_TEXT, tool_list
from email_to_disk.serve.http import dispatch
from tests.test_index_query import BODY, event, unit
from tests.test_serve import _req

CONTRACT_FILE = Path(__file__).resolve().parent.parent / "shared" / "openapi.json"
ORGME_CUTS_AT = 20_000
ANNA = Participant("Anna Beispiel", "anna@example.test", "sender")
BOB = Participant("Bob Muster", "bob@example.test", "recipient")
FIRST = "2024-01-15_0930_a_1001"
SECOND = "2024-02-01_1000_b_1002"
PEOPLE = [
    {
        "name": "Anna Beispiel",
        "aliases": ["Anna Beispiel", "anna@example.test"],
        "kept": True,
    },
    {"name": "Bob Muster", "aliases": ["Bob Muster"], "kept": True},
    {"name": "B. Muster", "aliases": ["B. Muster"], "kept": True},
]


@pytest.fixture
def root(tmp_path):
    unit(
        tmp_path,
        FIRST,
        [ANNA, BOB],
        [
            event(kind=EventKind.REQUEST, description="send the invoice"),
            event(kind=EventKind.PAYMENT, amount=12.5, currency="EUR"),
        ],
        subject="Invoice",
    )
    unit(tmp_path, SECOND, [BOB], [event()], subject="Garden")
    (tmp_path / "people.json").write_text(
        json.dumps(
            {
                "people": PEOPLE,
                "groups": [{"name": "Family", "members": ["Anna Beispiel"]}],
            }
        ),
        encoding="utf-8",
    )
    build_index(ArchiveStorage(tmp_path))
    return tmp_path


def _get(root, name, **query):
    path = f"/api/assistant/{name}" + (f"?{urlencode(query)}" if query else "")
    response = dispatch(root, _req("GET", path))
    utf16 = response.body.decode("utf-8").encode("utf-16-le")
    assert len(utf16) // 2 <= ANSWER_CHARS
    return response.status, json.loads(response.body)


def _post(root, path, /, **body):
    response = dispatch(root, _req("POST", path, body))
    return response.status, json.loads(response.body)


def _people(root) -> dict:
    return json.loads((root / "people.json").read_text(encoding="utf-8"))


# -- GET /tools -----------------------------------------------------------------


def test_health_announces_the_tools_and_the_server_lists_them(tmp_path):
    """id: ADR-2026-12-22-z3g"""
    health = json.loads(dispatch(tmp_path, _req("GET", "/health")).body)
    listed = json.loads(dispatch(tmp_path, _req("GET", "/tools")).body)

    assert health["tools"] is True
    assert listed == tool_list()
    assert len(listed["tools"]) == 20


def test_each_tool_names_a_route_of_the_contract_file():
    """id: ADR-2026-12-22-z3g"""
    paths = json.loads(CONTRACT_FILE.read_text(encoding="utf-8"))["paths"]
    for tool in tool_list()["tools"]:
        assert tool["method"].lower() in paths[tool["path"]], tool["name"]


def test_no_tool_is_external_or_reaches_an_import_or_a_model():
    """id: ADR-2026-12-22-z3g"""
    for tool in tool_list()["tools"]:
        assert tool["external"] is False
        assert not tool["path"].startswith(
            ("/import", "/api/import", "/api/reanalyze", "/api/refile", "/jobs")
        )


def test_each_tool_that_answers_mail_text_says_that_it_is_no_instruction():
    """id: ADR-2026-12-22-z3g"""
    warned = {
        tool["name"]
        for tool in tool_list()["tools"]
        if tool["description"].endswith(FOREIGN_TEXT)
    }
    reads = {tool["name"] for tool in tool_list()["tools"] if tool["kind"] == "read"}
    assert warned == reads


# -- reads ------------------------------------------------------------------------


def test_search_finds_the_units_of_a_kind_with_their_matching_records(root):
    """id: ADR-2026-12-22-z3g"""
    status, body = _get(root, "records", kind="payment")

    assert status == 200
    assert body["matched_units"] == 1
    assert body["next_offset"] is None
    [found] = body["units"]
    assert (found["path"], found["subject"]) == (FIRST, "Invoice")
    [record] = found["records"]
    assert (record["position"], record["amount"], record["currency"]) == (
        1,
        12.5,
        "EUR",
    )


def test_search_finds_text_and_people(root):
    """id: ADR-2026-12-22-z3g"""
    assert _get(root, "records", text="quoted span")[1]["matched_units"] == 2
    found = _get(root, "records", person="Anna Beispiel")[1]["units"]
    assert [item["path"] for item in found] == [FIRST]


def test_a_search_without_a_hit_answers_an_empty_list(root):
    """id: ADR-2026-12-22-z3g"""
    status, body = _get(root, "records", text="submarine")
    assert (status, body["matched_units"], body["units"]) == (200, 0, [])
    assert body["next_offset"] is None


@pytest.mark.parametrize(
    "query",
    [
        {"kind": "invoice"},
        {"source_kind": "fax"},
        {"since": "05.03.2024"},
        {"offset": "-1"},
    ],
)
def test_a_search_with_a_wrong_value_is_refused(root, query):
    """id: ADR-2026-12-22-z3g"""
    status, body = _get(root, "records", **query)
    assert status == 400
    assert body["error"]


def test_a_search_without_an_index_says_to_build_one(tmp_path):
    """id: ADR-2026-12-22-z3g"""
    status, body = _get(tmp_path, "records", text="x")
    assert status == 404
    assert "corpus index" in body["error"]


def test_the_pages_of_a_long_search_hold_each_unit_once(tmp_path):
    """id: ADR-2026-12-22-z3g"""
    names = [f"2024-01-{day:02}_0930_a_10{day:02}" for day in range(1, 24)]
    for name in names:
        unit(
            tmp_path,
            name,
            [ANNA],
            [event(description="ä" * 900, quote='"' * 900) for _ in range(9)],
            subject="s" * 500,
        )
    build_index(ArchiveStorage(tmp_path))

    seen, offset = [], 0
    while offset is not None:
        body = _get(tmp_path, "records", kind="statement", offset=offset)[1]
        assert body["units"]
        seen += [item["path"] for item in body["units"]]
        offset = body["next_offset"]

    assert sorted(seen) == names


def test_unanswered_lists_the_open_points_of_a_kind(root):
    """id: ADR-2026-12-22-z3g"""
    status, body = _get(root, "unanswered", kind="request")
    records = [record for item in body["units"] for record in item["records"]]
    assert status == 200
    assert [record["description"] for record in records] == ["send the invoice"]

    [found] = _get(root, "unanswered")[1]["units"]
    assert [record["kind"] for record in found["records"]] == ["request", "payment"]


def test_read_unit_answers_text_records_and_files(root):
    """id: ADR-2026-12-22-z3g"""
    status, body = _get(root, "unit", path=FIRST)

    assert status == 200
    assert body["text"] == "the quoted span"
    assert body["text_file"] == f"{FIRST}/{BODY}"
    assert [record["position"] for record in body["records"]] == [0, 1]
    assert body["records"][0]["file"] == BODY
    assert {"path": f"{FIRST}/{BODY}", "readable": True} in body["files"]
    assert (body["records_total"], body["next_records_from"]) == (2, None)


def test_read_unit_goes_on_where_the_last_answer_ended(tmp_path):
    """id: ADR-2026-12-22-z3g"""
    unit(tmp_path, FIRST, [ANNA], [event(description=f"{n} " * 300) for n in range(90)])
    seen, start = [], 0
    while start is not None:
        body = _get(tmp_path, "unit", path=FIRST, records_from=start)[1]
        seen += [record["position"] for record in body["records"]]
        start = body["next_records_from"]
    assert seen == list(range(90))


@pytest.mark.parametrize("route", ["unit", "text"])
@pytest.mark.parametrize("path", ["../outside.txt", "/etc/passwd", "missing"])
def test_a_path_outside_the_archive_is_refused(root, route, path):
    """id: ADR-2026-12-22-z3g"""
    (root.parent / "outside.txt").write_text("secret", encoding="utf-8")
    status, body = _get(root, route, path=path)
    assert status in (400, 404)
    assert "secret" not in json.dumps(body)


@pytest.mark.parametrize(
    "text", ["Grüße\r\n" * 5000, '"\n' * 20_000, "x" * TEXT_CHARS, "😀" * TEXT_CHARS]
)
def test_read_text_answers_the_whole_text_in_parts(root, text):
    """id: ADR-2026-12-22-z3g"""
    path = f"{FIRST}/contract.pdf.md"
    (root / path).write_text(text, encoding="utf-8", newline="")

    parts, offset = [], 0
    while offset is not None:
        body = _get(root, "text", path=path, offset=offset)[1]
        parts.append(body["text"])
        offset = body["next_offset"]

    assert "".join(parts) == text


def test_read_text_refuses_a_file_that_is_no_text(root):
    """id: ADR-2026-12-22-z3g"""
    (root / FIRST / "contract.pdf").write_bytes(b"%PDF-1.7")
    status, body = _get(root, "text", path=f"{FIRST}/contract.pdf")
    assert status == 400
    assert "not a text file" in body["error"]


def test_a_place_to_start_from_must_be_a_whole_number(root):
    """id: ADR-2026-12-22-z3g"""
    assert _get(root, "text", path=f"{FIRST}/{BODY}", offset="x")[0] == 400
    assert _get(root, "unit", path=FIRST, records_from="x")[0] == 400
    assert _get(root, "people", q="a", offset="x")[0] == 400
    assert _get(root, "groups", offset="x")[0] == 400
    for digits in (30, 5000):
        huge = "9" * digits
        assert _get(root, "text", path=f"{FIRST}/{BODY}", offset=huge)[0] == 400


def test_find_person_searches_names_and_addresses(root):
    """id: ADR-2026-12-22-z3g"""
    status, body = _get(root, "people", q="anna@")
    assert (status, body["matched"]) == (200, 1)
    [person] = body["people"]
    assert (person["name"], person["status"]) == ("Anna Beispiel", "kept")
    assert person["groups"] == ["Family"]
    assert _get(root, "people", q="nobody")[1] == {
        "matched": 0,
        "people": [],
        "next_offset": None,
    }
    assert _get(root, "people")[0] == 400


def test_list_groups_names_the_members(root):
    """id: ADR-2026-12-22-z3g"""
    assert _get(root, "groups") == (
        200,
        {
            "matched": 1,
            "groups": [{"name": "Family", "members": ["Anna Beispiel"]}],
            "next_offset": None,
        },
    )


def test_an_unreadable_people_file_is_named(root):
    """id: ADR-2026-12-22-z3g"""
    (root / "people.json").write_text("{", encoding="utf-8")
    assert _get(root, "people", q="a")[0] == 409
    assert _get(root, "groups")[0] == 409


# -- changes ------------------------------------------------------------------------


def test_a_note_lands_on_the_record_at_the_position(tmp_path):
    """id: ADR-2026-12-22-z3g"""
    quote = "a quote longer than a tool answer holds " * 20
    unit(tmp_path, FIRST, [ANNA], [event(), event(quote=quote)])
    build_index(ArchiveStorage(tmp_path))

    status, _ = _post(
        tmp_path,
        "/api/assistant/note",
        path=FIRST,
        position=1,
        note="Anna called",
        on="2024-03-02",
    )

    assert status == 200
    stored = json.loads((tmp_path / FIRST / "annotations.json").read_text("utf-8"))
    assert stored["annotations"][0]["quote"] == quote.strip()
    [note] = _get(tmp_path, "unit", path=FIRST)[1]["notes"]
    assert (note["number"], note["note"], note["on"]) == (
        1,
        "Anna called",
        "2024-03-02",
    )


def test_the_outcome_of_a_numbered_note_is_set_and_cleared(root):
    """id: ADR-2026-12-22-z3g"""
    for text in ("first", "second"):
        _post(root, "/api/assistant/note", path=FIRST, position=0, note=text)

    route = "/api/assistant/note-outcome"
    assert _post(root, route, path=FIRST, number=2, outcome="fulfilled")[0] == 200
    notes = _get(root, "unit", path=FIRST)[1]["notes"]
    assert [note.get("outcome") for note in notes] == ["fulfilled", None]

    assert _post(root, route, path=FIRST, number=2)[0] == 200
    assert "outcome" not in _get(root, "unit", path=FIRST)[1]["notes"][0]


@pytest.mark.parametrize("place", [-1, 2, True, "0", None])
def test_a_note_on_no_record_writes_nothing(root, place):
    """id: ADR-2026-12-22-z3g"""
    status, _ = _post(root, "/api/assistant/note", path=FIRST, position=place, note="x")
    assert status == 404
    assert not (root / FIRST / "annotations.json").exists()


def test_a_note_or_an_outcome_for_nothing_stored_is_refused(root):
    """id: ADR-2026-12-22-z3g"""
    outcome = "/api/assistant/note-outcome"
    assert _post(root, outcome, path=FIRST, number=1, outcome="refused")[0] == 404
    assert _post(root, outcome, path="missing", number=1)[0] == 404
    note = "/api/assistant/note"
    assert _post(root, note, path="missing", position=0, note="x")[0] == 404


def test_a_correction_is_listed_and_taken_back(root):
    """id: ADR-2026-12-22-z3g"""
    status, made = _post(
        root,
        "/api/correct",
        path=FIRST,
        action="amend",
        record="event",
        position=1,
        set={"amount": "15"},
        reason="misread",
    )
    assert status == 200
    body = _get(root, "unit", path=FIRST)[1]
    assert body["records"][1]["amount"] == 15
    assert body["corrections"][0]["number"] == made["number"]

    assert _post(root, "/api/correct", path=FIRST, withdraw=made["number"])[0] == 200
    body = _get(root, "unit", path=FIRST)[1]
    assert body["records"][1]["amount"] == 12.5
    assert "corrections" not in body


CHANGES = [
    ("people/ignore", {"name": "Bob Muster"}),
    ("people/merge", {"source": "B. Muster", "target": "Bob Muster"}),
    ("people/attach", {"name": "Bob Muster", "address": "bob@example.test"}),
    ("people/detach", {"name": "Anna Beispiel", "alias": "anna@example.test"}),
    ("groups/create", {"name": "Friends"}),
    ("groups/delete", {"name": "Family"}),
    ("groups/member", {"group": "Family", "person": "Bob Muster", "member": True}),
]


@pytest.mark.parametrize(("action", "body"), CHANGES)
def test_a_change_of_people_or_groups_answers_short_and_can_be_undone(
    root, action, body
):
    """id: ADR-2026-12-22-z3g"""
    before = _people(root)

    status, answer = _post(root, f"/api/assistant/{action}", **body)
    assert status == 200
    assert set(answer) == {"done", "undo_id"}
    assert _people(root) != before

    status, _ = _post(root, "/api/assistant/undo", undo_id=answer["undo_id"])
    assert status == 200
    assert _people(root) == before


def test_keeping_a_name_confirms_the_person(root):
    """id: ADR-2026-12-22-z3g"""
    document = _people(root)
    document["people"].append({"name": "Clara", "aliases": ["Clara"]})
    (root / "people.json").write_text(json.dumps(document), encoding="utf-8")
    assert _post(root, "/api/assistant/people/keep", name="Clara")[0] == 200
    assert _get(root, "people", q="clara")[1]["people"][0]["status"] == "kept"


def test_a_search_knows_an_added_spelling_at_once(root):
    """id: ADR-2026-12-22-z3g"""
    body = {"name": "Bob Muster", "address": "bob@example.test"}
    assert _post(root, "/api/assistant/people/attach", **body)[0] == 200
    found = _get(root, "records", person="Bob Muster")[1]
    assert found["matched_units"] == 2


def test_a_people_change_without_an_index_builds_none(tmp_path):
    """id: ADR-2026-12-22-z3g"""
    (tmp_path / "people.json").write_text(json.dumps({"people": PEOPLE}), "utf-8")
    assert _post(tmp_path, "/api/assistant/people/ignore", name="Bob Muster")[0] == 200
    assert [path.name for path in tmp_path.iterdir()] == ["people.json"]


def test_a_refused_change_says_why_and_writes_nothing(root):
    """id: ADR-2026-12-22-z3g"""
    before = _people(root)
    for action, body in (
        ("groups/delete", {"name": "Nobody"}),
        ("people/merge", {"source": "Bob Muster", "target": "Bob Muster"}),
    ):
        status, answer = _post(root, f"/api/assistant/{action}", **body)
        assert status == 400
        assert answer["error"]
    assert _people(root) == before


def test_an_undo_after_a_later_change_of_the_same_entry_is_refused(root):
    """id: ADR-2026-12-22-z3g"""
    _, first = _post(root, "/api/assistant/groups/create", name="Friends")
    _post(root, "/api/assistant/groups/delete", name="Friends")
    status, _ = _post(root, "/api/assistant/undo", undo_id=first["undo_id"])
    assert status == 409


def test_the_server_knows_its_last_changes_only(root, monkeypatch):
    """id: ADR-2026-12-22-z3g"""
    monkeypatch.setattr(assistant_changes, "KEPT_UNDOS", 1)
    _, first = _post(root, "/api/assistant/groups/create", name="A")
    _post(root, "/api/assistant/groups/create", name="B")
    assert _post(root, "/api/assistant/undo", undo_id=first["undo_id"])[0] == 404


def test_the_budget_of_an_answer_leaves_room_below_the_cut_of_orgme():
    """id: ADR-2026-12-22-z3g"""
    assert ANSWER_CHARS < ORGME_CUTS_AT


# -- limits and refusals that the review of 22 December 2026 found ---------------------


def test_each_tool_follows_rule_17():
    """id: ADR-2026-12-22-z3g"""
    tools = tool_list()["tools"]
    assert len({tool["name"] for tool in tools}) == len(tools) <= 30
    for tool in tools:
        assert re.fullmatch(r"[a-z][a-z0-9_]{0,39}", tool["name"])
        assert 1 <= len(tool["description"]) <= 1000
        assert set(tool["input"].get("required", [])) <= set(
            tool["input"]["properties"]
        )


def test_a_crowded_unit_still_answers_its_records_and_all_its_files(tmp_path):
    """id: ADR-2026-12-22-z3g"""
    people = [
        Participant("P" * 150, f"{n}@{'x' * 150}", "recipient") for n in range(12)
    ]
    folder = unit(
        tmp_path,
        FIRST,
        people,
        [event(description='"' * 900, quote='"' * 900) for _ in range(3)],
        subject='"' * 900,
    )
    (folder / BODY).write_text('"Hallo"\n' * 2000, encoding="utf-8")
    for number in range(45):
        (folder / f"{number:03}-{'a' * 115}.pdf").write_bytes(b"%PDF")
    for number in range(22):
        _post(
            tmp_path,
            "/api/assistant/note",
            path=FIRST,
            position=0,
            note=f"{number} " + '"' * 300,
        )

    first = _get(tmp_path, "unit", path=FIRST)[1]
    assert first["records"]
    assert first["notes"][0]["number"] == 22
    assert first["notes_left_out"] + len(first["notes"]) == 22

    files, records, body = [], [], first
    while True:
        files += body["files"]
        records += body["records"]
        if body["next_files_from"] is None and body["next_records_from"] is None:
            break
        body = _get(
            tmp_path,
            "unit",
            path=FIRST,
            files_from=body["next_files_from"] or body["files_total"],
            records_from=body["next_records_from"] or body["records_total"],
        )[1]
    assert len(files) == first["files_total"] >= 45
    assert [record["position"] for record in records] == [0, 1, 2]


def test_many_people_and_groups_come_in_parts(tmp_path):
    """id: ADR-2026-12-22-z3g"""
    document = {
        "people": [{"name": f"Person {n}", "aliases": []} for n in range(50)],
        "groups": [
            {"name": f"Group {n}", "description": "d" * 900, "members": []}
            for n in range(60)
        ],
    }
    (tmp_path / "people.json").write_text(json.dumps(document), encoding="utf-8")
    for name, query, total in (("people", {"q": "person"}, 50), ("groups", {}, 60)):
        seen, offset = set(), 0
        while offset is not None:
            body = _get(tmp_path, name, offset=offset, **query)[1]
            seen |= {item["name"] for item in body[name]}
            offset = body["next_offset"]
        assert len(seen) == total


def test_a_file_name_that_is_too_long_is_not_found(root):
    """id: ADR-2026-12-22-z3g"""
    assert _get(root, "text", path=f"{FIRST}/{'a' * 5000}.txt")[0] == 404


@pytest.mark.parametrize(
    "field", [{"note": {"a": 1}}, {"medium": ["x"]}, {"with": "Anna"}, {"with": [1]}]
)
def test_a_note_takes_text_only(root, field):
    """id: ADR-2026-12-22-z3g"""
    body = {"path": FIRST, "position": 0, "note": "x", **field}
    assert _post(root, "/api/assistant/note", **body)[0] == 400
    assert not (root / FIRST / "annotations.json").exists()


def test_a_new_note_answers_its_number(root):
    """id: ADR-2026-12-22-z3g"""
    for number, text in enumerate(("first", "second"), start=1):
        answer = _post(root, "/api/assistant/note", path=FIRST, position=0, note=text)
        assert answer == (200, {"done": True, "number": number})


def test_an_address_goes_to_the_person_and_makes_no_second_one(root):
    """id: ADR-2026-12-22-z3g"""
    route = "/api/assistant/people/attach"
    assert _post(root, route, name="Bob Muster", address="bob@example.test")[0] == 200
    [person] = [p for p in _people(root)["people"] if p["name"] == "Bob Muster"]
    assert "bob@example.test" in person["aliases"]
    assert _post(root, route, name="Bob Muster")[0] == 400


@pytest.mark.parametrize("action", ["attach", "keep"])
def test_an_address_of_another_person_is_refused(root, action):
    """id: ADR-2026-12-22-z3g"""
    before = _people(root)
    status, body = _post(
        root,
        f"/api/assistant/people/{action}",
        name="Bob Muster",
        address="anna@example.test",
    )
    assert status == 400
    assert "Anna Beispiel" in body["error"]
    assert _people(root) == before


def test_an_undo_runs_once(root):
    """id: ADR-2026-12-22-z3g"""
    _, answer = _post(root, "/api/assistant/groups/delete", name="Family")
    undo = {"undo_id": answer["undo_id"]}
    assert _post(root, "/api/assistant/undo", **undo)[0] == 200
    assert _post(root, "/api/assistant/undo", **undo)[0] == 404
    assert len(_people(root)["groups"]) == 1


def test_an_undo_never_gives_two_groups_one_name(root):
    """id: ADR-0016"""
    _, answer = _post(root, "/api/assistant/groups/delete", name="Family")
    _post(root, "/api/assistant/groups/create", name="family")
    status, _ = _post(root, "/api/assistant/undo", undo_id=answer["undo_id"])
    assert status == 409
    assert len(_people(root)["groups"]) == 1


@pytest.mark.parametrize("number", [True, 1.5, 1e400])
def test_a_correction_is_taken_back_by_a_whole_number_only(root, number):
    """id: ADR-2026-12-22-z3g"""
    assert _post(root, "/api/correct", path=FIRST, withdraw=number)[0] == 400
