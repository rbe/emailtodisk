"""``hf:ORG/NAME/FILE``: a model named by repository and file, read from the local hub cache.

The pipeline never downloads a model. A reference is looked up the way the hub
library resolves revision ``main`` from its cache - ``refs/main`` names a
commit, the commit's snapshot holds the file - with plain path reads: no
socket, no ``huggingface_hub``. A reference that is not cached is a failure
whose reason names the command the operator runs himself.

Nothing here raises. Every failure is a ``problem`` and a fixed reason.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import os
from pathlib import Path
import unicodedata

__all__ = [
    "MALFORMED",
    "NOT_CACHED",
    "NOT_IN_MAIN",
    "PREFIX",
    "Located",
    "cache_root",
    "is_reference",
    "locate",
    "reason",
]

PREFIX = "hf:"

#: The ``problem`` of a failed lookup: one per condition, each with its own reason.
MALFORMED = "malformed"
NOT_CACHED = "not-cached"
NOT_IN_MAIN = "not-in-main"

#: ``refs/main`` is one short commit id; anything longer is not read.
_REF_LIMIT = 256


@dataclass(frozen=True)
class Located:
    """``path`` is the snapshot file (a symlink into a ``blobs`` folder, not followed), or None with a ``problem``."""

    path: Path | None = None
    problem: str = ""
    org: str = ""
    name: str = ""
    file: str = ""


def is_reference(value: str) -> bool:
    return value.strip().startswith(PREFIX)


def cache_root(env: Mapping[str, str] | None = None) -> Path | None:
    """The hub cache directory, as the hub library picks it; None when ``~`` cannot be expanded.

    ``HF_HUB_CACHE``, then the legacy ``HUGGINGFACE_HUB_CACHE``, then
    ``HF_HOME``/hub, then ``XDG_CACHE_HOME``/huggingface/hub, then
    ``~/.cache/huggingface/hub``. A leading ``~`` is expanded; a relative
    value stays relative to the working directory, as it does in the library.
    Where this differs from the library: a value is stripped and an empty or
    blank one counts as unset (the library would take "" as a working-directory
    path); ``$VAR`` is not expanded; ``refs/main`` is stripped; and a missing
    ``refs/main`` is a failure, where the library would look for a literal
    ``snapshots/main`` folder. No other snapshot is ever tried.
    """
    env = os.environ if env is None else env

    def given(key: str) -> str:
        return env.get(key, "").strip()

    try:
        if given("HF_HUB_CACHE"):
            return Path(given("HF_HUB_CACHE")).expanduser()
        if given("HUGGINGFACE_HUB_CACHE"):
            return Path(given("HUGGINGFACE_HUB_CACHE")).expanduser()
        if given("HF_HOME"):
            return Path(given("HF_HOME")).expanduser() / "hub"
        if given("XDG_CACHE_HOME"):
            return Path(given("XDG_CACHE_HOME")).expanduser() / "huggingface" / "hub"
        return Path("~/.cache/huggingface/hub").expanduser()
    except (RuntimeError, ValueError):
        return None


def _part_ok(part: str) -> bool:
    return (
        bool(part)
        and part not in {".", ".."}
        and "\\" not in part
        and not any(unicodedata.category(char) == "Cc" for char in part)
    )


def _parse(value: str) -> tuple[str, str, str] | None:
    text = value.strip()
    if not text.startswith(PREFIX):
        return None
    parts = text[len(PREFIX) :].split("/")
    if len(parts) < 3 or not all(_part_ok(part) for part in parts):
        return None
    # "--" separates ORG from NAME in the folder name, and the hub forbids it in a repo id.
    if "--" in parts[0] or "--" in parts[1]:
        return None
    return parts[0], parts[1], "/".join(parts[2:])


def _inside(path: Path, folder: Path) -> bool:
    return path == folder or folder in path.parents


def _commit(repo: Path) -> str:
    """The commit ``refs/main`` names, or "" when it is missing or is not one path component."""
    try:
        with open(repo / "refs" / "main", "rb") as handle:
            text = handle.read(_REF_LIMIT).decode("utf-8").strip()
    except (OSError, UnicodeDecodeError, ValueError):
        return ""
    return text if _part_ok(text) and "/" not in text else ""


def locate(value: str, env: Mapping[str, str] | None = None) -> Located:
    """Resolve ``hf:ORG/NAME/FILE`` against the local cache. Never raises, never fetches."""
    parsed = _parse(value)
    if parsed is None:
        return Located(problem=MALFORMED)
    org, name, file = parsed
    root = cache_root(env)
    # Until a repository directory is found, every failure is "not cached".
    if root is None:
        return Located(problem=NOT_CACHED, org=org, name=name, file=file)
    try:
        repo = root / f"models--{org}--{name}"
        root_real = root.resolve()
        repo_real = repo.resolve()
        if not repo.is_dir() or not _inside(repo_real, root_real):
            return Located(problem=NOT_CACHED, org=org, name=name, file=file)
    except (OSError, RuntimeError, ValueError):
        return Located(problem=NOT_CACHED, org=org, name=name, file=file)
    try:
        commit = _commit(repo)
        candidate = repo / "snapshots" / commit / file
        if not commit or not candidate.is_file():
            return Located(problem=NOT_IN_MAIN, org=org, name=name, file=file)
        real = candidate.resolve(strict=True)
        # The library keeps blobs in the repository's own folder, or (2.x, as
        # `hf download` wrote them) in one store the whole cache shares.
        homes = (repo_real / "blobs", repo_real / "snapshots", root_real / "blobs")
        if not any(_inside(real, home) for home in homes):
            return Located(problem=NOT_IN_MAIN, org=org, name=name, file=file)
        return Located(path=candidate, org=org, name=name, file=file)
    except (OSError, RuntimeError, ValueError):
        return Located(problem=NOT_IN_MAIN, org=org, name=name, file=file)


def reason(located: Located, setting: str) -> str:
    """The fixed reason for a failed lookup of ``setting``; the operator's own reference, never a path."""
    return _reason(located.problem, setting, located.org, located.name, located.file)


def _reason(problem: str, setting: str, org: str, name: str, file: str) -> str:
    fetch = f"fetch it yourself: make speech-model SPEECH_MODELS=hf:{org}/{name}/{file}"
    if problem == NOT_CACHED:
        return f"{setting}: hf:{org}/{name}/{file} is not in the local Hugging Face cache ({fetch})"
    if problem == NOT_IN_MAIN:
        return (
            f"{setting}: the local Hugging Face cache has no {file} at revision main"
            f" of {org}/{name} ({fetch})"
        )
    return f"{setting} is not a hf:ORG/NAME/FILE reference"
