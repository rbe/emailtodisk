"""Analyzer strategies, chunked extraction, merging, and context loading.

Every test here mocks the provider. Nothing contacts Ollama or the network,
and nothing is written outside tmp_path.
"""

from __future__ import annotations

from pathlib import Path
import re

import pytest

from email_to_disk.analysis import store
from email_to_disk.analysis.analyzers import (
    ANALYZER_REGISTRY,
    ProseAnalyzer,
    StructuredAnalyzer,
    UnknownAnalyzerError,
    get_analyzer,
)
from email_to_disk.analysis.analyzers.prose import (
    build_analysis_prompt,
    get_system_prompt,
)
from email_to_disk.analysis.analyzers.structured import (
    ChunkRecords,
    count_unspecified_other,
    merge_results,
    parse_extraction,
)
from email_to_disk.analysis.pipeline import process_mailbox_timeline
from email_to_disk.analysis.extraction_schema import (
    ANALYSIS_JSON_SCHEMA,
    validate_against_schema,
)
from email_to_disk.analysis.schema import (
    UNSPECIFIED_SUBTYPE,
    EventKind,
)
from email_to_disk.analysis.serde import analysis_to_dict
from email_to_disk.analysis.verify import verify_analysis
from email_to_disk.archive.storage import (
    UNIT_METADATA_FILENAME,
    ArchiveStorage,
    is_generated_markdown,
)
from tests.fixtures import MailboxSpec, build_mailbox, make_large_document_text

MARKER_RE = re.compile(r"MARKER-\d{4}")


# ---------------------------------------------------------------------------
# Test doubles
# ---------------------------------------------------------------------------


class FakeProvider:
    """Records every call. ``generate_structured`` is driven by a callable."""

    is_local = True

    def __init__(self, text: str = "", structured=None):
        self.text = text
        self._structured = structured or (lambda prompt: {})
        self.prompts: list[str] = []
        self.structured_prompts: list[str] = []
        self.schemas: list[dict | None] = []
        self.health_checks = 0

    def check_health(self) -> None:
        self.health_checks += 1

    def generate(self, prompt: str, system_prompt: str = "") -> str:
        self.prompts.append(prompt)
        return self.text

    def generate_structured(
        self, prompt: str, system_prompt: str = "", schema=None
    ) -> dict:
        self.structured_prompts.append(prompt)
        self.schemas.append(schema)
        return self._structured(prompt)


def marker_echo(prompt: str) -> dict:
    """Emit one event per MARKER-nnnn present in the prompt, quoting it verbatim.

    Stands in for a well-behaved model: it only reports what it was actually
    shown, so whatever it returns is exactly what survived chunking.
    """
    markers = sorted(set(MARKER_RE.findall(prompt)))
    return {
        "language": "German",
        "gist": "Ein umfangreiches Dokument.",
        "participants": [],
        "events": [
            {
                "date": "2024-01-25",
                "precision": "day",
                "kind": "statement",
                "subtype": "",
                "description": f"Dokument nennt {marker}",
                "actors": ["Anna"],
                "source": {"file": "wrong-file-on-purpose.md", "quote": marker},
                "confidence": 0.8,
            }
            for marker in markers
        ],
        "action_items": [],
    }


def patch_provider(monkeypatch, provider) -> None:
    monkeypatch.setattr(
        "email_to_disk.analysis.pipeline.create_provider", lambda *a, **k: provider
    )


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------


def test_registry_exposes_both_strategies():
    """id: ADR-0007"""
    assert set(ANALYZER_REGISTRY) == {"prose", "structured"}
    assert isinstance(get_analyzer("prose"), ProseAnalyzer)
    assert isinstance(get_analyzer("structured"), StructuredAnalyzer)


def test_unknown_strategy_names_the_available_ones():
    """id: ADR-0007"""
    with pytest.raises(UnknownAnalyzerError) as excinfo:
        get_analyzer("telepathy")
    assert "structured" in str(excinfo.value)


# ---------------------------------------------------------------------------
# Chunked extraction - the headline test
# ---------------------------------------------------------------------------


def large_document_context(mailbox_root: Path):
    """The fixture's 100k+ character document, with its extractor sidecar written."""
    pdfs = list(mailbox_root.rglob("Grosses_Dokument.pdf"))
    assert len(pdfs) == 1
    unit_dir = pdfs[0].parent
    text = make_large_document_text(MailboxSpec().seed, num_markers=160)
    (unit_dir / "Grosses_Dokument.pdf.md").write_text(text, encoding="utf-8")
    ctx = ArchiveStorage(mailbox_root).load_unit(unit_dir)
    assert ctx is not None
    return ctx, text


def test_chunked_extraction_recovers_markers_from_start_middle_and_end(
    synthetic_mailbox: Path, settings_for
):
    """id: ADR-0007"""
    ctx, text = large_document_context(synthetic_mailbox)
    assert (
        len(text) > 100_000
    )  # the fixture exists precisely to be too big for one call

    provider = FakeProvider(structured=marker_echo)
    analysis = StructuredAnalyzer().analyze(
        ctx, provider, settings_for(synthetic_mailbox)
    )

    # The document really was split: a single call could not have covered it.
    assert len(provider.structured_prompts) > 1
    assert (
        provider.schemas[0] is not None
        and "events" in provider.schemas[0]["properties"]
    )

    found = {m for e in analysis.events for m in MARKER_RE.findall(e.description)}
    assert "MARKER-0001" in found, "beginning of the document was lost"
    assert "MARKER-0080" in found, "middle of the document was lost"
    assert "MARKER-0160" in found, "end of the document was lost"
    assert len(found) == 160


def test_every_recovered_marker_survives_quote_verification(
    synthetic_mailbox: Path, settings_for
):
    """id: ADR-0007"""
    ctx, _ = large_document_context(synthetic_mailbox)
    provider = FakeProvider(structured=marker_echo)
    analysis = StructuredAnalyzer().analyze(
        ctx, provider, settings_for(synthetic_mailbox)
    )

    checked = verify_analysis(analysis, ctx.source_documents())

    report = checked.verification
    assert report.total == len(analysis.events)
    assert report.unverified == 0
    assert report.drop_rate == 0.0
    assert len(checked.events) == 160
    assert all(e.verified for e in checked.events)


def test_extraction_attributes_records_to_the_file_they_came_from(
    synthetic_mailbox: Path, settings_for
):
    """id: ADR-0007"""
    ctx, _ = large_document_context(synthetic_mailbox)
    provider = FakeProvider(structured=marker_echo)
    analysis = StructuredAnalyzer().analyze(
        ctx, provider, settings_for(synthetic_mailbox)
    )

    # The stub deliberately lies about its filename; we know better than it does.
    assert {e.source.file for e in analysis.events} == {"Grosses_Dokument.pdf.md"}


def test_overlapping_chunks_do_not_produce_duplicate_events(
    synthetic_mailbox: Path, settings_for
):
    """id: ADR-0007"""
    ctx, _ = large_document_context(synthetic_mailbox)
    settings = settings_for(synthetic_mailbox, **{"analysis.chunk_overlap_tokens": 512})
    provider = FakeProvider(structured=marker_echo)

    analysis = StructuredAnalyzer().analyze(ctx, provider, settings)

    descriptions = [e.description for e in analysis.events]
    assert len(descriptions) == len(set(descriptions))

    # The overlap really did re-show some markers to a second chunk.
    seen_per_chunk = [set(MARKER_RE.findall(p)) for p in provider.structured_prompts]
    total_sightings = sum(len(s) for s in seen_per_chunk)
    assert total_sightings > len(analysis.events)


def test_structured_output_validates_against_the_stored_json_schema(
    synthetic_mailbox: Path, settings_for
):
    """id: ADR-0007"""
    ctx, _ = large_document_context(synthetic_mailbox)
    provider = FakeProvider(structured=marker_echo)
    analysis = StructuredAnalyzer().analyze(
        ctx, provider, settings_for(synthetic_mailbox)
    )

    assert (
        validate_against_schema(analysis_to_dict(analysis), ANALYSIS_JSON_SCHEMA) == []
    )


# ---------------------------------------------------------------------------
# Merging
# ---------------------------------------------------------------------------


def extraction(
    description: str, actors=(), confidence=0.5, date="2024-02-01", quote="q"
) -> ChunkRecords:
    return parse_extraction(
        {
            "language": "German",
            "gist": "",
            "participants": [],
            "events": [
                {
                    "date": date,
                    "precision": "day",
                    "kind": "payment",
                    "subtype": "",
                    "description": description,
                    "actors": list(actors),
                    "source": {"file": "x", "quote": quote},
                    "confidence": confidence,
                }
            ],
            "action_items": [],
        },
        "message_body.txt",
    )


def test_the_same_event_from_two_chunks_is_merged_once_with_unioned_actors():
    """id: ADR-0007"""
    merged = merge_results(
        [
            extraction("Zahlung   faellig", actors=("Anna",), confidence=0.6),
            extraction("zahlung faellig", actors=("Ralf",), confidence=0.9),
        ]
    )

    assert len(merged.events) == 1
    assert set(merged.events[0].actors) == {"Anna", "Ralf"}
    assert merged.events[0].confidence == 0.9
    # First-seen wording and source win, so the merge is deterministic.
    assert merged.events[0].description == "Zahlung   faellig"


def test_events_differing_in_date_or_kind_are_kept_apart():
    """id: ADR-0007"""
    merged = merge_results(
        [
            extraction("Zahlung", date="2024-02-01"),
            extraction("Zahlung", date="2024-03-01"),
        ]
    )
    assert len(merged.events) == 2


def test_two_events_citing_different_quotes_are_never_merged():
    """Two payments on one day, described with the phrase a model actually emits.

    The dedupe key used to be (date, kind, normalised description), which these
    two share completely - so the second record was deleted along with its
    quote, uncounted. The quote is what tells them apart, and nothing else in
    the record does.

    id: ADR-0007
    """
    merged = merge_results(
        [
            extraction(
                "Zahlung geleistet",
                actors=("Mueller",),
                quote="Zahlung von 1.250,00 EUR an Mueller",
            ),
            extraction(
                "Zahlung geleistet",
                actors=("Schneider",),
                quote="Zahlung von 8.900,00 EUR an Schneider",
            ),
        ]
    )

    assert len(merged.events) == 2
    assert {e.source.quote for e in merged.events} == {
        "Zahlung von 1.250,00 EUR an Mueller",
        "Zahlung von 8.900,00 EUR an Schneider",
    }


def test_merging_can_never_reduce_records_that_cite_distinct_quotes():
    """Property: distinct evidence is never destroyed, however alike the rest.

    Every record here is identical except for its quote - the worst case for a
    key that does not include one.

    id: ADR-0007
    """
    for count in (1, 2, 5, 20):
        results = [
            extraction("Zahlung geleistet", quote=f"Beleg Nr. {i}")
            for i in range(count)
        ]
        merged = merge_results(results)

        assert len(merged.events) == count
        assert len({e.source.quote for e in merged.events}) == count


def test_action_items_citing_different_quotes_are_never_merged():
    """id: ADR-0007"""

    def action(quote: str) -> ChunkRecords:
        return parse_extraction(
            {
                "action_items": [
                    {
                        "description": "Rueckmeldung",
                        "owner": "Ralf",
                        "due": "2024-02-01",
                        "source": {"file": "x", "quote": quote},
                    }
                ]
            },
            "message_body.txt",
        )

    merged = merge_results([action("bis Freitag melden"), action("bis Montag melden")])
    assert len(merged.action_items) == 2


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param([{"events": []}], id="array"),
        pytest.param([], id="empty-array"),
        pytest.param("just prose", id="string"),
        pytest.param(42, id="number"),
        pytest.param(None, id="null"),
    ],
)
def test_a_non_object_model_response_is_an_error_not_an_empty_extraction(payload):
    """A chunk that cannot be read must reach the error path, not vanish.

    All three tiers of the provider's fallback chain return json.loads(...)
    unchecked, so a top-level array, string, number or null gets here. Treating
    it as an empty extraction dropped the chunk's records with no exception, no
    warning and no counter.

    id: ADR-0007
    """
    with pytest.raises(TypeError):
        parse_extraction(payload, "message_body.txt")


def test_a_chunk_the_model_answers_with_a_list_is_counted_as_a_failure(
    tmp_path: Path, settings_for, monkeypatch, capsys
):
    """id: ADR-0007"""
    root = small_mailbox(tmp_path)
    patch_provider(
        monkeypatch, FakeProvider(structured=lambda prompt: [{"events": []}])
    )

    process_mailbox_timeline(settings_for(root, **{"analysis.strategy": "structured"}))

    out = capsys.readouterr().out
    assert "1 failed" in out
    assert list(root.rglob("analysis.json")) == []


# ---------------------------------------------------------------------------
# The 'other' contract
# ---------------------------------------------------------------------------
#
# 'other' is only tolerable because 'subtype' says what the event was. Neither
# the required list nor the sampling grammar can say "non-empty when kind is
# 'other'", so parse_extraction enforces it - keeping and marking the record,
# never dropping it.


def one_event(**overrides) -> dict:
    event = {
        "date": "2024-02-01",
        "precision": "day",
        "kind": "other",
        "subtype": "",
        "description": "Irgendetwas geschah",
        "actors": [],
        "source": {"file": "message_body.txt", "quote": "q"},
        "confidence": 0.9,
    }
    event.update(overrides)
    return {
        "language": "German",
        "gist": "",
        "participants": [],
        "events": [event],
        "action_items": [],
    }


@pytest.mark.parametrize("subtype", ["", "   ", "\n\t"])
def test_an_other_event_without_a_subtype_is_kept_and_marked(subtype):
    """id: ADR-0007"""
    result = parse_extraction(one_event(subtype=subtype), "message_body.txt")

    assert len(result.events) == 1  # kept, never dropped
    assert result.events[0].kind is EventKind.OTHER
    assert result.events[0].subtype == UNSPECIFIED_SUBTYPE
    assert count_unspecified_other(result.events) == 1


def test_a_named_subtype_survives_and_is_only_trimmed():
    """id: ADR-0007"""
    result = parse_extraction(one_event(subtype="  geruecht  "), "message_body.txt")

    assert result.events[0].subtype == "geruecht"
    assert count_unspecified_other(result.events) == 0


def test_a_missing_subtype_on_a_classified_event_is_left_empty():
    # The contract is about 'other' only: a payment has nothing to refine.
    """id: ADR-0007"""
    result = parse_extraction(one_event(kind="payment", subtype=""), "message_body.txt")

    assert result.events[0].kind is EventKind.PAYMENT
    assert result.events[0].subtype == ""
    assert count_unspecified_other(result.events) == 0


def test_unspecified_other_events_are_counted_once_after_the_merge(
    tmp_path: Path, settings_for, monkeypatch, capsys
):
    """id: ADR-0007"""
    root = small_mailbox(tmp_path)
    patch_provider(
        monkeypatch,
        FakeProvider(structured=lambda prompt: one_event(subtype="")),
    )

    process_mailbox_timeline(settings_for(root, **{"analysis.strategy": "structured"}))

    # Visible, like the drop rate - a vocabulary going unused is the user's to see.
    out = capsys.readouterr().out
    assert f"1 'other' event(s) with no subtype, kept as '{UNSPECIFIED_SUBTYPE}'" in out

    stored = store.load(next(root.rglob("analysis.json")).parent)
    assert len(stored.events) == 1
    assert stored.events[0].subtype == UNSPECIFIED_SUBTYPE


def test_merge_of_nothing_is_empty_not_an_error():
    """id: ADR-0007"""
    assert merge_results([]) == ChunkRecords()


def test_merge_picks_the_dominant_language_and_the_first_gist():
    """id: ADR-0007"""
    a = ChunkRecords(language="German", gist="")
    b = ChunkRecords(language="German", gist="Erste Zusammenfassung.")
    c = ChunkRecords(language="English", gist="Second summary.")

    merged = merge_results([a, b, c])
    assert merged.language == "German"
    assert merged.gist == "Erste Zusammenfassung."


# ---------------------------------------------------------------------------
# Prose strategy
# ---------------------------------------------------------------------------

PROSE_OUTPUT = """### 1. Who Wrote What to Whom
- **Sender:** Anna <anna@example.test>
- **Recipient(s):** Ralf
- **Core Message:** Rueckfrage zur Rechnung.

### 2. Key Facts & Decisions
- Die Rechnung 4711 ist offen.

### 3. Chronological Events / Mentioned Dates
- **2024-02-01**: Zahlung faellig.
"""


def small_mailbox(tmp_path: Path, group: str = "plain_text") -> Path:
    return build_mailbox(tmp_path / "mailbox", MailboxSpec(groups=frozenset({group})))


def test_prose_strategy_still_produces_its_old_style_output(
    tmp_path: Path, settings_for, monkeypatch
):
    """id: ADR-0007"""
    root = small_mailbox(tmp_path)
    provider = FakeProvider(text=PROSE_OUTPUT)
    patch_provider(monkeypatch, provider)

    process_mailbox_timeline(settings_for(root, **{"analysis.strategy": "prose"}))

    summaries = list(root.rglob("unit_summary.md"))
    assert len(summaries) == 1
    assert summaries[0].read_text(encoding="utf-8") == PROSE_OUTPUT

    stored = store.load(summaries[0].parent)
    assert stored is not None
    assert stored.strategy == "prose"
    assert stored.events == ()
    assert stored.gist == PROSE_OUTPUT
    # Headers come from the real message, not from the model.
    assert any(p.role == "sender" for p in stored.participants)


def test_prose_prompt_is_domain_neutral_and_does_not_switch_language():
    """id: ADR-0007"""
    system_prompt = get_system_prompt()
    lowered = system_prompt.lower()

    for word in ("legal", "corporate communications", "court", "custody"):
        assert word not in lowered
    assert "source language" in lowered
    assert "never translate anything" in lowered


def test_prose_prompt_no_longer_truncates_attachments_at_4000_characters(
    tmp_path: Path, settings_for, monkeypatch
):
    """id: ADR-0007"""
    root = small_mailbox(tmp_path, group="large_document")
    pdf = next(root.rglob("Grosses_Dokument.pdf"))
    text = make_large_document_text(MailboxSpec().seed, num_markers=160)
    (pdf.parent / "Grosses_Dokument.pdf.md").write_text(text, encoding="utf-8")

    provider = FakeProvider(text=PROSE_OUTPUT)
    patch_provider(monkeypatch, provider)
    process_mailbox_timeline(settings_for(root, **{"analysis.strategy": "prose"}))

    assert len(provider.prompts) == 1
    attachment_part = provider.prompts[0].split("[Attachment:", 1)[1]
    # The old code pasted content[:4000] and lost the rest; the budget now comes
    # from the model's real context window instead of a magic constant.
    assert len(attachment_part) > 4000


def test_build_analysis_prompt_keeps_the_original_section_headers(tmp_path: Path):
    """id: ADR-0007"""
    root = small_mailbox(tmp_path)
    unit_dir = next(p for p in ArchiveStorage(root).list_unit_dirs())
    ctx = ArchiveStorage(root).load_unit(unit_dir)

    prompt = build_analysis_prompt(ctx)
    for header in (
        "### 1. Who Wrote What to Whom",
        "### 2. Key Facts & Decisions",
        "### 3. Chronological Events / Mentioned Dates",
    ):
        assert header in prompt
    assert "RESPOND ENTIRELY IN" not in prompt


# ---------------------------------------------------------------------------
# Context loading: metadata, and never eating our own output
# ---------------------------------------------------------------------------


def make_email_dir(root: Path, folder: str) -> Path:
    unit_dir = root / "2024-01" / folder
    unit_dir.mkdir(parents=True)
    (unit_dir / "message_body.txt").write_text(
        "Hallo Ralf,\n\nkurze Nachricht.", encoding="utf-8"
    )
    return unit_dir


def test_load_unit_prefers_export_metadata_over_the_folder_name(tmp_path: Path):
    """id: ADR-0007"""
    root = tmp_path / "mailbox"
    unit_dir = make_email_dir(root, "2024-01-15_0930_Re_Rechnung_Nr_4711_1001")
    (unit_dir / UNIT_METADATA_FILENAME).write_text(
        '{"uid": 4711, "subject": "Re: Rechnung_Nr_4711", '
        '"date": "2024-01-15T09:30:00+01:00"}',
        encoding="utf-8",
    )

    ctx = ArchiveStorage(root).load_unit(unit_dir)

    # Splitting the folder name on "_" would have produced "Re Rechnung Nr 4711".
    assert ctx.subject == "Re: Rechnung_Nr_4711"
    assert ctx.uid == "4711"
    assert ctx.sent_at == "2024-01-15T09:30:00+01:00"
    # Seconds kept: two events in the same minute were indistinguishable in a
    # rendered summary, which is information loss the pipeline elsewhere makes
    # visible rather than silent.
    assert ctx.date_str == "2024-01-15 09:30:00"


def test_folder_name_parsing_is_still_the_fallback_without_metadata(tmp_path: Path):
    """id: ADR-0007"""
    root = tmp_path / "mailbox"
    unit_dir = make_email_dir(root, "2024-01-15_0930_Kurzer_Betreff_1001")

    ctx = ArchiveStorage(root).load_unit(unit_dir)

    assert ctx.subject == "Kurzer Betreff"
    assert ctx.uid == "1001"
    assert ctx.date_str == "2024-01-15 09:30"


def test_unreadable_metadata_falls_back_instead_of_crashing(tmp_path: Path, capsys):
    """id: ADR-0007"""
    root = tmp_path / "mailbox"
    unit_dir = make_email_dir(root, "2024-01-15_0930_Betreff_1001")
    (unit_dir / UNIT_METADATA_FILENAME).write_text("{oops", encoding="utf-8")

    ctx = ArchiveStorage(root).load_unit(unit_dir)

    assert ctx.subject == "Betreff"
    assert (
        f"failed to parse 2024-01/2024-01-15_0930_Betreff_1001/{UNIT_METADATA_FILENAME}"
        in capsys.readouterr().out
    )


def test_generated_files_are_never_read_back_as_input(tmp_path: Path):
    """id: ADR-0007"""
    root = tmp_path / "mailbox"
    unit_dir = make_email_dir(root, "2024-01-15_0930_Betreff_1001")

    (unit_dir / "report.pdf").write_bytes(b"%PDF-1.4")
    (unit_dir / "report.pdf.md").write_text("echter Anhangstext", encoding="utf-8")
    # Everything below is pipeline output and must be invisible to analysis.
    (unit_dir / "report.md").write_text("veralteter Sidecar", encoding="utf-8")
    (unit_dir / "report.pdf_German.md").write_text("Uebersetzung", encoding="utf-8")
    (unit_dir / "unit_summary.md").write_text("frueherer Bericht", encoding="utf-8")
    # The name render wrote before feature 29. A leftover copy in an existing
    # archive must stay as invisible to analysis as the current name is.
    (unit_dir / "email_summary.md").write_text(
        "noch frueherer Bericht", encoding="utf-8"
    )
    (unit_dir / "summary.md").write_text("noch aelterer Bericht", encoding="utf-8")
    (unit_dir / "summary_2024.md").write_text("legacy", encoding="utf-8")
    (unit_dir / "MASTER_TIMELINE.md").write_text("timeline", encoding="utf-8")
    (unit_dir / "analysis.json").write_text("{}", encoding="utf-8")

    ctx = ArchiveStorage(root).load_unit(unit_dir)

    assert set(ctx.documents) == {"report.pdf.md"}
    assert set(ctx.source_documents()) == {"message_body.txt", "report.pdf.md"}


def test_a_translation_is_excluded_by_configured_language_even_without_its_source(
    tmp_path: Path,
):
    """id: ADR-0007"""
    root = tmp_path / "mailbox"
    unit_dir = make_email_dir(root, "2024-01-15_0930_Betreff_1001")
    (unit_dir / "notizen.txt.md").write_text("Original", encoding="utf-8")
    (unit_dir / "verwaist_German.md").write_text(
        "Uebersetzung ohne Quelle", encoding="utf-8"
    )

    storage = ArchiveStorage(root)
    without = storage.load_unit(unit_dir)
    with_language = storage.load_unit(unit_dir, translation_languages=("German",))

    assert "verwaist_German.md" in without.documents
    assert "verwaist_German.md" not in with_language.documents
    assert "notizen.txt.md" in with_language.documents


def test_is_generated_markdown_prefers_the_new_sidecar_name_over_the_legacy_one():
    """id: ADR-0007"""
    siblings = {"report.pdf", "report.pdf.md", "report.md", "message_body.txt"}
    assert is_generated_markdown("report.md", siblings)
    assert not is_generated_markdown("report.pdf.md", siblings)


def test_a_genuine_markdown_attachment_without_a_twin_is_still_an_input():
    """id: ADR-0007"""
    siblings = {"notizen.txt", "notizen.txt.md", "message_body.txt"}
    assert not is_generated_markdown("notizen.txt.md", siblings)


def test_a_second_run_never_feeds_the_model_its_own_summary(
    tmp_path: Path, settings_for, monkeypatch
):
    """id: ADR-0007"""
    root = small_mailbox(tmp_path)
    fingerprint = "ZZZ-SUMMARY-FINGERPRINT-ZZZ"
    provider = FakeProvider(text=f"{PROSE_OUTPUT}\n{fingerprint}\n")
    patch_provider(monkeypatch, provider)

    settings = settings_for(root, **{"analysis.strategy": "prose", "force": True})
    process_mailbox_timeline(settings)
    process_mailbox_timeline(settings)

    assert len(provider.prompts) == 2
    assert fingerprint in (root.rglob("unit_summary.md").__next__()).read_text(
        encoding="utf-8"
    )
    # The second prompt must not contain the first run's own output.
    assert fingerprint not in provider.prompts[1]
    assert "analysis.json" not in provider.prompts[1]


# ---------------------------------------------------------------------------
# Batch behaviour
# ---------------------------------------------------------------------------


def test_master_timeline_is_written_once_after_the_loop(
    tmp_path: Path, settings_for, monkeypatch
):
    """id: ADR-0007"""
    root = build_mailbox(
        tmp_path / "mailbox", MailboxSpec(groups=frozenset({"thread"}))
    )
    writes = []
    original = ArchiveStorage.write_master_timeline

    def counting_write(self, content):
        writes.append(content)
        return original(self, content)

    monkeypatch.setattr(ArchiveStorage, "write_master_timeline", counting_write)
    patch_provider(monkeypatch, FakeProvider(text=PROSE_OUTPUT))

    process_mailbox_timeline(settings_for(root, **{"analysis.strategy": "prose"}))

    assert len(list(root.rglob("analysis.json"))) == 4
    assert len(writes) == 1  # not once per email


def test_a_rerun_reuses_stored_analyses_instead_of_calling_the_model(
    tmp_path: Path, settings_for, monkeypatch
):
    """id: ADR-0007"""
    root = small_mailbox(tmp_path)
    provider = FakeProvider(text=PROSE_OUTPUT)
    patch_provider(monkeypatch, provider)
    settings = settings_for(root, **{"analysis.strategy": "prose"})

    process_mailbox_timeline(settings)
    assert len(provider.prompts) == 1

    process_mailbox_timeline(settings)
    assert len(provider.prompts) == 1  # resumed from analysis.json, no new inference
    assert (root / "MASTER_TIMELINE.md").exists()


@pytest.mark.parametrize("force", [False, True])
@pytest.mark.parametrize(
    "contents",
    [
        pytest.param(
            '{"schema_version": 99, "message_uid": "precious"}', id="future-version"
        ),
        pytest.param('{"schema_version": 2, "events": [', id="corrupt"),
    ],
)
def test_an_unreadable_analysis_is_never_overwritten(
    tmp_path: Path, settings_for, monkeypatch, contents, force
):
    """The refusal to read must not become licence to destroy.

    ``load()`` declines a newer-schema file precisely so it cannot be
    misinterpreted. Reading that refusal as "not analyzed yet" and saving over
    it inverted the store's whole reason for being versioned. Checked under
    --force too: the user asked for a re-analysis, not for an artifact this
    build cannot read to be replaced by a downgraded one.

    id: ADR-0007
    """

    root = small_mailbox(tmp_path)
    provider = FakeProvider(text=PROSE_OUTPUT)
    patch_provider(monkeypatch, provider)

    unit_dir = next(d for d in ArchiveStorage(root).list_unit_dirs())
    target = unit_dir / "analysis.json"
    target.write_text(contents, encoding="utf-8")

    process_mailbox_timeline(
        settings_for(root, force=force, **{"analysis.strategy": "prose"})
    )

    assert target.read_text(encoding="utf-8") == contents
    assert provider.prompts == []  # the email was skipped, not re-analyzed


def test_a_readable_stored_analysis_is_still_replaced_under_force(
    tmp_path: Path, settings_for, monkeypatch
):
    """The skip is for unreadable files only - --force must keep working.

    id: ADR-0007
    """
    root = small_mailbox(tmp_path)
    provider = FakeProvider(text=PROSE_OUTPUT)
    patch_provider(monkeypatch, provider)

    process_mailbox_timeline(settings_for(root, **{"analysis.strategy": "prose"}))
    assert len(provider.prompts) == 1

    process_mailbox_timeline(
        settings_for(root, force=True, **{"analysis.strategy": "prose"})
    )
    assert len(provider.prompts) == 2


def test_redo_changed_sources_does_not_redo_a_unit_for_its_translation(
    tmp_path: Path, settings_for, monkeypatch
):
    """The translate stage writes after the analysis it translates, so a check
    that counted every *.md re-analysed each translated unit. Only a file the
    loader reads may bring a unit back, and the body still does.

    id: ADR-0007
    """
    import os
    import time

    from email_to_disk.archive.translation_record import Provenance, format_front_matter

    root = small_mailbox(tmp_path)
    provider = FakeProvider(text=PROSE_OUTPUT)
    patch_provider(monkeypatch, provider)
    settings = settings_for(root, **{"analysis.strategy": "prose"})
    process_mailbox_timeline(settings)
    assert len(provider.prompts) == 1

    unit_dir = next(d for d in ArchiveStorage(root).list_unit_dirs())
    later = time.time() + 60
    translation = unit_dir / "unit_summary_French.md"
    record = Provenance("unit_summary.md", "German", "French")
    translation.write_text(format_front_matter(record) + "Résumé", encoding="utf-8")
    os.utime(translation, (later, later))

    process_mailbox_timeline(settings, redo_changed_sources=True)
    assert len(provider.prompts) == 1

    os.utime(unit_dir / "message_body.txt", (later, later))
    process_mailbox_timeline(settings, redo_changed_sources=True)
    assert len(provider.prompts) == 2


def test_preflight_health_check_runs_before_any_email_is_processed(
    tmp_path: Path, settings_for, monkeypatch, capsys
):
    """id: ADR-0007"""
    root = small_mailbox(tmp_path)

    class UnhealthyProvider(FakeProvider):
        def check_health(self):
            raise RuntimeError("Model 'nope' not found")

    provider = UnhealthyProvider(text=PROSE_OUTPUT)
    patch_provider(monkeypatch, provider)

    process_mailbox_timeline(settings_for(root, **{"analysis.strategy": "prose"}))

    assert provider.prompts == []
    assert list(root.rglob("analysis.json")) == []
    assert "Preflight check failed" in capsys.readouterr().out


def test_a_failing_model_call_does_not_abort_the_batch(
    tmp_path: Path, settings_for, monkeypatch, capsys
):
    """id: ADR-0007"""
    root = build_mailbox(
        tmp_path / "mailbox", MailboxSpec(groups=frozenset({"thread"}))
    )

    class FlakyProvider(FakeProvider):
        def generate(self, prompt, system_prompt=""):
            self.prompts.append(prompt)
            if len(self.prompts) == 2:
                raise RuntimeError("model fell over")
            return PROSE_OUTPUT

    patch_provider(monkeypatch, FlakyProvider())
    process_mailbox_timeline(settings_for(root, **{"analysis.strategy": "prose"}))

    assert len(list(root.rglob("analysis.json"))) == 3
    output = capsys.readouterr().out
    assert "model fell over" in output
    assert "1 failed" in output


def test_verification_drop_rate_is_reported_per_email(
    tmp_path: Path, settings_for, monkeypatch, capsys
):
    """id: ADR-0007"""
    root = small_mailbox(tmp_path)

    def hallucinate(prompt: str) -> dict:
        return {
            "language": "German",
            "gist": "Kurz.",
            "participants": [],
            "events": [
                {
                    "date": "2024-02-01",
                    "precision": "day",
                    "kind": "payment",
                    "subtype": "",
                    "description": "Frei erfunden",
                    "actors": [],
                    "source": {
                        "file": "message_body.txt",
                        "quote": "das steht dort nicht",
                    },
                    "confidence": 0.9,
                }
            ],
            "action_items": [],
        }

    patch_provider(monkeypatch, FakeProvider(structured=hallucinate))
    process_mailbox_timeline(settings_for(root, **{"analysis.strategy": "structured"}))

    output = capsys.readouterr().out
    assert "verification:" in output
    assert "drop rate 100%" in output

    # Schema 2 keeps the hallucinated record on disk, flagged, so it can be
    # inspected later without paying for inference a second time.
    unit_dir = next(root.rglob("analysis.json")).parent
    stored = store.load(unit_dir)
    assert len(stored.events) == 1
    assert stored.events[0].verified is False
    assert stored.events[0].verification_reason == "quote"
    assert stored.verification.total == 1
    assert stored.verification.unverified == 1

    # ...but it stays out of the rendered summary by default.
    assert "Frei erfunden" not in (unit_dir / "unit_summary.md").read_text()


def test_kept_unverified_records_are_stored_flagged(
    tmp_path: Path, settings_for, monkeypatch
):
    """id: ADR-0007"""
    root = small_mailbox(tmp_path)

    def hallucinate(prompt: str) -> dict:
        return {
            "language": "German",
            "gist": "Kurz.",
            "participants": [],
            "events": [
                {
                    "date": None,
                    "precision": "unknown",
                    "kind": "other",
                    "subtype": "geruecht",
                    "description": "Frei erfunden",
                    "actors": [],
                    "source": {
                        "file": "message_body.txt",
                        "quote": "das steht dort nicht",
                    },
                    "confidence": 0.9,
                }
            ],
            "action_items": [],
        }

    patch_provider(monkeypatch, FakeProvider(structured=hallucinate))
    process_mailbox_timeline(settings_for(root, **{"analysis.drop_unverified": False}))

    stored = store.load(next(root.rglob("analysis.json")).parent)
    assert len(stored.events) == 1
    assert stored.events[0].verified is False
    assert stored.events[0].kind is EventKind.OTHER
    assert stored.events[0].subtype == "geruecht"


# ---------------------------------------------------------------------------
# --redo-before: resuming an interrupted --force run
# ---------------------------------------------------------------------------


def test_redo_before_treats_an_older_analysis_as_absent():
    """id: ADR-0007"""
    from email_to_disk.analysis.pipeline import _is_stale
    from email_to_disk.analysis.schema import EmailAnalysis, SCHEMA_VERSION

    def at(ts: str) -> EmailAnalysis:
        return EmailAnalysis(
            schema_version=SCHEMA_VERSION,
            message_uid="1",
            sent_at="x",
            subject="s",
            language="de",
            participants=(),
            gist="g",
            events=(),
            action_items=(),
            model="m",
            generated_at=ts,
        )

    cutoff = "2026-08-10T17:01"
    assert _is_stale(at("2026-08-10T12:00"), cutoff) is True
    assert _is_stale(at("2026-08-11T09:00"), cutoff) is False
    # No timestamp: cannot vouch for itself, so it is redone.
    assert _is_stale(at(""), cutoff) is True
    # No cutoff: nothing is stale, and the flag costs nothing when unused.
    assert _is_stale(at("2026-08-10T12:00"), None) is False


# ---------------------------------------------------------------------------
# A model that repeats itself (found in the owner's 422-message run)
# ---------------------------------------------------------------------------


def _repeating_payload(prompt: str) -> dict:
    """One fact, returned 25 times - the shape a real message came back in."""
    event = {
        "date": "2023-06-17",
        "precision": "day",
        "kind": "statement",
        "subtype": "",
        "description": "Derselbe Satz",
        "actors": ["Anna"],
        "source": {"file": "wrong.md", "quote": "MARKER-0001"},
        "confidence": 0.9,
    }
    item = {
        "description": "Dasselbe Todo",
        "owner": "Ralf",
        "due": None,
        "source": {"file": "wrong.md", "quote": "MARKER-0001"},
    }
    return {
        "language": "German",
        "gist": "Ein Text.",
        "participants": [],
        "events": [dict(event) for _ in range(25)],
        "action_items": [dict(item) for _ in range(15)],
    }


def test_a_repeated_record_is_deduped_even_in_a_single_chunk_message(
    synthetic_mailbox: Path, settings_for
):
    """`reduce_all` returns a lone item untouched - right for merging, wrong
    here, because merge_results also dedupes. A single-chunk message is the
    common case, so for most of an archive the model's raw output was stored
    verbatim: one real message held 25 events collapsing to 1 and 15 action
    items collapsing to 1, both at the schema cap.

    id: ADR-0007
    """
    unit_dir = next(iter(ArchiveStorage(synthetic_mailbox).list_unit_dirs()))
    ctx = ArchiveStorage(synthetic_mailbox).load_unit(unit_dir)
    provider = FakeProvider(structured=_repeating_payload)

    analysis = StructuredAnalyzer().analyze(
        ctx, provider, settings_for(synthetic_mailbox)
    )

    assert len(analysis.events) == 1
    assert len(analysis.action_items) == 1


def test_the_repetition_is_reported_not_only_cleaned_up(
    synthetic_mailbox: Path, settings_for, capsys
):
    """Deduping hides the symptom and does not recover what it cost: a model
    that spends 19 of its 25 permitted events on one fact never reached the
    rest of the message, and every duplicate verifies because the quote really
    is in the source.

    id: ADR-0007
    """
    unit_dir = next(iter(ArchiveStorage(synthetic_mailbox).list_unit_dirs()))
    ctx = ArchiveStorage(synthetic_mailbox).load_unit(unit_dir)

    StructuredAnalyzer().analyze(
        ctx,
        FakeProvider(structured=_repeating_payload),
        settings_for(synthetic_mailbox),
    )

    out = capsys.readouterr().out
    assert "repetition" in out
    assert "25 events -> 1" in out


def test_an_ordinary_result_says_nothing_about_repetition(
    synthetic_mailbox: Path, settings_for, capsys
):
    """A warning printed when nothing is wrong is how the real one gets skipped.

    id: ADR-0007
    """
    unit_dir = next(iter(ArchiveStorage(synthetic_mailbox).list_unit_dirs()))
    ctx = ArchiveStorage(synthetic_mailbox).load_unit(unit_dir)

    StructuredAnalyzer().analyze(
        ctx, FakeProvider(structured=marker_echo), settings_for(synthetic_mailbox)
    )

    assert "repetition" not in capsys.readouterr().out
