import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

import pytest

from email_to_disk.secrets import (
    SERVICE_NAME,
    ChainedSecretProvider,
    EnvSecretProvider,
    KeychainSecretProvider,
    PromptSecretProvider,
    get_imap_password,
    migrate_plaintext_password,
)


def _completed(returncode: int, stdout: str = "") -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(
        args=[], returncode=returncode, stdout=stdout, stderr=""
    )


class _Stdin:
    """Stands in for ``sys.stdin``: a terminal or not, and optionally closed."""

    def __init__(self, tty: bool, closed: bool = False) -> None:
        self._tty = tty
        self._closed = closed

    def isatty(self) -> bool:
        if self._closed:
            raise ValueError("I/O operation on closed file")
        return self._tty


class _FakeKeychain:
    """Records writes instead of touching the macOS Keychain."""

    def __init__(self) -> None:
        self.writes: list[tuple[str, str, str]] = []

    def is_available(self) -> bool:
        return True

    def set(self, service: str, account: str, password: str) -> bool:
        self.writes.append((service, account, password))
        return True


class TestKeychainSecretProvider:
    def test_get_returns_password_on_success(self):
        """id: ADR-0010"""
        provider = KeychainSecretProvider()
        with patch(
            "subprocess.run", return_value=_completed(0, "hunter2\n")
        ) as mock_run:
            result = provider.get(SERVICE_NAME, "alice")

        assert result == "hunter2"
        mock_run.assert_called_once()
        called_args = mock_run.call_args[0][0]
        assert called_args[0] == "security"
        assert "alice" in called_args

    def test_exit_code_44_yields_none_not_an_exception(self):
        """id: ADR-0010"""
        provider = KeychainSecretProvider()
        with patch("subprocess.run", return_value=_completed(44)):
            result = provider.get(SERVICE_NAME, "alice")

        assert result is None

    def test_other_nonzero_exit_code_yields_none(self):
        """id: ADR-0010"""
        provider = KeychainSecretProvider()
        with patch("subprocess.run", return_value=_completed(1)):
            result = provider.get(SERVICE_NAME, "alice")

        assert result is None

    def test_missing_security_binary_marks_unavailable_without_raising(self):
        """id: ADR-0010"""
        provider = KeychainSecretProvider()
        with patch("subprocess.run", side_effect=FileNotFoundError):
            result = provider.get(SERVICE_NAME, "alice")

        assert result is None
        assert provider.is_available() is False

        # A subsequent call short-circuits instead of trying subprocess again.
        with patch("subprocess.run") as mock_run:
            assert provider.get(SERVICE_NAME, "alice") is None
            mock_run.assert_not_called()

    def test_set_sends_the_password_on_stdin_not_argv(self):
        """Audit L8: -w password put the secret in ps for the life of security.

        id: ADR-0010
        """
        provider = KeychainSecretProvider()
        with patch("subprocess.run", return_value=_completed(0)) as mock_run:
            assert provider.set(SERVICE_NAME, "alice", "s3cret") is True

        args, kwargs = mock_run.call_args
        assert "shell" not in kwargs or kwargs["shell"] is False
        call_list = args[0]
        assert isinstance(call_list, list)
        assert "s3cret" not in call_list
        assert kwargs.get("input") == "s3cret"
        assert call_list[-1] == "-w"

    def test_delete_treats_not_found_as_success(self):
        """id: ADR-0010"""
        provider = KeychainSecretProvider()
        with patch("subprocess.run", return_value=_completed(44)):
            assert provider.delete(SERVICE_NAME, "alice") is True


class TestChainedSecretProvider:
    def test_falls_through_keychain_env_prompt_in_order(self):
        """id: ADR-0010"""
        keychain = KeychainSecretProvider()
        env_provider = EnvSecretProvider(env={})
        prompt_provider = PromptSecretProvider()

        chain = ChainedSecretProvider([keychain, env_provider, prompt_provider])

        with patch(
            "subprocess.run", return_value=_completed(44)
        ):  # Keychain: not found
            with patch("getpass.getpass", return_value="typed-password") as mock_prompt:
                value, source = chain.get_with_source(SERVICE_NAME, "alice")

        assert value == "typed-password"
        assert source is prompt_provider
        mock_prompt.assert_called_once()

    def test_keychain_hit_short_circuits_env_and_prompt(self):
        """id: ADR-0010"""
        keychain = KeychainSecretProvider()
        env_provider = EnvSecretProvider(env={"IMAP_PASS": "should-not-be-used"})
        prompt_provider = PromptSecretProvider()
        chain = ChainedSecretProvider([keychain, env_provider, prompt_provider])

        with patch("subprocess.run", return_value=_completed(0, "keychain-password\n")):
            with patch("getpass.getpass") as mock_prompt:
                value, source = chain.get_with_source(SERVICE_NAME, "alice")

        assert value == "keychain-password"
        assert source is keychain
        mock_prompt.assert_not_called()

    def test_env_hit_short_circuits_prompt_when_keychain_misses(self):
        """id: ADR-0010"""
        keychain = KeychainSecretProvider()
        env_provider = EnvSecretProvider(env={"IMAP_PASS": "env-password"})
        prompt_provider = PromptSecretProvider()
        chain = ChainedSecretProvider([keychain, env_provider, prompt_provider])

        with patch("subprocess.run", return_value=_completed(44)):
            with patch("getpass.getpass") as mock_prompt:
                value, source = chain.get_with_source(SERVICE_NAME, "alice")

        assert value == "env-password"
        assert source is env_provider
        mock_prompt.assert_not_called()

    def test_all_miss_returns_none(self):
        """id: ADR-0010"""
        keychain = KeychainSecretProvider()
        env_provider = EnvSecretProvider(env={})
        prompt_provider = PromptSecretProvider()
        chain = ChainedSecretProvider([keychain, env_provider, prompt_provider])

        with patch("subprocess.run", return_value=_completed(44)):
            with patch("getpass.getpass", return_value=""):
                value, source = chain.get_with_source(SERVICE_NAME, "alice")

        assert value is None
        assert source is None


class TestGetImapPassword:
    def test_raises_when_chain_exhausted(self):
        """id: ADR-0010"""
        chain = ChainedSecretProvider([EnvSecretProvider(env={})])
        with patch("getpass.getpass", return_value=""):
            with pytest.raises(RuntimeError):
                get_imap_password(
                    "alice", chain=chain, keychain=KeychainSecretProvider()
                )

    def test_offers_to_persist_after_successful_prompt(self):
        """id: ADR-0010"""
        keychain = KeychainSecretProvider()
        prompt_provider = PromptSecretProvider()
        chain = ChainedSecretProvider([prompt_provider])

        with patch("subprocess.run", return_value=_completed(0)) as mock_run:
            with patch("getpass.getpass", return_value="typed-password"):
                with patch("builtins.input", return_value="y"):
                    password = get_imap_password(
                        "alice", chain=chain, keychain=keychain
                    )

        assert password == "typed-password"
        # The persistence write went through the Keychain provider.
        assert mock_run.called

    def test_does_not_persist_when_password_came_from_keychain(self):
        """id: ADR-0010"""
        keychain = KeychainSecretProvider()
        chain = ChainedSecretProvider([keychain])

        with patch(
            "subprocess.run", return_value=_completed(0, "kc-password\n")
        ) as mock_run:
            with patch("builtins.input") as mock_input:
                password = get_imap_password("alice", chain=chain, keychain=keychain)

        assert password == "kc-password"
        mock_input.assert_not_called()
        mock_run.assert_called_once()  # only the initial lookup, no persistence prompt/write


class TestMigratePlaintextPassword:
    @pytest.fixture(autouse=True)
    def _a_terminal(self, monkeypatch):
        # These tests answer the question, so they run as if from a terminal;
        # pytest's own stdin is not one, and neither is a launchd job's.
        monkeypatch.setattr(sys, "stdin", _Stdin(tty=True))

    @pytest.mark.parametrize(
        "stdin",
        [_Stdin(tty=False), _Stdin(tty=False, closed=True), None],
        ids=["not-a-tty", "closed", "absent"],
    )
    def test_without_a_terminal_it_does_not_ask_and_leaves_the_file_alone(
        self, tmp_path: Path, monkeypatch, capsys, stdin
    ):
        """RC23: input() before every command raised EOFError with no TTY.

        id: ADR-0010
        """
        config_file = tmp_path / "config.json"
        config_file.write_text(
            json.dumps({"USERNAME": "alice", "PASSWORD": "plaintext-secret"}, indent=2),
            encoding="utf-8",
        )
        before = config_file.read_bytes()
        monkeypatch.setattr(sys, "stdin", stdin)
        keychain = _FakeKeychain()

        # What input() really does with no terminal behind it.
        with patch("builtins.input", side_effect=EOFError) as mock_input:
            result = migrate_plaintext_password(config_file, keychain=keychain)

        assert result is False
        mock_input.assert_not_called()
        assert keychain.writes == []
        assert config_file.read_bytes() == before
        out = capsys.readouterr().out
        assert "stores your IMAP password in plaintext" in out
        assert "no terminal to ask in" in out
        assert "next run from a terminal" in out

    def test_a_terminal_that_hits_end_of_input_does_not_raise(
        self, tmp_path: Path, capsys
    ):
        """isatty() can say yes and input() still find nothing: Ctrl-D, a closed pty.

        id: ADR-0010
        """
        config_file = tmp_path / "config.json"
        config_file.write_text(
            json.dumps({"USERNAME": "alice", "PASSWORD": "plaintext-secret"}, indent=2),
            encoding="utf-8",
        )
        before = config_file.read_bytes()
        keychain = _FakeKeychain()

        with patch("builtins.input", side_effect=EOFError) as mock_input:
            result = migrate_plaintext_password(config_file, keychain=keychain)

        assert result is False
        mock_input.assert_called_once()
        assert keychain.writes == []
        assert config_file.read_bytes() == before
        assert "no terminal to ask in" in capsys.readouterr().out

    def test_a_terminal_and_a_yes_still_moves_the_password(self, tmp_path: Path):
        """id: ADR-0010"""
        config_file = tmp_path / "config.json"
        config_file.write_text(
            json.dumps({"USERNAME": "alice", "PASSWORD": "plaintext-secret"}, indent=2),
            encoding="utf-8",
        )
        keychain = _FakeKeychain()

        with patch("builtins.input", return_value="y"):
            result = migrate_plaintext_password(config_file, keychain=keychain)

        assert result is True
        assert keychain.writes == [(SERVICE_NAME, "alice", "plaintext-secret")]
        assert json.loads(config_file.read_text())["PASSWORD"] == ""

    def test_no_config_file_returns_false(self, tmp_path: Path):
        """id: ADR-0010"""
        assert migrate_plaintext_password(tmp_path / "missing.json") is False

    def test_empty_password_returns_false_without_prompting(self, tmp_path: Path):
        """id: ADR-0010"""
        config_file = tmp_path / "config.json"
        config_file.write_text(json.dumps({"PASSWORD": ""}), encoding="utf-8")

        with patch("builtins.input") as mock_input:
            assert migrate_plaintext_password(config_file) is False
        mock_input.assert_not_called()

    def test_declining_leaves_file_untouched(self, tmp_path: Path):
        """id: ADR-0010"""
        config_file = tmp_path / "config.json"
        original = {"USERNAME": "alice", "PASSWORD": "plaintext-secret"}
        config_file.write_text(json.dumps(original, indent=2), encoding="utf-8")

        with patch("builtins.input", return_value="n"):
            result = migrate_plaintext_password(config_file)

        assert result is False
        assert json.loads(config_file.read_text()) == original

    def test_successful_migration_strips_password_and_preserves_other_keys(
        self, tmp_path: Path
    ):
        """id: ADR-0010"""
        config_file = tmp_path / "config.json"
        original = {
            "IMAP_SERVER": "imap.example.com",
            "USERNAME": "alice",
            "PASSWORD": "plaintext-secret",
            "FOLDER": "INBOX",
        }
        config_file.write_text(json.dumps(original, indent=2), encoding="utf-8")
        keychain = KeychainSecretProvider()

        with patch("subprocess.run", return_value=_completed(0)) as mock_run:
            with patch("builtins.input", return_value="y"):
                result = migrate_plaintext_password(config_file, keychain=keychain)

        assert result is True
        updated = json.loads(config_file.read_text())
        assert updated["PASSWORD"] == ""
        assert updated["IMAP_SERVER"] == "imap.example.com"
        assert updated["USERNAME"] == "alice"
        assert updated["FOLDER"] == "INBOX"
        assert mock_run.called

    def test_keychain_write_failure_leaves_file_untouched(self, tmp_path: Path):
        """id: ADR-0010"""
        config_file = tmp_path / "config.json"
        original = {"USERNAME": "alice", "PASSWORD": "plaintext-secret"}
        config_file.write_text(json.dumps(original, indent=2), encoding="utf-8")
        keychain = KeychainSecretProvider()

        with patch("subprocess.run", return_value=_completed(1)):  # write fails
            with patch("builtins.input", return_value="y"):
                result = migrate_plaintext_password(config_file, keychain=keychain)

        assert result is False
        assert json.loads(config_file.read_text()) == original

    def test_config_write_failure_after_keychain_success_does_not_raise(
        self, tmp_path: Path, capsys
    ):
        """Bug 10: the Keychain write already succeeded (password is safe) when
        the config.json rewrite fails - this must not propagate an uncaught
        exception, since it runs unconditionally before every CLI command.

        id: ADR-0010
        """
        config_file = tmp_path / "config.json"
        original = {"USERNAME": "alice", "PASSWORD": "plaintext-secret"}
        config_file.write_text(json.dumps(original, indent=2), encoding="utf-8")
        keychain = KeychainSecretProvider()

        with patch(
            "subprocess.run", return_value=_completed(0)
        ) as mock_run:  # Keychain write succeeds
            with patch("builtins.input", return_value="y"):
                with patch.object(
                    Path,
                    "write_text",
                    side_effect=PermissionError("read-only filesystem"),
                ):
                    result = migrate_plaintext_password(
                        config_file, keychain=keychain
                    )  # must not raise

        assert result is False
        assert (
            mock_run.called
        )  # the Keychain write really was attempted (and, per the mock, succeeded)
        # The plaintext file is untouched (the failed write never landed) - it
        # was never cleared, but it also was not corrupted or partially written.
        assert json.loads(config_file.read_text()) == original

        message = capsys.readouterr().out
        assert "alice" in message
        assert "Keychain" in message
        assert str(config_file) in message
        # The message must make the mixed state unambiguous: secret is safe,
        # only the file is stale.
        assert "saved" in message.lower() or "stored" in message.lower()

    def test_nested_username_is_the_keychain_account(self, tmp_path: Path):
        """C9: the generated nested shape has imap.username, not USERNAME.

        id: ADR-0010
        """
        config_file = tmp_path / "config.json"
        config_file.write_text(
            json.dumps(
                {
                    "imap": {
                        "server": "imap.example.invalid",
                        "username": "alice@example.invalid",
                    },
                    "PASSWORD": "plaintext-secret",
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        keychain = KeychainSecretProvider()

        with patch("subprocess.run", return_value=_completed(0)) as mock_run:
            with patch("builtins.input", return_value="y"):
                result = migrate_plaintext_password(config_file, keychain=keychain)

        assert result is True
        updated = json.loads(config_file.read_text())
        assert updated["PASSWORD"] == ""
        assert updated["imap"]["username"] == "alice@example.invalid"
        args = mock_run.call_args[0][0]
        assert args[args.index("-a") + 1] == "alice@example.invalid"

    def test_legacy_username_wins_over_nested_for_the_keychain_account(
        self, tmp_path: Path
    ):
        """id: ADR-0010"""
        config_file = tmp_path / "config.json"
        config_file.write_text(
            json.dumps(
                {
                    "USERNAME": "alice@legacy.invalid",
                    "PASSWORD": "plaintext-secret",
                    "imap": {"username": "bob@nested.invalid"},
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        with patch("subprocess.run", return_value=_completed(0)) as mock_run:
            with patch("builtins.input", return_value="y"):
                assert (
                    migrate_plaintext_password(
                        config_file, keychain=KeychainSecretProvider()
                    )
                    is True
                )
        args = mock_run.call_args[0][0]
        assert args[args.index("-a") + 1] == "alice@legacy.invalid"

    def test_nested_imap_password_is_migrated_and_removed(self, tmp_path: Path):
        """id: ADR-0010"""
        config_file = tmp_path / "config.json"
        config_file.write_text(
            json.dumps(
                {
                    "imap": {
                        "username": "alice@example.invalid",
                        "password": "hidden-in-nested",
                    }
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        keychain = KeychainSecretProvider()

        with patch("subprocess.run", return_value=_completed(0)) as mock_run:
            with patch("builtins.input", return_value="y"):
                result = migrate_plaintext_password(config_file, keychain=keychain)

        assert result is True
        updated = json.loads(config_file.read_text())
        assert "password" not in updated["imap"]
        args = mock_run.call_args[0][0]
        assert args[args.index("-a") + 1] == "alice@example.invalid"

    def test_password_with_no_username_is_left_in_place(self, tmp_path: Path, capsys):
        """C9: filing under account '' then erasing the plaintext is how the secret was lost.

        id: ADR-0010
        """
        config_file = tmp_path / "config.json"
        original = {"PASSWORD": "orphan-secret"}
        config_file.write_text(json.dumps(original, indent=2), encoding="utf-8")

        with patch("subprocess.run") as mock_run:
            with patch("builtins.input") as mock_input:
                result = migrate_plaintext_password(
                    config_file, keychain=KeychainSecretProvider()
                )

        assert result is False
        mock_run.assert_not_called()
        mock_input.assert_not_called()
        assert json.loads(config_file.read_text()) == original
        message = capsys.readouterr().out
        assert (
            "empty account" in message.lower() or "no account name" in message.lower()
        )

    def test_extra_account_password_uses_that_entry_username(self, tmp_path: Path):
        """id: ADR-0010"""
        config_file = tmp_path / "config.json"
        config_file.write_text(
            json.dumps(
                {
                    "imap": {
                        "username": "work@example.invalid",
                        "accounts": [
                            {
                                "username": "home@example.invalid",
                                "password": "home-secret",
                            }
                        ],
                    }
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        keychain = KeychainSecretProvider()

        with patch("subprocess.run", return_value=_completed(0)) as mock_run:
            with patch("builtins.input", return_value="y"):
                result = migrate_plaintext_password(config_file, keychain=keychain)

        assert result is True
        updated = json.loads(config_file.read_text())
        assert "password" not in updated["imap"]["accounts"][0]
        args = mock_run.call_args[0][0]
        assert args[args.index("-a") + 1] == "home@example.invalid"

    def test_conflicting_passwords_for_one_username_are_left_in_place(
        self, tmp_path: Path
    ):
        """id: ADR-0010"""
        config_file = tmp_path / "config.json"
        original = {
            "USERNAME": "alice",
            "PASSWORD": "first-secret",
            "imap": {"password": "second-secret"},
        }
        config_file.write_text(json.dumps(original, indent=2), encoding="utf-8")

        with patch("subprocess.run") as mock_run:
            with patch("builtins.input") as mock_input:
                result = migrate_plaintext_password(
                    config_file, keychain=KeychainSecretProvider()
                )

        assert result is False
        mock_run.assert_not_called()
        mock_input.assert_not_called()
        assert json.loads(config_file.read_text()) == original


class TestEnvSecretProvider:
    def test_imap_user_pins_imap_pass_to_that_account(self):
        """C10: a second account must not inherit the first password from IMAP_PASS.

        id: ADR-0010
        """
        provider = EnvSecretProvider(
            env={
                "IMAP_PASS": "alice-password",
                "IMAP_USER": "alice@example.invalid",
            }
        )
        assert provider.get(SERVICE_NAME, "alice@example.invalid") == "alice-password"
        assert provider.get(SERVICE_NAME, "bob@example.invalid") is None

    def test_imap_pass_without_imap_user_still_answers_any_account(self):
        """Single-account scripts set only IMAP_PASS, and keep working.

        With more than one account it is ignored (C10): ``tests/test_m7c_imap_pass.py``.

        id: ADR-0010
        """
        provider = EnvSecretProvider(env={"IMAP_PASS": "shared-password"})
        assert provider.get(SERVICE_NAME, "alice@example.invalid") == "shared-password"
        assert provider.get(SERVICE_NAME, "bob@example.invalid") == "shared-password"
