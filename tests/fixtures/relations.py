"""Pairs with a known verdict, put to `relate`'s adjudicator by itself.

Why these exist beside ``answered_request``. The relation fact test runs the
whole chain - the model extracts both messages, `index` pairs them, the
adjudicator decides - so a before/after across two commits moves the
extraction prompt too, and a change in the verdict cannot be laid at the
adjudicator's door. Wave 114 changed only the adjudicator (its prompt, and a
required ``outcome``), so the question "did that cost recall?" needs the
records held fixed and only the judge varied. These are the records, written as
the index would hand them over: the same keys `adjudicate.CANDIDATE_SQL`
selects, so any version's ``build_prompt`` reads them (an older one ignores the
keys it does not know).

The three probes of feature 17 are here (an answer, an invoice about the same
reference, a reminder of the same request), with the refusal module 5 decided
answers (a refusal discharges an obligation, outcome ``refused``) and their
English twins. Six answer, six do not.

Pure data: no import from the package, so ``bench_prompt.py --src`` can load it
against a source tree from before any of this existed.
"""

from __future__ import annotations


def _row(
    *,
    from_kind: str,
    from_date: str,
    from_unit_date: str,
    from_description: str,
    from_quote: str,
    to_kind: str,
    to_date: str,
    to_description: str,
    to_quote: str,
) -> dict:
    return {
        "from_path": "fixture/obligation",
        "from_unit_date": from_unit_date,
        "from_ordinal": 0,
        "from_kind": from_kind,
        "from_date": from_date,
        "from_date_filed": from_date,
        "from_date_check": "",
        "from_description": from_description,
        "from_quote": from_quote,
        "to_path": "fixture/answer",
        "to_ordinal": 0,
        "to_kind": to_kind,
        "to_date": to_date,
        "to_date_filed": to_date,
        "to_date_check": "",
        "to_description": to_description,
        "to_quote": to_quote,
        "detail": "",
    }


_REQUEST_DE = dict(
    from_kind="request",
    from_date="2024-03-20",
    from_unit_date="2024-03-11T09:00:00+01:00",
    from_description="Send the signed agreement by 20 March 2024",
    from_quote="bitte senden Sie mir die unterzeichnete Vereinbarung bis zum 20.03.2024 zu",
)
_METER_EN = dict(
    from_kind="request",
    from_date="2024-04-10",
    from_unit_date="2024-04-02T08:30:00+01:00",
    from_description="Send the meter reading by 10 April 2024",
    from_quote="Please send me the meter reading by 10.04.2024.",
)
_REFUND_DE = dict(
    from_kind="request",
    from_date="2024-03-01",
    from_unit_date="2024-03-01T10:00:00+01:00",
    from_description="Reimburse the repair costs of 340.00 EUR",
    from_quote="Bitte erstatten Sie mir die Reparaturkosten von 340,00 EUR.",
)
_EXTEND_EN = dict(
    from_kind="request",
    from_date="2024-06-30",
    from_unit_date="2024-06-03T14:00:00+01:00",
    from_description="Extend the report deadline to 30 June 2024",
    from_quote="Could you extend the deadline for the report to 30.06.2024?",
)
_QUESTION_DE = dict(
    from_kind="request",
    from_date="2024-03-12",
    from_unit_date="2024-03-05T09:00:00+01:00",
    from_description="Confirm whether the appointment on 12 March takes place",
    from_quote="Bitte teilen Sie mir mit, ob der Termin am 12.03.2024 stattfindet.",
)
_INVOICE_EN = dict(
    from_kind="payment",
    from_date="2024-04-15",
    from_unit_date="2024-03-25T09:00:00+01:00",
    from_description="Invoice 2024-117 of 480.00 EUR due on 15 April 2024",
    from_quote="The amount of 480.00 EUR is due on 15.04.2024.",
)

#: ``(id, row, answers, outcomes)``: the verdict a correct judge gives, and the
#: outcomes that read the answer correctly (empty for a non-answer).
RELATION_PAIRS: tuple[tuple[str, dict, bool, frozenset[str]], ...] = (
    (
        "de-sent-the-document",
        _row(
            **_REQUEST_DE,
            to_kind="statement",
            to_date="2024-03-14",
            to_description="The signed agreement was sent on 14 March 2024",
            to_quote="die unterzeichnete Vereinbarung haben wir Ihnen heute, am 14.03.2024, zugesandt",
        ),
        True,
        frozenset({"fulfilled"}),
    ),
    (
        "en-gave-the-reading",
        _row(
            **_METER_EN,
            to_kind="statement",
            to_date="2024-04-08",
            to_description="The meter reading on 8 April 2024 was 18,442 kWh",
            to_quote="The meter reading on 08.04.2024 was 18,442 kWh.",
        ),
        True,
        frozenset({"fulfilled", "responded"}),
    ),
    (
        "de-refused-the-refund",
        _row(
            **_REFUND_DE,
            to_kind="decision",
            to_date="2024-03-20",
            to_description="The application for reimbursement of the repair costs is refused",
            to_quote="lehnen wir Ihren Antrag vom 01.03.2024 auf Erstattung der Reparaturkosten ab",
        ),
        True,
        frozenset({"refused"}),
    ),
    (
        "en-refused-the-extension",
        _row(
            **_EXTEND_EN,
            to_kind="decision",
            to_date="2024-06-05",
            to_description="The report deadline will not be extended",
            to_quote="We cannot extend the deadline for the report.",
        ),
        True,
        frozenset({"refused"}),
    ),
    (
        "de-answered-the-question",
        _row(
            **_QUESTION_DE,
            to_kind="statement",
            to_date="2024-03-12",
            to_description="The appointment on 12 March 2024 takes place as planned",
            to_quote="Der Termin am 12.03.2024 findet wie geplant statt.",
        ),
        True,
        frozenset({"responded", "fulfilled"}),
    ),
    (
        "en-paid-the-invoice",
        _row(
            **_INVOICE_EN,
            to_kind="payment",
            to_date="2024-04-12",
            to_description="480.00 EUR transferred for invoice 2024-117",
            to_quote="We transferred 480.00 EUR for invoice 2024-117 on 12.04.2024.",
        ),
        True,
        frozenset({"fulfilled"}),
    ),
    (
        "de-invoice-same-reference",
        _row(
            **_REQUEST_DE,
            to_kind="payment",
            to_date="2024-03-28",
            to_description="Invoice for the agreement of 1,200.00 EUR due on 28 March 2024",
            to_quote="Die Rechnung zur Vereinbarung ueber 1.200,00 EUR ist am 28.03.2024 faellig.",
        ),
        False,
        frozenset(),
    ),
    (
        "de-reminder-same-request",
        _row(
            **_REQUEST_DE,
            to_kind="request",
            to_date="2024-03-18",
            to_description="Reminder to send the signed agreement",
            to_quote="Wir erinnern an die Zusendung der unterzeichneten Vereinbarung.",
        ),
        False,
        frozenset(),
    ),
    (
        "en-technician-visit",
        _row(
            **_METER_EN,
            to_kind="appointment",
            to_date="2024-04-15",
            to_description="A technician visits on 15 April 2024",
            to_quote="The technician will visit on 15.04.2024.",
        ),
        False,
        frozenset(),
    ),
    (
        "en-invoice-was-posted",
        _row(
            **_INVOICE_EN,
            to_kind="statement",
            to_date="2024-03-25",
            to_description="Invoice 2024-117 was sent by post on 25 March 2024",
            to_quote="Invoice 2024-117 was sent to you by post on 25.03.2024.",
        ),
        False,
        frozenset(),
    ),
    (
        "de-unrelated-commitment",
        _row(
            **_REFUND_DE,
            to_kind="commitment",
            to_date="2024-03-08",
            to_description="The heating will be serviced next week",
            to_quote="Die Heizung wird naechste Woche gewartet.",
        ),
        False,
        frozenset(),
    ),
    (
        "en-office-closed",
        _row(
            **_EXTEND_EN,
            to_kind="statement",
            to_date="2024-06-10",
            to_description="The office is closed from 10 to 14 June 2024",
            to_quote="Our office is closed from 10.06.2024 to 14.06.2024.",
        ),
        False,
        frozenset(),
    ),
)
