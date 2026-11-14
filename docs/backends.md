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

Now the important part: **where does the scribbling go?** Two designs exist, and this project's two
local backends differ:

- **Ollama** hands back two separate things: a `thinking` field and a `response` field. Scrap paper
  and exam sheet.
- **oMLX** has only one channel. The deliberation and the answer come back in the same stream,
  one after the other. Scribbling on the exam sheet.

The third backend, **`openai`**, is hosted, and used only when a run passes `--remote openai`. It
never asks for thinking: it always sends thinking off, whatever `llm.enable_thinking` says, and
`budget` lists the setting as ignored. Its constrained decoding is `best_effort`: it sends the
schema as `json_schema`, which some hosted models honour and some ignore, and the parser's fallbacks
handle both.

## 4. Why the two settings cancel out on one backend

Put sections 2 and 3 together and the collision is obvious.

The grammar's job is to make anything that isn't valid JSON impossible. Thinking's job is to write
several paragraphs of ordinary prose before the JSON starts.

On **Ollama** they need not collide, because the prose has a field of its own: the grammar can
govern `response` while the scribbling goes on `thinking`. When this project measured it, though,
the grammar applied from the first token, so the model wrote no scribbling at all (section 5 says
what changed in Ollama since, and what this project sends).

On **oMLX** they collide head-on: there is one channel, so a grammar allowing only JSON would
forbid the deliberation from ever being written. Faced with that, the server does not report a
conflict — **it accepts the format and quietly stops applying it.** You asked for a fence and got
the sign on the grass, with nothing saying so.

That is not a hypothetical. It ran for an hour over a real archive
([bug 49](bugs/llm.md)) and cost, in the first 41 messages:

- two messages where the model returned a bare list instead of the required object. Under a grammar
  this is impossible — the fence has no gate for it. Both produced nothing.
- one message that spent its entire token budget deliberating and never finished its JSON.
- roughly eight minutes each, so about 25 of the run's first 64 minutes bought nothing at all.

## 5. So what should I set?

| backend | `llm.enable_thinking` | what you get |
|---|---|---|
| **oMLX** | `false` | Grammar in force. Malformed output impossible. **Use this.** |
| **oMLX** | `true` | No grammar at all, silently. Deliberation can eat the whole budget. |
| **Ollama** | `false` | Grammar in force. This project sends `"think": false` explicitly. |
| **Ollama** | `true` | The same as `false`: the Ollama provider never receives the setting, still sends `"think": false`, and `budget` lists it as ignored. It does change `prompt_id`, so `--redo-changed-prompt` then reads every stored analysis as stale. |
| **openai** (`--remote`) | either | Best effort: the schema is sent, and whether it binds depends on the hosted model. Thinking is always sent off; `budget` lists `true` as ignored and does not fail the grammar check over it. |

Ollama itself can think: the `think` field asks for it, and the deliberation comes back in a
`thinking` field of its own. What this project measured with thinking on *and* a schema
([bug 40](bugs/llm.md), [feature 20](features/20-reading-the-models-reasoning.md)) was no
deliberation at all: the answer was the whole output, filed under `thinking`, with `response`
empty. Ollama's [PR #18479](https://github.com/ollama/ollama/pull/18479), merged on 22 September
2026, applies the schema only to what follows the thinking, in one pass, on both endpoints. Which
release carries it, and what it does to extraction here, has not been measured. Wiring
`enable_thinking` into the Ollama provider waits on that measurement.

The short version: **on oMLX, keep `enable_thinking` off.** You are not choosing between "thinking"
and "no thinking" — you are choosing between "a fence" and "no fence", and the fence is worth more
than the scribbling.

There is a real cost, and it is written down rather than glossed over: thinking off measurably
changes what the model extracts on the test corpus (see [bug 42](bugs/analysis.md)). The trade is
still worth taking, because a shifted result is something you can see and re-run, and a message
that produced nothing is not.

## 6. How to check what you are actually getting

Don't guess, and don't trust this page against your own machine. Ask:

```bash
uv run corpus budget
uv run corpus diag
```

`budget` answers whether constrained decoding is actually on. `diag` records which
binary version produced that answer — the one of provider, model, and version that
the archive cannot recover after the fact.

The second line answers it directly:

```
Backend     constrained decoding: grammar, thinking channel: in_content
```

and if a setting is defeating the grammar, it says so as a failure with the fix:

```
❌ constrained decoding is in force
   the schema is NOT being applied - llm.enable_thinking is on, and deliberation
   defeats xgrammar on this backend: response_format is accepted and not applied
   → set llm.enable_thinking to false
```

That check exists because for a while `budget` printed *"constrained decoding: grammar"* during a
run that had none: it was reporting what the backend is **capable** of rather than what the current
settings **deliver**. Those are different claims, and only the second one is any use to you.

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
   uv run corpus summarize --redo-changed-sources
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
