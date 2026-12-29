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
the kind vocabulary and the capacity limits are still substituted, from
``event_kinds.md``, ``MAX_EVENTS`` and ``MAX_ACTION_ITEMS``, rather than typed
into the prompt. ``schema.py`` reads the same file, and a kind without a
definition there is refused, so the prompt and the schema cannot drift apart.

``prompt_dir`` lets a variant be tried without touching the repo, which is the
other half of what those twelve iterations needed.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from functools import lru_cache
from pathlib import Path
from string import Template
from typing import TYPE_CHECKING

from email_to_disk.analysis import extraction_schema as _extraction_schema
from email_to_disk.analysis.event_kind_text import EVENT_KINDS, parse_event_kinds
from email_to_disk.analysis.schema import MAX_ACTION_ITEMS, MAX_EVENTS, EventKind
from email_to_disk.llm.capabilities import ANTHROPIC, OLLAMA, OPENAI_COMPAT
from email_to_disk.settings import AnalysisSettings, LLMSettings

if TYPE_CHECKING:
    from email_to_disk.settings import PipelineSettings

#: Prompts shipped with the package.
BUILTIN_PROMPT_DIR = Path(__file__).parent.parent / "prompts"

PROMPT_SUFFIX = ".md"


class PromptNotFound(FileNotFoundError):
    """Raised when a named prompt exists in neither the override nor the package."""


class PromptPlaceholderError(ValueError):
    """Raised when a prompt file names a substitution this code does not provide."""


#: A rule both analyzer prompts state, kept in one file so they cannot state it
#: differently. It is a prompt, so it lives in ``prompts/`` like every other
#: prompt (feature 21) rather than as a Python string - and it is a *fragment*,
#: substituted into the two system prompts rather than sent on its own.
SHARED_LANGUAGE_RULE = "shared_language_rule"

#: The background block a chat burst or a quoted history carries, with its rule.
EARLIER_CONTEXT = "earlier_context"


def kind_vocabulary(prompt_dir: str | None = None) -> str:
    """The event kinds as the list the system prompts show, one line each."""
    text, source = load_template(EVENT_KINDS, prompt_dir)
    definitions = parse_event_kinds(
        text, [kind.value for kind in EventKind], source=source
    )
    return "\n".join(
        f"   - {kind}: {definition}" for kind, definition in definitions.items()
    )


def substitutions(prompt_dir: str | None = None) -> dict[str, str]:
    """Values every prompt may reference, derived from the schema and shared files.

    Call-specific values are merged over these by ``render``; a caller may
    therefore add placeholders but never has to repeat these.

    ``language_rule`` is a *file*, not a constant here, for the reason
    feature 8
    exists: the two analyzers each stated the source-language rule in their own
    words, and one of them then lost it entirely in a prompt rewrite while the
    other kept it. Sharing the wording is what that page asked for; sharing the
    *text* is stronger, because two files cannot drift when there is one file.
    It honours ``prompt_dir`` like any other prompt, so a variant can be tried
    without touching the repo.
    """
    rule, _source = load_template(SHARED_LANGUAGE_RULE, prompt_dir)
    return {
        "kind_vocabulary": kind_vocabulary(prompt_dir),
        "max_events": str(MAX_EVENTS),
        "max_action_items": str(MAX_ACTION_ITEMS),
        "language_rule": rule.strip(),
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


def render(
    text: str,
    *,
    source: str = "<string>",
    prompt_dir: str | None = None,
    **values: object,
) -> str:
    """Substitute the schema-derived values, plus any given here, into a body.

    Substitution is one pass over the *template*: a value containing ``$`` is
    inserted verbatim and never rescanned, which is what makes it safe to pass
    message text through here.
    """
    merged = {**substitutions(prompt_dir), **values}
    try:
        return Template(text).substitute(merged)
    except KeyError as e:
        raise PromptPlaceholderError(
            f"{source} refers to ${{{e.args[0]}}}, which the caller did not provide. "
            f"Known here: {', '.join(sorted(merged))}."
        ) from e
    except ValueError as e:
        # Template raises this for a bare '$' that starts nothing resolvable.
        raise PromptPlaceholderError(
            f"{source} contains a '$' that is not a placeholder ({e}). Write a "
            f"literal dollar sign as '$$'."
        ) from e


@lru_cache(maxsize=32)
def load_template(name: str, prompt_dir: str | None = None) -> tuple[str, str]:
    """``(raw_text, source_path)`` for a named prompt. Cached; ``reload`` clears it.

    Raw rather than rendered, because prompts that take per-call values (a
    message body, a language pair) cannot be rendered once and reused.
    """
    path = prompt_path(name, prompt_dir)
    return path.read_text(encoding="utf-8"), str(path)


def render_prompt(name: str, prompt_dir: str | None = None, **values: object) -> str:
    """Load a named prompt and substitute the schema values plus ``values``."""
    text, source = load_template(name, prompt_dir)
    return render(text, source=source, prompt_dir=prompt_dir, **values)


def load_prompt(name: str, prompt_dir: str | None = None) -> str:
    """A named prompt that needs no per-call values (e.g. a system prompt)."""
    return render_prompt(name, prompt_dir)


@lru_cache(maxsize=1)
def extraction_schema_id() -> str:
    """A short digest of the JSON schema the model is constrained to emit.

    Serialised in declaration order rather than sorted, because under
    constrained decoding the order of properties is the order of emission: the
    schema is digested as it will be sent, not as a set of key-value pairs.
    """
    serialized = json.dumps(
        _extraction_schema.EXTRACTION_JSON_SCHEMA,
        sort_keys=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()[:12]


#: Templates that shape the question beyond the system prompt. The extraction
#: template is the one that carries the *body*, the BEGIN/END markers rule 1
#: restricts extraction to, and any instruction attached to them - so editing it
#: changes what is asked as surely as editing a rule does.
_QUESTION_TEMPLATES = ("structured_extraction",)


def template_id(prompt_dir: str | None = None) -> str:
    """A digest of the templates that shape the question, before substitution.

    Feature 7 specified a fingerprint over "the template *before* substitution,
    the variable names, and the JSON schema". The schema half was missed and
    became bug 46; the template half was
    missed too and became bug 55, found when
    moving a chat's carried context outside the extraction markers changed what
    the model is asked and the benchmark reported "nothing in the stamp
    differs".

    Before substitution on purpose: the resolved prompt differs per message and
    so answers nothing, and hashing the file's bytes would make a whitespace
    edit invalidate an archive.
    """
    parts = [load_template(name, prompt_dir)[0].strip() for name in _QUESTION_TEMPLATES]
    return hashlib.sha256("\n\x00\n".join(parts).encode("utf-8")).hexdigest()[:12]


# ---------------------------------------------------------------------------
# The earlier-context section
#
# ``structured_extraction.md`` names this section as a bare ``${context}``, so
# ``template_id`` sees a placeholder and nothing of what fills it. The wrapper is
# ``earlier_context.md``, and ``context_instruction_id`` digests it (audit A5).
# ---------------------------------------------------------------------------

#: Stands in for a unit's carried text when the wrapper is digested. The
#: instruction is what the fingerprint is about; hashing a real body would give
#: every chat unit its own hash and answer nothing.
_CONTEXT_SENTINEL = "<earlier-context>"


def wrap_earlier_context(context: str, prompt_dir: str | None = None) -> str:
    """Background, stated as background. Empty when the document carries none."""
    if not context.strip():
        return ""
    wrapped = render_prompt(EARLIER_CONTEXT, prompt_dir, context=context)
    return f"\n{wrapped.rstrip()}\n"


def context_instruction_id(prompt_dir: str | None = None) -> str:
    """A digest of the wrapping instruction, over a sentinel body."""
    wrapped = wrap_earlier_context(_CONTEXT_SENTINEL, prompt_dir)
    return hashlib.sha256(wrapped.encode("utf-8")).hexdigest()[:12]


#: Settings that decide what the model is asked, in the order they are digested.
#: The first four set the chunk count - one chunk sees the document, four see
#: four disjoint windows with the schema's caps applying to each - and the rest
#: decide what the model may emit into it.
_QUESTION_SETTINGS = (
    ("llm", "num_ctx"),
    ("analysis", "prompt_overhead_tokens"),
    ("analysis", "response_reserve_tokens"),
    ("analysis", "chunk_overlap_tokens"),
    ("llm", "enable_thinking"),
    ("llm", "temperature"),
    ("llm", "num_predict"),
    ("llm", "provider"),
)


def question_settings_id(settings: "PipelineSettings | None" = None) -> str:
    """A digest of the run settings that change what comes back.

    ``None`` means the dataclass defaults rather than "omit this ingredient":
    a caller that cannot reach a settings object must still produce a complete
    fingerprint, or the hash it writes is not comparable with the one the
    pipeline stores.
    """
    sections = {
        "llm": settings.llm if settings is not None else LLMSettings(),
        "analysis": settings.analysis if settings is not None else AnalysisSettings(),
    }
    values = {
        (section, name): getattr(sections[section], name)
        for section, name in _QUESTION_SETTINGS
    }
    values["llm", "provider"] = _digested_provider(sections["llm"])
    lines = [f"{section}.{name}={value}" for (section, name), value in values.items()]
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()[:12]


def _digested_provider(llm: LLMSettings) -> str:
    """The provider under the name that the digest has always used for it.

    The AI service calls one kind of server ``openai-compat``, local or hosted.
    Before it, corpus called them ``omlx`` and ``openai``. The question is the
    same, so an archive summarized then is not stale now. An empty provider,
    where nobody asked the service, keeps the old default.
    """
    if llm.provider == OPENAI_COMPAT:
        return "openai" if llm.allow_remote_providers else "omlx"
    return llm.provider or OLLAMA


def prompt_ids_of_any_model(
    text: str, prompt_dir: str | None = None, *, settings: "PipelineSettings"
) -> frozenset[str]:
    """`prompt_id` for each kind of model that can have answered this question.

    For a reader that calls no model, such as the index: it wants to know
    whether an analysis comes from the prompt of today, whoever answered.
    """
    kinds = (
        {"provider": OLLAMA, "allow_remote_providers": False},
        {"provider": OPENAI_COMPAT, "allow_remote_providers": False},
        {"provider": OPENAI_COMPAT, "allow_remote_providers": True},
        {"provider": ANTHROPIC, "allow_remote_providers": True},
    )
    return frozenset(
        prompt_id(
            text,
            prompt_dir,
            settings=replace(settings, llm=replace(settings.llm, **kind)),
        )
        for kind in kinds
    )


def prompt_id(
    text: str,
    prompt_dir: str | None = None,
    *,
    settings: "PipelineSettings | None" = None,
) -> str:
    """A short, stable digest of the whole question a message is asked.

    Stored in ``analysis.json`` so a run can tell which messages were analysed
    under which question - the thing that turns "the prompt changed, re-run all
    434 messages" into "re-run the ones that are stale".

    Five ingredients, because the question turned out to have five parts:

    - ``extraction_schema_id()`` - what the model may emit. Missing it was
      bug 46: adding a field, changing a ``maxItems`` or loosening a
      ``required`` asks for something different while leaving the hash
      identical. ``SCHEMA_VERSION`` does not cover this; it governs migration
      of stored files, not re-analysis.
    - ``template_id(prompt_dir)`` - the extraction template before
      substitution. Missing it was bug 55, the same bug one file over.
    - ``context_instruction_id(prompt_dir)`` - what fills the template's ``${context}``
      placeholder. The template is hashed *before* substitution, so the
      instruction attached to a carried block was invisible: inverting "Extract
      NOTHING from it" to its opposite left the digest byte-identical (audit
      A5).
    - ``question_settings_id(settings)`` - the four chunking inputs and the
      decoding switches. Chunk count is not cosmetic (one chunk sees the
      document, four see four windows, and the schema's caps apply to each),
      and ``enable_thinking`` changes what the model extracts, yet none of them sat on any staleness axis at all, because
      ``--redo-changed-model`` compares the model *name* (audit A6).
    - ``text`` - the rendered system prompt the caller passes in.

    All five are combined here rather than at the call sites, and that is the
    one lesson every fix above shares: each was a forgotten ingredient, and an
    ingredient that must be remembered at four call sites will be forgotten
    again. ``settings`` is keyword-only so the older two-argument form keeps
    working, and defaults to the dataclass defaults rather than to *nothing*,
    so a caller without a settings object still produces a comparable hash.

    Deliberately over-broad: a unit whose question did not use the changed
    template still has its analysis marked stale when that template changes,
    and a ``num_predict`` raised for headroom marks the archive stale though
    the question is arguably the same. Over-broad costs a re-run; under-broad
    tells the archive a stale analysis is current, and this codebase has
    already paid for that three times.
    """
    parts = (
        extraction_schema_id(),
        template_id(prompt_dir),
        context_instruction_id(prompt_dir),
        question_settings_id(settings),
        text,
    )
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()[:12]


def reload() -> None:
    """Drop the caches, so an edited prompt file is picked up in-process."""
    load_template.cache_clear()
    extraction_schema_id.cache_clear()
