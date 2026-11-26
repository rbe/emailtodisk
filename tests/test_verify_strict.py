"""Verification may approximate *where* a quote sits, never *what* it says.

Four findings from the 2026-09-28 audit, pinned here:

- RV1: a quote that matched only through the near-miss path (one word, one
  character out) was stored ``verified=True`` with ``overlap=1.0``, so a
  meaning-changing edit ("keine" -> "eine", "Juni" -> "Juli") read as a
  verbatim fact. It must be stored unverified, graded ``near_miss``, with the
  overlap that was actually measured.
- RV6: an exact match that sits inside a longer word ("able" in "unable") is
  not a quote of those words.
- RV9: a line-break or soft hyphen in PDF text made a correct quote fail.
- RV2: a response shaped like the prompt's own ``<output_format>`` example
  (flat ``quote``, ``due_date``) parsed to empty quotes, so every record failed.

Nothing here touches the network or a model.
"""

from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import re

import pytest

from email_to_disk.analysis.analyzers.structured import parse_extraction
from email_to_disk.analysis.schema import (
    SCHEMA_VERSION,
    ActionItem,
    EmailAnalysis,
    Event,
    EventKind,
    Participant,
    ParticipantSource,
    SourceRef,
    VerificationGrade,
    grade_for,
)
from email_to_disk.analysis.verify import (
    normalise_for_matching,
    quote_occurs,
    quote_overlap,
    verify_analysis,
)

BODY = "message_body.txt"
CUT = 0.8  # the shipped near_miss_threshold


def _event(quote: str, *, file: str = BODY, confidence: float = 0.9) -> Event:
    return Event(
        date=None,
        precision="unknown",
        kind=EventKind.STATEMENT,
        subtype="",
        description="x",
        actors=(),
        source=SourceRef(file=file, quote=quote),
        confidence=confidence,
    )


def _analysis(events=(), action_items=(), participants=()) -> EmailAnalysis:
    return EmailAnalysis(
        schema_version=SCHEMA_VERSION,
        message_uid="1001",
        sent_at="2024-01-15T09:30:00+01:00",
        subject="Lieferung",
        language="de",
        participants=tuple(participants),
        gist="",
        events=tuple(events),
        action_items=tuple(action_items),
        model="test",
        generated_at="2024-01-15T10:00:00+00:00",
        strategy="structured",
        folder="2024-01-15_0930_Lieferung_1001",
    )


def _checked(quote: str, source: str, **kwargs) -> Event:
    return verify_analysis(
        _analysis(events=(_event(quote),)), {BODY: source}, **kwargs
    ).events[0]


def _grade(record) -> VerificationGrade:
    return grade_for(
        record.verified,
        record.overlap,
        CUT,
        verification_reason=record.verification_reason,
    )


# ---------------------------------------------------------------------------
# RV1: the near-miss path grades, it does not certify
# ---------------------------------------------------------------------------

# (word in the source, word in the quote, source sentence). Each pair is one
# character apart and inverts or shifts the claim; each sentence puts the word
# mid-quote so the whole quote is >= 24 characters and cannot match exactly.
MEANING_CHANGING_EDITS = [
    ("keine", "eine", "Wir haben bis heute keine Rechnung für die Lieferung erhalten."),
    ("einen", "keinen", "Für die Besprechung am Montag gibt es einen neuen Termin."),
    ("Juni", "Juli", "Die Lieferung erfolgt am 15. Juni 2024 an das Lager."),
    ("not", "now", "The delivery is not scheduled for the first week of March."),
    ("He", "She", "He will send the signed invoice on Friday morning."),
    ("ihm", "ihr", "Wir haben ihm die Unterlagen für das Treffen geschickt."),
    ("vor", "von", "Die Unterlagen müssen vor dem Treffen am Montag vorliegen."),
]


@pytest.mark.parametrize(("original", "edited", "source"), MEANING_CHANGING_EDITS)
def test_a_one_character_word_edit_is_a_near_miss_and_never_verified(
    original, edited, source
):
    """id: ADR-0007"""
    quote = re.sub(rf"\b{original}\b", edited, source, count=1).rstrip(".")
    assert quote != source.rstrip(".") and len(quote) >= 24

    record = _checked(quote, source)

    assert record.verified is False
    assert record.verification_reason == "near-miss"
    # The stored overlap is what was measured, not a flattering 1.0: nothing on
    # disk may say an approximate match was exact.
    assert record.overlap == pytest.approx(quote_overlap(quote, source))
    assert record.overlap < 1.0
    assert _grade(record) is VerificationGrade.NEAR_MISS
    assert quote_occurs(quote, source) is False


def test_ocr_noise_grades_near_miss_even_when_its_overlap_is_below_the_cut():
    """The case the near-miss path exists for. The damaged character sits in
    the second word, so the longest verbatim run is short and the overlap alone
    would call this invented; the reason is what keeps it grounded.

    id: ADR-0007
    """
    source = "Die Rechnunq wurde am Montag zugestellt."
    quote = "Die Rechnung wurde am Montag zugestellt"

    record = _checked(quote, source)

    assert record.verified is False
    assert record.verification_reason == "near-miss"
    assert record.overlap < CUT
    assert _grade(record) is VerificationGrade.NEAR_MISS


def test_fuzzy_threshold_one_still_switches_the_near_miss_path_off():
    """id: ADR-0007"""
    source = "Die Rechnunq wurde am Montag zugestellt."
    quote = "Die Rechnung wurde am Montag zugestellt"

    record = _checked(quote, source, fuzzy_threshold=1.0)

    assert record.verified is False
    assert record.verification_reason == "quote"
    assert _grade(record) is VerificationGrade.UNSUPPORTED


def test_a_near_miss_is_counted_unverified_not_verified():
    """id: ADR-0007"""
    source = "Wir haben bis heute keine Rechnung für die Lieferung erhalten."
    checked = verify_analysis(
        _analysis(
            events=(
                _event("Wir haben bis heute eine Rechnung für die Lieferung erhalten"),
            )
        ),
        {BODY: source},
    )
    assert checked.verification.verified == 0
    assert checked.verification.unverified == 1


def test_action_items_and_participants_go_through_the_same_rule():
    """id: ADR-0007"""
    source = "Bitte senden Sie uns keine weiteren Unterlagen per Post zu. Mit Gruessen, Firma Beispiel"
    near = "Bitte senden Sie uns eine weiteren Unterlagen per Post zu"
    item = ActionItem(
        description="d", owner="o", due=None, source=SourceRef(file=BODY, quote=near)
    )
    person = Participant(
        name="Firma Beispiel",
        address="",
        role="mentioned",
        provenance=ParticipantSource.DOCUMENT.value,
        source=SourceRef(file=BODY, quote="Mit Gruessen, Firma Beispiels"),
    )

    checked = verify_analysis(
        _analysis(action_items=(item,), participants=(person,)), {BODY: source}
    )

    for record in (checked.action_items[0], checked.participants[0]):
        assert record.verified is False
        assert record.verification_reason == "near-miss"
        assert record.overlap < 1.0
        assert _grade(record) is VerificationGrade.NEAR_MISS


def test_the_near_miss_reason_still_means_same_words_and_same_digits():
    """The reason now carries a grade on its own, regardless of overlap, so
    the path that stamps it must stay as narrow as it was when it certified:
    a changed digit or an inserted word is a plain failed quote.

    id: ADR-0007
    """
    source = "Die Rechnung Nr. 4711 ueber 1.250,00 EUR ist am 15. Juli 2024 faellig."
    quote = source.rstrip(".")
    stamped = []
    for position, char in enumerate(quote):
        if char.isdigit():
            altered = (
                quote[:position] + ("1" if char != "1" else "2") + quote[position + 1 :]
            )
            if _checked(altered, source).verification_reason == "near-miss":
                stamped.append(altered)
    for intruder in ("nicht", "kein"):
        altered = quote.replace("ist am", f"ist {intruder} am")
        if _checked(altered, source).verification_reason == "near-miss":
            stamped.append(altered)
    assert stamped == []


def test_grade_for_reads_the_near_miss_reason_and_nothing_else_changes():
    """id: ADR-0007"""
    assert (
        grade_for(False, 0.1, CUT, verification_reason="near-miss")
        is VerificationGrade.NEAR_MISS
    )
    assert (
        grade_for(False, -1.0, 1.01, verification_reason="near-miss")
        is VerificationGrade.NEAR_MISS
    )
    # Callers that pass no reason, and the other reasons, keep their behaviour.
    assert grade_for(False, 0.1, CUT) is VerificationGrade.UNSUPPORTED
    assert (
        grade_for(False, 0.1, CUT, verification_reason="quote")
        is VerificationGrade.UNSUPPORTED
    )
    assert (
        grade_for(False, 0.9, CUT, verification_reason="confidence")
        is VerificationGrade.NEAR_MISS
    )
    assert (
        grade_for(True, 1.0, CUT, verification_reason="") is VerificationGrade.VERIFIED
    )


def test_the_reason_is_one_constant_shared_by_verify_and_grading():
    """id: ADR-0007"""
    from email_to_disk.analysis import schema, verify

    assert schema.NEAR_MISS_REASON == "near-miss"
    assert verify.NEAR_MISS_REASON is schema.NEAR_MISS_REASON
    assert verify.PARTIAL_WORD_REASON == "partial-word"


# ---------------------------------------------------------------------------
# RV6: an exact match must sit on word boundaries
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("quote", "source"),
    [
        (
            "able to attend the meeting on Monday",
            "He is unable to attend the meeting on Monday.",
        ),
        ("zumutbar für alle Beteiligten", "Das ist unzumutbar für alle Beteiligten."),
        ("ja", "Januar 2024: Termin"),
    ],
)
def test_a_match_only_inside_a_longer_word_is_not_verified(quote, source):
    """id: ADR-0007"""
    record = _checked(quote, source)

    assert record.verified is False
    assert record.verification_reason == "partial-word"
    # Every character is there, so it is measured as such and grades near-miss
    # without any special case: shown and marked, not certified.
    assert record.overlap == pytest.approx(1.0)
    assert _grade(record) is VerificationGrade.NEAR_MISS
    assert quote_occurs(quote, source) is False


def test_partial_word_does_not_depend_on_the_near_miss_switch():
    """id: ADR-0007"""
    record = _checked("ja", "Januar 2024: Termin", fuzzy_threshold=1.0)
    assert record.verification_reason == "partial-word"


@pytest.mark.parametrize(
    ("quote", "source"),
    [
        ("ja", "Ich sage ja."),
        # Once inside a word and once properly: every occurrence is checked.
        ("ja", "Januar: ich sage ja."),
        (
            "able to attend",
            "He is unable to attend on Monday, but she is able to attend on Tuesday.",
        ),
        # A quote that starts or ends on punctuation has no boundary to check there.
        (", 15. Juli", "am Montag, 15. Juli 2024"),
        ("Juli 2024.", "am 15. Juli 2024."),
    ],
)
def test_a_match_on_word_boundaries_still_verifies(quote, source):
    """id: ADR-0007"""
    record = _checked(quote, source)
    assert record.verified is True
    assert record.verification_reason == ""
    assert quote_occurs(quote, source) is True


# ---------------------------------------------------------------------------
# RV9: hyphenation from PDF text
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Zahlungs-\nerinnerung", "zahlungserinnerung"),
        ("Zahlungs- \n  erinnerung", "zahlungserinnerung"),
        ("Zahlungs-\r\nerinnerung", "zahlungserinnerung"),
        ("E-\nMail", "e-mail"),
        ("Seite 2023-\n2024", "seite 2023-2024"),
        ("Zah­lungs­erinnerung", "zahlungserinnerung"),
        ("Zahlungs­\nerinnerung", "zahlungserinnerung"),
        # A free-standing dash is punctuation, not hyphenation: left alone.
        ("Die Unterlagen -\nwie besprochen", "die unterlagen - wie besprochen"),
        # A blank line is a paragraph break, not a line-end hyphen.
        ("Ende-\n\nneuer Absatz", "ende- neuer absatz"),
    ],
)
def test_normalisation_undoes_line_break_and_soft_hyphens(raw, expected):
    """id: ADR-0007"""
    assert normalise_for_matching(raw) == expected


def test_a_correct_quote_of_hyphenated_pdf_text_verifies():
    """id: ADR-0007"""
    source = "Bitte senden Sie uns die Zahlungs-\nerinnerung bis Freitag zurueck."
    record = _checked("Bitte senden Sie uns die Zahlungserinnerung bis Freitag", source)
    assert record.verified is True


def test_a_correct_quote_across_a_soft_hyphen_verifies():
    """id: ADR-0007"""
    source = "Die Zah­lungs­erinnerung ist am Montag eingegangen."
    record = _checked("Die Zahlungserinnerung ist am Montag eingegangen", source)
    assert record.verified is True


def test_a_hyphenated_compound_keeps_its_hyphen_and_verifies_exactly():
    """id: ADR-0007"""
    source = "Bitte bestaetigen Sie per E-\nMail den Termin am Montag."
    record = _checked(
        "Bitte bestaetigen Sie per E-Mail den Termin", source, fuzzy_threshold=1.0
    )
    assert record.verified is True


# ---------------------------------------------------------------------------
# RV2 (interim): the prompt's own example shape parses to checkable records
# ---------------------------------------------------------------------------

PROMPT = (
    Path(__file__).resolve().parents[1]
    / "src"
    / "email_to_disk"
    / "prompts"
    / "structured_system.md"
)


def _prompt_example() -> dict:
    text = PROMPT.read_text(encoding="utf-8")
    match = re.search(r"<output_format>\s*(\{.*?\})\s*</output_format>", text, re.S)
    assert match, "the prompt carries an <output_format> example"
    return json.loads(match.group(1))


def test_the_prompt_example_itself_parses_to_verifiable_records():
    """Feed the literal example through parse_extraction and verify_analysis.

    id: ADR-0007
    """
    payload = _prompt_example()
    source = "Verbatim quote from text. Verbatim text naming them."

    records = parse_extraction(payload, BODY)
    checked = verify_analysis(
        _analysis(events=records.events, action_items=records.action_items),
        {BODY: source},
    )

    assert checked.events and checked.action_items
    for record in (*checked.events, *checked.action_items):
        assert record.source.file == BODY
        assert record.source.quote
        assert record.verified is True, record
    assert all(item.due for item in checked.action_items)


FLAT_SHAPE = {
    "language": "de",
    "gist": "Rechnung und Termin.",
    "participants": [
        {"name": "Anna", "address": "", "role": "sender", "quote": "Anna Beispiel"}
    ],
    "events": [
        {
            "kind": "payment",
            "subtype": None,
            "description": "Rechnung faellig",
            "quote": "Die Rechnung ist bis zum 15. Juli 2024 zu bezahlen",
            "date": "2024-07-15",
            "amount": 1250.00,
            "currency": "EUR",
        }
    ],
    "action_items": [
        {
            "description": "Unterlagen senden",
            "quote": "Bitte senden Sie die Unterlagen bis Freitag",
            "due_date": "2024-07-12",
        }
    ],
}
FLAT_SOURCE = (
    "Die Rechnung ist bis zum 15. Juli 2024 zu bezahlen. "
    "Bitte senden Sie die Unterlagen bis Freitag. Gruss, Anna Beispiel"
)


def test_the_flat_shape_has_exactly_the_prompt_examples_keys():
    """So the literal fixture below keeps testing the prompt's shape even after
    the example is rewritten.

    id: ADR-0007
    """
    example = _prompt_example()
    if "quote" not in example["events"][0]:
        pytest.skip("the prompt example no longer shows the flat shape")
    assert set(FLAT_SHAPE["events"][0]) == set(example["events"][0])
    assert set(FLAT_SHAPE["action_items"][0]) == set(example["action_items"][0])


def test_a_flat_shaped_response_parses_and_verifies():
    """id: ADR-0007"""
    records = parse_extraction(FLAT_SHAPE, BODY)
    checked = verify_analysis(
        _analysis(events=records.events, action_items=records.action_items),
        {BODY: FLAT_SOURCE},
    )

    event, item = checked.events[0], checked.action_items[0]
    assert event.source == SourceRef(
        file=BODY, quote="Die Rechnung ist bis zum 15. Juli 2024 zu bezahlen"
    )
    assert item.source == SourceRef(
        file=BODY, quote="Bitte senden Sie die Unterlagen bis Freitag"
    )
    assert item.due == "2024-07-12"
    assert event.verified is True and item.verified is True


def test_a_schema_shaped_response_parses_exactly_as_before():
    """A usable ``source`` wins over a stray flat ``quote``, and ``due`` over
    ``due_date``: the flat shape is a fallback, never an override.

    id: ADR-0007
    """
    from email_to_disk.analysis.serde import action_item_from_dict, event_from_dict

    event_dict = {
        "kind": "payment",
        "subtype": "",
        "description": "d",
        "actors": ["Anna"],
        "source": {"file": "elsewhere.txt", "quote": "the schema quote"},
        "quote": "a stray flat quote",
        "date": "2024-07-15",
        "precision": "day",
        "confidence": 0.9,
        "amount": None,
        "currency": "",
    }
    item_dict = {
        "description": "d",
        "owner": "Ralf",
        "due": "2024-07-01",
        "due_date": "1999-01-01",
        "source": {"file": "elsewhere.txt", "quote": "the schema quote"},
        "quote": "a stray flat quote",
    }

    records = parse_extraction(
        {"events": [event_dict], "action_items": [item_dict]}, BODY
    )

    stamped = SourceRef(file=BODY, quote="the schema quote")
    assert records.events[0] == replace(event_from_dict(event_dict), source=stamped)
    assert records.action_items[0] == replace(
        action_item_from_dict(item_dict), source=stamped
    )
    assert records.action_items[0].due == "2024-07-01"


def test_an_empty_schema_source_falls_back_to_the_flat_quote():
    """id: ADR-0007"""
    payload = {
        "events": [
            {"kind": "statement", "source": {"file": "", "quote": ""}, "quote": "flat"}
        ]
    }
    records = parse_extraction(payload, BODY)
    assert records.events[0].source == SourceRef(file=BODY, quote="flat")


# --- Typographic punctuation ------------------------------------------------
#
# Before the near-miss path stopped certifying, a model that wrote straight
# quotes for a letter's „…“ was accepted as a one-character near miss. With that
# gone, the same harmless difference would have demoted every such quote - and
# German correspondence quotes with „…“ as a matter of course. Folding the
# punctuation is the same kind of normalisation as folding case: it cannot
# change what a sentence says.


@pytest.mark.parametrize(
    "source, quote",
    [
        ("Er sagte: „Ich komme nicht.“", 'Er sagte: "Ich komme nicht."'),
        (
            "Sie schrieb: »Das Paket ist angekommen.«",
            'Sie schrieb: "Das Paket ist angekommen."',
        ),
        (
            "The customer said she won’t accept the delivery.",
            "The customer said she won't accept the delivery.",
        ),
        ("Lieferung am 3.–5. Mai möglich", "Lieferung am 3.-5. Mai möglich"),
        (
            "Die Frist – so der Vermieter – läuft ab.",
            "Die Frist - so der Vermieter - läuft ab.",
        ),
    ],
)
def test_typographic_punctuation_verifies_exactly(source, quote):
    """id: ADR-0007"""
    assert quote_occurs(quote, source)
    assert normalise_for_matching(quote) == normalise_for_matching(source)


def test_folding_punctuation_does_not_let_a_changed_word_through():
    """id: ADR-0007"""
    source = "Er sagte: „Ich komme nicht.“"
    assert not quote_occurs('Er sagte: "Ich komme nun."', source)


def test_each_failure_reason_is_captioned_as_what_it_is():
    """A one-letter change is not a paraphrase, and a reader must be told which it is.

    id: ADR-0007
    """
    from email_to_disk.analysis.render import _grade_caveat
    from email_to_disk.analysis.verify import PARTIAL_WORD_REASON, QUOTE_REASON
    from email_to_disk.analysis.schema import NEAR_MISS_REASON

    near_miss = _grade_caveat(False, 0.5, CUT, NEAR_MISS_REASON)
    partial = _grade_caveat(False, 1.0, CUT, PARTIAL_WORD_REASON)
    paraphrase = _grade_caveat(False, 0.9, CUT, QUOTE_REASON)

    assert "one character" in near_miss and "paraphrased" not in near_miss
    assert "inside a longer word" in partial and "paraphrased" not in partial
    assert "paraphrased" in paraphrase


def _regex_rule(needle: str, haystack: str) -> bool:
    """The word-boundary rule as a regex, the form it had before it became a scan."""
    pattern = re.escape(needle)
    if re.match(r"\w", needle[0]):
        pattern = r"(?<!\w)" + pattern
    if re.match(r"\w", needle[-1]):
        pattern += r"(?!\w)"
    return re.search(pattern, haystack) is not None


def test_the_boundary_scan_agrees_with_the_regex_rule_it_replaced():
    """Same verdict as `(?<!\\w)…(?!\\w)` on every pair, overlapping occurrences included.

    id: ADR-0007
    """
    from random import Random

    from email_to_disk.analysis.verify import occurs_normalised

    rng = Random(40)
    alphabet = "ab_1 .,-ßéǗ­?٣日"
    for _ in range(4000):
        haystack = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 14)))
        if haystack and rng.random() < 0.7:
            start = rng.randrange(len(haystack))
            needle = haystack[start : start + rng.randint(1, 5)]
        else:
            needle = "".join(rng.choice(alphabet) for _ in range(rng.randint(1, 3)))
        expected = bool(needle) and needle in haystack and _regex_rule(needle, haystack)
        assert occurs_normalised(needle, haystack) == expected, (needle, haystack)


# ---------------------------------------------------------------------------
# Bug 91: a quote that wraps across two ``>``-quoted lines
# ---------------------------------------------------------------------------

#: The body from the bug's evidence: the sentence wraps inside the quoted block.
WRAPPED_BODY = (
    "Ok.\n\nAm 07.06.2018 um 10:00 schrieb Anna:\n"
    "> ich habe die Miete fuer Juni\n"
    "> am 05.06.2018 ueberwiesen.\n"
)
WRAPPED_QUOTE = "ich habe die Miete fuer Juni am 05.06.2018 ueberwiesen"
#: An inline reply: the replier's own line sits directly above the first quoted line.
INLINE_BODY = (
    "Danke, das passt so.\n"
    "> ich habe die Miete fuer Juni\n"
    "> am 05.06.2018 ueberwiesen.\n"
)


def _mail_unit(tmp_path: Path, body: str, *, kind: str | None = None):
    """A synthetic unit in tmp_path, loaded as verification reads it."""
    from email_to_disk.archive.storage import ArchiveStorage
    from email_to_disk.archive.units import UNIT_METADATA_FILENAME

    unit_dir = tmp_path / "archive" / "2018-06" / "2018-06-07_1000_Miete_1001"
    unit_dir.mkdir(parents=True)
    (unit_dir / BODY).write_text(body, encoding="utf-8")
    if kind is not None:
        (unit_dir / UNIT_METADATA_FILENAME).write_text(
            json.dumps({"kind": kind}), encoding="utf-8"
        )
    return ArchiveStorage(tmp_path / "archive", zone="Europe/Berlin").load_unit(
        unit_dir
    )


def _verified_in_unit(unit, *quotes: str) -> tuple[Event, ...]:
    """Each quote checked through `verify_analysis`, as summarize and reverify call it."""
    from email_to_disk.analysis.quoted_readings import marker_free_readings

    return verify_analysis(
        _analysis(events=tuple(_event(q) for q in quotes)),
        unit.source_documents(),
        fuzzy_threshold=0.92,
        readings=marker_free_readings(unit),
    ).events


def test_a_quote_wrapping_across_two_quoted_lines_verifies_exactly(tmp_path: Path):
    """id: ADR-0007"""
    (record,) = _verified_in_unit(_mail_unit(tmp_path, WRAPPED_BODY), WRAPPED_QUOTE)

    assert record.verified is True
    assert record.overlap == 1.0
    assert record.verification_reason == ""


def test_a_short_quote_across_the_wrap_verifies_too(tmp_path: Path):
    """Under the near-miss floor, so it used to fail as a plain ``quote``.

    id: ADR-0007
    """
    (record,) = _verified_in_unit(_mail_unit(tmp_path, WRAPPED_BODY), "Juni am 05.06")

    assert record.verified is True


@pytest.mark.parametrize(
    "quote",
    [
        pytest.param(
            "ich habe die Miete fuer Juli am 05.06.2018 ueberwiesen", id="one-letter"
        ),
        pytest.param(
            "ich habe die Miete fuer Juni am 06.06.2018 ueberwiesen", id="one-digit"
        ),
        pytest.param(
            "ich habe die Miete fuer Juni nicht am 05.06.2018 ueberwiesen",
            id="inserted",
        ),
    ],
)
def test_a_changed_quote_across_the_wrap_stays_unverified(tmp_path: Path, quote: str):
    """id: ADR-0007"""
    (record,) = _verified_in_unit(_mail_unit(tmp_path, WRAPPED_BODY), quote)

    assert record.verified is False
    assert record.overlap < 1.0


def test_a_one_letter_change_across_the_wrap_is_still_graded_a_near_miss(
    tmp_path: Path,
):
    """The reason comes from the file as before; a reading can only add a verdict.

    id: ADR-0007
    """
    (record,) = _verified_in_unit(
        _mail_unit(tmp_path, WRAPPED_BODY),
        "ich habe die Miete fuer Juli am 05.06.2018 ueberwiesen",
    )

    assert record.verification_reason == "near-miss"
    assert _grade(record) is VerificationGrade.NEAR_MISS


def test_a_quote_joining_the_repliers_line_to_the_quoted_line_does_not_verify(
    tmp_path: Path,
):
    """One quoted block at a time: stripping every marker would make this "verbatim".

    id: ADR-0007
    """
    unit = _mail_unit(tmp_path, INLINE_BODY)
    joined, wrapped = _verified_in_unit(
        unit, "das passt so. ich habe die Miete fuer Juni", WRAPPED_QUOTE
    )

    assert joined.verified is False
    assert wrapped.verified is True


def test_a_partial_word_across_the_wrap_does_not_verify(tmp_path: Path):
    """id: ADR-0007"""
    (record,) = _verified_in_unit(
        _mail_unit(tmp_path, WRAPPED_BODY),
        "habe die Miete fuer Juni am 05.06.2018 ueberwies",
    )

    assert record.verified is False


def test_without_readings_the_verifier_reads_the_file_as_before():
    """``readings`` is opt-in: the same call without it is the old near miss.

    id: ADR-0007
    """
    record = _checked(WRAPPED_QUOTE, WRAPPED_BODY)

    assert record.verified is False
    assert record.verification_reason == "near-miss"


def test_action_items_and_participants_read_the_quoted_block_too(tmp_path: Path):
    """id: ADR-0007"""
    from email_to_disk.analysis.quoted_readings import marker_free_readings

    unit = _mail_unit(tmp_path, WRAPPED_BODY)
    item = ActionItem(
        description="x",
        owner="",
        due=None,
        source=SourceRef(file=BODY, quote=WRAPPED_QUOTE),
    )
    person = Participant(
        name="Anna",
        address="",
        role="sender",
        provenance=ParticipantSource.DOCUMENT.value,
        source=SourceRef(file=BODY, quote=WRAPPED_QUOTE),
    )
    checked = verify_analysis(
        _analysis(action_items=(item,), participants=(person,)),
        unit.source_documents(),
        readings=marker_free_readings(unit),
    )

    assert checked.action_items[0].verified is True
    assert checked.participants[0].verified is True


def test_only_a_mail_body_is_read_without_its_markers(tmp_path: Path):
    """A chat body is cut by its own rules; a ``>`` a speaker typed stays in the text.

    id: ADR-0007
    """
    from email_to_disk.analysis.quoted_readings import marker_free_readings

    assert (
        marker_free_readings(_mail_unit(tmp_path / "chat", WRAPPED_BODY, kind="chat"))
        == {}
    )
    assert (
        marker_free_readings(_mail_unit(tmp_path / "mail", "Kein Zitat hier.\n")) == {}
    )


def test_reverify_verifies_a_stored_wrapped_quote_without_the_model(
    tmp_path: Path, settings_for, monkeypatch
):
    """An existing archive takes the fix with ``reverify`` alone.

    id: ADR-0007
    """
    from email_to_disk.analysis import store
    from email_to_disk.analysis.pipeline import reverify_mailbox

    def no_model(*args, **kwargs):  # pragma: no cover - only reached on failure
        raise AssertionError("reverify must not build a provider")

    monkeypatch.setattr("email_to_disk.analysis.pipeline.create_provider", no_model)
    unit = _mail_unit(tmp_path, WRAPPED_BODY)
    stored = verify_analysis(
        _analysis(events=(_event(WRAPPED_QUOTE),)), unit.source_documents()
    )
    assert (
        stored.events[0].verification_reason == "near-miss"
    )  # as the old verifier stored it
    store.save(unit.unit_dir, stored)

    assert reverify_mailbox(settings_for(tmp_path / "archive")) == 1

    record = store.load(unit.unit_dir).events[0]
    assert record.verified is True
    assert record.overlap == 1.0
