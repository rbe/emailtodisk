"""The privacy gate in a Podman container: which model server is this machine."""

from __future__ import annotations

import socket

import pytest

from email_to_disk.llm import podman_host
from email_to_disk.llm.factory import RemoteProviderNotAllowedError, create_provider
from email_to_disk.llm.podman_host import MACHINE_HOST_ADDRESS, PODMAN_HOST
from email_to_disk.settings import LLMSettings


@pytest.fixture
def podman(monkeypatch, tmp_path):
    """A Podman container. The caller says what names the host in it."""
    marker = tmp_path / "containerenv"
    marker.touch()
    monkeypatch.setattr(podman_host, "CONTAINER_MARKER", marker)

    def container(hosts: str = "127.0.0.1 localhost\n", dns: tuple[str, ...] = ()):
        hosts_file = tmp_path / "hosts"
        hosts_file.write_text(hosts, encoding="utf-8")
        monkeypatch.setattr(podman_host, "HOSTS_FILE", hosts_file)

        def getaddrinfo(name, port, **_):
            assert name == PODMAN_HOST
            if not dns:
                raise socket.gaierror("name not known")
            return [(2, 1, 6, "", (address, 0)) for address in dns]

        monkeypatch.setattr(podman_host.socket, "getaddrinfo", getaddrinfo)
        return marker

    return container


HOSTS_ENTRY = {"hosts": f"169.254.1.2 {PODMAN_HOST} host.docker.internal\n"}
MACHINE_DNS = {"dns": (MACHINE_HOST_ADDRESS,)}


@pytest.mark.parametrize("named_by", [HOSTS_ENTRY, MACHINE_DNS])
@pytest.mark.parametrize(
    "provider, configured, called",
    [
        ("ollama", "http://localhost:11434", f"http://{PODMAN_HOST}:11434"),
        ("omlx", "http://127.0.0.1:8000/v1", f"http://{PODMAN_HOST}:8000/v1"),
        ("ollama", f"http://{PODMAN_HOST}:11434", f"http://{PODMAN_HOST}:11434"),
    ],
)
def test_the_model_server_of_the_machine_is_local_in_podman(
    podman, named_by, provider, configured, called
):
    """config.json of the machine works in the container as it stands.

    id: ADR-0001
    """
    podman(**named_by)

    built = create_provider(LLMSettings(provider=provider, host=configured))

    assert (built.inference_host, built.inference_local) == (called, True)


@pytest.mark.parametrize(
    "names",
    [
        {},
        {"dns": ("203.0.113.7",)},
        {"dns": (MACHINE_HOST_ADDRESS, "203.0.113.7")},
        {"hosts": f"# 169.254.1.2 {PODMAN_HOST}\n"},
        {"hosts": f"169.254.1.2 other.{PODMAN_HOST}\n"},
    ],
)
def test_a_name_that_podman_did_not_give_is_refused(podman, names):
    """id: ADR-0001"""
    podman(**names)

    with pytest.raises(RemoteProviderNotAllowedError):
        create_provider(LLMSettings(host=f"http://{PODMAN_HOST}:11434"))


def test_the_name_is_refused_outside_a_podman_container(podman):
    """id: ADR-0001"""
    podman(**HOSTS_ENTRY).unlink()

    with pytest.raises(RemoteProviderNotAllowedError):
        create_provider(LLMSettings(host=f"http://{PODMAN_HOST}:11434"))
    built = create_provider(LLMSettings(host="http://localhost:11434"))
    assert built.inference_host == "http://localhost:11434"


@pytest.mark.parametrize(
    "host",
    [
        "http://192.168.1.20:11434",
        "http://host.containers.internal.example.org",
        "http://[::1",
    ],
)
def test_another_machine_is_refused_in_podman(podman, host):
    """id: ADR-0001"""
    podman(**HOSTS_ENTRY)

    with pytest.raises(RemoteProviderNotAllowedError):
        create_provider(LLMSettings(host=host))
