# 43. A word list tells a compound part from a coincidence of letters

One design idea proposed by the project owner, part of the set indexed in
[`docs/features/README.md`](README.md) — read that first for how these ideas rank against each
other.

**Status: PROPOSED.** Nothing is built, and no file in `src/`, `tests/`, `CLAUDE.md` or
`.claude/memory/` was changed for it. Eleven decisions are the owner's ([below](#decisions-for-the-owner));
none is answered on this page. The recommended design (modules 1 to 5) needs **no change to the
local-only rule**. Only module 6, a lookup at an external interface, does, and it comes last.

Where the numbers come from. Three pieces of research feed this page, each by a different hand, and
every figure is labelled with whose run it is:

- **The probe** (a research agent, 22 November 2026): fetched or queried the Wörterbuchnetz API,
  the OpenThesaurus download and the FreeDict pages, and wrote nothing to the repository.
- **The architect's prototype** (a second agent, same day): two read-only runs, one against the gate
  archive's index (`INDEX_VERSION` 17, 10,251 units, 33,283 passages, SQLite 3.53.1) and one against
  the OpenThesaurus text file the probe downloaded.
- **The code map** (a third agent): read the rule, the code and the tests this touches.

The gate archive is template-generated (wave 129), not real mail, and the owner's own archive was
measured by nobody. Code references are by name; line numbers drift.

---

## What was asked for

On 22 November 2026 the owner wrote (translated):

> A dictionary would be great, there are downloads: openthesaurus.de/about/download,
> freedict.org/de/downloads/, woerterbuchnetz.de (DWDS, interfaces documented). That is surely
> helpful for the whole project, not only for audio transcription?

and then, asked whether this should be a feature of its own: "Yes, as feature 43." On the rule he
said:

> Querying a word at an external interface is OK. We soften the rule a little: whichever external
> interface, such as AI models, is used is decided by the user alone. Data stays local, but on
> request it is OK.

The owner did not want the host `danielnaber.de` used as a source ("an investor who is involved in
the dictionaries but offers no interfaces himself"). The OpenThesaurus download page links a German
**full-form word list** (every inflected form of a word, with grammar) that lives on that host.
**It was not fetched, and this page does not propose to fetch it.** Its licence, size and format are
unknown. So inflected forms have, for now, **no source among the three the owner named**
([section 2.2](#22-inflected-forms)).

One correction to what the owner was told earlier in the session: **DWDS's dictionary is available
through the Wörterbuchnetz API**, under the sigle `DWDSWB` (the probe's list of 48 dictionaries
names it; the old Wörterbuch der deutschen Gegenwartssprache, `WDG`, is there too). It is a
lemma-lookup service, not a splitter, and that is why it does not fit the compound problem
([section 2.1](#21-compound-parts)).

The owner's closing question, whether this helps the whole project and not only audio, is answered
here only for `query --text`. Every use below is a use of that command. Whether any other stage
(`relate`, `threads`, the people model) would gain from a dictionary was examined by nobody
([Not established](#not-established-by-anyone)).

## The problem

`query --text` has two passes ([feature 42](42-voice-messages-and-every-sentence-findable.md),
module 8, [wave 129](../waves/129-a-word-inside-a-compound-was-never-found.md)). The word table
finds a word and its prefixes. The trigram table finds the word anywhere inside a longer one and
lists those hits apart as "inside a longer word". The stop list
([wave 130](../waves/130-a-common-word-no-longer-searches-inside-other-words.md)) removed the noise
of function words from the second pass, 15,363 passages to 0, and deliberately left content words
alone, because a wrong entry hides a compound. That wave's finding STOP-F4 recorded what is left.
These counts are the wave's and the architect's, on the gate archive:

| typed word | unrelated "inside" passages | where |
|---|---|---|
| `ende` | 2,556 | übersendet 2,553, senden 2, unveraendert 1 |
| `laut` | 2,457 | erläutert |
| `tag` | 2,224 | Freitag (a real compound, rarely what a search for `tag` means) |
| `amt` | 1 | gesamten |

The same pass must keep real compounds: `frist` in Kündigungsfrist, `verwaltung` in Hausverwaltung,
`zahlung` in Zahlungserinnerung. The trigram table is contentless and knows letters, not morphemes,
so it cannot tell the two apart. Feature 42's decision 2 left option c, "a German decompounding
dictionary", unbuilt and unqueued; this page is that option, written up. The owner also wants
inflected forms (`zahlen`, `zahlte`, `gezahlt`; [bug 122](../bugs/index-and-chat.md) names stemming
as open), synonyms and cross-language search.

## The four uses, and which named source fits which

### 2.1 Compound parts

**Fits: a local word list plus a full-cover split** (the Koehn and Knight method). W contains P as a
part when W can be cut entirely into known words, linking elements (s, es, n, en, e, er) and an
inflection ending, with P as one of the pieces. The test is "can W be explained by the list", so it
can confirm a part and cannot prove a coincidence. The honest labels are "part, by the word list"
and "by letters only".

**The architect's prototype**, on the 95,236 single-token words of the OpenThesaurus download, over
the gate archive's words. These are one agent's runs, not reviewed by a second:

| typed word | word in the archive | passages | prototype verdict |
|---|---|---|---|
| ende | übersendet | 2,553 | not confirmed (correct) |
| ende | senden, unveraendert | 3 | not confirmed (correct) |
| amt | gesamten | 1 | not confirmed (correct) |
| laut | erläutert | 2,457 | not confirmed (correct) |
| tag | Freitag | 2,224 | part (frei + tag) |
| frist | Kündigungsfrist, Widerspruchsfrist | 2,509 | part |
| zahlung | Zahlungserinnerung | 2,444 | part |
| verwaltung | Hausverwaltung | 2,888 | part |
| plan | Lieferplan | 2,423 | part |
| kosten | Reparaturkosten, Gutachtenkosten | 2 | part |
| frist | Fristverlaengerung | 1 | missed: the "ae" spelling is not in the list |
| plan | Planungsbuero | 2 | missed: same reason |

- The inflected compounds Kündigungsfristen and Mietzahlungen are accepted by the rule's design
  (inflection ending, dropped final -e). **The prototype did not run them.**
- One false cover turned up: Nebenkostenabrechnung was accepted for `rechnung` through "Nab(e)".
  The answer is right and the path is wrong, so stem variants need a tight rule and a deny list.
- The archive's 9,363 distinct folded words came from a temporary `fts5vocab` table over
  `passages_fts`, read in 8 ms on a read-only connection (architect).

**Does not fit: Wörterbuchnetz.** The probe ran six compound/part pairs against `DWDSWB`, asking
either for the exact lemma or for `lemmata/*P` and looking for W in the list; both ways gave the same
answers:

| W / P | W is a lemma in DWDSWB | W in the `*P` list (size) | verdict |
|---|---|---|---|
| Kündigungsfrist / frist | yes | yes (79) | compound, correct |
| Mietzahlung / zahlung | yes | yes (92) | compound, correct |
| übersendet / ende | no | no (471) | coincidence, correct |
| Freitag / tag | yes | yes (433) | reads as compound; whether that is wrong is the owner's call, see decision 8 |
| gesamten / amt | no | no (238) | coincidence, correct |
| erläutert / laut | no | no (88) | coincidence, correct |

Five of six come out as a reader would want (the probe scored Freitag as wrong, because frei + tag is
not transparent; the architect keeps it as a part). That looks good and is the wrong reason. The
three coincidences were rejected only because they are **inflected forms, and the API's lemma list
holds no inflected forms**: `zahlte`, `gezahlt`, `übersendet`, `gesamten` and `erläutert` gave no
hit, and neither did the plurals Kündigungsfristen and Mietzahlungen (0 hits each). The same test
would therefore reject genuine inflected compounds and accept a coincidence that happens to be a
lemma. The architect expects Legende and Dividende among the 471 `*ende` lemmata; **nobody checked
that**. Further:

- There is no split endpoint and no lemmatiser; the API answers only "is X a lemma" and "which lemmata
  start, end or contain X".
- A lookup took a median of 0.597 s (15 exact lookups; 0.525 to 1.054 s) and 1.07 to 1.57 s for
  suffix and infix lists, a remote call per candidate, from the probe's sandbox through a proxy.
- No terms of use or licence were found for the API or for DWDSWB and WDG, so whether results may be
  stored is **not established**. About 55 sequential requests drew no throttling and no rate-limit
  header. Only DWDSWB (15 words), WDG (15) and DWB (6) were checked; the other 45 or so dictionaries
  were not.

**Does not fit: the OpenThesaurus download as a plain "is P in the list" test.** It holds about
102k single-token headwords (probe; the prototype used 95,236 of them) and no inflected forms, and it
admits ende, tag, amt and laut everywhere. Only the full-cover rule makes it useful, and the list
is incomplete: Apfelbaum and Kündigungsfrist are not in it.

**Does not fit: the archive's own vocabulary as the list.** The architect tried it; it rejected
Kündigungsfrist, because "Kündigung" never stands alone in the gate archive.

**Freitag stays a part**, because it is a compound and a kind of Tag, so no dictionary removes it.
`tag` keeps its 2,224 passages, now in a list labelled as compounds (decision 8).

**What the search would show: three lists, never mixed.**

1. As a word (unchanged).
2. "Inside a compound, as a part (by the word list)".
3. "Inside a longer word, by letters only", by default as a count naming the words, for example
   "2,556 passage(s): übersendet 2,553, senden 2, unveraendert 1". A flag lists them.

JSON keeps `matched_passages_inside_a_longer_word` as the total and adds `…_as_a_part` and
`…_by_letters_only`, which sum to it, and names the list's path, digest and word count. A missing,
unreadable or `://` list is a note, and everything is labelled letters-only; silence must not read as
"no compound hits". A word the list does not know is kept, as the stop list's rule has it.

### 2.2 Inflected forms

- **Fits: a local full-form list.** The only one the probe saw is the `danielnaber.de` list the
  owner ruled out. **No source among those the owner named fits.**
- **Does not fit:**
  - Wörterbuchnetz and the OpenThesaurus download: zahlte, gezahlt and übersendet are absent.
  - The OpenThesaurus API's `baseform=true` (form to base form, "Fahrräder" to "Fahrrad", JSON only):
    one remote call per word, and its terms require the operator's contact in the User-Agent
    ([decision 6](#6-which-interfaces-may-be-used)). **It was not called.**
  - A Snowball stemmer: the architect's view, from knowledge and not run, is that it does not strip
    `ge-`, so the owner's own example fails.
  - FreeDict: its database lists no forms information.
- **Would show:** a list "other forms of the word", each form named in a note and searched as a whole
  word, never as a hit for the typed word.

### 2.3 Synonyms

- **Fits: the OpenThesaurus download.** 48,599 synonym sets, 202,153 term occurrences, one set per
  line, terms separated by `;`, parenthesised tags such as `(ugs.)`; no ids, no part of speech.
  Licence, from the file's `LICENSE.txt` as the probe quoted it: you may choose LGPL 2.1 or CC BY-SA
  4.0; the data file's own header states only the LGPL 2.1 notice. Reading that for the owner's use is
  the owner's ([decision 11](#11-the-word-list-file)).
- **Limit:** senses are mixed. Ende sits in 10 sets, one with "Wurstzipfel"; Rechnung in 5; Zahlung
  and Ende are polysemous and nothing disambiguates.
- **Would show:** only on `--synonyms`, never by default; each added word named and listed apart ("by
  a synonym: Abrechnung"). Multi-word terms skipped.

### 2.4 Cross-language

- **Fits on paper: FreeDict German–English and English–German.** The download page and database JSON
  claim 517,534 and 460,315 headwords (version 1.9-fd1, 15 April 2022, source TU Chemnitz). **The
  download host was refused by the proxy; nothing was downloaded and the counts are the page's, not
  the probe's.** Its licence is not established (the probe could find none on the pages; "GPL" for the
  TU Chemnitz source is the probe's memory, not verified). It adds no inflection, no splitting and no
  synonyms.
- **Alternative:** a model translating the typed word ([section 3](#3-options-for-the-whole-feature),
  option B).
- **Would show:** a list "by a translation: invoice". How much of any archive is in another language
  was measured by nobody.

## 3. Options for the whole feature

| | A. Local files, query time | B. A plus expansion of the typed word by a named interface | C. Remote oracle per query (Wörterbuchnetz) | D. Index-time enrichment |
|---|---|---|---|---|
| What leaves | nothing | the typed bare words, only on a run with the flag, one request per run | typed word, or archive words for exact lookups | local variant: nothing; remote variant: every distinct archive word (9,363 on the gate) |
| Cached | nothing on disk | nothing on disk | would need a cache; terms unknown | a table in the index |
| `INDEX_VERSION` | 17, no bump | 17 | 17 | 18, with a digest row in `meta` |
| Failure | list missing, unreadable or a URL: a note, everything labelled letters-only | proposed: 5 s total time-out, no retry, no second service; the run stops with one line naming the host | 0.6 to 1.6 s per call; wrong on inflected compounds | remote variant puts `index` on the do-not-run list |
| Tests | `tmp_path` files only | injected fetch; one loopback-server test in the style of `tests/test_import_url_hosts.py` | same as B | injected lookup in the build |

Notes on B. A model is the interface that fits: it covers forms, synonyms and translations of one
word with no data file. A local model needs no rule change, but `query --expand` then makes a model
call, so `query` leaves the "free" list for that flag. Expansions are never mixed into list 1. Model
behaviour on German morphology is unmeasured and would need a bench
([`bench-a-change`](../../.claude/skills/bench-a-change/SKILL.md)) before it ships.

**Recommendation (the architect's): A now, B as the last module, after the owner's decisions.** A
removes the measured residue with nothing leaving the machine. C is slower and, on the probe's own
pairs, right for the wrong reason. The remote variant of D sends near-content off the machine; the
local variant stays in reserve if query time fails its bound.

**How A works without an index bump** (architect, checked on the gate index): the words of the
archive that contain P are classified in Python; the confirmed ones become a plain word-table
`MATCH` (`"kundigungsfrist" OR "widerspruchsfrist"`), AND-ed into the existing inside clause. Counts
stay exact in SQL (2,509 for `frist`) and highlights are whole words. The availability of
`fts5vocab` is asked, not assumed, as `has_trigram` does. Large OR expressions were **not tested**.

## 4. The rule change: a PROPOSAL, not applied

Modules 1 to 5 need no change. Only module 6 does. `CLAUDE.md` and
`.claude/memory/local-only-processing-constraint.md` stay as they are, and the main session makes
the edit once the owner has settled decisions 1 to 4, 6 and 7.

What the softening collides with, from the code map:

- The hard rule names models and a flag (`--remote PROVIDER`). A dictionary service is neither a
  model nor a provider; the gate in `llm/` (`create_provider`, `transport.py`) is typed to model
  providers, so a lookup needs its own opener or a widened one.
- "Free is not read-only" lists `query` and `index` under "no model call and no network".
- The memory file forbids a config or environment opener outright; the owner's "decided by the user
  alone" leaves open whether a standing choice is now allowed (decision 1).
- "Every analysis records where it was computed" has no counterpart for a search, which writes
  nothing (decision 4).

**Proposed `CLAUDE.md` hard rule** (would replace the block that begins "Local by default"):

> **Local by default; remote only on an explicit, per-run request.** Archive content stays on this
> machine. No cloud OCR and no telemetry, ever. Two things may leave it, each only when the operator
> asks by flag on that run, never as a fallback and never from a config default. (1) Content, to a
> hosted model (`--remote PROVIDER`): every analysis records where it was computed (since schema 6),
> so the archive can always answer which of its contents left the machine. (2) The words the operator
> typed into a search, to an external interface (a dictionary service or a model) the operator names
> on that run: no word read from the archive is sent, the run prints which words went to which host,
> and nothing is sent without the flag. Which interface is used is the operator's choice alone; the
> program never picks one, substitutes one or retries elsewhere. Tests remain hermetic and offline
> unconditionally.

Two neighbouring lines would change with it: the do-not-run list gains "`query` with the
external-lookup flag", and "Free is not read-only" reads "`query` (without the external-lookup flag)".

**Proposed addition to the memory file** (after its existing first paragraph):

> Since feature 43 one more thing may leave, on the same terms: the words the operator typed into
> `query --text`, sent to the external interface named by flag on that run. Never a word read from
> the archive, never from config.json or an environment variable, never to an interface the program
> chose. The lookup goes through the same no-proxy, same-host-redirect opener as a provider call,
> prints the host and the words, has a time-out, and a failure is reported, not retried elsewhere.

and to its "How to apply":

> A local word-list path in config.json is not an opener: it names a file, and a value containing
> `://` is refused. Tests of the lookup inject the fetch or serve on 127.0.0.1 behind the resolver
> table and connection guard.

What must keep its guarantee, from the code map: the opener that ignores environment proxies and
refuses a redirect off the host; the banner that names the host and cannot be switched off; no
fallback; no config or environment opener unless decision 1 says so. The module that does the lookup
would join the two gate tests in `tests/test_local_only_gate.py` that forbid a stdlib `urlopen` on a
provider path and a catch-and-retry.

## Decisions for the owner

Each has options and a recommendation (the architect's), and none is decided. A **Decided:**
paragraph goes below a decision when the owner answers. A module that depends on an undecided one
asks before it starts: modules 1 to 5 depend on decision 11 only; module 6 depends on 1 to 4, 6 and 7.
This is also pointed at from [`DECISIONS.md`](../DECISIONS.md#open).

### 1. Per-run flag or standing configuration (module 6)

- **a. Per-run flag only.**
- b. The service is named in config, and a flag still opens it per run.
- c. Config alone opens it.

**Recommendation: a.** "On request" reads as per run, and the memory file,
[feature 35](35-remote-models-on-explicit-request.md)'s first refusal and the gate tests forbid a
config opener. b is acceptable; c reverses feature 35.

### 2. What may be sent (module 6)

- **a. Typed bare words only.**
- b. Also archive words that contain the typed word.
- c. Any archive vocabulary.

**Recommendation: a.** "Data stays local", and archive vocabulary includes names and identifiers. No
recommended design needs b or c.

### 3. Cloud OCR and telemetry (module 6)

- **a. Stay forbidden verbatim; a lookup the operator asked for is not telemetry.**
- b. Cloud OCR or speech also opens on request.

**Recommendation: a.** The owner's sentence speaks of querying a word. Feature 42 says a hosted
transcription engine would first need its own amendment.

### 4. Recording each external lookup (module 6)

- **a. A printed banner plus a JSON field (interface, host, words, time, local or not); nothing
  written.**
- b. As a, plus an appended log file in the archive (a new artifact, and `query` becomes a writer).
- c. Recorded only in a `--save` entry.

**Recommendation: a.** Typed words are not archive contents, so the README's claim that the archive
records every exception holds. A saved query never replays a lookup without the flag.

### 5. Tests stay hermetic and offline

Not an option the architect offers: the suite stays hermetic and offline unconditionally, with a
fetch injected or a loopback server behind a resolver table and a connection guard. **Recommendation:
confirm.** The owner confirms or says otherwise.

### 6. Which interfaces may be used (module 6)

- **a. Model providers through the existing `--remote` gate, on `query --expand`.**
- b. Also dictionary services from a registry.
- c. Any URL.

**Recommendation: a.** No dictionary service the probe tried beats its downloadable counterpart:
Wörterbuchnetz has no stated terms and cannot separate a part from a coincidence, and the
OpenThesaurus API's terms ask for a link, a rate under 60 requests a minute and the operator's
contact in every User-Agent, and ask that bulk use take the download instead. What contact, if any,
goes to a service is the owner's alone.

### 7. When the interface fails (module 6)

- **a. The run stops and names the host.**
- b. Local results with a loud note.

**Recommendation: a.** It matches the gate's fail-closed habit.

### 8. Freitag and its kind (module 1)

- **a. Stays in the compound list.**
- b. A small hand-written list of fixed words moves them to letters-only.

**Recommendation: a.** No dictionary removes it, and whether Freitag under `tag` is noise or an
answer is the owner's to say.

### 9. The letters-only list by default (module 1)

- a. Listed in full.
- **b. A count naming the words, with a flag to list them.**

**Recommendation: b.** Never dropped silently.

### 10. The workshop (module 6)

- **a. Local lists only.**
- b. Also the external opener.

**Recommendation: a.** The workshop's `/api/query` runs `query`, so it would otherwise inherit the
lookup.

### 11. The word-list file (modules 1, 4 and 5)

The architect's proposal: owner-supplied by path (`search.word_list`), not bundled, read in the
OpenThesaurus text format or one word per line; the owner reads the licence for his use and
downloads the file himself. No alternative was offered.

- **a. Confirm as proposed.**
- b. Amend: the owner says what else (for example a bundled file), which would be the first data
  file or dependency the project ships ([features index](README.md): none proposes one).

**Recommendation: a.**

## Modules, in build order

| # | Module | Owner | Acceptance test | Leaves out |
|---|---|---|---|---|
| 1 | Part test at query time: `search.word_list` path setting (mirrors `extraction.asr_model`), new `index/word_list.py` and `index/compound.py`, the vocabulary read, the three lists, notes, JSON keys | pipeline-agent | A new test file with a `tmp_path` list. Confirmed: frist in Kündigungsfrist and Kündigungsfristen, zahlung in Mietzahlung. Not confirmed: ende in übersendet, amt in gesamten, laut in erläutert. Deny list: Legende, Dividende, Spende, Etage, insgesamt. Part plus letters-only equals the old inside total. No file gives today's output plus one note. A `://` value is refused. `test_every_command_dest_is_read` passes. | forms, synonyms, network, index change, first-list prefix noise, a fixed-word list |
| 2 | Gate measurement and a labelled pair fixture ([below](#measuring-it)) | verify-agent | The numbers of that section, re-run independently | any real archive |
| 3 | Record: this page, `docs/artifacts.md` (a file the pipeline reads), README query section, the feature index, a wave page | docs-agent | The review skill's docs-against-code pass | the rule text |
| 4 | `--synonyms` from the same file | pipeline-agent | Rechnung finds a passage holding only "Abrechnung", in its own list with the word named. Without the flag the output is byte-identical. | sense choice, multi-word terms |
| 5 | Other forms, from a local full-form file; begins with an inspection of that file, which needs a source the owner accepts | pipeline-agent, verify-agent measures | zahlen finds zahlte and gezahlt, listed apart. Build time and size stay within the bound if a table is added. | derivation (Zahlung from zahlen) |
| 6 | Rule amendment (main session), then `query --expand` through the provider gate (pipeline-agent) | main session, pipeline-agent | Without the flag no socket is opened. Config and environment cannot open it. The banner names host and words. A time-out stops the run. The module joins the two gate tests named above. | dictionary services, archive words, caching |
| 7 | Cross-language by a local file, only if module 6 measures poorly | pipeline-agent | An English word finds its German passage, listed apart | none beyond the above |

Module 1 alone removes the measured residue.

## Measuring it

**Before** (wave 130 and the architect's run; inside totals): ende 2,556, laut 2,457, tag 2,224, amt
1, frist 2,509, verwaltung 2,888, zahlung 2,444, plan 2,425, kosten 2,533. These are on the
template-generated gate archive.

**After module 1, "better" means:**

- The part list holds 0 of the 5,014 coincidence passages of ende, laut and amt. All are in
  letters-only, each word named.
- The part list for frist, verwaltung, zahlung, plan and kosten loses at most the passages whose word
  the list cannot cover (3 in the prototype, all "ae" and "ue" spellings).
- tag: 2,224 in the part list, stated and not hidden.
- For the 40 content-word queries of wave 130: first lists byte-identical, and part plus letters-only
  equals the old inside total for every query.
- Time added per query with inside hits: median at most 0.3 s; without inside hits, 0. The prototype
  loaded the list in 0.49 s unoptimised. If the bound fails, the list moves into the index
  (`INDEX_VERSION` 18).
- A pair fixture of about 300 hand-labelled generic pairs, none from real mail. Precision of "part" at
  least 0.95 and recall at least 0.90 by distinct word.

The gate archive is weak for this: 9,363 distinct words, three of them containing "ende". The pair
fixture is the real instrument. The thresholds are the architect's proposal, not the owner's.

## Risks

- **Over-acceptance through verb stems and short pieces:** Legende as leg(en) + ende; the
  "Nab(e)" cover in the prototype. Needs a strict stem rule, a minimum piece length and the deny list.
- **Under-acceptance:** names, new compounds and "ae"/"ue" spellings stay letters-only, which is why
  that list is counted and named, not dropped.
- **Folding:** "laut" equals "läut" after folding, and the part test inherits it. The same holds for
  OpenThesaurus's own search, which treats umlauts as their plain letters.
- **Load time** 0.49 s (prototype). **Large OR expressions:** untested.
- **Model expansion:** not deterministic, unmeasured for German morphology on a local model.
- **Drift:** a hosted service's answers change under the same name
  ([feature 35](35-remote-models-on-explicit-request.md) names the same problem for models).
- **A licence read wrongly.** The OpenThesaurus text file offers LGPL 2.1 or CC BY-SA 4.0; the
  other two sources state nothing the probe could find.

## What it deliberately leaves alone

- **The first list.** Prefix noise there is not touched.
- **The stop list**, which keeps acting at query time and needs no `INDEX_VERSION` change.
- **The index.** Option D is held in reserve and not chosen.
- **`danielnaber.de`**, by the owner's wish. No fetch is proposed.
- **A bundled data file or a dependency.** The list is the owner's to supply (decision 11).
- **Caching of any lookup result**, since terms are unknown.
- **Whether `query` stays free.** Only module 6 moves it, and only with the flag.

## Not established by anyone

- The terms of the Wörterbuchnetz API and of the DWDS data, and whether storing results is allowed.
- Lemma presence in the other 45 or so Wörterbuchnetz dictionaries; the `kwic` endpoint was not
  called; fulltext was called once, on DWB.
- The licence and contents of FreeDict German–English (the host was refused; the headword counts are
  the page's claim).
- The licence, size and format of the full-form list (not fetched).
- The behaviour of the OpenThesaurus API (not called, because its terms require contact details in
  the User-Agent and the probe sent none).
- Whether Legende and Dividende are among Wörterbuchnetz's `*ende` lemmata (the architect's
  expectation).
- Whether Snowball strips `ge-` (the architect's recollection).
- Quality of FreeDict's translations for any test word.
- Anything about a real archive: both runs used the template-generated gate archive.
- Whether any use outside `query --text` would gain from a dictionary.

**Only the owner can:** run the measurements on a real archive; read the licences as they apply to
him and download the files; decide what contact, if any, goes to a service; settle decisions 1 to 11.
