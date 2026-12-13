"""``corpus serve`` as the OrgMe subsystem ``emailtodisk`` (ADR-0020).

Contract version 4 of rbe/orgme-contract: the body of ``GET /health``, the
token file of ``ORGME_TOKEN_FILE``, the archive folder of
``ORGME_SUBSYSTEM_DIR``, and the certificate in ``tls/`` of that folder. The
token and the private key are never printed and never answered.
"""

from __future__ import annotations

import hmac
import ipaddress
import os
import secrets
import ssl
import stat
from dataclasses import dataclass
from datetime import datetime, timedelta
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
#: Contract rule 12: the certificate and its key, relative to the archive folder.
TLS_CERT_FILE = Path("tls/cert.pem")
TLS_KEY_FILE = Path("tls/key.pem")
_CERTIFICATE_DAYS = 365
_TOKEN_BYTES = 32
_PACKAGE = "email-to-disk"


class TokenFileRefused(ValueError):
    """Raised when the token file can be read or written by another user."""


class CertificateRefused(ValueError):
    """Raised when the certificate files of contract rule 12 cannot be used."""


@dataclass(frozen=True)
class TlsFiles:
    """The certificate and the private key that ``corpus serve`` serves HTTPS with."""

    cert: Path
    key: Path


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


def tls_files(folder: Path, now: datetime) -> TlsFiles:
    """The certificate pair in ``folder``; a new self-signed pair when none is usable.

    Contract rule 12: both files missing, or an expired certificate, gives a
    new pair. Only one of the two files is refused, and both are named.
    """
    files = TlsFiles(cert=folder / TLS_CERT_FILE, key=folder / TLS_KEY_FILE)
    has_cert, has_key = files.cert.exists(), files.key.exists()
    if has_cert != has_key:
        raise CertificateRefused(
            f"Refusing to start: only one of {files.cert} and {files.key} exists. "
            "Delete it, and corpus serve writes a new pair."
        )
    if not has_cert or _certificate_expired(files.cert, now):
        write_self_signed_pair(files, now)
    return files


def _certificate_expired(cert: Path, now: datetime) -> bool:
    from cryptography import x509

    try:
        certificate = x509.load_pem_x509_certificate(cert.read_bytes())
    except ValueError:
        raise CertificateRefused(
            f"Refusing to start: {cert} is not a PEM certificate. "
            f"Delete it and {cert.with_name(TLS_KEY_FILE.name)}, and corpus serve writes a new pair."
        ) from None
    return certificate.not_valid_after_utc <= now


def write_self_signed_pair(files: TlsFiles, now: datetime) -> None:
    """Writes a new key (mode 0600) and a certificate for 127.0.0.1 and localhost."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, SUBSYSTEM_NAME)])
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(days=_CERTIFICATE_DAYS))
        .add_extension(
            x509.SubjectAlternativeName(
                [
                    x509.IPAddress(ipaddress.ip_address(SUBSYSTEM_HOST)),
                    x509.DNSName("localhost"),
                ]
            ),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    files.key.parent.mkdir(parents=True, exist_ok=True)
    _replace_file(
        files.key,
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ),
    )
    _replace_file(files.cert, certificate.public_bytes(serialization.Encoding.PEM))


def _replace_file(path: Path, content: bytes) -> None:
    """Writes ``content`` to a new file with mode 0600, then moves it over ``path``."""
    temporary = path.with_name(f".{path.name}.new")
    temporary.unlink(missing_ok=True)
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(content)
    os.replace(temporary, path)


def server_tls_context(files: TlsFiles) -> ssl.SSLContext:
    """The TLS context of the server, TLS 1.2 or later."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(certfile=files.cert, keyfile=files.key)
    return context
