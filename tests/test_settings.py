import argparse
from dataclasses import asdict
import json
from pathlib import Path

import pytest

from argos import settings as settings_module
from argos.archive import layout
from argos.settings import (
    ImapSettings,
    LLMSettings,
    PipelineSettings,
    _default_layer,
    build_overrides,
    default_config_document,
    parse_int,
    parse_seed,
    parse_temperature,
    parse_token_count,
    parse_top_k,
    parse_top_p,
    resolve_or_exit,
)


def write_config(tmp_path: Path, data: dict) -> Path:
    config_file = tmp_path / "config.json"
    config_file.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return config_file


def test_defaults_only_when_nothing_else_present(tmp_path: Path):
    """id: ADR-0010"""
    missing_config = tmp_path / "does-not-exist.json"
    settings = PipelineSettings.resolve(
        config_file=missing_config, env={}, overrides={}
    )

    assert settings.imap.server == ""
    assert settings.imap.folders == ()
    assert settings.llm == LLMSettings()
    assert settings.translation.target_language == "German"
    assert str(settings.output_dir) == "Organized_Mailbox"
    # Sampling defaults: deterministic and with the model's own aggressive
    # nucleus/top-k defaults explicitly disabled (see LLMSettings docstring).
    assert settings.llm.temperature == 0.0
    assert settings.llm.top_p == 1.0
    assert settings.llm.top_k == 0
    assert settings.llm.seed == 0


def test_config_json_overrides_defaults(tmp_path: Path):
    """id: ADR-0010"""
    config_file = write_config(
        tmp_path,
        {
            "IMAP_SERVER": "imap.example.com",
            "USERNAME": "alice",
            "FOLDER": "Work/Inbox",
            "OUTPUT_DIR": "./out",
            "TARGET_LANGUAGE": "French",
        },
    )
    settings = PipelineSettings.resolve(config_file=config_file, env={}, overrides={})

    assert settings.imap.server == "imap.example.com"
    assert settings.imap.username == "alice"
    assert settings.imap.folders == ("Work/Inbox",)
    assert str(settings.output_dir) == "out"
    assert settings.translation.target_language == "French"
    # Untouched fields keep their built-in defaults.
    assert settings.llm == LLMSettings()


def test_env_overrides_config_json(tmp_path: Path):
    """id: ADR-0010"""
    config_file = write_config(
        tmp_path,
        {"IMAP_SERVER": "from-config.example.com", "OUTPUT_DIR": "./from-config"},
    )
    env = {"IMAP_SERVER": "from-env.example.com"}

    settings = PipelineSettings.resolve(config_file=config_file, env=env, overrides={})

    assert settings.imap.server == "from-env.example.com"
    # Untouched by env, still comes from config.json.
    assert str(settings.output_dir) == "from-config"


def test_explicit_cli_override_wins_over_everything(tmp_path: Path):
    """id: ADR-0010"""
    config_file = write_config(tmp_path, {"OUTPUT_DIR": "./from-config"})
    env = {"IMAP_OUTPUT_DIR": "./from-env"}

    settings = PipelineSettings.resolve(
        config_file=config_file, env=env, overrides={"output_dir": "./from-cli"}
    )

    assert str(settings.output_dir) == "from-cli"


def test_argparse_default_none_does_not_clobber_config_json(tmp_path: Path):
    """The critical case: an unset CLI flag (argparse default=None) must never
    override a value that came from config.json.

    id: ADR-0010
    """
    config_file = write_config(
        tmp_path, {"OUTPUT_DIR": "./from-config", "TARGET_LANGUAGE": "Spanish"}
    )

    # Simulate argparse.parse_args() where the user did not pass --dir or --to-lang.
    args = argparse.Namespace(
        dir=None, to_lang=None, model=None, force=None, verbose=None
    )
    overrides = build_overrides(args)

    settings = PipelineSettings.resolve(
        config_file=config_file, env={}, overrides=overrides
    )

    assert str(settings.output_dir) == "from-config"
    assert settings.translation.target_language == "Spanish"
    # force/verbose stay at their dataclass defaults since the flags were unset.
    assert settings.force is False
    assert settings.verbose is False


def test_argparse_explicit_value_does_override_config_json(tmp_path: Path):
    """id: ADR-0010"""
    config_file = write_config(tmp_path, {"OUTPUT_DIR": "./from-config"})
    args = argparse.Namespace(dir="./from-cli", force=True)

    overrides = build_overrides(args)
    settings = PipelineSettings.resolve(
        config_file=config_file, env={}, overrides=overrides
    )

    assert str(settings.output_dir) == "from-cli"
    assert settings.force is True


def test_legacy_flat_keys_still_resolve(tmp_path: Path):
    """The exact shape of the user's live config.json today.

    id: ADR-0010
    """
    config_file = write_config(
        tmp_path,
        {
            "IMAP_SERVER": "imap.mail.me.com",
            "USERNAME": "someone@example.com",
            "PASSWORD": "",
            "FOLDER": "Tom-Fiete/Tiete_RA",
            "OUTPUT_DIR": "./Organized_Mailbox",
            "TARGET_LANGUAGE": "German",
        },
    )
    settings = PipelineSettings.resolve(config_file=config_file, env={}, overrides={})

    assert settings.imap.server == "imap.mail.me.com"
    assert settings.imap.username == "someone@example.com"
    assert settings.imap.folders == ("Tom-Fiete/Tiete_RA",)
    assert str(settings.output_dir) == "Organized_Mailbox"
    assert settings.translation.target_language == "German"
    # PASSWORD must never surface as a settings field.
    assert not hasattr(settings, "password")
    assert not hasattr(settings.imap, "password")


def test_flat_legacy_keys_take_precedence_over_nested_form(tmp_path: Path):
    """id: ADR-0010"""
    config_file = write_config(
        tmp_path,
        {
            "imap": {"server": "nested.example.com", "folder": "NestedFolder"},
            "IMAP_SERVER": "flat.example.com",
        },
    )
    settings = PipelineSettings.resolve(config_file=config_file, env={}, overrides={})

    assert settings.imap.server == "flat.example.com"
    # Nested-only key (no flat equivalent used) still applies.
    assert settings.imap.folders == ("NestedFolder",)


def test_nested_config_form_is_read_when_no_flat_key_present(tmp_path: Path):
    """id: ADR-0010"""
    config_file = write_config(
        tmp_path,
        {
            "llm": {"num_ctx": 4096, "timeout": 1234},
            "output_dir": "./nested-out",
        },
    )
    settings = PipelineSettings.resolve(config_file=config_file, env={}, overrides={})

    assert settings.llm.num_ctx == 4096
    assert settings.llm.timeout == 1234
    assert str(settings.output_dir) == "nested-out"


def test_settings_are_frozen(tmp_path: Path):
    """id: ADR-0010"""
    settings = PipelineSettings.resolve(
        config_file=tmp_path / "missing.json", env={}, overrides={}
    )
    with pytest.raises(Exception):
        settings.force = True  # type: ignore[misc]


def test_build_overrides_converts_lists_to_tuples_and_drops_none():
    """id: ADR-0010"""
    args = argparse.Namespace(files=["a.md", "b.md"], patterns=None, dir="./x")
    overrides = build_overrides(args)

    assert overrides["files"] == ("a.md", "b.md")
    assert "patterns" not in overrides
    assert overrides["output_dir"] == "./x"


# --------------------------------------------------------------------------
# Token-count shorthand: "16k" / "256k" in config.json, env, and CLI overrides
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "value,expected",
    [
        (32768, 32768),
        ("32768", 32768),
        ("16k", 16384),
        ("16K", 16384),
        ("256k", 262144),
        (" 8k ", 8192),
        ("1m", 1048576),
        ("1.5k", 1536),
    ],
)
def test_parse_token_count_accepts_numbers_and_shorthand(value, expected):
    """id: ADR-0010"""
    assert parse_token_count(value) == expected


@pytest.mark.parametrize("value", ["banana", "", "16kk", "-5", "0", True])
def test_parse_token_count_rejects_nonsense(value):
    """id: ADR-0010"""
    with pytest.raises(ValueError):
        parse_token_count(value)


def test_parse_token_count_error_names_the_field():
    """id: ADR-0010"""
    with pytest.raises(ValueError, match="llm.num_ctx"):
        parse_token_count("banana", name="llm.num_ctx")


def test_num_ctx_shorthand_in_config_json(tmp_path):
    """id: ADR-0010"""
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"llm": {"num_ctx": "32k"}}), encoding="utf-8")
    settings = PipelineSettings.resolve(config_file=config, env={}, overrides={})

    assert settings.llm.num_ctx == 32768


def test_num_ctx_shorthand_from_env_and_cli_override(tmp_path):
    """id: ADR-0010"""
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"llm": {"num_ctx": "8k"}}), encoding="utf-8")

    from_env = PipelineSettings.resolve(
        config_file=config, env={"ARGOS_LLM_NUM_CTX": "64k"}, overrides={}
    )
    assert from_env.llm.num_ctx == 65536

    # CLI wins over both, and an unset flag (None) still cannot clobber them.
    from_cli = PipelineSettings.resolve(
        config_file=config,
        env={"ARGOS_LLM_NUM_CTX": "64k"},
        overrides={"llm.num_ctx": "128k"},
    )
    assert from_cli.llm.num_ctx == 131072

    unset = PipelineSettings.resolve(
        config_file=config, env={}, overrides={"llm.num_ctx": None}
    )
    assert unset.llm.num_ctx == 8192


def test_bad_num_ctx_in_config_is_reported_with_its_key(tmp_path):
    """id: ADR-0010"""
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"llm": {"num_ctx": "lots"}}), encoding="utf-8")
    with pytest.raises(ValueError, match="llm.num_ctx"):
        PipelineSettings.resolve(config_file=config, env={}, overrides={})


# --------------------------------------------------------------------------
# Sampling fields: temperature / top_p / top_k / seed
# --------------------------------------------------------------------------


def test_sampling_fields_from_nested_config_json(tmp_path):
    """id: ADR-0010"""
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps(
            {"llm": {"temperature": 0.3, "top_p": 0.9, "top_k": 40, "seed": 42}}
        ),
        encoding="utf-8",
    )
    settings = PipelineSettings.resolve(config_file=config, env={}, overrides={})

    assert settings.llm.temperature == 0.3
    assert settings.llm.top_p == 0.9
    assert settings.llm.top_k == 40
    assert settings.llm.seed == 42


def test_sampling_fields_from_env(tmp_path):
    """id: ADR-0010"""
    missing_config = tmp_path / "does-not-exist.json"
    env = {
        "ARGOS_LLM_TEMPERATURE": "0.5",
        "ARGOS_LLM_TOP_P": "0.8",
        "ARGOS_LLM_TOP_K": "20",
        "ARGOS_LLM_SEED": "7",
    }
    settings = PipelineSettings.resolve(
        config_file=missing_config, env=env, overrides={}
    )

    assert settings.llm.temperature == 0.5
    assert settings.llm.top_p == 0.8
    assert settings.llm.top_k == 20
    assert settings.llm.seed == 7


def test_sampling_fields_cli_override_wins_and_unset_does_not_clobber(tmp_path):
    """id: ADR-0010"""
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps({"llm": {"temperature": 0.4, "seed": 99}}), encoding="utf-8"
    )

    # Simulate argparse: --temperature explicitly passed, --seed not passed (stays None).
    args = argparse.Namespace(temperature=0.7, seed=None)
    overrides = build_overrides(args)
    assert "llm.seed" not in overrides  # unset flag never enters overrides

    settings = PipelineSettings.resolve(config_file=config, env={}, overrides=overrides)

    assert settings.llm.temperature == 0.7  # CLI wins
    assert settings.llm.seed == 99  # unset CLI flag did not clobber config.json


def test_sampling_fields_default_when_nothing_set(tmp_path):
    """id: ADR-0010"""
    missing_config = tmp_path / "does-not-exist.json"
    settings = PipelineSettings.resolve(
        config_file=missing_config, env={}, overrides={}
    )

    assert settings.llm.temperature == 0.0
    assert settings.llm.top_p == 1.0
    assert settings.llm.top_k == 0
    assert settings.llm.seed == 0


@pytest.mark.parametrize("value,expected", [(0, 0.0), (0.5, 0.5), ("1.5", 1.5)])
def test_parse_temperature_accepts_valid_values(value, expected):
    """id: ADR-0010"""
    assert parse_temperature(value) == expected


@pytest.mark.parametrize("value", [-0.1, -1, True])
def test_parse_temperature_rejects_negative_or_bool(value):
    """id: ADR-0010"""
    with pytest.raises(ValueError):
        parse_temperature(value)


def test_parse_temperature_error_names_the_field():
    """id: ADR-0010"""
    with pytest.raises(ValueError, match="llm.temperature"):
        parse_temperature(-1, name="llm.temperature")


@pytest.mark.parametrize("value,expected", [(0, 0.0), (0.5, 0.5), (1, 1.0)])
def test_parse_top_p_accepts_values_in_range(value, expected):
    """id: ADR-0010"""
    assert parse_top_p(value) == expected


@pytest.mark.parametrize("value", [-0.1, 1.1, 2, True])
def test_parse_top_p_rejects_out_of_range_or_bool(value):
    """id: ADR-0010"""
    with pytest.raises(ValueError):
        parse_top_p(value)


def test_parse_top_p_error_names_the_field():
    """id: ADR-0010"""
    with pytest.raises(ValueError, match="llm.top_p"):
        parse_top_p(1.5, name="llm.top_p")


@pytest.mark.parametrize("value,expected", [(0, 0), (40, 40), ("64", 64)])
def test_parse_top_k_accepts_valid_values(value, expected):
    """id: ADR-0010"""
    assert parse_top_k(value) == expected


@pytest.mark.parametrize("value", [-1, -40, True])
def test_parse_top_k_rejects_negative_or_bool(value):
    """id: ADR-0010"""
    with pytest.raises(ValueError):
        parse_top_k(value)


def test_parse_top_k_error_names_the_field():
    """id: ADR-0010"""
    with pytest.raises(ValueError, match="llm.top_k"):
        parse_top_k(-1, name="llm.top_k")


def test_parse_seed_accepts_none_and_ints():
    """id: ADR-0010"""
    assert parse_seed(None) is None
    assert parse_seed(42) == 42
    assert parse_seed("42") == 42


def test_parse_seed_rejects_bool():
    """id: ADR-0010"""
    with pytest.raises(ValueError, match="llm.seed"):
        parse_seed(True, name="llm.seed")


def test_json_null_seed_means_let_the_server_choose(tmp_path):
    """C8: _apply used to drop None, so seed null silently became the default 0.

    id: ADR-0010
    """
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"llm": {"seed": None}}), encoding="utf-8")
    settings = PipelineSettings.resolve(config_file=config, env={}, overrides={})
    assert settings.llm.seed is None


def test_omitted_seed_stays_the_default_zero(tmp_path):
    """id: ADR-0010"""
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"llm": {"model": "m"}}), encoding="utf-8")
    settings = PipelineSettings.resolve(config_file=config, env={}, overrides={})
    assert settings.llm.seed == 0


def test_string_timeout_port_and_retries_become_ints(tmp_path):
    """C6: these three bypassed every parser and reached the network layer as str.

    id: ADR-0010
    """
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps(
            {
                "llm": {"timeout": "600", "max_retries": "3"},
                "imap": {"port": "993"},
            }
        ),
        encoding="utf-8",
    )
    settings = PipelineSettings.resolve(config_file=config, env={}, overrides={})
    assert settings.llm.timeout == 600
    assert settings.llm.max_retries == 3
    assert settings.imap.port == 993


def test_bad_timeout_in_config_is_reported_with_its_key(tmp_path):
    """id: ADR-0010"""
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"llm": {"timeout": "forever"}}), encoding="utf-8")
    with pytest.raises(ValueError, match="llm.timeout"):
        PipelineSettings.resolve(config_file=config, env={}, overrides={})


def test_resolve_or_exit_turns_a_bad_value_into_systemexit(tmp_path):
    """id: ADR-0010"""
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"llm": {"timeout": "forever"}}), encoding="utf-8")
    with pytest.raises(SystemExit, match="llm.timeout") as exc:
        resolve_or_exit(config_file=config, env={}, overrides={})
    assert exc.value.code != 0


def test_parse_int_refuses_bool_and_respects_none():
    """id: ADR-0010"""
    assert parse_int("993", name="imap.port", allow_none=True) == 993
    assert parse_int(None, name="imap.port", allow_none=True) is None
    with pytest.raises(ValueError, match="imap.port"):
        parse_int(True, name="imap.port", allow_none=True)
    with pytest.raises(ValueError, match="llm.timeout"):
        parse_int(None, name="llm.timeout")


def test_bad_temperature_in_config_is_reported_with_its_key(tmp_path):
    """id: ADR-0010"""
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"llm": {"temperature": -1}}), encoding="utf-8")
    with pytest.raises(ValueError, match="llm.temperature"):
        PipelineSettings.resolve(config_file=config, env={}, overrides={})


def test_bad_top_p_in_config_is_reported_with_its_key(tmp_path):
    """id: ADR-0010"""
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"llm": {"top_p": 1.5}}), encoding="utf-8")
    with pytest.raises(ValueError, match="llm.top_p"):
        PipelineSettings.resolve(config_file=config, env={}, overrides={})


def test_bad_top_k_in_config_is_reported_with_its_key(tmp_path):
    """id: ADR-0010"""
    config = tmp_path / "config.json"
    config.write_text(json.dumps({"llm": {"top_k": -5}}), encoding="utf-8")
    with pytest.raises(ValueError, match="llm.top_k"):
        PipelineSettings.resolve(config_file=config, env={}, overrides={})


# --------------------------------------------------------------------------
# Boolean env var parsing: allow-list of truthy values, fail-closed on anything
# unrecognised (bug found in an audit of the LLM layer: a deny-list let
# ARGOS_LLM_ALLOW_REMOTE=off through as True).
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "value",
    [
        "1",
        "true",
        "True",
        "TRUE",
        "yes",
        "on",
        "0",
        "false",
        "off",
        "disabled",
        "banana",
    ],
)
def test_allow_remote_env_cannot_open_the_gate(tmp_path, value, capsys):
    """Feature 35: a sticky env var is how correspondence leaves by accident.
    ARGOS_LLM_ALLOW_REMOTE used to parse with a deny-list (bug: 'off'
    enabled it). It now cannot open the gate at all, any spelling.

    id: ADR-0010
    """
    missing_config = tmp_path / "does-not-exist.json"
    settings = PipelineSettings.resolve(
        config_file=missing_config,
        env={"ARGOS_LLM_ALLOW_REMOTE": value},
        overrides={},
    )
    assert settings.llm.allow_remote_providers is False
    assert "ARGOS_LLM_ALLOW_REMOTE is ignored" in capsys.readouterr().out


@pytest.mark.parametrize("value", ["1", "true", "yes", "on"])
def test_use_ssl_env_truthy_values_enable_it(tmp_path, value):
    """id: ADR-0010"""
    missing_config = tmp_path / "does-not-exist.json"
    settings = PipelineSettings.resolve(
        config_file=missing_config,
        env={"ARGOS_IMAP_USE_SSL": value},
        overrides={},
    )
    assert settings.imap.use_ssl is True


@pytest.mark.parametrize("value", ["0", "false", "no", "off"])
def test_use_ssl_env_falsy_values_disable_it(tmp_path, value):
    """id: ADR-0010"""
    missing_config = tmp_path / "does-not-exist.json"
    settings = PipelineSettings.resolve(
        config_file=missing_config,
        env={"ARGOS_IMAP_USE_SSL": value},
        overrides={},
    )
    assert settings.imap.use_ssl is False


@pytest.mark.parametrize("value", ["disabled", "nope", "banana"])
def test_use_ssl_env_unrecognised_values_fail_closed_to_encrypted(tmp_path, value):
    """Safe default for this flag is the opposite direction: stay encrypted.

    id: ADR-0010
    """
    missing_config = tmp_path / "does-not-exist.json"
    settings = PipelineSettings.resolve(
        config_file=missing_config,
        env={"ARGOS_IMAP_USE_SSL": value},
        overrides={},
    )
    assert settings.imap.use_ssl is True


# --------------------------------------------------------------------------
# ARGOS_ANALYSIS_DROP_UNVERIFIED uses the same fail-safe parsing.
# Safe here means True: an unrecognised value keeps the hallucination filter on
# rather than silently publishing records whose quote was never found.
# --------------------------------------------------------------------------


@pytest.mark.parametrize("value", ["1", "true", "TRUE", "yes", "on"])
def test_drop_unverified_env_truthy_values_enable_it(value):
    """id: ADR-0010"""
    settings = PipelineSettings.resolve(
        config_file=None, env={"ARGOS_ANALYSIS_DROP_UNVERIFIED": value}
    )
    assert settings.analysis.drop_unverified is True


@pytest.mark.parametrize("value", ["0", "false", "FALSE", "no", "off"])
def test_drop_unverified_env_falsy_values_disable_it(value):
    """id: ADR-0010"""
    settings = PipelineSettings.resolve(
        config_file=None, env={"ARGOS_ANALYSIS_DROP_UNVERIFIED": value}
    )
    assert settings.analysis.drop_unverified is False


@pytest.mark.parametrize("value", ["disabled", "nope", "flase", "  ", "2", "off!"])
def test_drop_unverified_env_unrecognised_values_keep_the_filter_on(value):
    """id: ADR-0010"""
    settings = PipelineSettings.resolve(
        config_file=None, env={"ARGOS_ANALYSIS_DROP_UNVERIFIED": value}
    )
    assert settings.analysis.drop_unverified is True


# --------------------------------------------------------------------------
# Bug 5: a `~` in a user-supplied path must expand to the home directory,
# wherever it enters settings (config.json, env, CLI override) - not become
# a literal directory named "~".
# --------------------------------------------------------------------------


def test_tilde_in_output_dir_from_config_json_is_expanded(tmp_path: Path, monkeypatch):
    """id: ADR-0010"""
    monkeypatch.setenv("HOME", str(tmp_path))
    config_file = write_config(tmp_path, {"OUTPUT_DIR": "~/Desktop/Mailbox_vN"})

    settings = PipelineSettings.resolve(config_file=config_file, env={}, overrides={})

    assert settings.output_dir == tmp_path / "Desktop" / "Mailbox_vN"
    assert "~" not in str(settings.output_dir)


def test_tilde_in_output_dir_from_cli_override_is_expanded(tmp_path: Path, monkeypatch):
    """id: ADR-0010"""
    monkeypatch.setenv("HOME", str(tmp_path))

    settings = PipelineSettings.resolve(
        config_file=None, env={}, overrides={"output_dir": "~/mail"}
    )

    assert settings.output_dir == tmp_path / "mail"
    assert "~" not in str(settings.output_dir)


def test_tilde_in_output_dir_from_env_is_expanded(tmp_path: Path, monkeypatch):
    """id: ADR-0010"""
    monkeypatch.setenv("HOME", str(tmp_path))

    settings = PipelineSettings.resolve(
        config_file=None, env={"IMAP_OUTPUT_DIR": "~/from-env"}, overrides={}
    )

    assert settings.output_dir == tmp_path / "from-env"
    assert "~" not in str(settings.output_dir)


def test_tilde_in_translate_files_override_is_expanded(tmp_path: Path, monkeypatch):
    """id: ADR-0010"""
    monkeypatch.setenv("HOME", str(tmp_path))

    settings = PipelineSettings.resolve(
        config_file=None, env={}, overrides={"files": ["~/notes/a.md", "plain.md"]}
    )

    assert settings.files == (str(tmp_path / "notes" / "a.md"), "plain.md")


def test_output_dir_without_tilde_is_unaffected(tmp_path: Path):
    """The fix must be a no-op for ordinary relative/absolute paths.

    id: ADR-0010
    """
    settings = PipelineSettings.resolve(
        config_file=None, env={}, overrides={"output_dir": "./Organized_Mailbox"}
    )
    assert str(settings.output_dir) == "Organized_Mailbox"


# --------------------------------------------------------------------------
# Bug 6: config.json that parses as valid JSON but isn't a top-level object
# (a list, string, or number) must degrade the same way malformed JSON
# already does - a warning naming the file, then fall back to defaults -
# instead of an uncaught AttributeError from deep inside resolution.
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw",
    ['["a", "b", "c"]', '"just a string"', "42", "true", "null"],
    ids=["list", "string", "number", "bool", "null"],
)
def test_non_object_config_json_falls_back_to_defaults_with_a_warning(
    tmp_path, capsys, raw
):
    """id: ADR-0010"""
    config_file = tmp_path / "config.json"
    config_file.write_text(raw, encoding="utf-8")

    settings = PipelineSettings.resolve(config_file=config_file, env={}, overrides={})

    # No crash, and every field is at its built-in default.
    assert str(settings.output_dir) == "Organized_Mailbox"
    assert settings.imap.server == ""
    assert settings.llm == LLMSettings()

    captured = capsys.readouterr()
    assert "Warning" in captured.out
    assert str(config_file) in captured.out


def test_non_object_config_json_warning_matches_malformed_json_warning_shape(
    tmp_path, capsys
):
    """Same degrade-gracefully contract as unparsable JSON, not a special case.

    id: ADR-0010
    """
    malformed = tmp_path / "malformed.json"
    malformed.write_text("{not valid json", encoding="utf-8")
    PipelineSettings.resolve(config_file=malformed, env={}, overrides={})
    malformed_warning = capsys.readouterr().out
    assert "Warning" in malformed_warning

    non_object = tmp_path / "non_object.json"
    non_object.write_text("[1, 2, 3]", encoding="utf-8")
    settings = PipelineSettings.resolve(config_file=non_object, env={}, overrides={})
    non_object_warning = capsys.readouterr().out

    assert "Warning" in non_object_warning
    assert settings.imap.server == ""  # defaults, not a crash


# ---------------------------------------------------------------------------
# The generated config.json template
# ---------------------------------------------------------------------------


def test_default_config_document_round_trips_to_the_defaults(tmp_path):
    """The template must resolve to exactly the defaults, or it is lying about
    what it contains.

    id: ADR-0010
    """
    path = tmp_path / "config.json"
    path.write_text(json.dumps(default_config_document(), indent=2), encoding="utf-8")

    from_template = PipelineSettings.resolve(config_file=path, env={})
    from_defaults = PipelineSettings.resolve(config_file=None, env={})
    assert asdict(from_template) == asdict(from_defaults)


def test_default_config_document_covers_every_configurable_setting():
    """Guards the drift this template exists to prevent: a setting added to
    _default_layer but missing here would be invisible to anyone who started
    from the generated file.

    id: ADR-0010
    """
    document = default_config_document()
    flattened = {
        f"{section}.{name}"
        for section, values in document.items()
        if isinstance(values, dict)
        for name in values
    }
    flattened |= {key for key, value in document.items() if not isinstance(value, dict)}

    expected = {key for key in _default_layer() if "." in key} | {
        "output_dir",
        "time_zone",
        "owner_addresses",
    }
    assert flattened == expected


def test_time_zone_defaults_to_the_declared_zone_not_the_machines():
    """ADR-0012 (a): one declared zone, never the clock of whoever ran it.

    id: ADR-0010
    """
    settings = PipelineSettings.resolve(
        config_file=None, env={"TZ": "America/New_York"}
    )
    assert settings.time_zone == "Europe/Berlin"
    assert settings.zone.key == "Europe/Berlin"


def test_time_zone_is_read_from_the_top_of_config_json(tmp_path):
    """id: ADR-0010"""
    config_file = write_config(tmp_path, {"time_zone": "America/New_York"})
    settings = PipelineSettings.resolve(config_file=config_file, env={})
    assert settings.time_zone == "America/New_York"


def test_an_unknown_time_zone_is_refused_with_what_to_write_instead(tmp_path):
    """id: ADR-0010"""
    config_file = write_config(tmp_path, {"time_zone": "Mars/Olympus"})
    with pytest.raises(SystemExit, match="time_zone: 'Mars/Olympus'.*IANA"):
        resolve_or_exit(config_file=config_file, env={})


def test_default_config_document_offers_no_password_field():
    """A slot for a password is what invites one to be typed in plaintext; the
    password belongs in the Keychain.

    id: ADR-0010
    """
    document = default_config_document()
    assert "PASSWORD" not in document
    assert not any("password" in str(key).lower() for key in document)
    assert "password" not in json.dumps(document).lower()


def test_default_config_document_omits_per_run_cli_flags():
    """id: ADR-0010"""
    document = default_config_document()
    for flag in ("force", "verbose", "retry_failed", "inplace", "files", "patterns"):
        assert flag not in document
    # Feature 35: a slot for this is how a setting nobody remembers would
    # send correspondence off-machine.
    assert "allow_remote_providers" not in json.dumps(document)


def test_generated_config_names_folders_not_folder():
    """The settings object has one list. A slot named folder is how INBOX
    kept arriving as a second field the operator did not mean to export.

    id: ADR-0010
    """
    document = default_config_document()
    assert "folder" not in document["imap"]
    assert document["imap"]["folders"] == ()


def test_config_cannot_open_the_remote_gate(tmp_path, capsys):
    """id: ADR-0010"""
    path = write_config(tmp_path, {"llm": {"allow_remote_providers": True}})
    settings = PipelineSettings.resolve(config_file=path, env={}, overrides={})
    assert settings.llm.allow_remote_providers is False
    assert (
        "llm.allow_remote_providers in config.json is ignored"
        in capsys.readouterr().out
    )


def test_remote_flag_opens_the_gate_for_one_invocation(tmp_path):
    """id: ADR-0010"""
    args = argparse.Namespace(remote=True, dir=str(tmp_path))
    settings = PipelineSettings.resolve(
        config_file=None, env={}, overrides=build_overrides(args)
    )
    assert settings.llm.allow_remote_providers is True


@pytest.mark.parametrize("name", ["provider", "model", "host"])
def test_a_model_in_config_json_is_named_and_not_used(tmp_path, capsys, name):
    """An older config.json has all three, because ``argos config`` wrote them.

    id: ADR-0001
    """
    path = write_config(tmp_path, {"llm": {name: "value-of-the-owner"}})
    settings = PipelineSettings.resolve(config_file=path, env={}, overrides={})

    assert settings.llm == LLMSettings()
    out = capsys.readouterr().out
    assert f"sets llm.{name}, which argos no longer reads" in out
    assert "AI settings" in out
    assert "value-of-the-owner" not in out
    assert "unknown keys" not in out


@pytest.mark.parametrize("name", ["PROVIDER", "MODEL", "HOST", "API_KEY"])
def test_a_model_in_the_environment_is_named_and_not_used(capsys, name):
    """id: ADR-0001"""
    env = {f"ARGOS_LLM_{name}": "synthetic"}
    settings = PipelineSettings.resolve(config_file=None, env=env, overrides={})

    assert settings.llm == LLMSettings()
    out = capsys.readouterr().out
    assert f"ARGOS_LLM_{name}, which argos no longer reads" in out
    assert "synthetic" not in out
    assert "unknown keys" not in out


def test_remote_without_the_dest_does_not_open_the_gate(tmp_path):
    """A command that never advertised --remote cannot sneak the gate open.

    id: ADR-0010
    """
    args = argparse.Namespace(dir=str(tmp_path), model="gemma4:12b")
    settings = PipelineSettings.resolve(
        config_file=None, env={}, overrides=build_overrides(args)
    )
    assert settings.llm.allow_remote_providers is False


# A legal value that differs from the default, for every key the generated
# config contains. The table is the point: a key added to _default_layer but
# never read back by _config_layer resolves to its default, and comparing
# defaults to defaults - which the round-trip test above does - cannot see that.
# llm.num_predict shipped exactly that way and was silently inert in config.json.
NON_DEFAULT_VALUES = {
    "extraction.ocr_auto_rotate": False,
    "imap.label": "work",
    "imap.folders": ("Archive",),
    # An account list is a nested record rather than a flat key, so it has no
    # place in this table's shape; test_a_second_account_is_read_from_config
    # covers it instead.
    "imap.accounts": [],
    "output_dir": "./Somewhere_Else",
    "time_zone": "America/New_York",
    "owner_addresses": ("me@example.invalid",),
    "imap.server": "imap.example.invalid",
    "imap.username": "someone@example.invalid",
    "imap.use_ssl": False,
    "imap.port": 993,
    "llm.num_ctx": 8192,
    "llm.timeout": 900,
    "llm.max_retries": 5,
    "llm.debug_payloads": True,
    "llm.enable_thinking": True,
    "llm.temperature": 0.5,
    "llm.top_p": 0.9,
    "llm.top_k": 40,
    "llm.seed": 11,
    "llm.num_predict": 1234,
    "extraction.ocr_lang": "eng",
    "extraction.workers": 3,
    # Settings accept any non-empty engine name; a run checks it against the
    # engines there are.
    "extraction.asr_engine": "another-engine",
    "extraction.asr_model": "/models/ggml-other.bin",
    "extraction.asr_lang": "de",
    "extraction.asr_vad_model": "/models/ggml-silero.bin",
    "extraction.asr_threads": 2,
    "extraction.asr_max_minutes": 5,
    "translation.source_language": "Dutch",
    "translation.target_language": "Polish",
    "analysis.prompt_dir": "/tmp/custom-prompts",
    "analysis.min_confidence": 0.5,
    "analysis.drop_unverified": False,
    "analysis.fuzzy_threshold": 0.8,
    "analysis.near_miss_threshold": 0.6,
    "analysis.prompt_overhead_tokens": 500,
    "analysis.response_reserve_tokens": 2048,
    "analysis.chunk_overlap_tokens": 64,
    "search.word_list": "/words/openthesaurus.txt",
    "search.word_forms": "/words/unimorph-deu.tsv",
}


def _flatten(settings: PipelineSettings) -> dict:
    from dataclasses import asdict

    flat = {
        "output_dir": str(settings.output_dir),
        "time_zone": settings.time_zone,
        "owner_addresses": settings.owner_addresses,
    }
    for name, section in (
        ("imap", settings.imap),
        ("llm", settings.llm),
        ("extraction", settings.extraction),
        ("translation", settings.translation),
        ("analysis", settings.analysis),
        ("search", settings.search),
    ):
        for key, value in asdict(section).items():
            flat[f"{name}.{key}"] = value
    return flat


def test_the_value_table_covers_every_generated_key():
    """Forces this test to be updated when a setting is added, which is what
    makes the check below a guard rather than a snapshot.

    id: ADR-0010
    """
    document = default_config_document()
    generated = {
        f"{section}.{name}" if isinstance(values, dict) else section
        for section, values in document.items()
        for name in (values if isinstance(values, dict) else [section])
    }
    assert generated == set(NON_DEFAULT_VALUES)


def test_every_setting_in_config_json_is_actually_read_back(tmp_path):
    """The round-trip test above compares defaults to defaults, so a key that is
    written to config.json but never parsed out of it still 'round-trips'. This
    writes a different, legal value for every key and asserts each one arrives.

    id: ADR-0010
    """
    document = default_config_document()
    for section, values in document.items():
        if isinstance(values, dict):
            for name in values:
                values[name] = NON_DEFAULT_VALUES[f"{section}.{name}"]
        else:
            document[section] = NON_DEFAULT_VALUES[section]

    path = tmp_path / "config.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    resolved = _flatten(PipelineSettings.resolve(config_file=path, env={}))

    # `imap.accounts` is a list of nested records rather than one value, so
    # "write a different scalar and see it arrive" cannot express it. It has its
    # own test below; skipping it here keeps this one a guard rather than
    # forcing a shape it does not fit.
    structural = {"output_dir", "imap.accounts"}
    ignored = {
        key: (want, resolved.get(key))
        for key, want in NON_DEFAULT_VALUES.items()
        if key not in structural and resolved.get(key) != want
    }
    assert not ignored, f"written to config.json but ignored when read back: {ignored}"


# ---------------------------------------------------------------------------
# Several accounts, several folders (feature 10)
# ---------------------------------------------------------------------------


def test_one_account_and_one_folder_nests_from_the_first_export(tmp_path):
    """The feature-10 promise (one account, one folder writes straight into
    output_dir) is withdrawn: it made a stream's path depend on how many
    streams were configured, so a config edit moved it. The path now depends
    only on the stream's own account and folder.

    id: ADR-0010
    """
    settings = PipelineSettings(
        output_dir=tmp_path, imap=ImapSettings(server="s", username="u")
    )

    assert settings.tree_for(settings.imap, "INBOX") == tmp_path / "u" / "INBOX"


def test_a_second_account_is_read_from_config(tmp_path):
    """id: ADR-0010"""
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(
            {
                "imap": {
                    "server": "mail.example.invalid",
                    "username": "work@example.invalid",
                    "accounts": [{"username": "home@example.invalid", "label": "home"}],
                }
            }
        ),
        encoding="utf-8",
    )

    settings = PipelineSettings.resolve(config_file=path, env={})

    assert [a.name for a in settings.mail_accounts] == ["work@example.invalid", "home"]
    # The second account inherits the connection it did not restate.
    assert settings.accounts[0].server == "mail.example.invalid"


def test_an_account_with_nothing_to_connect_to_is_dropped(tmp_path):
    """Better than an account that fails to connect halfway through an export.

    id: ADR-0010
    """
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(
            {"imap": {"server": "s", "accounts": [{"label": "typo"}, "not-a-record"]}}
        ),
        encoding="utf-8",
    )

    assert PipelineSettings.resolve(config_file=path, env={}).accounts == ()


def test_each_account_gets_its_own_tree(tmp_path):
    """So 'delete this account's data' stays one directory, and two accounts
    cannot collide on UID 4711 - the UID namespace is separated by the
    directory rather than by a key the state file would have to learn.

    A folder slug is always present, even for a one-folder primary: adding a
    folder later is then a sibling, not a relocation of everything already
    exported.

    id: ADR-0010
    """
    work = ImapSettings(server="s", username="work@x.test")
    home = ImapSettings(server="s", username="home@x.test")
    settings = PipelineSettings(output_dir=tmp_path, imap=work, accounts=(home,))

    assert settings.tree_for(work, "INBOX") == tmp_path / "work-x.test" / "INBOX"
    assert settings.tree_for(home, "INBOX") == tmp_path / "home-x.test" / "INBOX"


def test_several_folders_of_one_account_get_their_own_trees(tmp_path):
    """id: ADR-0010"""
    account = ImapSettings(server="s", username="u", folders=("INBOX", "Archive"))
    settings = PipelineSettings(output_dir=tmp_path, imap=account)

    assert settings.tree_for(account, "INBOX") == tmp_path / "u" / "INBOX"
    assert settings.tree_for(account, "Archive") == tmp_path / "u" / "Archive"


def test_a_tree_name_never_carries_an_underscore(tmp_path):
    """`list_unit_dirs` recognises a message folder by the underscore in its
    name and stops descending into it. An account directory that looked like a
    unit would hide every message underneath it.

    id: ADR-0010
    """
    account = ImapSettings(server="s", username="first_last@x.test")
    other = ImapSettings(server="s", username="b@x.test")
    settings = PipelineSettings(output_dir=tmp_path, imap=account, accounts=(other,))

    relative = settings.tree_for(account, "INBOX").relative_to(tmp_path)
    assert all("_" not in part for part in relative.parts)


def test_the_merged_timeline_needs_no_home_of_its_own(tmp_path):
    """Feature 10 left this open, and the answer is that output_dir was always
    above the per-account trees: every account's units are found by one walk.

    id: ADR-0010
    """
    from argos.archive.storage import ArchiveStorage

    work = ImapSettings(server="s", username="work@x.test")
    home = ImapSettings(server="s", username="home@x.test")
    settings = PipelineSettings(output_dir=tmp_path, imap=work, accounts=(home,))
    for account in settings.mail_accounts:
        unit = (
            settings.tree_for(account, "INBOX")
            / "2024-01"
            / "2024-01-05_0900_Betreff_1"
        )
        unit.mkdir(parents=True)
        (unit / "message_body.txt").write_text("text", encoding="utf-8")

    found = ArchiveStorage(tmp_path).list_unit_dirs()

    assert len(found) == 2, "one walk over output_dir must see both accounts"


def test_folders_drops_repeats_and_quotes():
    """id: ADR-0010"""
    account = ImapSettings(folders=('"INBOX"', "INBOX", "Archive", ""))

    assert account.folders == ("INBOX", "Archive")


# ---------------------------------------------------------------------------
# Several accounts, several folders (feature 10)
# ---------------------------------------------------------------------------


def test_one_account_and_one_folder_gets_the_layout_a_second_account_gets(tmp_path):
    """The property that matters most here now: a stream's directory is the
    same whatever else is configured, so nothing configured later moves it.

    id: ADR-0010
    """
    from argos.settings import ImapSettings, PipelineSettings

    account = ImapSettings(server="s", username="one@x.test", folders=("INBOX",))
    alone = PipelineSettings(output_dir=tmp_path, imap=account)
    beside = PipelineSettings(
        output_dir=tmp_path,
        imap=account,
        accounts=(ImapSettings(server="s", username="b@x.test"),),
    )

    assert alone.tree_for(account, "INBOX") == tmp_path / "one-x.test" / "INBOX"
    assert beside.tree_for(account, "INBOX") == alone.tree_for(account, "INBOX")


def test_a_second_account_gets_its_own_tree(tmp_path):
    """id: ADR-0010"""
    from argos.settings import ImapSettings, PipelineSettings

    first = ImapSettings(server="s", username="work@x.test")
    second = ImapSettings(server="s", username="home@x.test")
    settings = PipelineSettings(output_dir=tmp_path, imap=first, accounts=(second,))

    assert settings.tree_for(first, "INBOX") == tmp_path / "work-x.test" / "INBOX"
    assert settings.tree_for(second, "INBOX") == tmp_path / "home-x.test" / "INBOX"


def test_a_second_folder_gets_its_own_tree(tmp_path):
    """Each stream keeps its own .acquisition.sqlite3 inside its own tree, which
    is what stops two of them colliding on UID 4711 without the state store
    having to learn about accounts at all.

    id: ADR-0010
    """
    from argos.settings import ImapSettings, PipelineSettings

    account = ImapSettings(
        server="s", username="one@x.test", folders=("INBOX", "Archive")
    )
    settings = PipelineSettings(output_dir=tmp_path, imap=account)

    assert settings.tree_for(account, "INBOX") == tmp_path / "one-x.test" / "INBOX"
    assert settings.tree_for(account, "Archive") == tmp_path / "one-x.test" / "Archive"


@pytest.mark.parametrize(
    "before, after",
    [
        pytest.param({}, {"accounts": "second"}, id="a second account is added"),
        pytest.param({"accounts": "second"}, {}, id="the second account is removed"),
        pytest.param({}, {"folders": ("INBOX", "Sent")}, id="a folder is added"),
        pytest.param({"folders": ("INBOX", "Sent")}, {}, id="a folder is dropped"),
        pytest.param(
            {"folders": ("INBOX", "Sent")},
            {"folders": ("INBOX", "Sent"), "accounts": "second"},
            id="an account is added to several folders",
        ),
    ],
)
def test_no_config_edit_moves_an_existing_stream(tmp_path, before, after):
    """Bug 88: each of these used to move INBOX's tree with nothing following
    it, so the next export started again from UID 1 beside the old copy. The
    one edit that still renames a directory is a label, which nest-mail
    handles; adding or removing a stream is never a move.

    id: ADR-0010
    """
    second = ImapSettings(
        server="imap.example.invalid",
        username="home@example.invalid",
        folders=("INBOX",),
    )

    def configured(edit: dict) -> PipelineSettings:
        primary = ImapSettings(
            server="imap.example.invalid",
            username="user@example.invalid",
            folders=edit.get("folders", ("INBOX",)),
        )
        accounts = (second,) if edit.get("accounts") else ()
        return PipelineSettings(output_dir=tmp_path, imap=primary, accounts=accounts)

    old, new = configured(before), configured(after)

    assert old.tree_for(old.imap, "INBOX") == new.tree_for(new.imap, "INBOX")
    assert (
        new.tree_for(new.imap, "INBOX") == tmp_path / "user-example.invalid" / "INBOX"
    )


def test_a_label_is_the_one_edit_that_renames_a_stream_directory(tmp_path):
    """The account slug is the account's name on disk; nest-mail moves the tree.

    id: ADR-0010
    """
    plain = ImapSettings(
        server="s", username="user@example.invalid", folders=("INBOX",)
    )
    labelled = ImapSettings(
        server="s", username="user@example.invalid", label="work", folders=("INBOX",)
    )

    assert PipelineSettings(output_dir=tmp_path, imap=plain).tree_for(
        plain, "INBOX"
    ) == (tmp_path / "user-example.invalid" / "INBOX")
    assert PipelineSettings(output_dir=tmp_path, imap=labelled).tree_for(
        labelled, "INBOX"
    ) == (tmp_path / "work" / "INBOX")


def test_a_tree_name_never_contains_an_underscore():
    """`list_unit_dirs` recognises a message folder by the underscore in its
    name, so an account directory called `work_gmail` would be read as one
    message and everything inside it would never be found.

    id: ADR-0010
    """
    from argos.settings import ImapSettings, PipelineSettings

    account = ImapSettings(server="s", username="work_gmail@x.test")
    settings = PipelineSettings(
        output_dir=Path("/box"),
        imap=account,
        accounts=(ImapSettings(server="s", username="b@x.test"),),
    )

    relative = settings.tree_for(account, "INBOX").relative_to(Path("/box"))
    assert all("_" not in part for part in relative.parts)


def test_folders_are_deduplicated_and_ordered_with_the_primary_first():
    """id: ADR-0010"""
    from argos.settings import ImapSettings

    account = ImapSettings(folders=("INBOX", "Archive", "INBOX", ""))

    assert account.folders == ("INBOX", "Archive")


def test_a_folders_list_does_not_imply_inbox(tmp_path):
    """INBOX is exported only when named. An empty folders list is none, not INBOX.

    id: ADR-0010
    """
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(
            {
                "imap": {
                    "server": "s",
                    "username": "u@x.test",
                    "folders": ["Archive"],
                }
            }
        ),
        encoding="utf-8",
    )

    settings = PipelineSettings.resolve(config_file=path, env={})

    assert settings.imap.folders == ("Archive",)


def test_legacy_folder_and_folders_join_one_list(tmp_path):
    """Older configs named one mailbox as folder; it is the same list as folders.

    id: ADR-0010
    """
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(
            {
                "imap": {
                    "server": "s",
                    "username": "u@x.test",
                    "folder": "INBOX",
                    "folders": ["Archive"],
                }
            }
        ),
        encoding="utf-8",
    )

    settings = PipelineSettings.resolve(config_file=path, env={})

    assert settings.imap.folders == ("INBOX", "Archive")


def test_imap_folder_env_joins_folders(tmp_path):
    """id: ADR-0010"""
    settings = PipelineSettings.resolve(
        config_file=tmp_path / "missing.json",
        env={"IMAP_FOLDER": "Work/Inbox"},
        overrides={},
    )
    assert settings.imap.folders == ("Work/Inbox",)


def test_an_extra_account_does_not_gain_inbox_by_default(tmp_path):
    """id: ADR-0010"""
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(
            {
                "imap": {
                    "server": "s",
                    "username": "work@x.test",
                    "folder": "INBOX",
                    "accounts": [
                        {"username": "home@x.test", "folders": ["Projects"]},
                    ],
                }
            }
        ),
        encoding="utf-8",
    )

    extra = PipelineSettings.resolve(config_file=path, env={}).accounts[0]

    assert extra.folders == ("Projects",)
    assert "INBOX" not in extra.folders


def test_an_extra_account_with_no_named_folder_exports_none(tmp_path):
    """id: ADR-0010"""
    path = tmp_path / "config.json"
    path.write_text(
        json.dumps(
            {
                "imap": {
                    "server": "s",
                    "username": "work@x.test",
                    "folder": "INBOX",
                    "accounts": [{"username": "home@x.test"}],
                }
            }
        ),
        encoding="utf-8",
    )

    extra = PipelineSettings.resolve(config_file=path, env={}).accounts[0]

    assert extra.folders == ()


def test_an_extra_account_inherits_the_connection_but_not_the_identity(tmp_path):
    """A second mailbox on the same server needs only its username to connect.
    Folder names are not inherited; INBOX is not assumed.

    id: ADR-0010
    """
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps(
            {
                "imap": {
                    "server": "imap.example.invalid",
                    "username": "work@example.invalid",
                    "accounts": [{"username": "home@example.invalid"}],
                }
            }
        ),
        encoding="utf-8",
    )

    settings = PipelineSettings.resolve(config_file=config)

    assert [a.username for a in settings.mail_accounts] == [
        "work@example.invalid",
        "home@example.invalid",
    ]
    assert settings.accounts[0].server == "imap.example.invalid"
    assert settings.accounts[0].folders == ()


def test_an_account_entry_describing_nothing_is_dropped(tmp_path):
    """Rather than becoming an account that fails to connect halfway through a
    long export.

    id: ADR-0010
    """
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps(
            {
                "imap": {
                    "server": "s",
                    "username": "u@x.test",
                    "accounts": [{"label": "empty"}],
                }
            }
        ),
        encoding="utf-8",
    )

    assert PipelineSettings.resolve(config_file=config).accounts == ()


# ---------------------------------------------------------------------------
# Audit C7: a typo'd key was accepted in complete silence
# ---------------------------------------------------------------------------


def test_the_removed_strategy_key_warns_and_changes_nothing(tmp_path, capsys):
    """A ``config.json`` from before the removal still starts a run.

    id: ADR-0010
    """
    config_file = write_config(tmp_path, {"analysis": {"strategy": "prose"}})
    settings = PipelineSettings.resolve(config_file=config_file, env={}, overrides={})
    assert settings.analysis == PipelineSettings().analysis
    out = capsys.readouterr().out
    assert "unknown keys (ignored): analysis.strategy" in out


def test_a_file_of_typos_warns_and_resolves_like_no_file(tmp_path, capsys):
    """id: ADR-0010"""
    config_file = write_config(tmp_path, {"modle": "x", "timeount": 1})
    from_typos = PipelineSettings.resolve(config_file=config_file, env={}, overrides={})
    from_missing = PipelineSettings.resolve(
        config_file=tmp_path / "does-not-exist.json", env={}, overrides={}
    )
    assert asdict(from_typos) == asdict(from_missing)
    out = capsys.readouterr().out
    assert "unknown keys (ignored)" in out
    assert "modle" in out
    assert "timeount" in out


def test_unknown_nested_key_warns_and_known_keys_still_apply(tmp_path, capsys):
    """id: ADR-0010"""
    config_file = write_config(tmp_path, {"llm": {"timeout": 77, "modle": "typo"}})
    settings = PipelineSettings.resolve(config_file=config_file, env={}, overrides={})
    assert settings.llm.timeout == 77
    out = capsys.readouterr().out
    assert "llm.modle" in out
    assert "unknown keys (ignored)" in out


def test_the_variables_that_serve_reads_are_not_unknown(capsys):
    """id: ADR-0010"""
    env = {
        "ARGOS_IMPORT_DIR": "/in",
        "ARGOS_SERVE_CONTAINER": "1",
        "ARGOS_SERVE_TLS_DIR": "/tls",
    }
    PipelineSettings.resolve(config_file=None, env=env, overrides={})
    assert "Warning" not in capsys.readouterr().out


def test_a_variable_with_a_former_prefix_warns_and_changes_nothing(capsys):
    """id: ADR-0010"""
    env = {"EMAIL_TO_DISK_OCR_LANG": "fra", "CORPUS_IMPORT_DIR": "/in"}
    settings = PipelineSettings.resolve(config_file=None, env=env, overrides={})
    assert settings == PipelineSettings.resolve(config_file=None, env={}, overrides={})
    out = capsys.readouterr().out
    assert "former names (ignored): CORPUS_IMPORT_DIR, EMAIL_TO_DISK_OCR_LANG" in out
    assert "begin with ARGOS_" in out


def test_password_and_legacy_flat_keys_are_not_unknown(tmp_path, capsys):
    """id: ADR-0010"""
    config_file = write_config(
        tmp_path,
        {
            "IMAP_SERVER": "s",
            "USERNAME": "u",
            "FOLDER": "INBOX",
            "OUTPUT_DIR": "./out",
            "TARGET_LANGUAGE": "French",
            "PASSWORD": "secret",
            "imap": {"password": "also-secret"},
        },
    )
    PipelineSettings.resolve(config_file=config_file, env={}, overrides={})
    assert "unknown keys" not in capsys.readouterr().out


def test_legacy_imap_folder_key_is_not_unknown(tmp_path, capsys):
    """id: ADR-0010"""
    config_file = write_config(tmp_path, {"imap": {"server": "s", "folder": "INBOX"}})
    settings = PipelineSettings.resolve(config_file=config_file, env={}, overrides={})
    assert settings.imap.folders == ("INBOX",)
    assert "unknown keys" not in capsys.readouterr().out


def test_generated_config_does_not_warn_about_unknown_keys(tmp_path, capsys):
    """id: ADR-0010"""
    path = tmp_path / "config.json"
    path.write_text(json.dumps(default_config_document(), indent=2), encoding="utf-8")
    PipelineSettings.resolve(config_file=path, env={})
    assert "unknown keys" not in capsys.readouterr().out


def test_unknown_account_key_is_named_with_its_index(tmp_path, capsys):
    """id: ADR-0010"""
    config_file = write_config(
        tmp_path,
        {
            "imap": {
                "server": "s",
                "username": "u@x.test",
                "accounts": [{"username": "v@x.test", "server": "s", "passwd": "x"}],
            }
        },
    )
    PipelineSettings.resolve(config_file=config_file, env={}, overrides={})
    out = capsys.readouterr().out
    assert "imap.accounts[0].passwd" in out


def test_non_object_section_warns_and_is_ignored(tmp_path, capsys):
    """id: ADR-0010"""
    config_file = write_config(tmp_path, {"llm": "ollama"})
    settings = PipelineSettings.resolve(config_file=config_file, env={}, overrides={})
    assert settings.llm == LLMSettings()
    out = capsys.readouterr().out
    assert "must be a JSON object" in out
    assert "str" in out


def test_underscore_comment_keys_are_not_a_convention(tmp_path, capsys):
    """id: ADR-0010"""
    config_file = write_config(
        tmp_path, {"_comment": "not a setting", "llm": {"timeout": 77}}
    )
    settings = PipelineSettings.resolve(config_file=config_file, env={}, overrides={})
    assert settings.llm.timeout == 77
    out = capsys.readouterr().out
    assert "_comment" in out
    assert "unknown keys (ignored)" in out


def test_unknown_env_var_warns_and_known_env_vars_still_apply(tmp_path, capsys):
    """id: ADR-0010"""
    missing = tmp_path / "does-not-exist.json"
    settings = PipelineSettings.resolve(
        config_file=missing,
        env={
            "ARGOS_LLM_TIMEOUT": "77",
            "ARGOS_LLM_MODLE": "typo",
            "PATH": "/usr/bin",
        },
        overrides={},
    )
    assert settings.llm.timeout == 77
    out = capsys.readouterr().out
    assert "ARGOS_LLM_MODLE" in out
    assert "environment has unknown keys (ignored)" in out
    assert "PATH" not in out


def test_known_env_vars_including_the_api_key_do_not_warn(tmp_path, capsys):
    """id: ADR-0010"""
    missing = tmp_path / "does-not-exist.json"
    PipelineSettings.resolve(
        config_file=missing,
        env={
            "ARGOS_LLM_TIMEOUT": "77",
            "ARGOS_LLM_API_KEY": "not-a-real-key",
            "IMAP_PASS": "secret",
            "IMAP_SERVER": "s",
        },
        overrides={},
    )
    assert "unknown keys" not in capsys.readouterr().out


def test_unprefixed_env_typos_are_not_scanned(tmp_path, capsys):
    """IMAP_* is a crowded namespace; only ARGOS_* typos are named.

    id: ADR-0010
    """
    missing = tmp_path / "does-not-exist.json"
    PipelineSettings.resolve(
        config_file=missing, env={"IMAP_SERVR": "typo"}, overrides={}
    )
    assert "unknown keys" not in capsys.readouterr().out


# ---------------------------------------------------------------------------
# An IMAP account cannot take a directory another import files under
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("imap", "account", "directory", "owner", "remedy"),
    [
        pytest.param(
            {"server": "s", "username": "web"},
            "web",
            "web",
            "import-url",
            "Give the account a label (imap.label",
            id="primary username",
        ),
        pytest.param(
            {"server": "s", "username": "Web"},
            "Web",
            "Web",
            "import-url",
            "Give the account a label",
            id="without case: Web/ and web/ are one directory on macOS",
        ),
        pytest.param(
            {"server": "s", "username": "u@example.invalid", "label": "Telegram"},
            "Telegram",
            "Telegram",
            "import-chat (Telegram exports)",
            "Choose another label",
            id="a label that is itself reserved",
        ),
        pytest.param(
            {
                "server": "s",
                "username": "u@example.invalid",
                "accounts": [{"username": "files"}],
            },
            "files",
            "files",
            "import-files",
            "'label' on its imap.accounts entry",
            id="a further account",
        ),
        pytest.param(
            {
                "server": "s",
                "username": "u@example.invalid",
                "accounts": [{"username": "x", "label": "whatsapp"}],
            },
            "whatsapp",
            "whatsapp",
            "import-chat (WhatsApp exports)",
            "Choose another label",
            id="a further account's label",
        ),
        pytest.param(
            {"server": "s", "username": "Chat"},
            "Chat",
            "Chat",
            "chats whose platform is not settled yet (argos nest)",
            "Give the account a label",
            id="chat/, where nest files a chat it cannot settle",
        ),
    ],
)
def test_an_account_on_a_reserved_directory_is_refused_with_the_remedy(
    tmp_path, imap, account, directory, owner, remedy
):
    """Refused rather than renamed: the slug is the account's name on disk,
    and a name the operator did not choose would move the stream the moment
    they changed it.

    id: ADR-0010
    """
    config_file = write_config(tmp_path, {"imap": imap})

    with pytest.raises(ValueError) as refused:
        PipelineSettings.resolve(config_file=config_file, env={})

    message = str(refused.value)
    assert f"IMAP account '{account}'" in message
    assert f"'{directory}/'" in message
    assert f"reserved for {owner}" in message
    assert remedy in message


def test_every_reserved_directory_has_an_owner_to_name():
    """A reserved name without one would refuse with a KeyError, not the remedy.

    id: ADR-0010
    """
    assert set(settings_module._RESERVED_OWNERS) == layout.RESERVED


def test_a_label_takes_the_account_off_the_reserved_directory(tmp_path):
    """id: ADR-0010"""
    config_file = write_config(
        tmp_path,
        {
            "output_dir": str(tmp_path / "box"),
            "imap": {"server": "s", "username": "web", "label": "web-mail"},
        },
    )

    settings = PipelineSettings.resolve(config_file=config_file, env={})

    assert (
        settings.tree_for(settings.imap, "INBOX")
        == tmp_path / "box" / "web-mail" / "INBOX"
    )


def test_a_name_that_only_contains_a_reserved_word_is_not_refused(tmp_path):
    """``web@example.org`` files under ``web-example.org/``, which no import owns.

    id: ADR-0010
    """
    config_file = write_config(
        tmp_path, {"imap": {"server": "s", "username": "web@example.org"}}
    )

    assert (
        PipelineSettings.resolve(config_file=config_file, env={}).imap.name
        == "web@example.org"
    )


def test_the_refusal_is_an_exit_message_not_a_traceback(tmp_path):
    """id: ADR-0010"""
    config_file = write_config(tmp_path, {"imap": {"server": "s", "username": "files"}})

    with pytest.raises(SystemExit, match="reserved for import-files"):
        resolve_or_exit(config_file=config_file, env={})


# ---------------------------------------------------------------------------
# The archive's owner (module 5, review RQ3)
# ---------------------------------------------------------------------------


def test_the_owner_is_every_account_username_that_is_an_address_plus_owner_addresses(
    tmp_path,
):
    """Decided 16 November: tier 2 drops the owner from "shared person" on mail.

    id: ADR-0010
    """
    config_file = write_config(
        tmp_path,
        {
            "owner_addresses": ["Me@Private.example", "first@example.org"],
            "imap": {
                "server": "s",
                "username": "first@example.org",
                "accounts": [{"username": "jdoe"}, {"username": "second@example.org"}],
            },
        },
    )

    settings = PipelineSettings.resolve(config_file=config_file, env={})

    # A login name that is not an address names no header; a repeat is one owner.
    assert settings.archive_owner_addresses == (
        "first@example.org",
        "second@example.org",
        "Me@Private.example",
    )


def test_no_owner_is_known_by_default():
    """id: ADR-0010"""
    assert (
        PipelineSettings.resolve(config_file=None, env={}).archive_owner_addresses == ()
    )


def test_an_owner_address_that_is_not_one_is_named_and_left_out(tmp_path, capsys):
    """id: ADR-0010"""
    config_file = write_config(
        tmp_path, {"owner_addresses": ["me@example.org", "not an address"]}
    )

    settings = PipelineSettings.resolve(config_file=config_file, env={})

    assert settings.owner_addresses == ("me@example.org",)
    assert "'not an address' is not an email address" in capsys.readouterr().out
