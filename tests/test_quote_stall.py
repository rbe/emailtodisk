"""The nested-quote mailbox is one unit and carries the mixed quotes intact."""

from __future__ import annotations

from email_to_disk.archive.storage import BODY_FILENAME, ArchiveStorage
from tests.fixtures import NESTED_TITLE, write_quote_stall_mailbox


def test_quote_stall_mailbox_is_one_unit_with_the_nested_title(tmp_path):
    """id: ADR-0002"""
    root = write_quote_stall_mailbox(tmp_path / "quote-stall")
    units = ArchiveStorage(root).list_unit_dirs()
    assert len(units) == 1
    body = (units[0] / BODY_FILENAME).read_text(encoding="utf-8")
    assert NESTED_TITLE in body
    assert "„Faszination Fastfood" in body
    assert 'finden"' in body
