"""scripts/login-service.sh, which make run calls, with a stand-in for podman."""

from __future__ import annotations

import os
from pathlib import Path
import stat
import subprocess

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "login-service.sh"

#: Writes one line for each call that starts a container.
FAKE_PODMAN = """#!/bin/sh
case "$1 $2" in
  "image exists") test -n "$IMAGE_ID" ;;
  "image inspect") echo "$IMAGE_ID" ;;
  "container inspect") test -n "$RUNNING" && echo "$RUNNING" ;;
  "run -d") echo start >> "$CALLS" ;;
  "run --rm") echo link >> "$CALLS"; echo the-link; exit "${LINK_STATUS:-0}" ;;
esac
"""


def _write_podman(folder, text):
    podman = folder / "podman"
    podman.write_text(text, encoding="utf-8")
    podman.chmod(0o755)


@pytest.fixture
def machine(tmp_path):
    """A folder with a space in its name that holds the stand-in."""
    folder = tmp_path / "a machine"
    folder.mkdir()
    _write_podman(folder, FAKE_PODMAN)
    return folder


def _start(folder, port="8447", **settings):
    """The exit status, the output, and the calls of one run."""
    calls = folder / "calls"
    calls.write_text("", encoding="utf-8")
    env = {
        "PATH": f"{folder}:{os.environ['PATH']}",
        "CALLS": str(calls),
        "LOGIN_IMAGE": "localhost/orgme-login:local",
        "LOGIN_STATE_DIR": str(folder / "state"),
        "IMAGE_ID": "new",
        "RUNNING": "",
        **settings,
    }
    run = subprocess.run(
        ["sh", str(SCRIPT), "emailtodisk", port, "8447"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    started = calls.read_text(encoding="utf-8").split()
    return run.returncode, run.stdout, run.stderr, started


def test_it_starts_the_service_and_names_the_client_folder(machine):
    """id: ADR-0019"""
    client = f"{machine}/state/clients/emailtodisk\n"
    assert _start(machine) == (0, client, "the-link\n", ["start", "link"])
    assert stat.S_IMODE((machine / "state").stat().st_mode) == 0o700


def test_it_starts_again_only_for_a_newer_image(machine):
    """id: ADR-0019"""
    assert _start(machine, RUNNING="running new")[3] == ["link"]
    assert _start(machine, RUNNING="running old")[3] == ["start", "link"]


def test_it_starts_nothing_without_the_image_or_on_another_port(machine):
    """id: ADR-0019"""
    assert _start(machine, IMAGE_ID="") == (0, "", "", [])
    assert _start(machine, port="9447") == (0, "", "", [])


def test_a_failure_stops_make_run(machine):
    """id: ADR-0019"""
    assert _start(machine, LINK_STATUS="1")[:2] == (1, "")
    _write_podman(machine, "#!/bin/sh\nexit 125\n")
    assert _start(machine)[0] == 125
