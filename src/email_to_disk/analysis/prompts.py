"""Prompts as files, with the substitutions that keep them in sync with code.

Why they left Python. The structured analyzer's prompt reached its working form
over twelve recorded ``--explain`` iterations, and every one of them meant
editing a triple-quoted f-string whose body is JSON - so every brace in the
example had to be doubled, and a stray single brace was a runtime error rather
than a bad prompt. Iterating on a prompt should not be a Python edit.

``string.Template`` rather than ``str.format`` for exactly that reason: it gives
``$name`` meaning and leaves ``{`` alone, so the JSON example in the file is
written the way it will be read. A literal ``$`` would need doubling, and
``load_prompt`` says so when it meets one it cannot resolve.

What did NOT change is the property that made the old f-string worth keeping:
the kind vocabulary and the capacity limits are still substituted from
``EVENT_KIND_DEFINITIONS``, ``MAX_EVENTS`` and ``MAX_ACTION_ITEMS`` rather than
typed into the file, so a kind added or reworded in the schema still reaches the
prompt automatically and the two cannot drift apart.

``prompt_dir`` lets a variant be tried without touching the repo, which is the
other half of what those twelve iterations needed.
"""

from __future__ import annotations

import hashlib
from functools import lru_cache
from pathlib import Path
from string import Template

from email_to_disk.analysis.schema import (
    MAX_ACTION_ITEMS,
    MAX_EVENTS,
    event_kind_vocabulary_lines,
)

#: Prompts shipped with the package.
BUILTIN_PROMPT_DIR = Path(__file__).parent.parent / "prompts"

PROMPT_SUFFIX = ".md"


class PromptNotFound(FileNotFoundError):
    """Raised when a named prompt exists in neither the override nor the package."""


class PromptPlaceholderError(ValueError):
    """Raised when a prompt file names a substitution this code does not provide."""


def substitutions() -> dict[str, str]:
    """The values every prompt may reference, all derived from the schema."""
    return {
        "kind_vocabulary": "\n".join(
            f"   - {line}" for line in event_kind_vocabulary_lines()
        ),
        "max_events": str(MAX_EVENTS),
        "max_action_items": str(MAX_ACTION_ITEMS),
    }


def prompt_path(name: str, prompt_dir: str | Path | None = None) -> Path:
    """Where ``name`` is read from: the override directory wins over the package."""
    filename = f"{name}{PROMPT_SUFFIX}"
    if prompt_dir:
        override = Path(prompt_dir).expanduser() / filename
        if override.is_file():
            return override
    builtin = BUILTIN_PROMPT_DIR / filename
    if builtin.is_file():
        return builtin
    raise PromptNotFound(
        f"No prompt named '{name}' in {prompt_dir or '(no override set)'} "
        f"or in {BUILTIN_PROMPT_DIR}."
    )


def render(text: str, *, source: str = "<string>") -> str:
    """Substitute the schema-derived values into a prompt body."""
    try:
        return Template(text).substitute(substitutions())
    except KeyError as e:
        raise PromptPlaceholderError(
            f"{source} refers to ${{{e.args[0]}}}, which this version of the pipeline "
            f"does not provide. Known: {', '.join(sorted(substitutions()))}."
        ) from e
    except ValueError as e:
        # Template raises this for a bare '$' that starts nothing resolvable.
        raise PromptPlaceholderError(
            f"{source} contains a '$' that is not a placeholder ({e}). Write a "
            f"literal dollar sign as '$$'."
        ) from e


@lru_cache(maxsize=32)
def load_prompt(name: str, prompt_dir: str | None = None) -> str:
    """The rendered text of a named prompt. Cached; call ``reload`` after editing."""
    path = prompt_path(name, prompt_dir)
    return render(path.read_text(encoding="utf-8"), source=str(path))


def prompt_id(text: str) -> str:
    """A short, stable digest of a rendered prompt.

    Stored in ``analysis.json`` so a run can tell which messages were analysed
    under which prompt - the thing that turns "the prompt changed, re-run all
    434 messages" into "re-run the ones that are stale".
    """
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def reload() -> None:
    """Drop the cache, so an edited prompt file is picked up in-process."""
    load_prompt.cache_clear()
