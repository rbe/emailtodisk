# 43. A word list tells a compound part from a coincidence of letters

One design idea proposed by the project owner, part of the set indexed in
[`docs/features/README.md`](README.md) — read that first for how these ideas rank against each
other.

**Status: PARTLY BUILT.** Modules 1 and 4 are built ([wave 133](../waves/133-a-word-list-can-say-a-compound-part-and-a-coincidence-apart.md),
[wave 134](../waves/134-a-synonym-is-listed-apart-and-names-the-word-it-stands-for.md)),
**under the recommendations for decisions 8, 9 and 11, which the owner has not decided**; each is
reversible ([What shipped](#what-shipped)). Module 2 exists only as the reviewers' fixtures, outside
the repository; module 3 is this record; module 5 needs a source of word forms the owner accepts;
module 6 needs decisions 1 to 4, 6 and 7 and the rule amendment; module 7 depends on module 6. Eleven decisions are the
owner's ([below](#decisions-for-the-owner)); none is answered on this page, and the six that govern
module 6 (1 to 4, 6 and 7) are untouched. The recommended design (modules 1 to 5) needs **no change
to the local-only rule**. Only module 6, a lookup at an external interface, does, and it comes last.
Modules 1 and 4 added no network code and left `CLAUDE.md` and `.claude/memory/` as they were.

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

*Built under the recommendation (a) in module 1; the owner has not decided.*

### 9. The letters-only list by default (module 1)

- a. Listed in full.
- **b. A count naming the words, with a flag to list them.**

**Recommendation: b.** Never dropped silently.

*Built under the recommendation (b) in module 1; the owner has not decided.*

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

*Built under the recommendation (a) in module 1; the owner has not decided.*

## Modules, in build order

| # | Module | Owner | Acceptance test | Leaves out |
|---|---|---|---|---|
| 1 | Part test at query time: `search.word_list` path setting (mirrors `extraction.asr_model`), new `index/word_list.py` and `index/compound.py`, the vocabulary read, the three lists, notes, JSON keys | pipeline-agent | A new test file with a `tmp_path` list. Confirmed: frist in Kündigungsfrist and Kündigungsfristen, zahlung in Mietzahlung. Not confirmed: ende in übersendet, amt in gesamten, laut in erläutert. Deny list: Legende, Dividende, Spende, Etage, insgesamt. Part plus letters-only equals the old inside total. No file gives today's output plus one note. A `://` value is refused. `test_every_command_dest_is_read` passes. | forms, synonyms, network, index change, first-list prefix noise, a fixed-word list |
| 2 | Gate measurement and a labelled pair fixture ([below](#measuring-it)) | verify-agent | The numbers of that section, re-run independently | any real archive |
| 3 | Record: this page, `docs/artifacts.md` (a file the pipeline reads), README query section, the feature index, a wave page | docs-agent | The review skill's docs-against-code pass | the rule text |
| 4 | `--synonyms` from the same file (**built**, [wave 134](../waves/134-a-synonym-is-listed-apart-and-names-the-word-it-stands-for.md)) | pipeline-agent | Rechnung finds a passage holding only "Abrechnung", in its own list with the word named. Without the flag the output is byte-identical. *As built, the check is restated with Faktura, because on a normal index Abrechnung is already in the compound list ([What shipped](#what-shipped), module 4).* | sense choice, multi-word terms |
| 5 | Other forms, from a local full-form file; begins with an inspection of that file, which needs a source the owner accepts | pipeline-agent, verify-agent measures | zahlen finds zahlte and gezahlt, listed apart. Build time and size stay within the bound if a table is added. | derivation (Zahlung from zahlen) |
| 6 | Rule amendment (main session), then `query --expand` through the provider gate (pipeline-agent) | main session, pipeline-agent | Without the flag no socket is opened. Config and environment cannot open it. The banner names host and words. A time-out stops the run. The module joins the two gate tests named above. | dictionary services, archive words, caching |
| 7 | Cross-language by a local file, only if module 6 measures poorly | pipeline-agent | An English word finds its German passage, listed apart | none beyond the above |

Module 1 alone removes the measured residue from the passage lists, not from the unit listing: a
unit that matched only by letters-only passages stays in the answer, and since the review (F6 of
[wave 133](../waves/133-a-word-list-can-say-a-compound-part-and-a-coincidence-apart.md)) it is shown
with a line naming the words it was found in, never bare. Whether to drop such units is the owner's
call ([What shipped](#what-shipped), difference 4).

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

**Correction, 22 November 2026 (the review of module 1, finding F10; the text above stands as
proposed).** Re-counted on the gate archive by the verify agent, the "before" inside totals are:
ende 2,556, laut 2,457, tag 2,224, amt 1, frist 2,509, verwaltung 2,888, kosten 2,533, **plan 2,423**
(not 2,425: two Planungsbuero passages are also first-list prefix hits), and **zahlung 0** (not 2,444:
Zahlungserinnerung is a first-list prefix hit for `zahlung`, so it is not inside; the 2,444 belongs
to `erinnerung`). The same reason applies to the prototype's "3 missed" passages (Fristverlaengerung,
Planungsbuero): they are first-list hits, not inside hits, so the criterion "loses at most 3" had no
ae/ue loss to measure on the gate archive. The corrections are the reviewer's one run. The 0.95 and
0.90 above are the architect's proposal; the owner has not set them, and the review measured the
first build against them (precision 0.786, recall 0.750 on 360 pairs, before the fix); the fixed
build's figures, on three fixtures, are under [What shipped](#what-shipped).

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

## What shipped

**Module 1**, in [wave 133](../waves/133-a-word-list-can-say-a-compound-part-and-a-coincidence-apart.md).
It is built under the recommendations for decisions 8, 9 and 11; **the owner has not decided any of
the three**, and each can be reversed without touching the index.

- **Decision 8 (Freitag), built as recommendation a:** `tag` finds Freitag in the compound list.
  There is no fixed-word list.
- **Decision 9 (the letters-only list), built as recommendation b:** a count that names the words
  (at most 10, from at most 1,000 counted; "at least N more" where capped), and
  `query --letters-only` lists the passages.
- **Decision 11 (the file), built as recommendation a:** `search.word_list` in `config.json` names a
  file the owner supplies, in the OpenThesaurus text format or one word per line. Nothing is bundled
  or fetched; a value containing `://` is refused before anything is opened; only a regular text
  file of at most 8 MiB (twice the OpenThesaurus file) that is valid UTF-8 is read, with `\r\n`, `\r`
  or `\n` line ends and a leading BOM tolerated; any other bytes, Latin-1 included, give the note "is
  not text". No command-line option or environment variable sets it, and a
  saved question or a workshop request cannot carry a path. The workshop uses the configured list.
- **The three lists.** A usable list splits the second pass into "inside a compound, as a part (by
  the word list)" and "inside a longer word, by letters only"; part plus letters-only equals the old
  inside total by construction, and the first list is untouched. `--passages` caps all three
  together. JSON adds `…_as_a_part`, `…_by_letters_only`, the named words, the cap flag,
  `word_list` (path as shown, digest, words), `found_only_by_letters` per unit and `inside_kind` per
  passage. A unit that matched only by letters-only passages stays matched and says, in one line,
  "found only inside a longer word, by letters: …" naming the words; it is never shown bare.
- **The rule, in its final form.** A full-cover split in `index/compound.py`. Head pieces:
  a list word of four letters or more, a three-letter list word that is no stop word, a list noun
  without its final "e", or a list verb without "en" (stems of four letters or more, with guards
  against a doubled consonant and against a noun's plural). Linking elements `s es n en e er`; the
  closed set of prefixes `ab an auf aus bei ein mit nach vor zu` directly before the typed word,
  **only when the typed word has six letters or more** and never after a three-letter head piece
  (a prefix is never read as a head piece, so the gate binds `nach` too:
  Nachteil / teil is refused); an inflection ending; the typed word as one piece (it alone may be shorter than four letters); "ae",
  "oe", "ue" read as the umlaut where the word is not otherwise explained. Refused by rule:
  participles in -ende, the suffix words `bar haft los sam schaft tum ling ade` closing a word,
  `tisch` after an "a", and a short typed word closed by an ending in a word the list holds itself
  (Plantage). A five-word deny list (`legende`, `dividende`, `spende`, `etage`, `insgesamt`), not
  grown. The split is memoized and a word over 120 letters is never confirmed.
- **No list, or an unusable one** (missing, not a regular file, too large, not text, no usable word,
  `://`, no readable vocabulary): today's output plus one note naming the reason, only where the
  second pass found something.
- **No index change** (`INDEX_VERSION` stays 17): the archive's vocabulary is read per query from a
  temporary `fts5vocab`.

**Where it differs from this page.**

1. A third module, `index/inside_parts.py`, holds the vocabulary read, the SQL and the naming; the
   page names two (`word_list.py`, `compound.py`).
2. The part list's highlighting still marks the typed letters inside the word, where the page says
   "highlights are whole words".
3. `DENIED` is a hard-coded set in `compound.py`, not extensible from the list file; the page named
   five words and no mechanism.
4. A unit found only by letters-only passages stays in `matched_units`, so unit counts do not move.
   The page said the residue was removed; the review measured it moving to the unit listing (`laut`:
   all 25 shown units without a passage). It is now named on a line under the unit, not left bare.
   Excluding such units is the owner's call.
5. Letters-only counts print without thousands separators ("2553"), as the existing output prints
   counts; this page's tables write "2,553".
6. The rule is wider than the page's description: verb stems, three-letter non-function head pieces,
   the closed prefix set and the "ae/oe/ue" reading were added after the review, and four refusals
   (participles, suffix words, `tisch` after "a", a short typed word closing a list word). The page's
   risks section named "verb stems and short pieces" as over-acceptance; the review showed their
   absence was the larger loss (`plan` lost all its Lieferplan passages).
7. The workshop is wired: it uses the configured list, and only that one.

**Reviewed three times, then fixed.** The first build was reviewed (ten findings F1 to F10: `plan`
and the pair fixture failing the page's criteria as measured, a reader that could hang, bare units,
an exponential split, false notes), fixed, and reviewed again on a held-out fixture (V1 to V8, chiefly
the prefix rule over-accepting: Aufwand, Beispiel, Anzug), fixed again, and checked a third time on a
third fixture (I1 to I3, N1 to N3). The details and every number are in
[wave 133](../waves/133-a-word-list-can-say-a-compound-part-and-a-coincidence-apart.md). The third
round was the last rule round; what remains is a limit, not a fix.

**Measured, in the final state** (OpenThesaurus, 95,022 words; the third reviewer's figures; three
fixtures of hand-labelled generic pairs, **each one agent's own labels, not adjudicated**). Against
the architect's proposed 0.95 precision and 0.90 recall, which the owner has not set:

| fixture | P | R |
|---|---|---|
| pairs (358 distinct) | 0.980 | 0.914 |
| held-out (353) | 0.912 | 0.853 |
| third (268) | 0.922 | 0.900 |
| all three together | 0.934 | 0.889 |

On the gate archive, with the list, part plus letters-only equals the old inside total in all 132
queries that had inside hits, and the first list is unchanged; `ende` 0 part and 2,556 by letters
only (übersendet 2,553), `laut` 0 and 2,457, `amt` 0 and 1; `tag` 2,224, `frist` 2,509, `verwaltung`
2,888, `kosten` 2,533, `erinnerung` 2,444, `plan` 2,423 and `rechnung` 1,741 all parts, none by
letters only. Without a list the output is HEAD's plus one note. Time: a list-sorted `corpus query`
cold adds a median 0.307 s (0.243 to 0.406 s) against the proposed 0.3 s, **narrowly over, within the
noise**; in one process it adds a median 13.7 ms (worst 44.9 ms). Suite `5568 passed, 31 skipped, 4
xfailed`.

**Not built or not fixed, as limits** (examples and the measured fix options are in the wave):

- **The cold-load bound.** The list is read on every process start. No cache file was added and the
  index was not touched. Moving the list into the index (`INDEX_VERSION` 18) is the page's stated
  remedy, and the owner's call. The file cap (8 MiB) bounds the worst case at about 290 MB and 1 s.
- **Rare three-letter heads** (Sektor, Pastor / tor; Karton / ton; Kapelle, Tabelle / elle).
- **Competing covers** (Arbeitsamt, Bundesamt / samt; Lohnsteuer, Hundesteuer / teuer; Ortsteil /
  steil): a rule against them was built and measured and cost far more recall than it gained
  (held-out 0.947 / 0.697), so it is not shipped.
- **The participle rule**: it refuses Schulende, and does not refuse Alleinerziehende or
  Gewerbetreibende / ende (a measured one-rule fix exists, not taken).
- **The suffix refusals** (Weinbar, Einzelhaft) and Sofatisch, refused by design.
- **Prefixes**: short real compounds after one are letters-only (Ausland, Vorname, Ausfahrt,
  Anteil); prefix nominalisations of six letters or more still pass (Abstimmung, Einladung,
  Einstellung).
- **Other false parts** (Kamerad, Stecknadel, England) and **missed ones** (words the list lacks,
  such as Nordsee, Nachttisch, Zahnbürste; Alltag and Notarzt, because `all` and `not` are stop
  words; Sonntag and Rollstuhl by the doubled-consonant guard).
- A Latin-1 or UTF-16 list is refused as a whole ("is not UTF-8 text").
- A typed inflected word (`zahlungen`) is not confirmed, because the typed word must itself be a
  list word. A spelling the list lacks stays letters-only.
- **Modules 5 to 7 are not built** (module 4 is, below); module 2 (the fixture as a standing instrument) exists only as
  the three review fixtures, kept in the reviewers' scratch folders, not in the repository. Module
  5 needs a source of word forms the owner accepts. Module 6 needs decisions 1 to 4, 6 and 7 and
  the amendment to the local-only rule.

**Not confirmed:** any real archive, and the real list on any machine but the reviewers'; a SQLite
without `fts5vocab` or without the trigram tokenizer beyond a simulation and a provoked error; the
workshop over HTTP (tested through `dispatch`); Windows. The 120-letter word cap is the
pipeline-agent's choice; the 8 MiB file cap is justified by the memory measured in the wave.

### Module 4, `--synonyms`, in [wave 134](../waves/134-a-synonym-is-listed-apart-and-names-the-word-it-stands-for.md)

Built under the recommendation for decision 11 (the file by path); **the owner has not decided it**.

- **What it does.** `query --text --synonyms` reads each typed word's synonyms from the sets of the
  same `search.word_list` file (an OpenThesaurus line is one set, terms divided by `;`) and shows the
  passages holding one in a list of its own, after the compound parts and the letters-only list,
  headed "by a synonym, Faktura for rechnung" and highlighted. A passage already in an earlier list is
  counted as "listed above", not repeated. `--passages` caps all lists together. A one-word-per-line
  list has no sets and gives a note. The flag is per run and not stored by `--save`. Without it the
  output is byte-identical to HEAD (the reviewer's 315 queries, before the fixes). No index change
  (`INDEX_VERSION` 17), no network, no model, no data file in the repository.
- **Rules.** A word in several sets takes the union of their synonyms and the note says no sense is
  chosen. No synonyms for a phrase or a term with a digit, a stop word, or a word folding under three
  letters. At most 25 synonyms per typed word, in file order, among those the archive holds; a cut is
  stated in the output. A synonym is a whole word or a prefix, never inside a longer word.
- **Decided in the build (the owner has not seen these).** Prefix matching, so Date also finds
  Dateinamen. Every accented synonym is left out and named, because the index folds umlauts and
  would search Zählung as Zahlung (review finding F1, which had put a wrong reason on 3,123 of 4,819
  hits). Units found only by a synonym stay in `matched_units` and `matched_records`, labelled, and are
  ordered after the units the typed word found.
- **Where it differs from this page.**
  1. **The acceptance example does not hold.** "Rechnung finds a passage holding only Abrechnung, in
     its own list": on a normal index the trigram pass lists such a passage as a compound part (ab and
     rechnung) and it is counted as listed above. It reaches the synonym list only where there is no
     second pass. The list does add synonyms that share no letters with the word (Faktura,
     Kalkulation, Zeche); the check is restated with Faktura. Whether a synonym that holds the typed
     word should be listed again is the owner's call.
  2. A synonym is not searched inside longer words, which section 2.3 did not say.
  3. Only passages are searched, not record descriptions, subjects or gists.
- **Measured (the reviewer's run, before the fixes; one agent's labels).** On the gate archive with
  the real list, 102 hits labelled by hand: 36 apt (35 %), 66 if related-topic invoices count. Three
  patterns hold 4,807 of 4,819 hits. This is not a quality figure for real mail. After the fixes
  the re-check counted 3,932 synonym passages over 312 queries (10,543 before; the removed ones include the mislabelled Zählung hits) and did not label a new sample.
- **Named limits.** No sense choice (`ende` is in 10 sets, `amt` in 9). Multi-word and hyphenated
  terms left out. Prefix matching brings Dateinamen, absichtlich, Damen. Accented synonyms left out
  (Büro, Prüfung). The "in this archive" check probes the whole index, so a synonym found only in
  hidden quoted copies still takes one of the 25 places. `passages_speaker_unknown` and
  `passages_suspect` include synonym passages. Not read by anyone: a real archive.
