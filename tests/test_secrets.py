import json
from pathlib import Path
import subprocess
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
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr="")


class TestKeychainSecretProvider:
    def test_get_returns_password_on_success(self):
        provider = KeychainSecretProvider()
        with patch("subprocess.run", return_value=_completed(0, "hunter2\n")) as mock_run:
            result = provider.get(SERVICE_NAME, "alice")

        assert result == "hunter2"
        mock_run.assert_called_once()
        called_args = mock_run.call_args[0][0]
        assert called_args[0] == "security"
        assert "alice" in called_args

    def test_exit_code_44_yields_none_not_an_exception(self):
        provider = KeychainSecretProvider()
        with patch("subprocess.run", return_value=_completed(44)):
            result = provider.get(SERVICE_NAME, "alice")

        assert result is None

    def test_other_nonzero_exit_code_yields_none(self):
        provider = KeychainSecretProvider()
        with patch("subprocess.run", return_value=_completed(1)):
            result = provider.get(SERVICE_NAME, "alice")

        assert result is None

    def test_missing_security_binary_marks_unavailable_without_raising(self):
        provider = KeychainSecretProvider()
        with patch("subprocess.run", side_effect=FileNotFoundError):
            result = provider.get(SERVICE_NAME, "alice")

        assert result is None
        assert provider.is_available() is False

        # A subsequent call short-circuits instead of trying subprocess again.
        with patch("subprocess.run") as mock_run:
            assert provider.get(SERVICE_NAME, "alice") is None
            mock_run.assert_not_called()

    def test_set_uses_argument_list_never_shell(self):
        provider = KeychainSecretProvider()
        with patch("subprocess.run", return_value=_completed(0)) as mock_run:
            assert provider.set(SERVICE_NAME, "alice", "s3cret") is True

        _, kwargs = mock_run.call_args
        assert "shell" not in kwargs or kwargs["shell"] is False
        call_list = mock_run.call_args[0][0]
        assert isinstance(call_list, list)
        assert "s3cret" in call_list

    def test_delete_treats_not_found_as_success(self):
        provider = KeychainSecretProvider()
        with patch("subprocess.run", return_value=_completed(44)):
            assert provider.delete(SERVICE_NAME, "alice") is True


class TestChainedSecretProvider:
    def test_falls_through_keychain_env_prompt_in_order(self):
        keychain = KeychainSecretProvider()
        env_provider = EnvSecretProvider(env={})
        prompt_provider = PromptSecretProvider()

        chain = ChainedSecretProvider([keychain, env_provider, prompt_provider])

        with patch("subprocess.run", return_value=_completed(44)):  # Keychain: not found
            with patch("getpass.getpass", return_value="typed-password") as mock_prompt:
                value, source = chain.get_with_source(SERVICE_NAME, "alice")

        assert value == "typed-password"
        assert source is prompt_provider
        mock_prompt.assert_called_once()

    def test_keychain_hit_short_circuits_env_and_prompt(self):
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
        chain = ChainedSecretProvider([EnvSecretProvider(env={})])
        with patch("getpass.getpass", return_value=""):
            with pytest.raises(RuntimeError):
                get_imap_password("alice", chain=chain, keychain=KeychainSecretProvider())

    def test_offers_to_persist_after_successful_prompt(self):
        keychain = KeychainSecretProvider()
        prompt_provider = PromptSecretProvider()
        chain = ChainedSecretProvider([prompt_provider])

        with patch("subprocess.run", return_value=_completed(0)) as mock_run:
            with patch("getpass.getpass", return_value="typed-password"):
                with patch("builtins.input", return_value="y"):
                    password = get_imap_password("alice", chain=chain, keychain=keychain)

        assert password == "typed-password"
        # The persistence write went through the Keychain provider.
        assert mock_run.called

    def test_does_not_persist_when_password_came_from_keychain(self):
        keychain = KeychainSecretProvider()
        chain = ChainedSecretProvider([keychain])

        with patch("subprocess.run", return_value=_completed(0, "kc-password\n")) as mock_run:
            with patch("builtins.input") as mock_input:
                password = get_imap_password("alice", chain=chain, keychain=keychain)

        assert password == "kc-password"
        mock_input.assert_not_called()
        mock_run.assert_called_once()  # only the initial lookup, no persistence prompt/write


class TestMigratePlaintextPassword:
    def test_no_config_file_returns_false(self, tmp_path: Path):
        assert migrate_plaintext_password(tmp_path / "missing.json") is False

    def test_empty_password_returns_false_without_prompting(self, tmp_path: Path):
        config_file = tmp_path / "config.json"
        config_file.write_text(json.dumps({"PASSWORD": ""}), encoding="utf-8")

        with patch("builtins.input") as mock_input:
            assert migrate_plaintext_password(config_file) is False
        mock_input.assert_not_called()

    def test_declining_leaves_file_untouched(self, tmp_path: Path):
        config_file = tmp_path / "config.json"
        original = {"USERNAME": "alice", "PASSWORD": "plaintext-secret"}
        config_file.write_text(json.dumps(original, indent=2), encoding="utf-8")

        with patch("builtins.input", return_value="n"):
            result = migrate_plaintext_password(config_file)

        assert result is False
        assert json.loads(config_file.read_text()) == original

    def test_successful_migration_strips_password_and_preserves_other_keys(self, tmp_path: Path):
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
        exception, since it runs unconditionally before every CLI command."""
        config_file = tmp_path / "config.json"
        original = {"USERNAME": "alice", "PASSWORD": "plaintext-secret"}
        config_file.write_text(json.dumps(original, indent=2), encoding="utf-8")
        keychain = KeychainSecretProvider()

        with patch("subprocess.run", return_value=_completed(0)) as mock_run:  # Keychain write succeeds
            with patch("builtins.input", return_value="y"):
                with patch.object(Path, "write_text", side_effect=PermissionError("read-only filesystem")):
                    result = migrate_plaintext_password(config_file, keychain=keychain)  # must not raise

        assert result is False
        assert mock_run.called  # the Keychain write really was attempted (and, per the mock, succeeded)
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
