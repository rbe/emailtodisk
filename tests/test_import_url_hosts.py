"""``import-url`` fetches the host the operator typed, and nothing a page steers it to.

A link on the page, and every redirect hop, is fetched only on the typed
origin (scheme, host and port) or on a public address. ``user:password@`` in
the typed URL authenticates there, goes nowhere else, and is never written or
printed. RC20 of the old review of 28 September 2026.

Hermetic: the resolver is a table (``NAMES``); every outbound connection goes
through a guard that lets only 127.0.0.1 through, routes the one "public"
test host to loopback, and refuses and records the rest; the HTTPS servers
listen on 127.0.0.1 with a certificate made for this module. Nothing here can
reach a network.
"""

from __future__ import annotations

import base64
import ipaddress
import json
import socket
import socketserver
import ssl
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import urllib.request

import pytest

from email_to_disk.acquire.import_url import (
    Fetched,
    HostPolicy,
    HttpsOnlyRedirectHandler,
    RefusedHost,
    UrlImportError,
    VettedHTTPSConnection,
    non_public_kind,
    public_addresses,
    run_url_import,
)
from email_to_disk.archive.storage import UNIT_METADATA_FILENAME


#: Globally routable, so the policy treats it as public; the guard routes it to loopback.
PUBLIC_IP = "93.184.216.34"
NAMES = {"intranet.example": "10.20.30.40", "files.example": PUBLIC_IP}
ROUTED_TO_LOOPBACK = {"files.example", PUBLIC_IP}
PROXY_VARIABLES = (
    "HTTPS_PROXY",
    "https_proxy",
    "HTTP_PROXY",
    "http_proxy",
    "ALL_PROXY",
    "all_proxy",
    "NO_PROXY",
    "no_proxy",
)
SECRET = "secret"
SECRET_HEADER = "Basic " + base64.b64encode(b"user:secret").decode("ascii")


# ---------------------------------------------------------------------------
# The test network
# ---------------------------------------------------------------------------


@dataclass
class Network:
    resolved: list[str] = field(default_factory=list)
    #: Every outbound connection, by the address it was asked for.
    connections: list[tuple[str, int]] = field(default_factory=list)


def _addrinfo(
    address: ipaddress.IPv4Address | ipaddress.IPv6Address, port: int
) -> tuple:
    if address.version == 6:
        return (
            socket.AF_INET6,
            socket.SOCK_STREAM,
            socket.IPPROTO_TCP,
            "",
            (str(address), port, 0, 0),
        )
    return (
        socket.AF_INET,
        socket.SOCK_STREAM,
        socket.IPPROTO_TCP,
        "",
        (str(address), port),
    )


@pytest.fixture
def network(monkeypatch) -> Network:
    net = Network()
    real_create_connection = socket.create_connection

    def getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
        name = host.decode() if isinstance(host, bytes) else str(host)
        net.resolved.append(name)
        try:
            address = ipaddress.ip_address(NAMES.get(name, name))
        except ValueError:
            raise socket.gaierror(
                socket.EAI_NONAME, f"test resolver knows no {name}"
            ) from None
        return [_addrinfo(address, int(port or 0))]

    def create_connection(address, timeout=10.0, source_address=None, **kwargs):
        host, port = str(address[0]), int(address[1])
        net.connections.append((host, port))
        if host in ROUTED_TO_LOOPBACK:
            host = "127.0.0.1"
        if host != "127.0.0.1":
            raise ConnectionRefusedError(f"test network: no route to {address[0]}")
        return real_create_connection((host, port), timeout, source_address)

    monkeypatch.setattr(socket, "getaddrinfo", getaddrinfo)
    monkeypatch.setattr(socket, "create_connection", create_connection)
    for name in PROXY_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    return net


@dataclass(frozen=True)
class Tls:
    ca: Path
    cert: Path
    key: Path


def _key_usage(x509, **granted: bool):
    names = (
        "digital_signature",
        "content_commitment",
        "key_encipherment",
        "data_encipherment",
        "key_agreement",
        "key_cert_sign",
        "crl_sign",
        "encipher_only",
        "decipher_only",
    )
    return x509.KeyUsage(**{name: granted.get(name, False) for name in names})


@pytest.fixture(scope="module")
def tls(tmp_path_factory) -> Tls:
    """A CA and a server certificate for 127.0.0.1 and the two test names."""
    x509 = pytest.importorskip("cryptography.x509")
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

    now = datetime.now(timezone.utc)
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "import-url test CA")])
    ca = (
        x509.CertificateBuilder()
        .subject_name(ca_name)
        .issuer_name(ca_name)
        .public_key(ca_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(hours=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            _key_usage(x509, key_cert_sign=True, crl_sign=True), critical=True
        )
        .add_extension(
            x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()),
            critical=False,
        )
        .sign(ca_key, hashes.SHA256())
    )
    key = ec.generate_private_key(ec.SECP256R1())
    names = [x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
    names += [x509.DNSName(name) for name in NAMES]
    leaf = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "127.0.0.1")]))
        .issuer_name(ca_name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(hours=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(_key_usage(x509, digital_signature=True), critical=True)
        .add_extension(
            x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False
        )
        .add_extension(x509.SubjectAlternativeName(names), critical=False)
        .add_extension(
            x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False
        )
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()),
            critical=False,
        )
        .sign(ca_key, hashes.SHA256())
    )
    directory = tmp_path_factory.mktemp("tls")
    paths = Tls(
        ca=directory / "ca.pem", cert=directory / "cert.pem", key=directory / "key.pem"
    )
    paths.ca.write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    paths.cert.write_bytes(leaf.public_bytes(serialization.Encoding.PEM))
    paths.key.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return paths


Route = tuple[int, dict[str, str], bytes]


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def server_bind(self) -> None:
        # HTTPServer.server_bind would look its own name up; nothing here resolves.
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        site: Site = self.server.site  # type: ignore[attr-defined]
        authorization = self.headers.get("Authorization")
        site.requests.append((self.path, authorization))
        if site.authorization and authorization != site.authorization:
            self._send((401, {"WWW-Authenticate": 'Basic realm="test"'}, b""))
            return
        self._send(site.routes.get(self.path, (404, {}, b"not here")))

    def _send(self, route: Route) -> None:
        status, headers, body = route
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args) -> None:
        pass


class Site:
    """One HTTPS server on 127.0.0.1 that records every request it gets."""

    def __init__(self, tls: Tls) -> None:
        self.routes: dict[str, Route] = {}
        self.requests: list[tuple[str, str | None]] = []
        #: The ``Authorization`` value this site insists on, if any.
        self.authorization: str | None = None
        server = _Server(("127.0.0.1", 0), _Handler)
        server.site = self  # type: ignore[attr-defined]
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(tls.cert, tls.key)
        server.socket = context.wrap_socket(server.socket, server_side=True)
        self.port = server.server_address[1]
        self.url = f"https://127.0.0.1:{self.port}"
        self._server = server
        self._thread = threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        self._thread.start()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)


@pytest.fixture
def sites(tls, network, monkeypatch) -> Iterator[Callable[[], Site]]:
    """Loopback HTTPS sites the real fetcher trusts, on the test network."""
    monkeypatch.setattr(
        ssl,
        "_create_default_https_context",
        lambda: ssl.create_default_context(cafile=str(tls.ca)),
    )
    opened: list[Site] = []

    def make() -> Site:
        site = Site(tls)
        opened.append(site)
        return site

    yield make
    for site in opened:
        site.close()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def html_page(title: str, *links: str) -> bytes:
    anchors = "".join(
        f'<a href="{link}">{title} {n}</a>\n' for n, link in enumerate(links)
    )
    return (
        f"<!doctype html><html><head><title>{title}</title></head><body>\n{anchors}</body></html>"
    ).encode("utf-8")


def page(title: str, *links: str) -> Route:
    return (200, {"Content-Type": "text/html; charset=utf-8"}, html_page(title, *links))


def pdf(tag: str) -> Route:
    return (200, {"Content-Type": "application/pdf"}, f"%PDF-1.4 {tag}".encode("utf-8"))


def redirect(location: str) -> Route:
    return (302, {"Location": location}, b"")


def metadata_of(unit_dir: Path) -> dict:
    return json.loads((unit_dir / UNIT_METADATA_FILENAME).read_text(encoding="utf-8"))


def warc_uris(unit_dir: Path) -> list[str]:
    """``WARC-Target-URI`` of each ``response`` record of the unit's one WARC, in file order."""
    from warcio.archiveiterator import ArchiveIterator

    [warc] = list(unit_dir.glob("*.warc"))
    with warc.open("rb") as handle:
        return [
            record.rec_headers.get_header("WARC-Target-URI")
            for record in ArchiveIterator(handle)
            if record.rec_type == "response"
        ]


def warc_names(unit_dir: Path) -> list[str]:
    """The file name each part of the unit's WARC would have had as a separate file."""
    from email_to_disk.acquire.import_url import filename_for

    names = []
    for uri in warc_uris(unit_dir):
        last = uri.rsplit("/", 1)[1]
        names.append(filename_for(Fetched(url=uri, body=b""), html="." not in last))
    return names


def assert_nowhere_on_disk(root: Path, *needles: str) -> None:
    for path in root.rglob("*"):
        for needle in needles:
            assert needle not in path.as_posix(), f"{needle!r} in the path {path}"
            if path.is_file():
                assert needle.encode("utf-8") not in path.read_bytes(), (
                    f"{needle!r} in {path}"
                )


# ---------------------------------------------------------------------------
# The policy, piece by piece
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "literal, kind",
    [
        ("127.0.0.2", "a loopback address"),
        ("::1", "a loopback address"),
        ("::ffff:127.0.0.1", "a loopback address"),
        ("64:ff9b::7f00:1", "a loopback address"),
        ("2002:7f00:1::1", "a loopback address"),
        ("10.0.0.7", "a private address"),
        ("192.168.1.10", "a private address"),
        ("fd00::1", "a private address"),
        ("::ffff:10.0.0.7", "a private address"),
        ("169.254.169.254", "a link-local address"),
        ("fe80::1%eth0", "a link-local address"),
        ("fec0::1", "a site-local address"),
        ("224.0.0.251", "a multicast address"),
        ("ff02::1", "a multicast address"),
        ("0.0.0.0", "an unspecified address"),
        ("::", "an unspecified address"),
        ("240.0.0.1", "a reserved address"),
        ("100.64.0.1", "not a globally routable address"),
        (PUBLIC_IP, ""),
        ("2606:4700:4700::1111", ""),
        (f"::ffff:{PUBLIC_IP}", ""),
    ],
)
def test_what_counts_as_public(literal, kind):
    """id: ADR-0005"""
    assert non_public_kind(literal) == kind


def test_one_non_public_answer_refuses_a_name_and_an_unknown_name_is_refused(
    network, monkeypatch
):
    """id: ADR-0005"""
    fake = socket.getaddrinfo

    def two_answers(host, port, *args, **kwargs):
        if host == "split.example":
            return [
                _addrinfo(ipaddress.ip_address(PUBLIC_IP), port),
                _addrinfo(ipaddress.ip_address("10.0.0.1"), port),
            ]
        return fake(host, port, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", two_answers)

    with pytest.raises(
        RefusedHost, match=r"split\.example resolves to 10\.0\.0\.1, a private address"
    ):
        public_addresses("split.example", 443)
    with pytest.raises(RefusedHost, match="nowhere.example does not resolve"):
        public_addresses("nowhere.example", 443)
    assert public_addresses("files.example", 443)[0][4] == (PUBLIC_IP, 443)


def test_the_typed_origin_is_scheme_host_and_port():
    """id: ADR-0005"""
    policy = HostPolicy.for_url("https://user:secret@Intranet.Example:8443/start")

    assert policy.origin == "https://intranet.example:8443"
    assert policy.is_origin("https://intranet.example:8443/files/a.pdf")
    assert not policy.is_origin("https://intranet.example/files/a.pdf")
    assert not policy.is_origin("https://intranet.example:9443/files/a.pdf")
    assert not policy.is_origin("http://intranet.example:8443/files/a.pdf")
    assert SECRET not in repr(policy) and SECRET_HEADER.split()[1] not in repr(policy)


def test_no_redirect_hop_carries_credentials(network):
    """A hop drops ``user:password@`` and sends none: a login in the URL is never used.

    Login is the options' (``--cookies``, ``--user``, ``--header``), tested in
    ``tests/test_m7a_url_login.py``.

    id: ADR-0005
    """
    handler = HttpsOnlyRedirectHandler(
        HostPolicy.for_url("https://user:secret@127.0.0.1:8443/")
    )
    request = urllib.request.Request("https://127.0.0.1:8443/")

    home = handler.redirect_request(
        request, None, 302, "Found", {}, "https://127.0.0.1:8443/moved"
    )
    away = handler.redirect_request(
        request, None, 302, "Found", {}, "https://files.example/moved"
    )
    named = handler.redirect_request(
        request, None, 302, "Found", {}, "https://them:pw@files.example/x"
    )

    assert home.get_header("Authorization") is None
    assert away.get_header("Authorization") is None
    assert named.full_url == "https://files.example/x"
    assert named.get_header("Authorization") is None


def test_a_redirect_handler_without_a_policy_lets_only_public_hosts_through(network):
    """id: ADR-0005"""
    handler = HttpsOnlyRedirectHandler()
    request = urllib.request.Request("https://files.example/")

    with pytest.raises(RefusedHost, match="127.0.0.1 is a loopback address"):
        handler.redirect_request(
            request, None, 302, "Found", {}, "https://127.0.0.1/admin"
        )
    assert handler.redirect_request(
        request, None, 302, "Found", {}, "https://files.example/b"
    )


def test_a_vetted_connection_goes_to_the_address_it_checked_not_a_second_answer(
    network, monkeypatch
):
    """DNS rebinding: public for the check, loopback for whoever asks next.

    id: ADR-0005
    """
    fake = socket.getaddrinfo
    answers = iter(["93.184.216.35", "127.0.0.1"])

    def rebinding(host, port, *args, **kwargs):
        if host == "rebind.example":
            return [_addrinfo(ipaddress.ip_address(next(answers)), int(port))]
        return fake(host, port, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", rebinding)
    connection = VettedHTTPSConnection(
        "rebind.example", 443, policy=HostPolicy(host="", port=0)
    )

    with pytest.raises(ConnectionRefusedError, match="no route to 93.184.216.35"):
        connection.connect()
    assert network.connections == [("93.184.216.35", 443)]


def test_through_a_proxy_the_target_is_still_checked_by_name(network):
    """id: ADR-0005"""
    connection = VettedHTTPSConnection(
        "proxy.internal", 3128, policy=HostPolicy.for_url("https://files.example/")
    )
    connection.set_tunnel("intranet.example", 443)

    with pytest.raises(RefusedHost, match="intranet.example resolves to 10.20.30.40"):
        connection.connect()
    assert network.connections == []


# ---------------------------------------------------------------------------
# Links on the page (injected fetcher; only the resolver is the test's)
# ---------------------------------------------------------------------------

START = "https://127.0.0.1:8443/"
OWN = "https://127.0.0.1:8443/files/own.pdf"
PUBLIC = "https://files.example/public.pdf"
REFUSED_LINKS = (
    "https://127.0.0.1:9443/other-port.pdf",
    "https://127.0.0.2:8443/alias.pdf",
    "https://10.0.0.7/ten.pdf",
    "https://169.254.169.254/latest/meta.pdf",
    "https://[::1]:8443/six.pdf",
    "https://intranet.example/name.pdf",
)


def test_links_off_the_typed_host_to_non_public_addresses_are_not_fetched_and_are_counted(
    tmp_path, settings_for, network, capsys
):
    """id: ADR-0005"""
    asked: list[str] = []

    def fetcher(url: str) -> Fetched:
        asked.append(url)
        if url == START:
            body = html_page("Rules", "/files/own.pdf", PUBLIC, *REFUSED_LINKS)
            return Fetched(url=url, body=body, content_type="text/html")
        return Fetched(
            url=url, body=f"%PDF-1.4 {url}".encode(), content_type="application/pdf"
        )

    unit_dir = run_url_import(
        settings_for(tmp_path / "archive"), START, fetcher=fetcher
    )

    assert asked == [START, OWN, PUBLIC]
    out = capsys.readouterr().out
    for link in REFUSED_LINKS:
        assert f"Skipping attachment {link}: " in out
    assert (
        "⚠️  6 document link(s) refused: a link may leave https://127.0.0.1:8443 only for a public address."
        in out
    )
    assert set(warc_names(unit_dir)) == {
        "page.html",
        "own.pdf",
        "public.pdf",
    }


def test_credentials_in_the_typed_url_are_never_written_or_printed(
    tmp_path, settings_for, network, capsys
):
    """id: ADR-0005"""
    typed = "https://user:secret@example.com/rules"
    asked: list[str] = []

    def fetcher(url: str) -> Fetched:
        asked.append(url)
        if url.endswith("/rules"):
            # A fetcher that reports the address with the credentials still on it.
            body = html_page(
                "Rules", "/files/a.pdf", "https://other:pagepw@example.com/files/b.pdf"
            )
            return Fetched(url=typed, body=body, content_type="text/html")
        return Fetched(
            url=url,
            body=b"%PDF-1.4 " + url.rsplit("/", 1)[1].encode(),
            content_type="application/pdf",
        )

    archive = tmp_path / "archive"
    run_url_import(settings_for(archive), typed, dry_run=True, fetcher=fetcher)
    unit_dir = run_url_import(settings_for(archive), typed, fetcher=fetcher)

    out = capsys.readouterr().out
    assert SECRET not in out
    # The page's own markup is copied as served; its link's credentials are neither used nor shown.
    assert "pagepw" not in out
    assert not [url for url in asked if "@" in url]
    assert_nowhere_on_disk(tmp_path, SECRET, SECRET_HEADER.split()[1])
    recorded = metadata_of(unit_dir)
    assert (recorded["source_url"], recorded["source_url_final"]) == (
        "https://example.com/rules",
        "https://example.com/rules",
    )
    assert set(warc_names(unit_dir)) == {"rules.html", "a.pdf", "b.pdf"}


# ---------------------------------------------------------------------------
# Over the wire: the real fetcher against loopback HTTPS sites
# ---------------------------------------------------------------------------


def test_over_the_wire_a_link_to_another_loopback_or_private_host_is_never_connected_to(
    tmp_path, settings_for, network, sites, capsys
):
    """id: ADR-0005"""
    start, trap = sites(), sites()
    port = start.port
    start.routes["/"] = page(
        "Rules",
        "/files/own.pdf",
        f"https://127.0.0.1:{trap.port}/other-port.pdf",
        f"https://127.0.0.2:{port}/alias.pdf",
        "https://10.0.0.7/ten.pdf",
        "https://169.254.169.254/latest/meta.pdf",
        f"https://[::1]:{port}/six.pdf",
        f"https://intranet.example:{port}/name.pdf",
    )
    start.routes["/files/own.pdf"] = pdf("own")
    trap.routes["/other-port.pdf"] = pdf("trap")

    unit_dir = run_url_import(settings_for(tmp_path / "archive"), f"{start.url}/")

    assert trap.requests == []
    assert set(network.connections) == {("127.0.0.1", port)}
    assert set(warc_names(unit_dir)) == {"page.html", "own.pdf"}
    assert (
        f"⚠️  6 document link(s) refused: a link may leave {start.url} only for a public address."
        in capsys.readouterr().out
    )


@pytest.mark.parametrize("elsewhere", ["another-loopback-port", "a-private-name"])
def test_a_redirect_from_the_typed_url_to_another_non_public_host_is_refused(
    tmp_path, settings_for, network, sites, elsewhere
):
    """id: ADR-0005"""
    start, other = sites(), sites()
    target = {
        "another-loopback-port": f"https://127.0.0.1:{other.port}/landing",
        "a-private-name": f"https://intranet.example:{other.port}/landing",
    }[elsewhere]
    start.routes["/"] = redirect(target)
    other.routes["/landing"] = page("Somewhere else")

    with pytest.raises(UrlImportError, match=f"redirect to {target} not followed: "):
        run_url_import(settings_for(tmp_path / "archive"), f"{start.url}/")

    assert other.requests == []
    assert set(network.connections) == {("127.0.0.1", start.port)}
    assert not any(tmp_path.rglob(UNIT_METADATA_FILENAME))


def test_a_link_that_redirects_to_another_non_public_host_is_refused_and_counted(
    tmp_path, settings_for, network, sites, capsys
):
    """id: ADR-0005"""
    start, other = sites(), sites()
    start.routes["/"] = page("Rules", "/files/moved.pdf")
    start.routes["/files/moved.pdf"] = redirect(
        f"https://127.0.0.1:{other.port}/elsewhere.pdf"
    )
    other.routes["/elsewhere.pdf"] = pdf("elsewhere")

    unit_dir = run_url_import(settings_for(tmp_path / "archive"), f"{start.url}/")

    assert other.requests == []
    assert warc_names(unit_dir) == ["page.html"]
    out = capsys.readouterr().out
    assert (
        f"Skipping attachment {start.url}/files/moved.pdf: redirect to "
        f"https://127.0.0.1:{other.port}/elsewhere.pdf not followed: 127.0.0.1 is a loopback address"
    ) in out
    assert (
        f"⚠️  1 document link(s) refused: a link may leave {start.url} only for a public address."
        in out
    )


def test_a_link_and_a_redirect_on_the_typed_host_are_still_followed(
    tmp_path, settings_for, network, sites
):
    """id: ADR-0005"""
    start = sites()
    start.routes["/"] = page("Rules", "/files/a.pdf", "/files/c.pdf")
    start.routes["/files/a.pdf"] = redirect("/files/b.pdf")
    start.routes["/files/b.pdf"] = pdf("b")
    start.routes["/files/c.pdf"] = pdf("c")

    unit_dir = run_url_import(settings_for(tmp_path / "archive"), f"{start.url}/")

    assert set(warc_names(unit_dir)) == {"page.html", "b.pdf", "c.pdf"}
    assert set(network.connections) == {("127.0.0.1", start.port)}


def test_credentials_in_the_typed_url_are_never_sent_or_written(
    tmp_path, settings_for, network, sites, capsys
):
    """id: ADR-0005"""
    start, public = sites(), sites()
    public_base = f"https://files.example:{public.port}"
    start.routes["/"] = page(
        "Members", "/files/own.pdf", f"{public_base}/public.pdf", "/files/away.pdf"
    )
    start.routes["/files/own.pdf"] = pdf("own")
    start.routes["/files/away.pdf"] = redirect(f"{public_base}/away.pdf")
    public.routes["/public.pdf"] = pdf("public")
    public.routes["/away.pdf"] = pdf("away")

    unit_dir = run_url_import(
        settings_for(tmp_path / "archive"),
        f"https://user:{SECRET}@127.0.0.1:{start.port}/",
    )

    assert set(warc_names(unit_dir)) == {
        "page.html",
        "own.pdf",
        "public.pdf",
        "away.pdf",
    }
    assert [auth for _path, auth in start.requests] == [None] * 3
    assert sorted(public.requests) == [("/away.pdf", None), ("/public.pdf", None)]
    assert all(SECRET not in host for host, _port in network.connections)
    assert all(SECRET not in name for name in network.resolved)
    assert SECRET not in capsys.readouterr().out
    assert_nowhere_on_disk(tmp_path, SECRET, SECRET_HEADER.split()[1])
    assert metadata_of(unit_dir)["source_url"] == f"https://127.0.0.1:{start.port}/"


def test_the_policy_of_serve_takes_no_origin_as_asked():
    """A request names the URL there, so the typed host must be public too.

    id: ADR-2026-12-22-yzx
    """
    asked = HostPolicy.for_url("https://192.168.1.10/page")
    served = HostPolicy.for_url("https://192.168.1.10/page", public_only=True)

    assert asked.refusal("https://192.168.1.10/page") == ""
    assert "a private address" in served.refusal("https://192.168.1.10/page")
    # The origin keeps its role: a linked page of the same origin is one.
    assert served.is_origin("https://192.168.1.10/other")
    public = HostPolicy.for_url(f"https://{PUBLIC_IP}/", public_only=True)
    assert public.refusal(f"https://{PUBLIC_IP}/") == ""
    assert public.addresses(PUBLIC_IP, 443) is not None
