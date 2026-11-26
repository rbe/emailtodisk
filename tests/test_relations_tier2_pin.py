"""Tier 2's output, pinned on a case with several people and dates.

A refactor guard, not a behaviour test: `derive_relations` picks tier-2
candidates through a person-to-units map and a date-sorted list instead of
testing every obligation against every unit. Which candidates it writes, and in
which order (row ids, and the cap of three, which keeps the first three in unit
order), must not move. The expected rows were produced by the loop this
replaced.
"""

from __future__ import annotations

import sqlite3

from email_to_disk.analysis.schema import EventKind, Participant
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.index.build import build_index
from email_to_disk.index.schema import index_path
from tests.test_index_relations import event, unit

OWNER = Participant("Anna Beispiel", "anna@example.test", "sender")
BOB = Participant("Bob Muster", "bob@example.test", "recipient")
CAROL = Participant("Carol Probe", "carol@example.test", "recipient")
DAVE = Participant("Dave Test", "dave@example.test", "recipient")
ERIN = Participant("Erin Beleg", "erin@example.test", "recipient")


def _archive(root) -> None:
    unit(
        root,
        "2024-01-10_0900_a_1001",
        [event(EventKind.REQUEST, "2024-01-10"), event(EventKind.COMMITMENT, None)],
        participants=(OWNER, BOB, CAROL),
        date="2024-01-10T09:00:00",
    )
    unit(
        root,
        "2024-01-12_0900_b_1002",
        [event(EventKind.DEADLINE, "2024-03-01")],
        participants=(OWNER, DAVE),
        date="2024-01-12T09:00:00",
    )
    unit(
        root,
        "2024-01-20_0900_c_1003",
        [
            event(EventKind.DECISION, "2024-01-20"),
            event(EventKind.PAYMENT, "2024-01-05"),
            event(EventKind.COMMITMENT, "2024-01-25"),
        ],
        participants=(OWNER, BOB),
        date="2024-01-20T09:00:00",
    )
    unit(
        root,
        "2024-02-01_0900_d_1004",
        [
            event(EventKind.DECISION, "2024-02-02"),
            event(EventKind.PAYMENT, "2024-01-11"),
        ],
        participants=(CAROL, DAVE),
        date="2024-02-01T09:00:00",
    )
    unit(
        root,
        "2024-02-15_0900_e_1005",
        [
            event(EventKind.DECISION, "2024-02-15"),
            event(EventKind.DECISION, None),
            event(EventKind.PAYMENT, "2024-05-20"),
            event(EventKind.PAYMENT, "2024-04-09"),
        ],
        participants=(OWNER, BOB, CAROL),
        date="2024-02-15T09:00:00",
    )
    # Sorts last by folder, written early: the cap keeps candidates in unit order, not date order.
    unit(
        root,
        "2024-09-01_0900_z_1006",
        [event(EventKind.DECISION, "2024-01-11")],
        participants=(BOB,),
        date="2024-01-11T09:00:00",
    )
    unit(
        root,
        "2024-01-11_0900_f_1007",
        [
            event(EventKind.COMMITMENT, "2024-01-11"),
            event(EventKind.PAYMENT, "2024-01-30"),
        ],
        participants=(DAVE, ERIN),
        date="2024-01-11T09:00:00",
    )
    unit(
        root,
        "2024-03-01_0900_g_1008",
        [event(EventKind.REQUEST, "2024-03-01")],
        participants=(BOB,),
        date="",
    )
    unit(
        root,
        "2024-03-02_0900_h_1009",
        [
            event(EventKind.COMMITMENT, "2024-03-02"),
            event(EventKind.PAYMENT, "2024-03-03"),
        ],
        participants=(ERIN, CAROL),
        date="2024-03-02T09:00:00",
    )


def _rows(root) -> list[tuple]:
    conn = sqlite3.connect(index_path(root))
    return conn.execute(
        """
        SELECT r.id, fu.path || '#' || fe.ordinal, tu.path || '#' || te.ordinal,
               r.type, r.derivation, r.detail, r.outcome
        FROM relations r
        JOIN events fe ON fe.id = r.from_event JOIN units fu ON fu.id = fe.unit_id
        JOIN events te ON te.id = r.to_event JOIN units tu ON tu.id = te.unit_id
        ORDER BY r.id
        """
    ).fetchall()


#: Produced by the loop this replaced, at 041dcad. ``a#0`` stops at the cap of
#: three; ``z_1006`` sorts last and shares BOB with it inside the window, so an
#: ordering by date instead of by unit would have taken it.
EXPECTED: list[tuple] = [
    (
        1,
        "2024-01-10_0900_a_1001#0",
        "2024-01-20_0900_c_1003#0",
        "response",
        "heuristic",
        "shared person, 10d after it was stated",
        "",
    ),
    (
        2,
        "2024-01-10_0900_a_1001#0",
        "2024-01-20_0900_c_1003#2",
        "response",
        "heuristic",
        "shared person, 15d after it was stated",
        "",
    ),
    (
        3,
        "2024-01-10_0900_a_1001#0",
        "2024-02-01_0900_d_1004#0",
        "response",
        "heuristic",
        "shared person, 23d after it was stated",
        "",
    ),
    (
        4,
        "2024-01-10_0900_a_1001#1",
        "2024-01-20_0900_c_1003#0",
        "fulfilment",
        "heuristic",
        "shared person, 10d after it was stated",
        "",
    ),
    (
        5,
        "2024-01-10_0900_a_1001#1",
        "2024-02-01_0900_d_1004#0",
        "fulfilment",
        "heuristic",
        "shared person, 23d after it was stated",
        "",
    ),
    (
        6,
        "2024-01-10_0900_a_1001#1",
        "2024-02-01_0900_d_1004#1",
        "fulfilment",
        "heuristic",
        "shared person, 1d after it was stated",
        "",
    ),
    (
        7,
        "2024-01-11_0900_f_1007#0",
        "2024-02-01_0900_d_1004#0",
        "fulfilment",
        "heuristic",
        "shared person, 22d after it was stated",
        "",
    ),
    (
        8,
        "2024-01-11_0900_f_1007#0",
        "2024-02-01_0900_d_1004#1",
        "fulfilment",
        "heuristic",
        "shared person, 0d after it was stated",
        "",
    ),
    (
        9,
        "2024-01-11_0900_f_1007#0",
        "2024-03-02_0900_h_1009#1",
        "fulfilment",
        "heuristic",
        "shared person, 52d after it was stated",
        "",
    ),
    (
        10,
        "2024-01-11_0900_f_1007#1",
        "2024-02-01_0900_d_1004#0",
        "fulfilment",
        "heuristic",
        "shared person, 22d after it was stated",
        "",
    ),
    (
        11,
        "2024-01-11_0900_f_1007#1",
        "2024-02-01_0900_d_1004#1",
        "fulfilment",
        "heuristic",
        "shared person, 0d after it was stated",
        "",
    ),
    (
        12,
        "2024-01-11_0900_f_1007#1",
        "2024-03-02_0900_h_1009#1",
        "fulfilment",
        "heuristic",
        "shared person, 52d after it was stated",
        "",
    ),
    (
        13,
        "2024-01-12_0900_b_1002#0",
        "2024-01-11_0900_f_1007#1",
        "action-after",
        "heuristic",
        "shared person, 18d after it was stated",
        "",
    ),
    (
        14,
        "2024-01-12_0900_b_1002#0",
        "2024-02-01_0900_d_1004#0",
        "action-after",
        "heuristic",
        "shared person, 21d after it was stated",
        "",
    ),
    (
        15,
        "2024-01-20_0900_c_1003#1",
        "2024-02-15_0900_e_1005#0",
        "fulfilment",
        "heuristic",
        "shared person, 26d after it was stated",
        "",
    ),
    (
        16,
        "2024-01-20_0900_c_1003#1",
        "2024-02-15_0900_e_1005#3",
        "fulfilment",
        "heuristic",
        "shared person, 80d after it was stated",
        "",
    ),
    (
        17,
        "2024-01-20_0900_c_1003#2",
        "2024-02-15_0900_e_1005#0",
        "fulfilment",
        "heuristic",
        "shared person, 26d after it was stated",
        "",
    ),
    (
        18,
        "2024-01-20_0900_c_1003#2",
        "2024-02-15_0900_e_1005#3",
        "fulfilment",
        "heuristic",
        "shared person, 80d after it was stated",
        "",
    ),
    (
        19,
        "2024-02-01_0900_d_1004#1",
        "2024-02-15_0900_e_1005#0",
        "fulfilment",
        "heuristic",
        "shared person, 14d after it was stated",
        "",
    ),
    (
        20,
        "2024-02-01_0900_d_1004#1",
        "2024-02-15_0900_e_1005#3",
        "fulfilment",
        "heuristic",
        "shared person, 68d after it was stated",
        "",
    ),
    (
        21,
        "2024-02-01_0900_d_1004#1",
        "2024-03-02_0900_h_1009#1",
        "fulfilment",
        "heuristic",
        "shared person, 31d after it was stated",
        "",
    ),
    (
        22,
        "2024-02-15_0900_e_1005#2",
        "2024-03-02_0900_h_1009#1",
        "fulfilment",
        "heuristic",
        "shared person, 17d after it was stated",
        "",
    ),
    (
        23,
        "2024-02-15_0900_e_1005#3",
        "2024-03-02_0900_h_1009#1",
        "fulfilment",
        "heuristic",
        "shared person, 17d after it was stated",
        "",
    ),
    (
        24,
        "2024-03-02_0900_h_1009#0",
        "2024-02-15_0900_e_1005#2",
        "fulfilment",
        "heuristic",
        "shared person, 79d after it was stated",
        "",
    ),
    (
        25,
        "2024-03-02_0900_h_1009#0",
        "2024-02-15_0900_e_1005#3",
        "fulfilment",
        "heuristic",
        "shared person, 38d after it was stated",
        "",
    ),
    (
        26,
        "2024-03-02_0900_h_1009#1",
        "2024-02-15_0900_e_1005#2",
        "fulfilment",
        "heuristic",
        "shared person, 79d after it was stated",
        "",
    ),
    (
        27,
        "2024-03-02_0900_h_1009#1",
        "2024-02-15_0900_e_1005#3",
        "fulfilment",
        "heuristic",
        "shared person, 38d after it was stated",
        "",
    ),
]


def test_tier_two_candidates_and_their_order_are_pinned(tmp_path):
    """id: ADR-0008"""
    _archive(tmp_path)
    stats = build_index(
        ArchiveStorage(tmp_path), owner_addresses=("anna@example.test",)
    )

    assert _rows(tmp_path) == EXPECTED
    rel = stats.relations
    assert (
        rel.edges_reply,
        rel.edges_candidate,
        rel.no_window,
        rel.same_speaker,
    ) == EXPECTED_STATS


#: ``(edges_reply, edges_candidate, no_window, same_speaker)``: ``g_1008`` has no date.
EXPECTED_STATS: tuple = (0, 27, 1, 0)
