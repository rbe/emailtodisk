"""Module 9C: the index reads what a payment or a decision says about itself.

- Bug 119 (RQ6), decided 17 November: a payment that reports itself paid stays
  an obligation and is closed by itself, outcome fulfilled, so it leaves
  `--unanswered`; `index`'s summary agrees with the list (bug 132's rule). With
  the owner's addresses an open payment says "you owe" or "owed to you", in
  the text, the JSON and the workshop's Query page alike.
- RQ2's third source, decided 16 November: a `decision` that refuses, inside a
  reply edge, reports its obligation refused without `relate`; the owner's
  note and `relate`'s verdict come first.
- Feature 40, decision 5: an event's `actors` are people it is about, evidence
  ``actors``, written after the quote's own.
- An analysis written before the fields indexes as it did.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace

from email_to_disk.analysis import store
from email_to_disk.analysis.schema import EventKind, Participant, SourceRef
from email_to_disk.archive.annotations import add
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.index.build import build_index, format_stats
from email_to_disk.index.query_json import render_json
from email_to_disk.index.query_spec import QuerySpec
from email_to_disk.index.query_text import render_text
from email_to_disk.index.record_roles import ABOUT_ACTORS
from email_to_disk.index.relations import (
    DERIVATION_MODEL,
    DERIVATION_PAID,
    DERIVATION_REPLY,
    OUTCOME_FULFILLED,
    OUTCOME_REFUSED,
    OUTCOME_RESPONDED,
    count_open,
    relation_outcome,
)
from email_to_disk.index.schema import INDEX_VERSION, index_path
from email_to_disk.index.stated import stated_columns
from tests.test_index_query import ask
from tests.test_index_relations import BODY, event, unit
from tests.test_query_page_statements import _js
from tests.test_relations_phase2 import ANNA, BOB, ZOE, headers

OWNER = (ANNA,)


def build(root: Path, **kwargs):
    stats = build_index(ArchiveStorage(root), **kwargs)
    conn = sqlite3.connect(index_path(root))
    conn.row_factory = sqlite3.Row
    return stats, conn


def payment(
    *, state: str = "unstated", direction: str = "unstated", description: str = "Miete"
):
    return replace(
        event(EventKind.PAYMENT, description=description),
        payment_state=state,
        payment_direction=direction,
    )


def decision(outcome: str, date: str = "2024-01-16"):
    return replace(event(EventKind.DECISION, date=date), decision_outcome=outcome)


def unanswered(root: Path, **kwargs):
    spec = QuerySpec(unanswered=True, **kwargs)
    result = ask(root, unanswered=True, **kwargs)
    return result, render_text(result, spec), render_json(result, spec)


def listed(payload: dict) -> list[str]:
    return [r["description"] for u in payload["units"] for r in u["records"]]


def index_version_14_shape(conn) -> list[tuple]:
    """Everything an index held before module 9, by column, for comparing two builds."""
    return [
        tuple(row)
        for row in conn.execute(
            "SELECT e.kind, e.description, r.derivation, r.outcome, r.type "
            "FROM events e LEFT JOIN relations r ON r.from_event = e.id ORDER BY e.id"
        )
    ] + [
        tuple(row)
        for row in conn.execute(
            "SELECT role, value, evidence FROM record_roles ORDER BY record_id, id"
        )
    ]


# ---------------------------------------------------------------------------
# Reading the fields
# ---------------------------------------------------------------------------


def test_the_fields_are_read_by_kind_and_anything_else_is_unstated():
    """id: ADR-0008"""
    assert stated_columns(
        {
            "kind": "payment",
            "payment_direction": "sender_receives",
            "payment_state": "PAID",
        }
    ) == (
        "sender_receives",
        "paid",
        "",
    )
    # Missing, unknown and off-kind alike: never a guess.
    assert stated_columns({"kind": "payment"}) == ("unstated", "unstated", "")
    assert stated_columns({"kind": "payment", "payment_state": "settled"}) == (
        "unstated",
        "unstated",
        "",
    )
    assert stated_columns(
        {"kind": "decision", "decision_outcome": "refused", "payment_state": "paid"}
    ) == (
        "",
        "",
        "refused",
    )
    assert stated_columns({"kind": "request", "payment_state": "paid"}) == ("", "", "")
    assert stated_columns(SimpleNamespace(kind=EventKind.PAYMENT)) == (
        "unstated",
        "unstated",
        "",
    )


def test_the_index_is_version_twenty_one():
    """id: ADR-0008"""
    assert INDEX_VERSION == 21


# ---------------------------------------------------------------------------
# Bug 119: a payment reported paid closes itself
# ---------------------------------------------------------------------------


def _payments(root: Path) -> None:
    unit(
        root,
        "2024-01-15_0930_a_1001",
        [payment(state="paid", description="Gebuehr erhalten")],
        participants=headers(BOB, ANNA),
    )
    unit(
        root,
        "2024-01-20_0930_b_1002",
        [payment(state="due", description="Miete faellig")],
        participants=headers(ZOE, ANNA),
        date="2024-01-20T09:30:00",
    )


def test_a_paid_payment_is_closed_by_itself_and_leaves_unanswered(tmp_path):
    """id: ADR-0008"""
    _payments(tmp_path)

    stats, conn = build(tmp_path)
    result, text, payload = unanswered(tmp_path)

    assert stats.relations.obligations == 2  # still an obligation
    assert stats.relations.closed_by_itself == 1
    assert conn.execute("SELECT count(*) FROM relations").fetchone()[0] == 0
    assert listed(payload) == ["Miete faellig"]
    assert "Gebuehr erhalten" not in text
    assert payload["closed_by_itself"] == 1 and payload["answered"] == 0
    assert "1 payment(s) in scope report the money already paid" in text
    floor = count_open(conn)
    assert (floor.by_itself, floor.unanswered) == (1, 1)
    # Bug 132's rule: the summary's unanswered is the count the list holds.
    assert floor.unanswered == len(listed(payload))
    printed = format_stats(stats, "index")
    assert "by itself" in printed and "a payment that reports itself paid" in printed


def test_a_paid_payment_is_never_paired_nor_put_to_relate(tmp_path):
    """Closed by itself, so neither tier looks for its answer.

    id: ADR-0008
    """
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [payment(state="paid")],
        participants=headers(BOB, ANNA),
        message_id="<one@x>",
    )
    unit(
        tmp_path,
        "2024-01-16_0930_b_1002",
        [decision("accepted")],
        participants=headers(ANNA, BOB),
        message_id="<two@x>",
        in_reply_to=["<one@x>"],
        date="2024-01-16T09:30:00",
    )

    stats, conn = build(tmp_path)

    assert conn.execute("SELECT count(*) FROM relations").fetchone()[0] == 0
    assert stats.relations.edges_reply == stats.relations.edges_candidate == 0


def test_a_note_outranks_the_payment_saying_it_is_paid(tmp_path):
    """id: ADR-0008"""
    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [payment(state="paid", description="Gebuehr")],
        participants=headers(BOB, ANNA),
    )
    add(
        tmp_path / "2024-01-15_0930_a_1001",
        source_file=BODY,
        quote="the quoted span",
        note="Zahlung kam zurueck",
        outcome="refused",
    )

    _, conn = build(tmp_path)
    result, text, payload = unanswered(tmp_path)

    assert [item.hit.closed_by.source for item in result.refused] == ["note"]
    assert payload["closed_by_itself"] == 0
    assert (count_open(conn).by_note, count_open(conn).by_itself) == (1, 0)


def test_the_closure_is_named_reported_paid_in_the_json(tmp_path):
    """Not listed, but `_obligations_in_scope` says how it closed, with its own derivation.

    id: ADR-0008
    """
    from email_to_disk.index.query import _obligations_in_scope
    from email_to_disk.index.query_command import open_index

    unit(
        tmp_path,
        "2024-01-15_0930_a_1001",
        [payment(state="paid")],
        participants=headers(BOB, ANNA),
    )
    build(tmp_path)
    conn = open_index(tmp_path)
    conn.row_factory = sqlite3.Row
    found = _obligations_in_scope(conn, QuerySpec(unanswered=True), {}, None)
    (closed,) = [o.closed_by for o in found.values()]
    assert (closed.source, closed.outcome, closed.derivation) == (
        "itself",
        OUTCOME_FULFILLED,
        DERIVATION_PAID,
    )


# ---------------------------------------------------------------------------
# Bug 119: you owe, owed to you
# ---------------------------------------------------------------------------


def _directions(root: Path) -> None:
    rows = [
        (
            "2024-01-15_0930_a_1001",
            ANNA,
            BOB,
            "sender_pays",
            "Anna zahlt",
        ),  # owner pays
        (
            "2024-01-16_0930_b_1002",
            ANNA,
            BOB,
            "sender_receives",
            "an Anna zu zahlen",
        ),  # owner is paid
        (
            "2024-01-17_0930_c_1003",
            BOB,
            ANNA,
            "sender_receives",
            "an Bob zu zahlen",
        ),  # owner pays
        (
            "2024-01-18_0930_d_1004",
            BOB,
            ANNA,
            "sender_pays",
            "Bob zahlt Anna",
        ),  # owner is paid
        (
            "2024-01-19_0930_e_1005",
            BOB,
            ANNA,
            "unstated",
            "irgendeine Zahlung",
        ),  # unstated
        (
            "2024-01-21_0930_f_1006",
            BOB,
            ZOE,
            "sender_receives",
            "Zoe zahlt Bob",
        ),  # owner not in it
    ]
    for day, (name, sender, recipient, direction, description) in enumerate(
        rows, start=15
    ):
        unit(
            root,
            name,
            [payment(state="due", direction=direction, description=description)],
            participants=headers(sender, recipient),
            date=f"2024-01-{day}T09:30:00",
        )


def test_an_open_payment_says_whether_the_owner_owes_or_is_owed(tmp_path):
    """id: ADR-0008"""
    _directions(tmp_path)

    stats, _ = build(tmp_path, owner_addresses=OWNER)
    result, text, payload = unanswered(tmp_path)

    sides = {
        r["description"]: r["owner_side"]
        for u in payload["units"]
        for r in u["records"]
    }
    assert sides == {
        "Anna zahlt": "payer",
        "an Anna zu zahlen": "payee",
        "an Bob zu zahlen": "payer",
        "Bob zahlt Anna": "payee",
        "irgendeine Zahlung": "",
        "Zoe zahlt Bob": "",
    }
    by_description = {
        description: next(line for line in text.splitlines() if description in line)
        for description in sides
    }
    assert by_description["Anna zahlt"].count("· you owe") == 1
    assert by_description["an Anna zu zahlen"].count("· owed to you") == 1
    assert by_description["an Bob zu zahlen"].count("· you owe") == 1
    assert by_description["Bob zahlt Anna"].count("· owed to you") == 1
    assert (
        "you owe"
        not in by_description["irgendeine Zahlung"] + by_description["Zoe zahlt Bob"]
    )
    assert (
        "owed to you"
        not in by_description["irgendeine Zahlung"] + by_description["Zoe zahlt Bob"]
    )
    assert (stats.relations.owner_payer, stats.relations.owner_payee) == (2, 2)
    assert "payments: 2 you owe, 2 owed to you" in format_stats(stats, "index")


def test_without_an_owner_address_no_payment_names_a_side(tmp_path):
    """id: ADR-0008"""
    _directions(tmp_path)

    build(tmp_path)
    _, text, payload = unanswered(tmp_path)

    assert {r["owner_side"] for u in payload["units"] for r in u["records"]} == {""}
    assert "you owe" not in text and "owed to you" not in text


def test_the_query_page_says_what_the_text_says(tmp_path):
    """id: ADR-0008"""
    _directions(tmp_path)
    build(tmp_path, owner_addresses=OWNER)
    _, text, payload = unanswered(tmp_path)

    records = {r["description"]: r for u in payload["units"] for r in u["records"]}
    out = _js({name: ["obligationLines", [record]] for name, record in records.items()})

    for description, html in out.items():
        line = next(line for line in text.splitlines() if description in line)
        for words in ("you owe", "owed to you"):
            assert (words in html) == (f"· {words}" in line), (description, words)


# ---------------------------------------------------------------------------
# RQ2's third source: a decision's own yes or no
# ---------------------------------------------------------------------------


def _request_answered_by(root: Path, answer) -> None:
    unit(
        root,
        "2024-01-15_0930_a_1001",
        [event(EventKind.REQUEST, description="bitte um Frist")],
        participants=headers(ANNA, BOB),
        message_id="<one@x>",
    )
    unit(
        root,
        "2024-01-16_0930_b_1002",
        [answer],
        participants=headers(BOB, ANNA),
        message_id="<two@x>",
        in_reply_to=["<one@x>"],
        date="2024-01-16T09:30:00",
    )


def _edge(conn) -> tuple[str, str]:
    row = conn.execute("SELECT derivation, outcome FROM relations").fetchone()
    return (row["derivation"], row["outcome"])


def test_a_refusing_decision_in_a_reply_reports_its_obligation_refused(tmp_path):
    """id: ADR-0008"""
    _request_answered_by(tmp_path, decision("refused"))

    _, conn = build(tmp_path)
    result, text, payload = unanswered(tmp_path)

    assert _edge(conn) == (DERIVATION_REPLY, OUTCOME_REFUSED)
    assert listed(payload) == []
    assert payload["refused"]["total"] == 1 and payload["answered"] == 0
    assert "refused in a reply" in text


def test_an_accepting_or_silent_decision_still_responds(tmp_path):
    """id: ADR-0008"""
    for outcome, root in (("accepted", tmp_path / "a"), ("unstated", tmp_path / "u")):
        _request_answered_by(root, decision(outcome))
        _, conn = build(root)
        assert _edge(conn) == (DERIVATION_REPLY, OUTCOME_RESPONDED), outcome


def test_a_note_beats_the_decision_saying_no(tmp_path):
    """id: ADR-0008"""
    _request_answered_by(tmp_path, decision("refused"))
    add(
        tmp_path / "2024-01-15_0930_a_1001",
        source_file=BODY,
        quote="the quoted span",
        note="am Telefon doch zugesagt",
        outcome="responded",
    )

    build(tmp_path)
    result, text, payload = unanswered(tmp_path)

    assert payload["refused"]["total"] == 0
    assert payload["off_channel"] == 1


def test_relates_verdict_beats_the_field_and_the_field_beats_the_kind():
    """id: ADR-0008"""
    refused_decision = dict(answer_kind="decision", decision_outcome="refused")
    assert relation_outcome(
        derivation=DERIVATION_MODEL, verdict_outcome="responded", **refused_decision
    ) == (OUTCOME_RESPONDED)
    assert (
        relation_outcome(derivation=DERIVATION_MODEL, **refused_decision)
        == OUTCOME_REFUSED
    )
    assert (
        relation_outcome(derivation=DERIVATION_REPLY, **refused_decision)
        == OUTCOME_REFUSED
    )
    # Only a decision states it: a payment's outcome is its kind's.
    assert (
        relation_outcome(
            derivation=DERIVATION_REPLY,
            answer_kind="payment",
            decision_outcome="refused",
        )
        == OUTCOME_FULFILLED
    )
    assert relation_outcome(derivation="heuristic", **refused_decision) == ""


# ---------------------------------------------------------------------------
# Feature 40, decision 5: actors are who a record is about
# ---------------------------------------------------------------------------


def test_actors_are_about_with_their_own_evidence_after_the_quote(tmp_path):
    """id: ADR-0008"""
    named = replace(
        event(EventKind.REQUEST, description="Frist fuer Maria"),
        actors=("Maria Weber", "Bob Muster <bob@example.test>", "Maria Weber", ""),
        source=replace(event(EventKind.REQUEST).source, quote="the quoted span"),
    )
    unit(tmp_path, "2024-01-15_0930_a_1001", [named], participants=headers(ANNA, BOB))

    stats, conn = build(tmp_path)

    about = conn.execute(
        "SELECT value, name, address, evidence, cue, person_id FROM record_roles "
        "WHERE role = 'about' ORDER BY id"
    ).fetchall()
    assert [(r["value"], r["evidence"]) for r in about] == [
        ("Maria Weber", ABOUT_ACTORS),
        ("Bob Muster <bob@example.test>", ABOUT_ACTORS),
    ]
    assert (about[1]["name"], about[1]["address"]) == ("Bob Muster", "bob@example.test")
    assert about[1]["person_id"] is not None  # resolved by the address, as any party is
    assert "actors 2" in format_stats(stats, "index")
    result = ask(tmp_path, about=("bob@example.test",))
    assert [e.description for u in result.units for e in u.events] == [
        "Frist fuer Maria"
    ]


def test_an_actor_row_comes_after_the_quotes_own_about_row(tmp_path):
    """id: ADR-0008"""
    quoted = replace(
        event(EventKind.REQUEST),
        actors=("Bob Muster",),
        source=replace(event(EventKind.REQUEST).source, quote="the quoted span"),
    )
    d = unit(
        tmp_path, "2024-01-15_0930_a_1001", [quoted], participants=headers(ANNA, BOB)
    )
    (d / BODY).write_text("the quoted span bob@example.test", encoding="utf-8")
    raw = json.loads(store.analysis_path(d).read_text(encoding="utf-8"))
    raw["events"][0]["source"]["quote"] = "the quoted span bob@example.test"
    store.analysis_path(d).write_text(json.dumps(raw), encoding="utf-8")

    _, conn = build(tmp_path)

    evidence = [
        r[0]
        for r in conn.execute(
            "SELECT evidence FROM record_roles WHERE role = 'about' ORDER BY id"
        )
    ]
    assert evidence == ["quote", ABOUT_ACTORS]


# ---------------------------------------------------------------------------
# An analysis written before the fields
# ---------------------------------------------------------------------------


def _strip_new_fields(unit_dir: Path) -> None:
    path = store.analysis_path(unit_dir)
    raw = json.loads(path.read_text(encoding="utf-8"))
    for record in raw["events"]:
        for key in ("payment_direction", "payment_state", "decision_outcome"):
            record.pop(key, None)
    path.write_text(json.dumps(raw), encoding="utf-8")


def _mixed(root: Path) -> list[Path]:
    return [
        unit(
            root,
            "2024-01-15_0930_a_1001",
            [event(EventKind.REQUEST), payment(), event(EventKind.COMMITMENT)],
            participants=headers(ANNA, BOB),
            message_id="<one@x>",
        ),
        unit(
            root,
            "2024-01-16_0930_b_1002",
            [decision("unstated"), payment()],
            participants=headers(BOB, ANNA),
            message_id="<two@x>",
            in_reply_to=["<one@x>"],
            date="2024-01-16T09:30:00",
        ),
    ]


def test_an_old_analysis_indexes_as_before(tmp_path):
    """id: ADR-0008"""
    old, new = tmp_path / "old", tmp_path / "new"
    for unit_dir in _mixed(old):
        _strip_new_fields(unit_dir)
        assert "payment_state" not in store.analysis_path(unit_dir).read_text(
            encoding="utf-8"
        )
    _mixed(new)

    old_stats, old_conn = build(old, owner_addresses=OWNER)
    new_stats, new_conn = build(new, owner_addresses=OWNER)

    assert index_version_14_shape(old_conn) == index_version_14_shape(new_conn)
    assert count_open(old_conn) == count_open(new_conn)
    assert old_stats.relations.closed_by_itself == 0
    assert [
        tuple(r)
        for r in old_conn.execute(
            "SELECT kind, payment_direction, payment_state, decision_outcome, owner_side "
            "FROM events ORDER BY id"
        )
    ] == [
        ("request", "", "", "", ""),
        ("payment", "unstated", "unstated", "", ""),
        ("commitment", "", "", "", ""),
        ("decision", "", "", "unstated", ""),
        ("payment", "unstated", "unstated", "", ""),
    ]
    # Unstated closes nothing by itself: the reply still answers, by kind.
    edges = [
        tuple(r) for r in old_conn.execute("SELECT derivation, outcome FROM relations")
    ]
    assert edges and {derivation for derivation, _ in edges} == {DERIVATION_REPLY}
    assert OUTCOME_REFUSED not in {outcome for _, outcome in edges}
    _, old_text, old_payload = unanswered(old)
    _, new_text, new_payload = unanswered(new)
    assert old_text == new_text and old_payload == new_payload


# ---------------------------------------------------------------------------
# "The sender" is the record's own author: a letter's, not the mail's
# ---------------------------------------------------------------------------


def _attached(
    root: Path, name: str, *, sender: str, to: str, text: str, events, named=()
) -> None:
    """A mail with one attached file, converted, as `test_index_record_roles` builds one."""
    from email_to_disk.archive.provenance import (
        SIDECAR_MANIFEST_NAME,
        SidecarRecord,
        render_manifest,
    )
    from tests.test_index_record_roles import mail, mail_participants, save

    unit_dir = mail(
        root,
        name,
        body="Anbei das Schreiben.\nBitte zahlen Sie 300 EUR.\n",
        sender=sender,
        to=to,
    )
    (unit_dir / "brief.pdf").write_bytes(b"%PDF-1.4 placeholder")
    (unit_dir / "brief.pdf.md").write_text(text, encoding="utf-8")
    (unit_dir / SIDECAR_MANIFEST_NAME).write_text(
        render_manifest({"brief.pdf.md": SidecarRecord(source_file="brief.pdf")}),
        encoding="utf-8",
    )
    save(
        unit_dir,
        events=events,
        participants=[*mail_participants(sender=sender, to=(to,)), *named],
    )


def _payment_in(quote: str, file: str, direction: str):
    from tests.test_index_record_roles import event as located_event

    return replace(
        located_event(quote, file=file),
        kind=EventKind.PAYMENT,
        payment_direction=direction,
    )


def test_a_payment_in_an_attached_letter_is_read_against_the_letters_writer(tmp_path):
    """id: ADR-0008"""
    from tests.test_index_record_roles import BERND, LETTER, RALF

    # Ralf forwards the landlord's letter to Bernd, the owner. The letter asks
    # for money to go to its writer: Bernd, whom it addresses, owes it.
    _attached(
        tmp_path,
        "2018-06-08_0900_letter_0001",
        sender=RALF,
        to=BERND,
        text=LETTER,
        events=[
            _payment_in(
                "die Miete für März ist offen", "brief.pdf.md", "sender_receives"
            )
        ],
        named=[
            Participant(
                "Bernd Krause",
                "",
                "recipient",
                provenance="document",
                source=SourceRef("brief.pdf.md", "Herr Krause"),
            )
        ],
    )
    # Bernd sends a file nobody signs: its writer is unknown, so its payment
    # names no side, though the mail is his; his own sentence beside it does.
    _attached(
        tmp_path,
        "2018-06-09_0900_plain_0002",
        sender=BERND,
        to=RALF,
        text="Zahlungsaufstellung\n\nBitte zahlen Sie 300 EUR.\n",
        events=[
            _payment_in("Bitte zahlen Sie 300 EUR.", "brief.pdf.md", "sender_receives"),
            _payment_in("Bitte zahlen Sie 300 EUR.", BODY, "sender_receives"),
        ],
    )

    _, conn = build(tmp_path, owner_addresses=("bernd@example.test",))

    sides = [
        (r["path"].split("_")[-2], r["source_file"], r["owner_side"])
        for r in conn.execute(
            "SELECT u.path AS path, e.source_file AS source_file, e.owner_side AS owner_side "
            "FROM events e JOIN units u ON u.id = e.unit_id ORDER BY e.id"
        )
    ]
    assert sides == [
        ("letter", "brief.pdf.md", "payer"),
        ("plain", "brief.pdf.md", ""),
        ("plain", BODY, "payee"),
    ]
