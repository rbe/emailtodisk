"""``query --unresolved-people``: the strings behind the unreachable count.

`index` prints how many name mentions did not resolve and never which - a build
report is not where a name belongs. But a count on its own cannot be acted on:
unreachable mentions are either merge-shaped, and `people.json` can settle them
by hand, or they are not people at all. This listing is the difference, and it is
a listing only: `people --draft` writes stubs; old decision 9 is draft-then-revise, not an automatic merge.
"""

from __future__ import annotations

import json
from pathlib import Path

from email_to_disk.index.build import build_index
from email_to_disk.index.people import MANUAL_PEOPLE_FILENAME
from email_to_disk.index.query_command import open_index
from email_to_disk.index.query_spec import QuerySpec, combination_refusal
from email_to_disk.index.unresolved_people import (
    render_unresolved_json,
    render_unresolved_text,
    unresolved_people,
)
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.analysis.schema import Participant
from tests.test_index_query import event, unit


def listing(root: Path, **kwargs):
    build_index(ArchiveStorage(root))
    conn = open_index(root)
    try:
        return unresolved_people(conn, QuerySpec(unresolved_people=True, **kwargs))
    finally:
        conn.close()


def test_an_unknown_actor_string_is_listed_with_its_count(tmp_path):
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

    result = listing(tmp_path)

    rows = {g.value: g for g in result.groups}
    assert rows["die Sachbearbeiterin"].resolution == "unknown"
    assert rows["die Sachbearbeiterin"].mentions == 2
    assert "Anna Beispiel" not in rows


def test_an_ambiguous_name_is_listed_with_ambiguous_as_the_reason(tmp_path):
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
        [event(actors=("Anna",))],
    )

    result = listing(tmp_path)

    reasons = {g.value: g.resolution for g in result.groups}
    assert reasons["Anna"] == "ambiguous"


def test_a_shared_name_is_counted_and_explained_not_offered_as_a_merge(tmp_path):
    """A display name on enough addresses names an organisation or a role.

    Listing it beside the merge candidates would invite writing something untrue
    into `people.json`, so it is excluded from the rows and stated in a note.

    id: ADR-0008
    """
    for n in range(5):
        unit(
            tmp_path,
            f"2024-01-1{n}_0930_x_100{n}",
            [Participant("Kanzlei Beispiel", f"user{n}@firm.test", "sender")],
            [event(actors=("Kanzlei Beispiel",))],
            date=f"2024-01-1{n}T09:30:00",
        )

    result = listing(tmp_path)
    printed = render_unresolved_text(result, QuerySpec(unresolved_people=True))

    assert "Kanzlei Beispiel" not in {g.value for g in result.groups}
    assert result.shared_mentions >= 1
    assert result.shared_names == 1
    assert "organisation or a role" in printed


def test_the_rows_are_ordered_by_count_then_string(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Anna Beispiel", "anna@example.test", "sender")],
        [
            event(actors=("zweite Stelle",)),
            event(actors=("zweite Stelle",)),
            event(actors=("erste Stelle",)),
        ],
    )

    result = listing(tmp_path)

    assert [g.value for g in result.groups] == ["zweite Stelle", "erste Stelle"]


def test_a_limit_caps_the_rows_and_the_total_is_still_printed(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Anna Beispiel", "anna@example.test", "sender")],
        [event(actors=(f"Stelle {n}",)) for n in range(4)],
    )

    result = listing(tmp_path, limit=2)
    printed = render_unresolved_text(result, QuerySpec(unresolved_people=True, limit=2))

    assert len(result.groups) == 2
    assert result.total_groups == 4
    assert "4 unresolved string(s)" in printed
    assert "2 shown (--limit 2)" in printed


def test_nothing_unresolved_is_a_sentence_not_an_empty_screen(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Anna", "anna@example.test", "sender")],
    )

    result = listing(tmp_path)
    printed = render_unresolved_text(result, QuerySpec(unresolved_people=True))

    assert result.total_groups == 0
    assert printed.startswith("Every name mention")


def test_the_listing_writes_nothing(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Anna Beispiel", "anna@example.test", "sender")],
        [event(actors=("die Sachbearbeiterin",))],
    )

    result = listing(tmp_path)

    assert result.groups
    # The listing still writes nothing; people --draft is the writer.
    assert not (tmp_path / MANUAL_PEOPLE_FILENAME).exists()
    assert any("people --draft" in note for note in result.notes)


def test_json_is_the_rows_plus_the_excluded_count(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Anna Beispiel", "anna@example.test", "sender")],
        [event(actors=("die Sachbearbeiterin",))],
    )

    payload = render_unresolved_json(listing(tmp_path))

    assert payload["unresolved"] == [
        {
            "value": "die Sachbearbeiterin",
            "normalised": "die sachbearbeiterin",
            "resolution": "unknown",
            "mentions": 1,
        }
    ]
    assert payload["groups"] == 1
    assert payload["shared_excluded"] == {"mentions": 0, "strings": 0}


def test_a_hand_written_merge_takes_the_string_off_the_list(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Andrea", "work@example.test", "sender")],
        [event(actors=("A. Beispiel",))],
    )
    (tmp_path / MANUAL_PEOPLE_FILENAME).write_text(
        json.dumps(
            {
                "people": [
                    {
                        "name": "Andrea Beispiel",
                        "aliases": ["work@example.test", "A. Beispiel"],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    result = listing(tmp_path)

    assert "A. Beispiel" not in {g.value for g in result.groups}


# ---------------------------------------------------------------------------
# One absence question per invocation
# ---------------------------------------------------------------------------


def test_two_absence_questions_at_once_are_refused_with_a_reason():
    """id: ADR-0008"""
    refusal = combination_refusal(QuerySpec(unanswered=True, unresolved_people=True))

    assert "--unanswered" in refusal and "--unresolved-people" in refusal
    assert "one per invocation" in refusal
    assert combination_refusal(
        QuerySpec(says_attached=True, unresolved_people=True)
    ).startswith("--says-attached")
    assert combination_refusal(QuerySpec(unresolved_people=True)) == ""
    assert combination_refusal(QuerySpec()) == ""


def test_the_command_refuses_the_combination_before_it_queries(
    tmp_path, capsys, settings_for
):
    """id: ADR-0008"""
    from email_to_disk.cli import build_parser
    from email_to_disk.index.query_command import run_query

    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Anna", "anna@example.test", "sender")],
    )
    build_index(ArchiveStorage(tmp_path))
    args = build_parser().parse_args(["query", "--unanswered", "--unresolved-people"])

    run_query(settings_for(tmp_path), args)

    out = capsys.readouterr().out
    assert "separate denominators" in out
    # The refusal is the whole output: neither question was answered halfway.
    assert len(out.strip().splitlines()) == 1


def test_the_command_prints_the_listing(tmp_path, capsys, settings_for):
    """id: ADR-0008"""
    from email_to_disk.cli import build_parser
    from email_to_disk.index.query_command import run_query

    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [Participant("Anna Beispiel", "anna@example.test", "sender")],
        [event(actors=("die Sachbearbeiterin",))],
    )
    build_index(ArchiveStorage(tmp_path))
    args = build_parser().parse_args(["query", "--unresolved-people", "--json"])

    run_query(settings_for(tmp_path), args)

    payload = json.loads(capsys.readouterr().out)
    assert payload["unresolved"][0]["value"] == "die Sachbearbeiterin"
