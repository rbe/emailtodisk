"""Deterministic, network-free test fixtures: documents, mailbox, chat, directories."""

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
from tests.fixtures.quote_stall import NESTED_TITLE, write_quote_stall_mailbox
from tests.fixtures.chat import (
    COVERAGE_SPECS,
    ChatExportSpec,
    ChatLine,
    write_chat_export,
)
from tests.fixtures.directory import (
    DirectorySpec,
    typical_tree,
    with_generated_looking_markdown,
    write_directory,
)
from tests.fixtures.corpus import group_for_folder, materialise_fact_corpus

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
    "NESTED_TITLE",
    "write_quote_stall_mailbox",
    "COVERAGE_SPECS",
    "ChatExportSpec",
    "ChatLine",
    "write_chat_export",
    "DirectorySpec",
    "typical_tree",
    "with_generated_looking_markdown",
    "write_directory",
    "group_for_folder",
    "materialise_fact_corpus",
]
