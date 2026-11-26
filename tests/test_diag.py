"""Tests for `diag`.

The command exists because four pasted run logs came to 330,000 characters and
carried, between them, about forty numbers that mattered. Each test below is
either one of those numbers surviving the reduction, or something private not
surviving it.
"""

from __future__ import annotations

from pathlib import Path

from email_to_disk.diag import backend_log, bundle
from email_to_disk.diag.redact import GENERIC_NAMES, redact, redact_path

# One `srv update_slots` line, the shape that appeared 1,016 times in the pastes.
SERVER_LOG = """\
srv  update_slots: id  0 | task 1 | n_past = 512, tg = 11.20 t/s, pp = 240.50 t/s
srv  update_slots: id  0 | task 2 | n_past = 1024, tg = 9.80 t/s, pp = 231.00 t/s
srv  update_slots: id  0 | task 3 | n_past = 2048, tg = 4.10 t/s, pp = 180.25 t/s
srv  update_slots: all slots are idle
llama_model_loader: - kv 12: general.file_type u32 = 15
WARNING: slot context shift, prompt is longer than n_ctx
ERROR: failed to decode batch, out of memory
"""


def test_generic_artifact_names_survive_redaction():
    """The first draft of the redactor replaced everything before an extension,
    so a line counting analyses came out as `<unit>.json)` - the diagnostic lost
    the number it was written to report. Names that describe the pipeline rather
    than a person must pass through.

    id: ADR-0010
    """
    text = "Analysed 1384 (0 without analysis.json)"
    assert redact(text) == text
    for name in GENERIC_NAMES:
        assert name in redact(f"/some/archive/{name}"), name


def test_a_unit_name_in_a_path_is_replaced_but_its_extension_is_kept():
    """A unit folder is named from the message, so the name is content. Which
    artifact failed is the diagnostic, so the extension stays.

    id: ADR-0010
    """
    out = redact("/archive/2021-08/Kuendigung Mietvertrag Schmidt.pdf failed")
    assert "Schmidt" not in out
    assert "<unit>.pdf" in out


def test_addresses_accounts_and_phone_numbers_are_replaced():
    """id: ADR-0010"""
    out = redact("from a.person@example.org DE44500105175407324931 +49 30 1234567")
    assert "a.person@example.org" not in out and "<address>" in out
    assert "DE44500105175407324931" not in out and "<account>" in out
    assert "<phone>" in out


def test_the_home_directory_is_collapsed():
    """id: ADR-0010"""
    home = str(Path.home())
    assert home not in redact(f"reading {home}/Desktop/archive")


def test_redact_path_elides_the_leaf_but_keeps_the_chain():
    """id: ADR-0010"""
    out = redact_path("/tmp/archive/2021-08/Some Long Message Name")
    assert out.endswith("/<name>") and "/2021-08/" in out


def test_the_log_is_reported_as_a_distribution_not_as_samples():
    """The whole point: 1,016 lines each carrying one throughput sample became a
    log paste, because reading the distribution meant reading all of them.

    id: ADR-0010
    """
    digest = backend_log.digest_text(SERVER_LOG)
    assert digest.series["tg"].count == 3
    assert digest.series["tg"].low == 4.1
    assert digest.series["tg"].high == 11.2
    assert digest.series["n_past"].high == 2048
    assert "n=3" in digest.series["tg"].line()


def test_errors_and_warnings_are_counted_and_sampled():
    """id: ADR-0010"""
    digest = backend_log.digest_text(SERVER_LOG)
    assert digest.error_total == 1
    assert digest.warning_total == 1
    assert any("out of memory" in line for line in digest.errors)
    assert digest.idle_markers == 1


def test_a_kept_sample_never_exceeds_its_bound():
    """id: ADR-0010"""
    digest = backend_log.digest_text("ERROR: boom\n" * 500)
    assert digest.error_total == 500
    assert len(digest.errors) == backend_log.KEEP_LINES


def test_an_unreadable_log_degrades_instead_of_raising():
    """id: ADR-0010"""
    digest = backend_log.digest_file("/definitely/not/here.log")
    assert digest.empty
    assert digest.errors and "could not read log" in digest.errors[0]


def test_only_the_tail_of_a_large_log_is_read(tmp_path):
    """id: ADR-0010"""
    path = tmp_path / "server.log"
    path.write_text("pp = 1.0 t/s\n" * 20_000, encoding="utf-8")
    digest = backend_log.digest_file(path, max_bytes=2_000)
    assert digest.truncated
    assert digest.lines < 20_000


def test_the_bundle_holds_the_numbers_and_not_the_home_path(tmp_path, settings_for):
    """id: ADR-0010"""
    settings = settings_for(tmp_path / "archive")
    text = bundle.build_bundle(settings, log_path=str(_write_log(tmp_path)))
    assert str(Path.home()) not in text
    for heading in (
        "## Machine",
        "## Settings that govern a run",
        "## Archive",
        "## Backend log",
    ):
        assert heading in text
    assert "local-only gate" in text
    assert "tg:" in text


def test_the_bundle_stays_small_enough_to_read(tmp_path, settings_for):
    """330,000 characters is the thing being replaced.

    id: ADR-0010
    """
    settings = settings_for(tmp_path / "archive")
    text = bundle.build_bundle(
        settings, log_path=str(_write_log(tmp_path, repeat=5_000))
    )
    assert len(text) < 20_000, "a bundle this big would be pasted, not read"


def test_a_missing_archive_is_stated_rather_than_raised(tmp_path, settings_for):
    """id: ADR-0010"""
    settings = settings_for(tmp_path / "nothing-here")
    facts = bundle.archive_facts(settings.output_dir)
    assert facts and "does not exist" in facts[0].value


def test_archive_counts_do_not_descend_into_attachments(tmp_path, settings_for):
    """id: ADR-0010"""
    root = tmp_path / "archive"
    unit = root / "2021-08" / "2021-08-01_1200_A_message_1"
    (unit / "attachments" / "deep_inside").mkdir(parents=True)
    (unit / "analysis.json").write_text("{}", encoding="utf-8")
    facts = {f.label: f.value for f in bundle.archive_facts(root)}
    assert facts["Units"] == "1"
    assert facts["Analysed"].startswith("1 ")


def test_archive_counts_reach_mail_under_its_account_and_folder(tmp_path, settings_for):
    """Mail sits two levels deeper than chat. A two-level scan counted the
    account directory as a date folder and the folder directory as a unit.

    id: ADR-0010
    """
    root = tmp_path / "archive"
    chat = root / "2024-02-01" / "2024-02-01_1200_Chat_1"
    mail = (
        root
        / "user-example.invalid"
        / "INBOX"
        / "2024-01-15"
        / "2024-01-15_0930_Mail_12"
    )
    chat.mkdir(parents=True)
    mail.mkdir(parents=True)
    (mail / "analysis.json").write_text("{}", encoding="utf-8")
    facts = {f.label: f.value for f in bundle.archive_facts(root)}
    assert facts["Date folders"] == "2"
    assert facts["Units"] == "2"
    assert facts["Analysed"].startswith("1 ")


def test_diag_is_registered_and_takes_a_log_path():
    """id: ADR-0010"""
    from email_to_disk.cli import COMMANDS_BY_NAME, build_parser

    assert "diag" in COMMANDS_BY_NAME
    args = build_parser().parse_args(["diag", "--log", "/tmp/x.log"])
    assert args.log == "/tmp/x.log"


def test_diag_makes_no_model_call(tmp_path, settings_for, monkeypatch):
    """`budget` probes the model; `diag` must not. A diagnostic that spends
    inference changes the machine it is describing, and CLAUDE.md forbids
    spending it unasked.

    id: ADR-0010
    """
    import email_to_disk.llm.budget as budget_module

    def explode(*_args, **_kwargs):  # pragma: no cover - the point is it never runs
        raise AssertionError("diag called the model")

    monkeypatch.setattr(budget_module, "measure_throughput", explode)
    bundle.build_bundle(settings_for(tmp_path / "archive"))


def _write_log(tmp_path: Path, repeat: int = 1) -> Path:
    path = tmp_path / "server.log"
    path.write_text(SERVER_LOG * repeat, encoding="utf-8")
    return path


# oMLX logs through Python's `logging` and shares no vocabulary with llama.cpp.
# Real shapes, taken from ~/.omlx/logs/server.log.
OMLX_LOG = """\
2026-08-21 05:34:12,001 - omlx.server - INFO - [-] - Chat completion: model=Qwen3.5-9B-4bit, max_tokens=8192, request_max_tokens=8192
2026-08-21 05:34:13,114 - omlx.scheduler - INFO - [-] - Cache phase timings: boundary_snapshot_save=7930.5ms/1068, store_cache_main_collect=15.1ms/1202
2026-08-21 05:34:59,120 - omlx.scheduler - INFO - [-] - Cache phase timings: boundary_snapshot_save=10946.3ms/1553, store_cache_main_collect=21.1ms/1748
2026-08-21 05:35:01,365 - omlx.server - WARNING - [-] - JSON validation failed: Failed to extract valid JSON from output
2026-08-21 05:35:02,000 - omlx.server - INFO - [-] - Request finished, finish_reason=error_length after a failed retry
"""


def test_a_cumulative_counter_is_reported_per_operation_not_as_a_range():
    """oMLX writes `name=<total>ms/<ops>`, a counter that only rises. Summarising
    it as min/median/max describes how long the log is, and reads as a 10-second
    operation where the truth is 7 milliseconds.

    id: ADR-0010
    """
    series = backend_log.digest_text(OMLX_LOG).series["boundary_snapshot_save"]
    assert series.cumulative
    assert series.operations == 1553
    assert "7.05 ms per op" in series.line()
    assert "median" not in series.line()


def test_a_sampled_metric_is_still_reported_as_a_distribution():
    """The other backend's numbers are samples, and must not be read as counters.

    id: ADR-0010
    """
    series = backend_log.digest_text(SERVER_LOG).series["tg"]
    assert not series.cumulative
    assert "median" in series.line() and "per op" not in series.line()


def test_units_survive_into_the_summary():
    """id: ADR-0010"""
    assert backend_log.digest_text(SERVER_LOG).series["tg"].unit == "t/s"
    assert (
        backend_log.digest_text(OMLX_LOG).series["boundary_snapshot_save"].unit == "ms"
    )


def test_severity_comes_from_the_level_field_when_the_log_states_one():
    """The last oMLX line says "error_length" and "failed" inside an INFO record.
    Keyword matching called that an error; the level field says it is not, and a
    digest that cries wolf on a healthy run is not worth reading.

    id: ADR-0010
    """
    digest = backend_log.digest_text(OMLX_LOG)
    assert digest.error_total == 0
    assert digest.warning_total == 1
    assert "JSON validation failed" in digest.warnings[0]


def test_keyword_severity_still_applies_to_a_log_without_levels():
    """id: ADR-0010"""
    digest = backend_log.digest_text("ERROR: failed to decode batch, out of memory")
    assert digest.error_total == 1


def test_the_omlx_and_ollama_log_paths_are_both_candidates():
    """Both are Homebrew installs here and neither runs as a service, so the
    bundle has to know where each writes rather than relying on a service log.

    id: ADR-0010
    """
    import inspect

    source = inspect.getsource(backend_log.candidate_logs)
    assert '".omlx", "logs", "server.log"' in source
    assert '".ollama", "logs", "server.log"' in source


def test_a_missing_log_points_at_where_a_failed_start_would_have_logged(
    tmp_path, settings_for, monkeypatch
):
    """A server that never binds writes no structured log at all — the bind
    error goes to the service's stdout. That is exactly when `diag` is run, so
    "no log found" alone would be the least useful answer available.

    id: ADR-0010
    """
    monkeypatch.setattr(backend_log, "candidate_logs", lambda: [])
    monkeypatch.setattr(
        backend_log, "stdout_logs", lambda: ["/opt/homebrew/var/log/omlx.log"]
    )
    text = bundle.build_bundle(settings_for(tmp_path / "archive"))
    assert "no log found" in text
    assert "failed to start logs here instead: /opt/homebrew/var/log/omlx.log" in text


def test_the_configured_provider_is_asked_for_its_version(monkeypatch):
    """A run is only reproducible against the engine that produced it, and the
    archive does not record which one that was.

    id: ADR-0010
    """
    from email_to_disk.diag import machine

    monkeypatch.setattr(
        machine, "_run", lambda *argv: "0.5.7" if argv[0] == "omlx" else ""
    )
    facts = machine.provider_facts("omlx")
    assert [f.value for f in facts] == ["0.5.7"]
    assert facts[0].label == "omlx binary"


def test_a_provider_with_no_known_binary_says_nothing(monkeypatch):
    """id: ADR-0010"""
    from email_to_disk.diag import machine

    assert machine.provider_facts("some-future-backend") == []


def test_a_non_version_answer_is_not_reported_as_a_version(monkeypatch):
    """`ollama --version` answers "could not connect to a running Ollama
    instance" when the server is merely idle, which read as a missing binary.

    id: ADR-0010
    """
    from email_to_disk.diag import machine

    monkeypatch.setattr(machine, "_run", lambda *argv: "Warning: could not connect")
    facts = machine.provider_facts("ollama")
    assert facts and "not answering a version query" in facts[0].value


def _asr_settings(settings_for, tmp_path, model="", vad=""):
    from dataclasses import replace

    base = settings_for(tmp_path / "archive")
    return replace(
        base,
        extraction=replace(
            base.extraction, asr_model=str(model), asr_vad_model=str(vad)
        ),
    )


def test_speech_facts_name_the_engine_binary_model_and_vad_without_paths(
    tmp_path, monkeypatch, settings_for
):
    """A transcript is only reproducible against the engine that wrote it; the
    bundle names the model by file name and size, never by where it lives.

    id: ADR-0010
    """
    import subprocess

    from email_to_disk.convert.speech import state
    from email_to_disk.diag import machine

    model = tmp_path / "secret-dir" / "ggml-small.bin"
    model.parent.mkdir()
    model.write_bytes(b"x" * 2048)
    vad = tmp_path / "secret-dir" / "silero.bin"
    vad.write_bytes(b"v")
    monkeypatch.setattr(
        state,
        "which",
        lambda name: (
            f"/opt/secret-bin/{name}" if name in {"whisper-cli", "ffmpeg"} else None
        ),
    )
    monkeypatch.setattr(
        state,
        "runner",
        lambda argv, timeout=None: subprocess.CompletedProcess(
            argv, 0, b"whisper.cpp version: 1.9.5\n", b""
        ),
    )
    facts = machine.speech_facts(_asr_settings(settings_for, tmp_path, model, vad))
    shown = {f.label: f.value for f in facts}
    assert shown["Transcription engine"] == "whisper.cpp"
    assert shown["whisper-cli"].startswith("found")
    assert shown["ffmpeg"].startswith("found")
    assert "1.9.5" in shown["whisper-cli version"]
    assert "ggml-small.bin" in shown["Speech model"] and "2048" in shown["Speech model"]
    assert shown["Voice activity detection"] == "on"
    blob = "\n".join(f"{f.label} {f.value}" for f in facts)
    assert (
        "secret-dir" not in blob
        and "secret-bin" not in blob
        and str(tmp_path) not in blob
    )


def test_speech_facts_when_nothing_is_installed_or_configured(
    tmp_path, monkeypatch, settings_for
):
    """id: ADR-0010"""
    from email_to_disk.convert.speech import state
    from email_to_disk.diag import machine

    monkeypatch.setattr(state, "which", lambda name: None)
    shown = {
        f.label: f.value
        for f in machine.speech_facts(_asr_settings(settings_for, tmp_path))
    }
    assert shown["whisper-cli"] == "not found"
    assert shown["ffmpeg"] == "not found"
    assert shown["Speech model"] == "not configured"
    assert shown["Voice activity detection"] == "off"
    assert "whisper-cli version" not in shown


def test_the_bundle_carries_the_speech_facts(tmp_path, monkeypatch, settings_for):
    """id: ADR-0010"""
    from email_to_disk.convert.speech import state

    monkeypatch.setattr(state, "which", lambda name: None)
    text = bundle.build_bundle(settings_for(tmp_path / "archive"))
    assert "Transcription engine" in text


def _fake_whisper(monkeypatch, runner):
    from email_to_disk.convert.speech import state

    monkeypatch.setattr(
        state,
        "which",
        lambda name: "/opt/x/whisper-cli" if name == "whisper-cli" else None,
    )
    monkeypatch.setattr(state, "runner", runner)


def test_whisper_version_call_has_a_time_out_and_a_hang_is_version_unknown(
    tmp_path, monkeypatch, settings_for
):
    """id: ADR-0010"""
    import subprocess

    from email_to_disk.diag import machine

    seen = {}

    def hang(argv, timeout=None):
        seen["timeout"] = timeout
        raise subprocess.TimeoutExpired(argv, timeout)

    _fake_whisper(monkeypatch, hang)
    shown = {
        f.label: f.value
        for f in machine.speech_facts(_asr_settings(settings_for, tmp_path))
    }
    assert seen["timeout"] == 5
    assert shown["whisper-cli version"] == "unknown"


def test_whisper_version_fact_is_only_the_matched_number_never_the_line(
    tmp_path, monkeypatch, settings_for
):
    """id: ADR-0010"""
    import subprocess

    from email_to_disk.diag import machine

    out = b"whisper.cpp version: 1.7.5 (built from /opt/builds/alice-private/whisper.cpp)\n"
    _fake_whisper(
        monkeypatch,
        lambda argv, timeout=None: subprocess.CompletedProcess(argv, 0, out, b""),
    )
    shown = {
        f.label: f.value
        for f in machine.speech_facts(_asr_settings(settings_for, tmp_path))
    }
    assert shown["whisper-cli version"] == "1.7.5"

    for text in (
        b"error: unknown argument: --version\n",
        b"version ~/secret/whisper\n",
    ):
        _fake_whisper(
            monkeypatch,
            lambda argv, timeout=None, t=text: subprocess.CompletedProcess(
                argv, 0, t, b""
            ),
        )
        facts = machine.speech_facts(_asr_settings(settings_for, tmp_path))
        shown = {f.label: f.value for f in facts}
        assert shown["whisper-cli version"] == "unknown"
        assert "secret" not in "".join(f.value for f in facts)


def test_vad_is_on_only_when_its_model_file_exists(tmp_path, monkeypatch, settings_for):
    """id: ADR-0010"""
    from email_to_disk.convert.speech import state
    from email_to_disk.diag import machine

    monkeypatch.setattr(state, "which", lambda name: None)
    missing = tmp_path / "models" / "vad-bob.bin"
    shown = {
        f.label: f.value
        for f in machine.speech_facts(
            _asr_settings(settings_for, tmp_path, vad=missing)
        )
    }
    assert shown["Voice activity detection"] == "model not found"
    assert (
        "vad-bob" not in shown["Voice activity detection"]
        and "models" not in shown["Voice activity detection"]
    )
    missing.parent.mkdir()
    missing.write_bytes(b"v")
    shown = {
        f.label: f.value
        for f in machine.speech_facts(
            _asr_settings(settings_for, tmp_path, vad=missing)
        )
    }
    assert shown["Voice activity detection"] == "on"


def test_diag_prints_the_facts_of_any_registered_engine_without_naming_it(
    tmp_path, monkeypatch, settings_for
):
    """The engine owns its facts (`Transcriber.facts`): a second one shows up in diag with no edit to diag.

    id: ADR-0010
    """
    from dataclasses import replace

    from email_to_disk.convert import speech
    from email_to_disk.convert.speech import state
    from email_to_disk.convert.speech.base import Transcriber
    from email_to_disk.diag import machine

    asked = {}

    class FakeEngine(Transcriber):
        name = "fake.asr"

        def check(self, settings, which):
            return []

        def transcribe(self, wav, *, language, settings, run):
            raise NotImplementedError

        def provenance(self, settings, run):
            raise NotImplementedError

        def facts(self, settings, which, run):
            asked["which"] = which("fake-asr")
            return [
                ("fake-asr", "found" if asked["which"] else "not found"),
                ("fake-asr version", "9.9"),
            ]

    speech.register(FakeEngine)
    try:
        monkeypatch.setattr(
            state,
            "which",
            lambda name: "/opt/x/fake-asr" if name == "fake-asr" else None,
        )
        base = settings_for(tmp_path / "archive")
        settings = replace(
            base, extraction=replace(base.extraction, asr_engine="fake.asr")
        )
        facts = machine.speech_facts(settings)
    finally:
        speech._ENGINES.pop("fake.asr", None)

    labels = [f.label for f in facts]
    assert labels[:4] == [
        "Transcription engine",
        "fake-asr",
        "fake-asr version",
        "ffmpeg",
    ]
    assert {f.label: f.value for f in facts}["fake-asr version"] == "9.9"
    assert "whisper-cli" not in labels
    assert "fake.asr" not in speech.engine_names()
