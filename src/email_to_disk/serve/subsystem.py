"""``corpus serve`` as the OrgMe subsystem ``emailtodisk`` (ADR-2026-12-13-r22).

Contract version 4 of rbe/orgme-contract: the body of ``GET /health``, the
token file of ``ORGME_TOKEN_FILE``, and the archive folder of
``ORGME_SUBSYSTEM_DIR``. ``serve/tls.py`` writes the certificate in ``tls/``
of that folder (ADR-0020). The token is never printed and never answered.
"""

from __future__ import annotations

import hmac
import os
import secrets
import stat
from dataclasses import dataclass
from functools import cache
from importlib.metadata import version as package_version
from pathlib import Path

SUBSYSTEM_NAME = "emailtodisk"
CONTRACT_VERSION = 4
#: The port of contract rule 8 and of the RalfSkills port table (owner, 13 December 2026).
SUBSYSTEM_PORT = 8447
SUBSYSTEM_HOST = "127.0.0.1"
TOKEN_FILE_ENV = "ORGME_TOKEN_FILE"
SUBSYSTEM_DIR_ENV = "ORGME_SUBSYSTEM_DIR"
#: Contract rule 12: the folder of the certificate and its key, in the archive folder.
SUBSYSTEM_TLS_DIR = "tls"
_TOKEN_BYTES = 32
_PACKAGE = "email-to-disk"


class TokenFileRefused(ValueError):
    """Raised when the token file can be read or written by another user."""


@dataclass(frozen=True)
class SubsystemSettings:
    """What the environment sets for ``corpus serve`` under OrgMe."""

    token: str
    archive_dir: Path | None

    @property
    def listen_address(self) -> tuple[str, int] | None:
        """The fixed address of contract rule 12, or None to keep the flags."""
        if self.archive_dir is None:
            return None
        return SUBSYSTEM_HOST, SUBSYSTEM_PORT


def health_body() -> dict:
    """The body of ``GET /health`` (contract rule 2). Reads no archive file."""
    return {
        "name": SUBSYSTEM_NAME,
        "version": program_version(),
        "contract": CONTRACT_VERSION,
        # Rule 16: other subsystems may hand records over (ADR-2026-12-18-65v).
        "import": True,
        # Rule 17: tools for the OrgMe assistant and /mcp (ADR-2026-12-22-z3g).
        "tools": True,
        # Rule 19: persons linked to a person of OrgMe (ADR-2027-01-01-uph).
        "persons": True,
    }


@cache
def program_version() -> str:
    """The version of the installed package, read once."""
    return package_version(_PACKAGE)


def subsystem_settings(env: dict[str, str]) -> SubsystemSettings:
    """The token and the archive folder that ``env`` names."""
    token_file = (env.get(TOKEN_FILE_ENV) or "").strip()
    folder = (env.get(SUBSYSTEM_DIR_ENV) or "").strip()
    return SubsystemSettings(
        token=read_or_create_token(Path(token_file)) if token_file else "",
        archive_dir=Path(folder) if folder else None,
    )


def read_or_create_token(path: Path) -> str:
    """The token in ``path``; a new one when the file does not exist (rule 5)."""
    if not path.exists():
        return _create_token(path)
    mode = stat.S_IMODE(path.stat().st_mode)
    if mode & (stat.S_IRWXG | stat.S_IRWXO):
        raise TokenFileRefused(
            f"Refusing to start: the token file {path} has mode {mode:04o}. "
            "Other users can read or write it. Set its mode to 0600."
        )
    token = path.read_text(encoding="utf-8").removesuffix("\n")
    if not token:
        raise TokenFileRefused(
            f"Refusing to start: the token file {path} is empty. "
            "Delete it, and corpus serve writes a new token."
        )
    return token


def _create_token(path: Path) -> str:
    token = secrets.token_hex(_TOKEN_BYTES)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(f"{token}\n")
    return token


def bearer_accepted(authorization: str, token: str) -> bool:
    """True when ``authorization`` is ``Bearer <token>``, compared in constant time."""
    scheme, _, given = (authorization or "").strip().partition(" ")
    if scheme.lower() != "bearer":
        return False
    return hmac.compare_digest(given.strip().encode("utf-8"), token.encode("utf-8"))
