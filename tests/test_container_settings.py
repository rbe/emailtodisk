"""The port and archive settings of ``make run``, the launcher, and the image."""

from __future__ import annotations

import os
from pathlib import Path
import re
import subprocess

import pytest

from email_to_disk.convert.speech import decode, whisper_cpp
from email_to_disk.convert.speech.hub_cache import cache_root
from email_to_disk.serve.bind import DEFAULT_PORT, IMAGE_PORT

PROJECT = Path(__file__).resolve().parents[1]


def _image_hub_cache() -> str:
    """HF_HUB_CACHE in the image, where ``corpus`` looks for a speech model."""
    containerfile = (PROJECT / "Containerfile").read_text(encoding="utf-8")
    (folder,) = re.findall(r"HF_HUB_CACHE=(\S+)", containerfile)
    return folder


def _makefile_value(name: str) -> list[str]:
    text = (PROJECT / "Makefile").read_text(encoding="utf-8")
    return re.findall(rf"^{name}[ \t]*\??=[ \t]*(.*)$", text, re.MULTILINE)


def test_the_host_port_is_8447_and_the_port_in_the_image_is_the_default():
    """The Makefile sets no PORT, so container.mk publishes 8447 to 8443.

    id: ADR-0019
    """
    assert _makefile_value("PORT") == []
    assert _makefile_value("HOST_PORT") == [str(DEFAULT_PORT)]
    containerfile = (PROJECT / "Containerfile").read_text(encoding="utf-8")
    assert f"\nEXPOSE {IMAGE_PORT}\n" in containerfile


def test_make_run_mounts_an_archive_that_no_environment_variable_names():
    """``=`` and not ``?=``, so only the command line of make names a real archive.

    id: ADR-0019
    """
    makefile = (PROJECT / "Makefile").read_text(encoding="utf-8")
    assert "\nARCHIVE_DIR = build/run-archive\n" in makefile
    assert "\nIMPORT_DIR =\n" in makefile
    assert "IMAP_OUTPUT_DIR" not in _makefile_value("RUN_ARGS")[0]
    assert ':/archive:Z"' in _makefile_value("RUN_ARGS")[0]


def test_make_run_publishes_on_loopback_whatever_the_environment_says():
    """``=`` and not ``?=``: an exported RUN_BIND does not open the archive.

    id: ADR-0019
    """
    makefile = (PROJECT / "Makefile").read_text(encoding="utf-8")
    assert "\nRUN_BIND = 127.0.0.1\n" in makefile


@pytest.mark.parametrize("option", ["--add-host", "--network", "--dns", "-p "])
def test_make_run_passes_no_network_option_to_its_pod_member(option):
    """Podman stops with an error when a container in a pod gets one.

    id: ADR-0019
    """
    makefile = (PROJECT / "Makefile").read_text(encoding="utf-8")
    joined = makefile.replace("\\\n", " ")
    names = "RUN_ARGS|LLM_ENV|MAC_ENV|ON_MAC"
    values = re.findall(rf"^(?:{names}) = (.*)$", joined, re.MULTILINE)
    assert len(values) == 4
    assert not any(option in value for value in values)


@pytest.mark.parametrize("target", ["test-model test-relations", "bench"])
def test_a_target_that_asks_the_model_passes_the_server_settings(target):
    """The container reaches the model server of the machine only with these.

    id: ADR-0001
    """
    makefile = (PROJECT / "Makefile").read_text(encoding="utf-8")
    (added,) = re.findall(rf"^{target}: PYTHON_RUN_ARGS \+= (.*)$", makefile, re.M)
    assert added.endswith("$(MAC_ENV) $(LLM_ENV)")


def _recipe_text(name: str) -> str:
    """The value of a Makefile variable as the shell reads it."""
    text = (PROJECT / "Makefile").read_text(encoding="utf-8").replace("\\\n", " ")
    (value,) = re.findall(rf"^{name} = (.*)$", text, re.MULTILINE)
    value = re.sub(
        r"\$\((ON_MAC|LLM_ENV|HUB_FIND|HUB_PATH|HUB_MOUNT)\)",
        lambda name: _recipe_text(name[1]),
        value,
    )
    return value.replace("$$", "$").replace("\\#", "#")


@pytest.fixture
def launched(tmp_path):
    """Runs the launcher lines with ``echo`` for Podman and answers its words."""
    script = tmp_path / "launch.sh"
    script.write_text(
        "set -eu\n"
        + _recipe_text("LAUNCH_PREPARE")
        + "\nprintf '%s\\n' "
        + _recipe_text("LAUNCH_ARGS")
        + ' IMAGE "$@"\n',
        encoding="utf-8",
    )
    work = tmp_path / "work"
    work.mkdir()

    def launch(*arguments: str, **environment: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["sh", str(script), *arguments],
            cwd=work,
            env={"PATH": os.environ["PATH"], **environment},
            capture_output=True,
            text=True,
        )

    return launch


@pytest.mark.parametrize("command_name", ["import-files", "import"])
@pytest.mark.parametrize("form", ["--from {}", "--from={}"])
def test_an_import_command_mounts_its_folder_read_only_at_the_same_path(
    launched, tmp_path, form, command_name
):
    """id: ADR-0019"""
    folder = tmp_path / "Meine Akten"
    folder.mkdir()
    option = form.split(" ", 1)
    arguments = [part.format(folder) for part in option]

    words = launched(
        command_name, *arguments, "--dir", str(tmp_path / "archive")
    ).stdout.splitlines()

    options, command = words[: words.index("IMAGE")], words[words.index("IMAGE") + 1 :]
    assert f"{folder}:{folder}:ro" in options
    assert f"{tmp_path / 'archive'}:/archive:Z" in options
    assert command == [command_name, "--from", str(folder), "--dir", "/archive"]


def test_a_chat_export_mounts_the_folder_that_holds_it(launched, tmp_path):
    """The media of the chat lie beside the file.

    id: ADR-0019
    """
    export = tmp_path / "chat" / "_chat.txt"
    export.parent.mkdir()
    export.touch()

    words = launched("import-chat", "--from", str(export)).stdout.splitlines()

    assert f"{export.parent}:{export.parent}:ro" in words
    assert words[-2:] == ["--from", str(export)]


def test_a_source_that_is_missing_starts_no_container(launched):
    """id: ADR-0019"""
    done = launched("import-files", "--from", "missing")

    assert done.returncode == 1
    assert "missing does not exist" in done.stderr
    assert done.stdout == ""


def test_the_from_of_another_command_is_no_folder(launched):
    """id: ADR-0019"""
    words = launched("query", "--from", "2024-01-01").stdout.splitlines()

    assert words[-3:] == ["query", "--from", "2024-01-01"]
    assert not any(word.endswith(":ro") for word in words)


def test_serve_gets_the_import_folder_and_the_config_file(launched, tmp_path):
    """id: ADR-0019"""
    config = tmp_path / "work" / "config.json"
    config.write_text("{}", encoding="utf-8")

    words = launched("serve", CORPUS_IMPORT_DIR=str(tmp_path)).stdout.splitlines()

    assert f"CORPUS_IMPORT_DIR={tmp_path}" in words
    assert f"{tmp_path}:{tmp_path}:ro" in words
    assert f"{config}:/app/config.json:ro" in words


def test_a_home_path_after_an_equals_sign_is_the_home_folder(launched, tmp_path):
    """sh passes ``--archive-dir=~/x`` as it stands.

    id: ADR-0019
    """
    (tmp_path / "Docs").mkdir()

    words = launched(
        "import-files", "--from=~/Docs", "--archive-dir=~/arch", HOME=str(tmp_path)
    ).stdout.splitlines()

    assert f"{tmp_path}/arch:/archive:Z" in words
    assert f"{tmp_path}/Docs:{tmp_path}/Docs:ro" in words
    assert not (tmp_path / "work" / "~").exists()


def test_the_archive_is_output_dir_of_the_config_file(launched, tmp_path):
    """An argument and ``IMAP_OUTPUT_DIR`` win over it, as in the CLI.

    id: ADR-0019
    """
    config = tmp_path / "work" / "config.json"
    config.write_text('{\n  "output_dir": "~/Mein Archiv"\n}\n', encoding="utf-8")
    home = str(tmp_path)

    assert f"{home}/Mein Archiv:/archive:Z" in launched("query", HOME=home).stdout
    named = launched("query", HOME=home, IMAP_OUTPUT_DIR=f"{home}/other").stdout
    assert f"{home}/other:/archive:Z" in named


def test_an_import_folder_of_the_page_is_made_absolute_or_refused(launched, tmp_path):
    """Podman reads a relative source as the name of a volume.

    id: ADR-0019
    """
    letters = tmp_path / "work" / "letters"
    letters.mkdir()

    words = launched("serve", CORPUS_IMPORT_DIR="letters").stdout.splitlines()
    refused = launched("serve", CORPUS_IMPORT_DIR="missing")

    assert f"{letters}:{letters}:ro" in words
    assert refused.returncode == 1
    assert "missing does not exist" in refused.stderr


def test_a_cookie_file_is_mounted_without_the_files_beside_it(launched, tmp_path):
    """id: ADR-0019"""
    cookies = tmp_path / "cookies.txt"
    cookies.touch()

    words = launched("import-url", "--cookies", str(cookies)).stdout.splitlines()

    assert f"{cookies}:{cookies}:ro" in words


def test_only_a_mail_import_gets_the_password_variable(launched):
    """The arguments name the variable and hold no value.

    id: ADR-0019
    """
    mail = launched("import-imap", IMAP_PASS="synthetic").stdout.splitlines()

    assert "IMAP_PASS" in mail
    assert not any("synthetic" in word for word in mail)
    assert "IMAP_PASS" not in launched("query").stdout.splitlines()


def test_the_key_of_the_model_server_is_named_and_not_shown(launched):
    """id: ADR-0019"""
    done = launched("summarize", EMAIL_TO_DISK_LLM_API_KEY="synthetic")

    assert "EMAIL_TO_DISK_LLM_API_KEY" in done.stdout.splitlines()
    assert "synthetic" not in done.stdout


@pytest.mark.parametrize("system, passed", [("Darwin", True), ("Linux", False)])
def test_a_container_on_a_mac_knows_that_it_runs_there(
    launched, tmp_path, system, passed
):
    """id: ADR-0001"""
    uname = tmp_path / "bin" / "uname"
    uname.parent.mkdir()
    uname.write_text(f"#!/bin/sh\necho {system}\n", encoding="utf-8")
    uname.chmod(0o755)

    words = launched(
        "summarize", PATH=f"{uname.parent}:{os.environ['PATH']}"
    ).stdout.splitlines()

    assert ("CORPUS_PODMAN_MACHINE=1" in words) is passed


def test_config_is_refused_because_the_container_would_lose_the_file(launched):
    """id: ADR-0019"""
    done = launched("config")

    assert done.returncode == 1
    assert "make config" in done.stderr


@pytest.mark.parametrize(
    "variable, folder",
    [
        ("HF_HUB_CACHE", ""),
        ("HUGGINGFACE_HUB_CACHE", ""),
        ("HF_HOME", "hub"),
        ("XDG_CACHE_HOME", "huggingface/hub"),
        ("HOME", ".cache/huggingface/hub"),
    ],
)
def test_the_speech_models_are_mounted_where_corpus_looks_for_them(
    launched, monkeypatch, tmp_path, variable, folder
):
    """The launcher finds the cache as ``hub_cache.cache_root`` finds it.

    id: ADR-0019
    """
    environment = {variable: str(tmp_path / "models")}
    hub = tmp_path / "models" / folder
    hub.mkdir(parents=True)

    words = launched("convert", **environment).stdout.splitlines()

    monkeypatch.setenv("HOME", environment.get("HOME", "/nowhere"))
    assert cache_root(environment) == hub
    assert f"{hub}:{_image_hub_cache()}:ro" in words


def test_without_a_model_cache_nothing_is_mounted_and_no_folder_is_made(
    launched, tmp_path
):
    """id: ADR-0019"""
    words = launched("convert", HOME=str(tmp_path)).stdout.splitlines()

    assert not any(_image_hub_cache() in word for word in words)
    assert not (tmp_path / ".cache").exists()


def test_make_run_mounts_the_speech_models_as_the_launcher_does():
    """id: ADR-0019"""
    makefile = (PROJECT / "Makefile").read_text(encoding="utf-8")
    joined = makefile.replace("\\\n", " ")

    assert re.search(r"^RUN_PREPARE = \$\(HUB_FIND\);", joined, re.MULTILINE)
    assert re.search(r"^RUN_ARGS = .*\$\(HUB_MOUNT\)", joined, re.MULTILINE)


def test_the_programs_that_transcribe_are_in_the_image():
    """id: ADR-0019"""
    containerfile = (PROJECT / "Containerfile").read_text(encoding="utf-8")
    image = containerfile.rsplit("\nFROM ", 1)[1]

    assert f"COPY --from=ffmpeg /{decode.FFMPEG} /usr/local/bin/" in image
    assert f"/usr/local/bin/{whisper_cpp.BINARY}" in image


def test_the_model_cache_with_the_first_name_wins_and_a_tilde_is_the_home_folder(
    launched, monkeypatch, tmp_path
):
    """id: ADR-0019"""
    environment = {"HOME": str(tmp_path)}
    monkeypatch.setenv("HOME", str(tmp_path))
    for variable, below in [
        ("XDG_CACHE_HOME", "huggingface/hub"),
        ("HF_HOME", "hub"),
        ("HUGGINGFACE_HUB_CACHE", ""),
        ("HF_HUB_CACHE", ""),
    ]:
        hub = tmp_path / variable / below
        hub.mkdir(parents=True)
        environment[variable] = f"~/{variable}"

        words = launched("convert", **environment).stdout.splitlines()

        assert cache_root(environment) == hub
        assert f"{hub}:{_image_hub_cache()}:ro" in words


def _download_models(models: str, home: Path) -> subprocess.CompletedProcess:
    """Runs the recipe of ``make speech-model`` with ``echo`` for the container."""
    text = (PROJECT / "Makefile").read_text(encoding="utf-8")
    (recipe,) = re.findall(r"^speech-model: ## .*\n((?:\t.*\n)+)", text, re.MULTILINE)
    recipe = recipe.replace("$(HUB_PATH)", _recipe_text("HUB_PATH"))
    for name, value in {
        "SPEECH_MODELS": models,
        "PYTHON_RUN": "echo",
        "SPEECH_HUB": "/hub",
        "HUGGINGFACE_HUB_VERSION": "1",
    }.items():
        recipe = recipe.replace(f"$({name})", value)
    script = recipe.lstrip("\t@").replace("$$", "$").replace(" > /dev/null;", ";")
    return subprocess.run(
        ["sh", "-c", script],
        env={"PATH": os.environ["PATH"], "HOME": str(home)},
        capture_output=True,
        text=True,
    )


def test_a_model_name_is_split_into_repository_and_file(tmp_path):
    """id: ADR-0006"""
    done = _download_models("hf:org/repo/sub/m.bin", tmp_path)

    assert done.returncode == 0
    assert "HF_HUB_CACHE=/hub" in done.stdout
    assert "hf download org/repo sub/m.bin\n" in done.stdout
    assert (tmp_path / ".cache" / "huggingface" / "hub").is_dir()


@pytest.mark.parametrize("name", ["org/repo/m.bin", "hf:org/m.bin", "https://x/y/z"])
def test_a_name_that_is_no_model_reference_downloads_nothing(tmp_path, name):
    """id: ADR-0006"""
    done = _download_models(name, tmp_path)

    assert done.returncode == 1
    assert "is not hf:ORG/NAME/FILE" in done.stderr
    assert "download" not in done.stdout


def test_no_other_target_downloads_the_speech_models():
    """Only the owner starts the download.

    id: ADR-0006
    """
    makefile = (PROJECT / "Makefile").read_text(encoding="utf-8")
    rules = re.findall(r"^([\w -]+):(?!.*=)([^#\n]*)", makefile, re.MULTILINE)

    assert not [target for target, needs in rules if "speech-model" in needs.split()]
    assert "$(THIS_MAKE) speech-model" not in makefile
