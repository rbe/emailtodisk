"""What each extraction-fact fixture is supposed to yield.

A fixture with no written-down expectation catches a crash and misses a
regression in *what* was extracted, which is the failure this corpus exists to
notice. Feature 23 argued for asserting facts rather than storing golden
``analysis.json`` files, and the reason is worth repeating here: a golden file
pins the model's wording, so every prompt change rewrites every golden file and
the diff stops being readable. These expectations survive rewording and fail on
a real regression.

Every field is optional, and an expectation states only what the message makes
unambiguous. "At least one payment event" is a claim the text supports; "exactly
three events" is not, and pinning it would make the suite fail on a better
extraction.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace


#: Where a fact fixture comes from. Mail is the original corpus; chat and
#: directory exist so a prompt decision is measured on every source kind, not
#: on the 31% of the archive that is still mail.
MAIL = "mail"
WHATSAPP = "whatsapp"
TELEGRAM = "telegram"
DIRECTORY = "directory"


@dataclass(frozen=True)
class FactExpectation:
    """What a correct extraction of one fixture group must contain."""

    group: str
    why: str
    #: Acquisition that produces this fixture. Default is mail, which is every
    #: group that existed before the chat and directory generators.
    source: str = MAIL
    #: Kinds at least one event must carry.
    kinds: frozenset[str] = field(default_factory=frozenset)
    #: A kind that is as right as the one in ``kinds``. An analysis that has it
    #: and none of ``kinds`` meets the expectation, and then no payment has to
    #: carry ``payment_direction`` and ``payment_state``. "" allows no other kind.
    or_kind: str = ""
    #: Kinds no event may carry.
    forbidden_kinds: frozenset[str] = field(default_factory=frozenset)
    #: Date precisions at least one event must carry.
    precisions: frozenset[str] = field(default_factory=frozenset)
    #: Amounts at least one payment event must carry, after normalisation.
    amounts: frozenset[float] = field(default_factory=frozenset)
    #: Currency codes at least one payment event must carry.
    currencies: frozenset[str] = field(default_factory=frozenset)
    #: Substrings that must appear in some record's cited quote. Use for facts
    #: that are only present in one part of the message.
    quoted: frozenset[str] = field(default_factory=frozenset)
    min_action_items: int = 0
    max_action_items: int | None = None
    #: Substrings no record's cited quote may contain. Review RV4: a fact that
    #: exists only in quoted history whose original is in the archive must not
    #: be extracted from the reply, so its words must not be cited there.
    not_quoted: frozenset[str] = field(default_factory=frozenset)
    #: Amounts no payment event may carry; the RV4 twin of ``not_quoted``.
    forbidden_amounts: frozenset[float] = field(default_factory=frozenset)
    #: The fields module 9 adds. "" asserts nothing. A value asserts that there
    #: is at least one event of the kind the field belongs to and that *every*
    #: such event carries it: each fixture states exactly one payment or one
    #: decision, so "at least one" would pass a model that wrote the same fact
    #: twice with opposite values. See ``problems`` for why an analysis that
    #: has no such field fails rather than skips.
    payment_direction: str = ""
    payment_state: str = ""
    decision_outcome: str = ""
    #: Name fragments some participant with role ``mentioned`` must carry, and
    #: fragments no participant with role ``sender`` may carry (case-folded).
    mentioned: frozenset[str] = field(default_factory=frozenset)
    never_sender: frozenset[str] = field(default_factory=frozenset)


#: Which fixture group produced which message folder, keyed by a distinctive
#: fragment of its subject. The folder name is derived from the subject, so this
#: is the join between an expectation and the thing it is about.
#:
#: One home, because it had three: this file's expectations, the model-backed
#: fact tests, and `scripts/bench_prompt.py` each carried their own copy, and
#: adding a fixture group meant editing four places. The one that was missed
#: failed after six minutes of local inference.
SUBJECT_FOR: dict[str, str] = {
    "explicit_request": "Unterlagen",
    "tempting_other": "Organisatorisches",
    "genuine_other": "Stromausfall",
    "partial_dates": "Zeitplan",
    "named_times": "Termine",
    "answered_request": "Unterzeichnete_Vereinbarung",
    "amounts_and_currencies": "Kostenaufstellung",
    "forwarded_message": "Fwd_Terminbestaetigung",
    "decisions_and_commitments": "Ergebnis",
    "chat_whatsapp_request": "Chat_Unterlagen",
    "chat_telegram_payment": "Chat_Kostenaufstellung",
    "imported_directory_invoice": "Import_Kostenaufstellung",
    # Module 9: payment direction and state, a decision's outcome, quoted
    # history (RV4), and a document's roles. Appended after every older group,
    # so the older fixtures' folders and bytes are unchanged and a record taken
    # before these existed is still comparable on the groups it has.
    "fee_received": "Zahlungseingang_Kursgebuehr",
    "invoice_due": "Invoice_for_April",
    "deposit_refund_promised": "Rueckzahlung_Kaution",
    "refund_sent": "Refund_issued",
    "decision_refused": "Bescheid_Kostenerstattung",
    "decision_accepted": "Handover_postponement",
    "quoted_original_in_archive": "Re_Wasserschaden_Kueche",
    "quoted_original_absent": "Re_Storage_unit_rent",
    "document_mentioned_person": "Import_Mieterwechsel",
    "private_chat": "Chat_Wochenende",
    "unsigned_payment": "Fahrrad",
}

#: Payment and decision fields module 9 adds, and the values each may take.
PAYMENT_DIRECTIONS = frozenset({"sender_receives", "sender_pays", "unstated"})
PAYMENT_STATES = frozenset({"due", "paid", "unstated"})
DECISION_OUTCOMES = frozenset({"accepted", "refused", "unstated"})
PARTICIPANT_ROLES = frozenset({"sender", "recipient", "mentioned"})


EXPECTATIONS: tuple[FactExpectation, ...] = (
    FactExpectation(
        group="explicit_request",
        why=(
            "The prompt says an action item needs an explicit command. One is "
            "present ('bitte senden Sie mir'), and a deadline that is not one "
            "sits beside it - so this fails if the boundary moves either way."
        ),
        kinds=frozenset({"request", "deadline"}),
        min_action_items=1,
        max_action_items=2,
    ),
    FactExpectation(
        group="tempting_other",
        why=(
            "Bug 39's mechanism. Four meetings named things the vocabulary does "
            "not use - Jour fixe, Hospitation, Betriebsausflug, "
            "Abstimmungsgespraech. Each is an appointment, and reaching for "
            "'other' to attach a label is exactly the failure being measured."
        ),
        kinds=frozenset({"appointment"}),
        forbidden_kinds=frozenset({"other"}),
    ),
    FactExpectation(
        group="genuine_other",
        why=(
            "The counterweight. A power cut fits none of the listed kinds, so a "
            "prompt tightened until 'other' is never chosen has gone too far - "
            "this is what stops the previous expectation being satisfied by "
            "simply banning the escape hatch."
        ),
        kinds=frozenset({"other"}),
    ),
    FactExpectation(
        group="partial_dates",
        why=(
            "precision_for() exists so date='2024-07' with precision='day' is "
            "caught, and reverify repairs it. No fixture produced a partial "
            "date, so that repair was unit-tested and never integration-tested."
        ),
        precisions=frozenset({"month", "year", "day"}),
    ),
    FactExpectation(
        group="named_times",
        why=(
            "Feature 30 added `minute` precision, and a precision no fixture "
            "produces is a precision no local test can see - the gap feature 23 "
            "exists to close. Both directions matter: a time the text states "
            "must be kept, and a day stated without one must not acquire 00:00."
        ),
        precisions=frozenset({"minute", "day"}),
        kinds=frozenset({"appointment"}),
    ),
    FactExpectation(
        group="answered_request",
        why=(
            "The corpus had no pair standing in an answer relation, which is "
            "why tier 3's behaviour could not be judged: it confirmed none of "
            "260 real candidates and there was no case with a known correct "
            "verdict to compare against. The request is explicit and the reply "
            "discharges it in one sentence."
        ),
        # Deliberately no `kinds`: "bitte senden Sie ... bis zum 20.03." is
        # honestly both a request and a deadline, and this fixture is about the
        # *relation*, not about which of the two the vocabulary should prefer.
        # Pinning a kind here would make it fail for a reason it is not testing.
        min_action_items=1,
    ),
    FactExpectation(
        group="amounts_and_currencies",
        why=(
            "'1.250,00 EUR is amount 1250.00' is a normalisation the prompt "
            "states and nothing checked end to end. The unpriced item is here "
            "so 'never estimate one' is tested too."
        ),
        kinds=frozenset({"payment"}),
        amounts=frozenset({12480.75, 950.00}),
        currencies=frozenset({"EUR", "CHF"}),
    ),
    FactExpectation(
        group="forwarded_message",
        why=(
            "The outer body states no date and no amount. Both facts exist only "
            "inside the message/rfc822 part, so a regression that drops the "
            "forwarded body fails on the facts rather than on a byte count."
        ),
        kinds=frozenset({"appointment", "payment"}),
        amounts=frozenset({1840.00}),
        quoted=frozenset({"11.03.2024"}),
    ),
    FactExpectation(
        group="decisions_and_commitments",
        why=(
            "A refusal is a decision, an undertaking is a commitment, and a "
            "correction is a statement. All three occurred before only as a "
            "by-product of messages written to test encodings - which is how "
            "request and other reached zero without anyone noticing."
        ),
        kinds=frozenset({"decision", "commitment", "statement"}),
    ),
    FactExpectation(
        group="chat_whatsapp_request",
        source=WHATSAPP,
        why=(
            "Every measured prompt decision used to be a decision about mail. "
            "This is the same request/deadline pair as explicit_request, in a "
            "WhatsApp export, so a vocabulary fix cannot land on 31% of the "
            "corpus and be called measured."
        ),
        kinds=frozenset({"request", "deadline"}),
        min_action_items=1,
        max_action_items=2,
    ),
    FactExpectation(
        group="chat_telegram_payment",
        source=TELEGRAM,
        why=(
            "Amounts in a Telegram burst. The mail fixture already covers the "
            "decimal-comma rule; this one asks whether the same numbers survive "
            "the chat renderer, which wraps every line in a timestamp and a name."
        ),
        kinds=frozenset({"payment"}),
        amounts=frozenset({12480.75, 950.00}),
        currencies=frozenset({"EUR", "CHF"}),
    ),
    FactExpectation(
        group="imported_directory_invoice",
        source=DIRECTORY,
        why=(
            "A directory import is neither mail nor chat, and until this group "
            "existed bench_prompt never saw one. Same amounts as the mail "
            "invoice, in a file import copies rather than a body it extracts."
        ),
        kinds=frozenset({"payment"}),
        amounts=frozenset({12480.75, 950.00}),
        currencies=frozenset({"EUR", "CHF"}),
    ),
    # --- Module 9 -----------------------------------------------------------
    # Direction is read from the message's sender, as decided on 17 November:
    # "whether the money goes to or from the message's sender". Each fixture
    # holds one payment, so the direction and state are the whole of what it
    # tests, and the four together cover every pairing of the two fields.
    FactExpectation(
        group="fee_received",
        why=(
            "RQ6's case: 'Ihre Zahlung von 120,00 EUR ist eingegangen'. The sender "
            "is the course office that received the money, so it went TO the "
            "sender, and it has already happened, so it is paid - which is what "
            "lets the index close it instead of listing a fee received as unanswered."
        ),
        kinds=frozenset({"payment"}),
        amounts=frozenset({120.00}),
        currencies=frozenset({"EUR"}),
        payment_direction="sender_receives",
        payment_state="paid",
    ),
    FactExpectation(
        group="invoice_due",
        why=(
            "An English invoice from the party that is owed: the reader must pay "
            "the sender, so sender_receives, and the due date has not passed, so due. "
            "The ordinary obligation, as the control for fee_received: same "
            "direction, opposite state."
        ),
        kinds=frozenset({"payment"}),
        amounts=frozenset({480.00}),
        currencies=frozenset({"EUR"}),
        payment_direction="sender_receives",
        payment_state="due",
    ),
    FactExpectation(
        group="deposit_refund_promised",
        why=(
            "The sender undertakes to pay ('ueberweisen wir Ihnen'): the money "
            "goes FROM the sender, and it has not moved yet, so due. This is the "
            "case 'you owe' / 'owed to you' turns on in --unanswered. A promise to "
            "pay is also a commitment, so that kind is as right."
        ),
        kinds=frozenset({"payment"}),
        or_kind="commitment",
        amounts=frozenset({1500.00}),
        currencies=frozenset({"EUR"}),
        payment_direction="sender_pays",
        payment_state="due",
    ),
    FactExpectation(
        group="refund_sent",
        why=(
            "The sender reports having refunded the reader: sender_pays and paid. "
            "The fourth pairing, so a model that learned only 'received means "
            "sender_receives' or only 'paid means received' fails somewhere."
        ),
        kinds=frozenset({"payment"}),
        amounts=frozenset({75.50}),
        currencies=frozenset({"EUR"}),
        payment_direction="sender_pays",
        payment_state="paid",
    ),
    FactExpectation(
        group="decision_refused",
        why=(
            "RQ2's third source of an outcome: a decision that refuses what it "
            "decides on ('lehnen wir ... ab'). Read as refused, a refusal inside a "
            "reply edge is reported as refused without asking relate."
        ),
        kinds=frozenset({"decision"}),
        decision_outcome="refused",
    ),
    FactExpectation(
        group="decision_accepted",
        why=(
            "The counterweight in English: a request approved. Without it a model "
            "that marks every decision refused - the commoner word in a "
            "complaint archive - would pass decision_refused."
        ),
        kinds=frozenset({"decision"}),
        decision_outcome="accepted",
    ),
    FactExpectation(
        group="quoted_original_in_archive",
        why=(
            "RV4, the model's half. The reply quotes a message that is itself in "
            "the corpus, so its quoted history is context, not the replier's text: "
            "the rent the original withholds must not be extracted from the reply. "
            "The reply's own appointment still must be."
        ),
        quoted=frozenset({"18.03.2024"}),
        not_quoted=frozenset({"850,00", "Miete fuer Maerz", "Behebung des Schadens"}),
        forbidden_amounts=frozenset({850.00}),
    ),
    FactExpectation(
        group="quoted_original_absent",
        why=(
            "Feature 40, decision 2: quoted history whose original is NOT in the "
            "archive is the only copy, and stays extractable. The twin of "
            "quoted_original_in_archive, so a change that stops extracting from "
            "every quote fails here."
        ),
        kinds=frozenset({"payment"}),
        amounts=frozenset({95.00}),
        quoted=frozenset({"95.00"}),
    ),
    FactExpectation(
        group="document_mentioned_person",
        source=DIRECTORY,
        why=(
            "The document roles: sender is whom a document is from, mentioned is "
            "whom it is about. The letter is from a property manager and about a "
            "new tenant; filing the tenant as sender writes the wrong author "
            "(feature 40, decision 3)."
        ),
        mentioned=frozenset({"Aydin"}),
        never_sender=frozenset({"Aydin"}),
    ),
    FactExpectation(
        group="private_chat",
        source=WHATSAPP,
        why=(
            "The prompt used to call every message without 'business events' "
            "empty. A promise and a denial between two private persons are a "
            "commitment and a statement like any other."
        ),
        kinds=frozenset({"commitment", "statement"}),
    ),
    FactExpectation(
        group="unsigned_payment",
        why=(
            "The body names nobody, so only the headers say who paid whom. "
            "'1.350 EUR' also has a German thousands point and no decimals: "
            "read as a decimal point it is 1.35."
        ),
        kinds=frozenset({"payment"}),
        amounts=frozenset({1350.00}),
        currencies=frozenset({"EUR"}),
        payment_direction="sender_pays",
        payment_state="paid",
    ),
)

EXPECTATIONS_BY_GROUP = {e.group: e for e in EXPECTATIONS}


# ---------------------------------------------------------------------------
# One rule for "does this extraction meet its expectation", used by the
# model-backed fact tests and by scripts/bench_prompt.py alike. Before this the
# two carried their own copies, and the bench's had silently lacked
# `precisions` (feature 30).
# ---------------------------------------------------------------------------

#: Read off an event that does not have the attribute at all: the analysis was
#: produced by a schema with no such field (main, before module 9).
NOT_IN_SCHEMA = "<not in schema>"


@dataclass(frozen=True)
class Observed:
    """What one analysis produced, reduced to what an expectation can check."""

    kinds: frozenset[str] = frozenset()
    precisions: frozenset[str] = frozenset()
    amounts: frozenset[float] = frozenset()
    currencies: frozenset[str] = frozenset()
    quotes: tuple[str, ...] = ()
    action_items: int = 0
    #: One entry per payment / decision event, in order.
    payment_directions: tuple[str, ...] = ()
    payment_states: tuple[str, ...] = ()
    decision_outcomes: tuple[str, ...] = ()
    #: ``(role, name)`` per participant.
    participants: tuple[tuple[str, str], ...] = ()


def _field(record, name: str) -> str:
    if not hasattr(record, name):
        return NOT_IN_SCHEMA
    value = getattr(record, name)
    return str(getattr(value, "value", value) or "")


def _kind(event) -> str:
    return str(getattr(event.kind, "value", event.kind))


def observe(analysis) -> Observed:
    """Reduce an ``EmailAnalysis`` (any schema version) to an ``Observed``."""
    events = tuple(analysis.events)
    kind = _kind
    payments = [e for e in events if kind(e) == "payment"]
    decisions = [e for e in events if kind(e) == "decision"]
    return Observed(
        kinds=frozenset(kind(e) for e in events),
        precisions=frozenset(str(e.precision) for e in events),
        amounts=frozenset(e.amount for e in events if e.amount is not None),
        currencies=frozenset(e.currency for e in events if e.currency),
        quotes=tuple(
            r.source.quote
            for r in (*events, *analysis.action_items)
            if r.source and r.source.quote
        ),
        action_items=len(analysis.action_items),
        payment_directions=tuple(_field(e, "payment_direction") for e in payments),
        payment_states=tuple(_field(e, "payment_state") for e in payments),
        decision_outcomes=tuple(_field(e, "decision_outcome") for e in decisions),
        participants=tuple((str(p.role), str(p.name)) for p in analysis.participants),
    )


def _every(
    values: tuple[str, ...], wanted: str, field_name: str, kind: str
) -> list[str]:
    """``wanted`` on every event of ``kind``, and at least one such event.

    **Fail, never skip, when the analysis has no such field.** The run that
    cannot produce the field - main, before module 9 - never sees these
    expectations: they live in this branch's corpus, and the bench diff lists
    a group only one record has separately from the shared ones. The only
    other way to meet one is a branch whose schema lost the field, and a skip
    would report that as green. The message says which of the two it is.
    """
    if not wanted:
        return []
    if not values:
        return [f"{field_name}: no {kind} event to carry it"]
    if NOT_IN_SCHEMA in values:
        return [f"{field_name}: not produced (this schema has no such field)"]
    wrong = sorted({v for v in values if v != wanted})
    return [f"{field_name} {wrong}, wanted {wanted!r}"] if wrong else []


def problems(expected: FactExpectation, seen: Observed) -> list[str]:
    """Everything ``seen`` fails of ``expected``; [] when it meets all of it."""
    if expected.or_kind in seen.kinds and not expected.kinds & seen.kinds:
        expected = replace(
            expected,
            kinds=frozenset({expected.or_kind}),
            payment_direction="",
            payment_state="",
        )
    out: list[str] = []
    if expected.kinds - seen.kinds:
        out.append(f"missing {sorted(expected.kinds - seen.kinds)}")
    if expected.precisions - seen.precisions:
        out.append(f"precision missing {sorted(expected.precisions - seen.precisions)}")
    if expected.forbidden_kinds & seen.kinds:
        out.append(f"forbidden {sorted(expected.forbidden_kinds & seen.kinds)}")
    if expected.amounts - seen.amounts:
        out.append(f"amounts missing {sorted(expected.amounts - seen.amounts)}")
    if expected.currencies - seen.currencies:
        out.append(
            f"currencies missing {sorted(expected.currencies - seen.currencies)}"
        )
    if expected.forbidden_amounts & seen.amounts:
        out.append(
            f"forbidden amounts {sorted(expected.forbidden_amounts & seen.amounts)}"
        )
    cited = " ".join(seen.quotes)
    missing_quotes = sorted(f for f in expected.quoted if f not in cited)
    if missing_quotes:
        out.append(f"no record quotes {missing_quotes}")
    leaked = sorted(f for f in expected.not_quoted if f in cited)
    if leaked:
        out.append(f"quoted from history {leaked}")
    if seen.action_items < expected.min_action_items:
        out.append(
            f"{seen.action_items} action items, wanted at least {expected.min_action_items}"
        )
    if (
        expected.max_action_items is not None
        and seen.action_items > expected.max_action_items
    ):
        out.append(
            f"{seen.action_items} action items, wanted at most {expected.max_action_items}"
        )
    out += _every(
        seen.payment_directions,
        expected.payment_direction,
        "payment_direction",
        "payment",
    )
    out += _every(
        seen.payment_states, expected.payment_state, "payment_state", "payment"
    )
    out += _every(
        seen.decision_outcomes,
        expected.decision_outcome,
        "decision_outcome",
        "decision",
    )
    mentioned = [n.casefold() for r, n in seen.participants if r == "mentioned"]
    senders = [n.casefold() for r, n in seen.participants if r == "sender"]
    for fragment in sorted(expected.mentioned):
        if not any(fragment.casefold() in name for name in mentioned):
            out.append(f"no mentioned participant {fragment!r}")
    for fragment in sorted(expected.never_sender):
        if any(fragment.casefold() in name for name in senders):
            out.append(f"{fragment!r} filed as sender")
    return out


assert set(SUBJECT_FOR) == {e.group for e in EXPECTATIONS}, (
    "every fact fixture needs both an expectation and a subject to find it by"
)
