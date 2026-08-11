"""IMAP password storage, backed by the macOS Keychain.

The password is never a field on PipelineSettings: it is fetched lazily,
right before an IMAP connection is made, and must never be printed or
written to any file the pipeline produces.

Default lookup chain: Keychain -> environment variable -> interactive
prompt. After a successful interactive prompt, the user is offered a
chance to persist the password into the Keychain so they are only asked
once.
"""

from __future__ import annotations

import getpass
import json
import os
from pathlib import Path
import subprocess
from typing import Protocol

# Stable Keychain service name; the IMAP username is used as the account.
SERVICE_NAME = "email-to-disk"

# "security" exit code meaning "no matching item found".
_NOT_FOUND = 44


class SecretProvider(Protocol):
    def get(self, service: str, account: str) -> str | None: ...


class KeychainSecretProvider:
    """Reads/writes the macOS Keychain by shelling out to the `security` binary."""

    def __init__(self) -> None:
        self._available = True

    def is_available(self) -> bool:
        return self._available

    def get(self, service: str, account: str) -> str | None:
        if not self._available:
            return None
        try:
            result = subprocess.run(
                ["security", "find-generic-password", "-s", service, "-a", account, "-w"],
                capture_output=True,
                text=True,
            )
        except FileNotFoundError:
            self._available = False
            return None

        if result.returncode == _NOT_FOUND:
            return None
        if result.returncode != 0:
            return None
        password = result.stdout.strip()
        return password or None

    def set(self, service: str, account: str, password: str) -> bool:
        if not self._available:
            return False
        try:
            # `-w` with no value would read the password interactively from
            # stdin, which is safer (avoids the value appearing in `ps`
            # output for the brief life of the process) but impractical to
            # drive programmatically here. We accept the tradeoff and pass
            # the value directly; never log this command or its arguments.
            result = subprocess.run(
                ["security", "add-generic-password", "-U", "-s", service, "-a", account, "-w", password],
                capture_output=True,
                text=True,
            )
        except FileNotFoundError:
            self._available = False
            return False
        return result.returncode == 0

    def delete(self, service: str, account: str) -> bool:
        if not self._available:
            return False
        try:
            result = subprocess.run(
                ["security", "delete-generic-password", "-s", service, "-a", account],
                capture_output=True,
                text=True,
            )
        except FileNotFoundError:
            self._available = False
            return False
        return result.returncode == 0 or result.returncode == _NOT_FOUND


class EnvSecretProvider:
    """Reads the password from an environment variable (default IMAP_PASS)."""

    def __init__(self, env: dict | None = None, var_name: str = "IMAP_PASS") -> None:
        self._env = env if env is not None else os.environ
        self._var_name = var_name

    def get(self, service: str, account: str) -> str | None:
        return self._env.get(self._var_name) or None


class PromptSecretProvider:
    """Asks the user for the password on stdin, hiding the input."""

    def get(self, service: str, account: str) -> str | None:
        return getpass.getpass(f"IMAP password for {account} (hidden input): ") or None


class ChainedSecretProvider:
    """Tries a list of providers in order and returns the first hit."""

    def __init__(self, providers: list[SecretProvider]) -> None:
        self.providers = providers

    def get(self, service: str, account: str) -> str | None:
        value, _ = self.get_with_source(service, account)
        return value

    def get_with_source(self, service: str, account: str) -> tuple[str | None, SecretProvider | None]:
        for provider in self.providers:
            value = provider.get(service, account)
            if value:
                return value, provider
        return None, None


def default_secret_chain(keychain: KeychainSecretProvider | None = None) -> ChainedSecretProvider:
    return ChainedSecretProvider([keychain or KeychainSecretProvider(), EnvSecretProvider(), PromptSecretProvider()])


def _prompt_yes_no(question: str, default: bool = True) -> bool:
    suffix = "[Y/n]" if default else "[y/N]"
    answer = input(f"{question} {suffix} ").strip().lower()
    if not answer:
        return default
    return answer in ("y", "yes")


def get_imap_password(
    username: str,
    chain: ChainedSecretProvider | None = None,
    keychain: KeychainSecretProvider | None = None,
) -> str:
    """Fetch the IMAP password via Keychain -> env -> prompt, in that order.

    If the password came from an interactive prompt, offers to persist it
    into the Keychain so the user is only asked once.
    """
    keychain = keychain or KeychainSecretProvider()
    chain = chain or default_secret_chain(keychain)

    password, source = chain.get_with_source(SERVICE_NAME, username)
    if password is None:
        raise RuntimeError(f"No IMAP password available for account '{username}'.")

    if isinstance(source, PromptSecretProvider) and keychain.is_available():
        if _prompt_yes_no("Save this password in the macOS Keychain so you are not asked again?", default=True):
            if keychain.set(SERVICE_NAME, username, password):
                print("Password saved to Keychain.")
            else:
                print("Could not save password to Keychain; you will be prompted again next time.")

    return password


def migrate_plaintext_password(config_file: Path, keychain: KeychainSecretProvider | None = None) -> bool:
    """Move a plaintext PASSWORD out of config.json into the macOS Keychain.

    Only rewrites config.json after the Keychain write has succeeded, and
    preserves the rest of the file's contents/key order/indentation.
    Returns True if a migration was performed. If the Keychain write succeeds
    but rewriting config.json then fails (permissions, read-only mount, a
    sync lock), the secret is left safely in the Keychain, a warning
    explains the mixed state, and this returns False rather than raising -
    this runs unconditionally before every command, so an uncaught exception
    here would otherwise break the whole tool.
    """
    path = Path(config_file)
    if not path.is_file():
        return False

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False

    password = data.get("PASSWORD")
    if not password:
        return False

    username = data.get("USERNAME") or ""
    print(
        f"\nWARNING: '{path}' stores your IMAP password in plaintext.\n"
        "It is strongly recommended to move it into the macOS Keychain instead."
    )
    if not _prompt_yes_no(
        f"Move the password for '{username}' into the Keychain and remove it from {path.name}?",
        default=True,
    ):
        return False

    keychain = keychain or KeychainSecretProvider()
    if not keychain.is_available():
        print("Keychain is not available on this system; leaving config.json unchanged.")
        return False

    if not keychain.set(SERVICE_NAME, username, password):
        print("Failed to write to Keychain; leaving config.json unchanged.")
        return False

    data["PASSWORD"] = ""
    try:
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    except OSError as e:
        # The Keychain write above already succeeded, so the password itself is
        # safe - only the plaintext copy in config.json failed to be cleared.
        # This runs unconditionally before every command, so a bare exception
        # here would make the whole tool unusable until the file is writable
        # again; report the mixed state precisely and let the caller carry on.
        print(
            f"\nWARNING: password for '{username}' was saved to the Keychain, but "
            f"{path} could not be updated to remove the plaintext copy: {e}\n"
            f"Both copies are now active - the Keychain one will be used going "
            f"forward. Remove the \"PASSWORD\" value from {path.name} by hand "
            f"once it is writable again."
        )
        return False

    print(f"Password moved to Keychain (service='{SERVICE_NAME}', account='{username}'). config.json updated.")
    return True
