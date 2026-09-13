"""HTTP for the provider layer: the hop must match the gate's verdict.

``is_loopback_host`` answers whether a *name* is loopback. urllib's default
opener can still send that request through ``HTTP_PROXY`` or follow a 302
off the machine, so a host the factory allowed is not a hop the factory
allowed. This opener ignores env proxies and refuses a redirect whose
target is not loopback and not the same host the request already named.
"""

from __future__ import annotations

import ipaddress
import urllib.error
import urllib.request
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
    # urlparse itself raises on a malformed bracketed host ("http://[::1"), and
    # that ValueError used to escape as a raw urllib traceback from inside the
    # privacy gate - the one place whose whole job is to answer a yes/no
    # question and explain itself when the answer is no. Unparseable is not
    # loopback, which keeps the gate failing closed.
    try:
        hostname = (urlparse(candidate).hostname or host).lower()
        if hostname == "localhost":
            return True
        return ipaddress.ip_address(hostname).is_loopback
    except ValueError:
        return False


def _hostname(url: str) -> str:
    candidate = url if "//" in url else f"//{url}"
    try:
        return (urlparse(candidate).hostname or "").lower()
    except ValueError:
        return ""


def redirect_is_allowed(origin: str, target: str) -> bool:
    """True when following *target* cannot send the body to a new machine.

    Loopback to loopback is the same machine even when the literal changes
    (``localhost`` → ``127.0.0.1``). A remote host, used only when the
    operator opted into ``allow_remote_providers``, may redirect to itself.
    Anything else is a hop the gate did not name.
    """
    if is_loopback_host(target):
        return True
    origin_host = _hostname(origin)
    target_host = _hostname(target)
    return bool(origin_host and target_host and origin_host == target_host)


class _SameHostOrLoopbackRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Follow a 30x only when the target is still this machine, or the same host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not redirect_is_allowed(req.full_url, newurl):
            raise urllib.error.HTTPError(
                newurl,
                code,
                f"refusing redirect off this machine to {newurl}",
                headers,
                fp,
            )
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _opener() -> urllib.request.OpenerDirector:
    # Passing ProxyHandler({}) *replaces* the default env-proxy handler.
    # An empty map has no http_open, so the instance is not kept on the
    # opener; the effect is "no proxy handler at all", which is the only
    # setting that keeps a loopback POST from being forwarded with its
    # body intact.
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        _SameHostOrLoopbackRedirectHandler(),
    )


_OPENER = _opener()


def urlopen(request, timeout=None):
    """Open *request* without env proxies and without an off-machine redirect."""
    return _OPENER.open(request, timeout=timeout)
