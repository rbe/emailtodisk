"""The certificate of ``corpus serve``, which speaks HTTPS only (ADR-0020).

serve has no plain HTTP mode. It reads ``cert.pem`` and ``key.pem`` from one
folder. When both files are missing, or the certificate has expired, serve
writes a new self-signed pair with ``openssl``: an EC P-256 key, valid for
825 days, for ``127.0.0.1``, ``::1``, and ``localhost``. When only one of the
two files exists, serve does not start, because a new pair would replace a
file that the owner may have put there.
"""

from __future__ import annotations

import os
from pathlib import Path
import shutil
import ssl
import subprocess

TLS_DIR_VARIABLE = "CORPUS_SERVE_TLS_DIR"
CERT_FILE = "cert.pem"
KEY_FILE = "key.pem"
VALID_DAYS = 825
#: How long serve waits for ``openssl``, which answers in well under a second.
OPENSSL_SECONDS = 30
SUBJECT_ALT_NAMES = "subjectAltName=IP:127.0.0.1,IP:::1,DNS:localhost"


class CertificateNotReady(RuntimeError):
    """Raised instead of starting serve without a usable certificate."""


def default_tls_dir() -> Path:
    """``CORPUS_SERVE_TLS_DIR``, else ``tls`` in the state folder of emailtodisk."""
    explicit = os.environ.get(TLS_DIR_VARIABLE, "").strip()
    if explicit:
        return Path(explicit)
    state = os.environ.get("XDG_STATE_HOME", "").strip()
    base = Path(state) if state else Path.home() / ".local" / "state"
    return base / "emailtodisk" / "tls"


def certificate_files(folder: Path) -> tuple[Path, Path]:
    """The certificate and the key in ``folder``; a new pair when none is usable."""
    cert, key = folder / CERT_FILE, folder / KEY_FILE
    if cert.exists() != key.exists():
        raise CertificateNotReady(
            f"Only one of {cert} and {key} exists. Put the missing file there, "
            "or remove both and serve writes a new self-signed pair."
        )
    if not cert.exists() or certificate_expired(cert):
        write_self_signed(cert, key)
    return cert, key


def certificate_expired(cert: Path) -> bool:
    """True when ``openssl`` says that ``cert`` is past its end date.

    Without ``openssl`` serve cannot check the date, so it uses the file;
    a TLS client then refuses an expired certificate itself.
    """
    openssl = shutil.which("openssl")
    if openssl is None:
        return False
    completed = _run_openssl(
        [openssl, "x509", "-checkend", "0", "-noout", "-in", str(cert)]
    )
    return completed.returncode != 0


def _run_openssl(argv: list[str]) -> "subprocess.CompletedProcess[str]":
    """Run ``openssl`` with a time limit. No answer is never read as an answer."""
    try:
        return subprocess.run(
            argv,
            capture_output=True,
            text=True,
            check=False,
            # The key is never readable by another user, also while openssl writes it.
            umask=0o077,
            timeout=OPENSSL_SECONDS,
        )
    except subprocess.TimeoutExpired:
        raise CertificateNotReady(
            f"openssl did not finish within {OPENSSL_SECONDS} seconds. "
            "Start serve again."
        ) from None


def write_self_signed(cert: Path, key: Path) -> None:
    """Write a self-signed pair; the key is readable by the owner only.

    ``openssl`` writes both files under other names first. So a run that fails
    leaves the folder as it was, and not one file of two.
    """
    openssl = shutil.which("openssl")
    if openssl is None:
        raise CertificateNotReady(
            f"serve needs {cert} and {key}, and openssl to write them is not "
            "installed. Install openssl, or put both files there."
        )
    cert.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    new_cert, new_key = (p.with_name(f".new-{p.name}") for p in (cert, key))
    try:
        for left_over in (new_cert, new_key):
            left_over.unlink(missing_ok=True)
        _write_pair(openssl, new_cert, new_key)
        new_key.chmod(0o600)
        new_key.replace(key)
        new_cert.replace(cert)
    finally:
        new_cert.unlink(missing_ok=True)
        new_key.unlink(missing_ok=True)


def _write_pair(openssl: str, cert: Path, key: Path) -> None:
    completed = _run_openssl(
        [
            openssl,
            "req",
            "-x509",
            "-newkey",
            "ec",
            "-pkeyopt",
            "ec_paramgen_curve:prime256v1",
            "-nodes",
            "-days",
            str(VALID_DAYS),
            "-subj",
            "/CN=localhost",
            "-addext",
            SUBJECT_ALT_NAMES,
            "-keyout",
            str(key),
            "-out",
            str(cert),
        ]
    )
    if completed.returncode != 0 or not cert.exists() or not key.exists():
        raise CertificateNotReady(
            f"openssl could not write the certificate in {cert.parent}: "
            f"{completed.stderr.strip()}"
        )


def server_context(cert: Path, key: Path) -> ssl.SSLContext:
    """The TLS context of the listening socket, TLS 1.2 or newer."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    try:
        context.load_cert_chain(certfile=str(cert), keyfile=str(key))
    except (ssl.SSLError, OSError) as exc:
        raise CertificateNotReady(f"serve cannot use {cert} and {key}: {exc}") from exc
    return context
