"""Mail, ``import-files`` and ``import-url`` store a name alike, and record digests alike.

Left by wave 102: mail compared a reserved attachment name without case, the
two directory and page importers exactly; ``import-url`` keyed
``document_digests`` by the copied name, ``import-files`` by the source name.

The record now follows ``import-files``: keyed by the name the identity is
computed over, so ``identity_for_documents(document_digests)`` *is* the unit's
``message_identity`` in both. The literal values below were taken from the
code before this change; a unit whose names are distinct keeps its identity
byte for byte, so re-importing an existing archive forks nothing.
"""

from __future__ import annotations

import email
import hashlib
from pathlib import Path
import json

import pytest

from email_to_disk.acquire.import_url import Fetched, run_url_import
from email_to_disk.acquire.importer import run_import
from email_to_disk.acquire.mail_exporter import extract_body_and_attachments
from email_to_disk.archive.identity import digest_file, identity_for_documents
from email_to_disk.archive.storage import UNIT_METADATA_FILENAME, ArchiveStorage
from tests.fixtures.mailbox import Attachment, build_eml

PAGE = "https://example.org/akte/"

#: SHA-256 of the bytes below, as recorded before the change.
SUMMARY = "9d589ca0f3ade5c8a175d1eb024050c16fd466700e44707a5a60c2d388420893"
NOTES = "7800bd538c3766af1c2ac479ceb94ad4da9bdaa3e325de55cf3ea8895d04808b"
LETTER = "ac40ae1e8d41291c59c7f09640725d31f88930b2074aad8adb17959d97bc1497"
PAGE_HTML = "653d5d6660eb1dd6b8241096c63f2df27b5982cdf5e6a052cfabae324d1f1d4b"
NOTICE = "d6e8481b2c150d6174b1124a4074892f855e853a37dede1daadad726520bede1"
LOWER_SUMMARY = "5770b16f755fad75aeea49f10f328fd42b7218c229d09a34bb0c03ef252df870"

FILES_IDENTITY = (
    "sha256:7b3c06e4862d1d3266b769cfb23712eb00e28331a10a62800b24b188a49bb3fd"
)
URL_IDENTITY = "sha256:aa590b5c1016147ad0843c1ce7e2a16fc60f66c247ee3af2efa65bcb0ed0d0e9"


def only_unit(archive):
    [unit_dir] = ArchiveStorage(archive).list_unit_dirs()
    return unit_dir, json.loads(
        (unit_dir / UNIT_METADATA_FILENAME).read_text(encoding="utf-8")
    )


def warc_digests(unit_dir, name) -> dict[str, str]:
    """URL -> SHA-256 of the body of each ``response`` record of the unit's WARC, in file order."""
    from warcio.archiveiterator import ArchiveIterator

    with (unit_dir / name).open("rb") as handle:
        return {
            record.rec_headers.get_header("WARC-Target-URI"): hashlib.sha256(
                record.content_stream().read()
            ).hexdigest()
            for record in ArchiveIterator(handle)
            if record.rec_type == "response"
        }


def akte_folder(root):
    unit = root / "Akte"
    unit.mkdir(parents=True)
    (unit / "Unit_Summary.md").write_text("Zusammenfassung", encoding="utf-8")
    (unit / "brief.txt.md").write_text("Notizen", encoding="utf-8")
    (unit / "brief.txt").write_text("Brief", encoding="utf-8")
    return root


def akte_site() -> dict[str, Fetched]:
    html = (
        '<html><title>Akte</title><a href="bescheid.pdf">1</a><a href="Unit_Summary.md">2</a>'
        '<a href="https://example.org/akte/sub/unit_summary.md">3</a><a href="brief.txt.md">4</a>'
    )
    served = {PAGE: Fetched(url=PAGE, body=html.encode(), content_type="text/html")}
    for href, body in [
        ("bescheid.pdf", b"%PDF-1.4 Bescheid"),
        ("Unit_Summary.md", b"Zusammenfassung"),
        ("sub/unit_summary.md", b"zusammenfassung"),
        ("brief.txt.md", b"Notizen"),
    ]:
        served[PAGE + href] = Fetched(url=PAGE + href, body=body)
    return served


def test_import_files_renames_the_copy_and_keeps_the_identity(
    tmp_path, settings_for, capsys
):
    """id: ADR-0005"""
    source = akte_folder(tmp_path / "documents")
    configured = settings_for(tmp_path / "archive")

    run_import(configured, source)

    unit_dir, metadata = only_unit(tmp_path / "archive")
    assert metadata["documents"] == [
        "imported_Unit_Summary.md",
        "brief.txt",
        "imported_brief.txt.md",
    ]
    assert metadata["message_identity"] == FILES_IDENTITY
    assert list(metadata["document_digests"].items()) == [
        ("Unit_Summary.md", SUMMARY),
        ("brief.txt", LETTER),
        ("brief.txt.md", NOTES),
    ]
    assert (
        identity_for_documents(metadata["document_digests"])
        == metadata["message_identity"]
    )
    for copied, digest in zip(
        metadata["documents"], metadata["document_digests"].values()
    ):
        assert digest_file(unit_dir / copied) == digest

    capsys.readouterr()
    run_import(configured, source)
    assert "Already imported: Akte" in capsys.readouterr().out


def test_import_url_keys_its_digests_as_import_files_does_and_keeps_the_identity(
    tmp_path, settings_for, capsys
):
    """id: ADR-0005"""
    served = akte_site()
    configured = settings_for(tmp_path / "archive")
    run_url_import(configured, PAGE, fetcher=lambda url: served[url])

    unit_dir, metadata = only_unit(tmp_path / "archive")
    # All of it is one WARC now; the name each document is identified by
    # is the one it had as a file, and the identity is the one it always was.
    assert metadata["documents"] == ["akte.warc"]
    assert metadata["document_digests"] == {
        "akte.warc": digest_file(unit_dir / "akte.warc")
    }
    assert metadata["message_identity"] == URL_IDENTITY
    assert list(warc_digests(unit_dir, "akte.warc").items()) == [
        (PAGE, PAGE_HTML),
        (PAGE + "bescheid.pdf", NOTICE),
        (PAGE + "Unit_Summary.md", SUMMARY),
        (PAGE + "sub/unit_summary.md", LOWER_SUMMARY),
        (PAGE + "brief.txt.md", NOTES),
    ]
    # Keyed by the name identity used, which for an exact reserved name was
    # already the `imported_` one; before, keyed by the copied name.
    assert URL_IDENTITY == identity_for_documents(
        {
            "akte.html": PAGE_HTML,
            "bescheid.pdf": NOTICE,
            "Unit_Summary.md": SUMMARY,
            "imported_unit_summary.md": LOWER_SUMMARY,
            "brief.txt.md": NOTES,
        }
    )

    capsys.readouterr()
    run_url_import(configured, PAGE, fetcher=lambda url: served[url])
    assert "Already imported: Akte" in capsys.readouterr().out


TWO_NOTICES = "https://example.org/bescheide/"


def two_notices(year_2024: bytes = b"%PDF-1.4 2024") -> dict[str, Fetched]:
    html = '<html><title>Bescheide</title><a href="2023/bescheid.pdf">a</a><a href="2024/bescheid.pdf">b</a>'
    return {
        TWO_NOTICES: Fetched(
            url=TWO_NOTICES, body=html.encode(), content_type="text/html"
        ),
        TWO_NOTICES + "2023/bescheid.pdf": Fetched(
            url=TWO_NOTICES + "2023/bescheid.pdf", body=b"%PDF-1.4 2023"
        ),
        TWO_NOTICES + "2024/bescheid.pdf": Fetched(
            url=TWO_NOTICES + "2024/bescheid.pdf", body=year_2024
        ),
    }


def test_two_linked_files_of_one_name_each_have_a_digest(tmp_path, settings_for):
    """Keyed by name, the two collapsed into one entry: import-files' RC12, on a page.

    id: ADR-0005
    """
    served = two_notices()

    run_url_import(
        settings_for(tmp_path / "archive"), TWO_NOTICES, fetcher=lambda url: served[url]
    )

    unit_dir, metadata = only_unit(tmp_path / "archive")
    assert metadata["documents"] == ["bescheide.warc"]
    digests = warc_digests(unit_dir, "bescheide.warc")
    assert list(digests) == [
        TWO_NOTICES,
        TWO_NOTICES + "2023/bescheid.pdf",
        TWO_NOTICES + "2024/bescheid.pdf",
    ]
    # Each of the two files is in the identity under its own key, not one entry.
    assert metadata["message_identity"] == identity_for_documents(
        {
            "bescheide.html": digests[TWO_NOTICES],
            TWO_NOTICES + "2023/bescheid.pdf": digests[
                TWO_NOTICES + "2023/bescheid.pdf"
            ],
            TWO_NOTICES + "2024/bescheid.pdf": digests[
                TWO_NOTICES + "2024/bescheid.pdf"
            ],
        }
    )


def test_replacing_either_of_two_linked_files_of_one_name_is_a_new_unit(
    tmp_path, settings_for, capsys
):
    """id: ADR-0005"""
    configured = settings_for(tmp_path / "archive")
    first = two_notices()
    run_url_import(configured, TWO_NOTICES, fetcher=lambda url: first[url])
    replaced = two_notices(year_2024=b"%PDF-1.4 2024, berichtigt")
    capsys.readouterr()

    run_url_import(configured, TWO_NOTICES, fetcher=lambda url: replaced[url])

    assert "Already imported" not in capsys.readouterr().out
    assert len(ArchiveStorage(tmp_path / "archive").list_unit_dirs()) == 2


@pytest.mark.parametrize(
    "name",
    [
        "Unit_Summary.md",
        "UNIT_SUMMARY.md",
        "Message_Body.txt",
        "Analysis.json",
        "Scan.PDF.md",
    ],
)
def test_the_three_importers_store_one_name_alike(tmp_path, settings_for, name):
    """APFS and NTFS are case-insensitive as installed: `Unit_Summary.md`
    copied in under its own name is the file render then writes over.

    id: ADR-0005
    """
    body = b"their own file"

    mail_dir = tmp_path / "mail"
    mail_dir.mkdir()
    raw = build_eml(attachments=[Attachment(name, body)])
    mail = extract_body_and_attachments(
        email.message_from_bytes(raw), mail_dir
    ).attachments

    folder = tmp_path / "documents"
    folder.mkdir()
    (folder / name).write_bytes(body)
    run_import(settings_for(tmp_path / "files-archive"), folder)
    _, files = only_unit(tmp_path / "files-archive")

    url = f"https://example.org/{name}"
    run_url_import(
        settings_for(tmp_path / "url-archive"),
        url,
        fetcher=lambda asked: Fetched(
            url=asked, body=body, content_type="application/octet-stream"
        ),
    )
    url_dir, page = only_unit(tmp_path / "url-archive")

    assert mail == files["documents"] == [f"imported_{name}"]
    # The page's one file is a WARC named after it; the name the document is
    # identified by is the same `imported_` one, as the identity shows.
    assert page["documents"] == [Path(f"imported_{name}").with_suffix(".warc").name]
    assert page["message_identity"] == files["message_identity"]
    assert list(warc_digests(url_dir, page["documents"][0]).values()) == [
        hashlib.sha256(body).hexdigest()
    ]
