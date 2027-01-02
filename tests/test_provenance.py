"""The sidecar manifest: a record of why a Markdown file exists (feature 2).

The load-bearing rule, and every test here turns on it: **only a positive,
recognised record counts as proof**. A missing manifest, a malformed one and one
written by something else are the same finding - no claim - because the
alternative is a reader treating "I found nothing" as "there is nothing", which
is how a heuristic gets promoted to a fact.
"""

from __future__ import annotations

import json
import unicodedata

import pytest

from argos.archive.provenance import (
    GENERATOR,
    SIDECAR_MANIFEST_NAME,
    SidecarRecord,
    manifests_read_once,
    merged_manifest,
    read_manifest,
    recorded_sidecar,
    render_manifest,
    written_sidecars,
)


def write_manifest(directory, records: dict[str, SidecarRecord]) -> None:
    (directory / SIDECAR_MANIFEST_NAME).write_text(
        render_manifest(records), encoding="utf-8"
    )


def record(**kwargs) -> SidecarRecord:
    return SidecarRecord(**{"source_file": "report.pdf", "extractor": "pdf", **kwargs})


# One visible name, two byte sequences. Built rather than typed, so whatever
# normalisation this file is saved in cannot make the pair equal.
NFC_SIDECAR = unicodedata.normalize("NFC", "Café.pdf.md")
NFD_SIDECAR = unicodedata.normalize("NFD", "Café.pdf.md")


class TestRoundTrip:
    def test_a_written_manifest_reads_back_field_for_field(self, tmp_path):
        """id: ADR-0012"""
        original = {
            "report.pdf.md": record(used_ocr=True, generated_at="2026-08-18T10:00:00")
        }
        write_manifest(tmp_path, original)

        assert read_manifest(tmp_path) == original

    def test_entries_are_sorted_so_a_rewrite_is_a_real_diff(self, tmp_path):
        """id: ADR-0012"""
        text = render_manifest({"b.pdf.md": record(), "a.pdf.md": record()})
        names = list(json.loads(text)["sidecars"])

        assert names == ["a.pdf.md", "b.pdf.md"]

    def test_one_sidecar_can_be_looked_up_directly(self, tmp_path):
        """id: ADR-0012"""
        write_manifest(tmp_path, {"report.pdf.md": record(used_ocr=True)})

        assert recorded_sidecar(tmp_path, "report.pdf.md").used_ocr is True
        assert recorded_sidecar(tmp_path, "never-written.md") is None

    def test_the_fields_that_replaced_the_retired_history_round_trip(self, tmp_path):
        """`status`, `error_message` and `page_count` are what
        conversion_history.json held that nothing else did (bug 52).

        id: ADR-0012
        """
        original = {
            "scan.pdf.md": record(status="converted", page_count=4),
            "broken.pdf.md": record(
                source_file="broken.pdf",
                status="failed",
                error_message="OCR Error: boom",
            ),
        }
        write_manifest(tmp_path, original)

        assert read_manifest(tmp_path) == original

    def test_a_manifest_written_before_those_fields_still_reads(self, tmp_path):
        """Defaults, not a version bump: an archive converted last month has
        rows with three keys missing, and they must read as "not recorded".

        id: ADR-0012
        """
        (tmp_path / SIDECAR_MANIFEST_NAME).write_text(
            json.dumps(
                {
                    "generated_by": GENERATOR,
                    "manifest_version": 1,
                    "sidecars": {
                        "report.pdf.md": {
                            "source_file": "report.pdf",
                            "extractor": "pdf",
                            "used_ocr": True,
                            "generated_at": "2026-08-18T10:00:00",
                        }
                    },
                }
            ),
            encoding="utf-8",
        )

        recorded = read_manifest(tmp_path)["report.pdf.md"]

        assert recorded.used_ocr is True
        assert recorded.status == ""
        assert recorded.error_message == ""
        assert recorded.page_count is None

    @pytest.mark.parametrize("pages", ["4", True, None, [4]])
    def test_a_page_count_that_is_not_a_measurement_reads_as_absent(
        self, tmp_path, pages
    ):
        """`isinstance(True, int)` is why the bool is in this list.

        id: ADR-0012
        """
        (tmp_path / SIDECAR_MANIFEST_NAME).write_text(
            json.dumps(
                {
                    "generated_by": GENERATOR,
                    "sidecars": {
                        "report.pdf.md": {"source_file": "r.pdf", "page_count": pages}
                    },
                }
            ),
            encoding="utf-8",
        )

        assert read_manifest(tmp_path)["report.pdf.md"].page_count is None


class TestNothingIsProofButARecord:
    def test_a_directory_with_no_manifest_makes_no_claim(self, tmp_path):
        """id: ADR-0012"""
        assert read_manifest(tmp_path) == {}

    def test_an_unparseable_manifest_makes_no_claim(self, tmp_path):
        """id: ADR-0012"""
        (tmp_path / SIDECAR_MANIFEST_NAME).write_text("{ not json", encoding="utf-8")

        assert read_manifest(tmp_path) == {}

    def test_a_manifest_written_by_something_else_makes_no_claim(self, tmp_path):
        """The same refusal the translator's front matter makes: a block we do
        not recognise is not ours, so it proves nothing about authorship.

        id: ADR-0012
        """
        (tmp_path / SIDECAR_MANIFEST_NAME).write_text(
            json.dumps({"generated_by": "some-other-tool", "sidecars": {"a.md": {}}}),
            encoding="utf-8",
        )

        assert read_manifest(tmp_path) == {}

    def test_a_manifest_with_the_former_program_name_is_still_ours(self, tmp_path):
        """An archive from before 0.18.0 keeps the record of its sidecars.

        id: ADR-0012
        """
        (tmp_path / SIDECAR_MANIFEST_NAME).write_text(
            json.dumps(
                {
                    "generated_by": "email-to-disk.convert",
                    "sidecars": {"a.md": {"source_file": "a.pdf"}},
                }
            ),
            encoding="utf-8",
        )

        assert set(read_manifest(tmp_path)) == {"a.md"}

    @pytest.mark.parametrize("entries", ["not-a-mapping", [], 7])
    def test_a_manifest_whose_entries_are_the_wrong_shape_makes_no_claim(
        self, tmp_path, entries
    ):
        """id: ADR-0012"""
        (tmp_path / SIDECAR_MANIFEST_NAME).write_text(
            json.dumps({"generated_by": GENERATOR, "sidecars": entries}),
            encoding="utf-8",
        )

        assert read_manifest(tmp_path) == {}

    def test_one_malformed_entry_does_not_discard_the_rest(self, tmp_path):
        """A single bad row is a bad row; treating it as a corrupt manifest
        would throw away provenance for every other file in the folder.

        id: ADR-0012
        """
        (tmp_path / SIDECAR_MANIFEST_NAME).write_text(
            json.dumps(
                {
                    "generated_by": GENERATOR,
                    "sidecars": {
                        "good.md": {"source_file": "good.pdf"},
                        "bad.md": "oops",
                    },
                }
            ),
            encoding="utf-8",
        )

        assert set(read_manifest(tmp_path)) == {"good.md"}


class TestMerging:
    def test_a_later_run_does_not_erase_what_it_did_not_touch(self, tmp_path):
        """A run converts what it was asked to convert. Replacing the manifest
        wholesale would lose provenance every time someone converted one file -
        the "rebuilt from scratch" property that makes conversion_history.json
        unable to answer anything about a past extraction.

        id: ADR-0012
        """
        write_manifest(tmp_path, {"old.pdf.md": record(source_file="old.pdf")})

        merged = merged_manifest(
            tmp_path, {"new.pdf.md": record(source_file="new.pdf")}
        )

        assert set(merged) == {"old.pdf.md", "new.pdf.md"}

    def test_a_re_extraction_replaces_its_own_entry(self, tmp_path):
        """id: ADR-0012"""
        write_manifest(tmp_path, {"report.pdf.md": record(used_ocr=True)})

        merged = merged_manifest(tmp_path, {"report.pdf.md": record(used_ocr=False)})

        assert merged["report.pdf.md"].used_ocr is False

    def test_a_later_success_merges_over_the_failure_it_left(self, tmp_path):
        """Which is how a fixed failure stops being reported.

        id: ADR-0012
        """
        write_manifest(
            tmp_path, {"report.pdf.md": record(status="failed", error_message="boom")}
        )

        merged = merged_manifest(
            tmp_path, {"report.pdf.md": record(status="converted")}
        )

        assert merged["report.pdf.md"].status == "converted"
        assert merged["report.pdf.md"].error_message == ""

    def test_two_writers_from_one_snapshot_keep_only_the_later_row(self, tmp_path):
        """Characterisation, not an endorsement. ``merged_manifest`` is a
        read-modify-write with no lock, so two `convert` *processes* over one
        directory each merge onto the snapshot they read and the last writer
        drops the other's new row. In-process this cannot happen - the driver
        collects worker results and writes each directory's manifest once, after
        the pool - and a lock is a larger change than the leftover it closes, so
        the loss is pinned here rather than forgotten.

        id: ADR-0012
        """
        write_manifest(tmp_path, {"a.pdf.md": record(source_file="a.pdf")})

        first = merged_manifest(tmp_path, {"c.pdf.md": record(source_file="c.pdf")})
        second = merged_manifest(tmp_path, {"d.pdf.md": record(source_file="d.pdf")})
        write_manifest(tmp_path, first)
        write_manifest(tmp_path, second)

        assert set(read_manifest(tmp_path)) == {"a.pdf.md", "d.pdf.md"}


class TestOnlyAWrittenFileIsAClaim:
    """``written_sidecars`` is what every classifier goes through, and it is
    narrower than the manifest in exactly two ways."""

    def test_a_recorded_sidecar_that_is_there_is_a_claim(self, tmp_path):
        """id: ADR-0012"""
        (tmp_path / "report.pdf.md").write_text("extracted text", encoding="utf-8")
        write_manifest(tmp_path, {"report.pdf.md": record(status="converted")})

        assert set(written_sidecars(tmp_path)) == {"report.pdf.md"}

    def test_a_failed_attempt_is_not_a_claim(self, tmp_path):
        """It is keyed by the name the attempt *meant* to write. Nothing was
        written under it, and the failure may be that the name was already the
        user's own document - the false row that once let `--force` drop it.

        id: ADR-0012
        """
        (tmp_path / "report.pdf.md").write_text(
            "the user's own notes", encoding="utf-8"
        )
        write_manifest(
            tmp_path,
            {
                "report.pdf.md": record(
                    status="failed", error_message="refused: recorded document"
                )
            },
        )

        assert written_sidecars(tmp_path) == {}
        assert "report.pdf.md" in read_manifest(tmp_path), (
            "the reason is still recorded"
        )

    def test_a_record_of_a_file_that_is_not_there_is_not_a_claim(self, tmp_path):
        """id: ADR-0012"""
        write_manifest(tmp_path, {"deleted.pdf.md": record(status="converted")})

        assert written_sidecars(tmp_path) == {}

    def test_a_decomposed_key_still_claims_the_composed_file(self, tmp_path):
        """The file is written under one spelling and recorded under the other,
        which on APFS is the same directory entry and two different strings. The
        record has to survive the round trip, so the manifest is normalised to
        NFC on read (bug 64).

        id: ADR-0012
        """
        (tmp_path / NFC_SIDECAR).write_text("extracted text", encoding="utf-8")
        (tmp_path / SIDECAR_MANIFEST_NAME).write_text(
            json.dumps(
                {
                    "generated_by": GENERATOR,
                    "sidecars": {
                        NFD_SIDECAR: {"source_file": "Café.pdf", "used_ocr": True}
                    },
                }
            ),
            encoding="utf-8",
        )

        assert set(read_manifest(tmp_path)) == {NFC_SIDECAR}
        assert set(written_sidecars(tmp_path)) == {NFC_SIDECAR}
        assert written_sidecars(tmp_path)[NFC_SIDECAR].used_ocr is True

    def test_an_older_record_with_no_status_is_still_a_claim(self, tmp_path):
        """An empty status means the field did not exist when it was written.
        Reading that as a failure would drop provenance for every sidecar
        recorded before bug 52's fields were added.

        id: ADR-0012
        """
        (tmp_path / "report.pdf.md").write_text("extracted text", encoding="utf-8")
        write_manifest(tmp_path, {"report.pdf.md": record()})

        assert set(written_sidecars(tmp_path)) == {"report.pdf.md"}


class TestReadOnce:
    def test_inside_the_block_a_directory_is_parsed_once(self, tmp_path):
        """id: ADR-0012"""
        write_manifest(tmp_path, {"report.pdf.md": record()})
        with manifests_read_once():
            first = read_manifest(tmp_path)
            write_manifest(tmp_path, {"other.pdf.md": record()})
            assert read_manifest(tmp_path) == first

        assert list(read_manifest(tmp_path)) == ["other.pdf.md"]

    def test_a_caller_that_changes_its_reading_changes_no_other(self, tmp_path):
        """id: ADR-0012"""
        write_manifest(tmp_path, {"report.pdf.md": record()})
        with manifests_read_once():
            read_manifest(tmp_path).clear()
            assert list(read_manifest(tmp_path)) == ["report.pdf.md"]
