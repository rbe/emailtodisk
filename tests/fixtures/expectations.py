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

from dataclasses import dataclass, field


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
}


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
)

EXPECTATIONS_BY_GROUP = {e.group: e for e in EXPECTATIONS}


assert set(SUBJECT_FOR) == {e.group for e in EXPECTATIONS}, (
    "every fact fixture needs both an expectation and a subject to find it by"
)
