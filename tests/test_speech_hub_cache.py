"""``hf:ORG/NAME/FILE``: a speech model named by repository and file, read from the local hub cache.

Hermetic: a fake cache under ``tmp_path`` with real symlinks
``snapshots/<commit>/FILE -> ../../blobs/<hash>``, the environment passed in as a
mapping (or set with ``monkeypatch`` where the code under test reads
``os.environ`` itself). Nothing is downloaded and ``huggingface_hub`` is never imported.
"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
import subprocess
import sys

import pytest

from email_to_disk.convert import speech
from email_to_disk.convert.audio import AudioConverter
from email_to_disk.convert.speech import hub_cache, state
from email_to_disk.convert.speech.base import (
    NO_MODEL,
    NO_VAD_MODEL,
    NOT_A_URL,
    model_path,
    model_reasons,
)
from email_to_disk.diag import machine
from email_to_disk.settings import PipelineSettings
from tests.fixtures import speech as fake

COMMIT = "a" * 40
OTHER = "b" * 40
MODEL_REF = "hf:ggerganov/whisper.cpp/ggml-large-v3-turbo.bin"
VAD_REF = "hf:ggml-org/whisper-vad/ggml-silero-v6.2.0.bin"


def make_repo(
    root: Path,
    org: str,
    name: str,
    files: dict[str, bytes],
    *,
    commit: str = COMMIT,
    main: str | None = COMMIT,
) -> Path:
    """One cached repository: blobs, snapshot symlinks and ``refs/main``."""
    repo = root / f"models--{org}--{name}"
    for relative, data in files.items():
        blob = repo / "blobs" / hashlib.sha256(data).hexdigest()
        blob.parent.mkdir(parents=True, exist_ok=True)
        blob.write_bytes(data)
        link = repo / "snapshots" / commit / relative
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(os.path.relpath(blob, link.parent))
    (repo / "snapshots" / commit).mkdir(parents=True, exist_ok=True)
    if main is not None:
        (repo / "refs").mkdir(exist_ok=True)
        (repo / "refs" / "main").write_text(main + "\n", encoding="utf-8")
    return repo


@pytest.fixture
def cache(tmp_path):
    root = tmp_path / "hub"
    root.mkdir()
    return root


def env_for(cache: Path) -> dict[str, str]:
    return {"HF_HUB_CACHE": str(cache)}


# ---------------------------------------------------------------------------
# Resolution
# ---------------------------------------------------------------------------


def test_a_reference_resolves_through_refs_main_to_the_snapshot_file(cache):
    """id: ADR-0006"""
    make_repo(
        cache, "ggerganov", "whisper.cpp", {"ggml-large-v3-turbo.bin": b"weights"}
    )

    path = model_path(MODEL_REF, env_for(cache))

    assert (
        path
        == cache
        / "models--ggerganov--whisper.cpp"
        / "snapshots"
        / COMMIT
        / "ggml-large-v3-turbo.bin"
    )
    assert path.read_bytes() == b"weights"
    # The name stays the file's own, not the blob's hash: it is what a transcript records.
    assert path.name == "ggml-large-v3-turbo.bin"


def test_a_file_in_a_subfolder_resolves(cache):
    """id: ADR-0006"""
    make_repo(cache, "org", "repo", {"onnx/model.bin": b"x"})

    path = model_path("hf:org/repo/onnx/model.bin", env_for(cache))

    assert path is not None and path.read_bytes() == b"x"


def test_main_decides_which_snapshot_when_there_are_two(cache):
    """id: ADR-0006"""
    make_repo(cache, "org", "repo", {"m.bin": b"old"}, commit=OTHER, main=None)
    make_repo(cache, "org", "repo", {"m.bin": b"new"}, commit=COMMIT, main=COMMIT)

    assert model_path("hf:org/repo/m.bin", env_for(cache)).read_bytes() == b"new"


def test_cache_root_precedence(tmp_path):
    """id: ADR-0006"""
    env = {
        "HF_HUB_CACHE": str(tmp_path / "a"),
        "HUGGINGFACE_HUB_CACHE": str(tmp_path / "legacy"),
        "HF_HOME": str(tmp_path / "b"),
        "XDG_CACHE_HOME": str(tmp_path / "c"),
        "HOME": str(tmp_path / "home"),
    }
    assert hub_cache.cache_root(env) == tmp_path / "a"
    del env["HF_HUB_CACHE"]
    assert hub_cache.cache_root(env) == tmp_path / "legacy"
    del env["HUGGINGFACE_HUB_CACHE"]
    assert hub_cache.cache_root(env) == tmp_path / "b" / "hub"
    del env["HF_HOME"]
    assert hub_cache.cache_root(env) == tmp_path / "c" / "huggingface" / "hub"


def test_default_root_is_under_the_home_directory(monkeypatch, tmp_path):
    """id: ADR-0006"""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    assert (
        hub_cache.cache_root({}) == tmp_path / "home" / ".cache" / "huggingface" / "hub"
    )


def test_a_tilde_in_an_environment_value_is_expanded(monkeypatch, tmp_path):
    """id: ADR-0006"""
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    assert hub_cache.cache_root({"HF_HOME": "~/hf"}) == tmp_path / "home" / "hf" / "hub"


def test_an_empty_variable_counts_as_unset(tmp_path):
    """id: ADR-0006"""
    env = {"HF_HUB_CACHE": "", "HF_HOME": str(tmp_path / "b")}
    assert hub_cache.cache_root(env) == tmp_path / "b" / "hub"


def test_the_process_environment_is_the_default(monkeypatch, cache):
    """id: ADR-0006"""
    make_repo(cache, "org", "repo", {"m.bin": b"x"})
    monkeypatch.setenv("HF_HUB_CACHE", str(cache))

    assert model_path("hf:org/repo/m.bin").read_bytes() == b"x"


# ---------------------------------------------------------------------------
# Failures: each has its own fixed reason
# ---------------------------------------------------------------------------


def located(cache, value):
    return hub_cache.locate(value, env_for(cache))


def test_a_repository_that_is_not_cached(cache):
    """id: ADR-0006"""
    result = located(cache, "hf:org/repo/m.bin")
    assert result.path is None and result.problem == hub_cache.NOT_CACHED


def test_a_repository_without_refs_main(cache):
    """id: ADR-0006"""
    make_repo(cache, "org", "repo", {"m.bin": b"x"}, main=None)
    result = located(cache, "hf:org/repo/m.bin")
    assert result.path is None and result.problem == hub_cache.NOT_IN_MAIN


def test_a_snapshot_lacking_the_file_is_not_replaced_by_another_that_has_it(cache):
    """id: ADR-0006"""
    make_repo(cache, "org", "repo", {"m.bin": b"x"}, commit=OTHER, main=None)
    make_repo(cache, "org", "repo", {"other.bin": b"y"}, commit=COMMIT, main=COMMIT)

    result = located(cache, "hf:org/repo/m.bin")

    assert result.path is None and result.problem == hub_cache.NOT_IN_MAIN
    assert model_path("hf:org/repo/m.bin", env_for(cache)) != (
        cache / "models--org--repo" / "snapshots" / OTHER / "m.bin"
    )


def test_a_refs_main_that_names_a_missing_snapshot(cache):
    """id: ADR-0006"""
    make_repo(cache, "org", "repo", {"m.bin": b"x"}, main=OTHER)
    assert located(cache, "hf:org/repo/m.bin").problem == hub_cache.NOT_IN_MAIN


@pytest.mark.parametrize("text", ["../..", "a/b", "a\\b", "..", ".", "", "x\x00y"])
def test_a_refs_main_that_is_not_one_path_component(cache, text):
    """id: ADR-0006"""
    repo = make_repo(cache, "org", "repo", {"m.bin": b"x"}, main=None)
    (repo / "refs").mkdir(exist_ok=True)
    (repo / "refs" / "main").write_text(text, encoding="utf-8")
    (cache / "secret.bin").write_bytes(b"s")

    result = located(cache, "hf:org/repo/m.bin")

    assert result.path is None and result.problem == hub_cache.NOT_IN_MAIN


def test_a_refs_main_that_is_a_directory_or_undecodable(cache):
    """id: ADR-0006"""
    repo = make_repo(cache, "org", "repo", {"m.bin": b"x"}, main=None)
    (repo / "refs" / "main").mkdir(parents=True)
    assert located(cache, "hf:org/repo/m.bin").problem == hub_cache.NOT_IN_MAIN
    (repo / "refs" / "main").rmdir()
    (repo / "refs" / "main").write_bytes(b"\xff\xfe\x00")
    assert located(cache, "hf:org/repo/m.bin").problem == hub_cache.NOT_IN_MAIN


def test_a_symlink_that_leaves_the_cache_is_refused(cache, tmp_path):
    """id: ADR-0006"""
    outside = tmp_path / "elsewhere.bin"
    outside.write_bytes(b"not from the cache")
    repo = make_repo(cache, "org", "repo", {}, main=COMMIT)
    (repo / "snapshots" / COMMIT / "m.bin").symlink_to(outside)

    result = located(cache, "hf:org/repo/m.bin")

    assert result.path is None and result.problem == hub_cache.NOT_IN_MAIN


def test_a_repository_directory_that_is_a_symlink_out_of_the_cache_is_refused(
    cache, tmp_path
):
    """id: ADR-0006"""
    (tmp_path / "other-disk").mkdir()
    real = make_repo(tmp_path / "other-disk", "org", "repo", {"m.bin": b"x"})
    (cache / "models--org--repo").symlink_to(real)

    assert located(cache, "hf:org/repo/m.bin").path is None


@pytest.mark.parametrize(
    "value",
    [
        "hf:",
        "hf:a",
        "hf:a/b",
        "hf:a/b/",
        "hf:/a/b/c",
        "hf:a//b/c",
        "hf:../x/y",
        "hf:a/../y",
        "hf:a/b/../../c",
        "hf:a/b/./c",
        "hf:a\\b/c",
        "hf:a/b/c\\d",
        "hf:a/b/c\x00",
        "hf:a/b\x00/c",
        "hf:/etc/passwd",
        "hf://a/b/c",
    ],
)
def test_malformed_references(cache, value):
    """id: ADR-0006"""
    result = located(cache, value)
    assert result.path is None and result.problem == hub_cache.MALFORMED


def test_a_dotdot_file_cannot_reach_a_neighbouring_repository(cache):
    """id: ADR-0006"""
    make_repo(cache, "org", "repo", {"m.bin": b"x"})
    make_repo(cache, "org", "secret", {"s.bin": b"secret"})
    assert (
        located(cache, "hf:org/repo/../../models--org--secret/x").problem
        == hub_cache.MALFORMED
    )


def test_nothing_in_the_resolution_imports_or_opens_the_network(cache, monkeypatch):
    """id: ADR-0006"""
    import socket

    def refuse(*args, **kwargs):
        raise AssertionError("network used")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    sys.modules.pop("huggingface_hub", None)
    make_repo(cache, "org", "repo", {"m.bin": b"x"})
    assert model_path("hf:org/repo/m.bin", env_for(cache)) is not None
    assert "huggingface_hub" not in sys.modules


# ---------------------------------------------------------------------------
# What stays as it was
# ---------------------------------------------------------------------------


def test_a_plain_path_and_a_tilde_path_are_unchanged(monkeypatch, tmp_path):
    """id: ADR-0006"""
    monkeypatch.setenv("HOME", str(tmp_path))
    assert model_path("/models/m.bin") == Path("/models/m.bin")
    assert model_path("~/models/m.bin") == tmp_path / "models" / "m.bin"
    assert model_path("   ") is None
    assert model_path("") is None
    # Only the prefix "hf:" is a reference; a relative file of that look-alike name is not.
    assert model_path("hf/models/m.bin") == Path("hf/models/m.bin")


def test_a_failed_reference_is_not_a_path_in_the_working_directory(
    monkeypatch, tmp_path, cache
):
    """If it did, a directory ``hf:org/repo/m.bin`` next to the user could pass is_file.

    id: ADR-0006
    """
    (tmp_path / "hf:org" / "repo").mkdir(parents=True)
    (tmp_path / "hf:org" / "repo" / "m.bin").write_bytes(b"decoy")
    monkeypatch.chdir(tmp_path)

    assert model_reasons_for(tmp_path, cache, model="hf:org/repo/m.bin") == [
        "extraction.asr_model: hf:org/repo/m.bin is not in the local Hugging Face cache"
        " (fetch it yourself: make speech-model SPEECH_MODELS=hf:org/repo/m.bin)"
    ]


# ---------------------------------------------------------------------------
# model_reasons
# ---------------------------------------------------------------------------


def model_reasons_for(tmp_path, cache, *, model="", vad=""):
    settings = PipelineSettings.resolve(
        config_file=None,
        env={},
        overrides={
            "output_dir": str(tmp_path),
            "extraction.asr_model": model,
            "extraction.asr_vad_model": vad,
        },
    )
    return model_reasons(settings, env_for(cache))


def test_reasons_are_empty_when_both_references_resolve(tmp_path, cache):
    """id: ADR-0006"""
    make_repo(cache, "ggerganov", "whisper.cpp", {"ggml-large-v3-turbo.bin": b"w"})
    make_repo(cache, "ggml-org", "whisper-vad", {"ggml-silero-v6.2.0.bin": b"v"})
    assert model_reasons_for(tmp_path, cache, model=MODEL_REF, vad=VAD_REF) == []


def test_reasons_for_references_that_are_not_cached_name_the_command(tmp_path, cache):
    """id: ADR-0006"""
    reasons = model_reasons_for(tmp_path, cache, model=MODEL_REF, vad=VAD_REF)

    assert reasons == [
        "extraction.asr_model: hf:ggerganov/whisper.cpp/ggml-large-v3-turbo.bin is not in the local"
        " Hugging Face cache (fetch it yourself: make speech-model SPEECH_MODELS=hf:ggerganov/whisper.cpp/ggml-large-v3-turbo.bin)",
        "extraction.asr_vad_model: hf:ggml-org/whisper-vad/ggml-silero-v6.2.0.bin is not in the local"
        " Hugging Face cache (fetch it yourself: make speech-model SPEECH_MODELS=hf:ggml-org/whisper-vad/ggml-silero-v6.2.0.bin)",
    ]
    assert str(cache) not in "".join(reasons) and str(tmp_path) not in "".join(reasons)


def test_reason_when_main_lacks_the_file(tmp_path, cache):
    """id: ADR-0006"""
    make_repo(cache, "org", "repo", {"other.bin": b"x"})
    assert model_reasons_for(tmp_path, cache, model="hf:org/repo/m.bin") == [
        "extraction.asr_model: the local Hugging Face cache has no m.bin at revision main of org/repo"
        " (fetch it yourself: make speech-model SPEECH_MODELS=hf:org/repo/m.bin)"
    ]


def test_reason_for_a_malformed_reference_is_one_fixed_string(tmp_path, cache):
    """id: ADR-0006"""
    assert model_reasons_for(tmp_path, cache, model="hf:a/b") == [
        "extraction.asr_model is not a hf:ORG/NAME/FILE reference"
    ]
    assert model_reasons_for(tmp_path, cache, model="", vad="hf:../x/y") == [
        NO_MODEL,
        "extraction.asr_vad_model is not a hf:ORG/NAME/FILE reference",
    ]


def test_a_url_is_still_refused_whatever_else_is_set(tmp_path, cache):
    """id: ADR-0006"""
    assert model_reasons_for(tmp_path, cache, model="https://x/y.bin") == [NOT_A_URL]
    assert model_reasons_for(tmp_path, cache, model=MODEL_REF, vad="hf://a/b/c") == [
        NOT_A_URL
    ]


def test_plain_paths_keep_their_reasons(tmp_path, cache):
    """id: ADR-0006"""
    assert model_reasons_for(tmp_path, cache, model="", vad="") == [NO_MODEL]
    assert model_reasons_for(
        tmp_path, cache, model=str(tmp_path / "no"), vad=str(tmp_path / "no")
    ) == [
        NO_MODEL,
        NO_VAD_MODEL,
    ]


# ---------------------------------------------------------------------------
# The command, the record and diag
# ---------------------------------------------------------------------------


def test_whisper_receives_the_resolved_paths(
    tmp_path, settings_for, monkeypatch, cache
):
    """id: ADR-0006"""
    engine = fake.install(tmp_path / "fake")
    make_repo(cache, "ggerganov", "whisper.cpp", {"ggml-large-v3-turbo.bin": b"w"})
    make_repo(cache, "ggml-org", "whisper-vad", {"ggml-silero-v6.2.0.bin": b"v"})
    monkeypatch.setenv("HF_HUB_CACHE", str(cache))
    monkeypatch.setattr(state, "which", engine.which)
    note = tmp_path / "note.opus"
    note.write_bytes(b"OggS" + b"\0" * 64)
    engine.will_say(("Guten Morgen.", 0, 1500))
    settings = settings_for(
        tmp_path,
        **{"extraction.asr_model": MODEL_REF, "extraction.asr_vad_model": VAD_REF},
    )

    result = AudioConverter().to_markdown(note, settings)

    assert result.ok, result.error_message
    (argv,) = [c for c in engine.calls("whisper-cli") if "--version" not in c]
    model = (
        cache
        / "models--ggerganov--whisper.cpp"
        / "snapshots"
        / COMMIT
        / "ggml-large-v3-turbo.bin"
    )
    vad = (
        cache
        / "models--ggml-org--whisper-vad"
        / "snapshots"
        / COMMIT
        / "ggml-silero-v6.2.0.bin"
    )
    assert argv[argv.index("-m") + 1] == str(model)
    assert argv[argv.index("-vm") + 1] == str(vad) and "--vad" in argv


def test_the_provenance_keeps_the_file_name_not_the_blob_or_a_path(
    tmp_path, settings_for, monkeypatch, cache
):
    """id: ADR-0006"""
    engine = fake.install(tmp_path / "fake")
    make_repo(cache, "ggerganov", "whisper.cpp", {"ggml-large-v3-turbo.bin": b"w"})
    make_repo(cache, "ggml-org", "whisper-vad", {"ggml-silero-v6.2.0.bin": b"v"})
    monkeypatch.setenv("HF_HUB_CACHE", str(cache))
    monkeypatch.setattr(state, "which", engine.which)
    settings = settings_for(
        tmp_path,
        **{"extraction.asr_model": MODEL_REF, "extraction.asr_vad_model": VAD_REF},
    )

    record = speech.engine_for(settings).provenance(
        settings,
        lambda argv: subprocess.CompletedProcess(
            argv, 0, b"whisper.cpp version: 1.9.5\n", b""
        ),
    )

    assert record.model == "ggml-large-v3-turbo.bin"
    assert record.vad_model == "ggml-silero-v6.2.0.bin"
    assert record.model_sha256 == hashlib.sha256(b"w").hexdigest()
    assert str(cache) not in repr(record)


def facts_for(settings_for, tmp_path, monkeypatch, cache, model, vad=""):
    from dataclasses import replace

    monkeypatch.setenv("HF_HUB_CACHE", str(cache))
    monkeypatch.setattr(state, "which", lambda name: None)
    base = settings_for(tmp_path / "archive")
    settings = replace(
        base, extraction=replace(base.extraction, asr_model=model, asr_vad_model=vad)
    )
    return {f.label: f.value for f in machine.speech_facts(settings)}


def test_diag_describes_a_cached_reference_without_a_path(
    tmp_path, settings_for, monkeypatch, cache
):
    """id: ADR-0006"""
    make_repo(cache, "ggerganov", "whisper.cpp", {"ggml-large-v3-turbo.bin": b"w" * 10})
    make_repo(cache, "ggml-org", "whisper-vad", {"ggml-silero-v6.2.0.bin": b"v"})

    shown = facts_for(settings_for, tmp_path, monkeypatch, cache, MODEL_REF, VAD_REF)

    assert (
        shown["Speech model"]
        == "ggml-large-v3-turbo.bin (10 bytes, Hugging Face cache)"
    )
    assert shown["Voice activity detection"] == "on"
    blob = " ".join(shown.values())
    assert str(cache) not in blob and COMMIT not in blob and "models--" not in blob


def test_diag_says_a_missing_reference_is_missing(
    tmp_path, settings_for, monkeypatch, cache
):
    """id: ADR-0006"""
    shown = facts_for(settings_for, tmp_path, monkeypatch, cache, MODEL_REF, VAD_REF)

    assert (
        shown["Speech model"]
        == "ggml-large-v3-turbo.bin (not in the Hugging Face cache)"
    )
    assert shown["Voice activity detection"] == "model not found"
    assert str(cache) not in " ".join(shown.values())


def test_diag_for_a_malformed_reference(tmp_path, settings_for, monkeypatch, cache):
    """id: ADR-0006"""
    shown = facts_for(settings_for, tmp_path, monkeypatch, cache, "hf:../x/y", "hf:a")

    assert shown["Speech model"] == "not a hf:ORG/NAME/FILE reference"
    assert shown["Voice activity detection"] == "model not found"


# ---------------------------------------------------------------------------
# Review findings
# ---------------------------------------------------------------------------


def test_a_repository_that_cannot_be_reached_is_not_cached_not_missing_a_file(cache):
    """A name too long for the file system never reached a repository: not "no file at main".

    id: ADR-0006
    """
    result = located(cache, "hf:org/" + "n" * 5000 + "/m.bin")
    assert result.path is None and result.problem == hub_cache.NOT_CACHED
    result = hub_cache.locate("hf:org/repo/m.bin", {"HF_HUB_CACHE": "/x\x00y"})
    assert result.path is None and result.problem == hub_cache.NOT_CACHED


def test_a_double_dash_would_alias_another_repository_directory(cache):
    """id: ADR-0006"""
    make_repo(cache, "a--b", "c", {"m.bin": b"x"})
    assert located(cache, "hf:a/b--c/m.bin").problem == hub_cache.MALFORMED
    assert located(cache, "hf:a--b/c/m.bin").problem == hub_cache.MALFORMED


@pytest.mark.parametrize(
    "value", ["hf:o/n/m\n.bin", "hf:o\n/n/m.bin", "hf:o/n\r/m.bin", "hf:o/n/m\x7f.bin"]
)
def test_a_control_character_is_malformed_and_never_reaches_a_reason(cache, value):
    """id: ADR-0006"""
    result = located(cache, value)
    assert result.problem == hub_cache.MALFORMED
    assert "\n" not in hub_cache.reason(result, "extraction.asr_model")


@pytest.mark.parametrize("text", ["../x", "a/b", "a\\b", "..", ".", "", "x\x00y", " "])
def test_the_commit_read_from_refs_main_is_checked_on_its_own(cache, text):
    """id: ADR-0006"""
    repo = make_repo(cache, "org", "repo", {}, main=None)
    (repo / "refs").mkdir(exist_ok=True)
    (repo / "refs" / "main").write_text(text, encoding="utf-8")
    assert hub_cache._commit(repo) == ""
    (repo / "refs" / "main").write_text(COMMIT + "\n", encoding="utf-8")
    assert hub_cache._commit(repo) == COMMIT


def test_the_suite_does_not_read_the_developers_hub_cache(tmp_path):
    """id: ADR-0006"""
    root = hub_cache.cache_root()
    assert root is not None and os.environ.get("HF_HUB_CACHE")
    assert os.path.realpath(root).startswith(
        os.path.realpath(os.environ["HF_HUB_CACHE"])
    )
    assert not any(root.iterdir()) if root.exists() else True


def test_diag_and_reasons_agree_that_a_scheme_is_a_url(
    tmp_path, settings_for, monkeypatch, cache
):
    """id: ADR-0006"""
    shown = facts_for(settings_for, tmp_path, monkeypatch, cache, "hf://o/n/m", "")
    assert shown["Speech model"] == NOT_A_URL


# ---------------------------------------------------------------------------
# The cache-wide blob store (hub 2.x, seen on the owner's machine)
# ---------------------------------------------------------------------------


def shared_blob_repo(cache: Path, target: Path) -> Path:
    """A repository whose snapshot file links to ``target`` instead of its own ``blobs/``."""
    repo = cache / "models--ggerganov--whisper.cpp"
    snapshot = repo / "snapshots" / COMMIT
    snapshot.mkdir(parents=True)
    (repo / "refs").mkdir()
    (repo / "refs" / "main").write_text(COMMIT, encoding="utf-8")
    (snapshot / "ggml-large-v3-turbo.bin").symlink_to(target)
    return snapshot / "ggml-large-v3-turbo.bin"


def test_a_snapshot_file_may_link_into_the_blob_store_the_whole_cache_shares(cache):
    """``hf download`` 2.x wrote ``<cache>/blobs/5a/<sha256>``, not ``<repository>/blobs/…``.

    id: ADR-0006
    """
    blob = cache / "blobs" / "5a" / ("5a" + "0" * 62)
    blob.parent.mkdir(parents=True)
    blob.write_bytes(b"weights")
    file = shared_blob_repo(cache, blob)

    located = hub_cache.locate(MODEL_REF, env_for(cache))

    assert located.problem == ""
    assert located.path == file
    assert model_path(MODEL_REF, env_for(cache)).read_bytes() == b"weights"


def test_a_snapshot_file_may_not_link_elsewhere_in_the_cache_or_outside_it(
    cache, tmp_path
):
    """id: ADR-0006"""
    other = cache / "models--someone--else" / "blobs" / "b"
    other.parent.mkdir(parents=True)
    other.write_bytes(b"other")
    shared_blob_repo(cache, other)

    assert hub_cache.locate(MODEL_REF, env_for(cache)).problem == hub_cache.NOT_IN_MAIN

    outside = tmp_path / "outside.bin"
    outside.write_bytes(b"x")
    (
        cache
        / "models--ggerganov--whisper.cpp"
        / "snapshots"
        / COMMIT
        / "ggml-large-v3-turbo.bin"
    ).unlink()
    (
        cache
        / "models--ggerganov--whisper.cpp"
        / "snapshots"
        / COMMIT
        / "ggml-large-v3-turbo.bin"
    ).symlink_to(outside)

    assert hub_cache.locate(MODEL_REF, env_for(cache)).problem == hub_cache.NOT_IN_MAIN
