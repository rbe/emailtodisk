"""``corpus people --draft``: stubs from unresolved mentions, not a merge.

A listing is how you decide whether a merge pass is worth it. Writing each
unknown string as its own person is a starting file, not a conclusion: the
operator still joins aliases that are one human and rejects names that are not
people. Ambiguous strings must never become a stub — that would join two
identities, which is the guess this module exists to refuse.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from pathlib import Path

from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.index.build import build_index
from email_to_disk.index.people import MANUAL_PEOPLE_FILENAME, read_manual_people
from email_to_disk.index.people_draft import (
    DEFAULT_MIN_MENTIONS,
    build_draft,
    ignore_below,
    run_people,
)
from email_to_disk.index.query_command import open_index
from email_to_disk.index.query_spec import QuerySpec
from email_to_disk.index.unresolved_people import unresolved_people
from email_to_disk.analysis.schema import Participant
from tests.test_index_query import event, unit


def indexed(root: Path):
    build_index(ArchiveStorage(root))
    conn = open_index(root)
    try:
        return unresolved_people(conn, QuerySpec(unresolved_people=True, limit=0))
    finally:
        if conn is not None:
            conn.close()


def args(**kwargs):
    values = {
        "draft": False,
        "add": False,
        "replace": False,
        "min_mentions": DEFAULT_MIN_MENTIONS,
        "counts": False,
        "ignore_below": None,
    }
    values.update(kwargs)
    return SimpleNamespace(**values)


def test_an_unknown_string_becomes_a_stub(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Anna Beispiel", "anna@example.test", "sender")],
        [
            event(actors=("die Sachbearbeiterin",)),
            event(actors=("die Sachbearbeiterin",)),
        ],
    )
    listing = indexed(tmp_path)

    document, added, review_n = build_draft(listing, {}, replace=False, min_mentions=2)

    assert added == 1
    assert review_n == 0
    assert document["people"] == [
        {"name": "die Sachbearbeiterin", "aliases": ["die Sachbearbeiterin"]}
    ]


def test_an_ambiguous_name_goes_to_review_not_people(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Anna", "one@example.test", "sender")],
    )
    unit(
        tmp_path,
        "2024-02-15_0930_b_1002",
        [Participant("Anna", "two@example.test", "sender")],
        [event(actors=("Anna",)), event(actors=("Anna",))],
    )
    listing = indexed(tmp_path)

    document, added, review_n = build_draft(listing, {}, replace=False, min_mentions=2)

    assert added == 0
    assert review_n == 1
    assert document["people"] == []
    assert document["review"][0]["value"] == "Anna"
    assert document["review"][0]["resolution"] == "ambiguous"


def test_a_shared_name_is_not_offered(tmp_path):
    """id: ADR-0008"""
    for n in range(5):
        unit(
            tmp_path,
            f"2024-01-1{n}_0930_x_100{n}",
            [Participant("Kanzlei Beispiel", f"user{n}@firm.test", "sender")],
            [event(actors=("Kanzlei Beispiel",)), event(actors=("Kanzlei Beispiel",))],
            date=f"2024-01-1{n}T09:30:00",
        )
    listing = indexed(tmp_path)

    document, added, review_n = build_draft(listing, {}, replace=False, min_mentions=1)

    names = {row["name"] for row in document["people"]}
    review = {row["value"] for row in document["review"]}
    assert "Kanzlei Beispiel" not in names
    assert "Kanzlei Beispiel" not in review
    assert added == 0


def test_a_one_off_is_skipped_until_min_mentions_is_one(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Anna Beispiel", "anna@example.test", "sender")],
        [event(actors=("einmalig",))],
    )
    listing = indexed(tmp_path)

    skipped, added, _ = build_draft(listing, {}, replace=False, min_mentions=2)
    assert added == 0
    assert skipped["people"] == []

    included, added, _ = build_draft(listing, {}, replace=False, min_mentions=1)
    assert added == 1
    assert included["people"][0]["name"] == "einmalig"


def test_ignore_stops_a_stub_coming_back(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Anna Beispiel", "anna@example.test", "sender")],
        [
            event(actors=("die Sachbearbeiterin",)),
            event(actors=("die Sachbearbeiterin",)),
        ],
    )
    listing = indexed(tmp_path)
    existing = {"people": [], "ignore": ["die Sachbearbeiterin"]}

    document, added, _ = build_draft(listing, existing, replace=True, min_mentions=2)

    assert added == 0
    assert document["people"] == []
    assert document["ignore"] == ["die Sachbearbeiterin"]


def test_add_keeps_a_hand_edit(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Anna Beispiel", "anna@example.test", "sender")],
        [
            event(actors=("die Sachbearbeiterin",)),
            event(actors=("die Sachbearbeiterin",)),
            event(actors=("zweite Stelle",)),
            event(actors=("zweite Stelle",)),
        ],
    )
    listing = indexed(tmp_path)
    existing = {
        "people": [
            {
                "name": "die Sachbearbeiterin",
                "aliases": ["die Sachbearbeiterin", "Sachbearbeitung"],
            }
        ]
    }

    document, added, _ = build_draft(listing, existing, replace=False, min_mentions=2)

    assert added == 1
    assert document["people"][0]["aliases"] == [
        "die Sachbearbeiterin",
        "Sachbearbeitung",
    ]
    assert document["people"][1]["name"] == "zweite Stelle"


def test_run_people_writes_the_file_and_index_reads_it(tmp_path, settings_for, capsys):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Anna Beispiel", "anna@example.test", "sender")],
        [
            event(actors=("die Sachbearbeiterin",)),
            event(actors=("die Sachbearbeiterin",)),
        ],
    )
    build_index(ArchiveStorage(tmp_path))
    settings = settings_for(tmp_path)

    run_people(settings, args(draft=True))
    path = tmp_path / MANUAL_PEOPLE_FILENAME
    assert path.exists()
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["people"][0]["name"] == "die Sachbearbeiterin"
    assert "Wrote 1 people stub(s)" in capsys.readouterr().out
    assert read_manual_people(tmp_path)[0].name == "die Sachbearbeiterin"

    run_people(settings, args(draft=True))
    assert "already exists" in capsys.readouterr().out

    run_people(settings, args(draft=True, add=True, replace=True))
    assert "Choose one: --add" in capsys.readouterr().out


def test_the_flag_is_wired_to_the_command():
    """id: ADR-0008"""
    from email_to_disk.cli import build_parser

    parsed = build_parser().parse_args(
        ["people", "--draft", "--add", "--min-mentions", "3"]
    )
    assert parsed.draft is True
    assert parsed.add is True
    assert parsed.replace is False
    assert parsed.min_mentions == 3
    forced = build_parser().parse_args(["people", "--draft", "--force"])
    assert forced.replace is True
    counted = build_parser().parse_args(["people", "--counts"])
    assert counted.counts is True
    trimmed = build_parser().parse_args(["people", "--ignore-below", "5"])
    assert trimmed.ignore_below == 5


def test_ignore_below_moves_unedited_stubs_and_keeps_edits(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Anna Beispiel", "anna@example.test", "sender")],
        [
            event(actors=("Menu 1",)),
            event(actors=("Menu 1",)),
            event(actors=("family",)),
            event(actors=("family",)),
            event(actors=("die Sachbearbeiterin",)),
            event(actors=("die Sachbearbeiterin",)),
            event(actors=("die Sachbearbeiterin",)),
            event(actors=("die Sachbearbeiterin",)),
            event(actors=("die Sachbearbeiterin",)),
        ],
    )
    listing = indexed(tmp_path)
    counts = {group.normalised: group.mentions for group in listing.groups}
    existing = {
        "people": [
            {"name": "Menu 1", "aliases": ["Menu 1"]},
            {"name": "family", "aliases": ["family"]},
            {
                "name": "die Sachbearbeiterin",
                "aliases": ["die Sachbearbeiterin", "Sachbearbeitung"],
            },
        ],
        "review": [],
        "ignore": [],
    }

    document, moved = ignore_below(existing, counts, threshold=5)

    names = {row["name"] for row in document["people"]}
    assert moved == 2
    assert "Menu 1" not in names
    assert "family" not in names
    assert "die Sachbearbeiterin" in names
    assert set(document["ignore"]) == {"Menu 1", "family"}


def test_counts_and_ignore_below_run_against_the_file(tmp_path, settings_for, capsys):
    """id: ADR-0008"""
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
    settings = settings_for(tmp_path)
    run_people(settings, args(draft=True, min_mentions=2))
    capsys.readouterr()

    run_people(settings, args(counts=True))
    out = capsys.readouterr().out
    assert "Unedited stubs by mention count" in out

    run_people(settings, args(ignore_below=3))
    assert "Moved 1 name(s) to ignore" in capsys.readouterr().out
    payload = json.loads(
        (tmp_path / MANUAL_PEOPLE_FILENAME).read_text(encoding="utf-8")
    )
    names = {row["name"] for row in payload["people"]}
    assert "Menu 1" not in names
    assert "die Sachbearbeiterin" in names
    assert "Menu 1" in payload["ignore"]


def test_ignore_below_removes_the_moved_person_from_each_group(
    tmp_path, settings_for, capsys
):
    """id: ADR-0016"""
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
    settings = settings_for(tmp_path)
    run_people(settings, args(draft=True, min_mentions=2))
    path = tmp_path / MANUAL_PEOPLE_FILENAME
    document = json.loads(path.read_text(encoding="utf-8"))
    document["groups"] = [
        {"name": "Side A", "members": ["Menu 1", "die Sachbearbeiterin"]},
        {"name": "Side B", "members": ["Menu 1"]},
    ]
    path.write_text(json.dumps(document), encoding="utf-8")
    capsys.readouterr()

    run_people(settings, args(ignore_below=3))

    assert "Moved 1 name(s) to ignore" in capsys.readouterr().out
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert "Menu 1" in payload["ignore"]
    assert payload["groups"] == [
        {"name": "Side A", "members": ["die Sachbearbeiterin"]},
        {"name": "Side B", "members": []},
    ]


def test_ignore_below_still_moves_stubs_after_they_were_indexed(
    tmp_path, settings_for, capsys
):
    """id: ADR-0008"""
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
    settings = settings_for(tmp_path)
    run_people(settings, args(draft=True, min_mentions=2))
    capsys.readouterr()
    build_index(ArchiveStorage(tmp_path))

    run_people(settings, args(counts=True))
    out = capsys.readouterr().out
    assert "already resolve in this index" in out
    assert "Unedited stubs by mention count" in out

    run_people(settings, args(ignore_below=3))
    assert "Moved 1 name(s) to ignore" in capsys.readouterr().out
    payload = json.loads(
        (tmp_path / MANUAL_PEOPLE_FILENAME).read_text(encoding="utf-8")
    )
    names = {row["name"] for row in payload["people"]}
    assert "Menu 1" not in names
    assert "die Sachbearbeiterin" in names


def test_a_forced_draft_with_a_linked_person_warns_until_the_index_is_rebuilt(
    tmp_path, settings_for, capsys
):
    """id: ADR-2027-01-01-uph"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Anna Beispiel", "anna@example.test", "sender")],
        [event(actors=("die Sachbearbeiterin",)), event(actors=("der Nachbar",))],
    )
    people = [
        {"name": "Nachbar", "aliases": ["der Nachbar"], "orgme_person": "id-1"},
        {"name": "Amt", "aliases": ["die Sachbearbeiterin"]},
    ]
    path = tmp_path / MANUAL_PEOPLE_FILENAME
    path.write_text(json.dumps({"people": people}), "utf-8")
    build_index(ArchiveStorage(tmp_path))

    run_people(settings_for(tmp_path), args(draft=True, replace=True))

    assert "Wrote nothing" in capsys.readouterr().out
    assert json.loads(path.read_text("utf-8"))["people"] == people


def test_redraft_after_deleting_people_json_warns_until_the_index_is_rebuilt(
    tmp_path, settings_for, capsys
):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Anna Beispiel", "anna@example.test", "sender")],
        [
            event(actors=("die Sachbearbeiterin",)),
            event(actors=("die Sachbearbeiterin",)),
        ],
    )
    build_index(ArchiveStorage(tmp_path))
    settings = settings_for(tmp_path)
    run_people(settings, args(draft=True, min_mentions=2))
    capsys.readouterr()
    build_index(ArchiveStorage(tmp_path))
    (tmp_path / MANUAL_PEOPLE_FILENAME).unlink()

    run_people(settings, args(draft=True))
    out = capsys.readouterr().out
    assert "Wrote nothing" in out
    assert "still resolves" in out
    assert "Wrote 0 people stub(s)" not in out
    assert not (tmp_path / MANUAL_PEOPLE_FILENAME).exists()

    build_index(ArchiveStorage(tmp_path))
    run_people(settings, args(draft=True))
    out = capsys.readouterr().out
    assert "Wrote 1 people stub(s)" in out
    assert "still resolves" not in out
    payload = json.loads(
        (tmp_path / MANUAL_PEOPLE_FILENAME).read_text(encoding="utf-8")
    )
    assert payload["people"][0]["name"] == "die Sachbearbeiterin"


def test_distinct_is_not_put_back_in_review(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Anna", "one@example.test", "sender")],
    )
    unit(
        tmp_path,
        "2024-02-15_0930_b_1002",
        [Participant("Anna", "two@example.test", "sender")],
        [event(actors=("Anna",)), event(actors=("Anna",))],
    )
    listing = indexed(tmp_path)
    existing = {"people": [], "review": [], "ignore": [], "distinct": ["Anna"]}

    document, added, review_n = build_draft(
        listing, existing, replace=False, min_mentions=2
    )

    assert added == 0
    assert review_n == 0
    assert document["review"] == []
    assert document["distinct"] == ["Anna"]
