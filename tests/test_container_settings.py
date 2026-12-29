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
    names = "RUN_ARGS|POD_MEMBER_ARGS|AI_CLIENT_ARGS|AI_SERVICE_ARGS|AI_ON_MAC"
    values = re.findall(rf"^(?:{names}) = (.*)$", joined, re.MULTILINE)
    assert len(values) == 5
    assert not any(option in value for value in values)


@pytest.mark.parametrize("target", ["test-model", "test-relations", "bench"])
def test_a_target_that_asks_the_model_runs_beside_the_ai_service(target):
    """id: ADR-0001"""
    makefile = (PROJECT / "Makefile").read_text(encoding="utf-8")
    (targets,) = re.findall(
        r"^(.*): PYTHON_RUN_ARGS \+= --pod .* \$\(AI_CLIENT_ARGS\)$", makefile, re.M
    )
    (recipe,) = re.findall(rf"^{target}: ##.*\n((?:\t.*\n)+)", makefile, re.M)

    assert target in targets.split()
    assert "$(WITH_AI) $(DEV)" in recipe


#: What the included makefiles of RalfSkills set.
_OF_THE_SKILLS = {"NAME": "emailtodisk", "PORT": str(IMAGE_PORT), "POD": "test-pod"}


def _recipe_text(name: str) -> str:
    """The value of a Makefile variable as the shell reads it."""
    return _expanded(name).replace("$$", "$").replace("\\#", "#")


def _expanded(name: str) -> str:
    if name in _OF_THE_SKILLS:
        return _OF_THE_SKILLS[name]
    text = (PROJECT / "Makefile").read_text(encoding="utf-8").replace("\\\n", " ")
    (value,) = re.findall(rf"^{name} \??= (.*)$", text, re.MULTILINE)
    return re.sub(r"\$\(([A-Z_]+)\)", lambda found: _expanded(found[1]), value)


#: Stands in for Podman: it keeps the words of each call, one line for one call.
_PODMAN = """#!/bin/sh
if [ "$1 $2" = "image exists" ]; then exit "${AI_IMAGE_MISSING:-0}"; fi
if [ "$1" = logs ]; then echo "orgme-ai 1.0 at https://127.0.0.1:4175"; exit 0; fi
{ printf '%s|' "$@"; echo; } >> "$PODMAN_CALLS"
case "$*" in *IMAGE*)
  if [ -n "${LAUNCHER_GETS:-}" ]; then kill -"$LAUNCHER_GETS" "$PPID"; exec sleep 2; fi
  exit "${CORPUS_CODE:-0}" ;;
esac
"""


@pytest.fixture
def podman_calls(tmp_path):
    """The calls of the stand-in for Podman, as lists of words."""
    calls = tmp_path / "podman-calls"

    def read() -> list[list[str]]:
        lines = calls.read_text(encoding="utf-8").splitlines()
        return [line.split("|")[:-1] for line in lines]

    return read


@pytest.fixture
def launched(tmp_path):
    """Runs the launcher lines with ``echo`` for the last Podman and answers its words.

    The image of the AI service is missing unless ``AI_IMAGE_MISSING`` is 0.
    """
    script = tmp_path / "launch.sh"
    script.write_text(
        "set -eu\nimage=IMAGE\n"
        + _recipe_text("LAUNCH_PREPARE")
        + "\nprintf '%s\\n' "
        + _recipe_text("LAUNCH_ARGS")
        + ' IMAGE "$@"\n',
        encoding="utf-8",
    )
    podman = tmp_path / "stand-in" / "podman"
    podman.parent.mkdir()
    podman.write_text(_PODMAN, encoding="utf-8")
    podman.chmod(0o755)
    work = tmp_path / "work"
    work.mkdir()

    def launch(*arguments: str, **environment: str) -> subprocess.CompletedProcess:
        path = environment.pop("PATH", os.environ["PATH"])
        return subprocess.run(
            ["sh", str(script), *arguments],
            cwd=work,
            env={
                "PATH": f"{podman.parent}:{path}",
                "PODMAN_CALLS": str(tmp_path / "podman-calls"),
                "AI_IMAGE_MISSING": "1",
                **environment,
            },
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


@pytest.mark.parametrize("form", ["--prompt-dir {}", "--prompt-dir={}"])
def test_a_folder_of_prompts_is_mounted_read_only(launched, tmp_path, form):
    """id: ADR-0019"""
    folder = tmp_path / "work" / "my prompts"
    folder.mkdir()
    option = [part.format("my prompts") for part in form.split(" ", 1)]

    words = launched("summarize", *option, "--limit", "1").stdout.splitlines()

    assert f"{folder}:/prompts:ro" in words
    command = " ".join(words[words.index("IMAGE") + 1 :]).replace("=", " ")
    assert command == "summarize --prompt-dir /prompts --limit 1"


def test_a_folder_of_prompts_that_is_missing_starts_no_container(launched):
    """id: ADR-0019"""
    done = launched("summarize", "--prompt-dir", "missing", AI_IMAGE_MISSING="0")

    assert done.returncode == 1
    assert "missing is not a folder" in done.stderr
    assert done.stdout == ""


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


@pytest.mark.parametrize(
    "arguments",
    [
        ["summarize"],
        ["relate"],
        ["translate"],
        ["budget"],
        ["all"],
        ["import-chat", "--process"],
        ["control", "--unload"],
    ],
)
def test_a_command_that_asks_a_model_runs_beside_the_ai_service(
    launched, podman_calls, tmp_path, arguments
):
    """id: ADR-0001"""
    done = launched(*arguments, AI_IMAGE_MISSING="0", HOME=str(tmp_path))

    create, service, corpus, remove = podman_calls()
    pod = create[create.index("--name") + 1]
    assert create[:2] == ["pod", "create"] and "-p" not in create
    assert service[service.index("--pod") + 1] == pod
    assert corpus[corpus.index("--pod") + 1] == pod
    assert corpus[corpus.index("IMAGE") + 1 :] == arguments
    assert remove == ["pod", "rm", "-f", pod]
    assert (done.returncode, done.stdout) == (0, ""), "corpus ran a second time"


@pytest.mark.parametrize("signal, code", [("TERM", 143), ("HUP", 129)])
def test_a_signal_ends_the_launcher_and_removes_its_pod(
    launched, podman_calls, tmp_path, signal, code
):
    """id: ADR-0019"""
    done = launched(
        "serve", AI_IMAGE_MISSING="0", HOME=str(tmp_path), LAUNCHER_GETS=signal
    )

    assert done.returncode == code
    assert podman_calls()[-1][:3] == ["pod", "rm", "-f"]


def test_corpus_sees_its_own_client_folder_and_no_key(launched, podman_calls, tmp_path):
    """The key of the service and the tokens of other apps stay with the service.

    id: ADR-0001
    """
    launched("summarize", AI_IMAGE_MISSING="0", HOME=str(tmp_path))

    _create, service, corpus, _remove = podman_calls()
    data = f"{tmp_path}/.local/state/orgme-ai/test-pod"
    assert f"{data}:/data:z" in service
    assert f"{tmp_path}/.config/orgme-ai:/settings:z" in service
    assert f"{data}/clients/emailtodisk:/ai-client:ro,z" in corpus
    assert not any(word.startswith(f"{data}:") for word in corpus)
    assert Path(data).stat().st_mode & 0o777 == 0o700


def test_the_exit_code_of_corpus_is_the_exit_code_of_the_launcher(
    launched, podman_calls, tmp_path
):
    """id: ADR-0019"""
    done = launched(
        "summarize", AI_IMAGE_MISSING="0", CORPUS_CODE="3", HOME=str(tmp_path)
    )

    assert done.returncode == 3
    assert podman_calls()[-1][:2] == ["pod", "rm"]


@pytest.mark.parametrize("arguments", [[], ["serve"]])
def test_serve_publishes_its_port_with_the_pod(
    launched, podman_calls, tmp_path, arguments
):
    """Podman takes no port for a container in a pod.

    id: ADR-0019
    """
    launched(*arguments, AI_IMAGE_MISSING="0", HOME=str(tmp_path))

    create, _service, corpus, _remove = podman_calls()
    assert create[-2:] == ["-p", f"127.0.0.1:{DEFAULT_PORT}:{IMAGE_PORT}"]
    assert "-p" not in corpus


@pytest.mark.parametrize("arguments", [["query", "text"], ["control"], ["convert"]])
def test_a_command_without_a_model_starts_no_ai_service(launched, tmp_path, arguments):
    """id: ADR-0001"""
    done = launched(*arguments, AI_IMAGE_MISSING="0", HOME=str(tmp_path))

    assert not (tmp_path / "podman-calls").exists()
    assert done.stdout.splitlines()[-len(arguments) :] == arguments


def test_without_the_image_of_the_ai_service_corpus_runs_and_says_so(launched):
    """id: ADR-0001"""
    done = launched("summarize")

    assert done.stdout.splitlines()[-1] == "summarize"
    assert "there is no model" in done.stderr
    assert "rbe/orgme-ai" in done.stderr


@pytest.mark.parametrize("system, passed", [("Darwin", True), ("Linux", False)])
def test_the_ai_service_on_a_mac_knows_that_it_runs_there(
    launched, podman_calls, tmp_path, system, passed
):
    """id: ADR-0001"""
    uname = tmp_path / "bin" / "uname"
    uname.parent.mkdir()
    uname.write_text(f"#!/bin/sh\necho {system}\n", encoding="utf-8")
    uname.chmod(0o755)

    launched(
        "summarize",
        AI_IMAGE_MISSING="0",
        HOME=str(tmp_path),
        PATH=f"{uname.parent}:{os.environ['PATH']}",
    )

    _create, service, _corpus, _remove = podman_calls()
    assert ("ORGME_PODMAN_MACHINE=1" in service) is passed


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
