"""The bind gate for ``corpus serve``.

A UI is the project's first socket. Every other command opens nothing. The
corpus never leaves the machine, so the listen address is the same class of
gate as the LLM provider check: loopback, or a refusal that names what was
asked and why, never a warning above a server that started anyway.

Feature 17.
"""

from __future__ import annotations

import errno
import os

from email_to_disk.llm.transport import is_loopback_host


DEFAULT_HOST = "127.0.0.1"
# The port of emailtodisk on the host and in the image (ADR-0019), so serve
# listens on the same port with or without --port.
DEFAULT_PORT = 8447
# The container image sets this to "1" (ADR-0019). It opens only the wildcard
# address of the container's own network namespace, no other address.
CONTAINER_BIND_VARIABLE = "CORPUS_SERVE_CONTAINER"
CONTAINER_WILDCARD_HOST = "0.0.0.0"


def container_bind_is_open() -> bool:
    """True only when the container variable is exactly ``1``."""
    return os.environ.get(CONTAINER_BIND_VARIABLE) == "1"


def default_bind_host() -> str:
    """The address serve binds without ``--bind``: the wildcard in the image only."""
    return CONTAINER_WILDCARD_HOST if container_bind_is_open() else DEFAULT_HOST


class BindNotAllowed(ValueError):
    """Raised instead of listening on a non-loopback address."""


def listen_address(host: str, port: int) -> tuple[str, int]:
    """``(host, port)`` to bind, or ``BindNotAllowed``.

    ``host`` is checked as a name, with no DNS. A hostname that merely
    resolves to loopback is still refused — the same rule as the provider gate.
    """
    name = (host or "").strip()
    if not name:
        raise BindNotAllowed(
            "serve needs a bind address. Pass --bind 127.0.0.1; localhost "
            "is not a convenience default, it is a requirement."
        )
    wildcard_for_container = (
        name == CONTAINER_WILDCARD_HOST and container_bind_is_open()
    )
    if not is_loopback_host(name) and not wildcard_for_container:
        raise BindNotAllowed(
            f"Refusing to bind {name!r}. corpus serve listens on loopback "
            "only (127.0.0.1, ::1, localhost), so the archive is not reachable "
            "from the network. The only exception is the container image, which "
            f"sets {CONTAINER_BIND_VARIABLE}=1 to bind {CONTAINER_WILDCARD_HOST}."
        )
    try:
        parsed = int(port)
    except (TypeError, ValueError) as exc:
        raise BindNotAllowed(f"Refusing port {port!r}: not an integer.") from exc
    if parsed < 1 or parsed > 65535:
        raise BindNotAllowed(f"Refusing port {parsed}: not in 1–65535.")
    return name, parsed


def bind_failure(host: str, port: int, exc: OSError) -> str:
    """What to tell the operator when the socket refused ``(host, port)``."""
    shown = f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
    if exc.errno == errno.EADDRINUSE:
        return (
            f"Cannot listen on {shown}: port {port} is already in use, perhaps by "
            "another corpus serve. Stop it, or pass --port N."
        )
    if exc.errno in (errno.EACCES, errno.EPERM):
        return (
            f"Cannot listen on {shown}: not permitted. Ports below 1024 need "
            "privileges; pass --port N with a higher number."
        )
    if exc.errno == errno.EADDRNOTAVAIL:
        return f"Cannot listen on {shown}: this machine has no such address. Try --bind 127.0.0.1."
    return f"Cannot listen on {shown}: {exc.strerror or exc}. Pass --port N to try another port."


def host_header_is_loopback(value: str) -> bool:
    """True when the Host header names this machine, with no DNS."""
    return is_loopback_host((value or "").strip())


def origin_is_this_server(origin: str, *, bind_host: str, bind_port: int) -> bool:
    """True when Origin is this listen address (browser same-origin).

    serve speaks HTTPS only (ADR-0020), so an ``http://`` origin is foreign.
    """
    raw = (origin or "").strip()
    if not raw or raw == "null":
        return False
    expected = {
        f"https://{bind_host}:{bind_port}",
        f"https://127.0.0.1:{bind_port}",
        f"https://localhost:{bind_port}",
        f"https://[::1]:{bind_port}",
    }
    return raw.rstrip("/") in expected
