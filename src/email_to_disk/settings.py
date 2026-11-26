"""Frozen, layered settings for the email-to-disk pipeline.

Replaces the ad-hoc dict and the long positional argument lists that used
to be threaded through every pipeline stage.

Resolution order (later layers win):

    built-in dataclass defaults -> config.json -> environment variables
    -> explicit CLI overrides

``PipelineSettings.resolve()`` accepts the config file path, the
environment mapping, and the overrides mapping as parameters (instead of
reaching for ``os.environ`` / a hardcoded path directly) so it can be unit
tested without touching the real environment or filesystem.

config.json shapes
-------------------
Two shapes are accepted and may both be present in the same file:

- The legacy flat keys already in use today: ``IMAP_SERVER``, ``USERNAME``,
  ``FOLDER``, ``OUTPUT_DIR``, ``TARGET_LANGUAGE`` (plus ``PASSWORD``, which
  is handled by ``email_to_disk.secrets`` and never surfaces here).
- A newer nested shape that mirrors the dataclasses below, e.g.
  ``{"imap": {"server": ...}, "llm": {...}, "extraction": {...},
  "translation": {...}, "output_dir": ...}``.

When a value is present in both shapes, the **flat legacy key wins** -
this keeps an existing config.json behaving exactly as it does today even
after nested sections are introduced for new fields.

CLI overrides
-------------
An override must only win when the user actually passed the flag.
Argparse arguments feeding into ``overrides`` must therefore use
``default=None``; ``resolve()`` (and ``build_overrides``) drop ``None``
values before merging, so an unset flag never clobbers a config.json or
environment value.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
import json
import os
import re
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from email_to_disk.archive import layout
from email_to_disk.archive.time_frame import DEFAULT_TIME_ZONE, load_zone

DEFAULT_CONFIG_FILE = Path("config.json")


def parse_token_count(value: Any, *, name: str = "value") -> int:
    """Parse a token count that may use the conventional ``k``/``m`` shorthand.

    ``"16k"`` is 16384, not 16000: context windows are powers of two and that
    is how model cards and the Ollama library label them, so the multiplier is
    1024. Plain ints and numeric strings pass through unchanged, which keeps
    ``"num_ctx": 32768`` working alongside ``"num_ctx": "32k"``.
    """
    if isinstance(value, bool):  # bool is an int subclass; never a token count
        raise ValueError(f"{name}: expected a token count, got a boolean")
    if isinstance(value, int):
        return value

    text = str(value).strip().lower().replace("_", "")
    multiplier = 1
    if text.endswith("k"):
        multiplier, text = 1024, text[:-1]
    elif text.endswith("m"):
        multiplier, text = 1024 * 1024, text[:-1]

    try:
        number = float(text)
    except ValueError:
        raise ValueError(
            f"{name}: cannot read {value!r} as a token count. Use a number "
            f"(32768) or the k/m shorthand ('32k', '256k')."
        ) from None

    result = int(number * multiplier)
    if result <= 0:
        raise ValueError(f"{name}: token count must be positive, got {value!r}")
    return result


def parse_temperature(value: Any, *, name: str = "value") -> float:
    """Parse a sampling temperature; must be non-negative."""
    if isinstance(value, bool):
        raise ValueError(f"{name}: expected a number, got a boolean")
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name}: cannot read {value!r} as a number") from None
    if result < 0:
        raise ValueError(f"{name}: temperature must be >= 0, got {value!r}")
    return result


def parse_top_p(value: Any, *, name: str = "value") -> float:
    """Parse a nucleus-sampling cutoff; must be within [0, 1]."""
    if isinstance(value, bool):
        raise ValueError(f"{name}: expected a number, got a boolean")
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name}: cannot read {value!r} as a number") from None
    if not (0 <= result <= 1):
        raise ValueError(f"{name}: top_p must be between 0 and 1, got {value!r}")
    return result


def parse_top_k(value: Any, *, name: str = "value") -> int:
    """Parse a top-k cutoff; must be non-negative (0 disables top-k filtering)."""
    if isinstance(value, bool):
        raise ValueError(f"{name}: expected an integer, got a boolean")
    try:
        result = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name}: cannot read {value!r} as an integer") from None
    if result < 0:
        raise ValueError(f"{name}: top_k must be >= 0, got {value!r}")
    return result


def parse_worker_count(value: Any, *, name: str = "value") -> int:
    """Parse a worker count. ``"auto"`` picks one from the CPU count; minimum 1.

    ``auto`` is capped well below the core count on purpose. Each worker can
    hold a rasterised PDF page and run a Tesseract process, so the limit that
    bites first is memory and external-process pressure, not cores - and this
    pipeline is expected to run on a laptop while its owner uses it.
    """
    if isinstance(value, bool):
        raise ValueError(f"{name}: expected an integer or 'auto', got a boolean")
    if isinstance(value, str) and value.strip().lower() == "auto":
        return max(1, min(4, (os.cpu_count() or 1) // 2))
    try:
        result = int(value)
    except (TypeError, ValueError):
        raise ValueError(
            f"{name}: cannot read {value!r} as a worker count. Use a positive "
            f"integer or 'auto'."
        ) from None
    if result < 1:
        raise ValueError(f"{name}: worker count must be >= 1, got {value!r}")
    return result


def parse_seed(value: Any, *, name: str = "value") -> int | None:
    """Parse a sampling seed. ``None`` means "let Ollama choose"; any other value must be an int."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError(f"{name}: expected an integer or null, got a boolean")
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name}: cannot read {value!r} as an integer") from None


def _asr_engine(value: Any) -> str:
    """A non-empty engine name. Whether an engine of that name exists is checked
    where a run starts (``convert.driver``): importing the engines from here
    would load the whole ``convert`` package for every command, and in a circle.
    """
    name = str(value or "").strip()
    if not name:
        raise ValueError(
            "extraction.asr_engine: must name a speech engine, e.g. whisper.cpp"
        )
    return name


def _asr_lang(value: Any) -> str:
    code = str(value or "").strip().lower()
    if not re.fullmatch(r"auto|[a-z]{2,3}", code):
        raise ValueError(
            f"extraction.asr_lang: expected 'auto' or a 2-3 letter language code"
            f" such as 'de', got {value!r}"
        )
    return code


def parse_int(
    value: Any,
    *,
    name: str = "value",
    minimum: int | None = None,
    maximum: int | None = None,
    allow_none: bool = False,
) -> int | None:
    """An integer, optionally bounded. ``bool`` is refused: it is an int subclass."""
    if value is None:
        if allow_none:
            return None
        raise ValueError(f"{name}: expected an integer, got null")
    if isinstance(value, bool):
        raise ValueError(f"{name}: expected an integer, got a boolean")
    try:
        result = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{name}: cannot read {value!r} as an integer") from None
    if minimum is not None and result < minimum:
        raise ValueError(f"{name}: must be >= {minimum}, got {value!r}")
    if maximum is not None and result > maximum:
        raise ValueError(f"{name}: must be <= {maximum}, got {value!r}")
    return result


@dataclass(frozen=True)
class ImapSettings:
    server: str = ""
    username: str = ""
    use_ssl: bool = True
    port: int | None = None
    #: A name for this account, used for its directory under ``output_dir``
    #: (``PipelineSettings.tree_for``). Empty means "derive one from the
    #: username", so an account needs no extra configuration to be exported
    #: alongside another. Changing it renames that directory, so
    #: ``import-imap`` refuses until ``corpus nest-mail`` has moved the tree.
    #: It is also the remedy when the derived name is one another import files
    #: under (``layout.RESERVED``), which resolving the settings refuses.
    label: str = ""
    #: Mailboxes to export, in order. Empty means none. INBOX is not inserted;
    #: name it here if you want it. ``FOLDER`` / ``imap.folder`` in config still
    #: count as names in this list.
    folders: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "folders", _named_folders(self.folders))

    @property
    def name(self) -> str:
        """What this account is called on disk and in output."""
        return self.label or self.username or self.server or "account"


@dataclass(frozen=True)
class LLMSettings:
    provider: str = "ollama"
    model: str = "gemma4:12b"
    host: str = "http://localhost:11434"
    num_ctx: int = 16384
    timeout: int = 600
    max_retries: int = 3
    # Privacy gate (see email_to_disk.llm.factory). True only for one
    # invocation, set by ``--remote PROVIDER``. Not a config.json value and
    # not an environment variable: a sticky setting is how correspondence
    # leaves the machine by accident. Feature 35.
    allow_remote_providers: bool = False
    # Print a one-line summary of every request: the calling method (and, for
    # the structured ladder, which tier) plus every non-content field. Message
    # bodies are reduced to character counts - see llm/debug.py for why.
    debug_payloads: bool = False
    # Let the model deliberate before answering. Measured on oMLX with xgrammar
    # enforcing the schema: the same message, same grammar, yielded 1 event with
    # thinking off and 3 with it on - the two it dropped were real facts.
    #
    # What it costs is *not* what the token count outside a grammar suggests.
    # Re-measured on Qwen3.5-9B-4bit with the extraction schema in force: 705
    # completion tokens in 41.1s with thinking on against 782 in 46.6s with it
    # off, three events extracted either way. Unconstrained, the same model
    # spent 3202 tokens and 160s deliberating over a two-sentence answer. The
    # grammar leaves no room to deliberate in, so an earlier "about 47% more
    # tokens" does not reproduce under it - both figures are single messages,
    # and the point is that the cost has to be measured with the grammar on.
    #
    # Default False because it is only safe where a grammar is genuinely
    # enforced. Ollama routes deliberation into a separate "thinking" field and
    # leaves "response" empty (bug 40), so it must stay off there; and on any
    # server that accepts a schema without applying it, thinking runs to the
    # token cap in prose. Turn it on when `budget` and a schema probe say the
    # grammar is real.
    enable_thinking: bool = False

    # Sampling. The pipeline's whole premise is that the model extracts verbatim
    # quotes from source documents, which downstream code then verifies against the
    # cited file; unverified records are flagged or dropped. Sampling encourages
    # paraphrase over transcription, so the defaults here override the model's own
    # (Modelfile-defined, often quite loose) sampling defaults rather than inherit
    # them: temperature 0 plus top_p/top_k set to their "no filtering" values.
    #
    # temperature=0 specifically (not just "low") because analysis.json is a durable
    # artifact, not a cache: a forced re-run is expected to reproduce identical
    # records. At temperature 0, decoding is greedy and deterministic, so a diff
    # between two runs means the data or the code changed - never that sampling
    # rolled differently. Any non-zero temperature loses that property.
    temperature: float = 0.0
    # 1.0 = consider the full probability mass (no nucleus cutoff).
    top_p: float = 1.0
    # 0 = no top-k cutoff (see llama.cpp/Ollama semantics: top_k <= 0 disables it).
    top_k: int = 0
    # Fixed rather than None ("let Ollama choose") for the same reproducibility
    # reason as temperature=0: greedy decoding should already make the seed a
    # non-factor, but pinning it is free insurance against any residual
    # randomness (tie-breaks, a backend that doesn't special-case temperature=0)
    # silently turning analysis.json into a moving target between runs.
    seed: int | None = 0
    # A runaway cap, not a target. Constrained decoding bounds the *shape* of
    # the output but not its length, so this is the backstop under the schema's
    # own maxItems.
    #
    # 8192 on measurement: an archive run of 3617 model calls under the
    # module-9 prompt had p95 1509 tokens and a largest successful answer of
    # 5716 at a 6144 cap. The two answers cut off at 6144 completed at 6995 and
    # 6899 under a 12288 cap, and 7 answers exceeded 4096. 8192 covers the
    # largest with ~17% headroom. The cap only costs time when an answer is
    # actually long; a typical one stops far below it. A run that hits it has
    # produced truncated JSON, so keep it a backstop and not a target.
    num_predict: int = 8192


@dataclass(frozen=True)
class ExtractionSettings:
    ocr_lang: str = "deu+eng"
    #: Detect a page scanned sideways and turn it before reading. The rotation
    #: is only accepted when the OCR measurably improves (see
    #: ``convert/orientation.py``), so this costs one extra detection pass
    #: per OCR'd page and cannot make a legible page worse. Off is for when
    #: that pass is not worth its time on a large archive of upright scans.
    ocr_auto_rotate: bool = True
    # Attachments converted concurrently. This helps on OCR and *hurts*
    # otherwise, which is why the default is 1 rather than something clever.
    # Measured on this machine, same corpus each time:
    #
    #   8 scanned PDFs (OCR path):   1 worker 27.1s   2 -> 17.7s   4 -> 14.7s
    #   19 mixed attachments (text): 1 worker  8.3s   2 -> 11.0s   4 -> 10.3s
    #
    # The split is the GIL. OCR spends its time inside Tesseract and Poppler,
    # which are subprocesses, so worker threads wait on them rather than
    # competing; a text-layer extraction is MarkItDown running Python, where
    # extra threads only add contention. So this is worth raising for a
    # scan-heavy archive and worth leaving alone for a text-heavy one.
    #
    # Deliberately NOT applied to analysis: a local model serialises generation
    # anyway, and a second concurrent slot needs its own KV cache, which on a
    # 16 GB machine at a large num_ctx buys swapping rather than throughput.
    workers: int = 1
    # Speech to text for audio attachments (feature 42). Always on this
    # machine: the engine is found by name in `convert.speech`, whose registry
    # refuses one that is not local, and its program is found on PATH. There is
    # deliberately no setting for the program's path - `config.json` naming an
    # executable would be a config path that opens the local-only gate.
    asr_engine: str = "whisper.cpp"
    #: Path of the speech model file. Empty means nothing is transcribed: an
    #: audio file is then a counted failure whose reason says what to set.
    asr_model: str = ""
    #: ``auto``, or a 2-3 letter code to pin the language. Never translated.
    asr_lang: str = "auto"
    #: Path of a voice-activity model, so silence never reaches the decoder.
    #: Optional; without it a silent recording can come back as words.
    asr_vad_model: str = ""
    asr_threads: int = 4
    #: A longer recording is refused, not transcribed for an hour by accident.
    asr_max_minutes: int = 60


@dataclass(frozen=True)
class TranslationSettings:
    source_language: str = "English"
    target_language: str = "German"


@dataclass(frozen=True)
class AnalysisSettings:
    """Controls the analysis stage (see email_to_disk.analysis).

    ``strategy`` selects an entry in ``analysis.analyzers.ANALYZER_REGISTRY``:
    ``structured`` extracts typed records with a JSON-Schema-constrained model
    call, ``prose`` is the original free-text behaviour, kept switchable.

    ``drop_unverified`` is the hallucination filter: an event whose supporting
    quote cannot be found in the file it cites is dropped (and counted) rather
    than stored. Turning it off keeps such records but flags them.
    """

    strategy: str = "structured"
    # Directory of prompt files that override the ones packaged with the code.
    # Empty means "use the packaged prompts". Exists so a prompt variant can be
    # tried against a real archive without editing the repo - the loop that took
    # twelve --explain iterations to get the structured prompt working.
    prompt_dir: str = ""
    # EVENTS ONLY. ``ActionItem`` has no confidence field, so this setting
    # cannot filter action items and silently does not try.
    #
    # That asymmetry is deliberate rather than an oversight waiting for a
    # matching field. ``confidence`` is the model's own opinion of its own
    # output - precisely the kind of claim this pipeline is built to distrust -
    # whereas ``overlap`` is a measured quantity: how much of a cited quote is
    # actually present in the file it cites. ``overlap`` already exists on
    # *both* record types, so action items are not in fact unfilterable; they
    # are filterable by the better of the two signals. Adding ``confidence`` to
    # ``ActionItem`` would spend a schema version, and a slice of every
    # extraction prompt, to extend the weaker one.
    #
    # Left at 0.0 (inert) for the same reason: prefer ``near_miss_threshold``,
    # which cuts on measurement and costs only a re-render to change.
    min_confidence: float = 0.0
    drop_unverified: bool = True
    # 1.0 disables the fuzzy fallback, leaving exact-after-normalisation only.
    fuzzy_threshold: float = 0.92
    # A record that failed verification but whose quote is at least this much
    # present in its source is a near-miss - paraphrased but grounded - and is
    # shown with a caveat rather than hidden. 0.8 comes from measurement, not
    # taste: over 45 unverified records, 11 sat above it and 18 below 0.4.
    # Purely a presentation cut, applied at render time, so changing it costs
    # one `render` and never a re-analysis.
    near_miss_threshold: float = 0.8
    # Chunking. Overhead/reserve feed compute_chunk_budget; overlap repeats a
    # tail slice of each chunk so a fact straddling a boundary survives.
    prompt_overhead_tokens: int = 400
    # Equals llm.num_predict so `budget`'s "context reserves room for the
    # answer" check holds; at num_ctx 16384 that leaves ~6000 tokens of
    # document per chunk.
    response_reserve_tokens: int = 8192
    chunk_overlap_tokens: int = 128


@dataclass(frozen=True)
class SearchSettings:
    """Controls ``query --text`` (feature 43).

    ``word_list`` is the path of a word list the owner supplies: the
    OpenThesaurus text file, or one word per line. Nothing is bundled and
    nothing is fetched; a value holding ``://`` is refused when the query
    runs, as a speech model's is. Empty means no list: a word found inside a
    longer one is then listed by letters only, as before.

    ``word_forms`` is the path of a file of word forms the owner supplies, one
    ``lemma<TAB>form`` pair per line (the UniMorph shape), read by ``query
    --forms``. Nothing is bundled or fetched; a value holding ``://`` is
    refused. Empty means none: ``--forms`` then says so and adds nothing.
    """

    word_list: str = ""
    word_forms: str = ""


def _named_folders(*parts: object) -> tuple[str, ...]:
    """Mailbox names to export: strings, lists or tuples, blanks and repeats dropped.

    INBOX is not inserted. A name is in this list only because it was written
    down — in ``imap.folders``, or in the older ``FOLDER`` / ``imap.folder``
    spellings that still join the same list.

    Accepting both list and tuple is not defensive noise: config.json parses to
    a list and the resolver's own defaults are tuples, so a check for one shape
    alone silently drops whichever half it does not name.
    """
    seen: list[str] = []

    def add(value: object) -> None:
        if value is None:
            return
        if isinstance(value, (list, tuple)):
            for item in value:
                add(item)
            return
        cleaned = str(value).strip().strip("\"'")
        if cleaned and cleaned not in seen:
            seen.append(cleaned)

    for part in parts:
        add(part)
    return tuple(seen)


def _extra_accounts(raw: object, layer: dict) -> tuple["ImapSettings", ...]:
    """Accounts declared beyond the primary one, from ``imap.accounts``.

    Each entry inherits the primary account's connection defaults, so a second
    mailbox on the same server needs only its username. Folder names are not
    inherited: INBOX is not assumed, and an entry that names none exports
    none. An entry with no server *and* no username describes nothing and is
    dropped rather than becoming an account that fails to connect halfway
    through a long export.
    """
    if not isinstance(raw, list):
        return ()
    built: list[ImapSettings] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        server = str(entry.get("server", layer["imap.server"]) or "")
        username = str(entry.get("username", "") or "")
        if not server or not username:
            continue
        built.append(
            ImapSettings(
                server=server,
                username=username,
                use_ssl=bool(entry.get("use_ssl", layer["imap.use_ssl"])),
                port=parse_int(
                    entry.get("port", layer["imap.port"]),
                    name="imap.accounts.port",
                    minimum=1,
                    maximum=65535,
                    allow_none=True,
                ),
                label=str(entry.get("label", "") or ""),
                folders=_named_folders(entry.get("folder"), entry.get("folders")),
            )
        )
    return tuple(built)


_ADDRESS = re.compile(r"[^@\s]+@[^@\s]+")


def _looks_like_address(value: str) -> bool:
    """One ``local@domain`` with no whitespace: the shape a header address has."""
    return bool(_ADDRESS.fullmatch(value or ""))


def _owner_addresses(raw: object) -> tuple[str, ...]:
    """``owner_addresses`` from config.json: a list of addresses, or one as a string.

    An entry that is not an address can never match a header, so it is named
    and left out rather than refusing the run: a typo in a knob only `index`
    reads must not stop an import.
    """
    values = (
        [raw]
        if isinstance(raw, str)
        else list(raw)
        if isinstance(raw, (list, tuple))
        else []
    )
    kept: list[str] = []
    for value in values:
        text = str(value or "").strip()
        if not text:
            continue
        if not _looks_like_address(text):
            print(
                f"Warning: owner_addresses: {text!r} is not an email address (ignored)"
            )
            continue
        kept.append(text)
    return tuple(kept)


_SLUG_UNSAFE = re.compile(r"[^A-Za-z0-9.-]+")


def _tree_slug(name: str) -> str:
    """A directory name for an account or folder: no separators, and no ``_``.

    The underscore matters more than it looks: ``list_unit_dirs`` recognises a
    message folder by the underscore in its name, so a directory named
    ``work_gmail`` would be read as one message and everything inside it would
    never be found.
    """
    slug = _SLUG_UNSAFE.sub("-", (name or "").strip()).strip("-.")
    return slug[:60] or "account"


#: The import that files under each reserved first-level directory, for the refusal.
_RESERVED_OWNERS = {
    layout.WHATSAPP: "import-chat (WhatsApp exports)",
    layout.TELEGRAM: "import-chat (Telegram exports)",
    layout.CHAT: "chats whose platform is not settled yet (corpus nest)",
    layout.FILES: "import-files",
    layout.WEB: "import-url",
}


def _refuse_reserved_accounts(
    primary: ImapSettings, extra: tuple[ImapSettings, ...]
) -> None:
    """Refuse an account whose directory is one an import kind files under.

    ``tree_for`` puts an account's mail at ``<account>/``, and ``whatsapp/``,
    ``telegram/``, ``files/`` and ``web/`` are where the other imports put
    theirs (``archive.layout``). An account called ``web`` would share its
    directory with every imported page, and nothing on disk would tell the two
    apart. It is refused rather than renamed: the slug is the account's name on
    disk, and a name the operator did not choose would move the stream the
    moment they noticed and changed it. Compared without case, as
    ``layout.is_reserved`` does, because ``Web/`` and ``web/`` are one
    directory on a case-insensitive file system.
    """
    for account, where in (
        (primary, "imap.label"),
        *((account, "'label' on its imap.accounts entry") for account in extra),
    ):
        directory = _tree_slug(account.name)
        if not layout.is_reserved(directory):
            continue
        owner = _RESERVED_OWNERS[directory.casefold()]
        remedy = "Choose another label" if account.label else "Give the account a label"
        raise ValueError(
            f"IMAP account '{account.name}' would be filed under '{directory}/', which "
            f"is reserved for {owner}. {remedy} ({where} in config.json) so its mail "
            f"has a directory nothing else writes to."
        )


@dataclass(frozen=True)
class PipelineSettings:
    output_dir: Path = Path("./Organized_Mailbox")
    #: The one zone the archive files days in (DECISIONS #32): folder names, day
    #: and month headings, date filters over send times. A source time that
    #: states no offset is read in it. Never the machine's own zone, so the same
    #: archive files the same way whoever runs the import. See ``time_frame``.
    time_zone: str = DEFAULT_TIME_ZONE
    imap: ImapSettings = field(default_factory=ImapSettings)
    #: Further accounts beyond ``imap``. Adding or removing one moves no
    #: existing stream: every stream has its own ``<account>/<folder>/`` tree
    #: whatever else is configured - see ``tree_for``.
    accounts: tuple[ImapSettings, ...] = ()
    llm: LLMSettings = field(default_factory=LLMSettings)
    extraction: ExtractionSettings = field(default_factory=ExtractionSettings)
    translation: TranslationSettings = field(default_factory=TranslationSettings)
    analysis: AnalysisSettings = field(default_factory=AnalysisSettings)
    search: SearchSettings = field(default_factory=SearchSettings)
    #: The archive owner's addresses beyond the IMAP usernames, for an owner
    #: who also writes from an address no account here logs in as. Top-level in
    #: config.json because it is about the archive, not one account. Read by
    #: ``archive_owner_addresses``; nothing else reads it.
    owner_addresses: tuple[str, ...] = ()

    @property
    def zone(self) -> ZoneInfo:
        """``time_zone``, loaded. Validated when the settings were resolved."""
        return load_zone(self.time_zone)

    @property
    def mail_accounts(self) -> tuple[ImapSettings, ...]:
        """Every configured account, primary first."""
        return (self.imap, *self.accounts)

    @property
    def archive_owner_addresses(self) -> tuple[str, ...]:
        """Who the archive belongs to: every account username that is an address,
        then ``owner_addresses``; repeats (without case) dropped, order kept.

        Decided 16 November (module 5): the owner is on every mail, so `index`'s
        tier 2 must not count them as the person two mails share (review RQ3).
        A username that is not an address (``jdoe`` on a server that logs in by
        name) names no one a header could carry, and is left out.
        """
        found: list[str] = []
        seen: set[str] = set()
        for value in (*(a.username for a in self.mail_accounts), *self.owner_addresses):
            address = str(value or "").strip()
            if not _looks_like_address(address) or address.casefold() in seen:
                continue
            seen.add(address.casefold())
            found.append(address)
        return tuple(found)

    def tree_for(self, account: "ImapSettings", folder: str) -> Path:
        """Where one account's exported units live: ``output_dir/<account>/<folder>/``.

        Always, from a stream's very first export, whatever else is configured.
        The path depends on that stream's own account and folder and on
        nothing else, so adding or removing an account or a folder never moves
        a stream that already exists.

        [Feature 10](../../docs/features/10-multiple-accounts-and-folders.md)
        promised the opposite - one account exporting one folder kept the
        layout it already had, straight into ``output_dir`` - and that promise
        is withdrawn on purpose. It made a stream's path depend on how many
        accounts and folders were configured: a second account moved that
        stream from ``output_dir`` to ``<account>/<folder>/``, a second folder
        moved it to ``<folder>/``, and dropping the folder again moved it back.
        Each of those config edits relocated mail the acquisition store did not
        follow, which is the fork ACQ-1 refuses. ``corpus nest-mail`` is the
        one-time migration for an archive written under the old rule, and
        ``import-imap`` refuses until it has run.

        Renaming an account - a ``label`` added, changed or removed - still
        changes the account slug, because the slug is the account's name on
        disk. ``nest-mail`` finds such a tree by the server and folder its
        store records, and ``import-imap`` refuses until it has moved.

        `ArchiveStorage.list_unit_dirs` walks the tree, so every later stage
        reads across all of them without being told any of this - which is what
        makes the merged timeline fall out rather than needing a home of its
        own. That was [feature 10](../../docs/features/10-multiple-accounts-and-folders.md)'s
        open question, and the answer is that ``output_dir`` was always above
        the per-account trees; nothing had to move.

        A slug never contains ``_``, because `list_unit_dirs` treats a directory
        whose name carries one as a message folder and stops descending into it.
        An account directory that looked like a unit would hide every message
        underneath it.
        """
        return self.output_dir / _tree_slug(account.name) / _tree_slug(folder)

    # Run-scoped flags.
    force: bool = False
    verbose: bool = False
    retry_failed: bool = False
    inplace: bool = False
    #: Print what the model returned after each call: text derived from the
    #: correspondence, so set only by ``--show-output`` for one invocation,
    #: never from config.json or the environment.
    show_output: bool = False

    # Translation file-selection.
    files: tuple[str, ...] = ()
    patterns: tuple[str, ...] = ()
    exclude_patterns: tuple[str, ...] = ()

    @classmethod
    def resolve(
        cls,
        config_file: Path | None = DEFAULT_CONFIG_FILE,
        env: Mapping[str, str] | None = None,
        overrides: Mapping[str, Any] | None = None,
    ) -> "PipelineSettings":
        """Build settings by layering config.json, env vars, then overrides on top of defaults."""
        env = os.environ if env is None else env
        overrides = overrides or {}

        layer = _default_layer()
        _apply(layer, _config_layer(config_file))
        _apply(layer, _env_layer(env))
        _apply(layer, overrides)

        return _layer_to_settings(layer)


def resolve_or_exit(
    config_file: Path | None = DEFAULT_CONFIG_FILE,
    env: Mapping[str, str] | None = None,
    overrides: Mapping[str, Any] | None = None,
) -> PipelineSettings:
    """``resolve`` that turns a bad config value into ``SystemExit``, not a traceback.

    ``cli.main`` already caught ``ValueError`` (audit C5). The per-module
    ``__main__`` entry points did not, so the same bad value dumped a
    traceback when the module was run directly.
    """
    try:
        return PipelineSettings.resolve(
            config_file=config_file, env=env, overrides=overrides
        )
    except ValueError as e:
        raise SystemExit(f"Error: {e}") from e


# JSON null is otherwise "not set" and must not clobber a default. ``llm.seed``
# is the exception: null there means "let the server choose", which is not 0.
_NULLABLE_LAYER_KEYS = frozenset({"llm.seed"})


def _apply(base: dict[str, Any], additions: Mapping[str, Any]) -> None:
    """Merge additions into base, dropping None values so they cannot clobber a set value.

    CLI flags arrive as None when unset; dropping them is what keeps an omitted
    ``--seed`` from wiping ``config.json``. ``llm.seed`` is the one key whose
    JSON null is a value, not an omission.
    """
    for key, value in additions.items():
        if value is not None or key in _NULLABLE_LAYER_KEYS:
            base[key] = value


def _default_layer() -> dict[str, Any]:
    return {
        "output_dir": "./Organized_Mailbox",
        "time_zone": DEFAULT_TIME_ZONE,
        "owner_addresses": (),
        "imap.server": "",
        "imap.username": "",
        "imap.folders": (),
        "imap.label": "",
        "imap.accounts": (),
        "imap.use_ssl": True,
        "imap.port": None,
        "llm.provider": "ollama",
        "llm.model": "gemma4:12b",
        "llm.host": "http://localhost:11434",
        "llm.num_ctx": 16384,
        "llm.timeout": 600,
        "llm.max_retries": 3,
        "llm.debug_payloads": False,
        "llm.enable_thinking": False,
        "llm.temperature": 0.0,
        "llm.top_p": 1.0,
        "llm.top_k": 0,
        "llm.seed": 0,
        "llm.num_predict": 8192,
        "extraction.ocr_lang": "deu+eng",
        "extraction.ocr_auto_rotate": True,
        "extraction.workers": 1,
        "extraction.asr_engine": "whisper.cpp",
        "extraction.asr_model": "",
        "extraction.asr_lang": "auto",
        "extraction.asr_vad_model": "",
        "extraction.asr_threads": 4,
        "extraction.asr_max_minutes": 60,
        "translation.source_language": "English",
        "translation.target_language": "German",
        "analysis.strategy": "structured",
        "analysis.prompt_dir": "",
        "analysis.min_confidence": 0.0,
        "analysis.drop_unverified": True,
        "analysis.fuzzy_threshold": 0.92,
        "analysis.near_miss_threshold": 0.8,
        "analysis.prompt_overhead_tokens": 400,
        "analysis.response_reserve_tokens": 8192,
        "analysis.chunk_overlap_tokens": 128,
        "search.word_list": "",
        "search.word_forms": "",
        "force": False,
        "verbose": False,
        "retry_failed": False,
        "inplace": False,
        "show_output": False,
        "files": (),
        "patterns": (),
        "exclude_patterns": (),
    }


def default_config_document() -> dict[str, Any]:
    """A fully-populated ``config.json``, every value at its default.

    Built from ``_default_layer()`` rather than written out by hand, because a
    hand-written template is a second copy of the defaults and drifts from them
    silently: a setting added to the resolver is simply invisible to anyone who
    started from the template, which is the opposite of "every configurable
    value is in the file with its default".

    Two deliberate omissions. The bare (undotted) keys in the layer - ``force``,
    ``verbose``, ``files`` and friends - are per-run CLI flags, not settings, so
    they have no place in a config file. ``llm.allow_remote_providers`` is the
    same kind of thing: it is set only by ``--remote`` for one invocation, and
    offering a slot for it here is how a setting nobody remembers turning on
    would send correspondence off-machine. And there is no ``PASSWORD`` field:
    the password belongs in the Keychain (see ``secrets.py``), and offering a
    slot for it here is what invites it to be typed in plaintext.
    """
    document: dict[str, Any] = {}
    for key, value in _default_layer().items():
        if "." not in key:
            if key in _TOP_LEVEL_CONFIG_KEYS:
                document[key] = value
            continue
        section, _, name = key.partition(".")
        document.setdefault(section, {})[name] = value
    return document


#: Undotted layer keys that are settings rather than per-run CLI flags: they sit
#: at the top of ``config.json``, outside any section.
_TOP_LEVEL_CONFIG_KEYS = frozenset({"output_dir", "time_zone", "owner_addresses"})

_LEGACY_FLAT_CONFIG_KEYS = frozenset(
    {
        "IMAP_SERVER",
        "USERNAME",
        "FOLDER",
        "OUTPUT_DIR",
        "TARGET_LANGUAGE",
        "PASSWORD",
    }
)

# One ``imap.accounts[]`` entry: ImapSettings fields plus ``password`` (secrets).
_KNOWN_ACCOUNT_KEYS = frozenset(
    {
        "server",
        "username",
        "folder",
        "use_ssl",
        "port",
        "folders",
        "label",
        "password",
    }
)


def _known_nested_config_keys() -> dict[str, frozenset[str]]:
    """Section -> keys, derived from the resolver's layer so they cannot drift."""
    sections: dict[str, set[str]] = {}
    for key in _default_layer():
        if "." not in key:
            continue
        section, _, name = key.partition(".")
        sections.setdefault(section, set()).add(name)
    sections.setdefault("imap", set()).add("password")
    # Older configs named one mailbox as ``folder``; it still joins ``folders``.
    sections.setdefault("imap", set()).add("folder")
    # Known so an older config is not "unknown"; ignored so it cannot open
    # the gate. Feature 35: only ``--remote`` does that.
    sections.setdefault("llm", set()).add("allow_remote_providers")
    return {section: frozenset(names) for section, names in sections.items()}


def _warn_unknown_config_keys(data: dict[str, Any], path: Path) -> None:
    """A misspelt key currently does nothing; say so rather than looking like no file.

    Warn, do not refuse: a typo of an unused knob must not abort a long run, and
    an older binary reading a newer config.json should still start, with a line
    that the extra key was not applied. Keys starting with ``_`` are not a
    comment convention — they warn like any other unknown.
    """
    nested = _known_nested_config_keys()
    known_top = _TOP_LEVEL_CONFIG_KEYS | frozenset(nested) | _LEGACY_FLAT_CONFIG_KEYS
    unknown: list[str] = []
    for key, value in data.items():
        if key not in known_top:
            unknown.append(key)
            continue
        if key not in nested:
            continue
        if not isinstance(value, dict):
            print(
                f"Warning: {path}: {key!r} must be a JSON object, "
                f"got {type(value).__name__} (ignored)"
            )
            continue
        for inner in value:
            if inner not in nested[key]:
                unknown.append(f"{key}.{inner}")
        if key == "imap" and isinstance(value.get("accounts"), list):
            for index, entry in enumerate(value["accounts"]):
                if not isinstance(entry, dict):
                    continue
                for inner in entry:
                    if inner not in _KNOWN_ACCOUNT_KEYS:
                        unknown.append(f"imap.accounts[{index}].{inner}")
    if unknown:
        print(f"Warning: {path} has unknown keys (ignored): {', '.join(unknown)}")


_ENV_PREFIX = "EMAIL_TO_DISK_"

# Names ``_env_layer`` reads, plus ``IMAP_PASS`` (secrets) and
# ``EMAIL_TO_DISK_LLM_API_KEY`` (omlx). A prefix match that is not in this set
# is a typo, not a setting.
_KNOWN_ENV_VARS = frozenset(
    {
        "IMAP_SERVER",
        "IMAP_USER",
        "IMAP_FOLDER",
        "IMAP_OUTPUT_DIR",
        "IMAP_PASS",
        "TARGET_LANGUAGE",
        "EMAIL_TO_DISK_IMAP_USE_SSL",
        "EMAIL_TO_DISK_IMAP_PORT",
        "EMAIL_TO_DISK_LLM_PROVIDER",
        "EMAIL_TO_DISK_LLM_MODEL",
        "EMAIL_TO_DISK_LLM_HOST",
        "EMAIL_TO_DISK_LLM_NUM_CTX",
        "EMAIL_TO_DISK_LLM_TIMEOUT",
        "EMAIL_TO_DISK_LLM_MAX_RETRIES",
        "EMAIL_TO_DISK_LLM_ALLOW_REMOTE",
        "EMAIL_TO_DISK_LLM_TEMPERATURE",
        "EMAIL_TO_DISK_LLM_TOP_P",
        "EMAIL_TO_DISK_LLM_TOP_K",
        "EMAIL_TO_DISK_LLM_NUM_PREDICT",
        "EMAIL_TO_DISK_LLM_SEED",
        "EMAIL_TO_DISK_LLM_API_KEY",
        "EMAIL_TO_DISK_OCR_LANG",
        "EMAIL_TO_DISK_SOURCE_LANGUAGE",
        "EMAIL_TO_DISK_ANALYSIS_STRATEGY",
        "EMAIL_TO_DISK_ANALYSIS_MIN_CONFIDENCE",
        "EMAIL_TO_DISK_ANALYSIS_DROP_UNVERIFIED",
        "EMAIL_TO_DISK_ANALYSIS_NEAR_MISS_THRESHOLD",
        "EMAIL_TO_DISK_ANALYSIS_FUZZY_THRESHOLD",
        "EMAIL_TO_DISK_ANALYSIS_CHUNK_OVERLAP_TOKENS",
    }
)


def _warn_unknown_env_keys(env: Mapping[str, str]) -> None:
    """A misspelt ``EMAIL_TO_DISK_*`` currently does nothing; say so.

    Only the prefix is scanned. ``IMAP_*`` is a crowded namespace (other
    tools use it), so a typo of ``IMAP_SERVER`` as ``IMAP_SERVR`` stays
    silent — the same class of hole, left named.
    """
    unknown = sorted(
        key for key in env if key.startswith(_ENV_PREFIX) and key not in _KNOWN_ENV_VARS
    )
    if unknown:
        print(f"Warning: environment has unknown keys (ignored): {', '.join(unknown)}")


def _config_layer(config_file: Path | None) -> dict[str, Any]:
    if config_file is None:
        return {}
    path = Path(config_file)
    if not path.is_file():
        return {}

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        print(f"Warning: failed to parse {path}: {e}")
        return {}

    if not isinstance(data, dict):
        print(
            f"Warning: {path} must contain a JSON object at the top level, "
            f"got {type(data).__name__}. Ignoring it and using defaults."
        )
        return {}

    _warn_unknown_config_keys(data, path)

    layer: dict[str, Any] = {}

    def section(name: str) -> dict[str, Any]:
        value = data.get(name)
        return value if isinstance(value, dict) else {}

    imap_section = section("imap")
    llm_section = section("llm")
    extraction_section = section("extraction")
    translation_section = section("translation")
    analysis_section = section("analysis")
    search_section = section("search")

    # Nested form first, so legacy flat keys below can take precedence.
    if "output_dir" in data:
        layer["output_dir"] = data["output_dir"]
    if "time_zone" in data:
        layer["time_zone"] = data["time_zone"]
    if "owner_addresses" in data:
        layer["owner_addresses"] = data["owner_addresses"]
    if "server" in imap_section:
        layer["imap.server"] = imap_section["server"]
    if "username" in imap_section:
        layer["imap.username"] = imap_section["username"]
    if "folder" in imap_section:
        layer["imap.folder"] = imap_section["folder"]
    if "use_ssl" in imap_section:
        layer["imap.use_ssl"] = imap_section["use_ssl"]
    if "port" in imap_section:
        layer["imap.port"] = imap_section["port"]
    if "folders" in imap_section:
        layer["imap.folders"] = tuple(str(f) for f in imap_section["folders"] or ())
    if "label" in imap_section:
        layer["imap.label"] = imap_section["label"]
    # Further accounts. A list under "imap.accounts", each entry the same shape
    # as the "imap" section itself, so there is one thing to learn rather than
    # two. Fields it omits fall back to the primary account's - a second mailbox
    # on the same server needs only a username.
    if isinstance(imap_section.get("accounts"), list):
        layer["imap.accounts"] = tuple(
            entry for entry in imap_section["accounts"] if isinstance(entry, dict)
        )
    if "folders" in imap_section:
        layer["imap.folders"] = imap_section["folders"]
    if "label" in imap_section:
        layer["imap.label"] = imap_section["label"]
    # Kept as the raw list: an account is a nested record, not a flat key, and
    # flattening it would need one key per account per field.
    if isinstance(imap_section.get("accounts"), list):
        layer["imap.accounts"] = imap_section["accounts"]
    if "provider" in llm_section:
        layer["llm.provider"] = llm_section["provider"]
    if "model" in llm_section:
        layer["llm.model"] = llm_section["model"]
    if "host" in llm_section:
        layer["llm.host"] = llm_section["host"]
    if "num_ctx" in llm_section:
        layer["llm.num_ctx"] = llm_section["num_ctx"]
    if "timeout" in llm_section:
        layer["llm.timeout"] = llm_section["timeout"]
    if "max_retries" in llm_section:
        layer["llm.max_retries"] = llm_section["max_retries"]
    if "allow_remote_providers" in llm_section:
        print(
            "Warning: llm.allow_remote_providers in config.json is ignored. "
            "A sticky setting is how correspondence leaves the machine by accident. "
            "Pass --remote PROVIDER on the command that needs it."
        )
    if "debug_payloads" in llm_section:
        layer["llm.debug_payloads"] = llm_section["debug_payloads"]
    if "enable_thinking" in llm_section:
        layer["llm.enable_thinking"] = llm_section["enable_thinking"]
    if "temperature" in llm_section:
        layer["llm.temperature"] = llm_section["temperature"]
    if "top_p" in llm_section:
        layer["llm.top_p"] = llm_section["top_p"]
    if "top_k" in llm_section:
        layer["llm.top_k"] = llm_section["top_k"]
    if "seed" in llm_section:
        layer["llm.seed"] = llm_section["seed"]
    if "num_predict" in llm_section:
        layer["llm.num_predict"] = llm_section["num_predict"]
    if "ocr_lang" in extraction_section:
        layer["extraction.ocr_lang"] = extraction_section["ocr_lang"]
    if "ocr_auto_rotate" in extraction_section:
        layer["extraction.ocr_auto_rotate"] = bool(
            extraction_section["ocr_auto_rotate"]
        )
    if "workers" in extraction_section:
        layer["extraction.workers"] = extraction_section["workers"]
    # Explicit per key, like everything above: a key missing here is written
    # to config.json and silently never read back.
    for key in (
        "asr_engine",
        "asr_model",
        "asr_lang",
        "asr_vad_model",
        "asr_threads",
        "asr_max_minutes",
    ):
        if key in extraction_section:
            layer[f"extraction.{key}"] = extraction_section[key]
    if "source_language" in translation_section:
        layer["translation.source_language"] = translation_section["source_language"]
    if "target_language" in translation_section:
        layer["translation.target_language"] = translation_section["target_language"]
    for key in (
        "strategy",
        "prompt_dir",
        "min_confidence",
        "drop_unverified",
        "fuzzy_threshold",
        "near_miss_threshold",
        "prompt_overhead_tokens",
        "response_reserve_tokens",
        "chunk_overlap_tokens",
    ):
        if key in analysis_section:
            layer[f"analysis.{key}"] = analysis_section[key]
    if "word_list" in search_section:
        layer["search.word_list"] = search_section["word_list"]
    if "word_forms" in search_section:
        layer["search.word_forms"] = search_section["word_forms"]

    # Legacy flat keys win over the nested form above.
    if data.get("IMAP_SERVER"):
        layer["imap.server"] = data["IMAP_SERVER"]
    if data.get("USERNAME"):
        layer["imap.username"] = data["USERNAME"]
    if data.get("FOLDER"):
        layer["imap.folder"] = data["FOLDER"]
    if data.get("OUTPUT_DIR"):
        layer["output_dir"] = data["OUTPUT_DIR"]
    if data.get("TARGET_LANGUAGE"):
        layer["translation.target_language"] = data["TARGET_LANGUAGE"]

    # PASSWORD is intentionally never read here - see email_to_disk.secrets.
    return layer


_ENV_TRUTHY = {"1", "true", "yes", "on"}
_ENV_FALSY = {"0", "false", "no", "off"}


def _parse_bool_env(raw: str, *, safe_default: bool) -> bool:
    """Parse a boolean-ish env var, recognising the canonical true/false tokens.

    Anything else (a typo, an unrecognised word) falls back to ``safe_default``
    rather than being guessed at via a one-sided allow-/deny-list - the failure
    mode for an unrecognised value must always be the safe one for that
    particular flag, not an accident of which list happened to catch it. For
    ``allow_remote_providers`` safe means False (deny remote); for
    ``imap.use_ssl`` safe means True (keep the connection encrypted).
    """
    normalized = raw.strip().lower()
    if normalized in _ENV_TRUTHY:
        return True
    if normalized in _ENV_FALSY:
        return False
    return safe_default


def _env_layer(env: Mapping[str, str]) -> dict[str, Any]:
    _warn_unknown_env_keys(env)
    layer: dict[str, Any] = {}

    if env.get("IMAP_SERVER"):
        layer["imap.server"] = env["IMAP_SERVER"]
    if env.get("IMAP_USER"):
        layer["imap.username"] = env["IMAP_USER"]
    if env.get("IMAP_FOLDER"):
        layer["imap.folder"] = env["IMAP_FOLDER"]
    if env.get("IMAP_OUTPUT_DIR"):
        layer["output_dir"] = env["IMAP_OUTPUT_DIR"]
    if env.get("TARGET_LANGUAGE"):
        layer["translation.target_language"] = env["TARGET_LANGUAGE"]
    # IMAP_PASS is intentionally not read here - see email_to_disk.secrets.

    # New fields, under a consistent EMAIL_TO_DISK_ prefix.
    if env.get("EMAIL_TO_DISK_IMAP_USE_SSL"):
        layer["imap.use_ssl"] = _parse_bool_env(
            env["EMAIL_TO_DISK_IMAP_USE_SSL"], safe_default=True
        )
    if env.get("EMAIL_TO_DISK_IMAP_PORT"):
        layer["imap.port"] = int(env["EMAIL_TO_DISK_IMAP_PORT"])
    if env.get("EMAIL_TO_DISK_LLM_PROVIDER"):
        layer["llm.provider"] = env["EMAIL_TO_DISK_LLM_PROVIDER"]
    if env.get("EMAIL_TO_DISK_LLM_MODEL"):
        layer["llm.model"] = env["EMAIL_TO_DISK_LLM_MODEL"]
    if env.get("EMAIL_TO_DISK_LLM_HOST"):
        layer["llm.host"] = env["EMAIL_TO_DISK_LLM_HOST"]
    if env.get("EMAIL_TO_DISK_LLM_NUM_CTX"):
        # Left as-is; parse_token_count in _layer_to_settings accepts "32k".
        layer["llm.num_ctx"] = env["EMAIL_TO_DISK_LLM_NUM_CTX"]
    if env.get("EMAIL_TO_DISK_LLM_TIMEOUT"):
        layer["llm.timeout"] = int(env["EMAIL_TO_DISK_LLM_TIMEOUT"])
    if env.get("EMAIL_TO_DISK_LLM_MAX_RETRIES"):
        layer["llm.max_retries"] = int(env["EMAIL_TO_DISK_LLM_MAX_RETRIES"])
    if env.get("EMAIL_TO_DISK_LLM_ALLOW_REMOTE"):
        print(
            "Warning: EMAIL_TO_DISK_LLM_ALLOW_REMOTE is ignored. "
            "A sticky setting is how correspondence leaves the machine by accident. "
            "Pass --remote PROVIDER on the command that needs it."
        )
    if env.get("EMAIL_TO_DISK_LLM_TEMPERATURE"):
        layer["llm.temperature"] = float(env["EMAIL_TO_DISK_LLM_TEMPERATURE"])
    if env.get("EMAIL_TO_DISK_LLM_TOP_P"):
        layer["llm.top_p"] = float(env["EMAIL_TO_DISK_LLM_TOP_P"])
    if env.get("EMAIL_TO_DISK_LLM_TOP_K"):
        layer["llm.top_k"] = int(env["EMAIL_TO_DISK_LLM_TOP_K"])
    if env.get("EMAIL_TO_DISK_LLM_NUM_PREDICT"):
        layer["llm.num_predict"] = env["EMAIL_TO_DISK_LLM_NUM_PREDICT"]
    if env.get("EMAIL_TO_DISK_LLM_SEED"):
        layer["llm.seed"] = int(env["EMAIL_TO_DISK_LLM_SEED"])
    if env.get("EMAIL_TO_DISK_OCR_LANG"):
        layer["extraction.ocr_lang"] = env["EMAIL_TO_DISK_OCR_LANG"]
    if env.get("EMAIL_TO_DISK_SOURCE_LANGUAGE"):
        layer["translation.source_language"] = env["EMAIL_TO_DISK_SOURCE_LANGUAGE"]
    if env.get("EMAIL_TO_DISK_ANALYSIS_STRATEGY"):
        layer["analysis.strategy"] = env["EMAIL_TO_DISK_ANALYSIS_STRATEGY"]
    if env.get("EMAIL_TO_DISK_ANALYSIS_MIN_CONFIDENCE"):
        layer["analysis.min_confidence"] = float(
            env["EMAIL_TO_DISK_ANALYSIS_MIN_CONFIDENCE"]
        )
    if env.get("EMAIL_TO_DISK_ANALYSIS_DROP_UNVERIFIED"):
        # Safe means True: an unrecognised value keeps the hallucination filter on.
        layer["analysis.drop_unverified"] = _parse_bool_env(
            env["EMAIL_TO_DISK_ANALYSIS_DROP_UNVERIFIED"], safe_default=True
        )
    if env.get("EMAIL_TO_DISK_ANALYSIS_NEAR_MISS_THRESHOLD"):
        layer["analysis.near_miss_threshold"] = float(
            env["EMAIL_TO_DISK_ANALYSIS_NEAR_MISS_THRESHOLD"]
        )
    if env.get("EMAIL_TO_DISK_ANALYSIS_FUZZY_THRESHOLD"):
        layer["analysis.fuzzy_threshold"] = float(
            env["EMAIL_TO_DISK_ANALYSIS_FUZZY_THRESHOLD"]
        )
    if env.get("EMAIL_TO_DISK_ANALYSIS_CHUNK_OVERLAP_TOKENS"):
        layer["analysis.chunk_overlap_tokens"] = env[
            "EMAIL_TO_DISK_ANALYSIS_CHUNK_OVERLAP_TOKENS"
        ]

    return layer


def _llm_host_for_layer(layer: dict[str, Any]) -> str:
    """``--remote openai`` against the Ollama default host means api.openai.com.

    A host the operator named (``--host``, config, env) is kept, including a
    loopback proxy. Lazy import: settings must not import the provider layer
    at module load.
    """
    host = str(layer["llm.host"])
    if not layer.get("llm.allow_remote_providers"):
        return host
    if str(layer["llm.provider"]) != "openai":
        return host
    from email_to_disk.llm.openai_provider import hosted_openai_host

    return hosted_openai_host(host)


def _layer_to_settings(layer: dict[str, Any]) -> PipelineSettings:
    # .expanduser() only: "~/mail" is a common, unambiguous convention for "my
    # home directory" and Path already has a safe, well-defined expansion for
    # it. Shell-style $VAR/${VAR} expansion is deliberately NOT applied here -
    # it would make a path's meaning depend on which process environment
    # happens to be present when config.json is read (the opposite of this
    # module's explicit-layering design), and paths can already be templated
    # explicitly via CLI overrides or EMAIL_TO_DISK_* env vars if needed.
    settings = PipelineSettings(
        output_dir=Path(layer["output_dir"]).expanduser(),
        time_zone=load_zone(str(layer["time_zone"])).key,
        imap=ImapSettings(
            server=layer["imap.server"],
            username=layer["imap.username"],
            use_ssl=bool(layer["imap.use_ssl"]),
            port=parse_int(
                layer["imap.port"],
                name="imap.port",
                minimum=1,
                maximum=65535,
                allow_none=True,
            ),
            label=str(layer["imap.label"] or ""),
            folders=_named_folders(layer.get("imap.folder"), layer.get("imap.folders")),
        ),
        accounts=_extra_accounts(layer["imap.accounts"], layer),
        llm=LLMSettings(
            provider=layer["llm.provider"],
            model=layer["llm.model"],
            host=_llm_host_for_layer(layer),
            num_ctx=parse_token_count(layer["llm.num_ctx"], name="llm.num_ctx"),
            timeout=parse_int(layer["llm.timeout"], name="llm.timeout", minimum=1),
            max_retries=parse_int(
                layer["llm.max_retries"], name="llm.max_retries", minimum=0
            ),
            allow_remote_providers=bool(layer.get("llm.allow_remote_providers", False)),
            debug_payloads=bool(layer["llm.debug_payloads"]),
            enable_thinking=bool(layer["llm.enable_thinking"]),
            temperature=parse_temperature(
                layer["llm.temperature"], name="llm.temperature"
            ),
            top_p=parse_top_p(layer["llm.top_p"], name="llm.top_p"),
            top_k=parse_top_k(layer["llm.top_k"], name="llm.top_k"),
            seed=parse_seed(layer["llm.seed"], name="llm.seed"),
            num_predict=parse_token_count(
                layer["llm.num_predict"], name="llm.num_predict"
            ),
        ),
        extraction=ExtractionSettings(
            ocr_lang=layer["extraction.ocr_lang"],
            ocr_auto_rotate=bool(layer["extraction.ocr_auto_rotate"]),
            workers=parse_worker_count(
                layer["extraction.workers"], name="extraction.workers"
            ),
            asr_engine=_asr_engine(layer["extraction.asr_engine"]),
            asr_model=str(layer["extraction.asr_model"] or ""),
            asr_lang=_asr_lang(layer["extraction.asr_lang"]),
            asr_vad_model=str(layer["extraction.asr_vad_model"] or ""),
            asr_threads=parse_int(
                layer["extraction.asr_threads"],
                name="extraction.asr_threads",
                minimum=1,
            ),
            asr_max_minutes=parse_int(
                layer["extraction.asr_max_minutes"],
                name="extraction.asr_max_minutes",
                minimum=1,
            ),
        ),
        translation=TranslationSettings(
            source_language=layer["translation.source_language"],
            target_language=layer["translation.target_language"],
        ),
        analysis=AnalysisSettings(
            strategy=str(layer["analysis.strategy"]),
            prompt_dir=str(layer["analysis.prompt_dir"] or ""),
            min_confidence=float(layer["analysis.min_confidence"]),
            drop_unverified=bool(layer["analysis.drop_unverified"]),
            fuzzy_threshold=float(layer["analysis.fuzzy_threshold"]),
            near_miss_threshold=float(layer["analysis.near_miss_threshold"]),
            prompt_overhead_tokens=parse_token_count(
                layer["analysis.prompt_overhead_tokens"],
                name="analysis.prompt_overhead_tokens",
            ),
            response_reserve_tokens=parse_token_count(
                layer["analysis.response_reserve_tokens"],
                name="analysis.response_reserve_tokens",
            ),
            chunk_overlap_tokens=parse_token_count(
                layer["analysis.chunk_overlap_tokens"],
                name="analysis.chunk_overlap_tokens",
            ),
        ),
        search=SearchSettings(
            word_list=str(layer["search.word_list"] or ""),
            word_forms=str(layer["search.word_forms"] or ""),
        ),
        owner_addresses=_owner_addresses(layer["owner_addresses"]),
        force=bool(layer["force"]),
        verbose=bool(layer["verbose"]),
        retry_failed=bool(layer["retry_failed"]),
        inplace=bool(layer["inplace"]),
        show_output=bool(layer["show_output"]),
        files=tuple(str(Path(f).expanduser()) for f in layer["files"]),
        patterns=tuple(layer["patterns"]),
        exclude_patterns=tuple(layer["exclude_patterns"]),
    )
    _refuse_reserved_accounts(settings.imap, settings.accounts)
    return settings


# Maps argparse attribute names (as used across the CLI and the per-module
# entry points) to the dotted settings keys above. Shared so every entry
# point builds overrides the same way.
CLI_ARG_MAPPING: dict[str, str] = {
    "dir": "output_dir",
    "model": "llm.model",
    "host": "llm.host",
    "remote": "llm.provider",
    "num_ctx": "llm.num_ctx",
    "num_predict": "llm.num_predict",
    "debug_payloads": "llm.debug_payloads",
    "enable_thinking": "llm.enable_thinking",
    "timeout": "llm.timeout",
    "temperature": "llm.temperature",
    "seed": "llm.seed",
    "from_lang": "translation.source_language",
    "to_lang": "translation.target_language",
    "ocr_lang": "extraction.ocr_lang",
    "workers": "extraction.workers",
    "asr_engine": "extraction.asr_engine",
    "asr_model": "extraction.asr_model",
    "asr_lang": "extraction.asr_lang",
    "strategy": "analysis.strategy",
    "prompt_dir": "analysis.prompt_dir",
    "min_confidence": "analysis.min_confidence",
    # Fed by render's --include-unverified, a store_false onto this dest
    # (default None), so an unset flag stays None and never clobbers config.json.
    "drop_unverified": "analysis.drop_unverified",
    "force": "force",
    "verbose": "verbose",
    "retry_failed": "retry_failed",
    "inplace": "inplace",
    "show_output": "show_output",
    "files": "files",
    "patterns": "patterns",
    "exclude_patterns": "exclude_patterns",
}


def build_overrides(
    args: Any, mapping: Mapping[str, str] = CLI_ARG_MAPPING
) -> dict[str, Any]:
    """Turn a parsed argparse.Namespace into a settings overrides mapping.

    Only attributes present on ``args`` and not None are included, so an
    argparse default of None (i.e. "flag not passed") never appears here.
    """
    overrides: dict[str, Any] = {}
    for attr, key in mapping.items():
        if not hasattr(args, attr):
            continue
        value = getattr(args, attr)
        if value is None:
            continue
        if isinstance(value, list):
            value = tuple(value)
        overrides[key] = value
    # ``--remote PROVIDER`` selects the provider (via the mapping above) and
    # opens the gate for this invocation only. Mapping the dest to
    # ``llm.provider`` is not enough: without this, a config.json that named
    # ``openai`` would still be refused, which is correct, but the flag that
    # is supposed to open the gate would not.
    if getattr(args, "remote", None):
        overrides["llm.allow_remote_providers"] = True
    return overrides
