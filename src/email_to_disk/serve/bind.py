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
import re

from email_to_disk.llm.transport import is_loopback_host


DEFAULT_HOST = "127.0.0.1"
# The port of emailtodisk on the host (ADR-0019): serve on the host listens on
# it, and the launcher and make run publish it.
DEFAULT_PORT = 8447
# The port inside the container image (ADR-0019). PORT, which the Make targets
# and the launcher pass to the image, replaces it.
IMAGE_PORT = 8443
IMAGE_PORT_VARIABLE = "PORT"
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


def default_bind_port() -> int | str:
    """The port without ``--port``; in the image ``PORT``, which may be no number."""
    if not container_bind_is_open():
        return DEFAULT_PORT
    return os.environ.get(IMAGE_PORT_VARIABLE, "").strip() or IMAGE_PORT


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


# serve speaks HTTPS only (ADR-0020), so this is the port that a URL leaves out.
_HTTPS_PORT = 443
# A host name, an IPv4 address or a bracketed IPv6 address, and an optional
# port. No user info, path, space or list.
_AUTHORITY = re.compile(
    r"(?P<name>\[[0-9A-Fa-f:.]+\]|[0-9A-Za-z.-]+)(?::(?P<port>[0-9]{1,5}))?"
)


def _authority(value: str) -> tuple[str, int] | None:
    """``(name, port)`` of a ``Host`` value or an origin authority; None when malformed."""
    match = _AUTHORITY.fullmatch(value)
    if match is None:
        return None
    port = int(match["port"] or _HTTPS_PORT)
    if port > 65535:
        return None
    return match["name"].lower(), port


def host_header_is_loopback(value: str) -> bool:
    """True when the Host header is well formed and names this machine, with no DNS."""
    host = (value or "").strip()
    return _authority(host) is not None and is_loopback_host(host)


def referer_origin(referer: str) -> str:
    """The scheme and authority of a ``Referer`` URL, without path, query and fragment."""
    scheme, separator, rest = referer.strip().partition("://")
    return f"{scheme}{separator}{re.split('[/?#]', rest, maxsplit=1)[0]}"


def origin_is_this_server(origin: str, *, host: str) -> bool:
    """True when ``origin`` is https and names the host and port of ``host``.

    ``host`` is the ``Host`` header of the same request, which the gate has
    already found to name loopback. The listen port plays no part, so a port
    mapped from the host to a container works (ADR-0019).
    """
    scheme, separator, rest = origin.strip().partition("://")
    if scheme != "https" or not separator:
        return False
    named = _authority(rest.removesuffix("/"))
    return named is not None and named == _authority(host.strip())
