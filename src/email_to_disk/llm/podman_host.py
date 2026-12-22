"""The machine that runs this container, as the privacy gate sees it.

In a Podman container ``localhost`` is the container and not the machine, so
the model server of the machine has another name there. ADR-0001 calls that
server local.

The proof that the name is this machine is its entry in ``/etc/hosts``, which
Podman writes when it starts the container. Some versions of Podman write none
on a Mac, so the Make targets and the launcher pass the entry there. DNS is no
proof: any DNS server of the network could answer the name.
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from .transport import is_loopback_host

PODMAN_HOST = "host.containers.internal"
#: Podman creates this file in each container, and no other program does.
CONTAINER_MARKER = Path("/run/.containerenv")
HOSTS_FILE = Path("/etc/hosts")


def is_this_machine(url: str) -> bool:
    """True for a loopback host, and in Podman for the machine that runs the container."""
    if is_loopback_host(url):
        return True
    return _hostname(url) == PODMAN_HOST and _podman_names_this_machine()


def url_from_here(url: str) -> str:
    """``url`` with a loopback host replaced by the machine, when this is a Podman container.

    config.json names the model server as the machine sees it. The same file
    then works in the container, where no model server listens on loopback.
    """
    if not is_loopback_host(url) or not _podman_names_this_machine():
        return url
    try:
        parts = urlsplit(url)
        port = f":{parts.port}" if parts.port else ""
    except ValueError:
        # The request itself reports a port that is no number.
        return url
    return urlunsplit(parts._replace(netloc=f"{PODMAN_HOST}{port}"))


def _hostname(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def _podman_names_this_machine() -> bool:
    return CONTAINER_MARKER.exists() and _is_in_hosts_file()


def _is_in_hosts_file() -> bool:
    try:
        lines = HOSTS_FILE.read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    return any(PODMAN_HOST in line.split("#")[0].split()[1:] for line in lines)
