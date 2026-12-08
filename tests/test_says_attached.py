"""``query --says-attached``: the text claims a file, acquisition recorded none.

Feature 17's leftover absence question, and the one property it turns on is the
third state. A mail unit records an ``attachments`` list; a chat unit and an
imported folder record ``documents`` and say nothing about attachments at all.
Reading that silence as "nothing was attached" would manufacture a finding out
of a missing key, so the comparison is only made where both halves exist and the
rest is counted as unknown.

The matcher is lexical on purpose: an absence finding that rested on a
generation would be exactly as trustworthy as the sentence that produced it.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from email_to_disk.analysis import store
from email_to_disk.analysis.schema import SCHEMA_VERSION, EmailAnalysis, Participant
from email_to_disk.index.attachment_claim import attachment_claim
from email_to_disk.index.build import build_index
from email_to_disk.index.query import search
from email_to_disk.index.query_command import open_index
from email_to_disk.index.query_json import render_json
from email_to_disk.index.query_spec import QuerySpec
from email_to_disk.index.query_text import render_text
from email_to_disk.index.schema import INDEX_VERSION, index_path
from email_to_disk.archive.storage import ArchiveStorage

BODY = "message_body.txt"


def mail_unit(
    base: Path,
    name: str,
    *,
    body: str = "",
    subject: str = "a subject",
    attachments: list[str] | None = None,
    participants: tuple[Participant, ...] = (),
    kind: str = "mail",
    date: str = "2024-01-15T09:30:00",
) -> Path:
    """One unit. ``attachments=None`` writes no key at all - the unknown case."""
    d = base / name
    d.mkdir(parents=True, exist_ok=True)
    (d / BODY).write_text(body, encoding="utf-8")
    payload: dict = {"kind": kind, "subject": subject, "date": date}
    if attachments is not None:
        payload["attachments"] = list(attachments)
    (d / "unit_metadata.json").write_text(json.dumps(payload), encoding="utf-8")
    if participants:
        store.save(
            d,
            EmailAnalysis(
                schema_version=SCHEMA_VERSION,
                message_uid=name[-4:],
                sent_at=date,
                subject=subject,
                language="German",
                participants=tuple(participants),
                gist="a gist",
                events=(),
                action_items=(),
                model="gemma4:12b",
                generated_at="2024-02-01T00:00:00+00:00",
            ),
        )
    return d


def ask(root: Path, **kwargs):
    build_index(ArchiveStorage(root))
    conn = open_index(root)
    try:
        return search(conn, QuerySpec(**kwargs))
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# The matcher, without SQLite
# ---------------------------------------------------------------------------


def test_an_english_claim_is_matched_as_written():
    """id: ADR-0008"""
    assert attachment_claim("Please see the attached invoice.") == "attached"
    assert attachment_claim("Attached you will find the contract.") == "Attached"
    assert attachment_claim("Enclosed is the receipt.") == "Enclosed"
    assert attachment_claim("Two attachments follow.") == "attachments"


def test_ordinary_prose_using_none_of_the_words_is_not_a_claim():
    """id: ADR-0008"""
    assert (
        attachment_claim("We discussed the invoice yesterday and agreed the sum.") == ""
    )
    assert attachment_claim("") == ""


def test_the_words_are_bounded_so_a_longer_word_is_not_a_claim():
    """`attached` as a substring would fire on words that claim nothing.

    id: ADR-0008
    """
    assert attachment_claim("The garage is unattached to the house.") == ""
    assert attachment_claim("Reattached the panel yesterday.") == ""
    assert attachment_claim("attachedness is not a word anyone writes") == ""


def test_a_german_claim_is_matched_in_the_forms_that_claim_something():
    """id: ADR-0008"""
    assert attachment_claim("anbei die Rechnung") == "anbei"
    assert attachment_claim("Im Anhang finden Sie den Vertrag.") == "Im Anhang"
    assert attachment_claim("Die Unterlagen sind beigefügt.") == "beigefügt"
    assert attachment_claim("In der Anlage der Bescheid.") == "In der Anlage"
    assert attachment_claim("Anlagen: rechnung.pdf") == "Anlagen:"


def test_the_noisy_bare_german_nouns_are_deliberately_not_matched():
    """`Anlage` and `Anhang` are ordinary prose as often as they are a claim.

    Dropped rather than guessed at with more machinery - the module docstring
    says so, and these two sentences are why.

    id: ADR-0008
    """
    assert attachment_claim("Die Anlage ist seit Montag defekt.") == ""
    assert attachment_claim("Siehe Anhang A des Vertrags.") == ""


def test_the_first_claim_wins():
    """id: ADR-0008"""
    text = "Nothing yet. Please see the attached invoice; anbei auch der Bescheid."
    assert attachment_claim(text) == "attached"


# ---------------------------------------------------------------------------
# The finding is a comparison of two recorded facts
# ---------------------------------------------------------------------------


def test_a_claim_with_an_empty_recorded_list_is_a_finding(tmp_path):
    """id: ADR-0008"""
    mail_unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        body="Please see the attached invoice.",
        attachments=[],
    )

    result = ask(tmp_path, says_attached=True)

    assert [u.path for u in result.units] == ["2024-01-15_0930_a_1001"]
    assert result.units[0].attachment_claim == "attached"
    assert result.attachments.findings == 1


def test_a_claim_with_a_recorded_filename_is_not_a_finding(tmp_path):
    """id: ADR-0008"""
    mail_unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        body="Please see the attached invoice.",
        attachments=["invoice.pdf"],
    )

    result = ask(tmp_path, says_attached=True)

    assert result.matched_units == 0
    # The claim was still seen; it is the comparison that came out clean.
    assert result.attachments.claiming == 1
    assert result.attachments.findings == 0


def test_no_recorded_list_is_unknown_and_never_a_finding(tmp_path):
    """The whole point of the third state: a missing key is not an empty list.

    id: ADR-0008
    """
    mail_unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        body="Please see the attached invoice.",
        attachments=None,
    )

    result = ask(tmp_path, says_attached=True)
    printed = render_text(result, QuerySpec(says_attached=True))

    assert result.matched_units == 0
    assert result.attachments.unknown == 1
    assert result.attachments.recorded == 0
    assert any("record no attachments list" in note for note in result.notes)
    assert "cannot answer" in printed


def test_a_chat_unit_is_excluded_because_it_records_no_attachments_list(tmp_path):
    """id: ADR-0008"""
    mail_unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        body="anbei die Rechnung",
        kind="chat",
        attachments=None,
    )

    result = ask(tmp_path, says_attached=True)

    assert result.matched_units == 0
    assert result.attachments.unknown == 1


def test_a_silent_body_with_no_attachments_is_not_a_finding(tmp_path):
    """id: ADR-0008"""
    mail_unit(tmp_path, "2024-01-15_0930_a_1001", body="", attachments=[])

    result = ask(tmp_path, says_attached=True)

    assert result.matched_units == 0
    assert result.attachments.recorded == 1
    assert result.attachments.claiming == 0


def test_a_german_claim_is_a_finding_and_the_span_is_kept(tmp_path):
    """id: ADR-0008"""
    mail_unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        body="Guten Tag,\n\nanbei die Rechnung 4711.\n",
        attachments=[],
    )

    result = ask(tmp_path, says_attached=True)
    printed = render_text(result, QuerySpec(says_attached=True))

    assert result.units[0].attachment_claim == "anbei"
    assert 'claims: "anbei"' in printed


def test_a_subject_only_claim_is_a_finding(tmp_path):
    """id: ADR-0008"""
    mail_unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        body="Guten Tag, bitte um Rueckmeldung.",
        subject="Rechnung im Anhang",
        attachments=[],
    )

    result = ask(tmp_path, says_attached=True)

    assert result.matched_units == 1
    assert result.units[0].attachment_claim == "im Anhang"


# ---------------------------------------------------------------------------
# It is a filter like any other
# ---------------------------------------------------------------------------


def test_it_intersects_with_a_sender_rather_than_widening(tmp_path):
    """id: ADR-0008"""
    mail_unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        body="Please see the attached invoice.",
        attachments=[],
        participants=(Participant("Anna Beispiel", "anna@example.test", "sender"),),
    )
    mail_unit(
        tmp_path,
        "2024-02-15_0930_b_1002",
        body="Please see the attached contract.",
        attachments=[],
        participants=(Participant("Bob Muster", "bob@example.test", "sender"),),
        date="2024-02-15T09:30:00",
    )

    both = ask(tmp_path, says_attached=True)
    anna = ask(tmp_path, says_attached=True, sender=("anna@example.test",))

    assert both.matched_units == 2
    assert [u.path for u in anna.units] == ["2024-01-15_0930_a_1001"]


def test_the_notes_and_json_carry_the_denominator(tmp_path):
    """id: ADR-0008"""
    mail_unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        body="Please see the attached invoice.",
        attachments=[],
    )
    mail_unit(
        tmp_path,
        "2024-02-15_0930_b_1002",
        body="Please see the attached contract.",
        attachments=["contract.pdf"],
        date="2024-02-15T09:30:00",
    )
    mail_unit(
        tmp_path,
        "2024-03-15_0930_c_1003",
        body="anbei die Rechnung",
        attachments=None,
        date="2024-03-15T09:30:00",
    )

    spec = QuerySpec(says_attached=True)
    result = ask(tmp_path, says_attached=True)
    payload = render_json(result, spec)
    printed = render_text(result, spec)

    assert payload["says_attached"] == {
        "units_with_a_recorded_list": 2,
        "claiming": 2,
        "findings": 1,
        "unknown": 1,
    }
    assert payload["units"][0]["attachment_claim"] == "attached"
    assert "2 unit(s) recorded an attachments list" in printed
    assert "rather than a judgement" in printed


# ---------------------------------------------------------------------------
# The index this rests on
# ---------------------------------------------------------------------------


def test_the_columns_hold_the_third_state(tmp_path):
    """id: ADR-0008"""
    mail_unit(tmp_path, "2024-01-15_0930_a_1001", body="attached", attachments=[])
    mail_unit(
        tmp_path,
        "2024-02-15_0930_b_1002",
        body="nothing to see",
        attachments=None,
        date="2024-02-15T09:30:00",
    )
    build_index(ArchiveStorage(tmp_path))

    conn = sqlite3.connect(index_path(tmp_path))
    rows = dict(
        (path, (count, claims))
        for path, count, claims in conn.execute(
            "SELECT path, attachment_count, claims_attachment FROM units"
        )
    )
    conn.close()

    assert rows["2024-01-15_0930_a_1001"] == (0, 1)
    assert rows["2024-02-15_0930_b_1002"] == (None, 0)


def test_a_non_list_attachments_value_is_unknown_not_empty(tmp_path):
    """id: ADR-0008"""
    d = tmp_path / "2024-01-15_0930_a_1001"
    d.mkdir()
    (d / BODY).write_text("Please see the attached invoice.", encoding="utf-8")
    (d / "unit_metadata.json").write_text(
        json.dumps({"kind": "mail", "subject": "s", "attachments": "invoice.pdf"}),
        encoding="utf-8",
    )

    result = ask(tmp_path, says_attached=True)

    assert result.matched_units == 0
    assert result.attachments.unknown == 1


def test_an_index_built_by_version_seven_is_refused_with_the_rebuild_message(
    tmp_path, capsys
):
    """id: ADR-0008"""
    conn = sqlite3.connect(index_path(tmp_path))
    conn.execute("PRAGMA user_version = 7")
    conn.close()

    assert INDEX_VERSION == 21
    assert open_index(tmp_path) is None
    out = capsys.readouterr().out
    assert "index version 7" in out
    assert f"version {INDEX_VERSION}" in out
    assert "corpus index" in out
