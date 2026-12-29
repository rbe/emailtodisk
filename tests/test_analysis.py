"""Schema, storage/migration, and quote-verification tests.

Nothing here touches the network or an LLM - these are all pure data.
"""

from __future__ import annotations

from dataclasses import fields, replace
import json
from pathlib import Path

import pytest

from email_to_disk.analysis import store
from email_to_disk.analysis.analyzers.structured import SYSTEM_PROMPT
from email_to_disk.analysis.schema import (
    ACTION_ITEM_FIELDS_LEFT_OUT,
    EVENT_FIELDS_LEFT_OUT,
    EVENT_KIND_DEFINITIONS,
    PARTICIPANT_FIELDS_LEFT_OUT,
    SCHEMA_VERSION,
    ActionItem,
    EmailAnalysis,
    Event,
    EventKind,
    Participant,
    ParticipantSource,
    SourceRef,
    UNMEASURED_OVERLAP,
    VerificationGrade,
    exclusive_after,
    grade_for,
    precision_for,
)
from email_to_disk.analysis.extraction_schema import (
    ANALYSIS_JSON_SCHEMA,
    EXTRACTION_JSON_SCHEMA,
    _assert_schemas_in_sync,
    validate_against_schema,
)
from email_to_disk.analysis.serde import (
    action_item_from_dict,
    action_item_to_dict,
    analysis_from_dict,
    analysis_to_dict,
    event_from_dict,
    event_to_dict,
    participant_from_dict,
    participant_to_dict,
)
from email_to_disk.analysis.store import (
    AnalysisReadError,
    FutureSchemaVersionError,
)
from email_to_disk.analysis.verify import (
    match_quote,
    normalise_for_matching,
    quote_occurs,
    summary_line,
    verify_analysis,
)
from email_to_disk.archive.storage import ArchiveStorage
from email_to_disk.archive.upgrade import upgrade_archive

BODY = "message_body.txt"


def make_analysis(**overrides) -> EmailAnalysis:
    base = dict(
        schema_version=SCHEMA_VERSION,
        message_uid="4711",
        sent_at="2024-01-15T09:30:00+01:00",
        subject="Rueckfrage zur Rechnung 4711",
        language="German",
        participants=(
            Participant(name="Anna", address="anna@example.test", role="sender"),
            Participant(name="Ralf", address="ralf@example.test", role="recipient"),
        ),
        gist="Anna fragt nach Rechnung 4711.",
        events=(
            Event(
                date="2024-02-01",
                precision="day",
                kind=EventKind.PAYMENT,
                subtype="",
                description="Zahlung der Rechnung 4711",
                actors=("Anna",),
                source=SourceRef(file=BODY, quote="Die Zahlung erfolgt am 1. Februar"),
                confidence=0.9,
            ),
        ),
        action_items=(
            ActionItem(
                description="Rechnung pruefen",
                owner="Ralf",
                due="2024-01-31",
                source=SourceRef(file=BODY, quote="Bitte pruefe die Rechnung"),
            ),
        ),
        model="gemma4:12b",
        generated_at="2024-01-15T10:00:00+00:00",
        strategy="structured",
        folder="2024-01-15_0930_Rueckfrage_1001",
    )
    base.update(overrides)
    return EmailAnalysis(**base)


# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------


def test_valid_instance_satisfies_the_json_schema():
    """id: ADR-0007"""
    payload = analysis_to_dict(make_analysis())
    assert validate_against_schema(payload, ANALYSIS_JSON_SCHEMA) == []


def test_json_schema_rejects_a_bad_enum_and_a_missing_field():
    """id: ADR-0007"""
    payload = analysis_to_dict(make_analysis())
    payload["events"][0]["kind"] = "litigation"
    del payload["subject"]

    errors = validate_against_schema(payload, ANALYSIS_JSON_SCHEMA)
    assert any("litigation" in e for e in errors)
    assert any("subject" in e for e in errors)


def test_schema_and_dataclasses_cannot_drift():
    # Runs at import time too; asserting it here makes the guarantee explicit.
    """id: ADR-0007"""
    _assert_schemas_in_sync()

    # The review marks (feature 41) are set on the way to a reader and never
    # stored, so the stored shape is every field except exactly those.
    review_only = {"review", "review_was", "review_said", "gist_review", "gist_was"}
    schema_props = set(ANALYSIS_JSON_SCHEMA["properties"])
    assert schema_props == {f.name for f in fields(EmailAnalysis)} - review_only

    event_schema = ANALYSIS_JSON_SCHEMA["properties"]["events"]["items"]
    assert (
        set(event_schema["properties"]) == {f.name for f in fields(Event)} - review_only
    )


def test_extraction_schema_is_a_strict_subset_of_the_storage_schema():
    """id: ADR-0007"""
    extraction_props = set(EXTRACTION_JSON_SCHEMA["properties"])
    assert extraction_props < set(ANALYSIS_JSON_SCHEMA["properties"])

    # The model is never asked for the verification verdict.
    model_event = EXTRACTION_JSON_SCHEMA["properties"]["events"]["items"]["properties"]
    assert "verified" not in model_event


def test_dict_round_trip_is_lossless():
    """id: ADR-0007"""
    analysis = make_analysis()
    assert analysis_from_dict(analysis_to_dict(analysis)) == analysis


def test_unknown_event_kind_falls_back_to_other_instead_of_raising():
    """id: ADR-0007"""
    assert EventKind.coerce("custody") is EventKind.OTHER
    assert EventKind.coerce("PAYMENT") is EventKind.PAYMENT


# ---------------------------------------------------------------------------
# The kind vocabulary reaches the model
# ---------------------------------------------------------------------------
#
# 90% of a real corpus came back as 'other' because the enum was handed over as
# eight bare strings. These tests make an undocumented member a test failure
# rather than a measurement six months later.


def test_every_event_kind_is_defined_and_the_definition_reaches_the_model():
    # The schema's `kind.description` is documentation only - Ollama compiles
    # `format` into a GBNF sampling grammar, which has no known way to carry
    # `description` prose through. SYSTEM_PROMPT is the delivery path that is
    # actually guaranteed, so every member's definition must be legible in the
    # text sent to the model, not merely in the schema handed alongside it.
    # An EventKind member added without a definition here must fail this test.
    """id: ADR-0007"""
    kind_property = EXTRACTION_JSON_SCHEMA["properties"]["events"]["items"][
        "properties"
    ]["kind"]
    description = kind_property["description"]

    for member in EventKind:
        definition = EVENT_KIND_DEFINITIONS.get(member, "")
        assert definition.strip(), f"{member.value} has no definition"
        assert f"'{member.value}' = {definition}" in description
        assert f"{member.value}: {definition}" in SYSTEM_PROMPT

    # The prompt must stand on its own; it must not point the model at the
    # schema for meanings the grammar likely never delivers.
    assert "schema defines" not in SYSTEM_PROMPT.lower()
    assert "the schema" not in SYSTEM_PROMPT.lower()


def test_the_kind_property_stays_a_plain_enum_so_the_grammar_still_compiles():
    # Constrained decoding is the reason the definitions live in `description`
    # and not in a oneOf-of-const: a plain enum is what Ollama's format field
    # compiles today, and it is all validate_against_schema understands.
    """id: ADR-0007"""
    kind_property = EXTRACTION_JSON_SCHEMA["properties"]["events"]["items"][
        "properties"
    ]["kind"]
    assert kind_property["type"] == "string"
    assert kind_property["enum"] == [m.value for m in EventKind]
    assert not {"oneOf", "anyOf", "allOf", "$ref"} & set(kind_property)
    assert validate_against_schema("statement", kind_property) == []
    assert validate_against_schema("litigation", kind_property) != []


def test_the_model_facing_schema_still_validates_a_well_formed_extraction():
    """id: ADR-0007"""
    _assert_schemas_in_sync()
    payload = {
        "language": "German",
        "gist": "Kurze Zusammenfassung.",
        "participants": [
            {
                "name": "Anna",
                "address": "anna@example.test",
                "role": "sender",
                "quote": "Anna bestaetigt den Eingang",
            }
        ],
        "events": [
            {
                "date": "2024-02-01",
                "precision": "day",
                "kind": "statement",
                "subtype": "",
                "description": "Anna bestaetigt den Eingang.",
                "actors": ["Anna"],
                "source": {"file": BODY, "quote": "Eingang bestaetigt"},
                "confidence": 0.9,
                "amount": None,
                "currency": "",
                "payment_direction": "unstated",
                "payment_state": "unstated",
                "decision_outcome": "unstated",
            }
        ],
        "action_items": [
            {
                "description": "Unterlagen senden",
                "owner": "Ralf",
                "due": None,
                "source": {"file": BODY, "quote": "Unterlagen senden"},
            }
        ],
    }
    assert validate_against_schema(payload, EXTRACTION_JSON_SCHEMA) == []


def test_the_prompt_and_the_schema_stay_domain_neutral():
    # tests/test_analysis_render.py guards the rendered output; this guards the
    # two strings that go the other way, into the model.
    """id: ADR-0007"""
    descriptions = json.dumps(EXTRACTION_JSON_SCHEMA, ensure_ascii=False)
    text = f"{SYSTEM_PROMPT}\n{descriptions}\n{' '.join(EVENT_KIND_DEFINITIONS.values())}".lower()
    for word in (
        "legal",
        "court",
        "custody",
        "case file",
        "lawsuit",
        "attorney",
        "plaintiff",
        "defendant",
        "gericht",
        "anwalt",
        "klage",
        "urteil",
        "sorgerecht",
        "verfahren",
    ):
        assert word not in text


def test_the_prompt_presents_the_vocabulary_before_the_escape_hatch():
    """Re-pointed at the rewritten prompt (41581bf), which was derived over 12
    measured --explain iterations rather than by argument. The wording these
    assertions used to pin is gone; the guarantees behind them are what matter
    and are asserted here instead, so a future edit that drops one still fails.

    id: ADR-0007
    """
    assert "last resort" in SYSTEM_PROMPT
    # Every kind must be offered before the escape hatch is, and the vocabulary
    # is rendered from EVENT_KIND_DEFINITIONS rather than retyped.
    for kind in EventKind:
        assert kind.value in SYSTEM_PROMPT
    assert SYSTEM_PROMPT.index("appointment") < SYSTEM_PROMPT.index("last resort")
    # The message's own transmission is not one of the facts in it.
    assert "filler, NOT events" in SYSTEM_PROMPT


# ---------------------------------------------------------------------------
# Store
# ---------------------------------------------------------------------------


def test_analysis_round_trips_through_analysis_json(tmp_path: Path):
    """id: ADR-0007"""
    analysis = make_analysis()
    store.save(tmp_path, analysis)

    assert (tmp_path / "analysis.json").exists()
    assert store.load(tmp_path) == analysis


def test_load_returns_none_when_there_is_no_file(tmp_path: Path):
    """id: ADR-0007"""
    assert store.load(tmp_path) is None


def test_older_schema_version_is_migrated_and_rewritten_in_place(tmp_path: Path):
    # A pre-versioned file: no schema_version key at all, so it reads as 0.
    """id: ADR-0007"""
    legacy = {
        "message_uid": "99",
        "sent_at": "2024-01-15T09:30:00+01:00",
        "subject": "Alte Datei",
        "language": "German",
        "gist": "Eine alte Analyse ohne Schemaversion.",
        "model": "gemma4:12b",
        "generated_at": "2024-01-15T10:00:00+00:00",
    }
    (tmp_path / "analysis.json").write_text(json.dumps(legacy), encoding="utf-8")

    analysis = store.load(tmp_path)

    assert analysis is not None
    assert analysis.schema_version == SCHEMA_VERSION
    assert analysis.subject == "Alte Datei"
    assert analysis.events == ()

    # Upgraded on disk, not just in memory.
    on_disk = json.loads((tmp_path / "analysis.json").read_text(encoding="utf-8"))
    assert on_disk["schema_version"] == SCHEMA_VERSION


def test_migration_registry_covers_every_step_up_to_the_current_version():
    """id: ADR-0007"""
    assert set(store.MIGRATIONS) == set(range(0, SCHEMA_VERSION))


def test_future_schema_version_is_refused_with_a_clear_message(tmp_path: Path):
    """id: ADR-0007"""
    payload = analysis_to_dict(make_analysis())
    payload["schema_version"] = SCHEMA_VERSION + 7
    (tmp_path / "analysis.json").write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(FutureSchemaVersionError) as excinfo:
        store.load(tmp_path)

    message = str(excinfo.value)
    assert str(SCHEMA_VERSION + 7) in message
    assert "upgrade email_to_disk" in message


def test_unreadable_file_is_reported_not_crashed(tmp_path: Path, capsys):
    """id: ADR-0007"""
    (tmp_path / "analysis.json").write_text("{not json at all", encoding="utf-8")

    with pytest.raises(AnalysisReadError):
        store.load(tmp_path)

    # The batch-safe wrapper reports and carries on.
    assert store.load_quietly(tmp_path) is None
    assert "Skipping stored analysis" in capsys.readouterr().out


def test_ill_typed_overlap_is_skipped_not_crashed(tmp_path: Path, capsys):
    """Audit A4: load_quietly raised TypeError on a participant overlap that was a list.

    id: ADR-0007
    """
    payload = analysis_to_dict(make_analysis())
    payload["schema_version"] = SCHEMA_VERSION
    payload["participants"][0]["overlap"] = ["not", "a", "number"]
    (tmp_path / "analysis.json").write_text(json.dumps(payload), encoding="utf-8")
    before = (tmp_path / "analysis.json").read_bytes()

    with pytest.raises(AnalysisReadError):
        store.load(tmp_path)

    assert store.load_quietly(tmp_path) is None
    assert "Skipping stored analysis" in capsys.readouterr().out

    analysis, writable = store.load_for_update(tmp_path)
    assert analysis is None
    assert writable is False
    assert (tmp_path / "analysis.json").read_bytes() == before


def test_ill_typed_verification_count_is_skipped_not_crashed(tmp_path: Path):
    """id: ADR-0007"""
    payload = analysis_to_dict(make_analysis())
    payload["schema_version"] = SCHEMA_VERSION
    payload["verification"]["total"] = "nope"
    (tmp_path / "analysis.json").write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(AnalysisReadError):
        store.load(tmp_path, upgrade_in_place=False)
    assert store.load_quietly(tmp_path) is None


def test_a_bad_file_does_not_stop_load_all(tmp_path: Path):
    """id: ADR-0007"""
    good = tmp_path / "good"
    bad = tmp_path / "bad"
    good.mkdir()
    bad.mkdir()
    store.save(good, make_analysis())
    (bad / "analysis.json").write_text("[]", encoding="utf-8")

    assert len(store.load_all([bad, good])) == 1


# ---------------------------------------------------------------------------
# Verification
# ---------------------------------------------------------------------------


def test_quote_occurs_ignores_reflowed_whitespace_and_case():
    """id: ADR-0007"""
    source = "Die Zahlung\n   erfolgt am 1. Februar 2024."
    assert quote_occurs("Die Zahlung erfolgt am 1. Februar", source)
    assert quote_occurs("die zahlung erfolgt", source)
    assert not quote_occurs(
        "Die Zahlung erfolgt am 3. Maerz", source, fuzzy_threshold=1.0
    )


def test_quote_occurs_fuzzy_fallback_tolerates_a_near_miss():
    """id: ADR-0007"""
    source = "Bitte ueberweisen Sie den Betrag bis zum Monatsende an die Beispiel GmbH."
    near_miss = "Bitte uberweisen Sie den Betrag bis zum Monatsende"

    # Tolerated as a near miss - graded, shown and marked - and since audit RV1
    # never verified: one character is also all "keine" -> "eine" takes.
    assert match_quote(near_miss, source, fuzzy_threshold=1.0) == "quote"
    assert match_quote(near_miss, source, fuzzy_threshold=0.9) == "near-miss"
    assert not quote_occurs(near_miss, source, fuzzy_threshold=0.9)


# ---------------------------------------------------------------------------
# What the verifier must never accept.
#
# These are written as properties over generated variants rather than as a list
# of known-bad quotes, because the cost of the two errors is wildly asymmetric.
# Since schema 2 a rejected record is still stored, still counted, and still
# viewable with --include-unverified, so a false negative costs a line in the
# drop rate. A false positive presents a fabricated amount or date as a
# verified fact - which defeats the entire tool. Pinning the specific examples
# that once slipped through would let the next variant through.
# ---------------------------------------------------------------------------

VERIFY_SOURCE = (
    "Sehr geehrte Frau Mueller,\n\n"
    "die Rechnung Nr. 4711 ueber 1.250,00 EUR ist am 15. Juli 2024 faellig.\n"
    "Bitte ueberweisen Sie den Betrag auf das Konto DE12 3456 7890 1234.\n"
    "Der Liefertermin wurde auf den 3. September 2024 verschoben.\n"
    "Wir bitten um Ihr Verstaendnis.\n\n"
    "Mit freundlichen Gruessen\nThomas Schneider\n"
)
VERIFY_QUOTE = "die Rechnung Nr. 4711 ueber 1.250,00 EUR ist am 15. Juli 2024 faellig"


def _word_spans(text: str) -> list[tuple[int, int]]:
    import re

    return [m.span() for m in re.finditer(r"\w+", text)]


def _found(quote: str) -> bool:
    """Verified, or found by the near-miss path.

    Since audit RV1 the near-miss path grades rather than verifies, but its
    reason grades near-miss at any overlap. So the sweeps below hold it to the
    standard they held it to when it certified: asking only "did it verify"
    would now pass them without testing that path at all.
    """
    return match_quote(quote, VERIFY_SOURCE) in ("", "near-miss")


def test_the_source_quote_itself_always_verifies():
    """Guard on the other side: the strictness must not reject real quotes.

    id: ADR-0007
    """
    assert quote_occurs(VERIFY_QUOTE, VERIFY_SOURCE)


def test_no_digit_substitution_anywhere_in_a_quote_is_ever_accepted():
    """Amounts, dates and reference numbers may not be approximated at all.

    Drives every digit position in the quote against every other digit, so a
    fix that special-cased one amount or one date would not pass.

    id: ADR-0007
    """
    digit_positions = [i for i, c in enumerate(VERIFY_QUOTE) if c.isdigit()]
    assert len(digit_positions) >= 12, "the fixture must actually contain digits"

    accepted = []
    for position in digit_positions:
        for replacement in "0123456789":
            if replacement == VERIFY_QUOTE[position]:
                continue
            altered = (
                VERIFY_QUOTE[:position] + replacement + VERIFY_QUOTE[position + 1 :]
            )
            if _found(altered):
                accepted.append(altered)

    assert accepted == [], f"altered digits were certified as verbatim: {accepted[:5]}"


@pytest.mark.parametrize(
    "intruder", ["nicht", "kein", "not", "vielleicht", "zusaetzlich", "xyzzy"]
)
def test_no_word_inserted_anywhere_in_a_quote_is_ever_accepted(intruder):
    """An inserted word changes the claim, wherever it lands and whatever it is.

    Parametrised over negations *and* neutral filler to make the point that the
    rule is "no word may be inserted", not a hardcoded list of negation
    particles - this codebase stays domain- and language-neutral.

    id: ADR-0007
    """
    accepted = []
    for start, end in _word_spans(VERIFY_QUOTE):
        for altered in (
            f"{VERIFY_QUOTE[:start]}{intruder} {VERIFY_QUOTE[start:]}",
            f"{VERIFY_QUOTE[:end]} {intruder}{VERIFY_QUOTE[end:]}",
        ):
            if _found(altered):
                accepted.append(altered)

    assert accepted == [], f"quotes with an inserted word were accepted: {accepted[:3]}"


def test_no_interior_word_may_be_dropped_from_a_quote():
    """Dropping a word rewrites the claim; only trimming the ends is honest.

    End words are excluded because trimming them yields a genuinely shorter
    verbatim span, which *should* verify.

    id: ADR-0007
    """
    spans = _word_spans(VERIFY_QUOTE)
    accepted = []
    for start, end in spans[1:-1]:
        altered = (VERIFY_QUOTE[:start] + VERIFY_QUOTE[end:]).replace("  ", " ")
        if _found(altered):
            accepted.append(altered)

    assert accepted == [], f"quotes with a word removed were accepted: {accepted[:3]}"


def test_words_stitched_from_different_parts_of_the_source_are_never_accepted():
    """The failure that scored a perfect 1.000 before: scattered coverage.

    Every pair of words in the source is concatenated; the pairs that do not
    then occur verbatim are quotes the source does not contain, and none of
    them may pass. (Pairs that *do* occur verbatim are skipped rather than
    asserted against - repeated words mean some of them land on real adjacent
    text, and verifying those is correct.)

    id: ADR-0007
    """
    haystack = normalise_for_matching(VERIFY_SOURCE)
    words = [VERIFY_SOURCE[s:e] for s, e in _word_spans(VERIFY_SOURCE)]
    accepted = []
    checked = 0
    for i in range(len(words)):
        for j in range(i + 2, len(words)):
            stitched = f"{words[i]} {words[j]}"
            if normalise_for_matching(stitched) in haystack:
                continue
            checked += 1
            if _found(stitched):
                accepted.append(stitched)

    assert checked > 500, "the sweep must actually be testing something"
    assert accepted == [], f"stitched word pairs were accepted: {accepted[:5]}"


def test_every_genuine_contiguous_span_of_the_source_still_verifies():
    """Strictness must not cost recall on quotes that are actually verbatim.

    id: ADR-0007
    """
    spans = _word_spans(VERIFY_SOURCE)
    rejected = []
    for i in range(len(spans)):
        for j in range(i, min(i + 12, len(spans))):
            span = VERIFY_SOURCE[spans[i][0] : spans[j][1]]
            if not quote_occurs(span, VERIFY_SOURCE):
                rejected.append(span)

    assert rejected == [], f"verbatim spans were rejected: {rejected[:3]}"


def test_a_reflowed_and_recased_genuine_quote_still_verifies():
    """The differences a model really introduces stay free.

    id: ADR-0007
    """
    spans = _word_spans(VERIFY_SOURCE)
    for i in range(0, len(spans) - 6, 3):
        span = VERIFY_SOURCE[spans[i][0] : spans[i + 6][1]]
        mangled = "\n  ".join(span.upper().split(" "))
        assert quote_occurs(mangled, VERIFY_SOURCE), span


def test_transcription_noise_is_tolerated_but_only_one_word_of_it():
    """The near-miss path exists for OCR damage, and is scoped to exactly that.

    id: ADR-0007
    """
    one_bad_word = VERIFY_QUOTE.replace("Rechnung", "Rechnug")
    two_bad_words = one_bad_word.replace("faellig", "faellg")

    # Tolerated means graded near-miss, never verified (audit RV1).
    assert match_quote(one_bad_word, VERIFY_SOURCE) == "near-miss"
    assert not quote_occurs(one_bad_word, VERIFY_SOURCE)
    assert match_quote(two_bad_words, VERIFY_SOURCE) == "quote"
    # And it is switchable off entirely, which is what fuzzy_threshold=1.0 means.
    assert match_quote(one_bad_word, VERIFY_SOURCE, fuzzy_threshold=1.0) == "quote"


def test_a_short_quote_is_never_reached_by_the_near_miss_path():
    """Short spans are where stitched words look most convincing.

    id: ADR-0007
    """
    assert not _found("Rechnug Nr")
    assert not _found("Verstaendnis Gruessen")


def test_verification_does_not_depend_on_how_long_the_document_is():
    """The same quote and the same supporting text must give the same verdict.

    Anchoring on the quote's longest words made this false: common long words
    burnt the search budget on unrelated paragraphs, so a record verified
    against its own paragraph and failed against the whole file.

    id: ADR-0007
    """
    paragraph = "Der Liefertermin wurde auf den 3. September 2024 verschoben."
    noise = "\n\n".join(
        "Der Liefertermin und die Vereinbarung wurden besprochen." for _ in range(400)
    )
    near_miss = "Der Liefertermin wurde auf den 3. September 2024 verschobn."

    assert match_quote(near_miss, paragraph) == "near-miss"
    assert match_quote(near_miss, f"{noise}\n\n{paragraph}\n\n{noise}") == "near-miss"


def test_verification_flags_a_hallucinated_quote_and_keeps_a_reflowed_one():
    """id: ADR-0007"""
    source_text = "Die Zahlung erfolgt am 1. Februar.\nBitte pruefe die Rechnung."
    grounded = Event(
        date="2024-02-01",
        precision="day",
        kind=EventKind.PAYMENT,
        subtype="",
        description="Zahlung",
        actors=("Anna",),
        # Same words, reflowed across lines - must survive.
        source=SourceRef(file=BODY, quote="Die Zahlung\nerfolgt   am 1. Februar."),
        confidence=0.9,
    )
    invented = Event(
        date="2024-03-01",
        precision="day",
        kind=EventKind.DEADLINE,
        subtype="",
        description="Erfundene Frist",
        actors=(),
        source=SourceRef(file=BODY, quote="Die Frist endet am 1. Maerz."),
        confidence=0.9,
    )
    analysis = make_analysis(events=(grounded, invented), action_items=())

    checked = verify_analysis(analysis, {BODY: source_text}, fuzzy_threshold=1.0)

    # Schema 2 keeps everything and annotates: nothing the model produced is
    # discarded, so the decision stays revisitable without re-running inference.
    by_description = {e.description: e for e in checked.events}
    assert by_description["Zahlung"].verified is True
    assert by_description["Erfundene Frist"].verified is False
    assert by_description["Erfundene Frist"].verification_reason == "quote"

    report = checked.verification
    assert report.total == 2
    assert report.verified == 1
    assert report.unverified == 1
    assert report.drop_rate == pytest.approx(0.5)


def test_unverified_records_are_always_stored_flagged():
    """id: ADR-0007"""
    analysis = make_analysis(
        events=(
            Event(
                date=None,
                precision="unknown",
                kind=EventKind.STATEMENT,
                subtype="",
                description="Nicht belegt",
                actors=(),
                source=SourceRef(file=BODY, quote="steht so nirgends"),
                confidence=0.5,
            ),
        ),
        action_items=(),
    )

    checked = verify_analysis(
        analysis, {BODY: "Etwas ganz anderes."}, fuzzy_threshold=1.0
    )

    assert len(checked.events) == 1
    assert checked.events[0].verified is False
    assert checked.events[0].verification_reason == "quote"
    # Keeping the record must not flatter a bad model.
    assert checked.verification.drop_rate == pytest.approx(1.0)


def test_low_confidence_is_flagged_and_counted_separately():
    """id: ADR-0007"""
    analysis = make_analysis(action_items=())
    source = {BODY: "Die Zahlung erfolgt am 1. Februar"}

    checked = verify_analysis(analysis, source, min_confidence=0.95)

    assert checked.events[0].verified is False
    assert checked.events[0].verification_reason == "confidence"
    assert checked.verification.low_confidence == 1
    assert checked.verification.unverified == 0


def test_a_record_citing_a_file_that_was_never_read_is_unverified():
    """id: ADR-0007"""
    analysis = make_analysis(
        events=(
            Event(
                date=None,
                precision="unknown",
                kind=EventKind.STATEMENT,
                subtype="",
                description="Aus einer unbekannten Datei",
                actors=(),
                source=SourceRef(file="ghost.pdf.md", quote="irgendwas"),
                confidence=1.0,
            ),
        ),
        action_items=(),
    )

    checked = verify_analysis(analysis, {BODY: "Text"})

    assert checked.events[0].verified is False
    assert checked.events[0].verification_reason == "missing-source"
    assert checked.verification.missing_sources == ("ghost.pdf.md",)
    assert "ghost.pdf.md" in summary_line(checked.verification)


def test_verification_marks_surviving_records_verified():
    """id: ADR-0007"""
    analysis = make_analysis()
    sources = {BODY: "Die Zahlung erfolgt am 1. Februar. Bitte pruefe die Rechnung."}

    checked = verify_analysis(analysis, sources)

    report = checked.verification
    assert report.total == 2
    assert report.verified == 2
    assert report.drop_rate == 0.0
    assert all(e.verified for e in checked.events)
    assert all(e.verification_reason == "" for e in checked.events)
    assert all(a.verified for a in checked.action_items)


# ---------------------------------------------------------------------------
# Schema 2: unverified records are stored, not discarded
# ---------------------------------------------------------------------------


def test_verification_summary_round_trips_on_disk(tmp_path: Path):
    """id: ADR-0007"""
    analysis = verify_analysis(
        make_analysis(),
        {BODY: "Die Zahlung erfolgt am 1. Februar. Bitte pruefe die Rechnung."},
    )
    store.save(tmp_path, analysis)

    reloaded = store.load(tmp_path)
    assert reloaded == analysis
    assert reloaded.verification.total == 2
    assert reloaded.verification.verified == 2
    assert reloaded.verification.legacy is False


def test_schema_1_file_is_migrated_and_marked_legacy(tmp_path: Path):
    """A v1 file already had its failing records deleted, so its counts lie by omission.

    id: ADR-0007
    """
    payload = analysis_to_dict(make_analysis())
    payload["schema_version"] = 1
    del payload["verification"]
    for record in (*payload["events"], *payload["action_items"]):
        record.pop("verification_reason", None)
    (tmp_path / "analysis.json").write_text(json.dumps(payload), encoding="utf-8")

    migrated = store.load(tmp_path)

    assert migrated is not None
    assert migrated.schema_version == SCHEMA_VERSION
    assert migrated.verification.legacy is True
    assert migrated.verification.total == 2
    assert migrated.verification.verified == 2
    # Survivors keep their content; the reason field is filled in as empty.
    assert migrated.events[0].description == "Zahlung der Rechnung 4711"
    assert migrated.events[0].verification_reason == ""

    on_disk = json.loads((tmp_path / "analysis.json").read_text(encoding="utf-8"))
    assert on_disk["schema_version"] == SCHEMA_VERSION
    assert on_disk["verification"]["legacy"] is True


def test_migration_drops_junk_records_instead_of_promoting_them_to_verified(
    tmp_path: Path, capsys
):
    """Junk in a v1 file must not become an empty *verified* event.

    A non-dict record was mapped to {}, and the dataclass defaults then filled
    it in - including verified=True. The renderer printed those as
    "(no description)" and they inflated the migrated verified count, which is
    the one number that is supposed to say whether the model behaved.

    id: ADR-0007
    """
    payload = analysis_to_dict(make_analysis())
    payload["schema_version"] = 1
    del payload["verification"]
    for record in (*payload["events"], *payload["action_items"]):
        record.pop("verification_reason", None)
    payload["events"] = ["just a string", 42, None, *payload["events"]]
    (tmp_path / "analysis.json").write_text(json.dumps(payload), encoding="utf-8")

    migrated = store.load(tmp_path)

    assert len(migrated.events) == 1
    assert migrated.events[0].description == "Zahlung der Rechnung 4711"
    assert migrated.verification.total == 2  # the one real event plus one action item
    assert "not an object" in capsys.readouterr().out


def test_migration_reports_a_records_field_that_is_not_a_list(tmp_path: Path, capsys):
    """id: ADR-0007"""
    payload = analysis_to_dict(make_analysis())
    payload["schema_version"] = 1
    del payload["verification"]
    for record in (*payload["events"], *payload["action_items"]):
        record.pop("verification_reason", None)
    payload["events"] = {"not": "a list"}
    (tmp_path / "analysis.json").write_text(json.dumps(payload), encoding="utf-8")

    migrated = store.load(tmp_path)

    assert migrated.events == ()
    assert "not a list" in capsys.readouterr().out


def test_load_for_update_separates_absent_from_unreadable(tmp_path: Path):
    """None alone cannot tell a caller whether it is safe to write.

    id: ADR-0007
    """
    assert store.load_for_update(tmp_path) == (None, True)  # nothing there: safe

    store.save(tmp_path, make_analysis())
    analysis, writable = store.load_for_update(tmp_path)
    assert analysis is not None and writable is True

    (tmp_path / "analysis.json").write_text('{"schema_version": 99}', encoding="utf-8")
    assert store.load_for_update(tmp_path) == (None, False)  # present but unreadable

    (tmp_path / "analysis.json").write_text("{not json", encoding="utf-8")
    assert store.load_for_update(tmp_path) == (None, False)


def test_migrated_flagged_record_keeps_its_unverified_status(tmp_path: Path):
    """id: ADR-0007"""
    payload = analysis_to_dict(make_analysis())
    payload["schema_version"] = 1
    del payload["verification"]
    for record in (*payload["events"], *payload["action_items"]):
        record.pop("verification_reason", None)
    payload["events"][0]["verified"] = False
    (tmp_path / "analysis.json").write_text(json.dumps(payload), encoding="utf-8")

    migrated = store.load(tmp_path)

    assert migrated.events[0].verified is False
    assert migrated.events[0].verification_reason == "quote"
    assert migrated.verification.unverified == 1
    assert migrated.verification.verified == 1


# ---------------------------------------------------------------------------
# Schema 3: the measured overlap behind a failing verdict
# ---------------------------------------------------------------------------
#
# Grading partitions the records that already failed. The `verified` gate is
# the project's trust boundary and must be bit-for-bit what it was: a feature
# about presentation must not reopen the hole that once accepted altered
# amounts and dates.


SOURCE = "Die Zahlung erfolgt am 1. Februar. Bitte pruefe die Rechnung 4711 heute."


def _event(quote: str, confidence: float = 0.9) -> Event:
    return Event(
        date=None,
        precision="unknown",
        kind=EventKind.STATEMENT,
        subtype="",
        description="x",
        actors=(),
        source=SourceRef(file=BODY, quote=quote),
        confidence=confidence,
    )


VARIANTS = [
    SOURCE,  # verbatim
    "Die Zahlung\n  erfolgt am 1. Februar.",  # reflowed
    "die zahlung erfolgt am 1. februar.",  # case
    "Die Zahlung erfolgt am 2. Februar.",  # altered digit
    "Die Zahlung erfolgt am 1. Maerz.",  # altered word
    "Die Zahlung erfolgt nicht am 1. Februar.",  # inserted negation
    "Rechnung heute",  # stitched
    "Etwas voellig anderes steht hier geschrieben.",  # unrelated
    "",  # empty
]


def test_grading_does_not_change_which_records_verify():
    """The property: the set that passes is identical to the boolean-era set.

    id: ADR-0007
    """
    for quote in VARIANTS:
        analysis = make_analysis(events=(_event(quote),), action_items=())
        checked = verify_analysis(analysis, {BODY: SOURCE})
        # quote_occurs is the gate; grading must agree with it exactly.
        expected = quote_occurs(quote, SOURCE) if quote else False
        assert checked.events[0].verified is expected, quote


def test_every_record_gets_exactly_one_grade():
    """id: ADR-0007"""
    for quote in VARIANTS:
        checked = verify_analysis(
            make_analysis(events=(_event(quote),), action_items=()), {BODY: SOURCE}
        )
        e = checked.events[0]
        grade = grade_for(e.verified, e.overlap, 0.8)
        assert grade in set(VerificationGrade)
        assert (grade is VerificationGrade.VERIFIED) == e.verified


def test_a_paraphrase_grades_near_miss_and_an_invention_does_not():
    """id: ADR-0007"""
    near = verify_analysis(
        make_analysis(
            events=(_event("Die Zahlung erfolgt am 1. Februar heute."),),
            action_items=(),
        ),
        {BODY: SOURCE},
    ).events[0]
    far = verify_analysis(
        make_analysis(
            events=(_event("Etwas voellig anderes steht hier geschrieben."),),
            action_items=(),
        ),
        {BODY: SOURCE},
    ).events[0]

    assert not near.verified and not far.verified
    assert near.overlap > far.overlap
    assert grade_for(near.verified, near.overlap, 0.8) is VerificationGrade.NEAR_MISS
    assert grade_for(far.verified, far.overlap, 0.8) is VerificationGrade.UNSUPPORTED


def test_the_threshold_is_the_only_thing_that_moves_the_near_miss_boundary():
    """id: ADR-0007"""
    checked = verify_analysis(
        make_analysis(
            events=(_event("Die Zahlung erfolgt am 1. Februar heute."),),
            action_items=(),
        ),
        {BODY: SOURCE},
    ).events[0]
    assert (
        grade_for(checked.verified, checked.overlap, 0.0) is VerificationGrade.NEAR_MISS
    )
    assert (
        grade_for(checked.verified, checked.overlap, 1.01)
        is VerificationGrade.UNSUPPORTED
    )


def test_an_unmeasured_overlap_grades_unsupported_not_near_miss():
    # What a migrated schema-2 file looks like until reverify measures it.
    """id: ADR-0007"""
    assert grade_for(False, UNMEASURED_OVERLAP, 0.8) is VerificationGrade.UNSUPPORTED


def test_schema_2_file_migrates_with_provisional_overlaps(tmp_path: Path):
    """id: ADR-0007"""
    payload = analysis_to_dict(make_analysis())
    payload["schema_version"] = 2
    for record in (*payload["events"], *payload["action_items"]):
        record.pop("overlap", None)
    payload["events"][0]["verified"] = False
    (tmp_path / "analysis.json").write_text(json.dumps(payload), encoding="utf-8")

    migrated = store.load(tmp_path)

    assert migrated.schema_version == SCHEMA_VERSION
    assert migrated.events[0].overlap == UNMEASURED_OVERLAP  # unmeasured, conservative
    # Bug 110: verified by the matcher bug 20 replaced, so "found exactly" is
    # not known - it stays verified, and its overlap is not claimed as measured.
    assert migrated.action_items[0].verified is True
    assert migrated.action_items[0].overlap == UNMEASURED_OVERLAP


def _schema_2_unit(unit_dir: Path) -> Path:
    unit_dir.mkdir(parents=True)
    payload = analysis_to_dict(make_analysis())
    payload["schema_version"] = 2
    for record in (*payload["events"], *payload["action_items"]):
        record.pop("overlap", None)
    (unit_dir / "analysis.json").write_text(json.dumps(payload), encoding="utf-8")
    return unit_dir


def test_loading_pre_bug_20_verdicts_says_once_per_run_to_reverify(
    tmp_path: Path, monkeypatch, capsys
):
    """Bug 110: an archive holding records the old fuzzy matcher verified is
    told to run reverify - once, however many such files a run loads, and
    again on the next run, until reverify has measured them.

    id: ADR-0007
    """
    monkeypatch.setattr(store, "_reverify_reminded", False)
    first = _schema_2_unit(tmp_path / "a")
    second = _schema_2_unit(tmp_path / "b")

    store.load_all([first, second], archive_root=tmp_path)
    printed = capsys.readouterr().out
    assert printed.count("corpus reverify") == 1
    assert "a/analysis.json" in printed

    # The next run: the files were upgraded in place, and still say so.
    monkeypatch.setattr(store, "_reverify_reminded", False)
    store.load_all([first, second], archive_root=tmp_path)
    assert capsys.readouterr().out.count("corpus reverify") == 1


def test_no_reminder_for_measured_records_or_when_asked_not_to(
    tmp_path: Path, monkeypatch, capsys
):
    """id: ADR-0007"""
    monkeypatch.setattr(store, "_reverify_reminded", False)
    measured = tmp_path / "measured"
    measured.mkdir()
    store.save(measured, verify_analysis(make_analysis(), {BODY: SOURCE}))
    store.load(measured)
    assert "reverify" not in capsys.readouterr().out

    legacy = _schema_2_unit(tmp_path / "legacy")
    store.load(legacy, remind_reverify=False)
    assert "reverify" not in capsys.readouterr().out


# ---------------------------------------------------------------------------
# Schema 4: a payment carries a number, not just a sentence
# ---------------------------------------------------------------------------


def test_amount_and_currency_round_trip():
    """id: ADR-0007"""
    paid = Event(
        date="2024-02-01",
        precision="day",
        kind=EventKind.PAYMENT,
        subtype="",
        description="Rechnung beglichen",
        actors=(),
        source=SourceRef(file=BODY, quote="1.250,00 EUR"),
        confidence=0.9,
        amount=1250.0,
        currency="EUR",
    )
    analysis = make_analysis(events=(paid,), action_items=())
    assert analysis_from_dict(analysis_to_dict(analysis)) == analysis


def test_a_missing_amount_stays_none_and_is_never_guessed_as_zero():
    """None means 'the text named no figure'. Zero would be a claim about money.

    id: ADR-0007
    """
    for value in (None, "", "not a number", [], {}):
        payload = analysis_to_dict(make_analysis())
        payload["events"][0]["amount"] = value
        assert analysis_from_dict(payload).events[0].amount is None


def test_the_model_is_asked_for_the_amount():
    """id: ADR-0007"""
    props = EXTRACTION_JSON_SCHEMA["properties"]["events"]["items"]["properties"]
    assert props["amount"]["type"] == ["number", "null"]
    assert "currency" in props
    assert "amount: digits" not in SYSTEM_PROMPT  # not a literal instruction leak
    assert "'amount'" in SYSTEM_PROMPT and "'currency'" in SYSTEM_PROMPT


def test_schema_3_file_migrates_without_inventing_an_amount(tmp_path: Path):
    """id: ADR-0007"""
    payload = analysis_to_dict(make_analysis())
    payload["schema_version"] = 3
    for record in payload["events"]:
        record.pop("amount", None)
        record.pop("currency", None)
    payload["events"][0]["description"] = "Zahlung von 1.250,00 EUR"
    (tmp_path / "analysis.json").write_text(json.dumps(payload), encoding="utf-8")

    migrated = store.load(tmp_path)

    # The number is right there in the description; scraping it out would be a
    # guess, and a guessed figure is worse than an absent one.
    assert migrated.events[0].amount is None
    assert migrated.schema_version == SCHEMA_VERSION


# ---------------------------------------------------------------------------
# Precision must agree with the date it describes (bug 37)
# ---------------------------------------------------------------------------


def test_precision_for_derives_from_the_date_string():
    """id: ADR-0007"""
    assert precision_for("2024-07-15") == "day"
    # Feature 30: a stated time is the finest precision there is. Before it,
    # this returned "day" and the time was carried in the string but described
    # by nothing.
    assert precision_for("2024-07-15T09:30") == "minute"
    assert precision_for("2024-07") == "month"
    assert precision_for("2024") == "year"


def test_precision_for_refuses_to_invent_precision():
    """An unreadable or absent date has no precision to derive.

    id: ADR-0007
    """
    assert precision_for("15.07.2024") == "unknown"  # ambiguous, refused by design
    assert precision_for("2024-02-30") == "unknown"  # not a real day
    assert precision_for("") == "unknown"
    assert precision_for(None) == "unknown"


def test_exclusive_after_is_the_start_of_the_next_period():
    """id: ADR-0007"""
    assert exclusive_after("2024") == "2025"
    assert exclusive_after("2024-12") == "2025-01"
    assert exclusive_after("2024-01") == "2024-02"
    assert exclusive_after("2024-12-15") == "2024-12-16"
    assert exclusive_after("2024-12-31") == "2025-01-01"
    assert exclusive_after("2024-02-29") == "2024-03-01"
    assert exclusive_after("2024-12-15T09:30") == "2024-12-15T09:31"
    assert exclusive_after("2024-12-15T23:59:59") == "2024-12-16T00:00:00"


def test_exclusive_after_refuses_unreadable_input():
    """id: ADR-0007"""
    assert exclusive_after(None) is None
    assert exclusive_after("") is None
    assert exclusive_after("15.07.2024") is None
    assert exclusive_after("2024-02-30") is None


def _event_with(date: str, precision: str) -> Event:
    return Event(
        date=date,
        precision=precision,
        kind=EventKind.APPOINTMENT,
        subtype="",
        description="Besprechung",
        actors=(),
        source=SourceRef(file=BODY, quote="die Besprechung"),
        confidence=0.9,
    )


def test_verification_downgrades_a_precision_the_date_cannot_support():
    """Bug 37: precision and date are two separate model-authored fields and
    nothing cross-checked them, so a record could claim a day that its own date
    never named.

    id: ADR-0007
    """
    analysis = make_analysis(events=(_event_with("2024-07", "day"),))
    checked = verify_analysis(analysis, {BODY: "die Besprechung ist bestaetigt"})
    assert checked.events[0].precision == "month"
    assert checked.events[0].date == "2024-07"  # the date itself is never rewritten


def test_verification_upgrades_a_precision_that_discards_a_known_day():
    """id: ADR-0007"""
    analysis = make_analysis(events=(_event_with("2024-07-15", "year"),))
    checked = verify_analysis(analysis, {BODY: "die Besprechung ist bestaetigt"})
    assert checked.events[0].precision == "day"


def test_unreadable_date_yields_unknown_precision_not_an_invented_one():
    """id: ADR-0007"""
    analysis = make_analysis(events=(_event_with("naechsten Dienstag", "day"),))
    checked = verify_analysis(analysis, {BODY: "die Besprechung ist bestaetigt"})
    assert checked.events[0].precision == "unknown"


def test_agreeing_precision_is_left_exactly_as_it_was():
    """id: ADR-0007"""
    analysis = make_analysis(events=(_event_with("2024-07-15", "day"),))
    checked = verify_analysis(analysis, {BODY: "die Besprechung ist bestaetigt"})
    assert checked.events[0].precision == "day"


def test_precision_correction_does_not_disturb_verification():
    """Correcting precision must not change whether a record is verified: the
    event's quote is present, so it verifies, and its overlap is untouched.

    id: ADR-0007
    """
    analysis = make_analysis(events=(_event_with("2024-07", "day"),), action_items=())
    checked = verify_analysis(analysis, {BODY: "die Besprechung ist bestaetigt"})
    assert checked.events[0].precision == "month"
    assert checked.events[0].verified is True
    assert checked.events[0].overlap == 1.0
    assert (checked.verification.total, checked.verification.verified) == (1, 1)


# ---------------------------------------------------------------------------
# The model-facing arrays are bounded (runaway generation)
# ---------------------------------------------------------------------------


def test_extraction_schema_bounds_every_array():
    """Unbounded arrays let a repeating model generate until num_predict
    truncates the JSON, which discards the whole chunk after spending the
    entire budget producing it. Measured on a real run: 6269 tokens in one
    call at 6.4 tok/s - 16 minutes - against a corpus average of 2.4 events
    per message.

    id: ADR-0007
    """
    from email_to_disk.analysis.extraction_schema import EXTRACTION_JSON_SCHEMA
    from email_to_disk.analysis.schema import (
        MAX_ACTION_ITEMS,
        MAX_EVENTS,
        MAX_PARTICIPANTS,
    )

    properties = EXTRACTION_JSON_SCHEMA["properties"]
    assert properties["events"]["maxItems"] == MAX_EVENTS
    assert properties["action_items"]["maxItems"] == MAX_ACTION_ITEMS
    assert properties["participants"]["maxItems"] == MAX_PARTICIPANTS

    for name, spec in properties.items():
        if spec.get("type") == "array":
            assert "maxItems" in spec, f"{name} is unbounded"


def test_the_bounds_sit_far_above_real_output():
    """They must not bite on genuine documents - they exist to terminate a
    runaway, not to cap extraction. The reference is 1025 events over 419
    messages from a completed run.

    id: ADR-0007
    """
    from email_to_disk.analysis.schema import MAX_EVENTS

    corpus_average = 1025 / 419
    assert MAX_EVENTS > corpus_average * 10


def test_the_prompt_states_the_same_bounds_as_the_schema():
    """The grammar enforces the cap, but a model that knows it plans within it
    instead of being cut off mid-array.

    id: ADR-0007
    """
    from email_to_disk.analysis.analyzers.structured import SYSTEM_PROMPT
    from email_to_disk.analysis.schema import MAX_ACTION_ITEMS, MAX_EVENTS

    assert str(MAX_EVENTS) in SYSTEM_PROMPT
    assert str(MAX_ACTION_ITEMS) in SYSTEM_PROMPT


def test_the_prompt_unbinds_subtype_from_the_choice_of_other():
    """Bug 39's mechanism: the top `other` subtypes named scheduled meetings,
    i.e. the model reached for `other` to unlock the one field that looked like
    it was for specificity. `description` is free text and is where that goes.

    id: ADR-0007
    """
    assert "Reserve 'other' (with 'subtype') strictly as a last resort" in SYSTEM_PROMPT
    assert "Put specific context into 'description'" in SYSTEM_PROMPT


def test_the_prompt_names_the_specific_misclassification_measured():
    """Bug 39 measured scheduled meetings landing in `other`. The prompt no
    longer names that case in prose, so what has to hold is that `appointment`
    is defined by the scheduling itself and not by what the text calls it.

    id: ADR-0007
    """
    definition = EVENT_KIND_DEFINITIONS[EventKind.APPOINTMENT]
    assert "scheduled for a specific time or day" in definition
    assert definition in SYSTEM_PROMPT


def test_statement_is_defined_by_what_it_excludes():
    """At 47% of all events, `statement` had inherited the catch-all role. Its
    definition has to say what is NOT one, or 'a reported fact' covers every
    sentence in every document.

    Pointed at the guarantee rather than the phrasing. This used to pin the
    exact string "NOT description, background or narration", and that wording
    was measured to fail: it sat two clauses after an opening that called a
    statement "a position or fact put on the record", and an incident report is
    a fact put on the record, so the exclusion never got read. What must hold
    is that an exclusion is present *and* that the opening does not invite the
    thing being excluded - not which words carry it.

    id: ADR-0007
    """
    definition = EVENT_KIND_DEFINITIONS[EventKind.STATEMENT]
    assert "not a statement" in definition.lower(), "no exclusion at all"
    opening = definition.split(" - ")[0].lower()
    assert "fact" not in opening, (
        "the opening clause invites any reported fact, which is the failure "
        "this definition was rewritten to stop"
    )
    assert definition in SYSTEM_PROMPT


def test_an_event_must_earn_a_place_on_the_timeline():
    """id: ADR-0007"""
    assert "Record distinct facts once" in SYSTEM_PROMPT
    # Filler must be named as filler, or every pleasantry becomes an event.
    assert "Greetings, signatures, pleasantries" in SYSTEM_PROMPT
    assert "business events" not in SYSTEM_PROMPT


# --------------------------------------------------------------------------
# Where the inference happened (schema 6, feature 25)
# --------------------------------------------------------------------------


def _analysis_with(**overrides):
    from email_to_disk.analysis.schema import SCHEMA_VERSION, EmailAnalysis

    base = dict(
        schema_version=SCHEMA_VERSION,
        message_uid="1",
        sent_at="",
        subject="",
        language="",
        participants=(),
        gist="",
        events=(),
        action_items=(),
        model="m",
        generated_at="",
    )
    base.update(overrides)
    return EmailAnalysis(**base)


def test_the_gate_verdict_reaches_the_stored_analysis():
    """id: ADR-0007"""
    from email_to_disk.analysis.serde import analysis_from_dict, analysis_to_dict

    stored = analysis_to_dict(
        _analysis_with(
            inference_provider="omlx",
            inference_host="http://localhost:8000/v1",
            inference_local=True,
        )
    )
    assert stored["inference_local"] is True

    back = analysis_from_dict(stored)
    assert back.inference_host == "http://localhost:8000/v1"
    assert back.inference_local is True


def test_an_unrecorded_verdict_stays_unknown_rather_than_becoming_false():
    """None means "nobody recorded this". False means "this left the machine".
    Collapsing the two would make every pre-schema-6 analysis assert something
    about itself that nobody checked.

    id: ADR-0007
    """
    from email_to_disk.analysis.serde import analysis_from_dict

    back = analysis_from_dict({"schema_version": 6, "message_uid": "1", "model": "m"})
    assert back.inference_local is None
    assert back.inference_local is not False


def test_migrating_a_schema_5_file_leaves_the_location_unknown(tmp_path):
    """Same refusal as the 4 -> 5 migration, with more at stake: stamping these
    with the provider configured now would assert that a file produced before
    the field existed was computed locally.

    id: ADR-0007
    """
    import json

    from email_to_disk.analysis import store
    from email_to_disk.analysis.schema import SCHEMA_VERSION

    payload = {
        "schema_version": 5,
        "message_uid": "1",
        "sent_at": "",
        "subject": "",
        "language": "",
        "participants": [],
        "gist": "",
        "events": [],
        "action_items": [],
        "model": "m",
        "generated_at": "",
        "prompt_hash": "abc",
    }
    (tmp_path / "analysis.json").write_text(json.dumps(payload), encoding="utf-8")

    analysis = store.load(tmp_path)

    assert analysis is not None
    assert analysis.schema_version == SCHEMA_VERSION
    assert analysis.inference_local is None, "a guess here is a claim nobody checked"
    assert analysis.inference_host == ""
    assert analysis.prompt_hash == "abc", (
        "the migration must not disturb what was recorded"
    )


def test_the_factory_stamps_the_verdict_it_reached(monkeypatch):
    """Recorded from the gate that actually ran, not recomputed later from a
    config that may since have changed.

    id: ADR-0007
    """
    from email_to_disk.llm.factory import create_provider
    from email_to_disk.settings import LLMSettings

    provider = create_provider(
        LLMSettings(provider="ollama", host="http://localhost:11434")
    )

    assert provider.inference_provider == "ollama"
    assert provider.inference_host == "http://localhost:11434"
    assert provider.inference_local is True


def test_a_report_separates_unknown_from_local():
    """Three buckets, not two. Folding "unrecorded" into "local" would let an
    archive claim a guarantee it has no evidence for.

    id: ADR-0007
    """
    from email_to_disk.analysis.report import ReportData, _fold_analysis, render_text

    data = ReportData(messages_found=3, messages_with_analysis=3)
    for analysis in (
        _analysis_with(inference_local=True, inference_host="http://localhost:8000/v1"),
        _analysis_with(inference_local=None),
        _analysis_with(
            inference_local=False, inference_host="https://api.example.invalid"
        ),
    ):
        _fold_analysis(data, analysis, 0.8)

    assert (data.inference_local, data.inference_unknown, data.inference_remote) == (
        1,
        1,
        1,
    )
    text = render_text(data)
    assert "OFF THIS MACHINE" in text
    assert "api.example.invalid" in text


def test_a_report_stays_quiet_when_nothing_left_the_machine():
    """id: ADR-0007"""
    from email_to_disk.analysis.report import ReportData, _fold_analysis, render_text

    data = ReportData(messages_found=1, messages_with_analysis=1)
    _fold_analysis(data, _analysis_with(inference_local=True), 0.8)

    assert "OFF THIS MACHINE" not in render_text(data)


# ---------------------------------------------------------------------------
# Schema 7: where a participant came from
# ---------------------------------------------------------------------------


def participant(**kwargs) -> Participant:
    return Participant(
        **{
            "name": "Anna",
            "address": "anna@example.test",
            "role": "sender",
            **kwargs,
        }
    )


def test_a_header_participant_is_stamped_rather_than_left_to_the_default():
    """The default is 'unrecorded', which means "nobody knows". A sender read
    off an envelope is the opposite of that, and must say so.

    id: ADR-0007
    """
    from email_to_disk.archive.storage import AnalysisUnit

    unit = AnalysisUnit(
        unit_dir=Path("."),
        unit_name="x",
        date_str="",
        subject="s",
        body_text="b",
        documents={},
        sender="Anna <anna@example.test>",
        recipients=("Ralf <ralf@example.test>",),
    )

    people = unit.header_participants()

    assert {p.provenance for p in people} == {ParticipantSource.HEADERS.value}
    assert all(p.source is None for p in people)


def test_a_model_participant_must_carry_a_quote_to_be_valid_against_the_schema():
    """The enforcement is the schema, not the prompt: under constrained decoding
    the model cannot name a person without pointing at the text naming them.

    Asked for as a flat `quote`, not a nested `source`: the file half is always
    overwritten with the file being read, so asking for it spends tokens on a
    value nothing reads - and a flat array is not mistakable for a whole
    response, which is how two of the owner's messages failed once the grammar
    was defeated.

    id: ADR-0007
    """
    payload = {
        "language": "de",
        "gist": "g",
        "participants": [{"name": "Anna", "address": "", "role": "sender"}],
        "events": [],
        "action_items": [],
    }

    problems = validate_against_schema(payload, EXTRACTION_JSON_SCHEMA)

    assert any("quote" in problem for problem in problems)


def test_a_quoted_participant_is_verified_like_any_other_record():
    """Not a softer quality regime - a citation, failing the same way an event's
    does when the text does not support it.

    id: ADR-0007
    """
    from email_to_disk.analysis.verify import verify_analysis

    supported = participant(
        provenance=ParticipantSource.DOCUMENT.value,
        source=SourceRef(file=BODY, quote="Anna Meier, Geschaeftsfuehrung"),
    )
    invented = participant(
        name="Boris",
        provenance=ParticipantSource.DOCUMENT.value,
        source=SourceRef(file=BODY, quote="Boris war nie hier"),
    )
    analysis = _analysis_with(participants=(supported, invented))

    checked = verify_analysis(analysis, {BODY: "Anna Meier, Geschaeftsfuehrung"})

    by_name = {p.name: p for p in checked.participants}
    assert by_name["Anna"].verified is True
    assert by_name["Boris"].verified is False
    assert by_name["Boris"].overlap >= 0.0


def test_a_header_participant_is_never_marked_unverified():
    """It is not a claim about any file, so there is nothing to check and
    nothing that could fail. Running it through the quote check would fail every
    one of them for having no quote.

    id: ADR-0007
    """
    from email_to_disk.analysis.verify import verify_analysis

    analysis = _analysis_with(
        participants=(participant(provenance=ParticipantSource.HEADERS.value),)
    )

    checked = verify_analysis(analysis, {BODY: "irrelevant"})

    assert checked.participants[0].verified is True
    assert checked.participants[0].verification_reason == ""


def test_participants_stay_out_of_the_verification_summary():
    """Every drop rate already stored in an archive was computed over events and
    action items. Folding a third record type in would silently change what the
    number means and make it incomparable with every one already written down.

    id: ADR-0007
    """
    from email_to_disk.analysis.verify import verify_analysis

    analysis = _analysis_with(
        participants=(
            participant(
                provenance=ParticipantSource.DOCUMENT.value,
                source=SourceRef(file=BODY, quote="nowhere in the text"),
            ),
        )
    )

    checked = verify_analysis(analysis, {BODY: "something else entirely"})

    assert checked.verification.total == 0
    assert checked.participants[0].verified is False


def test_migrating_from_six_marks_participants_unrecorded_not_headers():
    """A schema-6 file merged header and model participants into one list with
    nothing distinguishing them. Guessing 'headers' would assert ground truth
    for records that may have been the model's.

    id: ADR-0007
    """
    from email_to_disk.analysis.store import MIGRATIONS

    upgraded = MIGRATIONS[6](
        {
            "schema_version": 6,
            "participants": [{"name": "Anna", "address": "", "role": "sender"}],
        }
    )

    assert upgraded["schema_version"] == 7
    assert upgraded["participants"][0]["provenance"] == "unrecorded"
    assert upgraded["participants"][0]["source"] is None


def test_a_participant_round_trips_through_storage_with_its_provenance():
    """id: ADR-0007"""
    stored = participant_to_dict(
        participant(
            provenance=ParticipantSource.DOCUMENT.value,
            source=SourceRef(file=BODY, quote="q"),
            verified=False,
            verification_reason="quote_not_found",
        )
    )

    restored = participant_from_dict(stored)

    assert restored.provenance == ParticipantSource.DOCUMENT.value
    assert restored.source.quote == "q"
    assert restored.verified is False


def test_the_model_is_not_asked_for_a_filename_it_never_gets_to_choose():
    """`_as_document_participant` overwrites `source.file` unconditionally, so a
    schema asking for it would be paying tokens for a discarded value - twenty
    times per message at the participant cap.

    id: ADR-0007
    """
    from email_to_disk.analysis.extraction_schema import EXTRACTION_JSON_SCHEMA

    properties = EXTRACTION_JSON_SCHEMA["properties"]["participants"]["items"][
        "properties"
    ]

    assert "quote" in properties
    assert "source" not in properties


def test_a_model_quote_becomes_a_source_naming_the_file_actually_read():
    """id: ADR-0007"""
    from email_to_disk.analysis.serde import participant_from_dict

    parsed = participant_from_dict(
        {"name": "Anna", "address": "", "role": "mentioned", "quote": "Anna Meier"}
    )

    assert parsed.source is not None
    assert parsed.source.quote == "Anna Meier"


def test_a_stored_participant_still_round_trips_through_its_full_source():
    """The stored record keeps the whole SourceRef it was verified against; only
    the model-facing payload is the shortened one.

    id: ADR-0007
    """
    from email_to_disk.analysis.serde import participant_from_dict, participant_to_dict

    stored = participant_to_dict(
        Participant(
            "Anna",
            "",
            "mentioned",
            provenance=ParticipantSource.DOCUMENT.value,
            source=SourceRef(file="rechnung.pdf.md", quote="Anna Meier"),
        )
    )

    assert participant_from_dict(stored).source.file == "rechnung.pdf.md"


# ---------------------------------------------------------------------------
# Bug 54: the schema bounds record counts, and must bound string lengths too
# ---------------------------------------------------------------------------


def test_every_model_authored_string_in_the_extraction_schema_is_bounded():
    """Under constrained decoding an unbounded string is an unbounded response.

    The grammar enforces `maxItems`, so the *structure* could not run away - but
    nothing bounded a `quote`, so a model repeating itself inside one stayed
    grammar-valid for as long as it was allowed to generate. Two units in a
    1,384-unit run were lost that way with `num_predict` already at 1.5x the
    largest response the schema could legitimately hold.

    id: ADR-0007
    """
    from email_to_disk.analysis.extraction_schema import EXTRACTION_JSON_SCHEMA

    unbounded: list[str] = []

    def walk(node, path: str) -> None:
        if not isinstance(node, dict):
            return
        if node.get("type") == "string" or node.get("type") == ["string", "null"]:
            if "enum" not in node and "maxLength" not in node:
                unbounded.append(path)
        for key, value in node.items():
            if key in {"properties", "items"} or isinstance(value, dict):
                if key == "properties":
                    for name, prop in value.items():
                        walk(prop, f"{path}.{name}")
                else:
                    walk(value, f"{path}.{key}")

    walk(EXTRACTION_JSON_SCHEMA, "root")

    assert unbounded == []


def test_the_bounds_sit_above_what_real_records_reach():
    """Measured, with headroom - a bound that clipped a legitimate quote would
    trade a rare loud failure for a frequent silent one.

    The right-hand numbers are the longest values observed across 3,778 events
    in the owner's archive.

    id: ADR-0007
    """
    from email_to_disk.analysis import extraction_schema

    assert extraction_schema.MAX_QUOTE_CHARS > 1160
    assert extraction_schema.MAX_DESCRIPTION_CHARS > 274
    assert extraction_schema.MAX_GIST_CHARS > 479
    assert extraction_schema.MAX_SUBTYPE_CHARS > 51
    assert extraction_schema.MAX_ACTOR_CHARS > 60
    assert extraction_schema.MAX_NAME_CHARS > 97
    assert extraction_schema.MAX_ADDRESS_CHARS > 175


def test_bounding_the_strings_changes_the_schema_identity():
    """It changes what is asked of the model, so it must mark stored analyses
    stale - which is why it belongs in a batch rather than landing alone.

    id: ADR-0007
    """
    from email_to_disk.analysis.prompts import extraction_schema_id

    # The id in force before the bounds were added, recorded by the benchmark.
    assert extraction_schema_id() != "b3d1780dd831"


# ---------------------------------------------------------------------------
# Feature 30: a record can say when on the day it happened
# ---------------------------------------------------------------------------


def test_a_stated_time_is_kept_and_a_bare_day_gains_none():
    """Both directions, because only one of them is the feature.

    Keeping a stated time is the point; inventing `00:00` for a day named
    without one is the fabrication `DatePrecision` exists to prevent, and it
    would be indistinguishable from the real thing afterwards.

    id: ADR-0007
    """
    from email_to_disk.analysis.schema import has_time_of_day, precision_for

    assert has_time_of_day("2024-07-15T14:30") is True
    assert has_time_of_day("2024-07-15") is False
    assert precision_for("2024-07-15T14:30") == "minute"
    assert precision_for("2024-07-15") == "day"


def test_a_timestamped_date_still_sorts_after_the_bare_day():
    """Partial ISO sorts as text against a fuller one, which the timeline, the
    shard key and the index's date filters all rely on.

    id: ADR-0007
    """
    from email_to_disk.analysis.schema import parse_date

    assert parse_date("2024-07-15") < parse_date("2024-07-15T09:30")
    assert parse_date("2024-07-15T09:30") < parse_date("2024-07-15T14:30")
    assert "2024-07-15" < "2024-07-15T09:30"


def test_a_timestamped_date_is_not_reported_as_unparseable():
    """The specific way this change could have gone wrong quietly.

    `report` used to re-derive the rules with three regexes and
    `date.fromisoformat`, which rejects "2024-07-15T14:30" outright. Shipping
    minute precision without this would have shown up as a jump in unparseable
    dates - a quality regression that was really an instrument failure.

    id: ADR-0007
    """
    from email_to_disk.analysis.report import _classify_date

    assert _classify_date("2024-07-15T14:30") == "iso"
    assert _classify_date("2024-07-15T14:30:05") == "iso"
    assert _classify_date("2024-07-15") == "iso"
    assert _classify_date("2024-13-99") == "unparseable"
    assert _classify_date("") == "absent"


def test_the_month_shard_key_is_unaffected_by_a_time():
    """id: ADR-0007"""
    from email_to_disk.analysis.shards import shard_key

    assert shard_key("2024-07-15T14:30") == "2024-07"


def test_reverify_measures_migrated_verdicts_and_the_reminder_stops(
    tmp_path: Path, settings_for, monkeypatch, capsys
):
    """Bug 110: the reminder asks for reverify, reverify does not repeat it,
    and once it has measured the records there is nothing left to remind of.
    What reverify decides is unchanged: a quote still verbatim stays verified.

    id: ADR-0007
    """
    from email_to_disk.analysis.pipeline import reverify_mailbox

    monkeypatch.setattr(
        "email_to_disk.analysis.pipeline.create_provider",
        lambda *a, **k: pytest.fail("reverify must not create a provider"),
    )
    root = tmp_path / "mailbox"
    unit_dir = _schema_2_unit(root / "2024-01" / "2024-01-15_0930_Rueckfrage_1001")
    (unit_dir / BODY).write_text(SOURCE, encoding="utf-8")

    monkeypatch.setattr(store, "_reverify_reminded", False)
    assert reverify_mailbox(settings_for(root)) == 1
    assert "corpus reverify" not in capsys.readouterr().out

    reloaded = store.load(unit_dir)
    assert all(r.verified and r.overlap == 1.0 for r in reloaded.action_items)
    assert "corpus reverify" not in capsys.readouterr().out


# ---------------------------------------------------------------------------
# The stored form: a record holds only the fields that say something
# ---------------------------------------------------------------------------


def test_a_stored_statement_holds_no_payment_fields(tmp_path: Path):
    """id: ADR-0007"""
    one = make_analysis()
    statement = replace(
        one.events[0], kind=EventKind.STATEMENT, amount=None, currency=""
    )
    store.save(tmp_path, replace(one, events=(statement,)))

    [stored] = json.loads((tmp_path / "analysis.json").read_text(encoding="utf-8"))[
        "events"
    ]

    assert set(stored) == {
        "date",
        "precision",
        "kind",
        "description",
        "actors",
        "source",
        "confidence",
        "verified",
    }
    # The browser API still sends each field.
    assert event_to_dict(statement)["payment_state"] == "unstated"


def test_a_stored_amount_stays_on_an_event_that_is_no_payment():
    """id: ADR-0007"""
    one = make_analysis()
    deadline = replace(
        one.events[0], kind=EventKind.DEADLINE, amount=0.0, currency="EUR"
    )
    [stored] = analysis_to_dict(replace(one, events=(deadline,)))["events"]
    assert (stored["amount"], stored["currency"]) == (0.0, "EUR")


@pytest.mark.parametrize(
    "read, write, left_out",
    [
        (event_from_dict, event_to_dict, EVENT_FIELDS_LEFT_OUT),
        (participant_from_dict, participant_to_dict, PARTICIPANT_FIELDS_LEFT_OUT),
        (action_item_from_dict, action_item_to_dict, ACTION_ITEM_FIELDS_LEFT_OUT),
    ],
)
def test_a_field_that_is_left_out_reads_as_the_value_it_was_left_out_at(
    read, write, left_out
):
    """id: ADR-0007"""
    record = write(read({}))
    assert {name: record[name] for name in left_out} == left_out


def test_upgrade_removes_the_empty_fields_once_and_changes_no_fact(
    tmp_path: Path, capsys
):
    """id: ADR-0005"""
    unit_dir = tmp_path / "files" / "import" / "2024-01-15" / "2024-01-15_0930_x_0001"
    unit_dir.mkdir(parents=True)
    before = make_analysis()
    target = store.save(unit_dir, before)
    payload = json.loads(target.read_text(encoding="utf-8"))
    payload["events"] = [event_to_dict(e) for e in before.events]
    target.write_text(json.dumps(payload), encoding="utf-8")
    older = target.read_bytes()
    storage = ArchiveStorage(tmp_path)

    assert upgrade_archive(storage, dry_run=True).analyses == [unit_dir]
    assert target.read_bytes() == older
    assert upgrade_archive(storage, dry_run=False).analyses == [unit_dir]
    assert b"payment_state" in older
    assert "verification_reason" not in target.read_text(encoding="utf-8")
    assert store.load(unit_dir) == before
    assert upgrade_archive(storage, dry_run=False).analyses == []

    target.write_text("{", encoding="utf-8")
    assert upgrade_archive(storage, dry_run=False).analyses == []
    assert target.read_text(encoding="utf-8") == "{"
    assert "Could not read" in capsys.readouterr().out
