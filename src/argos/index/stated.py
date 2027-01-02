"""What a payment or a decision says about itself, as the index files it (module 9).

The prompt batch gives two kinds of record a stated fact each: a ``payment``
says which way the money goes, relative to the message's sender
(``payment_direction``), and whether it is still due or already paid
(``payment_state``); a ``decision`` says whether it accepts or refuses what it
decides on (``decision_outcome``). Each may be ``unstated``, and an analysis
written before the batch has none of them, which reads as ``unstated`` too.

Read defensively, value by value: a missing key, a kind the field does not
belong to, or a value outside the vocabulary is ``unstated`` (or ``''`` on the
other kinds), never a guess. The index stores what is read here on
``all_events``; `relations` reads it to close a paid payment by itself (bug 119,
RQ6) and to take a decision's refusal as the outcome of the obligation it
answers (RQ2's third source).

Whose side the owner is on (``owner_side``) is worked out after the person
model: the archive owner's people (``PipelineSettings.archive_owner_addresses``
resolved through the address aliases, as tier 2 drops them) against the
record's own speaker and addressees (feature 40). `query --unanswered` says
"you owe" or "owed to you" from it.
"""

from __future__ import annotations

import sqlite3

UNSTATED = "unstated"

SENDER_RECEIVES = "sender_receives"
SENDER_PAYS = "sender_pays"
PAYMENT_DIRECTIONS = (SENDER_RECEIVES, SENDER_PAYS, UNSTATED)

DUE = "due"
PAID = "paid"
PAYMENT_STATES = (DUE, PAID, UNSTATED)

ACCEPTED = "accepted"
REFUSED = "refused"
DECISION_OUTCOMES = (ACCEPTED, REFUSED, UNSTATED)

#: ``all_events.owner_side``: the owner pays, the owner is paid, or neither is known.
OWNER_PAYER = "payer"
OWNER_PAYEE = "payee"

#: What `query --unanswered` and the workshop's Query page say for each side.
OWNER_SIDE_WORDS = {OWNER_PAYER: "you owe", OWNER_PAYEE: "owed to you"}


def _value(record: object, name: str, vocabulary: tuple[str, ...]) -> str:
    """The field as stated, or ``unstated``: missing, empty and unknown alike."""
    if isinstance(record, dict):
        raw = record.get(name)
    else:
        raw = getattr(record, name, None)
    text = str(getattr(raw, "value", raw) or "").strip().lower()
    return text if text in vocabulary else UNSTATED


def _kind(record: object) -> str:
    kind = (
        record.get("kind") if isinstance(record, dict) else getattr(record, "kind", "")
    )
    return str(getattr(kind, "value", kind) or "")


def stated_columns(record: object) -> tuple[str, str, str]:
    """``(payment_direction, payment_state, decision_outcome)`` for one event.

    An event object or its ``analysis.json`` dict. The payment fields are read
    on a ``payment`` only and the outcome on a ``decision`` only; on any other
    kind each is ``''``, so a column says at a glance which records it can
    belong to.
    """
    kind = _kind(record)
    if kind == "payment":
        return (
            _value(record, "payment_direction", PAYMENT_DIRECTIONS),
            _value(record, "payment_state", PAYMENT_STATES),
            "",
        )
    if kind == "decision":
        return ("", "", _value(record, "decision_outcome", DECISION_OUTCOMES))
    return ("", "", "")


def owner_side(direction: str, *, owner_said_it: bool, owner_addressed: bool) -> str:
    """Whether the owner pays (``payer``) or is paid (``payee``); ``''`` when unknown.

    The direction is relative to the record's sender. When the owner said it,
    "the sender receives" is money owed to the owner. When someone else said
    it to the owner, the owner is taken as the other party: "the sender
    receives" is the owner paying. Anything else - the direction unstated, the
    speaker unknown, the owner neither saying nor addressed - names no side.
    """
    if direction not in (SENDER_RECEIVES, SENDER_PAYS):
        return ""
    if owner_said_it:
        return OWNER_PAYEE if direction == SENDER_RECEIVES else OWNER_PAYER
    if owner_addressed:
        return OWNER_PAYER if direction == SENDER_RECEIVES else OWNER_PAYEE
    return ""


def mark_owner_side(conn: sqlite3.Connection, owners: set[int]) -> tuple[int, int]:
    """Set ``all_events.owner_side`` on every payment whose direction is stated.

    ``owners`` are the people the owner's addresses resolved to. "The sender"
    is the record's own author as feature 40 found it (``record_roles``
    ``speaker``): for the message body its ``From``; for an attached letter
    its closing, else the sender the model named in that file; for a quote
    from someone else's text, that text's author. A record whose author is
    unstated or disputed names no side, whoever sent the mail. Returns how
    many payments have the owner as payer and as payee.
    """
    if not owners:
        return (0, 0)
    authors: dict[int, list[tuple[int | None, int]]] = {}
    addressed: set[int] = set()
    for record_id, role, person_id, disputed in conn.execute(
        "SELECT record_id, role, person_id, disputed FROM record_roles "
        "WHERE record_kind = 'event' AND role IN ('speaker', 'addressee') AND value <> ''"
    ):
        if role == "speaker":
            authors.setdefault(int(record_id), []).append(
                (None if person_id is None else int(person_id), int(disputed))
            )
        elif person_id is not None and int(person_id) in owners:
            addressed.add(int(record_id))
    updates: list[tuple[str, int]] = []
    for event_id, direction in conn.execute(
        "SELECT id, payment_direction FROM all_events WHERE kind = 'payment' "
        "AND payment_direction IN (?, ?)",
        (SENDER_RECEIVES, SENDER_PAYS),
    ).fetchall():
        found = authors.get(int(event_id), [])
        stated = bool(found) and not any(disputed for _, disputed in found)
        said = stated and any(
            person in owners for person, _ in found if person is not None
        )
        side = owner_side(
            direction,
            owner_said_it=said,
            owner_addressed=stated and int(event_id) in addressed,
        )
        if side:
            updates.append((side, int(event_id)))
    conn.executemany("UPDATE all_events SET owner_side = ? WHERE id = ?", updates)
    payer = sum(1 for side, _ in updates if side == OWNER_PAYER)
    return (payer, len(updates) - payer)
