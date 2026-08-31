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
    than a person must pass through."""
    text = "Analysed 1384 (0 without analysis.json)"
    assert redact(text) == text
    for name in GENERIC_NAMES:
        assert name in redact(f"/some/archive/{name}"), name


def test_a_unit_name_in_a_path_is_replaced_but_its_extension_is_kept():
    """A unit folder is named from the message, so the name is content. Which
    artifact failed is the diagnostic, so the extension stays."""
    out = redact("/archive/2021-08/Kuendigung Mietvertrag Schmidt.pdf failed")
    assert "Schmidt" not in out
    assert "<unit>.pdf" in out


def test_addresses_accounts_and_phone_numbers_are_replaced():
    out = redact("from a.person@example.org DE44500105175407324931 +49 30 1234567")
    assert "a.person@example.org" not in out and "<address>" in out
    assert "DE44500105175407324931" not in out and "<account>" in out
    assert "<phone>" in out


def test_the_home_directory_is_collapsed():
    home = str(Path.home())
    assert home not in redact(f"reading {home}/Desktop/archive")


def test_redact_path_elides_the_leaf_but_keeps_the_chain():
    out = redact_path("/tmp/archive/2021-08/Some Long Message Name")
    assert out.endswith("/<name>") and "/2021-08/" in out


def test_the_log_is_reported_as_a_distribution_not_as_samples():
    """The whole point: 1,016 lines each carrying one throughput sample became a
    log paste, because reading the distribution meant reading all of them."""
    digest = backend_log.digest_text(SERVER_LOG)
    assert digest.series["tg"].count == 3
    assert digest.series["tg"].low == 4.1
    assert digest.series["tg"].high == 11.2
    assert digest.series["n_past"].high == 2048
    assert "n=3" in digest.series["tg"].line()


def test_errors_and_warnings_are_counted_and_sampled():
    digest = backend_log.digest_text(SERVER_LOG)
    assert digest.error_total == 1
    assert digest.warning_total == 1
    assert any("out of memory" in line for line in digest.errors)
    assert digest.idle_markers == 1


def test_a_kept_sample_never_exceeds_its_bound():
    digest = backend_log.digest_text("ERROR: boom\n" * 500)
    assert digest.error_total == 500
    assert len(digest.errors) == backend_log.KEEP_LINES


def test_an_unreadable_log_degrades_instead_of_raising():
    digest = backend_log.digest_file("/definitely/not/here.log")
    assert digest.empty
    assert digest.errors and "could not read log" in digest.errors[0]


def test_only_the_tail_of_a_large_log_is_read(tmp_path):
    path = tmp_path / "server.log"
    path.write_text("pp = 1.0 t/s\n" * 20_000, encoding="utf-8")
    digest = backend_log.digest_file(path, max_bytes=2_000)
    assert digest.truncated
    assert digest.lines < 20_000


def test_the_bundle_holds_the_numbers_and_not_the_home_path(tmp_path, settings_for):
    settings = settings_for(tmp_path / "archive")
    text = bundle.build_bundle(settings, log_path=str(_write_log(tmp_path)))
    assert str(Path.home()) not in text
    for heading in ("## Machine", "## Settings that govern a run", "## Archive", "## Backend log"):
        assert heading in text
    assert "local-only gate" in text
    assert "tg:" in text


def test_the_bundle_stays_small_enough_to_read(tmp_path, settings_for):
    """330,000 characters is the thing being replaced."""
    settings = settings_for(tmp_path / "archive")
    text = bundle.build_bundle(settings, log_path=str(_write_log(tmp_path, repeat=5_000)))
    assert len(text) < 20_000, "a bundle this big would be pasted, not read"


def test_a_missing_archive_is_stated_rather_than_raised(tmp_path, settings_for):
    settings = settings_for(tmp_path / "nothing-here")
    facts = bundle.archive_facts(settings.output_dir)
    assert facts and "does not exist" in facts[0].value


def test_archive_counts_do_not_descend_into_attachments(tmp_path, settings_for):
    root = tmp_path / "archive"
    unit = root / "2021-08" / "a-message"
    (unit / "attachments" / "deep").mkdir(parents=True)
    (unit / "analysis.json").write_text("{}", encoding="utf-8")
    facts = {f.label: f.value for f in bundle.archive_facts(root)}
    assert facts["Units"] == "1"
    assert facts["Analysed"].startswith("1 ")


def test_diag_is_registered_and_takes_a_log_path():
    from email_to_disk.cli import COMMANDS_BY_NAME, build_parser

    assert "diag" in COMMANDS_BY_NAME
    args = build_parser().parse_args(["diag", "--log", "/tmp/x.log"])
    assert args.log == "/tmp/x.log"


def test_diag_makes_no_model_call(tmp_path, settings_for, monkeypatch):
    """`budget` probes the model; `diag` must not. A diagnostic that spends
    inference changes the machine it is describing, and CLAUDE.md forbids
    spending it unasked."""
    import email_to_disk.llm.budget as budget_module

    def explode(*_args, **_kwargs):  # pragma: no cover - the point is it never runs
        raise AssertionError("diag called the model")

    monkeypatch.setattr(budget_module, "measure_throughput", explode)
    bundle.build_bundle(settings_for(tmp_path / "archive"))


def _write_log(tmp_path: Path, repeat: int = 1) -> Path:
    path = tmp_path / "server.log"
    path.write_text(SERVER_LOG * repeat, encoding="utf-8")
    return path
