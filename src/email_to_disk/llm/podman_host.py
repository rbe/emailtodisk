"""The machine that runs this container, as the privacy gate sees it.

In a Podman container ``localhost`` is the container and not the machine, so
the model server of the machine has another name there. ADR-0001 calls that
server local.

The proof that the name is this machine is its entry in ``/etc/hosts``, which
Podman writes when it starts the container. DNS is no proof: any DNS server of
the network could answer the name.

Podman before 5.6 writes no entry on a Mac. There the Make targets and the
launcher set ``CORPUS_PODMAN_MACHINE=1``, and the container uses the fixed
address that the Podman machine forwards to 127.0.0.1 of the Mac. An option of
Podman cannot add the entry, because ``make run`` starts a pod, and Podman
refuses ``--add-host`` for a container in a pod.
"""

from __future__ import annotations

import os
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from .transport import is_loopback_host

PODMAN_HOST = "host.containers.internal"
#: Podman creates this file in each container, and no other program does.
CONTAINER_MARKER = Path("/run/.containerenv")
HOSTS_FILE = Path("/etc/hosts")
MACHINE_VARIABLE = "CORPUS_PODMAN_MACHINE"
#: The Mac in the network of its Podman machine (gvproxy).
MACHINE_ADDRESS = "192.168.127.254"


def is_this_machine(url: str) -> bool:
    """True for a loopback host, and in Podman for the machine that runs the container."""
    if is_loopback_host(url):
        return True
    return _hostname(url) == PODMAN_HOST and _this_machine() is not None


def url_from_here(url: str) -> str:
    """The URL of a server of this machine as a Podman container reaches it.

    config.json names the model server as the machine sees it. The same file
    then works in the container, where no model server listens on loopback.
    """
    machine = _this_machine()
    if machine is None or not is_this_machine(url):
        return url
    try:
        parts = urlsplit(url)
        port = f":{parts.port}" if parts.port else ""
    except ValueError:
        # The request itself reports a port that is no number.
        return url
    return urlunsplit(parts._replace(netloc=f"{machine}{port}"))


def _hostname(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def _this_machine() -> str | None:
    """The name or address of the machine in this container, or None outside Podman."""
    if not CONTAINER_MARKER.exists():
        return None
    if _is_in_hosts_file():
        return PODMAN_HOST
    return MACHINE_ADDRESS if os.environ.get(MACHINE_VARIABLE) == "1" else None


def _is_in_hosts_file() -> bool:
    try:
        lines = HOSTS_FILE.read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    return any(PODMAN_HOST in line.split("#")[0].split()[1:] for line in lines)
