"""The privacy gate in a Podman container: which model server is this machine."""

from __future__ import annotations

import pytest

from email_to_disk.llm import podman_host
from email_to_disk.llm.factory import RemoteProviderNotAllowedError, create_provider
from email_to_disk.llm.podman_host import PODMAN_HOST
from email_to_disk.settings import LLMSettings


@pytest.fixture
def podman(monkeypatch, tmp_path):
    """A Podman container. The caller says what names the host in it."""
    marker = tmp_path / "containerenv"
    marker.touch()
    monkeypatch.setattr(podman_host, "CONTAINER_MARKER", marker)
    monkeypatch.delenv("CORPUS_PODMAN_MACHINE", raising=False)

    def container(hosts: str):
        hosts_file = tmp_path / "hosts"
        hosts_file.write_text(hosts, encoding="utf-8")
        monkeypatch.setattr(podman_host, "HOSTS_FILE", hosts_file)
        return marker

    return container


HOSTS_ENTRY = f"127.0.0.1 localhost\n169.254.1.2 {PODMAN_HOST} host.docker.internal\n"


@pytest.mark.parametrize(
    "provider, configured, called",
    [
        ("ollama", "http://localhost:11434", f"http://{PODMAN_HOST}:11434"),
        ("omlx", "http://127.0.0.1:8000/v1", f"http://{PODMAN_HOST}:8000/v1"),
        ("ollama", f"http://{PODMAN_HOST}:11434", f"http://{PODMAN_HOST}:11434"),
    ],
)
def test_the_model_server_of_the_machine_is_local_in_podman(
    podman, provider, configured, called
):
    """config.json of the machine works in the container as it stands.

    id: ADR-0001
    """
    podman(HOSTS_ENTRY)

    built = create_provider(LLMSettings(provider=provider, host=configured))

    assert (built.inference_host, built.inference_local) == (called, True)


@pytest.mark.parametrize(
    "hosts",
    [
        "127.0.0.1 localhost\n",
        f"# 169.254.1.2 {PODMAN_HOST}\n",
        f"169.254.1.2 other.{PODMAN_HOST}\n",
    ],
)
def test_a_name_that_podman_did_not_write_is_refused(podman, hosts):
    """Only DNS could answer it, and any DNS server of the network might.

    id: ADR-0001
    """
    podman(hosts)

    with pytest.raises(RemoteProviderNotAllowedError):
        create_provider(LLMSettings(host=f"http://{PODMAN_HOST}:11434"))
    built = create_provider(LLMSettings(host="http://localhost:11434"))
    assert built.inference_host == "http://localhost:11434"


@pytest.mark.parametrize("name", ["localhost", PODMAN_HOST])
def test_a_container_on_a_mac_uses_the_address_of_its_podman_machine(
    podman, monkeypatch, name
):
    """Podman before 5.6 writes no entry there.

    id: ADR-0001
    """
    podman("127.0.0.1 localhost\n")
    monkeypatch.setenv("CORPUS_PODMAN_MACHINE", "1")

    built = create_provider(LLMSettings(host=f"http://{name}:11434"))

    assert built.inference_host == "http://192.168.127.254:11434"
    assert built.inference_local is True


def test_the_variable_of_a_mac_opens_nothing_outside_podman(podman, monkeypatch):
    """id: ADR-0001"""
    podman("127.0.0.1 localhost\n").unlink()
    monkeypatch.setenv("CORPUS_PODMAN_MACHINE", "1")

    with pytest.raises(RemoteProviderNotAllowedError):
        create_provider(LLMSettings(host=f"http://{PODMAN_HOST}:11434"))


def test_a_port_that_is_no_number_stays_as_typed(podman):
    """id: ADR-0001"""
    podman(HOSTS_ENTRY)

    assert podman_host.url_from_here("http://localhost:abc") == "http://localhost:abc"


def test_the_name_is_refused_outside_a_podman_container(podman):
    """id: ADR-0001"""
    podman(HOSTS_ENTRY).unlink()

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
    podman(HOSTS_ENTRY)

    with pytest.raises(RemoteProviderNotAllowedError):
        create_provider(LLMSettings(host=host))
