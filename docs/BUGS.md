# Bugs

Findings from three independent read-only audits of the export/IO layer, the analysis/LLM
layer, and extraction/config/CLI/translator. Every finding was reproduced against synthetic
fixtures or throwaway files — nothing was run against a real mailbox. Probe scripts are under
`probe-export/`, `probe-analysis/`, `probe-extract/` in the audit scratch directory.

Grouped by **status** first, severity second, because "what still bites me" is the first
question on a re-run. Open criticals are at the top.

This document was first written while two fix agents were still mid-edit, so it originally
carried 17 entries marked "Fix in flight." Those agents have since finished. Every one of those
17 entries, every entry already marked Fixed, and every Open entry living in a file either agent
touched has since been re-verified by executing its reproduction directly against current
source — not by trusting the fix agents' own claims about what they did. A "Fixed" label below
means the reproduction was re-run just now and produces correct output. Bug numbers are
preserved from the original audits for traceability (into `FEATURES.md` and elsewhere), so
numbering within a section is no longer strictly sequential — status and severity govern order,
not the number.

## Summary

| | Critical | High | Medium | Low | Total |
|---|---|---|---|---|---|
| **Open** | 2 | 4 | 8 | 4 | **18** |
| **Partially fixed** | 0 | 1 | 0 | 0 | **1** |
| **Fixed** | 7 | 5 | 4 | 2 | **18** |
| **Total** | 9 | 10 | 12 | 6 | **37** |

Net over this pass: 16 entries fixed cleanly (14 from the original pass, plus bugs 32 and 33,
re-verified against current `render.py` and moved from Open/Partially-fixed this update), 1 fixed
only in part (the specific reported case is handled, the underlying class is not), 1 entry's
status changed with no behaviour change (bug 30 is now documented as intentional rather than an
oversight, but the functional gap is identical). One entry (bug 15) and four entries in files the
fix agents never touched (bugs 1-4) are unaffected and remain exactly as audited. Two new entries
(36, 37) were opened this update: a risk the entry-33 fix itself creates, and a pre-existing
`schema.py` inconsistency the entry-32/33 fix deliberately left unresolved outside `render.py`.
They were not part of the original three audits, so their numbers are not "preserved from" those
audits the way 1-35 are — they continue the same numbering sequence for traceability going
forward.

## Recurring patterns

Two shapes of bug showed up often enough to be worth naming as a class. Both are now partially
closed by this pass rather than fully closed:

- **Filename-based provenance guessing.** `is_generated_markdown` (bug 19) is now fixed — it no
  longer misclassifies a genuine sidecar as a translation. `translator.py`'s complete lack of an
  exclusion filter (bugs 1 and 2) is untouched and remains the same failure in the opposite
  direction: it still feeds the pipeline's own generated Markdown back into a model as if it were
  untouched input. Two of the three places that guess "did the pipeline write this file?" from a
  filename are now closed or improved; `translator.py` is the one that still isn't. See the
  provenance-tracking idea in `FEATURES.md`.
- **Silent, uncounted loss that looks like success.** Substantially closed. Bugs 17, 18, and 27 on
  the export side, and 21 and 28 on the analysis side, are all fixed: a forwarded message's
  content is inlined rather than dropped, an unclosed `<head>`/`<style>` no longer erases the
  whole body, a degenerate `text/plain` stub no longer suppresses a real HTML body, an unclosed
  code fence or oversized table no longer bypasses chunking, and fuzzy verification no longer
  silently gives up on long documents. Bug 29 is only partially closed: the one real call site
  (`analyzers/structured.py`) now raises and counts a non-dict model payload as a failure instead
  of discarding it silently, but `generate_structured`'s own interface still hands back an
  unchecked payload, so the silent-loss shape still exists at the provider boundary for any
  caller that doesn't defensively check. This was the same failure mode that let the `<meta>`
  regression return `""` for every HTML email while 285 tests stayed green. See the
  coverage-accounting idea in `FEATURES.md`.

---

## Open

### Critical

#### 1. `translator.py` has no exclusion filter — a plain run can overwrite extracted attachment text with its own translation

**Severity:** Critical · **Location:** `src/email_to_disk/translator.py:28-104`, contrasted with `storage.is_pipeline_output` / `is_generated_markdown`

Every other stage excludes the pipeline's own output from being re-read as input. `translate_markdown_exports`'s default traversal (`MailboxStorage.find_markdown_files`) is a bare `rglob("*.md")` with no exclusions at all — it has never heard of `is_pipeline_output`. A plain `email-pipeline translate` with no `--patterns`/`--exclude-patterns` picks up `email_summary.md`, `MASTER_TIMELINE.md`, and every attachment sidecar (`report.pdf.md` — the actual OCR/MarkItDown output). With `--inplace` the translation is written back over the same file, permanently replacing the extracted English text with the model's German output; re-running extraction won't fix it because the sidecar "already exists."

```
find_markdown_files() with no patterns/excludes picks up:
 - 2024-01/2024-01-01_1000_Invoice_123/email_summary.md
 - 2024-01/2024-01-01_1000_Invoice_123/report.pdf.md   <- OCR output, not a translation input
 - MASTER_TIMELINE.md

after translate --inplace: report.pdf.md == '[TRANSLATED-GARBLED-OUTPUT]'
```

**Re-verified:** `translator.py` is unchanged — no import of `is_generated_markdown`/`is_pipeline_output`, no chunking import, no discovery filter. Neither fix agent touched this file.

**Fix:** make `find_markdown_files`'s default traversal (or the translator itself) exclude `is_pipeline_output`/`is_generated_markdown` names by default, and refuse `--inplace` on an attachment sidecar unless explicitly opted in. Probe: `probe-extract/probe3_translator.py`.

#### 2. Translator retranslates its own prior output, destroying it — reachable via plain `--force`, no `--inplace` needed

**Severity:** Critical · **Location:** `src/email_to_disk/translator.py:72-83`

`output_file` is computed as `md_file` itself whenever the stem already ends `_{to_lang}` (defensive, avoids `_German_German.md`). But combined with `--force` disabling the "already exists → skip" check, a routine re-run with `--force` re-processes every previously-translated `*_German.md` file too — feeding already-German content back through the model with `from_lang="English"` and overwriting it in place.

```
already_translated = "report.pdf_German.md" containing the original German translation
settings: force=True, inplace=False
[1/1] Translating: report.pdf_German.md -> report.pdf_German.md
File content after run: '[RE-TRANSLATED GARBAGE - ORIGINAL GERMAN LOST]'
```

**Re-verified:** unchanged, same reasoning as bug 1 — `translator.py` was not touched by either fix agent.

**Fix:** skip any file matching a translation-output pattern from the input set unconditionally, regardless of `--force`; `--force` should only control whether a *new* output overwrites an existing one, never whether an output is fed back in as input. Probe: `probe-extract/probe4_self_translate.py`.

### High

#### 3. `OfficeExtractor`'s container check accepts any valid ZIP, not just a real OOXML document

**Severity:** High · **Location:** `src/email_to_disk/extractors/office.py:26-47`

The module's own docstring says the `zipfile.is_zipfile(path)` guard exists to stop MarkItDown's lenient plain-zip fallback from "happily succeeding" on garbage. But `is_zipfile` only checks "is this a zip," not "is this Office" — no check for `[Content_Types].xml` or `word/document.xml`. Any well-formed non-Office ZIP passes the guard, gets converted, and is recorded as a normal success (`ok=True`, extractor `"office"`, no error) whose content is a listing of the zip's internal filenames, not the document.

```
fake.docx = a ZIP containing only readme.txt
status: converted ok: True extractor: office
text: 'Content from the zip file `.../not_really_office.docx`:\n\n## File: readme.txt\n\n...'
```

**Re-verified:** unchanged — still a bare `zipfile.is_zipfile(path)` check, no `[Content_Types].xml`/part inspection. Not a file either fix agent touched.

**Fix:** after the zip check, verify the container actually looks like OOXML (`[Content_Types].xml` plus the expected part), or inspect MarkItDown's returned converter and reject the generic zip-listing fallback explicitly. Probe: `probe-extract/probe10_valid_zip_not_office.py`.

#### 4. `translator.py` never chunks — a large document silently exceeds `num_ctx` with no error and no warning

**Severity:** High · **Location:** `src/email_to_disk/translator.py:9-25`, contrasted with `llm/chunking.py` (used by both analyzers, never by the translator)

`translate_markdown_content` builds one prompt from the entire file and makes a single `generate()` call, with no length check. The analysis stage explicitly imports `llm.chunking` for exactly this reason; the translator has no chunking path at all. Ollama truncates an over-budget prompt without error — normal HTTP 200, `translated_count` increments as a full success.

```
document: 243,764 chars (~60,941 tokens est.)
default configured num_ctx: 16,384 tokens
exceeds context window: True — grep confirms llm.chunking is never imported by translator.py
```

There is also no `tests/test_translator.py` — zero coverage for this module.

**Re-verified:** unchanged, same as bugs 1 and 2.

**Fix:** route through `llm.chunking` the same way the analyzers do, translating chunk-by-chunk with overlap and reassembling. See the lead item in `FEATURES.md`. Probe: `probe-extract/probe9_no_chunking.py`.

#### 5. `output_dir` containing `~` is never expanded — output silently lands in a literal `./~/...` directory

**Severity:** High · **Location:** `src/email_to_disk/settings.py:492` (`_layer_to_settings`)

`pathlib.Path("~/Desktop/Mailbox")` does not expand `~` — it's a literal path component. `output_dir` is built with a bare `Path(layer["output_dir"])`, and `MailboxStorage.__init__` happily `mkdir(parents=True)`s a directory named `~` next to wherever the process runs. A config using the natural `"OUTPUT_DIR": "~/Desktop/Mailbox_vN"` produces output nobody finds at `~/Desktop/Mailbox_vN`, which reads as data loss.

```
overrides={"output_dir": "~/Desktop/Mailbox_test"}
resolved output_dir: ~/Desktop/Mailbox_test
resolve() gives: /Users/rbe/project/EmailToDisk/~/Desktop/Mailbox_test
```

**Re-verified today** against current `settings.py` — reproduces identically; no `.expanduser()` call anywhere in the file.

**Fix:** call `.expanduser()` wherever a user-supplied path is accepted (`output_dir`, `--dir`, `--files`). Probe: `probe-extract/probe2_tilde.py`.

#### 6. A `../config.json` that is valid JSON but not an object crashes the whole pipeline with a raw `AttributeError`

**Severity:** High · **Location:** `src/email_to_disk/settings.py:306-323` (`_config_layer`)

`_config_layer` only guards against a file that fails to *parse* (`OSError`/`json.JSONDecodeError`). If `../config.json` is a JSON array, string, or number, `data.get(...)` inside `section()` raises `AttributeError` uncaught anywhere in `resolve()` — every entry point dies with a traceback instead of the "Warning: failed to parse" message the malformed-JSON case gets.

```
config.json = ["a", "b", "c"]  -> AttributeError: 'list' object has no attribute 'get'
config.json = "just a string"  -> AttributeError: 'str' object has no attribute 'get'
config.json = 42               -> AttributeError: 'int' object has no attribute 'get'
```

**Re-verified today** with all three shapes against current `settings.py` — every one still crashes with the exact `AttributeError` shown above; no `isinstance(data, dict)` check was added.

**Fix:** after `json.loads`, check `isinstance(data, dict)` and treat non-dict content the same as unparsable JSON. Probe: `probe-extract/probe1_config_shape.py`.

### Medium

#### 7. `--full` re-export of a message with no `Date` header creates a second folder for the same UID

**Severity:** Medium · **Location:** `src/email_to_disk/mail_exporter.py:698` (`existing = None if settings.force else state.path_for(uid)`), `:663-675` (force branch)

A missing `Date` header synthesises a timestamp from `datetime.now()`, which becomes part of the folder name. `--full` sets `existing = None` unconditionally for every UID, so a re-export of the same Date-less message lands in a freshly-named folder every time. The old folder stays on disk and `list_email_dirs()` still returns it, so the message is analysed twice.

```
2026-08-09_1827_Kein_Datum_7
2026-08-09_1845_Kein_Datum_7      <- same UID 7, second folder
state.messages: {'7': '2026-08/2026-08-09_1845_Kein_Datum_7'}
```

**Re-verified today**, reproduces identically. Worth noting explicitly: this is *not* fixed by bug 26's UIDVALIDITY-supersede mechanism — `supersede_exported_dirs` is only called from the `uidvalidity_changed(...)` branch (`mail_exporter.py:671-673`); a plain `--full` re-export with an unchanged UIDVALIDITY takes neither that branch nor any other path that moves the old folder aside. Bugs 7 and 26 were the same underlying shape (a folder name encodes something unstable) but only the UIDVALIDITY trigger got a fix.

**Fix:** when re-exporting a UID already in `ExportState.messages`, reuse its recorded folder rather than deriving a fresh name — regardless of `--force`. Probe: `probe-export/p10.py`.

#### 8. Raw 8-bit bytes in a `filename` parameter become U+FFFD in the attachment name

**Severity:** Medium · **Location:** `src/email_to_disk/mail_exporter.py:408-412` (`write_attachment`), `:564` (`email.message_from_bytes`, default Compat32 policy)

`decode_header_str` handles RFC 2047 encoded words, but a filename sent as raw 8-bit bytes (common from older/misconfigured clients) is already mangled to replacement characters by the time `msg.get_filename()` returns it, because the message is parsed with the default Compat32 policy rather than `email.policy.default` (which does `surrogateescape` and proper RFC 2231 continuations). Content is intact; the name — which `SourceRef.file` cites — is not.

```
header filename="Résumé.pdf" sent as raw UTF-8
get_filename repr: 'R�sum��.pdf'   (survives decode_header_str + sanitize_filename unchanged)
```

**Re-verified today**, reproduces byte-for-byte identically through `write_attachment`.

**Fix:** parse with `email.policy.default`, or re-encode via `latin-1`/`surrogateescape` and re-decode as UTF-8 when it round-trips. Probe: `probe-export/p8.py`.

#### 9. Attachment names that are only an extension, or only dots, lose their suffix and are never converted

**Severity:** Medium · **Location:** `src/email_to_disk/email_tools.py:67` (`sanitize_filename`)

`clean.lstrip(". ").rstrip(" .")` strips the leading dot that makes a name an extension, so `.pdf` becomes the extensionless `pdf` and `.....` becomes `Untitled`. `find_convertible_attachments` dispatches on `Path.suffix`, so the file is silently never handed to an extractor.

```
'.pdf'    -> 'pdf'       (extensionless; never dispatched to a converter)
'..pdf'   -> 'pdf'
'.....'   -> 'Untitled'
```

**Re-verified today**, reproduces identically; no re-attach-extension logic was added.

**Fix:** after stripping leading dots, if the result has no suffix but the original matched an extension pattern, re-attach it (`.pdf` → `attachment.pdf`); fall back to `mimetypes.guess_extension`. Probe: `probe-export/p6.py`, `p7.py`.

#### 10. `migrate_plaintext_password` crashes uncaught if writing `../config.json` fails after the Keychain write already succeeded

**Severity:** Medium · **Location:** `src/email_to_disk/secrets.py:211-212`; invoked unconditionally at `cli.py:280` before *every* command

The Keychain write happens first, then a bare `path.write_text(...)` clears `PASSWORD` from `../config.json` with no `try`/`except`. If that write fails (permissions, read-only mount, an iCloud-sync lock), the exception escapes `cli.main()`, which still runs this migration unconditionally before even inspecting `args.command`. A transient filesystem hiccup while a plaintext password is still present breaks every command, including read-only ones like `stats`.

```
subprocess.run mocked (no real Keychain touched); Path.write_text made to raise on config.json only
CRASHED: PermissionError: Simulated: disk full / read-only filesystem
(password itself not exposed — but the tool is now unusable until the file is writable again)
```

**Re-verified today** by mocking the Keychain write to succeed and `Path.write_text` to raise `PermissionError` — the exception still escapes `migrate_plaintext_password` uncaught, exactly as audited.

**Fix:** wrap the `../config.json` write in `try/except OSError`, print an actionable warning, return `False` instead of propagating; consider skipping the migration for read-only commands. Probe: `probe-extract/probe6_secrets_migrate.py`.

#### 11. Broken symlinked attachments are completely invisible — not converted, not counted, not reported as failed

**Severity:** Medium · **Location:** `src/email_to_disk/storage.py:647` (`find_convertible_attachments`, bare `p.is_file()` filter)

`Path.is_file()` follows a symlink and returns `False` for a broken one, so the entry is dropped before any extractor sees it — not in `all_files`, never in `total_found`, never recorded as `"failed"`, unlike every other failure path in this codebase (corrupt file, zero-byte file, unknown suffix all get an explicit failed `ConversionRecord`).

```
invoice.pdf -> symlink to a file that doesn't exist
find_convertible_attachments found: ['normal.pdf']   (invoice.pdf simply absent; total_found: 1)
```

**Re-verified today**, reproduces identically; still a bare `p.is_file()` filter with no `is_symlink()`/`exists()` branch.

**Fix:** check `p.is_symlink() and not p.exists()` explicitly and emit a failed `ConversionRecord` instead of silently dropping the entry. Probe: `probe-extract/probe5_symlink.py`.

#### 30. `min_confidence` is applied to events but silently ignored for action items

**Severity:** Medium · **Location:** `src/email_to_disk/analysis/verify.py:284-303` (event loop at `:285-286` checks `min_confidence`, action-item loop at `:296-303` does not), `analysis/schema.py:134-140` (`ActionItem` has no `confidence` field)

The event loop applies the `min_confidence` check; the action-item loop doesn't, because `ActionItem` has no `confidence` field at all.

```
min_confidence=0.8, both records citing the same quote:
  event      verified=False reason='confidence' (confidence 0.10)
  actionitem verified=True  reason=''
```

**Re-verified today** — behaviour is byte-for-byte identical to the original report. What changed is documentation, not function: the module docstring (`verify.py:40-44`) now states outright that "`min_confidence` applies to events only, because `ActionItem` carries no confidence field to compare." That converts this from a silent gap into an acknowledged, named limitation, which is worth something, but the setting itself is still not documented at its own definition site (`AnalysisSettings.min_confidence`) as event-only, and `ActionItem` still cannot express low confidence at all.

**Fix:** add `confidence` to `ActionItem` (the schema drift guard will enforce it), or document the setting as event-only at its own definition, not just in `verify.py`'s module docstring. Probe: `probe-analysis/p7_merge_verify.py`.

#### 31. Read-phase timeouts and connection resets are not retried and escape as bare exceptions

**Severity:** Medium · **Location:** `src/email_to_disk/llm/ollama.py:178-226` (`_call`, catches only `HTTPError` at `:201` and `URLError` at `:215`), `:228-237` (`_post`)

`_call` catches `HTTPError`/`URLError` only. `urllib` wraps connect-phase `OSError`s in `URLError`, but an error raised while reading the response body is not wrapped — it propagates as a bare `TimeoutError` or `ConnectionResetError`. With a 600-second timeout against a busy local Ollama, a read-phase timeout is the *most likely* transient failure, and it's the one case with no retry.

```
retry matrix (max_retries=2): 500/503/URLError all retry correctly, 404 correctly does not —
  read TimeoutError            attempts=1  -> TimeoutError: timed out          (should retry)
  socket read error mid-body   attempts=1  -> ConnectionResetError: reset by peer  (should retry)
```

**Re-verified today** against current `_call`/`_post` — no `except (TimeoutError, OSError)` clause exists; both failures still escape after a single attempt.

**Fix:** add `except (TimeoutError, OSError)` to the retry ladder in `_call`. Probe: `probe-analysis/p9_llm.py`.

#### 36. Strict ISO-only date parsing (entry 33's fix) may hollow out the timeline against a German mailbox

**Severity:** Medium · **Location:** `src/email_to_disk/analysis/render.py:47-64` (`_ISO_DATE`, entry 33's fix), `analysis/schema.py:109` (`Event.date` — free text, model-authored)

Entry 33's fix is correct on its own terms: guessing between day-month and month-day order is exactly the gamble the module's own docstring refuses to take. But `EXTRACTION_JSON_SCHEMA` only *asks* the model for ISO 8601 (`analysis/schema.py`) — `date` is still a free-text field, and constrained decoding pushes the model toward the requested format without enforcing it. The user's mailbox is German. If the model transcribes (or copies verbatim from source text) a German `dd.mm.yyyy` date instead of ISO, entry 33's now-strict parser correctly refuses to guess and routes it to Undated Events — the right call for a single ambiguous string, but if it happens often, `## Timeline` in `MASTER_TIMELINE.md` — the pipeline's primary deliverable — ends up thin while `## Undated Events` fills up instead.

This is a **plausible consequence of the entry 33 fix, not an observed defect.** Nobody has yet counted how often the model actually emits German-format dates against real mail; the user is checking the undated count on the current run.

```
diagnostic: count entries under "## Undated Events" vs "## Timeline" in MASTER_TIMELINE.md.
A large fraction of Undated entries whose shown-but-unparsed date reads as dd.mm.yyyy would
confirm this; a small fraction would mean the model already favours ISO closely enough that
this risk didn't materialise.
```

**Fix, if needed:** costs a `render` only, no re-inference — see the `language`-aware
`dd.mm.yyyy` disambiguation idea in `FEATURES.md`.

### Low

#### 12. `<pre>` content loses all indentation, and nested `<pre>` closes early

**Severity:** Low · **Location:** `src/email_to_disk/html_text.py:267` (`_normalise_whitespace`), `:221-223` (`_pre_depth` handling in `handle_data`)

`_pre_depth` correctly suppresses whitespace collapsing during parsing (`handle_data` appends `<pre>` content verbatim when `_pre_depth` is set), but `_normalise_whitespace` then runs `line.strip(" \t")` over *every* line of the finished document — undoing the `<pre>` handling after the fact, regardless of whether that line came from inside a preformatted block. Nested `<pre>` also still emits a stray paragraph break on the inner close.

```
<pre>def f():\n    return 1\n        deeper\n</pre>  ->  'def f():\nreturn 1\ndeeper'   (indentation gone)
<pre>outer <pre>inner</pre> after</pre>              ->  'outer\n\ninner\n\nafter'      (stray break survives)
```

**Re-verified today, and worth flagging explicitly**: `html_text.py` is the same file where bug 18 (the unclosed-`<head>` bug) received a genuine, general, class-level fix this pass — content-model-based implicit closing plus end-of-document text recovery. Bug 12, in the exact same module, was left completely untouched: no sentinel, no character-range tracking, `_normalise_whitespace` still unconditional. This is precisely the pattern this project has hit twice before (the `<meta>` regression): a reported instance in a file gets fixed while a different defect in the same function/module survives because it wasn't the one that was reported.

**Fix:** emit preformatted chunks through a sentinel (or track character ranges) so `_normalise_whitespace` can skip them. Probe: `probe-export/p4.py`.

#### 14. Three of four JSON writers are not atomic

**Severity:** Low · **Location:** `src/email_to_disk/storage.py:464-471` (`save_export_state`, atomic tmp+`replace`) vs `:848-852` (`save_history`), `:858-861` (`write_master_timeline`), `:863-867` (`write_email_summary`)

`save_export_state` uses write-temp-then-`replace` and documents why; `save_history`, `write_master_timeline`, and `write_email_summary` still call `write_text` directly, so an interrupt truncates the file. Bounded damage for conversion history (there's a disk-scan fallback), but the asymmetry looks unintentional.

**Re-verified today** by reading all four functions — the three non-atomic writers are unchanged, no `.tmp`/`replace()` was added to any of them.

**Fix:** factor the temp-file-and-`replace` pattern out of `save_export_state` and reuse it in all four writers.

#### 15. `is_loopback_host` raises `ValueError` instead of returning `False`

**Severity:** Low (crashes with an unrelated traceback; fails closed, not a leak) · **Location:** `src/email_to_disk/llm/ollama.py:24-42`, specifically `:36` (bare `urlparse` call) vs `:39-42` (the `try/except ValueError` that only wraps `ipaddress.ip_address`)

The `try/except ValueError` covers `ipaddress.ip_address` but not `urlparse`. A malformed bracketed host makes `urlsplit` raise, and that escapes the privacy gate's careful error message as a raw `urllib` traceback.

```
'http://[::1'  -> RAISED ValueError: Invalid IPv6 URL   (instead of the gate's own message)
```

**Re-verified today**, reproduces identically — the `try` block still opens after the `urlparse` call, not before it.

**Fix:** wrap the `urlparse` call in the same `except ValueError` and return `False`. Probe: `probe-analysis/p9_llm.py`.

#### 37. `Event.precision` is model-authored and can contradict the `date` string it describes

**Severity:** Low · **Location:** `src/email_to_disk/analysis/schema.py:110` (`Event.precision: str  # day | month | year | unknown`), `:65-77` (`DatePrecision.coerce`, validates only that the value is one of the four enum members, not that it matches `date`), contrasted with `analysis/render.py:104-112` (`_date_sort_key`, which derives precision-like behaviour from parsing `date` itself)

`precision` is a separate free-text field the model fills in alongside `date`, with no cross-check against what `date` actually contains — nothing stops a stored record with `date="2024-07"` and `precision="day"`, or `date="2024-07-15"` and `precision="year"`. The extraction prompt asks the model to keep them consistent (`analyzers/structured.py:74`), but nothing enforces it, and `DatePrecision.coerce` only validates enum membership.

This surfaced while re-verifying entries 32/33: the render fix deliberately made the renderer *independent* of `precision` — sort order, dated-vs-undated placement, and the `⚠️ date not recognised` marker are all derived by parsing `date` itself (`parse_date`), never by reading `precision` — so a contradictory `precision` can no longer produce wrong rendered output. The contradiction in the stored data itself is unresolved, though, and lives in `schema.py`, not `render.py`. Any future direct consumer of `analysis.json` that trusts `precision` at face value (rather than re-deriving it from `date`, the way `render.py` now does) would reproduce a version of entry 33's original bug.

**Fix:** either drop `precision` as a stored field and derive it from `date` on read (a schema 3 change), or validate it against the parsed `date` at verification/storage time and downgrade or flag records where they disagree.

---

## Partially fixed

Findings where the reported case now behaves correctly but the underlying defect class is still
reachable through a case the audits didn't specifically report. Same bar as an Open entry for the
part that's still broken — these are not resolved.

### High

#### 29. `generate_structured` can return a non-dict, and the chunk's records vanish without an error or a counter

**Severity:** High · **Status:** Partially fixed · **Location (fixed):** `src/email_to_disk/analysis/analyzers/structured.py:111-127` (`parse_extraction`) · **Location (still open):** `src/email_to_disk/llm/ollama.py:129-150` (`generate_structured`), `:61` (`_lenient_json_parse`), `src/email_to_disk/llm/openai_provider.py:39` (same interface, same gap)

Originally: all three tiers of the JSON-parsing fallback chain returned `json.loads(...)` unchecked, though the type signature promises `dict`. A top-level array, string, number, or `null` passed through silently; `parse_extraction` used to do `payload if isinstance(payload, dict) else {}`, so the chunk contributed nothing — no exception, warning, or counter.

**What's fixed:** `parse_extraction` now does `if not isinstance(payload, dict): raise TypeError(...)` instead of swallowing the mismatch. This propagates up through `map_reduce`/`extract` (`structured.py:328-332`, uncaught there) to `analysis/pipeline.py`'s `_analyze_one`, which has a broad `except Exception` and counts the chunk in `failed` rather than losing it silently.

```
generate_structured returns a list -> parse_extraction -> RAISED TypeError: Model returned a
  JSON list for a.md, expected an object with the extraction keys.
same for a bare string / number / null -> all four now raise instead of returning {}
```

**What's still open:** the fix landed one layer up, at the sole real consumer, not at the
function whose docstring and type signature promise `dict`. `generate_structured` in both
`llm/ollama.py` and `llm/openai_provider.py` still returns whatever `json.loads` produced with no
`isinstance` check — the interface itself still lies about its return type. Today this is
harmless because `analyzers/structured.py` is the only caller in the codebase, but any future
caller of `generate_structured` that trusts its declared `-> dict` return type (the same
reasonable assumption the original `parse_extraction` made) would reproduce the exact silent-loss
bug this entry describes.

**Fix:** have `generate_structured` itself raise (or unwrap a single-element array) when the
parsed payload isn't a dict, so the contract holds at the boundary and not just at today's one
caller. Probe: `probe-analysis/p9_llm.py`.

---

## Fixed

Every entry below was re-verified by executing its reproduction against current source, not by
trusting a fix report. Ordered by severity, most severe first.

### Critical

#### 17. `message/rfc822` parts without a filename are dropped entirely — forwarded mail vanishes

**Severity:** Critical (was) · **Status:** Fixed, verified in current source

A `message/rfc822` part has maintype `message`, so `collect_body` never used to recurse into it and matched neither `text/plain` nor `text/html` — it returned `("", "")`. `is_attachment_part` only fired on an explicit `Content-Disposition: attachment` or a filename, so "forward as attachment" without either was invisible to `attachment_parts` too. The forwarded body, its attachments, and its headers ended up nowhere but `email.eml`, which no downstream stage parses.

Current source (`mail_exporter.py:287-329`, `sub_message`/`forwarded_text`) recurses into `message/rfc822` explicitly, ahead of the attachment check (`collect_body`, `:368-369`), and inlines the forwarded content into `message_body.txt` behind a literal delimiter:

```
message_body.txt =
See attached forwarded mail.

--- Forwarded message ---
From: sender@orig.com
To: me@x.com
Date: Tue, 1 Jan 2025 09:00:00 +0100
Subject: Kuendigung

Wir kuendigen den Vertrag fristgerecht zum 31.12.2025. Betrag offen: 12.345,67 EUR.
--- End of forwarded message ---
```

**New behaviour worth knowing:** the delimiters are the literal constants `FORWARDED_OPENING = "--- Forwarded message ---"` / `FORWARDED_CLOSING = "--- End of forwarded message ---"` (`mail_exporter.py:287-288`), with `From`/`To`/`Cc`/`Date`/`Subject` reproduced in between (`_FORWARDED_HEADERS`, `:289`). A forwarded message's own attachments are still written to disk as ordinary attachments (`msg.walk()` recurses through the `message/rfc822` part). A forward-as-attachment (named `fwd.eml`) gets *both* treatments — the `.eml` is written to disk **and** its text is inlined into the body — verified directly. Probe: `probe-export/p1.py` (adapted).

#### 18. `html_to_text` returns `""` for any document with an unclosed `<head>` or `<style>` — the email disappears from analysis

**Severity:** Critical (was) · **Status:** Fixed, verified in current source — and the fix is at the class level

Previously `_skip_depth` was raised by `<head>`/`<style>`/`<script>`/`<title>` and only lowered by the matching end tag; `HTMLParser` does no implicit-close inference, so an unclosed `<head>` left the skip region open for the rest of the document and discarded every `handle_data` call.

Current source (`html_text.py:97-259`) is a genuine rewrite, not a single-tag patch: skip regions are tracked as a stack (`_SkipRegion`) closed either by content-model exclusion (`_end_regions_not_holding`, `:129` — any start tag illegal inside the open region's content model closes it, mirroring how a browser implicitly closes `<head>` at the first non-metadata element) or explicitly by its own end tag, **and** anything still open at end-of-document is recovered and re-parsed rather than discarded (`_recover_unbounded_regions`, `:231-254`).

Tested beyond the two originally-reported cases to confirm this generalises rather than patching the reported instance:

```
missing </head>              -> real body text recovered, non-empty
unclosed <style>              -> real body text recovered, non-empty
unclosed <script>             -> real text after the script recovered
unclosed <title> (no <head>)  -> real body text recovered
nested unclosed <head><style> -> real body text recovered
```

All five produce the real body text; none return `""`. This closes the specific case bug 18 reported *and* the class it belongs to — worth stating plainly given this project has twice before fixed one reported instance of an `html_to_text` defect while leaving the mechanism-level bug in place (see bug 12, in this same file, which is the counter-example: still open). Probe: `probe-export/p4.py`, `p5.py` (adapted).

#### 19. `is_generated_markdown` misclassifies genuine legacy sidecars as translations and drops their text

**Severity:** Critical (was) · **Status:** Fixed, verified in current source

Rule 3 used to strip the last `_segment` from a sidecar's stem and, if the remainder named an existing sibling `.md`, call it a translation — which fired on ordinary legacy-named attachments (`Angebot_final.pdf`/`.md`) whose names merely differed by an underscore suffix, including names the exporter's own collision-suffix (`unique_path`) produces.

Current source (`storage.py:193-243`, rule 3) now requires the derived-from candidate to itself demonstrably be a sidecar, via `_sidecar_sources` (`:246-258`) and `_is_superseded_legacy_sidecar` (`:261-270`), rather than merely sharing an underscore-split prefix. All three original repro cases now keep every file:

```
Rechnung.pdf + Rechnung_2.pdf (exporter's own collision suffix): analysed = ['Rechnung.md', 'Rechnung_2.md']   (was: only Rechnung.md)
Angebot.pdf + Angebot_final.pdf (legacy sidecars):                analysed = ['Angebot.md', 'Angebot_final.md']  (was: Angebot_final.md dropped)
Vertrag_German.md (legacy name + language suffix):                analysed = ['Vertrag_German.md']               (was: dropped entirely)
```

Probe: `probe-export/p11.py` (adapted).

#### 20. The fuzzy quote-verification fallback accepted fabricated quotes, including flipped negations and altered amounts

**Severity:** Critical (was) · **Status:** Fixed, verified in current source

The old fallback (`_fuzzy_contains`) scored scattered character coverage against a window three times the quote's width, accepting at ≥0.92 — small enough that inserting "nicht", changing `1.250,00` to `9.250,00`, or stitching two unrelated words together all cleared the bar.

Current source (`analysis/verify.py`) replaces this entirely with a word-alignment near-miss check: `quote_occurs` (`:99`) → `_near_miss_contains` (`:118`) → `_words_align` (`:184`, same word count and order required) → `_within_one_edit` (`:200`, at most one word may differ, by at most one character, with digits matched exactly). All four original false-positive cases are now rejected:

```
negation flipped ("...nicht faellig")   -> rejected
amount 1.250 -> 9.250                   -> rejected (digits compared exactly)
date 15 -> 16 Juli                      -> rejected (digits compared exactly)
stitched far-apart words                -> rejected (word order/count no longer satisfied)
```

Verbatim, reflowed-whitespace, and case-changed quotes are still accepted — no recall was lost tightening this. Probe: `probe-analysis/p2_verify.py`, `p3_verify_quant.py` (adapted).

#### 21. An unclosed code fence or a large Markdown table bypassed chunking entirely; the prompt exceeded `num_ctx`

**Severity:** Critical (was) · **Status:** Fixed, verified in current source

Atomic blocks (fenced code, tables) used to be appended whole under an "integrity wins over strict budget" rule and never split afterward, even though `_split_oversized_block` already had a line-by-line branch for exactly this case — the caller's `is_atomic` short-circuit made it dead code.

Current source (`llm/chunking.py:158`, `_segments_within_budget`) drops that short-circuit: an oversized block is unconditionally passed to `_split_oversized_block` (`:122`), and `_enforce_budget` (`:177`) is now a hard post-condition applied to every chunk `split_text` (`:218`) returns.

```
unterminated fence:  input=31,777 chars, budget=2,000 -> 20 chunks, max chunk = 1,657 chars
large table:          input=20,215 chars, budget=2,000 -> 12 chunks, max chunk = 2,000 chars
```

No chunk exceeds budget in either case (previously the fence case produced a single 31,741-char chunk — 15.9x budget). Note `split_text`'s signature changed since the original audit: `split_text(text, budget_tokens, overlap_tokens=0, *, chars_per_token=...)`. Probe: `probe-analysis/p5_chunking.py`, `p6_e2e.py`, `p6b_table.py` (adapted for the new signature).

#### 22. `merge_results` deleted genuinely distinct events that shared a date, kind, and description

**Severity:** Critical (was) · **Status:** Fixed, verified in current source

The dedupe key used to be `(date, kind, normalised description)` — excluding the quote, amount, and actors — so two different payments on the same day with a generic model-written description ("Zahlung geleistet") collided, and the second record was destroyed with no count or warning.

Current source (`analysis/analyzers/structured.py:155-180`, `_event_key`) now includes the source file and the normalised quote (`normalise_for_matching(event.source.quote)`) in the key, plus `subtype`.

```
two events, same date/kind/description, different amounts and actors:
  merged events: 2   (was: 1, second event silently destroyed)
  kept: quote='Zahlung von 1.250,00 EUR an Mueller'
  kept: quote='Zahlung von 8.900,00 EUR an Schneider'
```

Both events now survive. Probe: `probe-analysis/p7_merge_verify.py` (adapted).

#### 23. `FutureSchemaVersionError`'s guard was defeated by its own caller: the file it refused to read got overwritten

**Severity:** Critical (was) · **Status:** Fixed, verified in current source

`load()` deliberately refuses a newer-schema file; `load_quietly` used to convert that refusal into `None`, and the pipeline treated `None` as "no analysis yet," re-ran inference, and called `store.save()` — replacing the newer file.

Current source adds `load_for_update` (`analysis/store.py:226-244`), returning `(analysis, writable)` so "absent" and "present but unreadable" are distinguishable. `analysis/pipeline.py:89-93` now checks `writable` and leaves the file untouched (counted as `skipped`, not re-analysed) when it's `False`; `load_quietly` (still `None`-collapsing) is only used by the read-only `render_mailbox` path now, never before a `save()`.

```
before: schema_version 999 (simulated future version), real content on disk
store.load_for_update(email_dir) -> (None, False)
"pipeline would SKIP this dir, not overwrite" -> confirmed
after: file on disk byte-identical to before   (was: silently downgraded/overwritten)
```

Probe: `probe-analysis/p11_future_overwrite.py` (adapted).

### High

#### 24. Every message without a `Cc` header gained a phantom recipient literally named `No_Subject`

**Severity:** High (was) · **Status:** Fixed, verified in current source

`decode_header_str` used to return the sentinel `"No_Subject"` for any missing header — correct for `Subject`, wrong for `From`/`To`/`Cc`, all of which called it, and `"No_Subject"` was truthy so `getaddresses(["No_Subject"])` fabricated a participant.

Current source (`email_tools.py:27-51`) gives `decode_header_str` a `default: str = ""` parameter; the `"No_Subject"` sentinel is now passed only at the `Subject` call site (`mail_exporter.py:573-575`). `storage.py:339,342` (`_read_addresses`) call it with no `default`, so a missing `From`/`Cc` decodes to `""` and is skipped.

```
no From, no Cc header:
  sender: ''   recipients: ('Bob <bob@example.com>',)
  header_participants() -> no "No_Subject" participant anywhere
```

Probe: `probe-export/p2.py` (adapted).

#### 25. `decode_part_text` silently deleted every non-ASCII character from a body mislabelled `us-ascii`

**Severity:** High (was) · **Status:** Fixed, verified in current source

The old charset fallback ladder decoded with `errors="ignore"` on the first candidate, so the declared label always "succeeded" by dropping bytes it couldn't map — a body declared `us-ascii` that actually carried UTF-8 lost every accented character and currency symbol silently.

Current source (`mail_exporter.py:226-269`, `_decode_candidates`/`decode_part_text`) tries every candidate with `errors="strict"` first, and — the key change — tries UTF-8 *ahead of* the declared label whenever that label matches `_UNRELIABLE_CHARSET` (`us-ascii` and the single-byte legacy sets, `:50-53`); `errors="replace"` is only a later fallback.

```
us-ascii mislabel -> 'Kündigung: Betrag 12.345,67 € – Grüße'   (was: 'Kndigung: Betrag 12.345,67   Gre')
no charset at all -> 'Kündigung: Betrag 12.345,67 € – Grüße'   (identical either way, as expected)
```

Probe: `probe-export/p3.py` (adapted).

#### 26. A UIDVALIDITY change no longer duplicates the entire mailbox on disk

**Severity:** High (was) · **Status:** Fixed, verified in current source

Previously, state was correctly discarded on a UIDVALIDITY change but nothing removed or superseded the old folders, so `list_email_dirs()` returned both the old and new copies and every message was analysed twice.

Current source adds `MailboxStorage.supersede_exported_dirs` (`storage.py:503-540`) and calls it from `export_emails` exactly when `uidvalidity_changed(...)` is true (`mail_exporter.py:671-673`), moving (never deleting) the previously-exported folders into a hidden holding directory before the new UIDs are issued. `list_email_dirs`/`find_convertible_attachments` both skip any path with a dot-prefixed component (`_is_hidden`, `storage.py:542-548`), so the superseded copy is out of every later stage while remaining on disk for the user.

```
UIDVALIDITY 9000 -> 9001, same 2 logical messages, new UIDs 101/102:
  "Moved 2 superseded message folder(s) into .superseded-uidvalidity-9000/."
  list_email_dirs():            2025-03/..._Rechnung_102, 2025-03/..._Vertrag_101   (2 dirs, not 4)
  raw rglob (incl. hidden):      .superseded-uidvalidity-9000/2025-03/..._Rechnung_2, .../..._Vertrag_1,
                                  plus the two new dirs above
  state.messages:                only the two new UIDs
```

**New behaviour confirmed exactly as expected:** the holding directory is named `.superseded-uidvalidity-<old-uidvalidity>/` (label built as `f"uidvalidity-{state.uidvalidity}"`, `mail_exporter.py:673`, prefixed with the constant `SUPERSEDED_DIR_PREFIX = ".superseded-"` at `storage.py:503`). Nothing is deleted — `Path.rename`, not remove. This mechanism is narrower than bug 7's fix would need to be: it fires only on a detected UIDVALIDITY change, not on every case where a folder name becomes unstable (see bug 7, still Open, for the case it doesn't cover). Probe: `probe-export/p10.py` (adapted).

#### 27. HTML content is no longer discarded whenever a degenerate `text/plain` stub exists

**Severity:** High (was) · **Status:** Fixed, verified in current source

The old HTML→text fallback only fired when the plain body was *entirely* empty, so a placeholder plain part ("please use an HTML-capable reader") always won, and the real HTML content was lost for analysis.

Current source (`mail_exporter.py:436-477`, `prefer_html_rendering`/`_shared_word_fraction`) no longer requires the plain part to be empty — it compares vocabulary overlap and relative length between the plain and HTML-derived renderings, and prefers the HTML rendering when the plain part shares too little vocabulary with it (a placeholder) or is much shorter.

```
message_body.txt -> 'Sehr geehrte Frau Meyer,\n\nwir bieten Ihnen den Vertrag zu 84.500 EUR netto an, gueltig bis 30.04.2025.\n\nMit freundlichen Gruessen'
result: has_html_body=True body_from_html=True body_chars=129
```

The real offer text (amount, validity date) now reaches `message_body.txt`; the placeholder sentence is discarded instead. Probe: `probe-export/p12.py` (adapted).

#### 28. The fuzzy verification fallback no longer silently gives up on large documents

**Severity:** High (was) · **Status:** Fixed, verified in current source

The old 40-occurrence anchor budget was shared across all anchors and never reset; anchors were the quote's three *longest* words, which repeat throughout contracts, so the budget was spent on early irrelevant occurrences and the true match was never reached in a large document — the same quote verified differently depending purely on document length.

Current source (`analysis/verify.py`) ranks candidate anchors by **rarity** in the source rather than length (`_anchor_indices`, `:221-238`, `sorted((len(positions[token]), ...))`), and the `_MAX_ALIGNMENTS = 1000` budget (`:81`) is a local counter reset per `_near_miss_contains` call rather than a single global budget shared across all anchors.

```
95,659-char fixture, quote correct except one dropped character:
  verified against ONLY its own paragraph : True
  verified against the FULL document      : True   (was: False)
```

Same near-miss quote, same verdict regardless of document length. Probe: `probe-analysis/p4_anchor_budget.py`, `p4b_anchor_budget.py` (adapted).

### Medium

#### 16. Schema migration turns non-dict junk records into empty, *verified* events

**Severity:** Medium (was) · **Status:** Fixed, verified in current source

`_migrate_1_to_2` used to map a non-dict record to `{}`, and `event_from_dict` filled in defaults — including `verified=True` — so junk in a v1 file became verified records the renderer printed as `(no description)`.

Current source (`analysis/store.py:110-117`) now checks `isinstance(record, dict)` and skips (with a printed warning) any record that isn't one, rather than materialising an empty one. A non-list `events`/`action_items` value is likewise now caught and replaced with `[]` with a warning (`:105-107`), rather than silently dropped.

```
v1 file events: ["just a string", 42]
-> both entries dropped with: "⚠️  Migration to schema 2: dropping a 'events' entry that is not an object."
-> no fabricated verified=True records
```

Verified by reading and by direct migration of a crafted v1 file.

#### 32. Model-authored text broke the Markdown structure and detached a record from its provenance

**Severity:** Medium (was) · **Status:** Fixed, verified in current source

`_quote_line` used to flatten only the quote; `description`, `actors`, `subtype`, and `date` were interpolated raw. A newline in a model-written description — which happens routinely — turned one bullet into several, or opened a new `##` section, and the following `- source:` line attached to whatever the injected text left behind rather than to the actual event. The same hole was reachable via the `date` field: a model-authored date containing `"2024-07-15\n\n# Fake Timeline Section"` produced a literal injected `#`-heading in `render_master_timeline`'s output too, via `_date_sort_key`'s raw pass-through.

Current source (`render.py:151-183`, `_escaped`/`_code_span`) runs every model-authored field through one of two escaping helpers before interpolation: `_escaped`, for ordinary text, translates the characters that are dangerous anywhere on a line (`` \ ` | < > [ ] * _ ~ ``) and backslash-escapes a leading block-starter character or a leading `1.`/`1)`-style ordered-list marker; `_code_span`, for anything placed inside backticks, widens the fence past the longest backtick run already in the content instead of escaping, because a backslash is literal inside a code span. Nothing is deleted anywhere — the model's original text is recoverable by removing backslashes.

```
eight hostile strings (injected "## " heading, a table row, a fenced code block, an
unterminated backtick, injected bullet lines, an injected ordered list, a raw <script> tag,
and an embedded "# Fake Timeline Section") driven through every field of an Event, ActionItem,
Participant, and EmailAnalysis, then rendered via render_email_summary and render_master_timeline:
  headings present in the output: exactly the renderer's own five (Gist, Participants, Events,
    Action Items, Verification) in the per-message summary, and three (Timeline, Undated
    Events, Messages) in the master timeline - none injected
  ``` code-fence lines in the output: balanced (even count) in every case
```

Two things worth recording alongside this fix, both outside its scope and confirmed still true today:

- `_code_span`'s output still contains a literal `|` if the model wrote one — that's correct for a code span, where a pipe needs no escaping on its own. Harmless today because the renderer emits no Markdown tables anywhere; if one is ever added, its cells must be built with `_escaped`, not `_code_span`, or a pipe inside inline code within a table cell will split the row.
- The prose strategy (`render_email_summary`, taken when `analysis.strategy == "prose"`) still returns `analysis.gist` verbatim, with none of the above escaping applied. That is deliberate, not a gap this fix missed: a prose report has no typed records for structure to break, so there is no structure of the renderer's own for the text to corrupt against. It is pinned by `tests/test_analysis_render.py::test_prose_strategy_summary_is_the_model_text_verbatim` and should stay that way.

Probe: `probe-analysis/p8_render_store.py`.

#### 33. Non-ISO and full-datetime dates sorted to the front of the timeline

**Severity:** Medium (was) · **Status:** Fixed, verified in current source

Originally: unparseable date components became `0` rather than being rejected, so a German
`15.07.2024` sorted as year zero, and a full ISO datetime collapsed to `(2024, 7, 0)`, tying with
a bare month and sorting ahead of `2024-07-01`. A missing date also sorted to `(0, 0, 0)` — the
front of the timeline.

Current source (`render.py:47-112`, `_ISO_DATE`/`parse_date`/`_date_sort_key`) accepts strict ISO 8601 only — `YYYY[-MM[-DD[(T| )hh[:mm[:ss]]][zone]]]` — validated through `datetime.date` for the day component (so `2024-02-30` is rejected, not silently accepted), and refuses to guess at anything else. A date that can't be read this way, including the literal string `"None"`, is routed to the existing Undated Events section in `MASTER_TIMELINE.md` (or shown with the `⚠️ date not recognised` marker in a per-message summary) rather than being assigned a position in the chronology — but the model's original text is still printed, never dropped. Action-item `due` sorting goes through the same `_date_sort_key` now (`_action_item_sort_key`, `render.py:126-127`); it previously used a raw string compare that put `15.07.2024` ahead of every ISO date.

| value | before | after |
|---|---|---|
| `'2024-07-15T09:30:00+02:00'` | `(2024, 7, 0)` — collided with month-only | `(2024, 7, 15, 34200)` |
| `'2024-02-30'` | accepted | rejected as invalid → undated |
| `'15.07.2024'` | `(0, 0, 0)` — sorted ahead of every real date | undated, last |
| `'July 2024'` | `(0, 0, 0)` | undated, last |
| `'03/04/2024'` | `(0, 0, 0)` | undated, last |
| `'None'` (literal string) | `(0, 0, 0)` | undated, last |
| `'2024'` / `'2024-07'` / `'2024-07-15'` | unchanged | unchanged, now 4-tuples |
| missing / `""` | `(0, 0, 0)` | `(9999, 99, 99, 999999)` — undated, last |

Re-verified today by calling `parse_date`/`_date_sort_key` directly against current source for every value above; all match. Probe: `probe-analysis/p8_render_store.py`.

#### 34. Boolean environment-variable overrides used a deny-list, so any unrecognised value enabled the risky setting

**Severity:** Medium (was) · **Status:** Fixed, verified in current source

`EMAIL_TO_DISK_LLM_ALLOW_REMOTE`, `EMAIL_TO_DISK_IMAP_USE_SSL`, and `EMAIL_TO_DISK_ANALYSIS_DROP_UNVERIFIED` all parsed as `value.strip().lower() not in ("0", "false", "no")` — a deny-list. Every other spelling of "no" (`off`, `none`, `disabled`, a typo) was read as **true**, silently enabling the risky path.

```
EMAIL_TO_DISK_LLM_ALLOW_REMOTE='off'        -> allow_remote = True   (as audited)
EMAIL_TO_DISK_LLM_ALLOW_REMOTE='disabled'   -> allow_remote = True   (as audited)
```

Current source (`settings.py:404-419`) uses `_parse_bool_env(raw, *, safe_default)` — an allow-list that falls back to the safe value for that flag on anything unrecognised — at all three call sites (`settings.py:439, 456+`). Re-verified today by reading the current implementation; unchanged since it was already fixed when this document was first written.

### Low

#### 13. `export_metadata.json` recorded `body_from_html: true` alongside `body_chars: 0`

**Severity:** Low (was) · **Status:** Fixed, verified in current source

`body_from_html` used to be set as soon as the HTML branch was entered, before checking whether conversion produced anything, so a total conversion failure was recorded as a successful zero-length body.

Current source (`mail_exporter.py:455-478`, `prefer_html_rendering` + `:489-493`) sets `result.body_from_html = True` only inside the branch that assigns `body = from_html`, and `prefer_html_rendering` itself returns `False` immediately when `from_html` is empty (`:436` onward) — so the flag can no longer be `True` while `body` is empty. A warning was also added for the genuinely-empty case (`:497-501`, `has_html_body and not body`).

```
degenerate/unbounded HTML that legitimately yields no text:
  ExtractionResult(has_html_body=True, body_from_html=False, body_chars=0)
  WARNING: message has an HTML body but no readable text could be extracted from it - no message_body.txt written
```

`body_from_html: true` with `body_chars: 0` can no longer occur. Probe: `probe-export/p5.py` (adapted).

#### 35. No sampling parameters were sent to Ollama, so `temperature=1` applied to a verbatim-quote transcription task

**Severity:** Low (was) · **Status:** Fixed, verified in current source

`generate_structured`/`generate` sent no `options` to Ollama, so the model's own defaults (`temperature=1, top_k=64, top_p=0.95`) governed a task whose entire value proposition is exact, checkable transcription of quotes from source text.

Current source (`llm/ollama.py:93-106, 179-192`) sends `temperature=0.0, top_p=1.0, top_k=0, seed=0` by default, configurable via `LLMSettings`. Re-verified today by reading the current constructor defaults and the `options` dict built in `_call`; unchanged since it was already fixed when this document was first written.

---

## Suspected but unproven

Findings the audits flagged but could not reproduce deterministically. Kept separate so they
aren't mistaken for confirmed defects. Not re-investigated this pass — none live in a file either
fix agent touched in a way that would plausibly have resolved them, and none were reproducible to
begin with.

- **Concurrent runs clobber `export_state.json`.** No lock file; `save_export_state` is
  last-writer-wins. Looks self-healing (dropped UIDs re-export on the next run) — no
  deterministic reproduction constructed. (`bugs-export.md`)
- **`load_export_state` may crash on a valid-JSON state file with wrong field types.**
  `int(data.get("highest_uid_seen", 0))` and the `failed_uids` list comprehension sit outside
  the `OSError`/`JSONDecodeError` guard; the attempted reproduction was short-circuited by an
  earlier check before reaching that code path. (`bugs-export.md`)
- **A `text/plain` body part carrying a `name=` parameter is demoted to an attachment.** No
  content loss — the text still reaches analysis, just misattributed as a document rather than
  the body — judged too marginal to file as a numbered bug. (`bugs-export.md`)
- **Chunk overlap can exceed the configured budget by up to `overlap_chars`** after a flush
  seeds the next chunk without re-checking the budget. With the default 128-token overlap this
  is ~512 chars against a 26k budget; no real overflow observed. (`bugs-analysis.md`)
- **`merge_results` keeps only the first non-empty `gist`**, so a 20-chunk document is
  summarised by its first chunk alone. Looks deliberate rather than accidental — a design
  question, not a bug. (`bugs-analysis.md`)
- **Keychain non-`_NOT_FOUND` exit codes are treated identically to "no password stored."** A
  locked Keychain or a permission error falls through to env/prompt with no diagnostic. This is
  explicitly asserted as intended by `tests/test_secrets.py::test_other_nonzero_exit_code_yields_none`,
  so it reads as a deliberate simplification rather than an oversight — a diagnosability gap, not
  a defect. (`bugs-extract.md`)
- **An attachment literally named `report.pdf.md`** would be classified as pipeline output by
  `is_pipeline_output`'s blanket `.md`-suffix rule and silently excluded — plausible mechanism,
  no full reproduction attempted (too contrived). (`bugs-extract.md`)

## Note on source-report accuracy

`bugs-export.md`'s own header states "3 critical · 4 high · 4 medium · 3 low" (14), but the
13 individual findings in the body are tagged 3 critical / 4 high / **3** medium / 3 low —
an arithmetic slip in the report's own summary line, not in the per-finding severities used
throughout this document. `bugs-analysis.md` and `bugs-extract.md` headers match their bodies
exactly.

## Cleared

Areas the audits specifically probed and found sound, so they don't need re-checking:
IMAP resume/retry after interrupt, path traversal in attachment names, `unique_path` collision
handling, RFC 2047 decoding, the void-element class of `html_text` bug, the local-only privacy
gate (31 crafted bypass attempts, all blocked), chunking content-preservation (no lost markers
at any overlap setting), `reduce_all` termination, JSON round-trip fidelity, rendering
determinism, and Unicode/German casefolding in verification. Full lists are in
`bugs-export.md` and `bugs-analysis.md` under "Probed and found sound" / "What I probed that
turned out fine."

As of this pass, the *implicit-close* class of `html_text` bug (bug 18 — an unclosed `<head>`,
`<style>`, `<script>`, or `<title>` swallowing the rest of the document) joins this list too,
verified general rather than case-specific. The *whitespace-normalisation* class in the same
file (bug 12 — `<pre>` losing indentation) does not; it remains Open above.
