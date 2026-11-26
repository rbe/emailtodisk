"""The relation fact test's thread, with the records the model wrote, and no model (wave 124).

On the owner's run at `a5ce611` the model wrote what bug 143 expected: a
`request`, then an `other` ("zugesandt") and the earlier kickoff `appointment`
in the reply. The index still formed no pair, because the fixture's two mails
shared one sender and had no unit date. `build_answered_thread` builds the
thread between two people with export metadata; this pins what the index does
with it, so the next failure of the model-backed test is about the model.
"""

from __future__ import annotations

import sqlite3

from email_to_disk.analysis import store
from email_to_disk.analysis.analyzers.structured import _with_header_participants
from email_to_disk.analysis.schema import (
    SCHEMA_VERSION,
    EmailAnalysis,
    Event,
    EventKind,
    SourceRef,
)
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.index.build import build_index
from email_to_disk.index.relations import DERIVATION_HEURISTIC, count_open
from email_to_disk.index.schema import index_path
from tests.fixtures import MailboxSpec, build_mailbox
from tests.fixtures.mailbox import build_answered_thread

REQUEST = "bitte senden Sie mir die unterzeichnete Vereinbarung"
SENT = "die unterzeichnete Vereinbarung haben wir Ihnen heute"
KICKOFF = "unser Kickoff-Termin war am 02.03.2024"


def _event(kind: EventKind, date: str, quote: str) -> Event:
    return Event(
        date=date,
        precision="day",
        kind=kind,
        subtype="Versand" if kind is EventKind.OTHER else "",
        description="d",
        actors=(),
        source=SourceRef("message_body.txt", quote),
        confidence=0.9,
    )


def _analyse_as_the_model_did(root) -> sqlite3.Connection:
    storage = ArchiveStorage(root)
    for unit_dir in storage.list_unit_dirs():
        ctx = storage.load_unit(unit_dir)
        if "bitte senden" in ctx.body_text:
            events = (_event(EventKind.REQUEST, "2024-03-20", REQUEST),)
        else:
            events = (
                _event(EventKind.OTHER, "2024-03-14", SENT),
                _event(EventKind.APPOINTMENT, "2024-03-02", KICKOFF),
            )
        store.save(
            unit_dir,
            EmailAnalysis(
                schema_version=SCHEMA_VERSION,
                message_uid=ctx.uid,
                sent_at=ctx.sent_at or ctx.date_str,
                subject=ctx.subject,
                language="German",
                participants=_with_header_participants(ctx, ()),
                gist="g",
                events=events,
                action_items=(),
                model="m",
                generated_at="2024-03-15T00:00:00",
            ),
        )
    build_index(storage)
    conn = sqlite3.connect(index_path(root))
    conn.row_factory = sqlite3.Row
    return conn


def _pairs(conn) -> list[tuple[str, str, str]]:
    return [
        (r["from_kind"], r["to_kind"], r["derivation"])
        for r in conn.execute(
            "SELECT fe.kind AS from_kind, te.kind AS to_kind, r.derivation AS derivation "
            "FROM relations r JOIN events fe ON fe.id = r.from_event "
            "JOIN events te ON te.id = r.to_event"
        )
    ]


def test_the_reported_answer_is_the_requests_candidate(tmp_path):
    """id: ADR-0007"""
    conn = _analyse_as_the_model_did(build_answered_thread(tmp_path / "mailbox"))

    assert [r["date"] is not None for r in conn.execute("SELECT date FROM units")] == [
        True,
        True,
    ]
    # The kickoff is dated before the request was written, so it is refused;
    # the report of the sending is put to `relate`, and nothing closes yet.
    assert _pairs(conn) == [("request", "other", DERIVATION_HEURISTIC)]
    assert count_open(conn).possibly_answered == 1


def test_the_pinned_group_is_why_the_model_backed_test_failed(tmp_path):
    """The same records in the pinned group: one sender for both mails, no unit dates.

    id: ADR-0007
    """
    root = build_mailbox(
        tmp_path / "mailbox", MailboxSpec(groups=frozenset({"answered_request"}))
    )
    conn = _analyse_as_the_model_did(root)

    assert [r["date"] for r in conn.execute("SELECT date FROM units")] == [None, None]
    assert _pairs(conn) == []
