"""Deterministic, network-free test fixtures: documents + synthetic mailbox."""

from tests.fixtures.documents import (
    LARGE_DOC_CHUNK_THRESHOLD_CHARS,
    make_corrupt_pdf,
    make_docx,
    make_html,
    make_large_document_text,
    make_large_text_pdf,
    make_pdf,
    make_scanned_pdf,
    make_text_pdf,
    make_txt,
    make_xlsx,
    make_zero_byte_file,
)
from tests.fixtures.mailbox import (
    ALL_GROUPS,
    Attachment,
    MailboxSpec,
    Message,
    build_eml,
    build_mailbox,
    build_messages,
    eml_bytes,
)

__all__ = [
    "LARGE_DOC_CHUNK_THRESHOLD_CHARS",
    "make_corrupt_pdf",
    "make_docx",
    "make_html",
    "make_large_document_text",
    "make_large_text_pdf",
    "make_pdf",
    "make_scanned_pdf",
    "make_text_pdf",
    "make_txt",
    "make_xlsx",
    "make_zero_byte_file",
    "ALL_GROUPS",
    "Attachment",
    "MailboxSpec",
    "Message",
    "build_eml",
    "build_mailbox",
    "build_messages",
    "eml_bytes",
]
