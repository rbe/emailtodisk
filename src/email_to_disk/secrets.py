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
import sys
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
                [
                    "security",
                    "find-generic-password",
                    "-s",
                    service,
                    "-a",
                    account,
                    "-w",
                ],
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
            # ``-w`` with no value reads the password from stdin, so it never
            # appears in ``ps`` (audit L8). ``input=`` is enough; the old
            # comment that this was impractical was wrong.
            result = subprocess.run(
                [
                    "security",
                    "add-generic-password",
                    "-U",
                    "-s",
                    service,
                    "-a",
                    account,
                    "-w",
                ],
                input=password,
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


#: Whether this process has said that an unpinned ``IMAP_PASS`` is ignored.
#: Once is enough: an export looks the password up per account and folder.
_IGNORED_ENV_SAID = False


class EnvSecretProvider:
    """Reads the password from an environment variable (default IMAP_PASS).

    ``IMAP_PASS`` is one value. When ``IMAP_USER`` names an account, the
    variable answers only for that account — otherwise a second mailbox
    would inherit the first password (audit C10, bug 66). With ``IMAP_USER``
    unset it answers only when ``account_count`` is 1, the single-account
    script case; with more accounts configured it is ignored, and the run
    says so once, without the value (bug 111).
    """

    def __init__(
        self,
        env: dict | None = None,
        var_name: str = "IMAP_PASS",
        account_count: int = 1,
    ) -> None:
        self._env = env if env is not None else os.environ
        self._var_name = var_name
        self._account_count = account_count

    def get(self, service: str, account: str) -> str | None:
        value = self._env.get(self._var_name) or None
        pinned = (self._env.get("IMAP_USER") or "").strip()
        if pinned:
            return value if pinned == account else None
        if value and self._account_count > 1:
            _say_unpinned_ignored(self._var_name, self._account_count)
            return None
        return value


def _say_unpinned_ignored(var_name: str, account_count: int) -> None:
    global _IGNORED_ENV_SAID
    if _IGNORED_ENV_SAID:
        return
    _IGNORED_ENV_SAID = True
    print(
        f"{var_name} is ignored: {account_count} IMAP accounts are configured and "
        f"IMAP_USER does not say which one it belongs to. Set IMAP_USER to that "
        f"account, or keep each password in the Keychain."
    )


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

    def get_with_source(
        self, service: str, account: str
    ) -> tuple[str | None, SecretProvider | None]:
        for provider in self.providers:
            value = provider.get(service, account)
            if value:
                return value, provider
        return None, None


def default_secret_chain(
    keychain: KeychainSecretProvider | None = None, account_count: int = 1
) -> ChainedSecretProvider:
    return ChainedSecretProvider(
        [
            keychain or KeychainSecretProvider(),
            EnvSecretProvider(account_count=account_count),
            PromptSecretProvider(),
        ]
    )


def _prompt_yes_no(question: str, default: bool = True) -> bool:
    suffix = "[Y/n]" if default else "[y/N]"
    answer = input(f"{question} {suffix} ").strip().lower()
    if not answer:
        return default
    return answer in ("y", "yes")


_NO_TERMINAL = (
    "Migration skipped: there is no terminal to ask in. "
    "It will be offered on the next run from a terminal."
)


def _stdin_is_a_terminal() -> bool:
    """Whether ``input()`` has someone to ask: false for a pipe, a job, or no stdin."""
    stdin = sys.stdin
    if stdin is None:
        return False
    try:
        return stdin.isatty()
    except (AttributeError, ValueError, OSError):  # ValueError: a closed stream
        return False


def get_imap_password(
    username: str,
    chain: ChainedSecretProvider | None = None,
    keychain: KeychainSecretProvider | None = None,
    *,
    account_count: int = 1,
) -> str:
    """Fetch the IMAP password via Keychain -> env -> prompt, in that order.

    ``account_count`` is how many IMAP accounts the settings configure; with
    more than one, ``IMAP_PASS`` answers only for the account ``IMAP_USER``
    names (``EnvSecretProvider``). If the password came from an interactive
    prompt, offers to persist it into the Keychain so the user is only asked
    once.
    """
    keychain = keychain or KeychainSecretProvider()
    chain = chain or default_secret_chain(keychain, account_count=account_count)

    password, source = chain.get_with_source(SERVICE_NAME, username)
    if password is None:
        raise RuntimeError(f"No IMAP password available for account '{username}'.")

    if isinstance(source, PromptSecretProvider) and keychain.is_available():
        if _prompt_yes_no(
            "Save this password in the macOS Keychain so you are not asked again?",
            default=True,
        ):
            if keychain.set(SERVICE_NAME, username, password):
                print("Password saved to Keychain.")
            else:
                print(
                    "Could not save password to Keychain; you will be prompted again next time."
                )

    return password


def _imap_section(data: dict) -> dict:
    section = data.get("imap")
    return section if isinstance(section, dict) else {}


def _primary_username(data: dict) -> str:
    """The account ``get_imap_password`` will be called with for the primary.

    Settings lets a legacy ``USERNAME`` win over ``imap.username``, so the
    Keychain slot has to use the same winner or the secret lands where the
    later lookup will not look.
    """
    username = data.get("USERNAME")
    if isinstance(username, str) and username.strip():
        return username.strip()
    nested = _imap_section(data).get("username")
    if isinstance(nested, str) and nested.strip():
        return nested.strip()
    return ""


def _plaintext_slots(data: dict) -> list[tuple[str, str, str]]:
    """``(username, password, slot)`` for every plaintext password in *data*.

    *slot* is a path used only to clear that copy after a successful
    Keychain write: ``PASSWORD``, ``imap.password``, or
    ``imap.accounts.N.password``.
    """
    slots: list[tuple[str, str, str]] = []
    primary = _primary_username(data)
    password = data.get("PASSWORD")
    if isinstance(password, str) and password:
        slots.append((primary, password, "PASSWORD"))

    imap = _imap_section(data)
    nested_password = imap.get("password")
    if isinstance(nested_password, str) and nested_password:
        slots.append((primary, nested_password, "imap.password"))

    accounts = imap.get("accounts")
    if not isinstance(accounts, list):
        return slots
    for index, entry in enumerate(accounts):
        if not isinstance(entry, dict):
            continue
        extra_password = entry.get("password")
        if not isinstance(extra_password, str) or not extra_password:
            continue
        extra_user = entry.get("username")
        username = extra_user.strip() if isinstance(extra_user, str) else ""
        slots.append((username, extra_password, f"imap.accounts.{index}.password"))
    return slots


def _clear_slot(data: dict, slot: str) -> None:
    if slot == "PASSWORD":
        data["PASSWORD"] = ""
        return
    imap = data.get("imap")
    if not isinstance(imap, dict):
        return
    if slot == "imap.password":
        imap.pop("password", None)
        return
    prefix = "imap.accounts."
    suffix = ".password"
    if not (slot.startswith(prefix) and slot.endswith(suffix)):
        return
    middle = slot[len(prefix) : -len(suffix)]
    try:
        index = int(middle)
    except ValueError:
        return
    accounts = imap.get("accounts")
    if (
        isinstance(accounts, list)
        and 0 <= index < len(accounts)
        and isinstance(accounts[index], dict)
    ):
        accounts[index].pop("password", None)


def _passwords_by_username(slots: list[tuple[str, str, str]]) -> dict[str, set[str]]:
    grouped: dict[str, set[str]] = {}
    for username, password, _slot in slots:
        if not username:
            continue
        grouped.setdefault(username, set()).add(password)
    return grouped


def migrate_plaintext_password(
    config_file: Path, keychain: KeychainSecretProvider | None = None
) -> bool:
    """Move plaintext IMAP passwords out of config.json into the macOS Keychain.

    Reads the legacy top-level ``PASSWORD``, nested ``imap.password``, and
    each ``imap.accounts[].password``. The Keychain account is the username
    that later lookup will use (legacy ``USERNAME`` winning over
    ``imap.username``, matching settings). A password with no username is
    left in place rather than filed under an empty account.

    Only rewrites config.json after the Keychain write has succeeded, and
    preserves the rest of the file's key order. Returns True if a migration
    was performed. If the Keychain write succeeds but rewriting config.json
    then fails, the secret is left safely in the Keychain, a warning
    explains the mixed state, and this returns False rather than raising -
    this runs unconditionally before every command, so an uncaught exception
    here would otherwise break the whole tool.

    For the same reason it asks only when there is a terminal to ask in
    (audit RC23): from a pipe, a scheduled job, or a closed stdin, ``input()``
    raised ``EOFError`` and no command could start. It warns, says the move
    will be offered from a terminal, and leaves config.json as it was.
    """
    path = Path(config_file)
    if not path.is_file():
        return False

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    if not isinstance(data, dict):
        return False

    slots = _plaintext_slots(data)
    if not slots:
        return False

    grouped = _passwords_by_username(slots)
    conflicts = {
        username for username, passwords in grouped.items() if len(passwords) > 1
    }
    unnamed = [slot for username, _password, slot in slots if not username]
    migratable = [
        (username, password, slot)
        for username, password, slot in slots
        if username and username not in conflicts
    ]

    print(
        f"\nWARNING: '{path}' stores your IMAP password in plaintext.\n"
        "It is strongly recommended to move it into the macOS Keychain instead."
    )
    if unnamed:
        print(
            "A password is stored with no account name (no USERNAME / "
            "imap.username). It will be left in place rather than filed "
            "in the Keychain under an empty account."
        )
    if conflicts:
        named = ", ".join(repr(name) for name in sorted(conflicts))
        print(
            f"Two different passwords are stored for {named}; those copies "
            "will be left in place rather than guessing which one to keep."
        )
    if not migratable:
        return False

    if not _stdin_is_a_terminal():
        print(_NO_TERMINAL)
        return False

    names = ", ".join(
        repr(name) for name in sorted({username for username, _pw, _slot in migratable})
    )
    try:
        accepted = _prompt_yes_no(
            f"Move the password for {names} into the Keychain and remove it from {path.name}?",
            default=True,
        )
    except EOFError:
        print(f"\n{_NO_TERMINAL}")  # the question left the cursor mid-line
        return False
    if not accepted:
        return False

    keychain = keychain or KeychainSecretProvider()
    if not keychain.is_available():
        print(
            "Keychain is not available on this system; leaving config.json unchanged."
        )
        return False

    moved: list[str] = []
    seen_users: set[str] = set()
    for username, password, slot in migratable:
        if username in seen_users:
            _clear_slot(data, slot)
            continue
        if not keychain.set(SERVICE_NAME, username, password):
            print(
                f"Failed to write to Keychain for '{username}'; leaving that copy in config.json."
            )
            continue
        seen_users.add(username)
        moved.append(username)
        _clear_slot(data, slot)

    if not moved:
        return False

    try:
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    except OSError as e:
        # The Keychain write above already succeeded, so the password itself is
        # safe - only the plaintext copy in config.json failed to be cleared.
        # This runs unconditionally before every command, so a bare exception
        # here would make the whole tool unusable until the file is writable
        # again; report the mixed state precisely and let the caller carry on.
        named = ", ".join(repr(name) for name in moved)
        print(
            f"\nWARNING: password for {named} was saved to the Keychain, but "
            f"{path} could not be updated to remove the plaintext copy: {e}\n"
            f"Both copies are now active - the Keychain one will be used going "
            f"forward. Remove the leftover password from {path.name} by hand "
            f"once it is writable again."
        )
        return False

    named = ", ".join(repr(name) for name in moved)
    print(
        f"Password moved to Keychain (service='{SERVICE_NAME}', account={named}). "
        f"{path.name} updated."
    )
    return True
