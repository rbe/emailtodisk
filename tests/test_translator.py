"""Translation safety, provenance, and chunk reassembly.

Everything runs against ``tmp_path`` with a stub provider: no network, no
Ollama, no real mailbox. The module's whole job is to not destroy files, so
most of these tests assert about what is still on disk afterwards.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from email_to_disk.analysis import translator
from email_to_disk.analysis.translator import (
    FAILED,
    REFUSED,
    SKIPPED,
    TRANSLATED,
    Provenance,
    TranslationError,
    build_system_prompt,
    compute_translation_budget,
    format_front_matter,
    is_translation_output,
    output_path_for,
    parse_front_matter,
    reassemble,
    refusal_reason,
    translate_files,
    translate_markdown_content,
    translate_markdown_exports,
)

SIDECAR_TEXT = "# Report\n\nExtracted by OCR over several hours. Do not lose this.\n"
LANGUAGES = ("German", "English")


# ---------------------------------------------------------------------------
# Test doubles
# ---------------------------------------------------------------------------


class FakeProvider:
    """Echoes each chunk back with a marker, so output traces to its input.

    ``fail_on`` makes ``generate`` raise for any prompt containing that
    substring, which is how a single bad file is simulated inside a batch.
    """

    is_local = True

    def __init__(self, fail_on: str | None = None, health_error: str | None = None):
        self.prompts: list[str] = []
        self.system_prompts: list[str] = []
        self.health_checks = 0
        self.fail_on = fail_on
        self.health_error = health_error

    def check_health(self) -> None:
        self.health_checks += 1
        if self.health_error:
            raise RuntimeError(self.health_error)

    def generate(self, prompt: str, system_prompt: str = "") -> str:
        self.prompts.append(prompt)
        self.system_prompts.append(system_prompt)
        if self.fail_on and self.fail_on in prompt:
            raise RuntimeError("model refused this document")
        return f"UEBERSETZT::{chunk_of(prompt)}"

    def generate_structured(
        self, prompt: str, system_prompt: str = "", schema=None
    ) -> dict:
        raise AssertionError("translation never asks for structured output")


def chunk_of(prompt: str) -> str:
    """The document part of a translation prompt (the instruction heading is first)."""
    return prompt.split("\n\n", 1)[1]


@pytest.fixture
def provider(monkeypatch) -> FakeProvider:
    """Install a stub provider in place of create_provider for the whole module."""
    fake = FakeProvider()
    monkeypatch.setattr(translator, "create_provider", lambda llm_settings: fake)
    return fake


@pytest.fixture
def use_provider(monkeypatch):
    """Install a specific stub provider (for the failure/health cases)."""

    def _install(fake: FakeProvider) -> FakeProvider:
        monkeypatch.setattr(translator, "create_provider", lambda llm_settings: fake)
        return fake

    return _install


def make_message_dir(root: Path, name: str = "2024-01-01_1000_Invoice_42") -> Path:
    """A realistic exported message folder: attachment, sidecar, body, summary."""
    folder = root / "2024-01" / name
    folder.mkdir(parents=True)
    (folder / "report.pdf").write_bytes(b"%PDF-1.4 not really a pdf")
    (folder / "report.pdf.md").write_text(SIDECAR_TEXT, encoding="utf-8")
    (folder / "message_body.txt").write_text("Please see attached.\n", encoding="utf-8")
    (folder / "unit_summary.md").write_text(
        "# Summary\n\nAn invoice arrived.\n", encoding="utf-8"
    )
    (folder / "email.eml").write_bytes(b"From: a@example.com\n\nbody")
    (root / "MASTER_TIMELINE.md").write_text(
        "# Timeline\n\n- an event\n", encoding="utf-8"
    )
    return folder


# ---------------------------------------------------------------------------
# Front matter
# ---------------------------------------------------------------------------


class TestFrontMatter:
    def test_round_trips(self):
        """id: ADR-0007"""
        provenance = Provenance(
            source_file="report.pdf.md",
            source_language="English",
            target_language="German",
            generated_at="2026-08-11T09:30:00",
        )
        assert parse_front_matter(format_front_matter(provenance)) == provenance

    def test_round_trips_with_a_colon_in_the_filename(self):
        """id: ADR-0007"""
        provenance = Provenance(
            source_file="minutes: part 2.md",
            source_language="English",
            target_language="German",
            generated_at="2026-08-11T09:30:00",
        )
        assert (
            parse_front_matter(format_front_matter(provenance)).source_file
            == "minutes: part 2.md"
        )

    def test_block_precedes_the_translated_body(self, tmp_path, provider, settings_for):
        """id: ADR-0007"""
        source = tmp_path / "notes.md"
        source.write_text("Hello.\n", encoding="utf-8")
        translate_markdown_exports(settings_for(tmp_path))

        text = (tmp_path / "notes_German.md").read_text(encoding="utf-8")
        assert text.startswith("---\n")
        provenance = parse_front_matter(text)
        assert provenance.source_file == "notes.md"
        assert provenance.source_language == "English"
        assert provenance.target_language == "German"
        assert provenance.generated_at
        assert "UEBERSETZT::Hello." in text

    @pytest.mark.parametrize(
        "text",
        [
            "",
            "# Just a document\n",
            "---\ngenerated_by: something-else\n---\n",  # another tool's block
            "---\ngenerated_by: email-to-disk.translate\n",  # unterminated
            "---\nnot a key value line\n---\n",
        ],
    )
    def test_unrecognised_blocks_are_not_ours(self, text):
        """id: ADR-0007"""
        assert parse_front_matter(text) is None

    def test_a_leading_byte_order_mark_does_not_hide_the_block(self):
        """id: ADR-0007"""
        provenance = Provenance(
            source_file="Angebot.md",
            source_language="English",
            target_language="German",
            generated_at="2026-08-11T09:30:00",
        )
        assert (
            parse_front_matter("\ufeff" + format_front_matter(provenance)) == provenance
        )


# ---------------------------------------------------------------------------
# Never translate a translation
# ---------------------------------------------------------------------------


class TestNeverTranslateATranslation:
    def test_marked_output_is_recognised_whatever_it_is_called(self, tmp_path):
        """id: ADR-0007"""
        marked = tmp_path / "Angebot_final.md"
        marked.write_text(
            format_front_matter(
                Provenance("Angebot.md", "English", "German", "2026-08-11T09:00:00")
            )
            + "Guten Tag.\n",
            encoding="utf-8",
        )
        assert is_translation_output(marked, LANGUAGES) is True

    def test_a_sidecar_is_never_mistaken_for_a_translation(self, tmp_path):
        """The Angebot_final.pdf case: a real attachment on disk wins over name shape.

        id: ADR-0007
        """
        folder = tmp_path / "msg"
        folder.mkdir()
        (folder / "Angebot.pdf").write_bytes(b"pdf")
        (folder / "Angebot.pdf.md").write_text("Offer text\n", encoding="utf-8")
        (folder / "Angebot_final.pdf").write_bytes(b"pdf")
        sidecar = folder / "Angebot_final.pdf.md"
        sidecar.write_text("Final offer text\n", encoding="utf-8")

        assert is_translation_output(sidecar, LANGUAGES) is False

    def test_rerun_with_force_does_not_retranslate_its_own_output(
        self, tmp_path, provider, settings_for
    ):
        """id: ADR-0007"""
        source = tmp_path / "notes.md"
        source.write_text("Original English text.\n", encoding="utf-8")
        translate_markdown_exports(settings_for(tmp_path))
        first = (tmp_path / "notes_German.md").read_text(encoding="utf-8")

        provider.prompts.clear()
        results = translate_files(settings_for(tmp_path, force=True))

        by_name = {r.source.name: r for r in results}
        assert by_name["notes.md"].status == TRANSLATED
        assert by_name["notes_German.md"].status == SKIPPED
        # The previous translation was never shown to the model...
        assert not any("UEBERSETZT::" in p for p in provider.prompts)
        # ...and the re-translation is of the source, not of itself.
        second = (tmp_path / "notes_German.md").read_text(encoding="utf-8")
        assert "UEBERSETZT::Original English text." in second
        assert "UEBERSETZT::UEBERSETZT::" not in second
        assert first.count("UEBERSETZT::") == second.count("UEBERSETZT::") == 1

    def test_pre_provenance_translation_is_skipped_as_input(
        self, tmp_path, provider, settings_for
    ):
        """No front matter: fall back to the conservative filename rule, not to "input".

        id: ADR-0007
        """
        (tmp_path / "legacy.md").write_text("Source text.\n", encoding="utf-8")
        legacy_translation = tmp_path / "legacy_German.md"
        legacy_translation.write_text("Alte Uebersetzung.\n", encoding="utf-8")

        results = translate_files(settings_for(tmp_path))
        by_name = {r.source.name: r for r in results}
        assert by_name["legacy_German.md"].status == SKIPPED
        assert not any("Alte Uebersetzung" in p for p in provider.prompts)

    def test_pre_provenance_translation_is_upgraded_when_forced(
        self, tmp_path, provider, settings_for
    ):
        """id: ADR-0007"""
        (tmp_path / "legacy.md").write_text("Source text.\n", encoding="utf-8")
        (tmp_path / "legacy_German.md").write_text(
            "Alte Uebersetzung.\n", encoding="utf-8"
        )

        translate_files(settings_for(tmp_path, force=True))
        rewritten = (tmp_path / "legacy_German.md").read_text(encoding="utf-8")
        assert parse_front_matter(rewritten) is not None
        assert "UEBERSETZT::Source text." in rewritten

    @pytest.mark.parametrize("force", [False, True])
    def test_an_explicit_file_list_pointed_at_our_own_output_is_skipped(
        self, tmp_path, provider, settings_for, force
    ):
        """`--files notes_German.md` is the other way in, and --force does not open it.

        id: ADR-0007
        """
        (tmp_path / "notes.md").write_text("Original English text.\n", encoding="utf-8")
        translate_markdown_exports(settings_for(tmp_path))
        output = tmp_path / "notes_German.md"
        before = output.read_bytes()

        provider.prompts.clear()
        results = translate_files(
            settings_for(tmp_path, files=(str(output),), force=force)
        )

        assert [r.status for r in results] == [SKIPPED]
        assert provider.prompts == []
        assert not (tmp_path / "notes_German_German.md").exists()
        assert output.read_bytes() == before

    def test_a_directory_of_only_translations_translates_nothing(
        self, tmp_path, provider, settings_for
    ):
        """id: ADR-0007"""
        marked = tmp_path / "Angebot_final.md"
        marked.write_text(
            format_front_matter(
                Provenance("Angebot.md", "English", "German", "2026-08-11T09:00:00")
            )
            + "Guten Tag.\n",
            encoding="utf-8",
        )
        before = marked.read_bytes()

        results = translate_files(settings_for(tmp_path, force=True))

        assert [r.status for r in results] == [SKIPPED]
        assert provider.prompts == []
        assert {p.name for p in tmp_path.iterdir()} == {"Angebot_final.md"}
        assert marked.read_bytes() == before

    def test_a_byte_order_mark_does_not_turn_output_back_into_a_source(
        self, tmp_path, provider, settings_for
    ):
        """A BOM before the fence hid the block, and this name does not look like ours.

        id: ADR-0007
        """
        marked = tmp_path / "Angebot_final.md"
        marked.write_bytes(
            b"\xef\xbb\xbf"
            + format_front_matter(
                Provenance("Angebot.md", "English", "German", "2026-08-11T09:00:00")
            ).encode("utf-8")
            + b"Guten Tag.\n"
        )
        before = marked.read_bytes()

        assert is_translation_output(marked, LANGUAGES) is True

        results = translate_files(settings_for(tmp_path, force=True))

        assert [r.status for r in results] == [SKIPPED]
        assert not (tmp_path / "Angebot_final_German.md").exists()
        assert marked.read_bytes() == before
        assert provider.prompts == []

    def test_a_legacy_summarys_translation_is_not_translated_again(
        self, tmp_path, provider, settings_for
    ):
        """`summary_German.md` matches the `summary_` analysis prefix; the language wins.

        id: ADR-0007
        """
        (tmp_path / "summary.md").write_text("An English summary.\n", encoding="utf-8")
        translation = tmp_path / "summary_German.md"
        translation.write_text("Alte Uebersetzung.\n", encoding="utf-8")

        results = translate_files(settings_for(tmp_path, force=True))
        by_name = {r.source.name: r.status for r in results}

        assert by_name == {"summary.md": TRANSLATED, "summary_German.md": SKIPPED}
        assert not (tmp_path / "summary_German_German.md").exists()
        assert not any("Alte Uebersetzung" in p for p in provider.prompts)

        rewritten = translation.read_text(encoding="utf-8")
        assert "UEBERSETZT::An English summary." in rewritten
        assert "Alte Uebersetzung" not in rewritten

    def test_a_dated_legacy_summary_stays_a_source(self, tmp_path):
        """id: ADR-0007"""
        dated = tmp_path / "summary_2024.md"
        dated.write_text("# What happened in 2024\n", encoding="utf-8")
        assert is_translation_output(dated, LANGUAGES) is False

    def test_an_attachment_sidecar_wins_over_the_language_suffix(
        self, tmp_path, provider, settings_for
    ):
        """`report_German.pdf` + `report_German.md` is extracted text, not a translation.

        id: ADR-0007
        """
        folder = tmp_path / "msg"
        folder.mkdir()
        (folder / "report_German.pdf").write_bytes(b"pdf")
        sidecar = folder / "report_German.md"
        sidecar.write_text(SIDECAR_TEXT, encoding="utf-8")

        assert is_translation_output(sidecar, LANGUAGES) is False

        results = translate_files(settings_for(tmp_path))

        assert [r.status for r in results] == [TRANSLATED]
        assert sidecar.read_text(encoding="utf-8") == SIDECAR_TEXT
        assert "UEBERSETZT::" in (folder / "report_German_German.md").read_text(
            encoding="utf-8"
        )

    def test_a_doubly_suffixed_name_is_recognised_without_provenance(self, tmp_path):
        """id: ADR-0007"""
        nested = tmp_path / "notes_German_German.md"
        nested.write_text("Keine Provenienz.\n", encoding="utf-8")
        assert is_translation_output(nested, LANGUAGES) is True

    def test_a_superseded_legacy_sidecar_is_still_a_source(
        self, tmp_path, provider, settings_for
    ):
        """Analysis drops leftover ``letter.md`` as a duplicate; translation still reads it.

        Both names are extracted text. The old filename fallback inherited
        ``is_generated_markdown``'s superseded-sidecar verdict and skipped the
        leftover as if it were already a translation. A sidecar is a source.

        id: ADR-0007
        """
        folder = tmp_path / "msg"
        folder.mkdir()
        (folder / "letter.docx").write_bytes(b"docx")
        (folder / "letter.docx.md").write_text("New extraction.\n", encoding="utf-8")
        leftover = folder / "letter.md"
        leftover.write_text("Old extraction.\n", encoding="utf-8")

        assert is_translation_output(leftover, LANGUAGES) is False

        results = translate_files(settings_for(tmp_path))
        by_name = {r.source.name: r.status for r in results}

        assert by_name["letter.md"] == TRANSLATED
        assert by_name["letter.docx.md"] == TRANSLATED
        assert leftover.read_text(encoding="utf-8") == "Old extraction.\n"
        assert (folder / "letter_German.md").is_file()
        assert (folder / "letter.docx_German.md").is_file()


# ---------------------------------------------------------------------------
# Never destroy input
# ---------------------------------------------------------------------------


class TestNeverDestroyInput:
    def test_sidecar_is_a_source_but_output_goes_to_a_new_file(
        self, tmp_path, provider, settings_for
    ):
        """id: ADR-0007"""
        folder = make_message_dir(tmp_path)
        translate_markdown_exports(settings_for(tmp_path))

        assert (folder / "report.pdf.md").read_text(encoding="utf-8") == SIDECAR_TEXT
        translated = folder / "report.pdf_German.md"
        assert translated.is_file()
        assert "UEBERSETZT::" in translated.read_text(encoding="utf-8")

    def test_pipeline_artifacts_are_never_written_to(
        self, tmp_path, provider, settings_for
    ):
        """id: ADR-0007"""
        folder = make_message_dir(tmp_path)
        before = {
            path: path.read_bytes()
            for path in (
                folder / "report.pdf",
                folder / "report.pdf.md",
                folder / "message_body.txt",
                folder / "email.eml",
                folder / "unit_summary.md",
                tmp_path / "MASTER_TIMELINE.md",
            )
        }

        translate_files(settings_for(tmp_path, force=True))

        for path, content in before.items():
            assert path.read_bytes() == content, f"{path.name} was modified"

    def test_output_colliding_with_a_legacy_sidecar_is_refused(
        self, tmp_path, provider, settings_for
    ):
        """``report.md`` -> ``report_German.md`` collides with a second attachment's sidecar.

        id: ADR-0007
        """
        folder = tmp_path / "msg"
        folder.mkdir()
        (folder / "report.pdf").write_bytes(b"pdf")
        (folder / "report.md").write_text("English report.\n", encoding="utf-8")
        (folder / "report_German.pdf").write_bytes(b"pdf")
        victim = folder / "report_German.md"
        victim.write_text(SIDECAR_TEXT, encoding="utf-8")

        results = translate_files(settings_for(tmp_path, force=True))
        by_name = {r.source.name: r for r in results}

        assert by_name["report.md"].status == REFUSED
        assert victim.read_text(encoding="utf-8") == SIDECAR_TEXT

    @pytest.mark.parametrize(
        "name",
        [
            "unit_summary.md",
            # The name render wrote before feature 29. Still refused: a
            # leftover in an existing archive is still another stage's output.
            "email_summary.md",
            "MASTER_TIMELINE.md",
            "summary.md",
            "summary_2024.md",
        ],
    )
    def test_analysis_output_is_never_a_write_target(self, tmp_path, name):
        """id: ADR-0007"""
        target = tmp_path / name
        target.write_text("# Generated by another stage\n", encoding="utf-8")
        assert refusal_reason(target, LANGUAGES) is not None

    def test_a_legacy_summarys_translation_may_still_be_rewritten(self, tmp_path):
        """The write side of the `summary_` overlap: refusing it was a stuck state.

        id: ADR-0007
        """
        target = tmp_path / "summary_German.md"
        target.write_text("Alte Uebersetzung.\n", encoding="utf-8")
        assert refusal_reason(target, LANGUAGES) is None

    def test_a_file_of_unknown_authorship_is_refused(self, tmp_path):
        """id: ADR-0007"""
        stranger = tmp_path / "handwritten.md"
        stranger.write_text("Something a person wrote.\n", encoding="utf-8")
        assert refusal_reason(stranger, LANGUAGES) is not None

    def test_a_missing_output_is_free_to_write(self, tmp_path):
        """id: ADR-0007"""
        assert refusal_reason(tmp_path / "nothing_here.md", LANGUAGES) is None

    def test_non_markdown_files_are_never_selected(
        self, tmp_path, provider, settings_for
    ):
        """id: ADR-0007"""
        folder = make_message_dir(tmp_path)
        settings = settings_for(
            tmp_path,
            files=(
                str(folder / "message_body.txt"),
                str(folder / "email.eml"),
                str(folder / "report.pdf"),
                str(folder / "does_not_exist.md"),
            ),
        )
        assert translate_files(settings) == []
        assert provider.prompts == []


class TestInplaceIsGone:
    def test_inplace_cannot_destroy_an_extracted_sidecar(
        self, tmp_path, provider, settings_for
    ):
        """id: ADR-0007"""
        folder = make_message_dir(tmp_path)
        sidecar = folder / "report.pdf.md"

        translate_files(settings_for(tmp_path, inplace=True, force=True))

        assert sidecar.read_text(encoding="utf-8") == SIDECAR_TEXT
        assert (folder / "report.pdf_German.md").is_file()

    def test_inplace_says_so(self, tmp_path, provider, settings_for, capsys):
        """id: ADR-0007"""
        (tmp_path / "notes.md").write_text("Hello.\n", encoding="utf-8")
        translate_files(settings_for(tmp_path, inplace=True))
        assert "--inplace is no longer supported" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# Chunking
# ---------------------------------------------------------------------------


def make_long_document(paragraphs: int = 120) -> str:
    """A document whose paragraphs are individually identifiable and ordered."""
    return "\n\n".join(
        f"MARKER-{i:04d} Dies ist ein Absatz mit genug Text, um das Budget zu fuellen. "
        f"Er enthaelt mehrere Saetze. Der zweite Satz ist ebenfalls vorhanden."
        for i in range(1, paragraphs + 1)
    )


class TestChunking:
    def test_short_document_is_one_call(self, tmp_path, provider, settings_for):
        """id: ADR-0007"""
        (tmp_path / "short.md").write_text(
            "A single short paragraph.\n", encoding="utf-8"
        )
        translate_markdown_exports(settings_for(tmp_path))
        assert len(provider.prompts) == 1

    def test_long_document_is_chunked_and_fully_reassembled_in_order(
        self, tmp_path, provider, settings_for
    ):
        """id: ADR-0007"""
        document = make_long_document()
        (tmp_path / "long.md").write_text(document, encoding="utf-8")

        translate_markdown_exports(settings_for(tmp_path, **{"llm.num_ctx": 2048}))

        assert len(provider.prompts) > 1, "document should have exceeded one chunk"
        output = (tmp_path / "long_German.md").read_text(encoding="utf-8")

        positions = [output.find(f"MARKER-{i:04d}") for i in range(1, 121)]
        assert all(p != -1 for p in positions), (
            "every paragraph must survive translation"
        )
        assert positions == sorted(positions), "chunks must be reassembled in order"
        assert output.count("UEBERSETZT::") == len(provider.prompts)

    def test_every_chunk_is_within_the_computed_budget(
        self, tmp_path, provider, settings_for
    ):
        """id: ADR-0007"""
        (tmp_path / "long.md").write_text(make_long_document(), encoding="utf-8")
        num_ctx = 2048
        translate_markdown_exports(settings_for(tmp_path, **{"llm.num_ctx": num_ctx}))

        budget_chars = (
            compute_translation_budget(
                build_system_prompt("English", "German"), num_ctx
            )
            * 4
        )
        for prompt in provider.prompts:
            assert len(chunk_of(prompt)) <= budget_chars

    def test_response_reserve_leaves_room_for_an_answer_as_long_as_the_input(self):
        """id: ADR-0007"""
        num_ctx = 16384
        budget = compute_translation_budget(
            build_system_prompt("English", "German"), num_ctx
        )
        assert budget * (1 + translator.RESPONSE_EXPANSION) <= num_ctx

    def test_chunk_prompts_announce_their_position(
        self, tmp_path, provider, settings_for
    ):
        """id: ADR-0007"""
        (tmp_path / "long.md").write_text(make_long_document(), encoding="utf-8")
        translate_markdown_exports(settings_for(tmp_path, **{"llm.num_ctx": 2048}))
        total = len(provider.prompts)
        for index, prompt in enumerate(provider.prompts, 1):
            assert f"PART {index} OF {total}" in prompt

    def test_reassembly_rejects_a_dropped_chunk(self):
        """id: ADR-0007"""
        with pytest.raises(TranslationError, match="accounts for 2 of 3"):
            reassemble(["one", "two"], 3)

    def test_reassembly_rejects_an_empty_chunk(self):
        """id: ADR-0007"""
        with pytest.raises(TranslationError, match="chunk\\(s\\) 2 of 3"):
            reassemble(["one", "   ", "three"], 3)

    def test_a_lost_chunk_leaves_no_partial_file(
        self, tmp_path, use_provider, settings_for
    ):
        """id: ADR-0007"""

        class HalfSilentProvider(FakeProvider):
            def generate(self, prompt: str, system_prompt: str = "") -> str:
                self.prompts.append(prompt)
                return (
                    "" if len(self.prompts) == 2 else f"UEBERSETZT::{chunk_of(prompt)}"
                )

        use_provider(HalfSilentProvider())
        (tmp_path / "long.md").write_text(make_long_document(), encoding="utf-8")

        results = translate_files(settings_for(tmp_path, **{"llm.num_ctx": 2048}))
        assert results[0].status == FAILED
        assert not (tmp_path / "long_German.md").exists()

    def test_content_helper_translates_every_chunk(self, provider):
        """id: ADR-0007"""
        document = make_long_document()
        translated = translate_markdown_content(
            provider, document, from_lang="English", to_lang="German", num_ctx=2048
        )
        assert len(provider.prompts) > 1
        assert translated.count("UEBERSETZT::") == len(provider.prompts)


# ---------------------------------------------------------------------------
# Batch behaviour
# ---------------------------------------------------------------------------


class TestBatch:
    def test_rerunning_is_idempotent(self, tmp_path, provider, settings_for):
        """id: ADR-0007"""
        make_message_dir(tmp_path)
        (tmp_path / "notes.md").write_text("Hello.\n", encoding="utf-8")

        first = translate_markdown_exports(settings_for(tmp_path))
        assert first > 0
        snapshot = {
            path: path.read_bytes()
            for path in sorted(tmp_path.rglob("*"))
            if path.is_file()
        }
        calls = len(provider.prompts)

        second = translate_markdown_exports(settings_for(tmp_path))

        assert second == 0
        assert len(provider.prompts) == calls, "no model call on an unchanged mailbox"
        assert {
            path: path.read_bytes()
            for path in sorted(tmp_path.rglob("*"))
            if path.is_file()
        } == snapshot

    def test_rerunning_an_explicit_file_list_is_idempotent(
        self, tmp_path, provider, settings_for
    ):
        """The traversal case above, for the `--files` path that does not filter.

        id: ADR-0007
        """
        (tmp_path / "notes.md").write_text("Hello.\n", encoding="utf-8")
        files = (str(tmp_path / "notes.md"),)

        assert translate_markdown_exports(settings_for(tmp_path, files=files)) == 1
        snapshot = {
            path: path.read_bytes()
            for path in sorted(tmp_path.rglob("*"))
            if path.is_file()
        }
        calls = len(provider.prompts)

        assert translate_markdown_exports(settings_for(tmp_path, files=files)) == 0

        assert len(provider.prompts) == calls, "no model call on an unchanged file list"
        assert {
            path: path.read_bytes()
            for path in sorted(tmp_path.rglob("*"))
            if path.is_file()
        } == snapshot

    def test_one_provider_failure_does_not_abort_the_batch(
        self, tmp_path, use_provider, settings_for
    ):
        """id: ADR-0007"""
        use_provider(FakeProvider(fail_on="POISON"))
        (tmp_path / "a.md").write_text("First document.\n", encoding="utf-8")
        (tmp_path / "b.md").write_text("POISON second document.\n", encoding="utf-8")
        (tmp_path / "c.md").write_text("Third document.\n", encoding="utf-8")

        results = translate_files(settings_for(tmp_path))
        by_name = {r.source.name: r.status for r in results}

        assert by_name == {"a.md": TRANSLATED, "b.md": FAILED, "c.md": TRANSLATED}
        assert (tmp_path / "a_German.md").is_file()
        assert not (tmp_path / "b_German.md").exists()
        assert (tmp_path / "c_German.md").is_file()

    def test_failed_file_keeps_its_previous_translation(
        self, tmp_path, use_provider, settings_for
    ):
        """id: ADR-0007"""
        use_provider(FakeProvider())
        (tmp_path / "b.md").write_text("POISON document.\n", encoding="utf-8")
        translate_markdown_exports(settings_for(tmp_path))
        previous = (tmp_path / "b_German.md").read_text(encoding="utf-8")

        use_provider(FakeProvider(fail_on="POISON"))
        translate_files(settings_for(tmp_path, force=True))

        assert (tmp_path / "b_German.md").read_text(encoding="utf-8") == previous

    def test_preflight_failure_aborts_before_any_file(
        self, tmp_path, use_provider, settings_for
    ):
        """id: ADR-0007"""
        use_provider(FakeProvider(health_error="Model 'typo:12b' not found"))
        (tmp_path / "notes.md").write_text("Hello.\n", encoding="utf-8")

        assert translate_files(settings_for(tmp_path)) == []
        assert not (tmp_path / "notes_German.md").exists()

    def test_empty_source_is_skipped(self, tmp_path, provider, settings_for):
        """id: ADR-0007"""
        (tmp_path / "blank.md").write_text("   \n", encoding="utf-8")
        results = translate_files(settings_for(tmp_path))
        assert results[0].status == SKIPPED
        assert provider.prompts == []

    def test_selection_patterns_are_respected(self, tmp_path, provider, settings_for):
        """id: ADR-0007"""
        (tmp_path / "notes.md").write_text("Notes.\n", encoding="utf-8")
        (tmp_path / "invoice.md").write_text("Invoice.\n", encoding="utf-8")

        translate_files(settings_for(tmp_path, patterns=("invoice*.md",)))

        assert (tmp_path / "invoice_German.md").is_file()
        assert not (tmp_path / "notes_German.md").exists()

    def test_exclude_patterns_are_respected(self, tmp_path, provider, settings_for):
        """id: ADR-0007"""
        (tmp_path / "notes.md").write_text("Notes.\n", encoding="utf-8")
        (tmp_path / "invoice.md").write_text("Invoice.\n", encoding="utf-8")

        translate_files(settings_for(tmp_path, exclude_patterns=("invoice*.md",)))

        assert (tmp_path / "notes_German.md").is_file()
        assert not (tmp_path / "invoice_German.md").exists()

    def test_configured_languages_drive_naming_and_prompt(
        self, tmp_path, provider, settings_for
    ):
        """id: ADR-0007"""
        (tmp_path / "notes.md").write_text("Bonjour.\n", encoding="utf-8")
        settings = settings_for(
            tmp_path,
            **{
                "translation.source_language": "French",
                "translation.target_language": "Italian",
            },
        )
        translate_markdown_exports(settings)

        assert (tmp_path / "notes_Italian.md").is_file()
        assert "FRENCH TO ITALIAN" in provider.prompts[0]
        assert "French to Italian" in provider.system_prompts[0]

    def test_explicit_files_are_translated(self, tmp_path, provider, settings_for):
        """id: ADR-0007"""
        folder = make_message_dir(tmp_path)
        settings = settings_for(tmp_path, files=(str(folder / "unit_summary.md"),))

        assert translate_markdown_exports(settings) == 1
        assert (folder / "unit_summary_German.md").is_file()
        assert (folder / "report.pdf_German.md").exists() is False

    def test_output_path_appends_the_language(self):
        """id: ADR-0007"""
        assert (
            output_path_for(Path("/m/report.pdf.md"), "German").name
            == "report.pdf_German.md"
        )
        assert (
            output_path_for(Path("/m/notes.md"), "Italian").name == "notes_Italian.md"
        )
