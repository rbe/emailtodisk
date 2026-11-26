"""``IMAP_PASS`` with several accounts configured (audit C10, bug 111).

Bug 66 pinned ``IMAP_PASS`` to the account ``IMAP_USER`` names. Without
``IMAP_USER`` the variable still answered for every account, so with two
accounts configured account A's password was offered to account B. Decided on
9 November: with more than one account configured, an ``IMAP_PASS`` that
``IMAP_USER`` does not pin is ignored, and the run says so without printing it.
A single-account setup keeps working with ``IMAP_PASS`` alone.
"""

from __future__ import annotations

import imaplib

import pytest

from email_to_disk import secrets
from email_to_disk.acquire import imap as imap_module
from email_to_disk.secrets import (
    SERVICE_NAME,
    ChainedSecretProvider,
    EnvSecretProvider,
    get_imap_password,
)
from email_to_disk.settings import ImapSettings, PipelineSettings

ALICE = "alice@example.invalid"
BOB = "bob@example.invalid"
SECRET = "do-not-print-me"


@pytest.fixture(autouse=True)
def _fresh_notice(monkeypatch):
    monkeypatch.setattr(secrets, "_IGNORED_ENV_SAID", False, raising=False)


def test_one_account_still_takes_an_unpinned_imap_pass(capsys):
    """id: ADR-0010"""
    provider = EnvSecretProvider(env={"IMAP_PASS": SECRET}, account_count=1)
    assert provider.get(SERVICE_NAME, ALICE) == SECRET
    assert capsys.readouterr().out == ""


def test_two_accounts_ignore_an_unpinned_imap_pass_and_say_so(capsys):
    """id: ADR-0010"""
    provider = EnvSecretProvider(env={"IMAP_PASS": SECRET}, account_count=2)

    assert provider.get(SERVICE_NAME, ALICE) is None
    assert provider.get(SERVICE_NAME, BOB) is None

    out = capsys.readouterr().out
    assert "IMAP_PASS" in out and "IMAP_USER" in out and "ignored" in out
    assert SECRET not in out
    assert out.count("IMAP_PASS is ignored") == 1, "said once, not once per lookup"


def test_two_accounts_still_take_a_pinned_imap_pass_for_its_own_account(capsys):
    """id: ADR-0010"""
    provider = EnvSecretProvider(
        env={"IMAP_PASS": SECRET, "IMAP_USER": ALICE}, account_count=2
    )

    assert provider.get(SERVICE_NAME, ALICE) == SECRET
    assert provider.get(SERVICE_NAME, BOB) is None
    assert capsys.readouterr().out == ""


def test_no_imap_pass_says_nothing(capsys):
    """id: ADR-0010"""
    provider = EnvSecretProvider(env={}, account_count=3)
    assert provider.get(SERVICE_NAME, ALICE) is None
    assert capsys.readouterr().out == ""


def test_get_imap_password_passes_the_account_count_to_the_default_chain(
    monkeypatch, capsys
):
    """id: ADR-0010"""
    monkeypatch.setenv("IMAP_PASS", SECRET)
    monkeypatch.delenv("IMAP_USER", raising=False)

    class NoKeychain(secrets.KeychainSecretProvider):
        def get(self, service, account):
            return None

        def is_available(self):
            return False

    class Prompt(secrets.PromptSecretProvider):
        def get(self, service, account):
            return "typed"

    monkeypatch.setattr(secrets, "PromptSecretProvider", Prompt)

    assert get_imap_password(ALICE, keychain=NoKeychain(), account_count=2) == "typed"
    assert "IMAP_PASS is ignored" in capsys.readouterr().out
    assert get_imap_password(ALICE, keychain=NoKeychain(), account_count=1) == SECRET


def test_connect_tells_the_password_lookup_how_many_accounts_there_are(
    monkeypatch, tmp_path
):
    """The export is what knows the configuration; the lookup has to be told.

    id: ADR-0010
    """
    asked: list[tuple[str, int]] = []

    def recording(username, *, account_count=1, **_):
        asked.append((username, account_count))
        raise RuntimeError("stop before connecting")

    monkeypatch.setattr(imap_module, "get_imap_password", recording)
    monkeypatch.setattr(imaplib, "IMAP4_SSL", None)  # never reached
    settings = PipelineSettings(
        output_dir=tmp_path / "archive",
        imap=ImapSettings(
            server="imap.example.invalid", username=ALICE, folders=("INBOX",)
        ),
        accounts=(
            ImapSettings(
                server="imap.example.invalid",
                username=BOB,
                folders=("INBOX",),
                label="second",
            ),
        ),
    )

    with pytest.raises(RuntimeError, match="stop before connecting"):
        imap_module.connect_and_select_folder(settings, settings.accounts[0], "INBOX")

    assert asked == [(BOB, 2)]


def test_chain_order_is_unchanged_keychain_first():
    """A Keychain hit for the account still wins before the variable is consulted.

    id: ADR-0010
    """

    class Keychain:
        def get(self, service, account):
            return "from-keychain"

    chain = ChainedSecretProvider(
        [Keychain(), EnvSecretProvider(env={"IMAP_PASS": SECRET}, account_count=2)]
    )
    assert chain.get(SERVICE_NAME, BOB) == "from-keychain"
