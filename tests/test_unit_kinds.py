"""Each unit kind has one row of traits that the stages read."""

from __future__ import annotations

from email_to_disk.archive.unit_kinds import FILE_KINDS, KIND_TRAITS, traits_of
from email_to_disk.archive.units import UnitKind


def test_every_unit_kind_has_one_row_of_traits():
    """id: ADR-0005"""
    assert set(KIND_TRAITS) == set(UnitKind)


def test_only_mail_quotes_history_and_only_chat_speaks():
    """id: ADR-0005"""
    assert [kind for kind in UnitKind if traits_of(kind).quotes_history] == [
        UnitKind.MAIL
    ]
    assert [kind for kind in UnitKind if traits_of(kind).speaks] == [UnitKind.CHAT]
    assert {kind for kind in UnitKind if traits_of(kind).body_is_own_source} == {
        UnitKind.MAIL,
        UnitKind.CHAT,
    }


def test_a_document_and_a_webpage_are_files_copied_whole():
    """id: ADR-0005"""
    assert FILE_KINDS == {UnitKind.DOCUMENT, UnitKind.WEBPAGE}


def test_a_stored_kind_value_is_looked_up_and_an_unknown_one_has_no_traits():
    """id: ADR-0005"""
    assert traits_of("mail").quotes_history
    assert not traits_of("fax").quotes_history
    assert not traits_of("fax").whole_files
