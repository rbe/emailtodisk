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

    def test_it_says_pausing_does_not_free_the_models_memory(self, tmp_path: Path, capsys):
        """"I need the machine back" and "the run is paused" are not the same
        sentence, and learning that during the twenty minutes is worse."""
        control.write_state(tmp_path, control.PAUSED)

        def resume_shortly():
            time.sleep(0.05)
            control.write_state(tmp_path, control.RUNNING)

        threading.Thread(target=resume_shortly, daemon=True).start()
        control.wait_while_paused(tmp_path, poll_seconds=0.02)
        out = capsys.readouterr().out
        assert "memory" in out.lower()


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
