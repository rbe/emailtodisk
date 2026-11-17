"""Stage 1: export messages from an IMAP folder onto disk.

This module is now a thin facade. The implementation lives in three
focused modules and every public name is re-exported here so that
existing callers (``cli.py``, ``serve``, tests, fixtures) keep working
without edits.

    acquire/imap.py         — IMAP session, export driver, backfill
    acquire/mime.py         — MIME body, charset, threading headers, attachment digests
    acquire/attachments.py  — attachment parts, write, traversal guard

Importing this facade loads ``imap.py`` and with it ``imaplib``. Code that
only reads mail already on disk (``threads``, ``dedupe``) imports from
``mime.py`` instead (audit L9).
"""

# Re-export: IMAP session and export driver
from email_to_disk.acquire.imap import (  # noqa: F401
    BackfillStats,
    backfill_identities,
    backfill_threading_headers,
    connect_and_select_folder,
    export_emails,
    export_one_stream,
    fetch_raw_email_bytes,
    mail_lives_at_single_stream_root,
    main,
    process_single_email,
    quote_folder,
    decode_imap_utf7,
    encode_imap_utf7,
    mailbox_from_list_line,
    read_uidvalidity,
    refuse_relocating_existing_mail,
    search_uids,
    state_is_reusable,
    summarise_body_outcomes,
    uidvalidity_changed,
    write_export_metadata,
)

# Re-export: MIME body, charset decode, threading headers
from email_to_disk.acquire.mime import (  # noqa: F401
    FORWARDED_CLOSING,
    FORWARDED_OPENING,
    MESSAGE_POLICY,
    MimeBody,
    ThreadingHeaders,
    attachments_digest,
    collect_body,
    decode_part_text,
    extract_body_and_attachments,
    extract_threading_headers,
    folder_attachments_digest,
    forwarded_text,
    parse_message_id,
    parse_message_ids,
    prefer_html_rendering,
    readable_body_text,
    sub_message,
)

# Re-export: attachment handling
from email_to_disk.acquire.attachments import (  # noqa: F401
    attachment_parts,
    is_attachment_part,
    write_attachment,
)

# Re-export: html_to_text so callers importing it through this module still work
from email_to_disk.archive.html_text import html_to_text  # noqa: F401

if __name__ == "__main__":
    main()
