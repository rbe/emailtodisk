"""``query`` asks who said a record, to whom, about whom and when (feature 40, step 6).

Every index here but the last is written row by row with ``create_schema``
and direct inserts, so these tests pin what ``query`` reads from
``statements`` and ``record_roles`` whatever ``index`` later learns to write
into them, and they can say exactly which party is resolved and which is not.
The last is built by ``index`` from a thread on disk, end to end.

The properties that matter are the feature's own:

- a record filter selects records, not units: the owner's commitment on a
  message to Anna is not something Anna said (review RQ1);
- a quoted copy of a record whose original is in the archive is hidden, and
  counted, rather than filed once per reply that quotes it (decision 2);
- a person query says how many records in scope it could not judge, and why.
"""

from __future__ import annotations

import json
import sqlite3
from email.message import EmailMessage
from pathlib import Path
from types import SimpleNamespace

from email_to_disk.analysis import store
from email_to_disk.analysis.schema import (
    SCHEMA_VERSION,
    EmailAnalysis,
    Event,
    EventKind,
    Participant,
    SourceRef,
)
from email_to_disk.archive import time_frame
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.archive.provenance import (
    SIDECAR_MANIFEST_NAME,
    SidecarRecord,
    render_manifest,
)
from email_to_disk.index.build import build_index
from email_to_disk.index.dates import filed_date
from email_to_disk.index.people import MANUAL_PEOPLE_FILENAME, normalise
from email_to_disk.index.query import said_at_shown, search
from email_to_disk.index.query_command import open_index, run_query
from email_to_disk.index.query_json import render_json
from email_to_disk.index.query_spec import QuerySpec, spec_from_args
from email_to_disk.index.query_text import render_text
from email_to_disk.index.saved_queries import (
    SAVED_QUERIES_FILENAME,
    spec_from_payload,
    spec_to_payload,
)
from email_to_disk.index.record_roles import format_attribution
from email_to_disk.index.schema import create_schema, index_path

ZONE = "Europe/Berlin"
FIRST = "2024-01-10_0800_a_1000"
REPLY = "2024-01-15_0930_b_1001"


class Index:
    """An index written by hand: the tables ``query`` reads, and nothing else."""

    def __init__(self, root: Path, zone: str = ZONE) -> None:
        self.zone = zone
        self.conn = sqlite3.connect(index_path(root))
        create_schema(self.conn)
        self.conn.execute(
            "INSERT INTO meta (key, value) VALUES ('time_zone', ?)", (zone,)
        )
        self.ordinals: dict[int, int] = {}

    def unit(
        self,
        path: str,
        *,
        date: str = "2024-01-15T09:30:00+01:00",
        source_kind: str = "mail",
        subject: str = "a subject",
    ) -> int:
        cursor = self.conn.execute(
            """
            INSERT INTO units (path, source_kind, subject, date, date_original, instant,
                               analysis_state)
            VALUES (?, ?, ?, ?, ?, ?, 'analysed')
            """,
            (
                path,
                source_kind,
                subject,
                time_frame.stamp_in(date, self.zone)[:19],
                date,
                time_frame.instant_key(date, self.zone),
            ),
        )
        return int(cursor.lastrowid)

    def person(
        self, name: str, *, address: str = "", aliases: tuple[str, ...] = ()
    ) -> int:
        cursor = self.conn.execute(
            "INSERT INTO people (key, display_name, address, origin) VALUES (?, ?, ?, 'headers')",
            (address or f"manual:{normalise(name)}", name, address),
        )
        person_id = int(cursor.lastrowid)
        for value in (name, address, *aliases):
            if value:
                self.conn.execute(
                    """
                    INSERT OR IGNORE INTO aliases (person_id, value, normalised, kind, evidence)
                    VALUES (?, ?, ?, ?, 'headers')
                    """,
                    (
                        person_id,
                        value,
                        normalise(value),
                        "address" if "@" in value else "name",
                    ),
                )
        return person_id

    def mention(self, unit_id: int, value: str, person_id: int | None) -> None:
        self.conn.execute(
            """
            INSERT INTO mentions (unit_id, value, normalised, origin, person_id, resolution)
            VALUES (?, ?, ?, 'participant', ?, ?)
            """,
            (
                unit_id,
                value,
                normalise(value),
                person_id,
                "address" if person_id else "unknown",
            ),
        )

    def event(
        self,
        unit_id: int,
        *,
        kind: str = "statement",
        date: str | None = "2024-01-15",
        description: str = "something was stated",
        quote: str = "the quoted span",
        verified: bool = True,
    ) -> int:
        ordinal = self.ordinals.get(unit_id, 0)
        self.ordinals[unit_id] = ordinal + 1
        cursor = self.conn.execute(
            """
            INSERT INTO all_events (unit_id, ordinal, date, date_filed, kind, description,
                                    verified, source_file, quote)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'message_body.txt', ?)
            """,
            (
                unit_id,
                ordinal,
                date,
                filed_date(date),
                kind,
                description,
                int(verified),
                quote,
            ),
        )
        return int(cursor.lastrowid)

    def statement(
        self,
        event_id: int,
        *,
        location: str = "quote",
        span_kind: str = "own",
        said_at: str | None = None,
        original: str = "",
        precision: str = "",
        evidence: str = "",
        quoted_from: int | None = None,
        duplicate_of: int | None = None,
    ) -> None:
        self.conn.execute(
            """
            INSERT INTO statements (record_kind, record_id, unit_id, span_kind, location,
                                    said_at, said_at_instant, said_at_original,
                                    said_at_precision, said_at_evidence,
                                    quoted_from_unit, duplicate_of)
            VALUES ('event', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event_id,
                self.unit_of(event_id),
                span_kind,
                location,
                said_at,
                time_frame.instant_key(said_at, self.zone) if said_at else None,
                original or (said_at or ""),
                precision,
                evidence,
                quoted_from,
                duplicate_of,
            ),
        )

    def role(
        self,
        event_id: int,
        role: str,
        *,
        name: str = "",
        address: str = "",
        person: int | None = None,
        resolution: str = "",
        evidence: str = "headers",
        disputed: bool = False,
        cue: str = "",
    ) -> None:
        value = f"{name} <{address}>" if name and address else name or address
        self.conn.execute(
            """
            INSERT INTO record_roles (record_kind, record_id, unit_id, role, value, name,
                                      address, normalised, person_id, resolution,
                                      evidence, disputed, cue)
            VALUES ('event', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event_id,
                self.unit_of(event_id),
                role,
                value,
                name,
                address,
                normalise(name or address),
                person,
                resolution or ("address" if person else "unknown"),
                evidence,
                int(disputed),
                cue,
            ),
        )

    def unit_of(self, event_id: int) -> int:
        return int(
            self.conn.execute(
                "SELECT unit_id FROM events WHERE id = ?", (event_id,)
            ).fetchone()[0]
        )

    def done(self) -> None:
        self.conn.commit()
        self.conn.close()


def run(root: Path, **kwargs):
    """The result, its text and its JSON for one question."""
    spec = QuerySpec(**kwargs)
    conn = open_index(root)
    try:
        result = search(conn, spec)
    finally:
        conn.close()
    return result, render_text(result, spec), render_json(result, spec)


def ask(root: Path, **kwargs):
    return run(root, **kwargs)[0]


def records(result) -> list[tuple[str, str]]:
    return [
        (unit.path, hit.description) for unit in result.units for hit in unit.events
    ]


def letters(root: Path) -> dict[str, int]:
    """Anna asks the owner for a contract; he answers, quoting her.

    The reply holds the owner's commitment, a quoted copy of Anna's request
    (its original is the first message), and an older line of Anna's quoted
    from a message this archive does not hold - the only copy, so it stays.
    """
    index = Index(root)
    ralf = index.person("Ralf Owner", address="ralf@example.test")
    anna = index.person("Anna Beispiel", address="anna@example.test")

    first = index.unit(FIRST, date="2024-01-10T08:00:00+01:00", subject="Vertrag")
    index.mention(first, "anna@example.test", anna)
    request = index.event(
        first,
        kind="request",
        date=None,
        description="Bitte um den Vertrag",
        quote="Bitte schicken Sie mir den Vertrag",
    )
    index.statement(
        request,
        said_at="2024-01-10T08:00:00",
        original="2024-01-10T08:00:00+01:00",
        precision="second",
        evidence="headers",
    )
    index.role(
        request,
        "speaker",
        name="Anna Beispiel",
        address="anna@example.test",
        person=anna,
    )
    index.role(
        request,
        "addressee",
        name="Ralf Owner",
        address="ralf@example.test",
        person=ralf,
    )

    reply = index.unit(REPLY, date="2024-01-15T09:30:00+01:00", subject="Re: Vertrag")
    index.mention(reply, "anna@example.test", anna)
    promise = index.event(
        reply,
        kind="commitment",
        date="2024-01-19",
        description="Vertrag kommt bis Freitag",
        quote="Ich schicke Ihnen den Vertrag bis Freitag",
    )
    index.statement(
        promise,
        said_at="2024-01-15T09:30:00",
        original="2024-01-15T09:30:00+01:00",
        precision="second",
        evidence="headers",
    )
    index.role(
        promise, "speaker", name="Ralf Owner", address="ralf@example.test", person=ralf
    )
    index.role(
        promise,
        "addressee",
        name="Anna Beispiel",
        address="anna@example.test",
        person=anna,
    )
    copy = index.event(
        reply,
        kind="request",
        date=None,
        description="Bitte um den Vertrag",
        quote="Bitte schicken Sie mir den Vertrag",
    )
    index.statement(
        copy,
        span_kind="quoted",
        said_at="2024-01-10T08:00:00",
        original="2024-01-10T08:00",
        precision="minute",
        evidence="quoted-header",
        quoted_from=first,
        duplicate_of=request,
    )
    index.role(
        copy,
        "speaker",
        name="Anna Beispiel",
        person=anna,
        resolution="name",
        evidence="quoted-header",
        cue="Am 10.01.2024 um 08:00 schrieb Anna Beispiel:",
    )
    older = index.event(
        reply,
        kind="deadline",
        date="2024-01-31",
        description="Frist Ende Januar",
        quote="Die Frist endet am 31. Januar",
    )
    index.statement(
        older,
        span_kind="quoted",
        said_at="2023-12-20T10:00:00",
        original="2023-12-20T10:00",
        precision="minute",
        evidence="quoted-header",
    )
    index.role(
        older,
        "speaker",
        name="Anna Beispiel",
        person=anna,
        resolution="name",
        evidence="quoted-header",
    )
    index.done()
    return {
        "ralf": ralf,
        "anna": anna,
        "request": request,
        "promise": promise,
        "copy": copy,
    }


# ---------------------------------------------------------------------------
# Records, not units
# ---------------------------------------------------------------------------


def test_said_by_lists_what_that_person_said_not_the_units_they_were_in(tmp_path):
    """id: ADR-0008"""
    letters(tmp_path)

    by_anna = ask(tmp_path, said_by=("Anna Beispiel",))
    by_ralf = ask(tmp_path, said_by=("ralf@example.test",))

    assert records(by_anna) == [
        (REPLY, "Frist Ende Januar"),
        (FIRST, "Bitte um den Vertrag"),
    ]
    assert records(by_ralf) == [(REPLY, "Vertrag kommt bis Freitag")]


def test_the_owners_commitment_on_a_message_to_anna_is_not_annas(tmp_path):
    """RQ1: --person selects the unit; --said-by selects the record.

    id: ADR-0008
    """
    letters(tmp_path)

    said = ask(tmp_path, said_by=("Anna Beispiel",), kinds=("commitment",))
    involved = ask(tmp_path, person=("Anna Beispiel",), kinds=("commitment",))

    assert said.matched_units == 0
    assert records(involved) == [(REPLY, "Vertrag kommt bis Freitag")]


def test_a_signer_said_the_letter_they_signed(tmp_path):
    """id: ADR-0008"""
    index = Index(tmp_path)
    hans = index.person("Hans Muster", address="hans@muster.test")
    letter = index.unit("2024-02-01_0000_c_1002", source_kind="document")
    notice = index.event(
        letter, description="Kuendigung zum Monatsende", quote="kuendigen wir"
    )
    index.statement(
        notice,
        span_kind="document",
        said_at="2024-02-01",
        precision="day",
        evidence="letter",
    )
    index.role(
        notice, "speaker", name="Muster GmbH", evidence="letter", cue="Muster GmbH"
    )
    index.role(
        notice,
        "signer",
        name="Hans Muster",
        person=hans,
        resolution="name",
        evidence="letter",
    )
    index.done()

    result, printed, _ = run(tmp_path, said_by=("Hans Muster",))

    assert records(result) == [("2024-02-01_0000_c_1002", "Kuendigung zum Monatsende")]
    assert (
        "by Muster GmbH [letter, unresolved], signed Hans Muster [letter] · to unknown "
        "· 2024-02-01 [letter]"
    ) in printed


def test_said_to_and_about_read_their_own_roles(tmp_path):
    """id: ADR-0008"""
    index = Index(tmp_path)
    anna = index.person("Anna Beispiel", address="anna@example.test")
    bob = index.person("Bob Muster", address="bob@example.test")
    unit = index.unit("2024-03-01_0900_d_1003")
    to_anna = index.event(unit, description="to anna")
    index.role(to_anna, "speaker", name="Bob Muster", person=bob)
    index.role(to_anna, "addressee", name="Anna Beispiel", person=anna)
    about_anna = index.event(unit, description="about anna")
    index.role(about_anna, "speaker", name="Bob Muster", person=bob)
    index.role(
        about_anna,
        "about",
        name="Anna Beispiel",
        person=anna,
        resolution="name",
        evidence="quote",
    )
    by_anna = index.event(unit, description="by anna")
    index.role(by_anna, "speaker", name="Anna Beispiel", person=anna)
    index.done()

    assert [d for _, d in records(ask(tmp_path, said_to=("Anna Beispiel",)))] == [
        "to anna"
    ]
    assert [d for _, d in records(ask(tmp_path, about=("anna@example.test",)))] == [
        "about anna"
    ]
    assert [d for _, d in records(ask(tmp_path, said_by=("Anna Beispiel",)))] == [
        "by anna"
    ]
    # --person is unchanged by any of this: no mention, no unit.
    assert ask(tmp_path, person=("Anna Beispiel",)).matched_units == 0


# ---------------------------------------------------------------------------
# Matching a person, and saying when it was not one
# ---------------------------------------------------------------------------


def test_a_resolved_row_matches_by_its_person_and_an_unresolved_one_by_its_string(
    tmp_path,
):
    """id: ADR-0008"""
    index = Index(tmp_path)
    anna = index.person("Anna Beispiel", address="anna@example.test")
    unit = index.unit("2024-03-01_0900_d_1003")
    by_name = index.event(unit, description="resolved by name")
    index.role(by_name, "speaker", name="Anna Beispiel", person=anna, resolution="name")
    by_address = index.event(unit, description="resolved by address")
    index.role(
        by_address,
        "speaker",
        name="Dr. A. B.",
        address="anna@example.test",
        person=anna,
    )
    literal = index.event(unit, description="an unresolved name")
    index.role(literal, "speaker", name="Frau Schmidt", evidence="quoted-header")
    stranger = index.event(unit, description="an unresolved address")
    index.role(
        stranger,
        "speaker",
        name="Carol Weg",
        address="carol@elsewhere.test",
        evidence="quoted-header",
    )
    index.done()

    person = ask(tmp_path, said_by=("ANNA@example.test",))
    by_string = ask(tmp_path, said_by=("frau  schmidt",))
    by_address = ask(tmp_path, said_by=("Carol@Elsewhere.test",))
    resolved_elsewhere = ask(tmp_path, said_by=("Dr. A. B.",))

    assert sorted(d for _, d in records(person)) == [
        "resolved by address",
        "resolved by name",
    ]
    assert not person.notes
    assert [d for _, d in records(by_string)] == ["an unresolved name"]
    assert by_string.notes == [
        "'frau  schmidt' is not a resolved person; matched 1 record(s) on the literal "
        "string only. `people.json` can merge it."
    ]
    assert [d for _, d in records(by_address)] == ["an unresolved address"]
    # A row the person model resolved is that person, whatever the line called
    # them: a string that is no alias of hers does not reach it.
    assert resolved_elsewhere.matched_units == 0


def test_a_name_several_people_answer_to_includes_them_all_and_says_so(tmp_path):
    """id: ADR-0008"""
    index = Index(tmp_path)
    one = index.person("Anna", address="one@example.test")
    two = index.person("Anna", address="two@example.test")
    unit = index.unit("2024-03-01_0900_d_1003")
    first = index.event(unit, description="the first Anna")
    index.role(first, "speaker", name="Anna", address="one@example.test", person=one)
    second = index.event(unit, description="the second Anna")
    index.role(second, "speaker", name="Anna", address="two@example.test", person=two)
    index.done()

    both = ask(tmp_path, said_by=("Anna",))
    one_of_them = ask(tmp_path, said_by=("one@example.test",))
    twice = ask(tmp_path, person=("Anna",), said_by=("Anna",))

    assert sorted(d for _, d in records(both)) == ["the first Anna", "the second Anna"]
    assert both.notes == [
        "'Anna' names 2 people in this archive; all of them are included. "
        "Use an address to pick one."
    ]
    assert [d for _, d in records(one_of_them)] == ["the first Anna"]
    assert not one_of_them.notes
    # One fact about one string, said once whichever flags asked it.
    assert sum("names 2 people" in note for note in twice.notes) == 1


def test_a_shared_display_name_is_matched_as_a_string_and_said_to_be_one(tmp_path):
    """id: ADR-0008"""
    index = Index(tmp_path)
    index.conn.execute(
        "INSERT INTO shared_names (normalised, value, owners, domain) "
        "VALUES ('service team', 'Service Team', 6, 'muster.test')"
    )
    unit = index.unit("2024-03-01_0900_d_1003")
    reply = index.event(unit, description="from the team")
    index.role(reply, "speaker", name="Service Team", resolution="shared")
    index.done()

    result = ask(tmp_path, said_by=("Service Team",))

    assert [d for _, d in records(result)] == ["from the team"]
    assert result.notes == [
        "'Service Team' is a display name on 6 different addresses all on muster.test, "
        "so it names no one person. Matched 1 record(s) naming it as speaker or signer "
        "on the literal string."
    ]


def test_a_topic_in_people_json_is_matched_as_a_string_and_said_to_be_one(tmp_path):
    """id: ADR-0008"""
    (tmp_path / MANUAL_PEOPLE_FILENAME).write_text(
        json.dumps(
            {"people": [], "topics": [{"name": "Kindergarten", "kind": "place"}]}
        ),
        encoding="utf-8",
    )
    index = Index(tmp_path)
    unit = index.unit("2024-03-01_0900_d_1003")
    record = index.event(unit, description="about the kindergarten")
    index.role(record, "about", name="Kindergarten", evidence="named-in-text")
    index.done()

    result = ask(tmp_path, about=("Kindergarten",))

    assert [d for _, d in records(result)] == ["about the kindergarten"]
    assert result.notes == [
        "'Kindergarten' is a place in people.json, not a person. Matched 1 record(s) "
        "naming it as someone they are about on the literal string."
    ]


def test_repeating_a_flag_narrows_and_so_does_adding_another(tmp_path):
    """id: ADR-0008"""
    index = Index(tmp_path)
    anna = index.person("Anna Beispiel", address="anna@example.test")
    bob = index.person("Bob Muster", address="bob@example.test")
    unit = index.unit("2024-03-01_0900_d_1003")
    both = index.event(unit, description="signed by both")
    index.role(
        both,
        "speaker",
        name="Anna Beispiel",
        person=anna,
        evidence="named-in-text",
        disputed=True,
    )
    index.role(
        both, "speaker", name="Bob Muster", person=bob, evidence="letter", disputed=True
    )
    only_anna = index.event(unit, description="anna to bob")
    index.role(only_anna, "speaker", name="Anna Beispiel", person=anna)
    index.role(only_anna, "addressee", name="Bob Muster", person=bob)
    only_bob = index.event(unit, description="bob alone")
    index.role(only_bob, "speaker", name="Bob Muster", person=bob)
    index.done()

    together = ask(tmp_path, said_by=("Anna Beispiel", "Bob Muster"))
    to_bob = ask(tmp_path, said_by=("Anna Beispiel",), said_to=("Bob Muster",))
    nobody = ask(tmp_path, said_by=("Anna Beispiel", "Nobody At All"))

    assert [d for _, d in records(together)] == ["signed by both"]
    assert [d for _, d in records(to_bob)] == ["anna to bob"]
    assert nobody.matched_units == 0


def test_a_record_filter_nobody_resolved_narrows_to_nothing():
    """A caller that skipped resolving a value must not get every record back.

    id: ADR-0008
    """
    from email_to_disk.index.query import _event_clauses

    where, _ = _event_clauses(QuerySpec(said_by=("Anna",)))

    assert "0" in where.split(" AND ")


# ---------------------------------------------------------------------------
# When it was said
# ---------------------------------------------------------------------------


def said_on(root: Path) -> None:
    index = Index(root)
    unit = index.unit("2024-12-01_0900_e_1004", date="2024-12-01T09:00:00+01:00")
    for description, said_at, precision in (
        ("end of november", "2024-11-30T10:00:00", "minute"),
        ("mid december", "2024-12-15T09:30:00", "second"),
        ("a letter dated new year's eve", "2024-12-31", "day"),
        # 23:10 UTC on the 31st, but the declared zone's day is the 1st.
        ("just after midnight", "2025-01-01T00:10:00", "minute"),
        ("nothing states when", None, ""),
    ):
        record = index.event(unit, date=None, description=description)
        index.statement(
            record, said_at=said_at, precision=precision, evidence="headers"
        )
    index.event(unit, date=None, description="never attributed")
    index.event(unit, kind="payment", date=None, description="a payment nobody dated")
    index.done()


def test_said_since_and_until_take_a_partial_date_and_keep_the_period_it_names(
    tmp_path,
):
    """id: ADR-0008"""
    said_on(tmp_path)

    december = ask(tmp_path, said_since="2024-12", said_until="2024-12")
    to_the_31st = ask(tmp_path, said_until="2024-12-31")
    from_2025 = ask(tmp_path, said_since="2025")

    assert sorted(d for _, d in records(december)) == [
        "a letter dated new year's eve",
        "mid december",
    ]
    assert sorted(d for _, d in records(to_the_31st)) == [
        "a letter dated new year's eve",
        "end of november",
        "mid december",
    ]
    assert [d for _, d in records(from_2025)] == ["just after midnight"]


def test_a_record_nothing_dates_cannot_match_and_is_counted_in_scope(tmp_path):
    """id: ADR-0008"""
    said_on(tmp_path)

    everything = ask(tmp_path, said_since="2024")
    statements_only = ask(tmp_path, said_since="2024", kinds=("statement",))
    payments = ask(tmp_path, said_since="2024", kinds=("payment",))

    note = (
        "record(s) in scope have no known said_at - nothing states when they were "
        "said - and cannot match --said-since or --said-until."
    )
    # No said_at, no statement row, and a payment with neither.
    assert everything.said_at_unknown == 3
    assert f"3 {note}" in everything.notes
    assert statements_only.said_at_unknown == 2
    assert payments.said_at_unknown == 1
    assert payments.matched_units == 0


def test_said_at_is_shown_in_the_index_zone_to_the_precision_stated():
    """id: ADR-0008"""
    assert said_at_shown(
        "2024-01-10T08:00:00", "2024-01-10T08:00:00+01:00", "second", ZONE
    ) == ("2024-01-10 08:00:00")
    assert said_at_shown("2024-01-10T08:00:00", "2024-01-10T08:00", "minute", ZONE) == (
        "2024-01-10 08:00"
    )
    assert said_at_shown("2018-06-07", "2018-06-07", "day", ZONE) == "2018-06-07"
    # A UTC server's Date: the zone's clock, and the sender's where it differs.
    assert (
        said_at_shown(
            "2024-03-14T00:30:00", "2024-03-13T23:30:00+00:00", "minute", ZONE
        )
        == "2024-03-14 00:30 (sent 2024-03-13 23:30 +00:00)"
    )
    # Prose the source wrote is not a stamp; the stored wall clock is used.
    assert said_at_shown("2024-03-14T00:30:00", "Do, 14. März", "minute", ZONE) == (
        "2024-03-14 00:30"
    )
    assert said_at_shown("", "im Juni 2018", "", ZONE) == ""


# ---------------------------------------------------------------------------
# Quoted copies (decision 2)
# ---------------------------------------------------------------------------


def test_a_quoted_copy_is_hidden_and_counted_unless_asked_for(tmp_path):
    """id: ADR-0008"""
    letters(tmp_path)

    default = ask(tmp_path)
    with_copies = ask(tmp_path, with_quoted_copies=True)

    assert (REPLY, "Bitte um den Vertrag") not in records(default)
    assert records(default).count((FIRST, "Bitte um den Vertrag")) == 1
    assert default.quoted_copies_hidden == 1
    assert (
        "1 record(s) are copies of a statement whose original message is in the "
        "archive, quoted or read from the same attachment, and are listed there rather "
        "than here. --with-quoted-copies shows them."
    ) in default.notes
    copy = [
        hit
        for unit in with_copies.units
        if unit.path == REPLY
        for hit in unit.events
        if hit.description == "Bitte um den Vertrag"
    ]
    assert len(copy) == 1
    assert copy[0].quoted_copy
    assert copy[0].copy_of == f"{FIRST}#0"
    assert copy[0].quoted_from == FIRST
    assert with_copies.quoted_copies_hidden == 0
    assert not any("--with-quoted-copies" in note for note in with_copies.notes)


def test_a_copy_of_an_obligation_is_the_same_obligation(tmp_path):
    """id: ADR-0008"""
    letters(tmp_path)

    unanswered = ask(tmp_path, unanswered=True)
    with_copies = ask(tmp_path, unanswered=True, with_quoted_copies=True)

    assert sorted(records(unanswered)) == [
        (FIRST, "Bitte um den Vertrag"),
        (REPLY, "Frist Ende Januar"),
        (REPLY, "Vertrag kommt bis Freitag"),
    ]
    assert unanswered.quoted_copies_hidden == 1
    assert (REPLY, "Bitte um den Vertrag") in records(with_copies)


def test_a_unit_holding_only_copies_is_not_selected_by_a_record_filter(tmp_path):
    """id: ADR-0008"""
    index = Index(tmp_path)
    first = index.unit(FIRST, date="2024-01-10T08:00:00+01:00")
    original = index.event(first, kind="request")
    reply = index.unit(REPLY)
    copy = index.event(reply, kind="request")
    index.statement(copy, span_kind="quoted", quoted_from=first, duplicate_of=original)
    index.done()

    requests = ask(tmp_path, kinds=("request",))
    shelf = ask(tmp_path)

    assert [unit.path for unit in requests.units] == [FIRST]
    assert requests.quoted_copies_hidden == 1
    # Asked nothing of records, the shelf still lists the reply - without the copy.
    assert {unit.path: len(unit.events) for unit in shelf.units} == {FIRST: 1, REPLY: 0}


# ---------------------------------------------------------------------------
# Denominators
# ---------------------------------------------------------------------------


def test_a_role_query_says_how_many_records_in_scope_it_cannot_judge_and_why(tmp_path):
    """id: ADR-0008"""
    index = Index(tmp_path)
    anna = index.person("Anna Beispiel", address="anna@example.test")
    unit = index.unit("2024-03-01_0900_d_1003")
    resolved = index.event(unit, description="resolved")
    index.role(resolved, "speaker", name="Anna Beispiel", person=anna)
    index.event(unit, description="nothing states a speaker")
    unresolved = index.event(unit, description="unresolved")
    index.role(unresolved, "speaker", name="die Sachbearbeiterin", resolution="unknown")
    ambiguous = index.event(unit, description="ambiguous")
    index.role(ambiguous, "speaker", name="Anna", resolution="ambiguous")
    shared = index.event(unit, description="shared")
    index.role(shared, "speaker", name="Service Team", resolution="shared")
    both = index.event(unit, description="ambiguous and shared")
    index.role(both, "speaker", name="Service Team", resolution="shared")
    index.role(both, "speaker", name="Anna", resolution="ambiguous")
    by_addressee = index.event(unit, description="an addressee is not a speaker")
    index.role(by_addressee, "addressee", name="Anna Beispiel", person=anna)
    index.event(unit, kind="payment", description="out of scope")
    copy = index.event(unit, description="a hidden copy is not in scope")
    index.statement(copy, span_kind="quoted", duplicate_of=resolved)
    index.done()

    result, printed, payload = run(
        tmp_path, said_by=("Anna Beispiel",), kinds=("statement",)
    )
    found = result.role_coverage["said_by"]

    assert (found.records, found.resolved) == (7, 1)
    assert (found.unknown, found.unresolved, found.ambiguous, found.shared) == (
        2,
        1,
        2,
        1,
    )
    assert (
        "--said-by: 1 of 7 record(s) in scope name a resolved person as speaker or signer; "
        "6 cannot match a person: 2 unknown (nothing states one), 1 unresolved, "
        "2 ambiguous, 1 naming an organisation or role."
    ) in printed
    assert payload["role_coverage"] == {
        "said_by": {
            "records": 7,
            "resolved": 1,
            "unknown": 2,
            "unresolved": 1,
            "ambiguous": 2,
            "shared": 1,
        }
    }
    # Records through roles are not name mentions: that line stays --person's.
    assert "name mentions resolved" not in printed


def test_each_role_is_counted_over_what_the_other_filters_select(tmp_path):
    """id: ADR-0008"""
    index = Index(tmp_path)
    anna = index.person("Anna Beispiel", address="anna@example.test")
    bob = index.person("Bob Muster", address="bob@example.test")
    unit = index.unit("2024-03-01_0900_d_1003")
    to_bob = index.event(unit, description="anna to bob")
    index.role(to_bob, "speaker", name="Anna Beispiel", person=anna)
    index.role(to_bob, "addressee", name="Bob Muster", person=bob)
    to_nobody = index.event(unit, description="anna to nobody named")
    index.role(to_nobody, "speaker", name="Anna Beispiel", person=anna)
    from_nobody = index.event(unit, description="nobody named to bob")
    index.role(from_nobody, "addressee", name="Bob Muster", person=bob)
    index.done()

    result = ask(tmp_path, said_by=("Anna Beispiel",), said_to=("Bob Muster",))
    said_by, said_to = result.role_coverage["said_by"], result.role_coverage["said_to"]

    assert [d for _, d in records(result)] == ["anna to bob"]
    # The speaker is judged over what was said to Bob, the addressee over what
    # Anna said: each is the set the other role's answer could be hiding in.
    assert (said_by.records, said_by.resolved, said_by.unknown) == (2, 1, 1)
    assert (said_to.records, said_to.resolved, said_to.unknown) == (2, 1, 1)
    assert list(result.role_coverage) == ["said_by", "said_to"]


def test_unit_filters_bound_every_count_in_scope(tmp_path):
    """id: ADR-0008"""
    index = Index(tmp_path)
    anna = index.person("Anna Beispiel", address="anna@example.test")
    said: dict[str, int] = {}
    for kind, path in (
        ("mail", "2024-03-01_0900_d_1003"),
        ("chat", "2024-03-02_0900_e_1004"),
    ):
        unit = index.unit(path, source_kind=kind)
        said[kind] = index.event(unit, description=f"said in {kind}")
        index.statement(said[kind], said_at="2024-03-01T09:00:00", precision="minute")
        index.role(said[kind], "speaker", name="Anna Beispiel", person=anna)
        index.event(unit, description=f"nobody, in {kind}")
    copy = index.event(index.unit_of(said["mail"]), description="a copy, in mail")
    index.statement(copy, span_kind="quoted", duplicate_of=said["chat"])
    index.done()

    roles = ask(tmp_path, said_by=("Anna Beispiel",), source_kinds=("chat",))
    dated = ask(tmp_path, said_since="2024", source_kinds=("chat",))

    said_by = roles.role_coverage["said_by"]
    assert (said_by.records, said_by.unknown) == (2, 1)
    assert dated.said_at_unknown == 1
    assert ask(tmp_path, source_kinds=("chat",)).quoted_copies_hidden == 0
    assert ask(tmp_path, source_kinds=("mail",)).quoted_copies_hidden == 1


def test_a_role_query_that_matched_nothing_still_says_what_it_could_not_see(tmp_path):
    """id: ADR-0008"""
    index = Index(tmp_path)
    unit = index.unit("2024-03-01_0900_d_1003")
    record = index.event(unit)
    index.statement(record, location="ambiguous")
    index.done()

    printed = run(tmp_path, said_by=("Anna Beispiel",))[1]

    assert printed.startswith("Nothing matched.")
    assert "--said-by: 0 of 1 record(s) in scope" in printed
    assert "1 unknown (nothing states one)" in printed


def test_person_keeps_its_mention_coverage_line(tmp_path):
    """id: ADR-0008"""
    letters(tmp_path)

    printed = run(tmp_path, person=("Anna Beispiel",))[1]

    assert "People: 2 of 2 name mentions resolved" in printed
    assert "--said-by:" not in printed


# ---------------------------------------------------------------------------
# What a hit carries
# ---------------------------------------------------------------------------


def test_a_text_hit_says_who_to_whom_when_and_how_each_was_known(tmp_path):
    """id: ADR-0008"""
    letters(tmp_path)

    printed = run(tmp_path, said_by=("Anna Beispiel",))[1]
    lines = printed.splitlines()

    first = lines.index(f"{FIRST[:10]}   mail      {FIRST}")
    assert lines[first + 2].startswith(
        "    ?          request     Bitte um den Vertrag"
    )
    assert lines[first + 3] == (
        "             by Anna Beispiel [headers] · to Ralf Owner [headers] "
        "· 2024-01-10 08:00:00 [headers]"
    )
    assert lines[first + 4] == '             "Bitte schicken Sie mir den Vertrag"'
    assert (
        "             by Anna Beispiel [quoted-header] · to unknown "
        "· 2023-12-20 10:00 [quoted-header] · from quoted history"
    ) in lines


def test_the_quote_is_shown_only_when_a_role_filter_asked(tmp_path):
    """id: ADR-0008"""
    letters(tmp_path)

    printed = run(tmp_path, kinds=("commitment",))[1]

    assert "by Ralf Owner [headers] · to Anna Beispiel [headers]" in printed
    assert "Ich schicke Ihnen den Vertrag" not in printed


def test_unknown_is_printed_as_unknown_with_the_reason_the_location_gives(tmp_path):
    """id: ADR-0008"""
    index = Index(tmp_path)
    unit = index.unit("2024-03-01_0900_d_1003")
    ambiguous = index.event(unit, description="in two people's text")
    index.statement(ambiguous, location="ambiguous")
    undated = index.event(unit, description="a date line that did not parse")
    index.statement(
        undated, location="quote", span_kind="document", original="im Juni 2018"
    )
    index.role(undated, "about", name="Frau A.", evidence="quote")
    index.role(
        undated, "about", name="Bob", resolution="ambiguous", evidence="named-in-text"
    )
    index.done()

    printed = run(tmp_path)[1]

    assert "             by unknown (ambiguous) · to unknown · when unknown" in printed
    assert (
        '             by unknown · to unknown · when unknown ("im Juni 2018")'
        in printed
    )
    assert (
        "             about Frau A. [quote, unresolved], Bob [named-in-text, ambiguous]"
    ) in printed


def test_a_long_list_of_parties_stays_one_line(tmp_path):
    """id: ADR-0008"""
    index = Index(tmp_path)
    unit = index.unit("2024-03-01_0900_d_1003", source_kind="chat")
    line = index.event(unit, description="to the group")
    index.role(
        line,
        "speaker",
        name="Anna",
        resolution="conversation",
        person=index.person("Anna"),
    )
    for member in ("Bob", "Carol", "Dan", "Eve", "Frank", "Grace"):
        index.role(
            line,
            "addressee",
            name=member,
            person=index.person(member),
            resolution="conversation",
            evidence="conversation",
        )
    index.done()

    printed = run(tmp_path)[1]

    assert "to Bob, Carol, Dan, Eve [conversation] and 2 more" in printed


def test_a_json_hit_carries_roles_evidence_statement_quote_and_ordinal(tmp_path):
    """id: ADR-0008"""
    letters(tmp_path)

    payload = run(tmp_path, said_by=("Anna Beispiel",))[2]
    hit = next(
        record
        for unit in payload["units"]
        if unit["path"] == REPLY
        for record in unit["records"]
    )

    assert hit["ordinal"] == 2
    assert hit["quote"] == "Die Frist endet am 31. Januar"
    assert hit["roles"]["speaker"] == [
        {
            "value": "Anna Beispiel",
            "person": "Anna Beispiel",
            "resolved": True,
            "evidence": "quoted-header",
            "resolution": "name",
            "disputed": False,
            "cue": "",
        }
    ]
    assert {
        role: parties for role, parties in hit["roles"].items() if role != "speaker"
    } == {
        "signer": [],
        "addressee": [],
        "passed_on_by": [],
        "about": [],
    }
    assert hit["said_at"] == "2023-12-20T10:00:00"
    assert hit["said_at_shown"] == "2023-12-20 10:00"
    assert hit["said_at_precision"] == "minute"
    assert hit["said_at_evidence"] == "quoted-header"
    assert (hit["location"], hit["span_kind"]) == ("quote", "quoted")
    assert (hit["quoted_from"], hit["quoted_copy"], hit["copy_of"]) == ("", False, "")
    assert payload["with_quoted_copies"] is False
    # Her request quoted back in the reply: hers, and listed where she said it.
    assert payload["quoted_copies_hidden"] == 1


def test_undated_records_sort_by_when_they_were_said(tmp_path):
    """id: ADR-0008"""
    index = Index(tmp_path)
    unit = index.unit("2024-03-10_0900_f_1005", date="2024-03-10T09:00:00+01:00")
    index.event(unit, date="2024-03-05", description="dated the fifth")
    said_first = index.event(unit, date=None, description="said on the first")
    index.statement(said_first, said_at="2024-03-01T10:00:00", precision="minute")
    index.event(unit, date=None, description="nothing to sort by")
    index.event(unit, date="2024-02-01", description="dated in february")
    said_feb = index.event(unit, date=None, description="said in february")
    index.statement(said_feb, said_at="2024-02-01T08:00:00", precision="minute")
    index.done()

    result = ask(tmp_path)

    assert [hit.description for hit in result.units[0].events] == [
        "nothing to sort by",
        "dated in february",
        "said in february",
        "said on the first",
        "dated the fifth",
    ]


# ---------------------------------------------------------------------------
# The question, saved and sent
# ---------------------------------------------------------------------------


def test_the_new_filters_survive_a_payload_round_trip():
    """id: ADR-0008"""
    spec = QuerySpec(
        said_by=("Anna", "anna@example.test"),
        said_to=("Bob",),
        about=("Frau A.",),
        said_since="2024-01",
        said_until="2024-12",
        with_quoted_copies=True,
    )

    payload = spec_to_payload(spec)
    again = spec_from_payload(payload, near_miss_threshold=0.8, limit=25)

    assert payload == {
        "said_by": ["Anna", "anna@example.test"],
        "said_to": ["Bob"],
        "about": ["Frau A."],
        "said_since": "2024-01",
        "said_until": "2024-12",
        "with_quoted_copies": True,
    }
    assert again == spec
    # The workshop posts one string where the CLI repeats a flag.
    posted = spec_from_payload(
        {"said_by": "Anna", "about": ""}, near_miss_threshold=0.8, limit=25
    )
    assert (posted.said_by, posted.about) == (("Anna",), ())
    assert (
        not spec.is_empty
        and spec.uses_people
        and spec.uses_roles
        and not spec.uses_mentions
    )
    assert QuerySpec(with_quoted_copies=True).is_empty
    assert not QuerySpec(said_until="2024").is_empty


def args(**kwargs):
    """What argparse hands ``run_query``; a flag left out reads as not given."""
    values = {
        "limit": 25,
        "offset": 0,
        "json": False,
        "save_as": None,
        "load_name": None,
        "list_saved": False,
    }
    values.update(kwargs)
    return SimpleNamespace(**values)


def test_save_then_load_asks_the_same_record_question(tmp_path, settings_for, capsys):
    """id: ADR-0008"""
    letters(tmp_path)
    settings = settings_for(tmp_path)

    run_query(
        settings,
        args(said_by=["Anna Beispiel"], said_until="2023", save_as="anna-early"),
    )
    capsys.readouterr()
    stored = json.loads((tmp_path / SAVED_QUERIES_FILENAME).read_text(encoding="utf-8"))
    run_query(settings, args(load_name="anna-early", json=True))
    payload = json.loads(capsys.readouterr().out)

    assert stored["queries"]["anna-early"] == {
        "said_by": ["Anna Beispiel"],
        "said_until": "2023",
    }
    assert payload["matched_records"] == 1
    assert payload["units"][0]["records"][0]["description"] == "Frist Ende Januar"
    assert payload["role_coverage"]["said_by"]["records"] == 1
    assert payload["said_at_unknown"] == 0


def test_a_loaded_question_refuses_quoted_copies_on_top(tmp_path, settings_for, capsys):
    """id: ADR-0008"""
    (tmp_path / SAVED_QUERIES_FILENAME).write_text(
        json.dumps({"queries": {"anna": {"said_by": ["Anna"]}}}), encoding="utf-8"
    )

    run_query(settings_for(tmp_path), args(load_name="anna", with_quoted_copies=True))

    assert "already is the question" in capsys.readouterr().out


def test_the_flags_are_wired_to_query():
    """id: ADR-0008"""
    from email_to_disk.cli import build_parser

    parsed = build_parser().parse_args(
        [
            "query",
            "--said-by",
            "Anna",
            "--said-by",
            "anna@example.test",
            "--said-to",
            "Bob",
            "--about",
            "Frau A.",
            "--said-since",
            "2024-01",
            "--said-until",
            "2024-12",
            "--with-quoted-copies",
        ]
    )
    spec = spec_from_args(parsed)

    assert spec.said_by == ("Anna", "anna@example.test")
    assert (spec.said_to, spec.about) == (("Bob",), ("Frau A.",))
    assert (spec.said_since, spec.said_until) == ("2024-01", "2024-12")
    assert spec.with_quoted_copies
    assert spec_from_args(build_parser().parse_args(["query"])) == QuerySpec()


# ---------------------------------------------------------------------------
# An index built before records had roles
# ---------------------------------------------------------------------------


def unattributed(root: Path) -> None:
    index = Index(root)
    unit = index.unit(
        "2024-03-10_0900_f_1005", date="2024-03-10T09:00:00+01:00", subject="Termin"
    )
    index.event(
        unit, date="2024-03-05", kind="appointment", description="Termin am Dienstag"
    )
    index.event(unit, date=None, description="undated")
    index.done()


def test_an_index_without_statement_rows_prints_what_it_always_printed(tmp_path):
    """id: ADR-0008"""
    unattributed(tmp_path)

    result, printed, payload = run(tmp_path)

    assert printed == "\n".join(
        [
            "2024-03-10   mail      2024-03-10_0900_f_1005",
            "             Termin",
            "    ?          statement   undated",
            "    2024-03-05 appointment Termin am Dienstag",
            "",
            "1 unit(s) matched · 2 record(s)",
        ]
    )
    assert result.notes == []
    record = payload["units"][0]["records"][0]
    assert record["roles"] == {
        role: [] for role in ("speaker", "signer", "addressee", "passed_on_by", "about")
    }
    assert (record["said_at"], record["location"], record["ordinal"]) == ("", "", 1)


def test_a_record_question_on_such_an_index_says_to_rebuild(tmp_path):
    """id: ADR-0008"""
    unattributed(tmp_path)

    result, printed, _ = run(tmp_path, said_by=("Anna",))
    dated = ask(tmp_path, said_since="2024")

    rebuild = (
        "No record in this index says who said it, to whom or when: it was built before "
        "records had roles. Rebuild it with `corpus index`."
    )
    assert result.matched_units == 0
    assert rebuild in result.notes
    assert "--said-by: 0 of 2 record(s) in scope" in printed
    assert dated.matched_units == 0
    assert rebuild in dated.notes and dated.said_at_unknown == 2


def test_an_index_without_the_tables_at_all_still_answers(tmp_path):
    """id: ADR-0008"""
    unattributed(tmp_path)
    conn = sqlite3.connect(index_path(tmp_path))
    conn.execute("DROP TABLE statements")
    conn.execute("DROP TABLE record_roles")
    conn.commit()
    conn.close()

    shelf = ask(tmp_path)
    by_anna = ask(tmp_path, said_by=("Anna",), with_quoted_copies=True)

    assert [hit.description for hit in shelf.units[0].events] == [
        "undated",
        "Termin am Dienstag",
    ]
    assert by_anna.matched_units == 0
    assert any("Rebuild it with `corpus index`" in note for note in by_anna.notes)


# ---------------------------------------------------------------------------
# End to end: the files on disk, `index`, then `query`
# ---------------------------------------------------------------------------

ANNA_HEADER = "Anna Beispiel <anna@example.test>"
RALF_HEADER = "Ralf Owner <ralf@example.test>"
REQUEST = "bitte schicken Sie mir den Vertrag bis Ende Januar"
PROMISE = "ich schicke Ihnen den Vertrag bis Freitag"


def mail(
    root: Path,
    name: str,
    *,
    sender: str,
    to: str,
    date: str,
    iso: str,
    message_id: str,
    body: str,
    records: list[tuple[EventKind, str, str | None]],
    in_reply_to: str = "",
    attachment: tuple[str, bytes, str] | None = None,
) -> None:
    """One analysed mail unit: its stored message, body, metadata and records.

    ``attachment`` is ``(name, bytes, converted text)``: the file and its
    sidecar ``<name>.md``. When it is given, every record cites the sidecar.
    """
    unit = root / name
    unit.mkdir(parents=True)
    message = EmailMessage()
    message["From"], message["To"], message["Date"] = sender, to, date
    message["Message-ID"], message["Subject"] = message_id, "Vertrag"
    if in_reply_to:
        message["In-Reply-To"] = in_reply_to
    message.set_content(body)
    (unit / "email.eml").write_bytes(bytes(message))
    (unit / "message_body.txt").write_text(body, encoding="utf-8")
    metadata = {
        "kind": "mail",
        "subject": "Vertrag",
        "date": iso,
        "message_id": message_id,
    }
    if in_reply_to:
        metadata["in_reply_to"] = [in_reply_to]
    cited = "message_body.txt"
    if attachment is not None:
        filename, content, text = attachment
        (unit / filename).write_bytes(content)
        cited = f"{filename}.md"
        (unit / cited).write_text(text, encoding="utf-8")
        metadata["attachments"] = [filename]
    (unit / "unit_metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
    store.save(
        unit,
        EmailAnalysis(
            schema_version=SCHEMA_VERSION,
            message_uid=name[-4:],
            sent_at=iso,
            subject="Vertrag",
            language="German",
            participants=tuple(
                Participant(
                    name_, address, "sender" if header == sender else "recipient"
                )
                for name_, address, header in (
                    ("Anna Beispiel", "anna@example.test", ANNA_HEADER),
                    ("Ralf Owner", "ralf@example.test", RALF_HEADER),
                )
            ),
            gist="a gist",
            events=tuple(
                Event(
                    date=date_about,
                    precision="day",
                    kind=kind,
                    subtype="",
                    description=quote[:24],
                    actors=(),
                    source=SourceRef(file=cited, quote=quote),
                    confidence=0.9,
                    amount=None,
                    currency="",
                    verified=True,
                    verification_reason="",
                    overlap=1.0,
                )
                for kind, quote, date_about in records
            ),
            action_items=(),
            model="gemma4:12b",
            generated_at="2024-02-01T00:00:00+00:00",
        ),
    )


def test_index_then_query_lists_what_anna_said_and_hides_its_quoted_copy(tmp_path):
    """RQ1 and decision 2 through the real build: a reply quoting Anna is not Anna's reply.

    id: ADR-0008
    """
    mail(
        tmp_path,
        FIRST,
        sender=ANNA_HEADER,
        to=RALF_HEADER,
        date="Wed, 10 Jan 2024 08:00:00 +0100",
        iso="2024-01-10T08:00:00+01:00",
        message_id="<a@example.test>",
        body=f"Hallo Ralf,\n\n{REQUEST}.\n\nAnna\n",
        records=[(EventKind.REQUEST, REQUEST, None)],
    )
    mail(
        tmp_path,
        REPLY,
        sender=RALF_HEADER,
        to=ANNA_HEADER,
        date="Mon, 15 Jan 2024 09:30:00 +0100",
        iso="2024-01-15T09:30:00+01:00",
        message_id="<b@example.test>",
        in_reply_to="<a@example.test>",
        body=(
            f"Hallo Anna,\n\n{PROMISE}.\n\nRalf\n\n"
            "Am 10.01.2024 um 08:00 schrieb Anna Beispiel <anna@example.test>:\n"
            f"> Hallo Ralf,\n>\n> {REQUEST}.\n>\n> Anna\n"
        ),
        records=[
            (EventKind.COMMITMENT, PROMISE, "2024-01-19"),
            (EventKind.REQUEST, REQUEST, None),
        ],
    )
    build_index(ArchiveStorage(tmp_path))

    by_anna = ask(tmp_path, said_by=("Anna Beispiel",))
    with_copies = ask(tmp_path, said_by=("anna@example.test",), with_quoted_copies=True)
    to_anna = ask(tmp_path, said_to=("Anna Beispiel",))

    assert [
        (unit.path, hit.quote) for unit in by_anna.units for hit in unit.events
    ] == [(FIRST, REQUEST)]
    assert by_anna.quoted_copies_hidden == 1
    said = by_anna.units[0].events[0]
    assert [(p.person, p.evidence) for p in said.party("speaker")] == [
        ("Anna Beispiel", "headers")
    ]
    assert said.said_at == "2024-01-10T08:00:00"
    copy = next(
        hit for unit in with_copies.units if unit.path == REPLY for hit in unit.events
    )
    assert (copy.quote, copy.quoted_copy, copy.copy_of) == (REQUEST, True, f"{FIRST}#0")
    assert [
        (unit.path, hit.quote) for unit in to_anna.units for hit in unit.events
    ] == [(REPLY, PROMISE)]


INVOICE_LINE = "Bitte überweisen Sie den Betrag bis zum 31.01.2024"


def invoice(number: str) -> tuple[str, bytes, str]:
    """An invoice PDF and its converted text; the number makes the bytes differ."""
    text = f"Rechnung {number}\n\n{INVOICE_LINE}.\n"
    return "Rechnung.pdf", f"%PDF-1.4 Rechnung {number}".encode(), text


def invoice_mail(root: Path, name: str, number: str, *, date: str, iso: str) -> None:
    """A mail from Anna that carries one invoice and its payment record."""
    mail(
        root,
        name,
        sender=ANNA_HEADER,
        to=RALF_HEADER,
        date=date,
        iso=iso,
        message_id=f"<{name}@example.test>",
        body="Hallo Ralf,\n\nanbei die Rechnung.\n\nAnna\n",
        records=[(EventKind.PAYMENT, INVOICE_LINE, None)],
        attachment=invoice(number),
    )


def unanswered_payments(root: Path) -> list[str]:
    """The unit of each payment ``query --unanswered`` lists."""
    found = ask(root, unanswered=True, kinds=("payment",))
    return [unit.path for unit in found.units for _ in unit.events]


def test_a_payment_in_the_same_attachment_is_listed_once(tmp_path):
    """One invoice sent in two mails is one obligation; two invoices that share a sentence are two.

    id: ADR-0008
    """
    same = tmp_path / "same"
    invoice_mail(
        same,
        FIRST,
        "R-1",
        date="Wed, 10 Jan 2024 08:00:00 +0100",
        iso="2024-01-10T08:00:00+01:00",
    )
    invoice_mail(
        same,
        REPLY,
        "R-1",
        date="Mon, 15 Jan 2024 09:30:00 +0100",
        iso="2024-01-15T09:30:00+01:00",
    )
    different = tmp_path / "different"
    invoice_mail(
        different,
        FIRST,
        "R-1",
        date="Wed, 10 Jan 2024 08:00:00 +0100",
        iso="2024-01-10T08:00:00+01:00",
    )
    invoice_mail(
        different,
        REPLY,
        "R-2",
        date="Mon, 15 Jan 2024 09:30:00 +0100",
        iso="2024-01-15T09:30:00+01:00",
    )
    stats = build_index(ArchiveStorage(same))
    build_index(ArchiveStorage(different))

    assert stats.attribution.attachment_copies == 1
    assert any(
        line.strip().startswith("attachment   1 hidden as copies")
        for line in format_attribution(stats.attribution)
    )
    assert unanswered_payments(same) == [FIRST]
    assert sorted(unanswered_payments(different)) == [FIRST, REPLY]
    with_copies = ask(same, kinds=("payment",), with_quoted_copies=True)
    copy = next(
        hit for unit in with_copies.units if unit.path == REPLY for hit in unit.events
    )
    assert (copy.quoted_copy, copy.copy_of, copy.quoted_from) == (
        True,
        f"{FIRST}#0",
        "",
    )
    _, text, _ = run(same, kinds=("payment",), with_quoted_copies=True)
    assert f"copy of {FIRST}#0, read from the same attachment" in text


def test_without_the_attachment_on_disk_no_reading_is_a_copy(tmp_path):
    """The digest is of the attachment's bytes: a sidecar whose file is gone matches nothing.

    id: ADR-0008
    """
    invoice_mail(
        tmp_path,
        FIRST,
        "R-1",
        date="Wed, 10 Jan 2024 08:00:00 +0100",
        iso="2024-01-10T08:00:00+01:00",
    )
    invoice_mail(
        tmp_path,
        REPLY,
        "R-1",
        date="Mon, 15 Jan 2024 09:30:00 +0100",
        iso="2024-01-15T09:30:00+01:00",
    )
    for unit in (FIRST, REPLY):
        (tmp_path / unit / "Rechnung.pdf").unlink()
        (tmp_path / unit / SIDECAR_MANIFEST_NAME).write_text(
            render_manifest(
                {
                    "Rechnung.pdf.md": SidecarRecord(
                        source_file="Rechnung.pdf", extractor="pdf"
                    )
                }
            ),
            encoding="utf-8",
        )

    stats = build_index(ArchiveStorage(tmp_path))

    assert stats.attribution.attachment_copies == 0
    assert sorted(unanswered_payments(tmp_path)) == [FIRST, REPLY]


def test_a_web_page_is_said_to_the_public_not_to_nobody_known(tmp_path):
    """A page states no addressee because it addresses everyone; render and the workshop say so too.

    id: ADR-0008
    """
    index = Index(tmp_path)
    page = index.unit("2024-01-15_0930_page", source_kind="document")
    event = index.event(page, quote="Die Gebühren steigen")
    index.statement(event, span_kind="page")
    index.role(event, "speaker", name="Beispiel Zeitung", evidence="page")
    mail = index.unit("2024-01-16_0930_mail")
    other = index.event(mail, quote="Hallo")
    index.statement(other)
    index.role(other, "speaker", name="Anna Beispiel")
    index.done()

    _, text, _ = run(tmp_path, said_by=("Beispiel Zeitung",))
    assert "by Beispiel Zeitung [page, unresolved] · to the public" in text

    _, text, _ = run(tmp_path, said_by=("Anna Beispiel",))
    assert "to unknown" in text
