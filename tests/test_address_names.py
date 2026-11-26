"""A "Nachname, Vorname" display name stays one person with one address (review RC9).

The envelope is where this pipeline reads who wrote to whom without asking a
model. It decoded each header whole and then parsed the result, so an encoded
``=?utf-8?q?Schmidt=2C_Anna?=`` came out as ``Schmidt, Anna`` - and the comma,
now bare, split the address list: the sender kept a name and lost the address,
and a recipient became two people. German mail writes names that way round.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.archive.units import _split_address, format_address


def unit_with_envelope(root: Path, headers: bytes) -> Path:
    folder = root / "2024-03-12" / "2024-03-12_0900_Rechnung_1001"
    folder.mkdir(parents=True)
    (folder / "message_body.txt").write_text("Anbei die Rechnung.", encoding="utf-8")
    (folder / "email.eml").write_bytes(
        headers + b"Subject: Rechnung\r\n\r\nAnbei die Rechnung.\r\n"
    )
    return folder


def people(root: Path, headers: bytes) -> list[tuple[str, str, str]]:
    folder = unit_with_envelope(root, headers)
    unit = ArchiveStorage(root).load_unit(folder)
    return [(p.name, p.address, p.role) for p in unit.header_participants()]


def test_an_encoded_surname_first_sender_keeps_the_address(tmp_path):
    """id: ADR-0012"""
    found = people(
        tmp_path, b"From: =?utf-8?q?Schmidt=2C_Anna?= <anna@example.test>\r\n"
    )

    assert found == [("Schmidt, Anna", "anna@example.test", "sender")]


def test_an_encoded_surname_first_recipient_is_one_person(tmp_path):
    """id: ADR-0012"""
    found = people(
        tmp_path,
        b"From: Bob <bob@example.test>\r\n"
        b"To: =?utf-8?q?M=C3=BCller=2C_J=C3=B6rg?= <j@example.test>, Eva <eva@example.test>\r\n"
        b"Cc: =?iso-8859-1?q?Wei=DF=2C_Ute?= <ute@example.test>\r\n",
    )

    assert found == [
        ("Bob", "bob@example.test", "sender"),
        ("Müller, Jörg", "j@example.test", "recipient"),
        ("Eva", "eva@example.test", "recipient"),
        ("Weiß, Ute", "ute@example.test", "recipient"),
    ]


def test_a_quoted_name_reads_as_it_always_did(tmp_path):
    """id: ADR-0012"""
    found = people(
        tmp_path,
        b'From: "Weber, Eva" <eva@example.test>\r\nTo: Dr. Paul Klee <p@example.test>\r\n',
    )

    assert found == [
        ("Weber, Eva", "eva@example.test", "sender"),
        ("Dr. Paul Klee", "p@example.test", "recipient"),
    ]


def test_an_unquoted_raw_name_split_at_its_comma_is_put_back(tmp_path):
    """Not the standard - raw UTF-8 and an unquoted comma - but what some
    clients send. ``Müller`` cannot be an address, so it is the name's first
    half, and the bytes are UTF-8, not replacement characters.

    id: ADR-0012
    """
    found = people(tmp_path, "From: Müller, Jörg <j@example.test>\r\n".encode("utf-8"))

    assert found == [("Müller, Jörg", "j@example.test", "sender")]


def test_two_real_addresses_are_never_merged(tmp_path):
    """id: ADR-0012"""
    found = people(
        tmp_path,
        b"From: a@example.test\r\nTo: c@example.test, Bob <bob@example.test>\r\n",
    )

    assert [address for _, address, _ in found] == [
        "a@example.test",
        "c@example.test",
        "bob@example.test",
    ]


def test_an_empty_sender_is_nobody(tmp_path):
    """id: ADR-0012"""
    folder = unit_with_envelope(tmp_path, b"From: <>\r\n")

    unit = ArchiveStorage(tmp_path).load_unit(folder)

    assert unit.sender == "" and unit.header_participants() == ()


@pytest.mark.parametrize(
    "name",
    [
        "Schmidt, Anna",
        "Müller, Jörg",
        'Anna "Anni" Schmidt',
        "Firma (Buchhaltung)",
        "Dr. Paul Klee",
        "Bob",
    ],
)
def test_a_written_address_reads_back_as_the_same_person(name):
    """id: ADR-0012"""
    assert _split_address(format_address(name, "x@example.test")) == (
        name,
        "x@example.test",
    )
