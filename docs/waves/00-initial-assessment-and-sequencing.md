# Initial assessment and wave sequencing

The first pass over the codebase: the four issues found on an initial read, the user's goals for generalising the pipeline and adding structured extraction, and the three-wave sequencing plan that everything after this file follows. Part of the development log split described in
[`docs/waves/README.md`](README.md); see that index for the full timeline.

---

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
