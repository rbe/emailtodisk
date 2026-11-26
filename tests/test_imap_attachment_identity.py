"""Attachments are part of what makes two exports one message (audit ACQ-3).

Two invoices sent with one Message-ID and one covering text ("Anbei die
Rechnung") differ only by the PDF. With the identity and the content digest
both blind to attachments, the second was written into the first one's folder
and its ``email.eml`` replaced the first: one invoice was gone, silently.

The fix is additive: ``attachments_digest`` is recorded beside the content
digest, and a reuse needs it to agree. A folder exported before the field
existed has its digest read from its own ``email.eml``; only when that cannot
be read is the folder reused on the other signals, as before.

imaplib is mocked by ``test_mail_exporter``'s fake server; nothing here opens a
socket.
"""

from __future__ import annotations

from email.message import EmailMessage
import json

from email_to_disk.acquire.mail_exporter import export_emails
from email_to_disk.archive.storage import UNIT_METADATA_FILENAME
from tests import test_mail_exporter
from tests.test_mail_exporter import (
    DATE,
    FakeIMAPConfig,
    exported_dirs,
    make_settings,
    stream_storage,
)

# The autouse fixture of that module, registered for this module too.
fake_imap = test_mail_exporter.fake_imap


def invoice(
    attachments: list[tuple[str, bytes]],
    message_id: str = "<rechnung@example.test>",
    body: str = "Anbei die Rechnung.",
) -> bytes:
    msg = EmailMessage()
    msg["Subject"] = "Rechnung"
    msg["From"] = "billing@example.invalid"
    msg["Date"] = DATE
    msg["Message-ID"] = message_id
    msg.set_content(body)
    for name, payload in attachments:
        msg.add_attachment(
            payload, maintype="application", subtype="pdf", filename=name
        )
    return msg.as_bytes()


def _rewind(settings) -> None:
    """Make the next run fetch from the start again, as a re-export does."""
    storage = stream_storage(settings)
    state = storage.load_export_state()
    state.highest_uid_seen = 0
    storage.save_export_state(state)


def _metadata(folder) -> dict:
    return json.loads((folder / UNIT_METADATA_FILENAME).read_text(encoding="utf-8"))


def test_two_invoices_that_differ_only_by_attachment_get_two_folders(
    tmp_path, fake_imap, capsys
):
    """id: ADR-0005"""
    first = invoice([("rechnung.pdf", b"%PDF-1.4 invoice 0001")])
    second = invoice([("rechnung.pdf", b"%PDF-1.4 invoice 0002")])
    fake_imap.messages = {10: first, 20: second}
    settings = make_settings(tmp_path)

    export_emails(settings)

    folders = exported_dirs(settings.output_dir)
    assert len(folders) == 2, (
        "the second invoice was written into the first one's folder"
    )
    assert sorted(p.joinpath("email.eml").read_bytes() for p in folders) == sorted(
        [first, second]
    )
    pdfs = sorted(p.joinpath("rechnung.pdf").read_bytes() for p in folders)
    assert pdfs == [b"%PDF-1.4 invoice 0001", b"%PDF-1.4 invoice 0002"]
    assert "different content" in capsys.readouterr().out


def test_an_attachment_added_to_a_message_without_one_is_not_merged_into_it(
    tmp_path, fake_imap
):
    """ "No attachments" is a recorded fact, not an unknown: a message without
    attachments must not swallow one with an attachment.

    id: ADR-0005
    """
    bare = invoice([])
    with_pdf = invoice([("rechnung.pdf", b"%PDF-1.4 invoice 0001")])
    fake_imap.messages = {10: bare, 20: with_pdf}
    settings = make_settings(tmp_path)

    export_emails(settings)

    folders = exported_dirs(settings.output_dir)
    assert len(folders) == 2
    assert sorted(p.joinpath("email.eml").read_bytes() for p in folders) == sorted(
        [bare, with_pdf]
    )


def test_the_same_message_with_the_same_attachment_still_reuses_its_folder(
    tmp_path, fake_imap
):
    """id: ADR-0005"""
    message = invoice([("rechnung.pdf", b"%PDF-1.4 invoice 0001")])
    fake_imap.messages = {10: message}
    settings = make_settings(tmp_path)
    export_emails(settings)
    first = exported_dirs(settings.output_dir)

    FakeIMAPConfig.messages = {77: message}
    _rewind(settings)
    export_emails(settings)

    assert [p.name for p in exported_dirs(settings.output_dir)] == [
        p.name for p in first
    ]


def test_the_attachments_digest_is_written_into_the_metadata(tmp_path, fake_imap):
    """id: ADR-0005"""
    fake_imap.messages = {
        10: invoice(
            [("a.pdf", b"one"), ("b.pdf", b"two")], message_id="<x@example.test>"
        ),
        20: invoice(
            [("b.pdf", b"two"), ("a.pdf", b"one")], message_id="<y@example.test>"
        ),
    }
    settings = make_settings(tmp_path)
    export_emails(settings)

    digests = [
        _metadata(folder)["attachments_digest"]
        for folder in exported_dirs(settings.output_dir)
    ]
    assert len(digests) == 2 and digests[0], "a digest must be recorded"
    assert digests[0] == digests[1], "attachment order must not change the digest"


def test_an_export_that_predates_the_attachments_digest_is_still_reused(
    tmp_path, fake_imap
):
    """Every folder already on disk has no ``attachments_digest``. Refusing them
    would fork every existing mail with an attachment on its next re-export.

    id: ADR-0005
    """
    message = invoice([("rechnung.pdf", b"%PDF-1.4 invoice 0001")])
    fake_imap.messages = {10: message}
    settings = make_settings(tmp_path)
    export_emails(settings)
    first = exported_dirs(settings.output_dir)
    assert len(first) == 1

    metadata = _metadata(first[0])
    del metadata["attachments_digest"]
    (first[0] / UNIT_METADATA_FILENAME).write_text(
        json.dumps(metadata), encoding="utf-8"
    )

    FakeIMAPConfig.messages = {77: message}
    _rewind(settings)
    export_emails(settings)

    assert [p.name for p in exported_dirs(settings.output_dir)] == [
        p.name for p in first
    ]
    assert _metadata(first[0])["attachments_digest"], "the re-export records the field"


def _make_old(folder) -> None:
    """Strip the field, as every folder exported before it was added lacks it."""
    metadata = _metadata(folder)
    del metadata["attachments_digest"]
    (folder / UNIT_METADATA_FILENAME).write_text(json.dumps(metadata), encoding="utf-8")


def test_an_old_export_is_not_overwritten_by_a_message_whose_attachment_differs(
    tmp_path, fake_imap, capsys
):
    """With nothing recorded on the old side, its digest is read from its own
    ``email.eml``, so the old invoice keeps its folder and its bytes.

    id: ADR-0005
    """
    original = invoice([("rechnung.pdf", b"%PDF-1.4 invoice 0001")])
    fake_imap.messages = {10: original}
    settings = make_settings(tmp_path)
    export_emails(settings)
    first = exported_dirs(settings.output_dir)
    _make_old(first[0])

    other = invoice([("rechnung.pdf", b"%PDF-1.4 invoice 0002")])
    FakeIMAPConfig.messages = {77: other}
    _rewind(settings)
    export_emails(settings)

    folders = exported_dirs(settings.output_dir)
    assert len(folders) == 2, "the second invoice was written into the old folder"
    assert (first[0] / "email.eml").read_bytes() == original
    assert (first[0] / "rechnung.pdf").read_bytes() == b"%PDF-1.4 invoice 0001"
    assert [p for p in folders if p != first[0]][0].joinpath(
        "email.eml"
    ).read_bytes() == other
    assert "different content" in capsys.readouterr().out


def test_an_old_export_without_its_eml_is_still_reused(tmp_path, fake_imap):
    """No recorded digest and no ``email.eml`` to read one from: unknown, and an
    unknown never blocks a reuse - the re-export is what restores the file. Were
    the missing file read as "no attachments", this would fork.

    id: ADR-0005
    """
    message = invoice([("rechnung.pdf", b"%PDF-1.4 invoice 0001")])
    fake_imap.messages = {10: message}
    settings = make_settings(tmp_path)
    export_emails(settings)
    first = exported_dirs(settings.output_dir)
    _make_old(first[0])
    (first[0] / "email.eml").unlink()

    FakeIMAPConfig.messages = {77: message}
    _rewind(settings)
    export_emails(settings)

    assert [p.name for p in exported_dirs(settings.output_dir)] == [
        p.name for p in first
    ]
    assert (first[0] / "email.eml").read_bytes() == message


def newsletter(logo: bytes) -> bytes:
    msg = EmailMessage()
    msg["Subject"] = "Newsletter"
    msg["From"] = "news@example.invalid"
    msg["Date"] = DATE
    msg["Message-ID"] = "<newsletter@example.test>"
    msg.set_content("Neuigkeiten")
    msg.add_alternative('<p>Neuigkeiten</p><img src="cid:logo">', subtype="html")
    msg.get_payload()[1].add_related(
        logo, maintype="image", subtype="png", cid="<logo>"
    )
    return msg.as_bytes()


def test_an_inline_image_counts_as_an_attachment(tmp_path, fake_imap):
    """An inline image is written into the folder as a file of its own
    (``attachment_parts``), so a folder holding one image cannot also stand
    for the message carrying another.

    id: ADR-0005
    """
    fake_imap.messages = {
        10: newsletter(b"\x89PNG logo one"),
        20: newsletter(b"\x89PNG logo two"),
    }
    settings = make_settings(tmp_path)

    export_emails(settings)

    assert len(exported_dirs(settings.output_dir)) == 2
