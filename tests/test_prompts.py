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
from email_to_disk.analysis.schema import (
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
    """A prompt that lives outside the package is missing from the wheel."""
    path = prompts.prompt_path("structured_system")
    assert path.is_file()
    assert path.parent.name == "prompts"
    assert "email_to_disk" in path.parts


def test_every_kind_definition_reaches_the_rendered_prompt():
    """The file must not be a second copy of the vocabulary."""
    rendered = prompts.load_prompt("structured_system")
    for kind in EventKind:
        assert EVENT_KIND_DEFINITIONS[kind] in rendered, kind


def test_the_vocabulary_is_substituted_not_typed_into_the_file():
    raw = prompts.prompt_path("structured_system").read_text(encoding="utf-8")
    assert "${kind_vocabulary}" in raw
    # ...and therefore the definitions themselves are absent from the file.
    assert EVENT_KIND_DEFINITIONS[EventKind.APPOINTMENT] not in raw


def test_capacity_limits_come_from_the_schema():
    raw = prompts.prompt_path("structured_system").read_text(encoding="utf-8")
    assert "${max_events}" in raw and "${max_action_items}" in raw
    rendered = prompts.load_prompt("structured_system")
    assert f"maximum of {MAX_EVENTS} events and {MAX_ACTION_ITEMS} action items" in rendered


def test_a_prompt_dir_overrides_the_packaged_one(tmp_path: Path):
    (tmp_path / "structured_system.md").write_text("custom ${max_events}", encoding="utf-8")
    assert prompts.load_prompt("structured_system", str(tmp_path)) == f"custom {MAX_EVENTS}"


def test_an_override_directory_without_the_file_falls_back(tmp_path: Path):
    assert prompts.load_prompt("structured_system", str(tmp_path)) == SYSTEM_PROMPT


def test_an_unknown_placeholder_is_a_clear_error(tmp_path: Path):
    (tmp_path / "structured_system.md").write_text("${no_such_value}", encoding="utf-8")
    with pytest.raises(prompts.PromptPlaceholderError, match="no_such_value"):
        prompts.load_prompt("structured_system", str(tmp_path))


def test_a_stray_dollar_sign_says_how_to_escape_it(tmp_path: Path):
    (tmp_path / "structured_system.md").write_text("costs $ 5", encoding="utf-8")
    with pytest.raises(prompts.PromptPlaceholderError, match=r"\$\$"):
        prompts.load_prompt("structured_system", str(tmp_path))


def test_json_braces_need_no_escaping(tmp_path: Path):
    """The whole reason for string.Template over str.format: the prompt body is
    JSON, and doubling every brace is what made iterating on it painful."""
    (tmp_path / "structured_system.md").write_text('{"a": {"b": 1}}', encoding="utf-8")
    assert prompts.load_prompt("structured_system", str(tmp_path)) == '{"a": {"b": 1}}'


def test_a_missing_prompt_names_both_places_it_looked(tmp_path: Path):
    with pytest.raises(prompts.PromptNotFound) as excinfo:
        prompts.prompt_path("no_such_prompt", str(tmp_path))
    assert str(tmp_path) in str(excinfo.value)


def test_prompt_id_is_stable_and_sensitive():
    assert prompts.prompt_id("abc") == prompts.prompt_id("abc")
    assert prompts.prompt_id("abc") != prompts.prompt_id("abd")
    assert len(prompts.prompt_id("abc")) == 12


def test_system_prompt_for_honours_the_setting(tmp_path: Path, settings_for):
    (tmp_path / "structured_system.md").write_text("variant", encoding="utf-8")
    settings = settings_for(tmp_path, **{"analysis.prompt_dir": str(tmp_path)})
    assert system_prompt_for(settings) == "variant"


def test_default_settings_get_the_packaged_prompt(tmp_path: Path, settings_for):
    assert system_prompt_for(settings_for(tmp_path)) == SYSTEM_PROMPT


# ---------------------------------------------------------------------------
# prompt_hash and --redo-changed-prompt
# ---------------------------------------------------------------------------


def test_an_analysis_records_which_prompt_produced_it(tmp_path: Path, settings_for):
    """Reproducibility metadata, and the input --redo-changed-prompt needs."""
    from email_to_disk.analysis.pipeline import _prompt_changed_since_analysis
    from email_to_disk.analysis.schema import EmailAnalysis

    settings = settings_for(tmp_path)
    current = prompts.prompt_id(system_prompt_for(settings))

    analysed_now = EmailAnalysis(
        schema_version=5, message_uid="1", sent_at="", subject="", language="",
        participants=(), gist="", events=(), action_items=(), model="m",
        generated_at="", prompt_hash=current,
    )
    assert not _prompt_changed_since_analysis(settings, analysed_now)

    analysed_before = EmailAnalysis(
        schema_version=5, message_uid="1", sent_at="", subject="", language="",
        participants=(), gist="", events=(), action_items=(), model="m",
        generated_at="", prompt_hash="0000deadbeef",
    )
    assert _prompt_changed_since_analysis(settings, analysed_before)


def test_an_analysis_with_no_recorded_prompt_counts_as_stale(tmp_path: Path, settings_for):
    """Schema 4 and earlier record nothing. Guessing 'current' would skip
    exactly the messages most likely to need redoing."""
    from email_to_disk.analysis.pipeline import _prompt_changed_since_analysis
    from email_to_disk.analysis.schema import EmailAnalysis

    legacy = EmailAnalysis(
        schema_version=5, message_uid="1", sent_at="", subject="", language="",
        participants=(), gist="", events=(), action_items=(), model="m",
        generated_at="", prompt_hash="",
    )
    assert _prompt_changed_since_analysis(settings_for(tmp_path), legacy)


def test_the_prose_strategy_is_never_flagged_by_prompt_hash(tmp_path: Path, settings_for):
    """It does not use this prompt, so its hash says nothing about it."""
    from email_to_disk.analysis.pipeline import _prompt_changed_since_analysis
    from email_to_disk.analysis.schema import EmailAnalysis

    settings = settings_for(tmp_path, **{"analysis.strategy": "prose"})
    analysis = EmailAnalysis(
        schema_version=5, message_uid="1", sent_at="", subject="", language="",
        participants=(), gist="", events=(), action_items=(), model="m",
        generated_at="", prompt_hash="", strategy="prose",
    )
    assert not _prompt_changed_since_analysis(settings, analysis)


def test_prompt_hash_survives_the_analysis_json_round_trip():
    from email_to_disk.analysis.schema import (
        EmailAnalysis, analysis_from_dict, analysis_to_dict,
    )

    original = EmailAnalysis(
        schema_version=5, message_uid="1", sent_at="", subject="", language="",
        participants=(), gist="", events=(), action_items=(), model="m",
        generated_at="", prompt_hash="abc123def456",
    )
    assert analysis_from_dict(analysis_to_dict(original)).prompt_hash == "abc123def456"


def test_migrating_a_schema_4_file_leaves_the_prompt_unknown(tmp_path: Path):
    import json

    from email_to_disk.analysis import store

    payload = {
        "schema_version": 4, "message_uid": "1", "sent_at": "", "subject": "",
        "language": "", "participants": [], "gist": "", "events": [],
        "action_items": [], "model": "m", "generated_at": "",
    }
    (tmp_path / "analysis.json").write_text(json.dumps(payload), encoding="utf-8")

    analysis = store.load(tmp_path)

    assert analysis is not None
    assert analysis.schema_version == 5
    assert analysis.prompt_hash == "", "a guessed hash would silently skip a stale message"
