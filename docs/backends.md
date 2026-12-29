# Which engine, and which settings

Everything else in `docs/` is written for someone changing the code. This one is for
someone **running** it, and it starts from nothing: what the model is actually doing, why two
settings that both sound good cancel each other out, and how to check what you are getting
instead of hoping.

---

## 1. What the model actually does

A language model does exactly one thing: it looks at everything so far and picks the next
small piece of text. Then again. Then again. That's it.

It has no idea that this project wants JSON. When the prompt says *"answer with a JSON object"*,
that is a **request**, in the same way a sign saying "please keep off the grass" is a request. It
usually works. It is not a fence.

For this pipeline that matters more than usual, because the answer is not read by a person — it is
parsed by code that needs particular keys in particular places. An answer that is 99% right is not
99% useful; it is an error.

## 2. Two ways to get JSON: ask, or make it impossible to do otherwise

**Asking** is the sign on the grass. You write "return JSON" in the prompt and hope.

**Constrained decoding** is a fence. Remember that the model picks one small piece of text at a
time, and that it picks from a list of candidates. Constrained decoding crosses candidates off
that list: at every single step, anything that would break the required shape is simply removed
before the model chooses. If the format says the next character must be `{`, then every other
possibility is struck out and `{` is the only thing left.

The model cannot produce malformed output, not because it is being obedient, but because the
alternatives were taken away. This project calls the machinery that does this a **grammar**
(the specific implementation on one of the backends is called *xgrammar*, but the name doesn't
matter).

The difference is the difference between a blank sheet of paper with instructions at the top, and
a form with a box for each field.

## 3. What "thinking" is

Some models are trained to work through a problem in writing before answering — the same way you
might scribble on a scrap of paper before writing your final answer on the exam sheet. This is
usually called *thinking* or *reasoning*, and this project's setting for it is
`llm.enable_thinking`.

It genuinely helps on hard questions. It also produces a lot of text that is **not** the answer.

Now the important part: **where does the scribbling go?** Both local backends hand back two separate
things, scrap paper and exam sheet:

- **Ollama** returns a `thinking` field and a `response` field.
- **oMLX** returns `reasoning_content` and `content`, when the model has a *reasoning parser* in the
  settings of oMLX. Without one it knows only one stream.

The AI service of OrgMe names the model, and `corpus` asks it there. The two backends above are the
local ones. A third kind, a **cloud AI**, is used only when its switch for emailtodisk is on in the AI
settings and a run passes `--remote`. Its constrained decoding is `best_effort`: the schema is sent, some
cloud models honour it and some ignore it, and the parser's fallbacks handle both. Anthropic can think
first. For a cloud AI with the API of OpenAI, `budget` lists `llm.enable_thinking` as ignored.

## 4. How thinking and the grammar work together

The grammar's job is to make anything that isn't valid JSON impossible. Thinking's job is to write
several paragraphs of ordinary prose before the JSON starts. Both work in one call only when the
server knows where the thinking ends, and applies the grammar from there on.

| backend | what it needs | what happens without it |
|---|---|---|
| **Ollama** | version 0.34.4 or newer | the grammar applies from the first token, so there is no thinking, and the answer comes back in the wrong field |
| **oMLX** | a *Reasoning Parser* for the model | the grammar applies from the first token, so there is no thinking |

Neither server reports that as an error. That is why this project checks it: with
`llm.enable_thinking` on, `summarize`, `relate`, `translate`, and `budget` first ask the model one
small question. The run stops when the reply has no reasoning, or no JSON after it, and the message
says what to change.

An older oMLX did worse: it accepted the format and quietly stopped applying it. That ran for an
hour over a real archive and cost about 25 of the first 64 minutes. The same check finds it.

## 5. So what should I set?

| backend | `llm.enable_thinking` | what you get |
|---|---|---|
| **oMLX**, **Ollama** | `false` | Grammar in force, and thinking is switched off in each request. The default. |
| **oMLX**, **Ollama** | `true` | The model thinks first, and the grammar is in force for the answer. |
| **cloud AI** (`--remote`) | either | Best effort: the schema is sent, and whether it binds depends on the cloud model. `true` reaches Anthropic only; for the API of OpenAI `budget` lists it as ignored. |

The switch is the same for both local backends, in `config.json`:

```json
{ "llm": { "enable_thinking": true } }
```

oMLX needs one setting for each model, once: open the admin page of oMLX, open the settings of the
model, and choose its **Reasoning Parser**, such as `qwen_3_5` or `gemma_4`. Then restart oMLX. The
parser cannot be sent with a request.

What it costs:

- **Tokens.** On one synthetic message, Gemma 4 E4B on Ollama wrote 282 tokens with thinking off
  and 1,000 with it on. An archive takes that much longer.
- **Room.** Thinking and answer share `num_predict`. When the thinking leaves no room for the
  answer, the run asks that question once more with thinking off, and prints a line that says so.
  If you see that line often, raise `num_predict`, and `analysis.response_reserve_tokens` with it.
- **A new run.** The switch is part of `prompt_id`, so after a change `--redo-changed-prompt` reads
  every stored analysis as stale.

Whether thinking improves the extraction on your model is a question for the bench
([`corpus-measure`](../.claude/skills/corpus-measure/SKILL.md)), not for this page.

## 6. How to check what you are actually getting

Don't guess, and don't trust this page against your own machine. Ask:

```bash
make corpus ARGS="budget"
make diag
```

`diag` records which binary version produced an answer — the one of provider, model, and version
that the archive cannot recover after the fact. `budget` names the model, says what the backend
can do, and what the switch says:

```
Model       gemma4:e4b (ollama) at localhost:11434
Backend     constrained decoding: grammar, thinking: on
```

With thinking on, `budget` also asks the small question of section 4. If the server or the model
does not do both, it says so with the fix, as `summarize` does:

```
llm.enable_thinking is on, but the model returned no reasoning.
```

When a unit then fails at the token cap, the error itself is the next instrument: it names
characters of JSON *and* of reasoning, the tokens-per-character ratio, and a bounded copy of
the JSON. 8192 tokens with a thousand characters of unparseable JSON is no longer a count you
have to interpret by hand.

## 7. The rest of what `budget` tells you

While you have it open, it checks five other things that are each set independently and have to
agree with each other:

- **`schema fits num_predict`** — the answer format allows up to a certain size; `num_predict` caps
  how much the model may write. If the cap is smaller than the format permits, then any rich
  message will be cut off *by design*, and the resulting error will unhelpfully suggest lowering
  the cap.
- **`timeout covers num_predict`** — how long that many tokens takes at the speed your machine is
  actually running at, measured rather than assumed.
- **`context reserves room for the answer`** and **`context leaves room for a document`** — the
  context window has to hold the prompt, the document, and the answer. All three, at once.
- **`context leaves room for a carried block`** — a chat burst carries the end of the burst before
  it as a block of context. The window has to hold that too, so this repeats the document check
  with that block added to the input: the largest one in the archive, or a representative chat
  block when the archive has none.

It also prints whether the machine is on mains power, because a laptop in energy-save mode is
several times slower and that is not the model's fault. That line exists because two rounds of
investigation went looking for a server problem that turned out to be a power setting.

## 8. An archive that predates these repairs

This section is for someone who ran `export` and `summarize` before the Phase 0 + backfill code
landed, and wants to bring that archive up without losing what was already computed.

**What is canonical and must not be lost:**
`email.eml`, the attachments, `unit_metadata.json`, `analysis.json`, `people.json`,
`chat_state.json`, `export_state.json`.

**What is derived and can be rebuilt for free:**
`MASTER_TIMELINE.md`, `timeline/`, `.index.sqlite3`, `unit_summary.md`, `.sidecars.json`.

**The operational sequence, in order:**

1. **If a run was stopped mid-way:** run `corpus control --clear` before anything else.
   A leftover `.run-control.json` set to STOPPING causes the next `summarize` to exit immediately.

2. **Repair the timeline without model calls:**
   ```bash
   uv run corpus render
   uv run corpus index
   ```
   `render` tops the timeline up from every `analysis.json` on disk — the Phase 0 fix for the
   prune-on-stop bug (A3/A7/C2). `index` rebuilds the query layer. A real run over this archive
   produced 1,384 units (962 chat / 422 mail); index counts were identical before and after
   `render`, which is expected — the index reads analyses, not the timeline.

3. **Mail: nest it, then re-export.**
   Every IMAP stream lives at `<account>/<folder>/` since
   [wave 92](waves/92-every-stream-gets-its-own-directory-from-the-start.md), and `export` refuses
   while mail still lives at the archive root (or under `<folder>/` or `<account>/` alone). That
   refusal (ACQ-1) exists because silent migration is not safe. `corpus nest --dry-run`
   then `corpus nest` (alias `nest-mail`) moves the mail
   ([wave 52](waves/52-the-chat-sat-in-the-same-dated-folder.md),
   [wave 53](waves/53-the-primary-skipped-the-folder-the-others-used.md)), and, since
   [wave 99](waves/99-a-chat-a-scanned-letter-and-a-web-page-shared-one-day-folder.md), chat, file
   and web units at the archive root into `whatsapp/`, `telegram/`, `files/` and `web/` too: those
   trigger the refusal as well, for every import. Re-export writes
   back into existing folders, repairing HTML-only bodies and identity (EXT-4/ACQ-2). Then:
   ```bash
   make corpus ARGS="summarize --redo-changed-sources"
   ```
   only if message bodies actually moved. If `export -v` finds 0 new messages (as it did here at
   resume UID 446), no bodies moved and no re-summarising follows.

4. **Merged HTML mailings (two UIDs, one folder).** `export` will not split a folder it finds
   already merged. Run `dedupe` and `report` to identify them; the first body of a merge is
   gone if the sidecar was overwritten. These require manual inspection, not a pipeline command.

5. **Attachments: run `convert` without `--force`.**
   ```bash
   uv run corpus convert
   ```
   This is the safe backfill. The Phase 0 fix (EXT-1/L11/L12/EXT-2) means `convert --force` no
   longer clobbers a user-authored `.md` file that sits beside a PDF — but a flagless `convert` is
   still the conservative choice: it only extracts what is missing.

6. **Chat: stamp fingerprints from the bodies already on disk.**
   ```bash
   uv run corpus import-chat --backfill-fingerprints --dry-run
   uv run corpus import-chat --backfill-fingerprints
   ```
   That is metadata only — no export, no body rewrite. A later
   `import-chat --from PATH --refresh` then has something to check; without the
   field, `--refresh` will still reconstruct the opening from the bodies and
   refuse if it is a different conversation. Plain `import-chat` without
   `--refresh` does not overwrite.

7. **Relations.** Keep `relations.json` but treat it as unstable until feature I1 (store kind and
   quote beside the ordinal key) is fixed. The 240 verdicts computed before the prompt fix are
   already renamed to `relations.json.superseded-2026-08-21` at the archive root.

8. **`people.json` is irreplaceable** — keep it. It is the one file a full `index` rebuild reads
   back rather than regenerating.

The package-layout pass ([wave 22](waves/22-packages-at-the-top.md)) moved Python
modules. It did not rename or migrate anything in this archive.
