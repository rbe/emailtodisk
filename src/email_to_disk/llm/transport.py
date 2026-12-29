"""Which address is this machine.

The page server binds only such an address, and the AI service is asked only at
one: the service sits beside ``corpus`` in one pod (ADR-0001).
"""

from __future__ import annotations

import ipaddress
from urllib.parse import urlparse


def is_loopback_host(host: str) -> bool:
    """True only for literal loopback references (``localhost``, 127.0.0.1, ::1).

    Deliberately does NOT perform DNS resolution: a hostname that merely
    happens to resolve to a loopback address (e.g. via /etc/hosts or a VPN
    split-DNS trick) is conservatively treated as remote. This keeps the
    check fast, network-free, and hard to fool - matching the project's
    "no content leaves this machine" requirement.
    """
    if not host:
        return False
    candidate = host if "//" in host else f"//{host}"
    # urlparse itself raises on a malformed bracketed host ("http://[::1").
    # Unparseable is not loopback, which keeps the callers failing closed.
    try:
        hostname = (urlparse(candidate).hostname or host).lower()
        if hostname == "localhost":
            return True
        return ipaddress.ip_address(hostname).is_loopback
    except ValueError:
        return False
