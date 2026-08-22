"""The sidecar manifest: a record of why a Markdown file exists (feature 2).

The load-bearing rule, and every test here turns on it: **only a positive,
recognised record counts as proof**. A missing manifest, a malformed one and one
written by something else are the same finding - no claim - because the
alternative is a reader treating "I found nothing" as "there is nothing", which
is how a heuristic gets promoted to a fact.
"""

from __future__ import annotations

import json

import pytest

from email_to_disk.archive.provenance import (
    GENERATOR,
    SIDECAR_MANIFEST_NAME,
    SidecarRecord,
    merged_manifest,
    read_manifest,
    recorded_sidecar,
    render_manifest,
)


def write_manifest(directory, records: dict[str, SidecarRecord]) -> None:
    (directory / SIDECAR_MANIFEST_NAME).write_text(
        render_manifest(records), encoding="utf-8"
    )


def record(**kwargs) -> SidecarRecord:
    return SidecarRecord(
        **{"source_file": "report.pdf", "extractor": "pdf", **kwargs}
    )


class TestRoundTrip:
    def test_a_written_manifest_reads_back_field_for_field(self, tmp_path):
        original = {"report.pdf.md": record(used_ocr=True, generated_at="2026-08-18T10:00:00")}
        write_manifest(tmp_path, original)

        assert read_manifest(tmp_path) == original

    def test_entries_are_sorted_so_a_rewrite_is_a_real_diff(self, tmp_path):
        text = render_manifest({"b.pdf.md": record(), "a.pdf.md": record()})
        names = list(json.loads(text)["sidecars"])

        assert names == ["a.pdf.md", "b.pdf.md"]

    def test_one_sidecar_can_be_looked_up_directly(self, tmp_path):
        write_manifest(tmp_path, {"report.pdf.md": record(used_ocr=True)})

        assert recorded_sidecar(tmp_path, "report.pdf.md").used_ocr is True
        assert recorded_sidecar(tmp_path, "never-written.md") is None


class TestNothingIsProofButARecord:
    def test_a_directory_with_no_manifest_makes_no_claim(self, tmp_path):
        assert read_manifest(tmp_path) == {}

    def test_an_unparseable_manifest_makes_no_claim(self, tmp_path):
        (tmp_path / SIDECAR_MANIFEST_NAME).write_text("{ not json", encoding="utf-8")

        assert read_manifest(tmp_path) == {}

    def test_a_manifest_written_by_something_else_makes_no_claim(self, tmp_path):
        """The same refusal the translator's front matter makes: a block we do
        not recognise is not ours, so it proves nothing about authorship."""
        (tmp_path / SIDECAR_MANIFEST_NAME).write_text(
            json.dumps({"generated_by": "some-other-tool", "sidecars": {"a.md": {}}}),
            encoding="utf-8",
        )

        assert read_manifest(tmp_path) == {}

    @pytest.mark.parametrize("entries", ["not-a-mapping", [], 7])
    def test_a_manifest_whose_entries_are_the_wrong_shape_makes_no_claim(
        self, tmp_path, entries
    ):
        (tmp_path / SIDECAR_MANIFEST_NAME).write_text(
            json.dumps({"generated_by": GENERATOR, "sidecars": entries}), encoding="utf-8"
        )

        assert read_manifest(tmp_path) == {}

    def test_one_malformed_entry_does_not_discard_the_rest(self, tmp_path):
        """A single bad row is a bad row; treating it as a corrupt manifest
        would throw away provenance for every other file in the folder."""
        (tmp_path / SIDECAR_MANIFEST_NAME).write_text(
            json.dumps(
                {
                    "generated_by": GENERATOR,
                    "sidecars": {"good.md": {"source_file": "good.pdf"}, "bad.md": "oops"},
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
        unable to answer anything about a past extraction."""
        write_manifest(tmp_path, {"old.pdf.md": record(source_file="old.pdf")})

        merged = merged_manifest(tmp_path, {"new.pdf.md": record(source_file="new.pdf")})

        assert set(merged) == {"old.pdf.md", "new.pdf.md"}

    def test_a_re_extraction_replaces_its_own_entry(self, tmp_path):
        write_manifest(tmp_path, {"report.pdf.md": record(used_ocr=True)})

        merged = merged_manifest(tmp_path, {"report.pdf.md": record(used_ocr=False)})

        assert merged["report.pdf.md"].used_ocr is False
