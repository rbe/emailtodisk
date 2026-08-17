"""Tests for pause / resume / stop.

The point of this feature is handing the GPU to something else for twenty
minutes and taking it back. So the tests that matter are: a paused run makes no
model calls, a stopped run still writes its timeline, and a broken control file
cannot halt a run that is otherwise fine.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import pytest

from email_to_disk import control


class TestState:
    def test_no_control_file_means_running(self, tmp_path: Path):
        assert control.read_state(tmp_path).state == control.RUNNING
        assert not control.read_state(tmp_path).is_paused

    def test_round_trip(self, tmp_path: Path):
        control.write_state(tmp_path, control.PAUSED, "building something")
        state = control.read_state(tmp_path)
        assert state.is_paused
        assert state.note == "building something"

    def test_a_corrupt_control_file_fails_open(self, tmp_path: Path):
        """A run that is otherwise fine must not be halted by a bad file, and
        `running` is the overwhelmingly common truth."""
        control.control_path(tmp_path).write_text("{ not json", encoding="utf-8")
        assert control.read_state(tmp_path).state == control.RUNNING

    def test_an_unknown_state_fails_open(self, tmp_path: Path):
        control.control_path(tmp_path).write_text(
            json.dumps({"state": "havering"}), encoding="utf-8"
        )
        assert control.read_state(tmp_path).state == control.RUNNING

    def test_writing_an_unknown_state_is_refused(self, tmp_path: Path):
        with pytest.raises(ValueError, match="havering"):
            control.write_state(tmp_path, "havering")

    def test_the_control_file_is_hidden(self, tmp_path: Path):
        """It lives in the mailbox, and every scan skips dotted names - so it
        can never be mistaken for a message folder or a source document."""
        control.write_state(tmp_path, control.PAUSED)
        assert control.control_path(tmp_path).name.startswith(".")

    def test_clear_reports_whether_there_was_one(self, tmp_path: Path):
        assert control.clear(tmp_path) is False
        control.write_state(tmp_path, control.PAUSED)
        assert control.clear(tmp_path) is True


class TestWaiting:
    def test_a_running_state_does_not_wait_or_print(self, tmp_path: Path, capsys):
        state = control.wait_while_paused(tmp_path)
        assert state.state == control.RUNNING
        assert capsys.readouterr().out == "", "a run that was never paused prints nothing"

    def test_it_blocks_until_resumed(self, tmp_path: Path, capsys):
        control.write_state(tmp_path, control.PAUSED)

        def resume_shortly():
            time.sleep(0.15)
            control.write_state(tmp_path, control.RUNNING)

        threading.Thread(target=resume_shortly, daemon=True).start()
        started = time.time()
        state = control.wait_while_paused(tmp_path, poll_seconds=0.02)

        assert state.state == control.RUNNING
        assert time.time() - started >= 0.1, "it must actually have waited"
        out = capsys.readouterr().out
        assert "Paused" in out and "Resuming" in out

    def test_stopping_also_ends_the_wait(self, tmp_path: Path):
        control.write_state(tmp_path, control.PAUSED)

        def stop_shortly():
            time.sleep(0.1)
            control.write_state(tmp_path, control.STOPPING)

        threading.Thread(target=stop_shortly, daemon=True).start()
        state = control.wait_while_paused(tmp_path, poll_seconds=0.02)
        assert state.is_stopping

    def test_the_note_reaches_whoever_finds_it_paused(self, tmp_path: Path, capsys):
        control.write_state(tmp_path, control.PAUSED, "need the GPU for a build")

        def resume_shortly():
            time.sleep(0.05)
            control.write_state(tmp_path, control.RUNNING)

        threading.Thread(target=resume_shortly, daemon=True).start()
        control.wait_while_paused(tmp_path, poll_seconds=0.02)
        assert "need the GPU for a build" in capsys.readouterr().out

    def test_a_model_backed_stage_says_pausing_does_not_free_its_memory(
        self, tmp_path: Path, capsys
    ):
        """"I need the machine back" and "the run is paused" are not the same
        sentence, and learning that during the twenty minutes is worse."""
        control.write_state(tmp_path, control.PAUSED)

        def resume_shortly():
            time.sleep(0.05)
            control.write_state(tmp_path, control.RUNNING)

        threading.Thread(target=resume_shortly, daemon=True).start()
        control.wait_while_paused(tmp_path, poll_seconds=0.02, model_backed=True)
        assert "memory" in capsys.readouterr().out.lower()

    def test_a_stage_with_no_model_does_not_claim_one_is_loaded(
        self, tmp_path: Path, capsys
    ):
        """convert runs OCR and subprocesses; pausing it genuinely does return
        the whole machine, and saying otherwise would cost the user the twenty
        minutes they were trying to reclaim."""
        control.write_state(tmp_path, control.PAUSED)

        def resume_shortly():
            time.sleep(0.05)
            control.write_state(tmp_path, control.RUNNING)

        threading.Thread(target=resume_shortly, daemon=True).start()
        control.wait_while_paused(tmp_path, poll_seconds=0.02)
        out = capsys.readouterr().out
        assert "Paused" in out
        assert "model" not in out.lower()


class TestTheAnalysisLoopObeysIt:
    """What the feature is actually for, tested through the real loop."""

    def _mailbox(self, tmp_path):
        from tests.fixtures import MailboxSpec, build_mailbox

        return build_mailbox(
            tmp_path / "mailbox",
            MailboxSpec(groups=frozenset({"plain_text", "html_only", "long_subject"})),
        )

    def test_a_stopping_run_makes_no_model_call_and_still_writes_the_timeline(
        self, tmp_path: Path, settings_for, monkeypatch, capsys
    ):
        from email_to_disk.analysis.pipeline import process_mailbox_timeline

        class Exploding:
            def check_health(self):
                return None

            def generate_structured(self, *a, **k):
                raise AssertionError("a stopped run must not reach the model")

            def generate(self, *a, **k):
                raise AssertionError("a stopped run must not reach the model")

        root = self._mailbox(tmp_path)
        monkeypatch.setattr(
            "email_to_disk.analysis.pipeline.create_provider", lambda *a, **k: Exploding()
        )
        control.write_state(root, control.STOPPING)

        process_mailbox_timeline(settings_for(root))

        out = capsys.readouterr().out
        assert "Stopped early" in out
        assert (root / "MASTER_TIMELINE.md").exists(), (
            "the timeline must describe what is on disk, not the run before this one"
        )

    def test_a_run_with_no_control_file_proceeds_normally(
        self, tmp_path: Path, settings_for, monkeypatch, capsys
    ):
        from email_to_disk.analysis.pipeline import process_mailbox_timeline

        calls = []

        class Counting:
            def check_health(self):
                return None

            def generate_structured(self, *a, **k):
                calls.append(1)
                return {"language": "de", "gist": "g", "participants": [],
                        "events": [], "action_items": []}

        root = self._mailbox(tmp_path)
        monkeypatch.setattr(
            "email_to_disk.analysis.pipeline.create_provider", lambda *a, **k: Counting()
        )

        process_mailbox_timeline(settings_for(root))

        assert calls, "the model should have been called"
        assert "Stopped early" not in capsys.readouterr().out

    def test_stopping_leaves_finished_work_on_disk_for_the_next_run(
        self, tmp_path: Path, settings_for, monkeypatch
    ):
        """The resume story: stop, restart the same command, continue."""
        from email_to_disk.analysis.pipeline import process_mailbox_timeline

        seen = []

        class StopsAfterOne:
            def check_health(self):
                return None

            def generate_structured(self, *a, **k):
                seen.append(1)
                if len(seen) == 1:
                    control.write_state(root, control.STOPPING)
                return {"language": "de", "gist": "g", "participants": [],
                        "events": [], "action_items": []}

        root = self._mailbox(tmp_path)
        monkeypatch.setattr(
            "email_to_disk.analysis.pipeline.create_provider", lambda *a, **k: StopsAfterOne()
        )

        process_mailbox_timeline(settings_for(root))
        written = list(root.rglob("analysis.json"))

        assert len(seen) == 1, "it should have stopped before the second message"
        assert len(written) == 1, "and the first message's work must be on disk"


class TestEveryLongStageObeysIt:
    """summarize was the only stage that obeyed control when it shipped.

    convert runs OCR and is genuinely CPU-hungry; export holds an IMAP
    connection; translate is one model call per chunk. All three are long enough
    that wanting the machine back mid-run is the normal case.
    """

    def test_convert_stops_without_converting_anything(
        self, tmp_path: Path, settings_for, capsys
    ):
        from email_to_disk.extractors import run_extraction
        from tests.fixtures import MailboxSpec, build_mailbox

        root = build_mailbox(
            tmp_path / "mailbox",
            MailboxSpec(groups=frozenset({"multipart_mixed_attachments"})),
        )
        control.write_state(root, control.STOPPING)

        stats = run_extraction(settings_for(root))

        assert "Stopped early" in capsys.readouterr().out
        assert stats.converted == 0, "a stopped convert must convert nothing"

    def test_convert_untouched_files_are_left_for_the_next_run(
        self, tmp_path: Path, settings_for
    ):
        """A stop must not record a failure: the next run has to see these files
        exactly as it would have seen them without this one."""
        from email_to_disk.extractors import run_extraction
        from tests.fixtures import MailboxSpec, build_mailbox

        root = build_mailbox(
            tmp_path / "mailbox",
            MailboxSpec(groups=frozenset({"multipart_mixed_attachments"})),
        )
        control.write_state(root, control.STOPPING)
        run_extraction(settings_for(root))

        control.clear(root)
        stats = run_extraction(settings_for(root))
        assert stats.converted > 0, "the next run must pick them up"

    def test_convert_pause_is_announced_once_not_once_per_worker(
        self, tmp_path: Path, settings_for, capsys
    ):
        """Eight workers must not print eight banners."""
        import threading

        from email_to_disk.extractors import run_extraction
        from tests.fixtures import MailboxSpec, build_mailbox

        root = build_mailbox(
            tmp_path / "mailbox",
            MailboxSpec(groups=frozenset({"multipart_mixed_attachments"})),
        )
        control.write_state(root, control.PAUSED)

        def resume_shortly():
            time.sleep(0.2)
            control.write_state(root, control.RUNNING)

        threading.Thread(target=resume_shortly, daemon=True).start()
        run_extraction(settings_for(root, **{"extraction.workers": 4}))

        assert capsys.readouterr().out.count("⏸") == 1

    def test_translate_stops_without_calling_the_model(
        self, tmp_path: Path, settings_for, monkeypatch, capsys
    ):
        from email_to_disk import translator

        class Exploding:
            def check_health(self):
                return None

            def generate(self, *a, **k):
                raise AssertionError("a stopped translate must not reach the model")

        root = tmp_path / "mailbox"
        (root / "2024-01" / "msg_1").mkdir(parents=True)
        (root / "2024-01" / "msg_1" / "attachment.md").write_text("Hallo", encoding="utf-8")
        monkeypatch.setattr(translator, "create_provider", lambda *a, **k: Exploding())
        control.write_state(root, control.STOPPING)

        translator.translate_files(settings_for(root, **{"translation.target_language": "en"}))

        assert "Stopped early" in capsys.readouterr().out

    def test_export_stops_before_fetching(self, tmp_path, monkeypatch, capsys):
        """Checked before the fetch, so a pause holds the connection open rather
        than stopping mid-download."""
        import imaplib

        from email_to_disk import mail_exporter
        from tests import test_mail_exporter as harness

        # What the module's own `fake_imap` fixture does; it is local to that
        # file, and copying four lines beats making it importable.
        harness.FakeIMAP.instances = []
        harness.FakeIMAPConfig.messages = {
            10: harness.plain_message("First"),
            20: harness.plain_message("Second"),
        }
        harness.FakeIMAPConfig.uidvalidity = 9000
        harness.FakeIMAPConfig.reject_peek = False
        harness.FakeIMAPConfig.interrupt_after = None
        harness.FakeIMAPConfig.report_uidvalidity = True
        monkeypatch.setattr(imaplib, "IMAP4_SSL", harness.FakeIMAP)
        monkeypatch.setattr(imaplib, "IMAP4", harness.FakeIMAPPlain)
        monkeypatch.setattr(mail_exporter, "get_imap_password", lambda username: "secret")

        settings = harness.make_settings(tmp_path)
        control.write_state(settings.output_dir, control.STOPPING)

        mail_exporter.export_emails(settings)

        out = capsys.readouterr().out
        assert "Stopped early" in out
        assert "(interrupted)" in out, "the summary must not claim a clean finish"
        assert not list(settings.output_dir.glob("*/*/email.eml")), "nothing fetched"


class TestUnload:
    """Pausing frees the GPU but not the 5-10 GB the weights hold, and "I need
    the machine back" usually means the memory. This is the other half."""

    def test_ollama_unloads_with_keep_alive_zero(self):
        import json as _json
        from unittest.mock import MagicMock, patch

        from email_to_disk.llm.ollama import OllamaProvider

        provider = OllamaProvider(model="qwen3.5:9b", host="http://localhost:11434")
        response = MagicMock()
        response.read.return_value = b"{}"
        response.__enter__.return_value = response
        response.__exit__.return_value = False

        with patch("email_to_disk.llm.ollama.urllib.request.urlopen") as urlopen:
            urlopen.return_value = response
            message = provider.unload()

        sent = _json.loads(urlopen.call_args[0][0].data.decode("utf-8"))
        assert sent["keep_alive"] == 0
        assert sent["prompt"] == "", "unloading must not cost a generation"
        assert sent["model"] == "qwen3.5:9b"
        assert "qwen3.5:9b" in message

    def test_omlx_uses_its_own_unload_endpoint(self):
        from unittest.mock import MagicMock, patch

        from email_to_disk.llm.omlx import OMLXProvider

        provider = OMLXProvider(model="Qwen3.5-9B-MLX-4bit", host="http://h/v1", api_key="k")
        response = MagicMock()
        response.read.return_value = b"{}"
        response.__enter__.return_value = response
        response.__exit__.return_value = False

        with patch("email_to_disk.llm.omlx.urllib.request.urlopen") as urlopen:
            urlopen.return_value = response
            provider.unload()

        assert urlopen.call_args[0][0].full_url == (
            "http://h/v1/models/Qwen3.5-9B-MLX-4bit/unload"
        )

    def test_a_provider_that_cannot_unload_says_so(self):
        from email_to_disk.llm.openai_provider import OpenAIProvider

        with pytest.raises(NotImplementedError, match="Stop the server"):
            OpenAIProvider().unload()

    def test_unloading_a_running_run_warns_first(
        self, tmp_path: Path, settings_for, monkeypatch, capsys
    ):
        """A pause takes effect only after the current message, so unloading
        immediately hits a generation in flight."""
        from email_to_disk.cli import _unload_model

        monkeypatch.setattr(
            "email_to_disk.llm.create_provider", lambda *a, **k: _Releasing()
        )
        _unload_model(settings_for(tmp_path))

        out = capsys.readouterr().out
        assert "not paused" in out
        assert "released" in out

    def test_unloading_a_paused_run_does_not_warn(
        self, tmp_path: Path, settings_for, monkeypatch, capsys
    ):
        from email_to_disk.cli import _unload_model

        control.write_state(tmp_path, control.PAUSED)
        monkeypatch.setattr(
            "email_to_disk.llm.create_provider", lambda *a, **k: _Releasing()
        )
        _unload_model(settings_for(tmp_path))

        out = capsys.readouterr().out
        assert "not paused" not in out
        assert "released" in out


class _Releasing:
    """A provider that reports a successful release."""

    def unload(self) -> str:
        return "released"
