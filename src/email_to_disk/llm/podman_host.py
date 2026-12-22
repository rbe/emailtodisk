"""The machine that runs this container, as the privacy gate sees it.

In a Podman container ``localhost`` is the container and not the machine, so
the model server of the machine has another name there. ADR-0001 calls that
server local. Podman gives the name in one of two ways, and nothing else is
taken as a proof that the name is this machine:

- an entry of ``/etc/hosts``, which Podman writes when it starts the container;
- on a Mac, the DNS server of the Podman machine. It answers with one fixed
  address, which the machine forwards to 127.0.0.1 of the Mac. Some versions
  of Podman write no entry there.

A name that any other DNS server answers may be any machine, and is refused.
"""

from __future__ import annotations

from pathlib import Path
import socket
from urllib.parse import urlsplit, urlunsplit

from .transport import is_loopback_host

PODMAN_HOST = "host.containers.internal"
#: Podman creates this file in each container, and no other program does.
CONTAINER_MARKER = Path("/run/.containerenv")
HOSTS_FILE = Path("/etc/hosts")
#: The host in the network of the Podman machine (gvproxy, 192.168.127.0/24).
MACHINE_HOST_ADDRESS = "192.168.127.254"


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
    parts = urlsplit(url)
    if not parts.hostname:
        return url
    port = f":{parts.port}" if parts.port else ""
    return urlunsplit(parts._replace(netloc=f"{PODMAN_HOST}{port}"))


def _hostname(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def _podman_names_this_machine() -> bool:
    if not CONTAINER_MARKER.exists():
        return False
    return _is_in_hosts_file() or _addresses() == {MACHINE_HOST_ADDRESS}


def _is_in_hosts_file() -> bool:
    try:
        lines = HOSTS_FILE.read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    return any(PODMAN_HOST in line.split("#")[0].split()[1:] for line in lines)


def _addresses() -> set[str]:
    try:
        found = socket.getaddrinfo(PODMAN_HOST, None, type=socket.SOCK_STREAM)
    except OSError:
        return set()
    return {str(address[0]) for *_, address in found}
