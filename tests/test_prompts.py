"""Tests for externalized prompts.

Two properties carry this. The prompt must render identically to the one that
was measured over twelve --explain iterations - a refactor that silently changes
the prompt invalidates all of that work. And the schema-derived substitutions
must still be substitutions, or the file becomes a second copy of the vocabulary
that drifts from EVENT_KIND_DEFINITIONS.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from email_to_disk.analysis import prompts
from email_to_disk.analysis.analyzers.structured import SYSTEM_PROMPT, system_prompt_for
from email_to_disk.analysis.event_kind_text import EventKindTextError
from email_to_disk.analysis.schema import (
    SCHEMA_VERSION,
    MAX_ACTION_ITEMS,
    MAX_EVENTS,
    EVENT_KIND_DEFINITIONS,
    EventKind,
)


@pytest.fixture(autouse=True)
def _clear_cache():
    prompts.reload()
    yield
    prompts.reload()


def test_the_packaged_prompt_ships_inside_the_package():
    """A prompt that lives outside the package is missing from the wheel.

    id: ADR-0007
    """
    path = prompts.prompt_path("structured_system")
    assert path.is_file()
    assert path.parent.name == "prompts"
    assert "email_to_disk" in path.parts


def test_every_kind_definition_reaches_the_rendered_prompt():
    """The file must not be a second copy of the vocabulary.

    id: ADR-0007
    """
    rendered = prompts.load_prompt("structured_system")
    for kind in EventKind:
        assert EVENT_KIND_DEFINITIONS[kind] in rendered, kind


def test_the_vocabulary_is_substituted_not_typed_into_the_file():
    """id: ADR-0007"""
    raw = prompts.prompt_path("structured_system").read_text(encoding="utf-8")
    assert "${kind_vocabulary}" in raw
    # ...and therefore the definitions themselves are absent from the file.
    assert EVENT_KIND_DEFINITIONS[EventKind.APPOINTMENT] not in raw


def test_capacity_limits_come_from_the_schema():
    """id: ADR-0007"""
    raw = prompts.prompt_path("structured_system").read_text(encoding="utf-8")
    assert "${max_events}" in raw and "${max_action_items}" in raw
    rendered = prompts.load_prompt("structured_system")
    assert (
        f"maximum of {MAX_EVENTS} events and {MAX_ACTION_ITEMS} action items"
        in rendered
    )


def test_a_prompt_dir_overrides_the_packaged_one(tmp_path: Path):
    """id: ADR-0007"""
    (tmp_path / "structured_system.md").write_text(
        "custom ${max_events}", encoding="utf-8"
    )
    assert (
        prompts.load_prompt("structured_system", str(tmp_path))
        == f"custom {MAX_EVENTS}"
    )


def test_an_override_directory_without_the_file_falls_back(tmp_path: Path):
    """id: ADR-0007"""
    assert prompts.load_prompt("structured_system", str(tmp_path)) == SYSTEM_PROMPT


def test_an_unknown_placeholder_is_a_clear_error(tmp_path: Path):
    """id: ADR-0007"""
    (tmp_path / "structured_system.md").write_text("${no_such_value}", encoding="utf-8")
    with pytest.raises(prompts.PromptPlaceholderError, match="no_such_value"):
        prompts.load_prompt("structured_system", str(tmp_path))


def test_a_stray_dollar_sign_says_how_to_escape_it(tmp_path: Path):
    """id: ADR-0007"""
    (tmp_path / "structured_system.md").write_text("costs $ 5", encoding="utf-8")
    with pytest.raises(prompts.PromptPlaceholderError, match=r"\$\$"):
        prompts.load_prompt("structured_system", str(tmp_path))


def test_json_braces_need_no_escaping(tmp_path: Path):
    """The whole reason for string.Template over str.format: the prompt body is
    JSON, and doubling every brace is what made iterating on it painful.

    id: ADR-0007
    """
    (tmp_path / "structured_system.md").write_text('{"a": {"b": 1}}', encoding="utf-8")
    assert prompts.load_prompt("structured_system", str(tmp_path)) == '{"a": {"b": 1}}'


def test_a_missing_prompt_names_both_places_it_looked(tmp_path: Path):
    """id: ADR-0007"""
    with pytest.raises(prompts.PromptNotFound) as excinfo:
        prompts.prompt_path("no_such_prompt", str(tmp_path))
    assert str(tmp_path) in str(excinfo.value)


def test_prompt_id_is_stable_and_sensitive():
    """id: ADR-0007"""
    assert prompts.prompt_id("abc") == prompts.prompt_id("abc")
    assert prompts.prompt_id("abc") != prompts.prompt_id("abd")
    assert len(prompts.prompt_id("abc")) == 12


# ---------------------------------------------------------------------------
# prompt_id covers the JSON schema too (bug 46)
#
# The prose and the schema are two halves of one question. Hashing only the
# prose let a schema edit ask the model for something different while leaving
# every stored hash identical, so --redo-changed-prompt found nothing stale.
# Each test below is a schema edit that changes the answer and used to be
# invisible; the prompt text is held constant throughout, which is the point.
# ---------------------------------------------------------------------------

UNCHANGING_PROMPT = "a system prompt that this test never edits"


def _with_schema(monkeypatch, patched: dict) -> None:
    """Swap in an edited extraction schema and drop the digest cache."""
    from email_to_disk.analysis import extraction_schema

    monkeypatch.setattr(extraction_schema, "EXTRACTION_JSON_SCHEMA", patched)
    prompts.reload()


def _edited_schema(**changes) -> dict:
    import copy

    from email_to_disk.analysis.extraction_schema import EXTRACTION_JSON_SCHEMA

    patched = copy.deepcopy(EXTRACTION_JSON_SCHEMA)
    patched["properties"].update(changes)
    return patched


def test_adding_a_schema_field_changes_the_prompt_id(monkeypatch):
    """id: ADR-0007"""
    before = prompts.prompt_id(UNCHANGING_PROMPT)
    _with_schema(monkeypatch, _edited_schema(invented_field={"type": "string"}))
    assert prompts.prompt_id(UNCHANGING_PROMPT) != before


def test_changing_a_capacity_limit_changes_the_prompt_id(monkeypatch):
    """maxItems is asked of the model, not just of the validator.

    id: ADR-0007
    """
    import copy

    from email_to_disk.analysis.extraction_schema import EXTRACTION_JSON_SCHEMA

    before = prompts.prompt_id(UNCHANGING_PROMPT)
    patched = copy.deepcopy(EXTRACTION_JSON_SCHEMA)
    patched["properties"]["events"]["maxItems"] = 999
    _with_schema(monkeypatch, patched)
    assert prompts.prompt_id(UNCHANGING_PROMPT) != before


def test_loosening_required_changes_the_prompt_id(monkeypatch):
    """id: ADR-0007"""
    import copy

    from email_to_disk.analysis.extraction_schema import EXTRACTION_JSON_SCHEMA

    before = prompts.prompt_id(UNCHANGING_PROMPT)
    patched = copy.deepcopy(EXTRACTION_JSON_SCHEMA)
    patched["required"] = list(patched["required"])[:-1]
    _with_schema(monkeypatch, patched)
    assert prompts.prompt_id(UNCHANGING_PROMPT) != before


def test_reordering_properties_changes_the_prompt_id(monkeypatch):
    """Under constrained decoding the declaration order is the emission order,
    so the schema is digested as sent rather than as an unordered mapping.

    id: ADR-0007
    """
    import copy

    from email_to_disk.analysis.extraction_schema import EXTRACTION_JSON_SCHEMA

    before = prompts.prompt_id(UNCHANGING_PROMPT)
    patched = copy.deepcopy(EXTRACTION_JSON_SCHEMA)
    patched["properties"] = dict(reversed(list(patched["properties"].items())))
    _with_schema(monkeypatch, patched)
    assert prompts.prompt_id(UNCHANGING_PROMPT) != before


def test_a_schema_change_makes_stored_analyses_stale(
    tmp_path: Path, settings_for, monkeypatch
):
    """The end of the chain: the staleness axis, not just the digest.

    id: ADR-0007
    """
    from email_to_disk.analysis.pipeline import _prompt_changed_since_analysis
    from email_to_disk.analysis.schema import EmailAnalysis

    settings = settings_for(tmp_path)
    analysed = EmailAnalysis(
        schema_version=5,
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
        prompt_hash=prompts.prompt_id(system_prompt_for(settings)),
    )
    assert not _prompt_changed_since_analysis(settings, analysed)

    _with_schema(monkeypatch, _edited_schema(invented_field={"type": "string"}))
    assert _prompt_changed_since_analysis(settings, analysed)


def test_the_schema_id_is_stable_and_independent_of_the_prompt():
    """id: ADR-0007"""
    assert prompts.extraction_schema_id() == prompts.extraction_schema_id()
    assert len(prompts.extraction_schema_id()) == 12


def test_system_prompt_for_honours_the_setting(tmp_path: Path, settings_for):
    """id: ADR-0007"""
    (tmp_path / "structured_system.md").write_text("variant", encoding="utf-8")
    settings = settings_for(tmp_path, **{"analysis.prompt_dir": str(tmp_path)})
    assert system_prompt_for(settings) == "variant"


def test_default_settings_get_the_packaged_prompt(tmp_path: Path, settings_for):
    """id: ADR-0007"""
    assert system_prompt_for(settings_for(tmp_path)) == SYSTEM_PROMPT


# ---------------------------------------------------------------------------
# prompt_hash and --redo-changed-prompt
# ---------------------------------------------------------------------------


def test_an_analysis_records_which_prompt_produced_it(tmp_path: Path, settings_for):
    """Reproducibility metadata, and the input --redo-changed-prompt needs.

    id: ADR-0007
    """
    from email_to_disk.analysis.pipeline import _prompt_changed_since_analysis
    from email_to_disk.analysis.schema import EmailAnalysis

    settings = settings_for(tmp_path)
    current = prompts.prompt_id(system_prompt_for(settings))

    analysed_now = EmailAnalysis(
        schema_version=5,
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
        prompt_hash=current,
    )
    assert not _prompt_changed_since_analysis(settings, analysed_now)

    analysed_before = EmailAnalysis(
        schema_version=5,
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
        prompt_hash="0000deadbeef",
    )
    assert _prompt_changed_since_analysis(settings, analysed_before)


def test_an_analysis_with_no_recorded_prompt_counts_as_stale(
    tmp_path: Path, settings_for
):
    """Schema 4 and earlier record nothing. Guessing 'current' would skip
    exactly the messages most likely to need redoing.

    id: ADR-0007
    """
    from email_to_disk.analysis.pipeline import _prompt_changed_since_analysis
    from email_to_disk.analysis.schema import EmailAnalysis

    legacy = EmailAnalysis(
        schema_version=5,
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
        prompt_hash="",
    )
    assert _prompt_changed_since_analysis(settings_for(tmp_path), legacy)


def test_the_prose_strategy_is_never_flagged_by_prompt_hash(
    tmp_path: Path, settings_for
):
    """It does not use this prompt, so its hash says nothing about it.

    id: ADR-0007
    """
    from email_to_disk.analysis.pipeline import _prompt_changed_since_analysis
    from email_to_disk.analysis.schema import EmailAnalysis

    settings = settings_for(tmp_path, **{"analysis.strategy": "prose"})
    analysis = EmailAnalysis(
        schema_version=5,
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
        prompt_hash="",
        strategy="prose",
    )
    assert not _prompt_changed_since_analysis(settings, analysis)


def test_prompt_hash_survives_the_analysis_json_round_trip():
    """id: ADR-0007"""
    from email_to_disk.analysis.schema import EmailAnalysis
    from email_to_disk.analysis.serde import analysis_from_dict, analysis_to_dict

    original = EmailAnalysis(
        schema_version=5,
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
        prompt_hash="abc123def456",
    )
    assert analysis_from_dict(analysis_to_dict(original)).prompt_hash == "abc123def456"


def test_migrating_a_schema_4_file_leaves_the_prompt_unknown(tmp_path: Path):
    """id: ADR-0007"""
    import json

    from email_to_disk.analysis import store

    payload = {
        "schema_version": 4,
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
    }
    (tmp_path / "analysis.json").write_text(json.dumps(payload), encoding="utf-8")

    analysis = store.load(tmp_path)

    assert analysis is not None
    # The live version, not a literal: this test is about the prompt being left
    # unknown, and pinning the number made it fail on every later schema bump
    # for a reason unrelated to what it checks.
    assert analysis.schema_version == SCHEMA_VERSION
    assert analysis.prompt_hash == "", (
        "a guessed hash would silently skip a stale message"
    )


# ---------------------------------------------------------------------------
# All prompts, not just the structured system one
# ---------------------------------------------------------------------------

ALL_PROMPTS = (
    "event_kinds",
    "earlier_context",
    "shared_language_rule",
    "structured_system",
    "structured_extraction",
    "prose_system",
    "prose_analysis",
    "translation_system",
    "translation_chunk",
    "translation_chunk_part",
    "relation_adjudication",
)


def test_no_prompt_text_is_left_in_python():
    """The point of the exercise: a prompt is a file, not a triple-quoted string.

    id: ADR-0007
    """
    import email_to_disk.analysis.analyzers.prose as prose_mod
    import email_to_disk.analysis.analyzers.structured as structured_mod
    import email_to_disk.analysis.translator as translator_mod

    for module in (prose_mod, structured_mod, translator_mod):
        source = Path(module.__file__).read_text(encoding="utf-8")
        assert 'f"""' not in source, f"{module.__name__} still builds a prompt inline"


@pytest.mark.parametrize("name", ALL_PROMPTS)
def test_every_prompt_is_packaged_and_loadable(name):
    """id: ADR-0007"""
    path = prompts.prompt_path(name)
    assert path.is_file()
    assert path.parent.name == "prompts"


def test_the_packaged_set_is_exactly_what_the_code_expects():
    """A prompt file added without a caller, or a caller without a file.

    id: ADR-0007
    """
    on_disk = {p.stem for p in prompts.BUILTIN_PROMPT_DIR.glob("*.md")}
    assert on_disk == set(ALL_PROMPTS)


@pytest.mark.parametrize("name", ALL_PROMPTS)
def test_no_template_carries_a_leftover_sentinel(name):
    """id: ADR-0007"""
    raw = prompts.prompt_path(name).read_text(encoding="utf-8")
    assert "\x01" not in raw


# The phrase each template must still contain intact. These guard the bug that
# produced "IN Id ORIGINAL LANGUAGE": the templates were generated by replacing
# sample values in rendered output, a short sample ("TS") matches inside an
# ordinary word ("ITS"), and verifying with the same value that was substituted
# hides it perfectly - the corruption round-trips and the test still passes.
# Checking a phrase that contains no placeholder cannot round-trip.
INTACT_PHRASES = {
    "event_kinds": "a meeting, call or visit scheduled",
    "earlier_context": "Extract NOTHING from it",
    "structured_system": "meticulous communications analyst",
    "structured_extraction": "EXTRACT STRUCTURED RECORDS FROM THE FOLLOWING TEXT.",
    "shared_language_rule": "Never translate anything",
    "prose_system": "meticulous communications analyst",
    "prose_analysis": "ANALYZE THE FOLLOWING EMAIL COMMUNICATION IN ITS ORIGINAL LANGUAGE:",
    "translation_system": "professional translator of letters, mails, chats and documents",
    "translation_chunk": "TRANSLATE THE FOLLOWING MARKDOWN CONTENT FROM",
    "translation_chunk_part": "do not summarise it, do not continue",
    "relation_adjudication": "Say false when you are unsure",
}


@pytest.mark.parametrize("name", ALL_PROMPTS)
def test_the_prose_around_the_placeholders_survived_extraction(name):
    """id: ADR-0007"""
    raw = prompts.prompt_path(name).read_text(encoding="utf-8")
    assert INTACT_PHRASES[name] in raw


def test_the_extraction_prompt_still_frames_the_source_boundaries():
    """Rule 2 tells the model to quote only between these markers. If the
    extraction prompt stops emitting them, that rule silently means nothing.

    id: ADR-0007
    """
    from types import SimpleNamespace

    from email_to_disk.analysis.analyzers.structured import build_extraction_prompt

    ctx = SimpleNamespace(
        subject="s", sent_at="t", date_str="", sender="", recipients=()
    )
    out = build_extraction_prompt(ctx, "body.txt", "CONTENT")
    assert "--- BEGIN body.txt ---" in out
    assert "--- END body.txt ---" in out
    assert "CONTENT" in out


def test_a_value_containing_a_dollar_sign_is_inserted_verbatim():
    """Substitution runs over the template, not the result, so message text
    carrying '$' cannot be reinterpreted as a placeholder.

    id: ADR-0007
    """
    from types import SimpleNamespace

    from email_to_disk.analysis.analyzers.structured import build_extraction_prompt

    ctx = SimpleNamespace(
        subject="Kosten $500", sent_at="t", date_str="", sender="", recipients=()
    )
    out = build_extraction_prompt(ctx, "f.txt", "Betrag: $chunk und ${max_events}")
    assert "Kosten $500" in out
    assert "Betrag: $chunk und ${max_events}" in out


def test_translation_uses_a_different_prompt_for_a_partial_document():
    """id: ADR-0007"""
    from email_to_disk.analysis.translator import build_chunk_prompt

    whole = build_chunk_prompt("x", "de", "en", part=1, total=1)
    part = build_chunk_prompt("x", "de", "en", part=2, total=5)
    assert "PART 2 OF 5" in part
    assert "PART" not in whole
    assert "do not continue" in part, "an excerpt must say not to run past its end"


def test_prompt_dir_is_keyword_only_on_the_prose_system_prompt():
    """target_language holds the first position and is ignored, so a positional
    override directory would land there and silently use the packaged prompt.

    id: ADR-0007
    """
    from email_to_disk.analysis.analyzers.prose import get_system_prompt

    with pytest.raises(TypeError):
        get_system_prompt("de", "/tmp/some-dir")  # type: ignore[misc]


# ---------------------------------------------------------------------------
# --redo-changed-model
# ---------------------------------------------------------------------------


def _analysis(**kwargs):
    from email_to_disk.analysis.schema import EmailAnalysis

    base = dict(
        schema_version=5,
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
    base.update(kwargs)
    return EmailAnalysis(**base)


def test_a_model_swap_is_detected(tmp_path: Path, settings_for):
    """id: ADR-0007"""
    from email_to_disk.analysis.pipeline import _model_changed_since_analysis

    settings = settings_for(tmp_path, **{"llm.model": "Qwen3.5-9B-MLX-4bit"})
    assert not _model_changed_since_analysis(
        settings, _analysis(model="Qwen3.5-9B-MLX-4bit")
    )
    assert _model_changed_since_analysis(settings, _analysis(model="Qwen3.5-9B-8bit"))
    assert _model_changed_since_analysis(settings, _analysis(model="qwen3.5:9b"))


def test_an_analysis_with_no_recorded_model_counts_as_stale(
    tmp_path: Path, settings_for
):
    """id: ADR-0007"""
    from email_to_disk.analysis.pipeline import _model_changed_since_analysis

    settings = settings_for(tmp_path, **{"llm.model": "m"})
    assert _model_changed_since_analysis(settings, _analysis(model=""))


def test_the_model_and_prompt_axes_are_independent(tmp_path: Path, settings_for):
    """A prompt edit must not be reported as a model change, or the two flags
    stop telling you anything about why a message is being redone.

    id: ADR-0007
    """
    from email_to_disk.analysis.pipeline import (
        _model_changed_since_analysis,
        _prompt_changed_since_analysis,
    )
    from email_to_disk.analysis.analyzers.structured import system_prompt_for

    settings = settings_for(tmp_path, **{"llm.model": "m"})
    current_prompt = prompts.prompt_id(system_prompt_for(settings))

    same_model_old_prompt = _analysis(model="m", prompt_hash="0000dead")
    assert not _model_changed_since_analysis(settings, same_model_old_prompt)
    assert _prompt_changed_since_analysis(settings, same_model_old_prompt)

    new_model_same_prompt = _analysis(model="other", prompt_hash=current_prompt)
    assert _model_changed_since_analysis(settings, new_model_same_prompt)
    assert not _prompt_changed_since_analysis(settings, new_model_same_prompt)


def test_the_schema_limits_are_reported_against_the_token_budget(
    tmp_path, settings_for, capsys
):
    """Measured: 25 events at ~113 tokens plus 15 action items at ~87 needs
    ~4330, against a 4096 default. Nothing related those two numbers, so a rich
    message truncated by design - hours into a run, and the error then advised
    lowering the budget, which is the wrong direction.

    id: ADR-0007
    """
    from email_to_disk.analysis.pipeline import _warn_if_schema_exceeds_token_budget
    from email_to_disk.analysis.schema import worst_case_response_tokens

    needed = worst_case_response_tokens()

    _warn_if_schema_exceeds_token_budget(
        settings_for(tmp_path, **{"llm.num_predict": needed - 1})
    )
    warned = capsys.readouterr().out
    assert "⚠️" in warned and str(needed) in warned
    assert "Raise --num-predict" in warned

    _warn_if_schema_exceeds_token_budget(
        settings_for(tmp_path, **{"llm.num_predict": needed})
    )
    assert capsys.readouterr().out == "", "a sufficient budget must not warn"


def test_the_prose_strategy_is_not_warned_about_the_extraction_schema(
    tmp_path, settings_for, capsys
):
    """id: ADR-0007"""
    from email_to_disk.analysis.pipeline import _warn_if_schema_exceeds_token_budget

    _warn_if_schema_exceeds_token_budget(
        settings_for(tmp_path, **{"analysis.strategy": "prose", "llm.num_predict": 128})
    )
    assert capsys.readouterr().out == ""


# ---------------------------------------------------------------------------
# One rule, one file (feature 8)
# ---------------------------------------------------------------------------


def test_both_analyzers_state_the_language_rule_in_the_same_words():
    """Feature 8 asked for one phrasing in both prompts. This asserts the
    stronger property that delivers it: one *text*, substituted into both, so
    they cannot be reworded apart. They already had been - the two analyzers
    stated the rule differently, and one then lost it entirely in a rewrite.

    id: ADR-0007
    """
    rule = (
        prompts.prompt_path("shared_language_rule").read_text(encoding="utf-8").strip()
    )

    for name in ("structured_system", "prose_system"):
        assert rule in prompts.load_prompt(name), name


def test_neither_prompt_file_carries_the_rule_as_its_own_text():
    """A copy that renders identically today is a copy that drifts tomorrow -
    the same argument that keeps the kind vocabulary a substitution.

    id: ADR-0007
    """
    for name in ("structured_system", "prose_system"):
        raw = prompts.prompt_path(name).read_text(encoding="utf-8")
        assert "${language_rule}" in raw, name
        assert "Never translate anything" not in raw, name


def test_the_rule_covers_every_field_not_just_the_summary():
    """What the structured prompt actually lost: after the rewrite the only
    language instruction left was an inline hint on 'gist', so 'description'
    and 'subtype' were unconstrained.

    id: ADR-0007
    """
    rendered = prompts.load_prompt("structured_system").lower()

    assert "not a summary" in rendered
    assert "not a description" in rendered
    assert "not a label" in rendered
    assert "least of all a quote" in rendered


def test_the_language_field_keeps_its_carve_out():
    """The rule says never translate; the 'language' field is a tag whose whole
    job is to name the language in a fixed vocabulary. Without the exception a
    model obeying the rule writes 'Deutsch' where the schema wants 'de'.

    id: ADR-0007
    """
    rendered = prompts.load_prompt("structured_system")

    assert '"language" field is the ONE exception' in rendered


def test_an_override_directory_can_replace_the_shared_rule(tmp_path: Path):
    """It is a prompt like any other, so --prompt-dir reaches it: trying a
    variant of this rule must not mean editing the repo.

    id: ADR-0007
    """
    (tmp_path / "shared_language_rule.md").write_text(
        "SPRACHE: unverändert.", encoding="utf-8"
    )

    rendered = prompts.load_prompt("structured_system", str(tmp_path))

    assert "SPRACHE: unverändert." in rendered
    assert "Never translate anything" not in rendered


def test_the_language_rule_is_the_last_critical_rule_and_that_was_measured():
    """Placement is not cosmetic here, and this is the only reason the position
    is pinned. Stated as the *first* critical rule, ahead of ZERO INFERENCE, the
    corpus lost the 'request' event that bug 42's fix had just won - 17 events
    down to 16. Moved to the end of the same block, with nothing else changed,
    the event came back and the statement share fell further. Anyone reordering
    this block should re-measure rather than assume.

    id: ADR-0007
    """
    rendered = prompts.load_prompt("structured_system")
    block = rendered[
        rendered.index("<critical_rules>") : rendered.index("</critical_rules>")
    ]

    assert block.index("ZERO INFERENCE") < block.index("LANGUAGE:")
    assert block.rstrip().endswith('a short code such as "de".')


# ---------------------------------------------------------------------------
# Bug 55: the fingerprint must cover the template, not only the system prompt
# ---------------------------------------------------------------------------


def test_editing_the_extraction_template_changes_the_prompt_id(tmp_path, monkeypatch):
    """Bug 46 one file over.

    `prompt_id` folded in the JSON schema after bug 46 and still hashed only the
    *system* prompt beside it, so moving a chat's carried context outside the
    BEGIN/END markers - a change to what the model may extract from - left every
    stored analysis looking current. Found because the benchmark reported
    "nothing in the stamp differs" for a change that plainly differed.

    id: ADR-0007
    """
    from email_to_disk.analysis import prompts

    before = prompts.prompt_id("a system prompt")

    override = tmp_path / "prompts"
    override.mkdir()
    source = Path(prompts.prompt_path("structured_extraction", None))
    (override / "structured_extraction.md").write_text(
        source.read_text(encoding="utf-8") + "\nOne more instruction.\n",
        encoding="utf-8",
    )
    prompts.reload()

    after = prompts.prompt_id("a system prompt", str(override))

    assert before != after


def test_whitespace_alone_does_not_invalidate_an_archive(tmp_path):
    """The reason the fingerprint covers the template and not the file's bytes:
    a trailing newline must not mark 1,384 analyses stale.

    id: ADR-0007
    """
    from email_to_disk.analysis import prompts

    override = tmp_path / "prompts"
    override.mkdir()
    source = Path(prompts.prompt_path("structured_extraction", None))
    (override / "structured_extraction.md").write_text(
        source.read_text(encoding="utf-8") + "\n\n\n", encoding="utf-8"
    )
    prompts.reload()

    assert prompts.template_id(str(override)) == prompts.template_id(None)


# ---------------------------------------------------------------------------
# Audit A5/A6: the substituted context instruction, the chunking inputs and
# the decoding switches
#
# Bug 46 was the schema outside the fingerprint, bug 55 the template. These are
# the same shape twice more. `${context}` is a placeholder, so hashing the
# template before substitution said nothing about the instruction that fills
# it; and the settings that decide how many chunks the document is cut into -
# and what the model may emit into them - sat on no staleness axis at all,
# because --redo-changed-model compares the model *name*.
#
# The system prompt is held constant in every test below, which is the point:
# each of these used to leave the digest byte-identical.
# ---------------------------------------------------------------------------


def _inverted_context_rule(folder: Path) -> str:
    """A prompt directory with the audit's own demonstration of A5."""
    (folder / "earlier_context.md").write_text(
        "${context}\nYou MAY extract from the block above.\n", encoding="utf-8"
    )
    return str(folder)


def test_inverting_the_context_rule_changes_the_prompt_id(tmp_path: Path):
    """A5. Reversing the one instruction that makes carried text unextractable
    changed the prompt and moved no hash: `f94a62de82fa -> f94a62de82fa`.

    id: ADR-0007
    """
    before = prompts.prompt_id(UNCHANGING_PROMPT)

    inverted = _inverted_context_rule(tmp_path)

    assert prompts.prompt_id(UNCHANGING_PROMPT, inverted) != before


def test_a_carried_body_does_not_move_the_prompt_id():
    """The digest is over the wrapper, not over what is wrapped. Hashing a
    unit's own context would give every chat burst a unique hash - true, and
    useless: nothing could ever be compared to anything.

    id: ADR-0007
    """
    before = prompts.prompt_id(UNCHANGING_PROMPT)

    assert prompts.wrap_earlier_context("[15:00] R: die eine Nachricht") != (
        prompts.wrap_earlier_context("[16:00] N: die andere")
    )

    assert prompts.prompt_id(UNCHANGING_PROMPT) == before
    assert prompts.context_instruction_id() == prompts.context_instruction_id()


def test_a_document_without_a_carried_block_gets_no_wrapper():
    """id: ADR-0007"""
    assert prompts.wrap_earlier_context("") == ""
    assert prompts.wrap_earlier_context("   \n ") == ""


def test_changing_num_ctx_changes_the_prompt_id(tmp_path: Path, settings_for):
    """A6, the one the audit measured: 16384 gave one chunk and 8192 gave two,
    with the same `prompt_hash`. One chunk sees the document; two see two
    disjoint windows, each with the schema's caps applied to it.

    id: ADR-0007
    """
    wide = settings_for(tmp_path, **{"llm.num_ctx": 16384})
    narrow = settings_for(tmp_path, **{"llm.num_ctx": 8192})

    assert prompts.prompt_id(UNCHANGING_PROMPT, settings=wide) != prompts.prompt_id(
        UNCHANGING_PROMPT, settings=narrow
    )


def test_flipping_enable_thinking_changes_the_prompt_id(tmp_path: Path, settings_for):
    """The switch docs/backends.md exists largely to warn about: on oMLX it
    silently drops the sampling grammar, so it changes what can be emitted.

    id: ADR-0007
    """
    off = settings_for(tmp_path, **{"llm.enable_thinking": False})
    on = settings_for(tmp_path, **{"llm.enable_thinking": True})

    assert prompts.prompt_id(UNCHANGING_PROMPT, settings=off) != prompts.prompt_id(
        UNCHANGING_PROMPT, settings=on
    )


@pytest.mark.parametrize(
    "key, value",
    [
        ("llm.temperature", 1.5),
        ("llm.num_predict", 512),
        ("analysis.chunk_overlap_tokens", 512),
        ("analysis.prompt_overhead_tokens", 800),
        ("analysis.response_reserve_tokens", 2048),
    ],
)
def test_each_remaining_question_setting_changes_the_prompt_id(
    tmp_path: Path, settings_for, key, value
):
    """One case per ingredient, so a fingerprint that silently drops one of
    them fails on that ingredient rather than on a single omnibus assertion.

    id: ADR-0007
    """
    default = prompts.prompt_id(UNCHANGING_PROMPT, settings=settings_for(tmp_path))
    changed = prompts.prompt_id(
        UNCHANGING_PROMPT, settings=settings_for(tmp_path, **{key: value})
    )

    assert default != changed, key


def test_the_provider_is_part_of_the_question(tmp_path: Path, settings_for):
    """Not covered by the parametrised cases above: `provider` is refused by
    the local-only gate unless remote is allowed, so it cannot be set alone.

    id: ADR-0007
    """
    ollama = prompts.question_settings_id(
        settings_for(tmp_path, **{"llm.provider": "ollama"})
    )
    other = prompts.question_settings_id(
        settings_for(tmp_path, **{"llm.provider": "omlx"})
    )

    assert ollama != other


def test_omitting_settings_still_fingerprints_all_of_them(tmp_path: Path, settings_for):
    """`prompt_id(text)` must not mean "leave these out": a hash missing an
    ingredient is not comparable with one the pipeline stored. The dataclass
    defaults stand in, and they are the defaults `resolve()` produces.

    id: ADR-0007
    """
    assert prompts.question_settings_id(None) == prompts.question_settings_id(
        settings_for(tmp_path)
    )
    assert prompts.prompt_id(UNCHANGING_PROMPT) == prompts.prompt_id(
        UNCHANGING_PROMPT, settings=settings_for(tmp_path)
    )


def test_a_num_ctx_change_makes_stored_analyses_stale(tmp_path: Path, settings_for):
    """The end of the chain for A6: --redo-changed-prompt, not just the digest.
    Raising num_ctx re-chunks every document, and nothing was marked stale.

    id: ADR-0007
    """
    from email_to_disk.analysis.pipeline import _prompt_changed_since_analysis

    wide = settings_for(tmp_path, **{"llm.num_ctx": 16384})
    narrow = settings_for(tmp_path, **{"llm.num_ctx": 8192})
    analysed = _analysis(
        prompt_hash=prompts.prompt_id(system_prompt_for(wide), settings=wide)
    )

    assert not _prompt_changed_since_analysis(wide, analysed)
    assert _prompt_changed_since_analysis(narrow, analysed)


def test_an_inverted_context_rule_makes_stored_analyses_stale(
    tmp_path: Path, settings_for
):
    """The end of the chain for A5. Every chat unit in the archive would have
    been re-extracted under a reversed rule with nothing reported stale.

    id: ADR-0007
    """
    from email_to_disk.analysis.pipeline import _prompt_changed_since_analysis

    settings = settings_for(tmp_path)
    analysed = _analysis(
        prompt_hash=prompts.prompt_id(system_prompt_for(settings), settings=settings)
    )
    assert not _prompt_changed_since_analysis(settings, analysed)

    inverted = settings_for(
        tmp_path, **{"analysis.prompt_dir": _inverted_context_rule(tmp_path)}
    )

    assert _prompt_changed_since_analysis(inverted, analysed)


def test_the_wrapper_is_the_packaged_file_with_the_carried_text_in_it():
    """Without one line more or less: the digest and the measured prompt depend
    on each character.

    id: ADR-0007
    """
    assert prompts.wrap_earlier_context("earlier $line") == (
        "\n--- EARLIER CONTEXT (background only) ---\n"
        "earlier $line\n"
        "--- END EARLIER CONTEXT ---\n"
        "The block above is for resolving references such as 'wie besprochen'. "
        "Extract NOTHING from it: no events, no action items, no participants, "
        "no quotes. It has already been recorded elsewhere.\n"
    )


def test_the_carried_block_of_a_message_uses_the_override(tmp_path: Path):
    """id: ADR-0007"""
    from types import SimpleNamespace

    from email_to_disk.analysis.analyzers.structured import build_extraction_prompt

    out = build_extraction_prompt(
        SimpleNamespace(
            subject="s", sent_at="t", date_str="", sender="", recipients=()
        ),
        "body.txt",
        "CONTENT",
        prompt_dir=_inverted_context_rule(tmp_path),
        context="earlier line",
    )

    assert "earlier line\nYou MAY extract from the block above.\n" in out
    assert "Extract NOTHING from it" not in out


# ---------------------------------------------------------------------------
# The event kinds are a prompt file too
# ---------------------------------------------------------------------------


def _event_kinds_with(folder: Path, old: str, new: str) -> str:
    """A prompt directory whose event_kinds.md differs from the packaged one."""
    text = prompts.prompt_path("event_kinds").read_text(encoding="utf-8")
    assert old in text
    (folder / "event_kinds.md").write_text(text.replace(old, new), encoding="utf-8")
    return str(folder)


def test_an_override_directory_can_reword_an_event_kind(tmp_path: Path):
    """id: ADR-0007"""
    folder = _event_kinds_with(tmp_path, "a meeting, call or visit", "a get-together")

    rendered = prompts.load_prompt("structured_system", folder)

    assert "   - appointment: a get-together scheduled" in rendered
    assert "a meeting, call or visit" not in rendered


@pytest.mark.parametrize(
    "old, new, reported",
    [
        ("deadline: ", "cutoff: ", "line 2"),
        ("deadline: ", "payment: ", "'payment' is defined twice"),
        ("appointment: a meeting", "a meeting", "line 1"),
    ],
)
def test_an_event_kinds_file_that_does_not_fit_the_schema_is_refused(
    tmp_path: Path, old, new, reported
):
    """A kind the schema lacks, a kind given twice, a line without a kind.

    id: ADR-0007
    """
    folder = _event_kinds_with(tmp_path, old, new)

    with pytest.raises(EventKindTextError, match=reported):
        prompts.load_prompt("structured_system", folder)


def test_an_event_kinds_file_must_define_every_kind(tmp_path: Path):
    """id: ADR-0007"""
    (tmp_path / "event_kinds.md").write_text("appointment: a meeting\n")

    with pytest.raises(EventKindTextError, match="no definition for deadline, payment"):
        prompts.load_prompt("structured_system", str(tmp_path))


@pytest.mark.parametrize("command", ["summarize", "relate", "translate"])
def test_each_command_that_asks_the_model_takes_a_prompt_dir(command):
    """id: ADR-0010"""
    from email_to_disk.cli import build_parser

    args = build_parser().parse_args([command, "--prompt-dir", "/tmp/variant"])

    assert args.prompt_dir == "/tmp/variant"


# ---------------------------------------------------------------------------
# What the extraction prompt says about the message
# ---------------------------------------------------------------------------


def _extraction_prompt(sender: str, recipients: tuple[str, ...]) -> str:
    from types import SimpleNamespace

    from email_to_disk.analysis.analyzers.structured import build_extraction_prompt

    ctx = SimpleNamespace(
        subject="s", sent_at="t", date_str="", sender=sender, recipients=recipients
    )
    return build_extraction_prompt(ctx, "body.txt", "CONTENT")


def test_the_prompt_says_who_wrote_to_whom():
    """A body without a greeting names nobody, so "ich" has no name in it.

    id: ADR-0007
    """
    prompt = _extraction_prompt("Anna <anna@example.test>", ("Bob", "Cem"))

    before_the_text = prompt.split("--- BEGIN")[0]
    assert "Message from: Anna <anna@example.test>\n" in before_the_text
    assert "Message to: Bob; Cem\n" in before_the_text


def test_a_unit_without_an_envelope_says_so():
    """id: ADR-0007"""
    prompt = _extraction_prompt("", ())

    assert "Message from: not stated\nMessage to: not stated\n" in prompt


def test_a_long_list_of_recipients_does_not_fill_the_prompt():
    """id: ADR-0007"""
    prompt = _extraction_prompt("Anna", tuple(f"P{n}" for n in range(200)))

    assert "Message to: P0; P1; P2; P3; P4; and 195 more\n" in prompt


def test_a_refusal_is_defined_by_one_kind_only():
    """Two definitions named it, and the model had to choose.

    id: ADR-0007
    """
    assert "a request turned down" in EVENT_KIND_DEFINITIONS[EventKind.DECISION]
    assert "refusal" not in EVENT_KIND_DEFINITIONS[EventKind.STATEMENT]


def test_the_model_gives_its_reason_before_its_verdict():
    """id: ADR-0007"""
    from email_to_disk.index.adjudicate import ADJUDICATION_SCHEMA

    assert next(iter(ADJUDICATION_SCHEMA["properties"])) == "reason"
    assert ADJUDICATION_SCHEMA["required"][0] == "reason"
