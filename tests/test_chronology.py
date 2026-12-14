"""The export of evidence: the draft chronology and its routes (ADR-2026-12-14-z4w).

Names and addresses in this file are invented.
"""

from __future__ import annotations

import json
from datetime import date

import pytest

from email_to_disk.index.chronology import (
    SLUG_LIMIT,
    DraftRefused,
    dispute_draft,
    escape,
    person_draft,
    slug,
)
from email_to_disk.index.people import MANUAL_PEOPLE_FILENAME
from email_to_disk.serve import http
from email_to_disk.serve.chronologies import TEXT_LIMIT
from email_to_disk.serve.http import dispatch
from tests.test_query_roles import Index
from tests.test_serve import _req

ANNA = "anna@example.test"
BERT = "bert@example.test"
CARA = "cara@example.test"
TODAY = date(2026, 12, 14)
MULTILINE_QUOTE = "# Not a heading\n- not a list\n**loud** <b>tag</b>\nlast line"


def _archive(root):
    """Anna says March (to Bert), January and an undated one; a quoted copy of March; Cara says May."""
    index = Index(root)
    anna = index.person("Anna", address=ANNA)
    bert = index.person("Bert", address=BERT)
    cara = index.person("Cara", address=CARA)
    for person in (anna, cara):
        index.conn.execute(
            "UPDATE aliases SET evidence = 'manual' WHERE person_id = ? AND kind = 'name'",
            (person,),
        )
    unit = index.unit("2024-01-10_0800_a_1000")
    march = index.event(
        unit,
        kind="request",
        date="2024-03-10",
        description="march",
        quote=MULTILINE_QUOTE,
    )
    january = index.event(unit, date="2024-01-10", description="january")
    undated = index.event(unit, date="next week", description="undated")
    copy = index.event(unit, date="2024-03-10", description="copy of march")
    may = index.event(unit, date="2024-05-10", description="may by cara")
    index.role(march, "speaker", name="Anna", address=ANNA, person=anna)
    index.role(march, "addressee", name="Bert", address=BERT, person=bert)
    index.role(january, "speaker", name="Anna", address=ANNA, person=anna)
    index.role(undated, "speaker", name="Anna", address=ANNA, person=anna)
    index.role(copy, "speaker", name="Anna", address=ANNA, person=anna)
    index.statement(copy, duplicate_of=march)
    index.role(may, "speaker", name="Cara", address=CARA, person=cara)
    index.done()
    (root / MANUAL_PEOPLE_FILENAME).write_text(
        json.dumps(
            {
                "people": [{"name": "Anna"}, {"name": "Bert"}, {"name": "Cara"}],
                "groups": [
                    {"name": "Side A", "members": ["Anna"], "dispute": "d-1"},
                    {"name": "Side B", "members": ["Cara"], "dispute": "d-1"},
                    {"name": "Elsewhere", "members": ["Bert"], "dispute": "d-2"},
                ],
            }
        ),
        encoding="utf-8",
    )
    (root / "disputes.json").write_text(
        json.dumps(
            {
                "disputes": [
                    {"id": "d-1", "name": "The Rent", "description": ""},
                    {"id": "d-2", "name": "Other", "description": ""},
                ]
            }
        ),
        encoding="utf-8",
    )
    return root


def _post(root, path, body):
    response = dispatch(root, _req("POST", path, body))
    return response.status, json.loads(response.body)


def _headings(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.startswith("## ")]


def test_the_slug_keeps_letters_digits_and_hyphens_only():
    """id: ADR-2026-12-14-z4w"""
    assert slug("Anna Beispiel") == "anna-beispiel"
    assert slug("Jörg Müller-Groß") == "joerg-mueller-gross"
    assert slug("anna@example.test") == "anna-example-test"
    assert slug("../../etc/passwd") == "etc-passwd"


def test_the_slug_is_never_empty_and_never_too_long():
    """id: ADR-2026-12-14-z4w"""
    symbols = slug("???")
    assert symbols and symbols.isalnum()
    assert slug("???") == symbols and slug("!!!") != symbols
    assert len(slug("a" * 500)) == SLUG_LIMIT
    assert not slug("a" * 59 + " b").endswith("-")


def test_a_person_draft_lists_the_records_by_day_with_the_undated_last(tmp_path):
    """id: ADR-2026-12-14-z4w"""
    root = _archive(tmp_path)
    draft = person_draft(root, "Anna", TODAY)
    assert draft.file == "person-anna.md"
    assert draft.text.startswith(
        '# Chronology of Anna\n\nFilter: person "Anna". Written on 2026-12-14.\n'
    )
    assert _headings(draft.text) == [
        "## 2024-01-10 - statement",
        "## 2024-03-10 - request",
        "## next week - statement",
    ]


def test_a_record_names_who_said_it_to_whom_with_its_quote_description_and_unit(
    tmp_path,
):
    """id: ADR-2026-12-14-z4w"""
    text = person_draft(_archive(tmp_path), "Anna", TODAY).text
    record = text.split("## 2024-03-10 - request\n\n")[1].split("\n\n## ")[0]
    assert record.startswith("Said by: Anna. To: Bert.\n\n> ")
    assert "\n\nmarch\n\n" in record
    assert record.endswith("Unit: `2024-01-10_0800_a_1000`")
    assert "Said by: Anna. To: not stated." in text


def test_a_quoted_copy_is_left_out(tmp_path):
    """id: ADR-2026-12-14-z4w"""
    text = person_draft(_archive(tmp_path), "Anna", TODAY).text
    assert "copy of march" not in text
    assert text.count("- request") == 1


def test_the_quote_cannot_form_a_heading_a_list_or_markup(tmp_path):
    """id: ADR-2026-12-14-z4w"""
    text = person_draft(_archive(tmp_path), "Anna", TODAY).text
    assert "> \\# Not a heading  \n" in text
    assert "> \\- not a list  \n" in text
    assert "> \\*\\*loud\\*\\* \\<b\\>tag\\</b\\>  \n" in text
    assert "> last line\n" in text
    assert len(_headings(text)) == 3


def test_escape_writes_a_backslash_before_each_sign(tmp_path):
    """id: ADR-2026-12-14-z4w"""
    assert escape("a_b *c* `d` [e] \\") == "a\\_b \\*c\\* \\`d\\` \\[e\\] \\\\"
    assert escape("  # x\n+ y\n- z\nfine") == "  \\# x\n\\+ y\n\\- z\nfine"
    assert escape("one\r\ntwo") == "one\ntwo"


def test_a_person_named_by_an_address_has_a_file_of_the_address(tmp_path):
    """id: ADR-2026-12-14-z4w"""
    draft = person_draft(_archive(tmp_path), BERT, TODAY)
    assert draft.file == "person-bert-example-test.md"
    assert _headings(draft.text) == ["## 2024-03-10 - request"]


def test_a_person_with_no_record_gets_an_empty_draft_and_a_note(tmp_path):
    """id: ADR-2026-12-14-z4w"""
    draft = person_draft(_archive(tmp_path), "Nobody", TODAY)
    assert _headings(draft.text) == []
    assert "No record matches this filter." in draft.text
    assert "No record matches this filter." in draft.notes


def test_a_dispute_draft_holds_the_records_of_every_side(tmp_path):
    """id: ADR-2026-12-14-z4w"""
    draft = dispute_draft(_archive(tmp_path), "d-1", TODAY)
    assert draft.file == "dispute-the-rent.md"
    assert draft.text.startswith("# Chronology of the dispute The Rent\n")
    assert 'Filter: dispute "The Rent".' in draft.text
    assert _headings(draft.text) == [
        "## 2024-01-10 - statement",
        "## 2024-03-10 - request",
        "## 2024-05-10 - statement",
        "## next week - statement",
    ]
    assert "copy of march" not in draft.text


def test_a_dispute_is_found_by_its_name_as_the_page_compares_it(tmp_path):
    """id: ADR-2026-12-14-z4w"""
    root = _archive(tmp_path)
    assert dispute_draft(root, " the rent ", TODAY) == dispute_draft(root, "d-1", TODAY)


def test_an_unknown_dispute_is_refused_with_404(tmp_path):
    """id: ADR-2026-12-14-z4w"""
    with pytest.raises(DraftRefused) as refused:
        dispute_draft(_archive(tmp_path), "d-9", TODAY)
    assert refused.value.status == 404


def test_a_dispute_that_no_group_names_says_so(tmp_path):
    """id: ADR-2026-12-14-z4w"""
    root = _archive(tmp_path)
    (root / "disputes.json").write_text(
        json.dumps({"disputes": [{"id": "d-3", "name": "Lonely"}]}), encoding="utf-8"
    )
    draft = dispute_draft(root, "d-3", TODAY)
    assert "No group names this dispute." in draft.notes
    assert _headings(draft.text) == []


def test_an_archive_without_an_index_refuses_a_draft_with_404(tmp_path):
    """id: ADR-2026-12-14-z4w"""
    status, body = _post(tmp_path, "/api/chronology/draft", {"person": "Anna"})
    assert status == 404 and "No index" in body["error"]


def test_the_draft_route_writes_the_file_and_answers_it(tmp_path):
    """id: ADR-2026-12-14-z4w"""
    root = _archive(tmp_path)
    status, body = _post(root, "/api/chronology/draft", {"person": "Anna"})
    assert status == 200
    assert body["file"] == "person-anna.md"
    written = (root / "chronologies" / "person-anna.md").read_text(encoding="utf-8")
    assert body["text"] == written
    assert body["notes"] == []


def test_a_draft_over_an_existing_file_answers_409_unless_it_replaces(tmp_path):
    """id: ADR-2026-12-14-z4w"""
    root = _archive(tmp_path)
    _post(root, "/api/chronology/draft", {"person": "Anna"})
    target = root / "chronologies" / "person-anna.md"
    target.write_text("my own words\n", encoding="utf-8")
    status, body = _post(root, "/api/chronology/draft", {"person": "Anna"})
    assert status == 409 and "replace" in body["error"]
    assert target.read_text(encoding="utf-8") == "my own words\n"
    status, body = _post(
        root, "/api/chronology/draft", {"person": "Anna", "replace": True}
    )
    assert status == 200
    assert target.read_text(encoding="utf-8").startswith("# Chronology of Anna")


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"person": "Anna", "dispute": "d-1"},
        {"person": "  "},
        {"person": 3},
        {"person": "Anna", "replace": "yes"},
    ],
)
def test_a_draft_names_exactly_one_person_or_dispute(tmp_path, payload):
    """id: ADR-2026-12-14-z4w"""
    status, body = _post(_archive(tmp_path), "/api/chronology/draft", payload)
    assert status == 400 and "error" in body


def test_the_draft_route_answers_404_for_an_unknown_dispute(tmp_path):
    """id: ADR-2026-12-14-z4w"""
    root = _archive(tmp_path)
    status, body = _post(root, "/api/chronology/draft", {"dispute": "d-9"})
    assert status == 404 and "error" in body
    assert not (root / "chronologies").exists()


def test_the_draft_route_writes_a_dispute_file(tmp_path):
    """id: ADR-2026-12-14-z4w"""
    root = _archive(tmp_path)
    status, body = _post(root, "/api/chronology/draft", {"dispute": "The Rent"})
    assert status == 200 and body["file"] == "dispute-the-rent.md"


def test_the_list_holds_the_files_with_kind_title_and_time(tmp_path):
    """id: ADR-2026-12-14-z4w"""
    root = _archive(tmp_path)
    empty = dispatch(root, _req("GET", "/api/chronologies"))
    assert json.loads(empty.body) == {"files": []}
    _post(root, "/api/chronology/draft", {"person": "Anna"})
    _post(root, "/api/chronology/draft", {"dispute": "d-1"})
    folder = root / "chronologies"
    (folder / "notes.txt").write_text("not a chronology", encoding="utf-8")
    (folder / "Person-Bad.md").write_text("# no", encoding="utf-8")
    files = json.loads(dispatch(root, _req("GET", "/api/chronologies")).body)["files"]
    assert [item["file"] for item in files] == [
        "dispute-the-rent.md",
        "person-anna.md",
    ]
    assert [item["kind"] for item in files] == ["dispute", "person"]
    assert files[1]["title"] == "Chronology of Anna"
    assert files[0]["modified"].endswith("+00:00")


def test_one_listed_file_is_read_and_any_other_name_answers_404(tmp_path):
    """id: ADR-2026-12-14-z4w"""
    root = _archive(tmp_path)
    _post(root, "/api/chronology/draft", {"person": "Anna"})
    (root / "secret.md").write_text("outside", encoding="utf-8")
    ok = dispatch(root, _req("GET", "/api/chronology?file=person-anna.md"))
    assert ok.status == 200
    assert json.loads(ok.body)["text"].startswith("# Chronology of Anna")
    for name in (
        "person-nobody.md",
        "../secret.md",
        "secret.md",
        "",
        "person-anna.md%0A",
    ):
        refused = dispatch(root, _req("GET", f"/api/chronology?file={name}"))
        assert refused.status == 404, name
        assert "error" in json.loads(refused.body)


def test_save_writes_exactly_the_text_that_was_sent(tmp_path):
    """id: ADR-2026-12-14-z4w"""
    root = _archive(tmp_path)
    _post(root, "/api/chronology/draft", {"person": "Anna"})
    edited = "# Mine\n\nÄnderung with <b>html</b>\n"
    status, body = _post(
        root, "/api/chronology/save", {"file": "person-anna.md", "text": edited}
    )
    assert (status, body) == (200, {"file": "person-anna.md"})
    assert (root / "chronologies" / "person-anna.md").read_text(
        encoding="utf-8"
    ) == edited
    assert [p.name for p in (root / "chronologies").iterdir()] == ["person-anna.md"]


@pytest.mark.parametrize(
    "name",
    ["person-nobody.md", "../person-anna.md", "chronologies/person-anna.md", "..", ""],
)
def test_save_refuses_a_name_that_the_server_does_not_list(tmp_path, name):
    """id: ADR-2026-12-14-z4w"""
    root = _archive(tmp_path)
    _post(root, "/api/chronology/draft", {"person": "Anna"})
    status, body = _post(root, "/api/chronology/save", {"file": name, "text": "x"})
    assert status == 404 and "error" in body
    assert not (tmp_path / "person-anna.md").exists()
    assert sorted(p.name for p in root.iterdir() if p.suffix == ".md") == []


def test_save_refuses_a_text_over_the_limit_and_a_text_that_is_not_text(tmp_path):
    """id: ADR-2026-12-14-z4w"""
    root = _archive(tmp_path)
    _post(root, "/api/chronology/draft", {"person": "Anna"})
    before = (root / "chronologies" / "person-anna.md").read_text(encoding="utf-8")
    big = "a" * (TEXT_LIMIT + 1)
    status, _ = _post(
        root, "/api/chronology/save", {"file": "person-anna.md", "text": big}
    )
    assert status == 413
    status, _ = _post(
        root, "/api/chronology/save", {"file": "person-anna.md", "text": 5}
    )
    assert status == 400
    assert (root / "chronologies" / "person-anna.md").read_text(
        encoding="utf-8"
    ) == before


def test_the_page_path_is_served_as_the_app(tmp_path):
    """id: ADR-0014"""
    assert "/chronology" in http.APP_PAGES
