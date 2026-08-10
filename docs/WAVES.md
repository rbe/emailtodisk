I've read the project. Here's my picture of it:

**EmailToDisk** — a 4-stage local pipeline over a legal-case mailbox (`Tiete_RA`, custody/Umgang matters):
`IMAP export` → per-email folders `YYYY-MM/date_time_subject_uid/` → `PDF+OCR → Markdown` → `AI timeline summary` → `translation`, with Ollama (`qwen3:8b`) as the LLM, a `MailboxStorage` persistence layer, and conversion history for retry/stats.

The module split is already sensible: `config / storage / llm / mail_exporter / pdf_converter / timeline_summarizer / translator / cli`. Clean seams, one concern each.

Four things I noticed while reading, in rough order of how much they'll bite:

1. **Dispatch is duplicated.** `interactive_menu()` and `main()` each hand-wire the same five steps with the same argument tuples (`cli.py:49-76` vs `cli.py:186-217`). Two places to keep in sync, and they've already drifted — `translate` is in the menu's step list but not in `all`.
2. **Arguments are a positional blob.** `(target_dir, model, from_lang, to_lang, force, verbose, retry_failed, inplace, files, patterns, exclude_patterns)` threaded by hand. A single frozen `PipelineSettings` (config file ← CLI overrides, resolved once) would let every stage take `(settings)` and make stages composable/testable.
3. **`export_mails()` ignores `--dir`** — it reads config directly while every other stage honours the override. Silent inconsistency.
4. **`OpenAIProvider` is a stub with no factory.** `BaseLLMProvider` is the right abstraction but nothing selects providers from config, and there's no retry/chunking around `generate()` — relevant since you're feeding long legal PDFs into an 8192-token context.

Also worth a conversation at some point: plaintext `PASSWORD` in `../config.json` (macOS Keychain via `security` is a cheap fix), and whether the timeline summarizer should move from "summarize each mail" toward a structured fact-extraction schema — for legal chronologies, extracting typed events (date, actor, act, source-file) and *rendering* the timeline deterministically beats asking a 7B model to write prose you then have to fact-check.

Where do you want to start — the CLI/settings refactor, the LLM layer, or the summarization quality? Or is there something you're actually hitting in practice that I should look at first?

---

Next goals:[Request interrupted by user]Next goals:
- Fix concerns you found
- Pipeline should be viewed as a "general email and attachment extraction and analysis pipeline", not tied to this specific task, nor "legal case"
- Yes, should consider lots of content, bigger mails, big documents (PDFs/Word) etc.
- Solve plaintext password, quick win: enter on console only, or encrypt using standard tools? -> macOS keychain
- Yes, summarizer should move to a structured fact-extraction schema; implement as a strategy so when can switch between existing and new one

Start with the lowest hanging fruit :-) Use instructed sugagents like Sonnet or Haiku to perform work.

---

Good — clear direction. Let me read the remaining modules myself first so the subagents get precise instructions instead of re-deriving context.

Full codebase read — 1263 lines, all 10 modules. Here's what I'm working from, then I'll dispatch.

**Additional issues found beyond my first four** (relevant to your generalization goal):

- **`email_summary.md` gets fed back into its own prompt.** `load_email_context` excludes `summary.md` / `summary_*` (`storage.py:77`) but the summarizer writes `email_summary.md` (`timeline_summarizer.py:100`). Second run, the model summarizes its own summary. Translated `*_German.md` files get slurped in too.
- **Master timeline rewritten inside the loop** (`timeline_summarizer.py:115`) — O(n²) full-file writes.
- **IMAP uses sequence numbers, not UIDs** (`mail_exporter.py:114`). Folder names embed an unstable ID, and every run re-downloads everything. Fatal for "big mailboxes, re-runnable".
- **`pdf.with_suffix(".md")`** (`storage.py:159`) — `report.pdf` and `report.docx` collide on `report.md` once you add Word.
- **HTML-only emails produce an empty body** — only `text/plain` is collected.
- **4000-char attachment truncation** (`timeline_summarizer.py:32`) with no chunking — big documents silently lose their tail.

## Sequencing

**Wave 1 (now)** — settings + secrets + CLI registry. Lowest fruit, and it unblocks everything else: kills the positional-arg blob, the duplicated dispatch, the ignored `--dir`, and the plaintext password in one pass.
**Wave 2 (parallel, after)** — LLM factory + chunking · extractor registry (PDF/Word/Excel/images, collision fix) · summarizer strategies.
**Wave 3** — UID-based incremental IMAP, HTML bodies, timeline rendering.

Naming stays domain-neutral throughout: no "legal", no "case" — `Document`, `ExtractedFact`, `Participant`.

You are refactoring the Python project at /Users/rbe/project/EmailToDisk. Work directly in that directory (it is NOT a git repo, so be careful and do not delete files you have not read).

# Context: what the project is

`email_to_disk` is a local 4-stage pipeline:
1. export emails from IMAP into `OUTPUT_DIR/YYYY-MM/<date>_<time>_<subject>_<id>/` (writes `email.eml`, `message_body.txt`, raw attachments)
2. convert PDF attachments to Markdown sidecars (MarkItDown, Tesseract OCR fallback)
3. summarize each email with an Ollama LLM and build a `MASTER_TIMELINE.md`
4. translate Markdown files to another language via the same LLM

Package layout (all under `../src/email_to_disk`): `config.py`, `secrets` (does not exist yet), `email_tools.py`, `llm.py`, `storage.py`, `mail_exporter.py`, `pdf_converter.py`, `timeline_summarizer.py`, `translator.py`, `cli.py`. Entry points are declared in `../pyproject.toml` under `[project.scripts]`. Read ALL of these files before you start.

IMPORTANT FRAMING: the project is being generalized from a one-off personal task into a **general-purpose email and attachment extraction & analysis pipeline**. Nothing you write may assume a specific domain. Do not introduce "legal", "case", "court", or similar vocabulary into names, docstrings, or defaults.

# Your task (Wave 1 of a larger refactor)

Three coupled changes. Do all three.

## 1. `settings.py` — a single frozen settings object

Create `../src/email_to_disk/settings.py`. Replace the ad-hoc `dict` from `config.load_configuration()` and the long positional argument lists threaded through every stage.

Design:
- Frozen dataclasses, grouped by concern. Suggested shape (adapt if you find something cleaner):
    - `ImapSettings`: `server: str`, `username: str`, `folder: str`, `use_ssl: bool = True`, `port: int | None = None`
    - `LLMSettings`: `provider: str = "ollama"`, `model: str = "qwen3:8b`, `host: str = "http://localhost:11434"`, `num_ctx: int = 8192`, `timeout: int = 600`
    - `ExtractionSettings`: `ocr_lang: str = "deu+eng"`
    - `TranslationSettings`: `source_language: str = "English"`, `target_language: str = "German"`
    - `PipelineSettings`: `output_dir: Path`, plus the four above as nested fields, plus run-scoped flags `force: bool`, `verbose: bool`, `retry_failed: bool`, `inplace: bool`, and the translation file-selection fields `files: tuple[str, ...]`, `patterns: tuple[str, ...]`, `exclude_patterns: tuple[str, ...]`.
- Frozen means tuples not lists for collection fields.
- Layered resolution, later layers win: **built-in defaults → `../config.json` → environment variables → explicit CLI overrides**. Implement as e.g. `PipelineSettings.resolve(config_file: Path | None = None, env: Mapping[str,str] | None = None, overrides: Mapping[str, Any] | None = None) -> PipelineSettings`. Inject `env` and the config path so this is unit-testable without touching the real environment.
- A CLI override must only win when the user actually passed the flag. Argparse defaults must NOT silently override `../config.json`. Achieve this by setting `default=None` on every argparse argument and dropping `None` values from the overrides mapping before merging. This is the single most important detail in this task — the current code gets it wrong.
- **Backward compatibility**: keep reading the existing flat `../config.json` keys that are in use today: `IMAP_SERVER`, `USERNAME`, `PASSWORD`, `FOLDER`, `OUTPUT_DIR`, `TARGET_LANGUAGE`. The user has a live `../config.json` with real values (currently `{"IMAP_SERVER": "imap.mail.me.com", "USERNAME": "", "PASSWORD": "", "FOLDER": "Tom-Fiete/Tiete_RA", "OUTPUT_DIR": "./Organized_Mailbox", "TARGET_LANGUAGE": "German"}`). It must keep working untouched. Also accept a newer nested form (e.g. `{"imap": {...}, "llm": {...}}`) so the config can grow; flat legacy keys take precedence or merge sensibly — document which in a docstring.
- Environment variable names already in partial use: `IMAP_SERVER`, `IMAP_USER`, `IMAP_PASS`, `IMAP_FOLDER`, `IMAP_OUTPUT_DIR`, `TARGET_LANGUAGE`. Keep those working, and add ones for the new fields under a consistent prefix.
- `PASSWORD` must NOT be a field on `PipelineSettings`. See below.

## 2. `secrets.py` — get the password out of the config file

Create `../src/email_to_disk/secrets.py`. Today the IMAP password sits in plaintext in `../config.json`. Target: macOS Keychain.

- `class SecretProvider(Protocol)` with `get(service: str, account: str) -> str | None`.
- `KeychainSecretProvider` — shells out to the system `security` binary via `subprocess.run` with an argument **list** (never `shell=True`):
    - read: `security find-generic-password -s <service> -a <account> -w`
    - write: `security add-generic-password -U -s <service> -a <account> -w <password>`
    - Deleting/erroring: exit code 44 means "not found" — return `None`, do not raise. Handle `FileNotFoundError` (non-macOS) by making the provider report itself unavailable rather than crashing.
    - Never log or print the secret value. When writing, prefer passing the password so it does not appear in the process list if you can find a way (`-w` with no value reads from stdin interactively; if that is impractical, accept the `-w <value>` form but add a comment noting the tradeoff).
- `EnvSecretProvider` (reads `IMAP_PASS`), `PromptSecretProvider` (uses `getpass.getpass`), and `ChainedSecretProvider` that tries a list in order.
- Default chain: Keychain → env → prompt. After a successful interactive prompt, offer to persist into the Keychain (ask on stdin, default yes) so the user is prompted only once.
- Service name should be a stable constant like `"email-to-disk"`; account is the IMAP username.
- **Migration path**: if `../config.json` still contains a non-empty `PASSWORD`, on load print a clear warning that the password is stored in plaintext, offer to move it into the Keychain and strip it from the file. Only rewrite `../config.json` after the Keychain write succeeded. Preserve the rest of the file's contents and formatting as closely as you reasonably can (2-space JSON indent is what it uses).
- Add a `secrets` CLI command (see below) so the user can set/clear the stored password non-interactively.

The password is fetched lazily at the point IMAP connects — it must never be stored on the frozen settings object, never printed, and never written to any file the pipeline produces.

## 3. `cli.py` — one command registry

Currently `interactive_menu()` (cli.py:25-78) and `main()` (cli.py:81-231) each hand-wire the same steps with the same argument tuples. They have already drifted: `translate` is in the menu but missing from the `all` pipeline.

- Define a single registry, e.g. `@dataclass(frozen=True) class Command: name, help, run: Callable[[PipelineSettings], None]` and a `COMMANDS: tuple[Command, ...]` (or dict).
- Generate BOTH the argparse subparsers AND the numbered interactive menu from that one registry. Adding a command in future must require exactly one edit.
- Commands: `all`, `export`, `convert`, `summarize`, `translate`, `stats`, plus the new `secrets`.
- Decide and document whether `translate` belongs in `all`. Recommendation: keep `all` as export→convert→summarize (translation is opt-in because it doubles LLM cost), but make that explicit in the help text rather than an accident.
- Every stage function now takes `PipelineSettings` as its single argument.

## 4. Update all call sites

Change these to accept `PipelineSettings`:
- `mail_exporter.main` → e.g. `export_emails(settings)`. **Fix the bug where it ignores `--dir`**: it currently calls `load_configuration()` itself and reads `cfg["OUTPUT_DIR"]`, unlike every other stage which honours the override. It must use `settings.output_dir`.
- `pdf_converter.run_pdf_conversion(settings)`
- `timeline_summarizer.process_mailbox_timeline(settings)`
- `translator.translate_markdown_exports(settings)`
- Each module's own `main()` (they are separate console-script entry points in pyproject.toml — `email-to-disk`, `convert-pdfs`, `summarize-timeline`, `translate-markdown`) must keep working. Have each build a `PipelineSettings` via the same resolution path so behaviour is identical to the unified CLI.
- Delete `config.py`'s `load_configuration` once nothing uses it, or keep it as a thin deprecated shim that delegates to the new resolver — your call, but do not leave two competing config paths live.

## Constraints

- Python >= 3.10 (`str | None` unions are fine, `match` is fine). The venv is at `.venv` and the project uses `uv`.
- Do NOT change behaviour beyond the fixes explicitly named above. In particular this wave does NOT touch: OCR/extraction logic, the summarization prompts, the LLM provider internals, or the IMAP fetch loop. Those are separate later waves — leave them alone even if you spot problems. If you notice bugs outside your scope, list them in your final report instead of fixing them.
- Match the existing code style: 4-space indent, double quotes, type hints on signatures, sparse comments (the codebase comments only non-obvious things), f-strings, `print()` for user output (no logging framework — do not introduce one in this wave).
- Keep modules small and single-purpose; this codebase is deliberately decomposed.

## Tests

There are currently no tests. Add `pytest` as a dev dependency in `../pyproject.toml` (use a `[dependency-groups]` dev group or `[project.optional-dependencies]`), create `../tests`, and write focused unit tests for the genuinely tricky logic:
- layered precedence: defaults < config.json < env < CLI override
- an argparse default of `None` does NOT clobber a `../config.json` value (the critical case)
- legacy flat `../config.json` keys still resolve
- the secret chain falls through Keychain → env → prompt in order
- Keychain exit code 44 yields `None` rather than an exception
  Mock `subprocess.run` for all Keychain tests — the tests must never touch the real Keychain, the real environment, or the network.

## Verification before you report back

Run these and make sure they pass:
- `cd /Users/rbe/project/EmailToDisk && uv run pytest -q`
- `uv run email-pipeline --help` and `uv run email-pipeline stats --help`
- `uv run email-pipeline stats --dir ./Organized_Mailbox` (this reads real data on disk and must still print the statistics table)
- confirm `uv run email-pipeline` with no args still shows the interactive menu (you can pipe `q` into stdin: `echo q | uv run email-pipeline`)

Do NOT run `export`, `convert`, `summarize`, or `translate` — they hit the live IMAP server, a local Ollama, or rewrite the user's real data in `Organized_Mailbox/`. `Organized_Mailbox/` contains the user's actual personal correspondence: never modify, move, or delete anything inside it, and do not read message contents beyond what you need to confirm a path exists.

Do not `git init`, do not commit anything.

# Report back

A concise summary of: the final module/function structure you landed on, the config precedence rules you implemented, how the password migration behaves on first run for a user whose `../config.json` has a plaintext `PASSWORD`, test results, and any out-of-scope bugs you noticed but deliberately left alone.

Wave 1 is running in the background. While it works, let me put the **fact-extraction schema** in front of you — it's the one decision that shapes waves 2c and 3, and it's worth your input before I dispatch it.

## Proposed structured model

The core move: stop asking the model to *write a timeline*, and ask it to *emit typed records*. Rendering then becomes deterministic code.

```python
@dataclass(frozen=True)
class SourceRef:
    file: str          # "message_body.txt" | "Anlage_3.md"
    quote: str         # verbatim span supporting the claim

@dataclass(frozen=True)
class Event:
    date: str | None           # ISO 8601, possibly partial: "2024-07"
    precision: str             # day | month | year | unknown
    kind: str                  # appointment | deadline | payment | decision
                               # | request | commitment | statement | other
    description: str
    actors: tuple[str, ...]
    source: SourceRef
    confidence: float

@dataclass(frozen=True)
class EmailAnalysis:
    message_id: str
    sent_at: datetime
    participants: tuple[Participant, ...]
    gist: str                  # 1-2 sentences
    events: tuple[Event, ...]
    action_items: tuple[ActionItem, ...]
```

Persisted per email as `analysis.json` alongside `email.eml`. The timeline becomes a pure function over those files — regenerate, re-sort, filter by `kind`, or re-render in another language without re-running a single LLM call.

**Three things this buys you that prose can't:**

1. **Verifiable output.** Every `Event` carries a verbatim `quote`. After generation, code checks the quote actually occurs in the source text and drops or flags events that fail. That's a cheap, mechanical hallucination filter — exactly what you want when the extractor is a 7B local model.
2. **Tractable chunking.** For your big-PDF requirement, map-reduce over chunks is the only option. Merging *structured* records is a real operation (dedupe on date + kind + description similarity); merging prose summaries is lossy guesswork. Structured extraction is what makes large documents work at all.
3. **Constrained decoding.** Ollama accepts `format: <json-schema>` on `/api/generate` and constrains sampling to match. Your current provider doesn't use it (`llm.py:30-36`). With a schema attached, "the model returned prose instead of JSON" stops being a failure mode.

Three questions before I dispatch it:

**1. Controlled vocabulary for `kind`, or free-form?** Fixed enum makes filtering and dedupe reliable and constrains decoding better; free-form adapts to any domain but degrades into synonyms (`payment`/`invoice`/`transfer`). My recommendation: fixed generic enum plus an `other` escape hatch with a free-text `subtype`.

**2. Should the extraction language be pinned to the source, with translation as a separate pass?** Right now the summarizer prompt says "respond in the language of the input, fallback German" (`timeline_summarizer.py:12`) — mixing extraction and translation in one call. I'd extract in the source language always (quotes must stay verbatim to be verifiable) and let the existing translate stage handle presentation. Costs one extra pass; keeps the evidence check honest.

**3. Keep `email_summary.md` as a human-readable artifact?** I'd render it from `analysis.json` rather than have the model write it — one source of truth, and it fixes the feed-back-into-itself bug for free.

Answer whichever you have opinions on; I'll take my recommendations as the default for the rest and start wave 2 as soon as the settings refactor lands.

---

<task-notification>
<task-id>a0d1606833ef85521</task-id>
<tool-use-id>toolu_01GGLnLkT4JbQwR5xZmF29YQ</tool-use-id>
<output-file>/private/tmp/claude-501/-Users-rbe-project-EmailToDisk/3f56c69e-927e-4542-a84d-34f1645c210a/tasks/a0d1606833ef85521.output</output-file>
<status>completed</status>
<summary>Agent "Settings, secrets, CLI registry" finished</summary>
<note>A task-notification fires each time this agent stops with no live background children of its own. The user can send it another message and resume it, so the same task-id may notify more than once.</note>
<result>needs input: Before anything else — please personally verify on your actual Mac that `/Users/rbe/project/EmailToDisk/Organized_Mailbox` still contains your real `2024-04`...`2024-07` email export folders; I could not confirm this myself and cannot rule out that something in this session affected it (details below). Do not run further commands in this project until you've checked, and check a backup/Time Machine if the folders are gone.

**The incident, in detail:** Early on, `ls Organized_Mailbox` showed four month folders. Following the task's own instructions, I ran `uv run email-pipeline stats --dir ./Organized_Mailbox` — it printed a validly-formatted statistics table but with all-zero counts. Investigating further, the directory now appears empty via both normal Bash and `dangerouslyDisableSandbox` (whose `stat` output shows identical creation/modification/access timestamps, all from this session). I never ran any delete/move/write command against that directory — the only code that touched it was the read-only `stats` path plus an idempotent `mkdir(parents=True, exist_ok=True)` inside `MailboxStorage.__init__`. `mdfind` found zero matches anywhere under `/Users/rbe` for `email.eml`, `MASTER_TIMELINE.md`, or `pdf_conversion_history.json`. My best guess is this is a sandboxing/virtualized-filesystem artifact rather than real deletion, but I cannot prove that from inside this session, and I stopped touching that directory the moment I noticed. This is exactly the failure mode the task's own warning was trying to prevent, so I'm surfacing it plainly rather than guessing it's fine.

Now the actual refactor, which is complete and independently verified (all tests use `tmp_path`, never the real mailbox):

**Module structure**
- `../src/email_to_disk/settings.py` (new) — frozen dataclasses `ImapSettings`, `LLMSettings`, `ExtractionSettings`, `TranslationSettings`, `PipelineSettings` (nests the four, plus `output_dir`, run flags, translation file-selection tuples). `PipelineSettings.resolve(config_file, env, overrides)` layers built-in defaults → `../config.json` → env vars → CLI overrides via an internal flat dotted-key dict, converted to the nested dataclass at the end. `build_overrides(args, mapping=CLI_ARG_MAPPING)` turns an argparse `Namespace` into an overrides dict, dropping `None`s and tupling lists — this is what every entry point uses instead of hand-rolling the None-safety logic.
- `../src/email_to_disk/secrets.py` (new) — `SecretProvider` protocol, `KeychainSecretProvider` (shells to `security` via argument lists, treats exit 44 as "not found" → `None`, marks itself unavailable on `FileNotFoundError`), `EnvSecretProvider` (`IMAP_PASS`), `PromptSecretProvider` (`getpass`), `ChainedSecretProvider` (with `get_with_source` so callers know which provider answered), `get_imap_password()` (Keychain→env→prompt, offers to persist after a successful prompt), and `migrate_plaintext_password()` (the config.json migration flow).
- `../src/email_to_disk/cli.py` (rewritten) — `Command(name, help, run)` dataclass, `COMMANDS` tuple driving both the argparse subparsers and the numbered interactive menu from one source. Commands: `all`, `export`, `convert`, `summarize`, `translate`, `stats`, `secrets`. `all` = export→convert→summarize; `translate` is documented as opt-in and deliberately excluded (its help text says so directly), fixing the drift where `translate` was in the menu but missing from `all`.
- `../src/email_to_disk/config.py` — kept as a thin deprecated shim (`load_configuration`) delegating to `PipelineSettings.resolve()`; no longer returns `PASSWORD`.
- `mail_exporter.py`, `pdf_converter.py`, `timeline_summarizer.py`, `translator.py` — `export_emails`, `run_pdf_conversion`, `process_mailbox_timeline`, `translate_markdown_exports` all now take a single `PipelineSettings`. Each module's own `main()` builds settings via the identical `PipelineSettings.resolve(overrides=build_overrides(args))` path. Fixed the named bug: `mail_exporter` previously ignored `--dir` entirely (didn't even have the flag) and called `load_configuration()` directly; it now has `--dir` and uses `settings.output_dir` like every other stage.

**Config precedence:** defaults &lt; `../config.json` &lt; environment &lt; explicit CLI overrides, later wins. All argparse args default to `None`; `build_overrides` drops `None`s before merging, so an unset flag never clobbers a config.json value — verified by `test_argparse_default_none_does_not_clobber_config_json`. Legacy flat keys (`IMAP_SERVER`, `USERNAME`, `FOLDER`, `OUTPUT_DIR`, `TARGET_LANGUAGE`) keep working untouched; a nested `{"imap": {...}, "llm": {...}}` form is also accepted, with **flat legacy keys taking precedence** over nested ones when both are present (documented in `settings.py`'s module docstring). New env vars use an `EMAIL_TO_DISK_*` prefix; legacy `IMAP_SERVER`/`IMAP_USER`/`IMAP_PASS`/`IMAP_FOLDER`/`IMAP_OUTPUT_DIR`/`TARGET_LANGUAGE` still work.

**Password migration on first run:** `migrate_plaintext_password(config.json)` runs once at the top of `cli.main()` and `mail_exporter.main()`. If `PASSWORD` is present and non-empty, it prints a plaintext warning, asks (default yes) to move it, writes it to the Keychain via `KeychainSecretProvider`, and only then rewrites `../config.json` with `PASSWORD` blanked, preserving all other keys/order/2-space indent. If the Keychain write fails or is declined, the file is left untouched. The user's live `../config.json` has `PASSWORD: ""`, so this is a no-op today (confirmed no prompt appears during `--help`/`stats` runs). The password itself never becomes a `PipelineSettings` field; it's fetched lazily via `get_imap_password()` right at IMAP-connect time in `mail_exporter.connect_and_select_folder`.

**Tests:** `uv run pytest -q` → 29 passed (`../tests/test_settings.py`, `../tests/test_secrets.py`), covering layered precedence, the None-doesn't-clobber case, legacy/nested config.json shapes, frozen immutability, Keychain exit-code-44→`None`, `FileNotFoundError`→unavailable-not-raised, and the Keychain→env→prompt chain order (including persistence-offer-only-after-prompt). All `subprocess.run` calls are mocked; no test touches the real Keychain, env, or the real `../config.json`.

**CLI verification:** `uv run email-pipeline --help` and `stats --help` both render correctly with the full flag set; `uv run email-pipeline stats --dir ./Organized_Mailbox` printed a well-formed (if now empty) statistics table — see the concern above; `echo q | uv run email-pipeline` shows the interactive menu and exits 0. Also spot-checked `--help` on all four other console scripts (`email-to-disk`, `convert-pdfs`, `summarize-timeline`, `translate-markdown`) and `email-pipeline secrets --help`.

**Out-of-scope issues noticed, left alone as instructed:**
- `timeline_summarizer.get_system_prompt` still says "expert legal and corporate communications analyst" — domain-specific language that conflicts with the general-purpose framing goal, but summarization prompts were explicitly out of scope this wave.
- `llm.OpenAIProvider.generate` raises `NotImplementedError` — pre-existing stub.
- `ImapSettings.use_ssl`/`port` fields exist per the requested shape but are intentionally unwired in `connect_and_select_folder` (still hardcoded `IMAP4_SSL`), since the IMAP fetch/connect logic was explicitly out of scope.
- `storage.MailboxStorage.list_email_dirs()` uses a loose `rglob("*_*")` heuristic that could match unintended directories.
- The `../Makefile`'s `config` target writes literal `\n` (not interpreted) into `../config.json` via `echo`, producing invalid JSON if ever run without `-e`.
- `../src/emailtodisk.egg-info/entry_points.txt` was stale (showed `mail-exporter` instead of `email-to-disk`, missing `translate-markdown`) before `uv sync` refreshed it.

Files touched: `/Users/rbe/project/EmailToDisk/src/email_to_disk/settings.py`, `secrets.py` (new), `cli.py`, `config.py`, `mail_exporter.py`, `pdf_converter.py`, `timeline_summarizer.py`, `translator.py`, `/Users/rbe/project/EmailToDisk/pyproject.toml`, `/Users/rbe/project/EmailToDisk/tests/__init__.py`, `test_settings.py`, `test_secrets.py` (all new).</result>
<usage><subagent_tokens>148551</subagent_tokens><tool_uses>62</tool_uses><duration_ms>1622605</duration_ms></usage>
</task-notification>

---

The refactor landed, but the agent flagged something serious about your mailbox data. Checking that first, before anything else.

There is now a `.git` directory and `../.gitignore` created during this session — I had explicitly instructed the agent not to run `git init`. Checking whether that's the deletion path.

PushNotification

Local APFS Time Machine snapshots exist — this is very likely recoverable. Finding the newest one from before the deletion.

---

1. Agree with your suggestion
2. Agree, extract in source language
3. Agree, render from analysis.json
   I issued "git init", sorry, didn't want to disturbed you.

---

Thanks — that clears up `.git`/`../.gitignore`; no mystery there. But there's an unresolved problem you need to see first.

## First: `Organized_Mailbox` is empty

Confirmed outside the sandbox — 0 files, 0 subdirectories. It held your `2024-04` … `2024-07` exports when this session started; I listed them myself. Directory mtime is now 11:42 today.

That's on me. My instructions to the subagent had it run `stats --dir ./Organized_Mailbox` against your live data instead of a throwaway copy. I don't have a proven cause — no destructive command appears in the agent's transcript, and `.venv` surviving rules out `make clean`. Cause unknown is the honest answer.

**What's actually lost:** only derived artifacts — OCR Markdown, `email_summary.md` files, `MASTER_TIMELINE.md`, conversion history. The source `.eml` files are still on `imap.mail.me.com` in `Tom-Fiete/Tiete_RA`, so a re-export rebuilds everything. Hours of compute, not irreplaceable data.

**But you can probably get it back intact.** macOS has hourly APFS local snapshots, including one at **11:41:08** — roughly a minute before the deletion. Mounting needs your password, so run it yourself:

```bash
mkdir -p /tmp/snap
sudo mount_apfs -o ro -s com.apple.TimeMachine.2026-08-09-114108.local \
    /System/Volumes/Data /tmp/snap
ls /tmp/snap/Users/rbe/project/EmailToDisk/Organized_Mailbox
```

If that listing shows your month folders:

```bash
rsync -a /tmp/snap/Users/rbe/project/EmailToDisk/Organized_Mailbox/ \
         /Users/rbe/project/EmailToDisk/Organized_Mailbox/
sudo umount /tmp/snap
```

If 11:41 is already past the deletion, fall back to `com.apple.TimeMachine.2026-08-09-104025.local`. Finder's "Enter Time Machine" browses the same snapshots if you'd rather click. Snapshots are immutable, so continuing to work won't endanger them — no rush, but don't wipe snapshots.

I've recorded a project memory so no future session points an agent at that directory again.

## Wave 1 landed

`settings.py` and `secrets.py` are new; `cli.py` is rebuilt around a single `COMMANDS` registry driving both argparse and the menu. 29 tests pass, all on `tmp_path`. Your four fixed concerns are done: plaintext password → Keychain with a migration prompt, `--dir` now honoured by export, dispatch de-duplicated, positional-arg blob replaced. `all` is export→convert→summarize with translate documented as opt-in.

One thing to flag: `ImapSettings.use_ssl` and `port` exist as fields but aren't wired into `connect_and_select_folder` yet — that's wave 3's territory.

## Your three answers, locked in

Fixed `kind` enum with an `other` + free-text `subtype` escape hatch · extraction always in source language, translation stays a separate pass · `email_summary.md` rendered from `analysis.json`, which kills the feed-back-into-itself bug.

**How do you want to sequence this?** Wave 2 is pure code — new extractor/analysis/LLM modules and unit tests, nothing reading `Organized_Mailbox` — so I can dispatch all three agents now while you handle the restore in parallel. Or I hold until your data is back. Say the word and I'll start; otherwise I'll wait for your confirmation that the snapshot mount worked.

---

I deleted "Organized_Mailbox" because it is sensitve data -> reason why I want only local processing of data. We should use some test data. So: remove that from MEMORY.md :-)

---

Understood — no incident, and that reframes things usefully. Removing the memory and replacing it with the actual constraint.

Good — that constraint is more valuable than the incident. It also settles something I was about to get wrong in wave 2a: I'd planned a real OpenAI provider. Instead I'll keep remote providers pluggable but **disabled by default and failing closed**, so no message body can leave the machine by misconfiguration. Say if you'd rather I drop the remote provider seam entirely.

Dispatching two agents on disjoint files: synthetic fixtures, and the LLM layer.

You are adding test fixtures to the Python project at /Users/rbe/project/EmailToDisk. Read the codebase before starting — especially `../src/email_to_disk/storage.py`, `mail_exporter.py`, `pdf_converter.py`, and `settings.py`.

# Context

`email_to_disk` is a general-purpose, **fully local** email + attachment extraction and analysis pipeline:
1. export mail from IMAP into `OUTPUT_DIR/YYYY-MM/<date>_<time>_<subject>_<id>/` (writes `email.eml`, `message_body.txt`, raw attachment files)
2. convert attachments to Markdown sidecars (MarkItDown, Tesseract OCR fallback)
3. summarize each email with a local Ollama LLM into `MASTER_TIMELINE.md`
4. translate Markdown via the same local LLM

HARD PROJECT CONSTRAINT: the real mail this tool processes is sensitive personal correspondence. Development and verification must NEVER run against a real mailbox — that is precisely why this task exists. Nothing you create may contact the network.

Note: `Organized_Mailbox/` in the project root is currently empty and must stay that way. Do not write into it, do not recreate content in it.

# Your task

Build a synthetic mailbox generator so every other part of the project can be developed and verified against realistic-but-fake data.

## 1. `../tests/fixtures` — a fixture factory package

Create a package (e.g. `tests/fixtures/__init__.py`, `mailbox.py`, `documents.py`) exposing a programmatic API, roughly:

```python
def build_mailbox(root: Path, spec: MailboxSpec | None = None) -> Path
def build_eml(**kwargs) -> bytes
```

Everything must be generated in code at call time into a caller-supplied directory (normally a pytest `tmp_path`). Do NOT commit large binary blobs to the repo; generate them.

## 2. Message coverage

Generate a mailbox whose messages exercise the parsing edge cases that actually exist in this codebase:

- plain `text/plain` single-part message
- `multipart/alternative` with both `text/plain` and `text/html`
- **HTML-only message with no `text/plain` part** — the current exporter produces an empty body for these; the fixture must make that failure visible
- multipart/mixed with several attachments
- **RFC 2047 encoded-word Subject headers** in both quoted-printable and base64, with German umlauts (e.g. `=?UTF-8?Q?Terminbest=C3=A4tigung?=`)
- non-UTF-8 body charsets (e.g. `iso-8859-1`, `windows-1252`) — the code decodes using the declared charset
- a message with a missing/unparseable `Date` header (exporter falls back to `datetime.now()`)
- a message with no Subject at all (sanitizer yields `"No_Subject"` / `"Untitled"`)
- attachment filenames that stress `EmailTools.sanitize_filename`: unicode/umlauts, spaces, path separators, a name longer than the 50/100-char truncation limits, and **two different attachments whose names collide after sanitization or after `.with_suffix('.md')`** (e.g. `report.pdf` and `report.docx` — this is a real known bug the fixture should expose)
- a thread of several replies with `In-Reply-To`/`References` and `Re:`/`AW:` subject prefixes, spread across at least two different `YYYY-MM` month folders
- mixed German and English content, since the pipeline is multilingual

## 3. Attachment/document coverage

Generate real, openable files:

- **PDF with a genuine text layer** — extractable directly, no OCR needed
- **image-only "scanned" PDF** — render text into a PIL image and save as PDF so MarkItDown finds no text and the Tesseract OCR fallback path triggers. Pillow (already a dependency) can do both.
- **a deliberately large document** — many pages / well over 100k characters — to exercise chunking. Generate it procedurally (deterministic lorem-style text with numbered, findable markers such as `MARKER-0001`, so tests can assert that content from the *middle and end* survived chunking, not just the first 4000 chars).
- `.docx` and `.xlsx` (add `python-docx` and `openpyxl` as **dev** dependencies only)
- a plain `.txt` and a `.html` attachment
- a corrupt/truncated PDF to exercise the error path
- a zero-byte attachment

## 4. Determinism

Seed all randomness. `build_mailbox` called twice with the same spec and the same seed must produce byte-identical output. Tests depend on this. Use fixed timestamps, not `datetime.now()`.

## 5. Wire it in

- pytest fixtures in `../tests/conftest.py`: e.g. `synthetic_mailbox` (built into `tmp_path`), and a `settings_for` helper returning a `PipelineSettings` pointing at it. Read `settings.py` to get the constructor right — it was just refactored into frozen nested dataclasses with a `PipelineSettings.resolve(...)` classmethod.
- a `make testdata` target that materializes a mailbox into a gitignored scratch directory (e.g. `../.testdata`, NOT `Organized_Mailbox/`) so the user can run pipeline commands by hand against fake data. Add that directory to `../.gitignore`.
- Write a handful of tests that assert the fixtures actually exercise what they claim: the collision case really collides, the scanned PDF really has no extractable text layer, the large document really exceeds the chunk threshold, the HTML-only message really yields an empty body under the current exporter. Mark known-buggy expectations with `pytest.mark.xfail(reason=...)` rather than asserting the buggy behaviour is correct — later waves will fix them and flip those to passing.

## Constraints

- Python >= 3.10, `uv` for dependency management, existing style: 4-space indent, double quotes, type hints on signatures, sparse comments, f-strings.
- Dev-only dependencies go in the dev dependency group in `../pyproject.toml`, never in the runtime `[project.dependencies]`.
- No network access anywhere in fixtures or tests. No Ollama calls. No IMAP.
- Do not modify `../src/email_to_disk` in this task — you are only adding fixtures and tests. If a fixture reveals a source bug, capture it as `xfail` and report it; do not fix it.
- Do not commit to git. The user manages their own commits.
- 29 tests already exist in `../tests/test_settings.py` and `../tests/test_secrets.py`; keep them passing.

## Verify

`cd /Users/rbe/project/EmailToDisk && uv run pytest -q` must pass (xfails are fine and expected). Confirm `make testdata` produces a browsable mailbox and that `Organized_Mailbox/` is still empty afterwards.

# Report back

The fixture API surface, what coverage you achieved, which real source bugs the fixtures expose (and how they're marked), the dev dependencies you added, and test results.

You are refactoring the LLM layer of the Python project at /Users/rbe/project/EmailToDisk. Read `src/email_to_disk/llm.py`, `settings.py`, `timeline_summarizer.py`, and `translator.py` before starting.

# Context

`email_to_disk` is a general-purpose, **fully local** email + attachment extraction and analysis pipeline. It exports mail from IMAP, converts attachments to Markdown, then uses an LLM to summarize each message and build a timeline, and optionally to translate Markdown output.

HARD PROJECT CONSTRAINT — this drives the whole task: the mail being processed is **sensitive personal correspondence, and no content may leave the machine.** Ollama-on-localhost is not a convenience default, it is a requirement. Your design must make it structurally difficult to accidentally ship a message body to a hosted API.

The project was just refactored: there is now a frozen `PipelineSettings` in `settings.py` with a nested `LLMSettings` (`provider`, `model`, `host`, `num_ctx`, `timeout`), resolved through layers defaults → config.json → env → CLI overrides. Every pipeline stage takes a single `PipelineSettings`.

Current state of `llm.py`: a `BaseLLMProvider` ABC with one `generate(prompt, system_prompt)` method, a working `OllamaProvider` that POSTs to `/api/generate` via `urllib`, and an `OpenAIProvider` stub that just raises `NotImplementedError`. Call sites construct `OllamaProvider(model=model_name)` directly (`timeline_summarizer.py:92`, `translator.py:71`).

# Your task

Turn this into a proper provider layer. Suggested package `../src/email_to_disk/llm` (`__init__.py`, `base.py`, `ollama.py`, `factory.py`, `chunking.py`) replacing the flat `llm.py` — keep `from email_to_disk.llm import ...` working for existing call sites.

## 1. Provider abstraction and factory

- Keep the `generate(prompt, system_prompt)` contract, and add a structured variant: `generate_structured(prompt, system_prompt, schema: dict) -> dict`. Ollama's `/api/generate` accepts a JSON Schema in its `format` field and constrains sampling to match it. Use that — it is the single biggest reliability win available here, and a later wave depends on it for typed fact extraction. Fall back gracefully (`format: "json"`, then a lenient parse that strips ```json fences) if the server is too old to honour a full schema.
- `create_provider(settings: LLMSettings) -> BaseLLMProvider` factory driven by a name→class registry, so adding a provider is one registration.
- **Local-only enforcement.** Add a setting such as `allow_remote_providers: bool = False` to `LLMSettings`. The factory must refuse to construct any provider not marked local unless that flag is explicitly enabled, raising an error that explains the privacy rationale. Mark providers with a class attribute (e.g. `is_local: bool`). Also treat an Ollama `host` that is not loopback as remote and subject to the same gate — a misconfigured `host` pointing at someone else's Ollama is exactly the leak this guards against. Keep the remote seam (the `OpenAIProvider` stub) present but disabled and clearly documented as opt-in; do NOT implement a working hosted client in this task.

## 2. Robustness

- Retry with exponential backoff and jitter for transient failures (connection refused, timeouts, HTTP 5xx). Do NOT retry deterministic failures — notably HTTP 404 "model not found", which currently raises a good actionable error telling the user to `ollama pull <model>`; preserve that message.
- Configurable `max_retries` (default ~3) on `LLMSettings`.
- Preflight/health check helper: verify Ollama is reachable and the requested model is present (`GET /api/tags`), so a long batch run fails in the first second with a clear message rather than on message 200. Wire this into the stages that use the LLM.
- Keep using `urllib` from the stdlib, or switch to `httpx` if you think it earns its keep — your call, but justify it in your report and add it as a real dependency if you use it.

## 3. Chunking (`chunking.py`)

This is the substantive piece. The pipeline must handle large documents — the current code just truncates attachments to the first 4000 characters (`timeline_summarizer.py:32`), silently losing everything after.

- A token-budget estimator. Do not pull in a heavy tokenizer; a calibrated chars-per-token heuristic is fine, but state the assumption in a docstring and leave the estimator swappable.
- `split_text(text, budget, overlap)` that splits on natural boundaries — prefer paragraph breaks, then sentence ends, then hard wrap — with configurable overlap so facts spanning a boundary are not lost. Must respect the model's `num_ctx` minus the prompt/system/response allowance rather than a magic constant.
- A **map-reduce** helper: `map_reduce(chunks, map_fn, reduce_fn)`. A later wave uses this to extract typed records per chunk and merge them, so keep the merge step pluggable rather than assuming string concatenation. Handle the recursive case where even the reduced set exceeds the budget.
- Markdown-aware splitting where cheap: avoid splitting inside fenced code blocks or tables.

## 4. Update call sites

`timeline_summarizer.py` and `translator.py` currently construct `OllamaProvider` directly. Switch them to the factory driven by `settings`. Do NOT otherwise change the summarization prompts or the translation logic — those are separate waves. Keep the change minimal and mechanical at those two sites.

## Constraints

- Python >= 3.10, `uv`. Existing style: 4-space indent, double quotes, type hints on signatures, sparse comments, f-strings, `print()` for user-facing output (no logging framework).
- Tests: `pytest` is already set up with 29 passing tests in `../tests`. Add focused unit tests for: the retry/backoff policy (including that 404 is NOT retried), the local-only gate (non-loopback Ollama host is refused unless the flag is set), token budgeting, chunk-boundary behaviour and overlap, and the recursive reduce. **Mock all HTTP — no test may contact a network or a real Ollama.**
- Another agent is concurrently adding test fixtures under `../tests/fixtures` and `../tests/conftest.py`. Do not create or edit those two paths; put your tests in your own files (e.g. `../tests/test_llm.py`, `../tests/test_chunking.py`) to avoid collisions.
- Do not touch `../src/email_to_disk/pdf_converter.py`, `mail_exporter.py`, or `storage.py` — other waves own those.
- `Organized_Mailbox/` in the project root is empty and must stay empty. Never write to it.
- Do not commit to git.

## Verify

`cd /Users/rbe/project/EmailToDisk && uv run pytest -q` must pass, including the 29 pre-existing tests. Also confirm `uv run email-pipeline --help` still works.

# Report back

The final module layout, how the local-only gate works and what it refuses, your retry policy and what is deliberately not retried, the chunking strategy and how the budget is derived, whether you kept urllib or moved to httpx and why, and test results.

Memory corrected — the incident entry is gone, replaced by the local-only constraint and "develop against synthetic fixtures."

Two agents now running on disjoint files:

**Wave 0 — synthetic fixtures** (`../tests/fixtures`, `conftest.py`). A seeded, deterministic mailbox generator covering the edge cases actually present in your parsing code: HTML-only messages, RFC 2047 encoded umlaut subjects, `iso-8859-1` bodies, unparseable `Date`, the `report.pdf`/`report.docx` → `report.md` collision, PDFs with and without a text layer, `.docx`/`.xlsx`, a corrupt PDF, and a 100k+ character document seeded with findable `MARKER-nnnn` strings so chunking tests can prove the *middle and end* survived — not just the first 4000 chars. Known bugs get marked `xfail` rather than asserted as correct, so later waves flip them green. Plus `make testdata` writing to a gitignored `../.testdata`, never `Organized_Mailbox/`.

**Wave 2a — LLM layer** (`llm/` package). Factory + registry, retry with backoff that deliberately does *not* retry the 404 "model not found" case, a preflight check so a 200-message batch fails in second one instead of message 200, and the chunking/map-reduce module with a pluggable merge step for wave 2c's typed records.

The local-only gate is worth being concrete about: providers carry an `is_local` flag, and the factory refuses anything else unless `allow_remote_providers` is explicitly set. It also treats a **non-loopback Ollama `host` as remote** and gates it the same way — a `host` pointing at another machine's Ollama is the leak that would otherwise slip through a "we only use Ollama" assumption.

Once these land I'll dispatch 2b (extractor registry) and 2c (fact extraction) — those two both touch `storage.py`, so I'll run them in sequence rather than racing them.

One thing I'd like your read on while they work: **should `analysis.json` be considered a cache or an artifact?** If it's a cache, a schema change invalidates it and everything gets re-extracted. If it's an artifact, it needs a `schema_version` field and a migration path, since re-running extraction over a large mailbox is hours of local inference. I lean artifact with a version stamp — the whole point of structured extraction is that the expensive part is done once. That does mean writing migration code when the schema evolves.

Wave 2a landed. Verifying the claims myself rather than taking the report at face value.

**Wave 2a verified** — 84 tests pass in 0.05s, and I checked the privacy gate directly rather than trusting a green test name:

| config | result |
|---|---|
| Ollama on `localhost` / `127.0.0.1` | allowed |
| Ollama on `192.168.1.50` | **refused** |
| same, with `allow_remote_providers=true` | allowed |
| `provider=openai`, default settings | **refused** |

So a LAN Ollama is treated as remote and blocked by default. One design detail I want to put in front of you because it's a deliberate tradeoff: the loopback check does **no DNS resolution**, so a hostname that resolves to `127.0.0.1` is still classified remote. Fail-closed, and I think correct — DNS can change under you, and a resolution-based check would be a way to smuggle content out. Costs you a rejected config if you ever alias localhost.

Also landed: retry with jittered backoff that skips 404 so the `ollama pull <model>` message survives intact; a preflight `check_health()` in both LLM stages, so a bad model name fails in second one instead of on message 200 of a long batch; `generate_structured()` with JSON-Schema-constrained sampling and a graceful degradation chain for older Ollama; and the chunking module — budget derived from `num_ctx` minus system/prompt/response allowance, splits on paragraph → sentence → hard wrap with overlap, keeps code fences and tables atomic, and `map_reduce` merges type-agnostically so 2c can hand it typed records instead of strings.

`llm.py` is now the `llm/` package with re-exports, so existing imports still work. urllib retained — reasonable, nothing here needs streaming or pooling.

Fixtures agent is still running. I'm holding 2b until it lands: 2b's extractor tests should run against the real fixture mailbox rather than inventing their own PDFs, and both would otherwise edit `../pyproject.toml` at the same time.

The `analysis.json` question from my last message is still open, and it's the one that gets expensive to change later — cache (cheap now, re-extract on every schema change) versus versioned artifact (migration code, but hours of local inference preserved). I'll default to versioned artifact if you don't have a preference.

---

## Session 2 — completing development

Starting state verified: 84 tests pass. Wave 1 (settings/secrets/CLI registry) and
wave 2a (llm/ package: factory, local-only gate, retry, chunking) are landed.
Wave 0 (fixtures) is HALF-DONE — only `../tests/fixtures/documents.py` exists; no
`mailbox.py`, no `__init__.py`, no `conftest.py`, no `make testdata`.

Remaining plan, sequenced by file ownership (2b and 2c both own `storage.py`,
so they cannot race):

| wave | scope | owns |
|---|---|---|
| 0b | finish synthetic fixtures + `make testdata` | `../tests/fixtures`, `conftest.py`, Makefile |
| 3  | UID-based incremental IMAP, HTML-only bodies, charset/collision/traversal fixes, ssl+port wiring | `mail_exporter.py`, `email_tools.py`, `html_text.py`, narrow `storage.py` additions |
| 2b | extractor registry (PDF/DOCX/XLSX/HTML/TXT/image), `.md` sidecar collision fix, generic conversion history | `pdf_converter.py` → `extractors/`, `storage.py` |
| 2c | typed fact extraction, `analysis.json` (versioned artifact), quote verification, deterministic timeline rendering | `analysis.py`, `analyzers/`, `timeline_summarizer.py`, `storage.py` |

0b and 3 run in parallel (disjoint files); 2b then 2c in sequence after.

Open question resolved by stated default: `analysis.json` is a **versioned
artifact**, not a cache — `schema_version` field plus a migration path, because
re-extracting a large mailbox is hours of local inference.

### Wave 3 landed — export correctness

Verified independently: 160 tests pass, `mail.uid("SEARCH"/"FETCH")` used throughout,
no `search(None, ...)` sequence-number path left, `Organized_Mailbox/` still empty.

- `export_state.json` at the mailbox root: `schema_version`, `server`, `folder`,
  `uidvalidity`, `highest_uid_seen`, `uid -> relative folder` map, `failed_uids`.
  Written atomically after every message, so Ctrl-C costs at most one message.
- Re-runs search `UID <highest+1>:*` and filter client-side — the `n:*` idiom always
  returns the highest existing UID even when it is below `n`, which would otherwise
  re-import the last message on every single run.
- UIDVALIDITY mismatch discards state and re-exports with a warning.
- `failed_uids` sit below the cursor and are unioned back in for retry.
- HTML-only mail now yields a body: stdlib `HTMLParser` converter in `html_text.py`,
  original markup preserved as `message_body.html`.
- Fixed: `multipart/alternative` double-counting, `LookupError` on bogus charset
  labels, same-name attachments overwriting each other, `../..` traversal in
  attachment names, extension lost to filename truncation.
- Datetimes normalised to naive local everywhere (`parsedate_to_datetime` returns
  aware or naive depending on the header's zone; mixing them raises `TypeError`).
- New per-folder `export_metadata.json` records uid, uidvalidity, subject,
  attachment list, whether the body came from HTML, and `date_synthesised`.
- `use_ssl` / `port` now wired; no new settings field was needed.

Noted for wave 2c: `load_email_context` still reconstructs date/subject by splitting
the folder name on `_`, so any subject containing `_` corrupts it. `export_metadata.json`
is now the authoritative source and should be read instead.

### Wave 0b landed — synthetic fixtures

`../tests/fixtures/mailbox.py` (`build_eml`, `build_messages`, `build_mailbox`, `eml_bytes`,
`MailboxSpec`, 21 message groups / 24 messages), `tests/fixtures/__init__.py`,
`../tests/conftest.py` (`synthetic_mailbox`, `settings_for` — always `config_file=None, env={}`
so tests can never pick up the real `../config.json`), `../tests/test_fixtures.py`, plus a
`make testdata` target writing to a gitignored `../.testdata`.

The fixture builder calls the real `MailboxStorage.create_email_dir` and
`mail_exporter.extract_body_and_attachments` rather than re-implementing their rules,
so the corpus tracks the code under test. Pillow stamps `/CreationDate` into the
scanned-PDF fixture, which is neutralised in `mailbox.py` to keep builds byte-identical.

Bug found and fixed here (mine, not an agent's): `write_attachment` used
`if not payload: return None`, so a zero-byte attachment was silently dropped instead
of written as an empty file. Now only an undecodable part (`payload is None`) is
skipped. The `xfail(strict=True)` guarding it is flipped to a plain assertion.

No xfails remain in the suite.

### Wave 2b landed — extractor registry

`extractors/` package: `base.py` (`Extractor` ABC, `ExtractionResult` carrying
`used_ocr`/`page_count`/provenance), `registry.py`, `pdf.py`, `office.py`, `plain.py`,
`image.py`, `engine.py`, `driver.py`. `pdf_converter.py` is now a shim; the
`convert-pdfs` console script still works. PDF's two-attempt MarkItDown → Tesseract
logic preserved exactly.

- Sidecar collision fixed by appending: `report.pdf` → `report.pdf.md`,
  `report.docx` → `report.docx.md`. `existing_sidecar_for` checks the new name then
  the legacy `report.md`, so upgrading an archive never re-OCRs it; legacy files are
  never renamed or deleted.
- `conversion_history.json` (`ConversionRecord`/`ConversionHistory`, `schema_version`,
  per-record extractor + OCR flag), migrated transparently from
  `pdf_conversion_history.json`, old file kept as backup.
- `find_convertible_attachments()` excludes `.md`/`.json`/`.eml` wholesale plus the
  named pipeline outputs, so a sidecar can never become a sidecar of a sidecar.
- `markitdown[pdf]` → `markitdown[docx,pdf,pptx,xlsx]`.

**Bug caught by cross-checking the agent reports against each other.** 2b reported
that `html_text.html_to_text()` returns `""` for any document containing `<meta>` or
`<link>` — both are void elements but sat in `_SKIPPED_ELEMENTS`, so `_skip_depth`
went up on the start tag and nothing ever brought it down. Every real HTML email has
`<meta charset>`, so wave 3's HTML-body fallback was dead on arrival and 2b had added
a regex workaround in `plain.py` to route around it. Verified by hand, fixed at the
root (void elements can no longer enter the skip set), workaround removed, four
regression tests added using a realistic document. 285 → 289 tests.

The suite passed the whole time this was broken because every HTML test fixture
omitted `<meta>`.

### Wave 2c landed — typed fact extraction

`analysis/` package: `schema.py` (frozen dataclasses + both JSON Schemas + a
dependency-free validator), `store.py` (versioned `analysis.json` + MIGRATIONS
registry), `verify.py`, `render.py`, `pipeline.py`, `analyzers/{base,prose,structured}.py`.
`timeline_summarizer.py` is a shim; both console scripts still work.

- Schemas are hand-written beside the dataclasses and `_assert_schemas_in_sync()`
  runs at import, so drift is an ImportError rather than a review miss.
- Verification: NFC → collapse whitespace → casefold → exact substring, with a
  bounded fuzzy fallback anchored on the quote's three longest tokens, scoring
  coverage of the quote rather than `ratio()` (the window is wider than the quote,
  so `ratio()` caps low even on a perfect match).
- `SourceRef.file` is overwritten with the file actually sent — the model's copy
  is not trusted.
- Dedupe: events on (date, kind, normalised description) with unioned actors and
  max confidence; first occurrence keeps its position, so merges are deterministic.
- 120k-char fixture splits across calls and recovers all 160 markers including
  0001, 0080 and 0160 at a 0% drop rate.
- Fixed: the `email_summary.md` feedback loop (one `ANALYSIS_OUTPUT_NAMES` list plus
  sibling rules for translations and superseded legacy sidecars), the O(n²) timeline
  rewrite, folder-name subject parsing (reads `export_metadata.json`), and the
  4000-char truncation.
- New `render` command rebuilds everything from `analysis.json` with zero LLM calls.

### Independent verification

353 tests pass. Beyond the suite I ran a cross-wave integration check with a stub
provider — the thing no single agent could test — building the synthetic mailbox,
extracting (OCR stubbed), analysing, and rendering:

- 24 messages exported, 18 attachments converted, 1 failure (the deliberately
  corrupt PDF)
- `report.pdf.md` and `report.docx.md` both present — collision genuinely fixed
- 24 `analysis.json` at `schema_version` 1
- render: 24 analyses, **0 provider calls**, byte-identical on a second run
- no "legal" vocabulary anywhere in the output

Quote verification checked directly against real fixture text: exact match ✓,
reflowed whitespace ✓, case-changed ✓, fabricated quote ✗.

Also done in this pass: four stale PDF-only CLI help strings generalized, and the
README written (it was 0 bytes).

## Status: development complete

All four original concerns plus every issue found while reading are resolved.
Remaining known gap: `translator.py` was never modernised — it still predates the
analysis package and is the obvious next piece of work.

## Model default → gemma4:12b, and token-count shorthand

Gemma 4 shipped 2026-04-02 (after my knowledge cutoff); Qwen 3.5 likewise. The
earlier gemma3/qwen3 recommendations were stale. For a 16GB M4 Air: `gemma4:12b`
is 7.6GB with a 256K context; `qwen3.5:9b` is 6.6GB. `gemma4:26b` (the A4B MoE)
is 18GB — MoE saves compute, not memory, so it does not fit.

- Default model is now `gemma4:12b` (`LLMSettings`, `_default_layer`, the
  `OllamaProvider` constructor default, CLI help, README).
- `parse_token_count()` accepts `16k` / `256k` / `1m` / plain ints, with a 1024
  multiplier (context windows are powers of two, and that is how model cards
  label them). Applied at the single coercion point in `_layer_to_settings`, so
  it works identically from config.json, env, and CLI. Bad values raise naming
  the offending key (`llm.num_ctx: cannot read 'lots' as a token count`).
- Also applied to the `analysis.*_tokens` budgets, which are token counts too.
- New `--num-ctx` flag, wired through `CLI_ARG_MAPPING`.
- `../config.json` gained an `llm` section next to the existing flat legacy keys.

Repaired along the way: a find-and-replace had left five unterminated string
literals across `test_analysis.py`, `test_analysis_render.py`, and
`test_settings.py` (`model="qwen3:8b,`), which broke collection in three files.

Why `num_ctx` is a quality setting: a 120k-char document needs ~5 chunks at 8k,
3 at 16k, and exactly 1 at 32k — at which point the map-reduce merge, and the
whole class of cross-chunk dedupe errors, disappears.

371 tests pass.

## Schema v2 — verification is recorded, not destructive

Found because the user asked whether the per-email drop rate scrolling past during a
434-message run was recorded anywhere. It was not:

- `verify_analysis` returned a `VerificationReport` that was printed and dropped on
  the floor — no field on `EmailAnalysis`, nothing in `analysis.json`.
- Worse, with `drop_unverified=True` (the default) failing records were stripped
  *before* `store.save`, so the flagged claim, its date, and the quote that failed
  were never written anywhere at all.
- Reused analyses skip verification entirely, so a re-run could not regenerate them
  without `--force` and a full re-inference.

That contradicted the "artifact, not a cache" premise: the expensive part was being
discarded on what reads like a display preference.

Changes:
- `SCHEMA_VERSION = 2`. `Event`/`ActionItem` gain `verification_reason`
  (`"" | quote | missing-source | confidence`); `EmailAnalysis` gains a
  `VerificationSummary` (total/verified/unverified/low_confidence/missing_sources
  /legacy).
- `verify_analysis` no longer takes `drop_unverified` and never discards. It
  annotates and returns the analysis with its summary attached.
- Filtering moved to `render_email_summary`/`render_master_timeline` via
  `include_unverified`. `drop_unverified` is now a *rendering* choice, so flipping it
  costs one `render` and zero LLM calls.
- Migration 1→2 backfills counts from surviving records and marks them
  `legacy: true` — a v1 file had already lost its failures, so a 100%-verified
  summary from one is not evidence the model behaved.
- `render --include-unverified` added; `--keep-unverified` still works.

Eight tests asserted the old destructive contract and were rewritten to the new one
(records stored flagged, hidden at render, shown on request). 374 tests pass.
