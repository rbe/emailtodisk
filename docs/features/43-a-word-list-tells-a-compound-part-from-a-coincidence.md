# 43. A word list tells a compound part from a coincidence of letters

One design idea proposed by the project owner, part of the set indexed in
[`docs/features/README.md`](README.md) — read that first for how these ideas rank against each
other.

**Status: BUILT, closed by the owner on 24 November 2026.** Asked whether the feature counts as
finished, with only the questions about further word sources left (which he does not need after
choosing UniMorph), he answered "Ja, dann fertig" (the **Decided:** paragraph under
[Modules](#modules-in-build-order)). An earlier answer the same day, "Nein, offen lassen", was
superseded by it, after he had settled the thresholds, the cold load and the three search behaviours
below. **"Built" has an exception, stated here and in the index:** modules 6 and 7 are not built, by
decision, and module 2 exists only as the reviewers' fixtures. Closing is the owner's call on what he
still wants decided; it is no measurement, and nothing below that says nobody measured on real mail
stops being true. Modules 1, 4 and 5 are built ([wave 137](../waves/137-a-word-list-can-say-a-compound-part-and-a-coincidence-apart.md),
[wave 138](../waves/138-a-synonym-is-listed-apart-and-names-the-word-it-stands-for.md),
[wave 141](../waves/141-another-form-of-a-word-is-listed-apart-and-names-its-lemma.md)),
modules 1 and 4 under decisions 8, 9 and 11, which **the owner confirmed as built on 23 November 2026** ("Ja, so
lassen"; the **Decided:** paragraph under each). Module 2 exists only as the reviewers' fixtures,
outside the repository; module 3 is this record; module 5 is built as a reader of a file the operator
supplies, and **the owner chose the UniMorph German file on 24 November 2026**, which the operator
still supplies and names in `search.word_forms` (the **Decided:** paragraph in
[the proposal to him](#sources-for-word-forms-a-proposal-for-the-owner)); its two defaults, which he
confirmed as built the same day ("Ja, so lassen"), are under [Module 5](#module-5---forms-in-wave-141);
**module 6 (`query --expand`) is not built, by the owner's decision of 24 November 2026
("`--expand` nicht bauen")**, which is the whole of what he said. Module 7 is not built because its
condition cannot occur: it depended on module 6. Module 2 (measurement as a standing instrument)
exists only as the reviewers' fixtures. No module is queued to be built, and **no owner decision on
this feature is open**: `DECISIONS.md` no longer lists it. The thresholds, the cold load and the
three search behaviours were decided on 24 November 2026 (below, under
[Measuring it](#measuring-it) and [What shipped](#what-shipped)). What is not a decision and stays
as it was is measurement: the page's named limits and [Not established by anyone](#not-established-by-anyone).
Of the decisions
([below](#decisions-for-the-owner)), 1 to 4, 6, 7 and 10 governed module 6 only and carry a
**Decided:** paragraph saying they are not needed; decision 5 (tests stay hermetic) was confirmed on 24 November 2026.
The recommended design (modules 1 to 5) needed **no change to the local-only rule**, and none was made:
the proposal in [section 4](#4-the-rule-change-a-proposal-not-applied) stays unapplied.
Modules 1, 4 and 5 added no network code and left `CLAUDE.md` and `.claude/memory/` as they were.

Where the numbers come from. Three pieces of research feed this page, each by a different hand, and
every figure is labelled with whose run it is:

- **The probe** (a research agent, 22 November 2026): fetched or queried the Wörterbuchnetz API,
  the OpenThesaurus download and the FreeDict pages, and wrote nothing to the repository.
- **The architect's prototype** (a second agent, same day): two read-only runs, one against the gate
  archive's index (`INDEX_VERSION` 17, 10,251 units, 33,283 passages, SQLite 3.53.1) and one against
  the OpenThesaurus text file the probe downloaded.
- **The code map** (a third agent): read the rule, the code and the tests this touches.

The gate archive is template-generated (wave 133), not real mail, and the owner's own archive was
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
module 8, [wave 133](../waves/133-a-word-inside-a-compound-was-never-found.md)). The word table
finds a word and its prefixes. The trigram table finds the word anywhere inside a longer one and
lists those hits apart as "inside a longer word". The stop list
([wave 134](../waves/134-a-common-word-no-longer-searches-inside-other-words.md)) removed the noise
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
    ([decision 6](#6-which-interfaces-may-be-used-module-6)). **It was not called.**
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
  the owner's ([decision 11](#11-the-word-list-file-modules-1-4-and-5)).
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

**Recommendation (the architect's): A now, B as the last module, after the owner's decisions.** The owner
decided on 24 November 2026 against B ("`--expand` nicht bauen"). A
removes the measured residue with nothing leaving the machine. C is slower and, on the probe's own
pairs, right for the wrong reason. The remote variant of D sends near-content off the machine; the
local variant stays in reserve if query time fails its bound.

**How A works without an index bump** (architect, checked on the gate index): the words of the
archive that contain P are classified in Python; the confirmed ones become a plain word-table
`MATCH` (`"kundigungsfrist" OR "widerspruchsfrist"`), AND-ed into the existing inside clause. Counts
stay exact in SQL (2,509 for `frist`) and highlights are whole words. The availability of
`fts5vocab` is asked, not assumed, as `has_trigram` does. Large OR expressions were **not tested**.

## 4. The rule change: a PROPOSAL, not applied

**It stays unapplied (owner, 24 November 2026).** Module 6, the only module that needed it, is not
built ("`--expand` nicht bauen"; [decision 1](#1-per-run-flag-or-standing-configuration-module-6) and
the others that governed it). `CLAUDE.md` and `.claude/memory/local-only-processing-constraint.md`
are unchanged. For context, not as a rule: on 23 November 2026 the owner had said the rule could be
softened ("Das Abfragen eines Wortes bei einer externen Schnittstelle ist ok. ... entscheidet allein
der Nutzer. Daten bleiben lokal, aber auf Wunsch ist das ok."). With no external lookup built,
nothing in the code uses that permission, so the written rule was not changed. A later feature that
wants an external lookup must bring the rule edit with it; the text below is kept as the proposal it
was.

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

Each has options and a recommendation (the architect's). A **Decided:**
paragraph goes below a decision when the owner answers: 8, 9 and 11 have one (23 November 2026),
1 to 4, 6, 7 and 10 have one (24 November 2026: module 6 is not built, so they are not needed), and 5
has one (24 November 2026, confirmed). Modules 1 to 5 depended on decision 11 only, now decided; module 6, which depended on 1 to 4,
6 and 7, is not built.
This is also pointed at from [`DECISIONS.md`](../DECISIONS.md#open).

### 1. Per-run flag or standing configuration (module 6)

- **a. Per-run flag only.**
- b. The service is named in config, and a flag still opens it per run.
- c. Config alone opens it.

**Recommendation: a.** "On request" reads as per run, and the memory file,
[feature 35](35-remote-models-on-explicit-request.md)'s first refusal and the gate tests forbid a
config opener. b is acceptable; c reverses feature 35.

**Decided:** not needed. On 24 November 2026 the owner decided not to build `query --expand`
("`--expand` nicht bauen"), and this decision governed module 6 only.

### 2. What may be sent (module 6)

- **a. Typed bare words only.**
- b. Also archive words that contain the typed word.
- c. Any archive vocabulary.

**Recommendation: a.** "Data stays local", and archive vocabulary includes names and identifiers. No
recommended design needs b or c.

**Decided:** not needed. On 24 November 2026 the owner decided not to build `query --expand`
("`--expand` nicht bauen"), and this decision governed module 6 only.

### 3. Cloud OCR and telemetry (module 6)

- **a. Stay forbidden verbatim; a lookup the operator asked for is not telemetry.**
- b. Cloud OCR or speech also opens on request.

**Recommendation: a.** The owner's sentence speaks of querying a word. Feature 42 says a hosted
transcription engine would first need its own amendment.

**Decided:** not needed. On 24 November 2026 the owner decided not to build `query --expand`
("`--expand` nicht bauen"), and this decision governed module 6 only.

### 4. Recording each external lookup (module 6)

- **a. A printed banner plus a JSON field (interface, host, words, time, local or not); nothing
  written.**
- b. As a, plus an appended log file in the archive (a new artifact, and `query` becomes a writer).
- c. Recorded only in a `--save` entry.

**Recommendation: a.** Typed words are not archive contents, so the README's claim that the archive
records every exception holds. A saved query never replays a lookup without the flag.

**Decided:** not needed. On 24 November 2026 the owner decided not to build `query --expand`
("`--expand` nicht bauen"), and this decision governed module 6 only.

### 5. Tests stay hermetic and offline

Not an option the architect offers: the suite stays hermetic and offline unconditionally, with a
fetch injected or a loopback server behind a resolver table and a connection guard. **Recommendation:
confirm.**

**Decided:** confirmed. On 24 November 2026 the owner answered "Ja, bestätigt": the suite stays
hermetic and offline unconditionally.

### 6. Which interfaces may be used (module 6)

- **a. Model providers through the existing `--remote` gate, on `query --expand`.**
- b. Also dictionary services from a registry.
- c. Any URL.

**Recommendation: a.** No dictionary service the probe tried beats its downloadable counterpart:
Wörterbuchnetz has no stated terms and cannot separate a part from a coincidence, and the
OpenThesaurus API's terms ask for a link, a rate under 60 requests a minute and the operator's
contact in every User-Agent, and ask that bulk use take the download instead. What contact, if any,
goes to a service is the owner's alone.

**Decided:** not needed. On 24 November 2026 the owner decided not to build `query --expand`
("`--expand` nicht bauen"), and this decision governed module 6 only.

### 7. When the interface fails (module 6)

- **a. The run stops and names the host.**
- b. Local results with a loud note.

**Recommendation: a.** It matches the gate's fail-closed habit.

**Decided:** not needed. On 24 November 2026 the owner decided not to build `query --expand`
("`--expand` nicht bauen"), and this decision governed module 6 only.

### 8. Freitag and its kind (module 1)

- **a. Stays in the compound list.**
- b. A small hand-written list of fixed words moves them to letters-only.

**Recommendation: a.** No dictionary removes it, and whether Freitag under `tag` is noise or an
answer is the owner's to say.

**Decided:** a, confirmed as built, 23 November 2026. Asked in a question dialog whether Freitag
should stay a part of `tag`, the owner answered "Ja, so lassen". `tag` finds Freitag in the compound
list; there is no fixed-word list ([wave 137](../waves/137-a-word-list-can-say-a-compound-part-and-a-coincidence-apart.md)).

### 9. The letters-only list by default (module 1)

- a. Listed in full.
- **b. A count naming the words, with a flag to list them.**

**Recommendation: b.** Never dropped silently.

**Decided:** b, confirmed as built, 23 November 2026: "Ja, so lassen". The letters-only passages are
a count that names the words, and `query --letters-only` lists them
([wave 137](../waves/137-a-word-list-can-say-a-compound-part-and-a-coincidence-apart.md)).

### 10. The workshop (module 6)

- **a. Local lists only.**
- b. Also the external opener.

**Recommendation: a.** The workshop's `/api/query` runs `query`, so it would otherwise inherit the
lookup.

**Decided:** not needed. On 24 November 2026 the owner decided not to build `query --expand`
("`--expand` nicht bauen"), and this decision governed module 6 only.

### 11. The word-list file (modules 1, 4 and 5)

The architect's proposal: owner-supplied by path (`search.word_list`), not bundled, read in the
OpenThesaurus text format or one word per line; the owner reads the licence for his use and
downloads the file himself. No alternative was offered.

- **a. Confirm as proposed.**
- b. Amend: the owner says what else (for example a bundled file), which would be the first data
  file or dependency the project ships ([features index](README.md): none proposes one).

**Recommendation: a.**

**Decided:** a, confirmed as built, 23 November 2026: "Ja, so lassen". The word list is a file the
owner supplies by path in `search.word_list`; nothing is bundled or fetched, and the project ships no
data file ([wave 137](../waves/137-a-word-list-can-say-a-compound-part-and-a-coincidence-apart.md),
[wave 138](../waves/138-a-synonym-is-listed-apart-and-names-the-word-it-stands-for.md)). Modules 1 to
5 no longer wait on this decision.

## Modules, in build order

| # | Module | Owner | Acceptance test | Leaves out |
|---|---|---|---|---|
| 1 | Part test at query time: `search.word_list` path setting (mirrors `extraction.asr_model`), new `index/word_list.py` and `index/compound.py`, the vocabulary read, the three lists, notes, JSON keys | pipeline-agent | A new test file with a `tmp_path` list. Confirmed: frist in Kündigungsfrist and Kündigungsfristen, zahlung in Mietzahlung. Not confirmed: ende in übersendet, amt in gesamten, laut in erläutert. Deny list: Legende, Dividende, Spende, Etage, insgesamt. Part plus letters-only equals the old inside total. No file gives today's output plus one note. A `://` value is refused. `test_every_command_dest_is_read` passes. | forms, synonyms, network, index change, first-list prefix noise, a fixed-word list |
| 2 | Gate measurement and a labelled pair fixture ([below](#measuring-it)) | verify-agent | The numbers of that section, re-run independently | any real archive |
| 3 | Record: this page, `docs/artifacts.md` (a file the pipeline reads), README query section, the feature index, a wave page | docs-agent | The review skill's docs-against-code pass | the rule text |
| 4 | `--synonyms` from the same file (**built**, [wave 138](../waves/138-a-synonym-is-listed-apart-and-names-the-word-it-stands-for.md)) | pipeline-agent | Rechnung finds a passage holding only "Abrechnung", in its own list with the word named. Without the flag the output is byte-identical. *As built, the check is restated with Faktura, because on a normal index Abrechnung is already in the compound list ([What shipped](#what-shipped), module 4).* | sense choice, multi-word terms |
| 5 | Other forms, from a local full-form file; begins with an inspection of that file, which needs a source the owner accepts (**built** as a reader of `lemma<TAB>form` pairs, [wave 141](../waves/141-another-form-of-a-word-is-listed-apart-and-names-its-lemma.md); the owner chose the UniMorph German file on 24 November 2026; the verify-agent measured the reader on that real file, not on real mail) | pipeline-agent, verify-agent measures | zahlen finds zahlte and gezahlt, listed apart. Build time and size stay within the bound if a table is added. *As built: no table, so no build time; the bound is the file cap of 64 MiB.* | derivation (Zahlung from zahlen) |
| 6 | **Not built, by owner decision of 24 November 2026 ("`--expand` nicht bauen").** Was: rule amendment (main session), then `query --expand` through the provider gate (pipeline-agent) | main session, pipeline-agent | Without the flag no socket is opened. Config and environment cannot open it. The banner names host and words. A time-out stops the run. The module joins the two gate tests named above. | dictionary services, archive words, caching |
| 7 | **Not built.** Its condition cannot occur, because module 6 is not built; it would need a new proposal. Was: cross-language by a local file, only if module 6 measures poorly | pipeline-agent | An English word finds its German passage, listed apart | none beyond the above |

Module 1 alone removes the measured residue from the passage lists, not from the unit listing: a
unit that matched only by letters-only passages stays in the answer, and since the review (F6 of
[wave 137](../waves/137-a-word-list-can-say-a-compound-part-and-a-coincidence-apart.md)) it is shown
with a line naming the words it was found in, never bare. **Decided:** such a unit stays in the answer, as built
(24 November 2026, "Ja, alle drei so lassen"; [What shipped](#what-shipped), difference 4).

**Decided (24 November 2026), the module list's closing question.** Asked whether feature 43 counts
as finished if he confirms the three search behaviours (under [What shipped](#what-shipped)), with
only the questions about further word sources (for example kaikki.org) left, which he does not need
after choosing UniMorph, the owner answered "Ja, dann fertig". The option offered said: feature 43 is
recorded as closed, and the questions about further word sources are recorded as not needed. They are
**not needed because he chose UniMorph, not because anyone answered them on their merits**
([questions 2 to 4](#questions-only-the-owner-can-answer)). Earlier the same day he had answered "Nein,
offen lassen" to whether the feature is finished; the later answer replaces it. Modules 6 and 7 stay
unbuilt and module 2 stays fixtures only.

## Measuring it

**Before** (wave 134 and the architect's run; inside totals): ende 2,556, laut 2,457, tag 2,224, amt
1, frist 2,509, verwaltung 2,888, zahlung 2,444, plan 2,425, kosten 2,533. These are on the
template-generated gate archive.

**After module 1, "better" means:**

- The part list holds 0 of the 5,014 coincidence passages of ende, laut and amt. All are in
  letters-only, each word named.
- The part list for frist, verwaltung, zahlung, plan and kosten loses at most the passages whose word
  the list cannot cover (3 in the prototype, all "ae" and "ue" spellings).
- tag: 2,224 in the part list, stated and not hidden.
- For the 40 content-word queries of wave 134: first lists byte-identical, and part plus letters-only
  equals the old inside total for every query.
- Time added per query with inside hits: median at most 0.3 s; without inside hits, 0. The prototype
  loaded the list in 0.49 s unoptimised. If the bound fails, the list moves into the index
  (`INDEX_VERSION` 18).
- A pair fixture of about 300 hand-labelled generic pairs, none from real mail. Precision of "part" at
  least 0.95 and recall at least 0.90 by distinct word.

The gate archive is weak for this: 9,363 distinct words, three of them containing "ende". The pair
fixture is the real instrument. The thresholds are the architect's proposal.

**Decided (24 November 2026), the thresholds.** Asked whether he accepts the built compound rule
(precision 0.980, 0.912, 0.922 and recall 0.914, 0.853, 0.900 on the three fixtures, under
[What shipped](#what-shipped)) although the architect proposed 0.95 and 0.90 as minimums, the owner
answered "Ja, so annehmen". Meaning as offered to him: the built state stands; 0.95 and 0.90 remain a
proposal and are **not required**. **The thresholds were not met** (0.912 and 0.922 precision and
0.853 recall fall under them on two fixtures); accepting the rule does not say they were.

**Decided (24 November 2026), the cold load.** Asked whether a median 0.307 s added on the first load
of the word list is enough against the proposed 0.3 s, the owner answered "Ja, reicht". The list does
not move into the index and `INDEX_VERSION` 20 is not taken for it. The 0.3 s bound stays a proposal,
narrowly exceeded and within the noise.

**Correction, 22 November 2026 (the review of module 1, finding F10; the text above stands as
proposed).** Re-counted on the gate archive by the verify agent, the "before" inside totals are:
ende 2,556, laut 2,457, tag 2,224, amt 1, frist 2,509, verwaltung 2,888, kosten 2,533, **plan 2,423**
(not 2,425: two Planungsbuero passages are also first-list prefix hits), and **zahlung 0** (not 2,444:
Zahlungserinnerung is a first-list prefix hit for `zahlung`, so it is not inside; the 2,444 belongs
to `erinnerung`). The same reason applies to the prototype's "3 missed" passages (Fristverlaengerung,
Planungsbuero): they are first-list hits, not inside hits, so the criterion "loses at most 3" had no
ae/ue loss to measure on the gate archive. The corrections are the reviewer's one run. The 0.95 and
0.90 above are the architect's proposal; the owner did not require them (**Decided** above), and the review measured the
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
- **Whether `query` stays free.** Only module 6 would have moved it, and only with the flag; module 6
  is not built, so `query` stays free.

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
him and download the files; decide what contact, if any, goes to a service (moot while no lookup is
built); decide anything further about this feature, though none is open: every decision on the page now has
its **Decided:** paragraph.

## What shipped

**Module 1**, in [wave 137](../waves/137-a-word-list-can-say-a-compound-part-and-a-coincidence-apart.md).
It was built under the recommendations for decisions 8, 9 and 11; **the owner confirmed all three as
built on 23 November 2026** ("Ja, so lassen", the **Decided:** paragraphs above). Each could still be
changed without touching the index.

- **Decision 8 (Freitag), built as recommendation a, confirmed:** `tag` finds Freitag in the compound list.
  There is no fixed-word list.
- **Decision 9 (the letters-only list), built as recommendation b, confirmed:** a count that names the words
  (at most 10, from at most 1,000 counted; "at least N more" where capped), and
  `query --letters-only` lists the passages.
- **Decision 11 (the file), built as recommendation a, confirmed:** `search.word_list` in `config.json` names a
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
   **Decided:** the unit stays, with that line (24 November 2026, "Ja, alle drei so lassen"; the
   three behaviours are under Module 4 below).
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
[wave 137](../waves/137-a-word-list-can-say-a-compound-part-and-a-coincidence-apart.md). The third
round was the last rule round; what remains is a limit, not a fix.

**Measured, in the final state** (OpenThesaurus, 95,022 words; the third reviewer's figures; three
fixtures of hand-labelled generic pairs, **each one agent's own labels, not adjudicated**). Against
the architect's proposed 0.95 precision and 0.90 recall, which the owner did not require and which
were not met on two of three fixtures (**Decided** under [Measuring it](#measuring-it)):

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
noise, and accepted by the owner as enough** (24 November 2026, "Ja, reicht"); in one process it adds a median 13.7 ms (worst 44.9 ms). Suite `5568 passed, 31 skipped, 4
xfailed`.

**Not built or not fixed, as limits** (examples and the measured fix options are in the wave):

- **The cold-load bound.** The list is read on every process start. No cache file was added and the
  index was not touched. Moving the list into the index (the page's stated remedy, which would now be
  `INDEX_VERSION` 20) is **not done, by the owner's decision of 24 November 2026** ("Ja, reicht"). The file cap (8 MiB) bounds the worst case at about 290 MB and 1 s.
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
- **Module 6 is not built, by owner decision (24 November 2026), and module 7 is not built with it.** Module 6, `query --expand`,
  is not built ("`--expand` nicht bauen"); decisions 1 to 4, 6, 7 and 10 are therefore not needed
  (their **Decided:** paragraphs), and the rule amendment of [section 4](#4-the-rule-change-a-proposal-not-applied)
  stays unapplied. Module 7's condition ("only if module 6 measures poorly") cannot occur; it would
  need a new proposal. Modules 4 and 5 are built, below; module 2 (the fixture as a standing
  instrument) exists only as the three review fixtures, kept in the reviewers' scratch folders, not in
  the repository. Module 5 needed a source of word forms the owner accepts: on 23 November 2026 he
  asked for sources to be looked for and proposed
  ([the proposal](#sources-for-word-forms-a-proposal-for-the-owner)); the reader of the format was
  built afterwards; on 24 November 2026 he chose the UniMorph German file (see the proposal's
  **Decided:** paragraph).

**Not confirmed:** any real archive, and the real list on any machine but the reviewers'; a SQLite
without `fts5vocab` or without the trigram tokenizer beyond a simulation and a provoked error; the
workshop over HTTP (tested through `dispatch`); Windows. The 120-letter word cap is the
pipeline-agent's choice; the 8 MiB file cap is justified by the memory measured in the wave.

### Module 4, `--synonyms`, in [wave 138](../waves/138-a-synonym-is-listed-apart-and-names-the-word-it-stands-for.md)

Built under the recommendation for decision 11 (the file by path), which the owner confirmed on 23 November 2026.
The accented-synonym rule below was narrowed afterwards on his decision of the same day ([wave 140](../waves/140-a-synonym-is-left-out-only-when-its-spelling-really-collides.md)).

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
- **Decided in the build (the owner has not seen these, except the unit counts, which he confirmed on 24 November 2026, below).** Prefix matching, so Date also finds
  Dateinamen. At first every accented synonym was left out and named, because the index folds umlauts and
  would search Zählung as Zahlung (review finding F1, which had put a wrong reason on 3,123 of 4,819
  hits); the owner then asked for a narrower filter, below. Units found only by a synonym stay in `matched_units` and `matched_records`, labelled, and are
  ordered after the units the typed word found.
- **Where it differs from this page.**
  1. **The acceptance example does not hold.** "Rechnung finds a passage holding only Abrechnung, in
     its own list": on a normal index the trigram pass lists such a passage as a compound part (ab and
     rechnung) and it is counted as listed above. It reaches the synonym list only where there is no
     second pass. The list does add synonyms that share no letters with the word (Faktura,
     Kalkulation, Zeche); the check is restated with Faktura. **Decided:** a synonym that holds the
     typed word is not listed again; see the three behaviours below.
  2. A synonym is not searched inside longer words, which section 2.3 did not say.
  3. Only passages are searched, not record descriptions, subjects or gists.
- **Measured (the reviewer's run, before the fixes; one agent's labels).** On the gate archive with
  the real list, 102 hits labelled by hand: 36 apt (35 %), 66 if related-topic invoices count. Three
  patterns hold 4,807 of 4,819 hits. This is not a quality figure for real mail. After the fixes
  the re-check counted 3,932 synonym passages over 312 queries (10,543 before; the removed ones include the mislabelled Zählung hits) and did not label a new sample.
- **Decided (24 November 2026): three search behaviours, confirmed as built.** Asked about them
  together, the owner answered "Ja, alle drei so lassen". (a) A unit found only by letters-only
  passages stays in the answer, with its line naming the words. (b) A unit found only by a synonym
  counts in `matched_units` and `matched_records`, labelled, after the units the word itself found.
  (c) A synonym that holds the typed word (Abrechnung for Rechnung) is listed only among the compound
  parts, not again among the synonyms. None of the three changes the code.
- **Named limits.** No sense choice (`ende` is in 10 sets, `amt` in 9). Multi-word and hyphenated
  terms left out. Prefix matching brings Dateinamen, absichtlich, Damen. Accented synonyms are left out only where they collide (below). The "in this archive" check probes the whole index, so a synonym found only in
  hidden quoted copies still takes one of the 25 places. `passages_speaker_unknown` and
  `passages_suspect` include synonym passages. Not read by anyone: a real archive.

**The accented-synonym rule, narrowed (owner, 23 November 2026; [wave 140](../waves/140-a-synonym-is-left-out-only-when-its-spelling-really-collides.md)).**
Asked about the 16,050 accented terms left out, the owner chose "Synonyme mit Umlaut enger filtern":
leave a synonym out only when it really collides, not every accented one. A synonym whose spelling
differs from its index fold is now left out in two cases only: the list holds another single-word term
with that fold and a different spelling (Zählung beside Zahlung), or this archive holds a word under
that fold whose spelling does not start with the synonym's (Kalkül when the archive has
Kalkulationsblatt). The archive is read through the passages that hold the word, bounded per word and
per run; a word not read to the end is left out and named, never guessed. Each note says why. A typed
word spelled with an accent is warned about under the same two rules, never left out (the V2 nit of
wave 138). Measured by an independent re-check (wave 140): 337 terms left out against 16,050 before; 0 of 9,445 synonym passages under a wrong heading; a synonym with more than 2,000 passages is still left out as "not checked to the end". Not verified by the page's writer: that FTS matches only
tokens the reading regex also finds, and that `match_fold` equals the tokenizer's fold in every case
(the existing prefilter assumes the second too).

### Module 5, `--forms`, in [wave 141](../waves/141-another-form-of-a-word-is-listed-apart-and-names-its-lemma.md)

Built on 23 November 2026, on the pattern of module 4. **Reviewed three times and measured by the
verify-agent on the real UniMorph German file and a copy of the gate archive, not on real mail**: the
first `make test` ended `5830 passed`; after the third re-check the suite ended `5849 passed, 31
skipped, 4 xfailed`, and the verify-agent's own run ended the same. Its three low findings (N1 to
N3 in the wave) were then fixed, each with a test seen failing first; the suite ended `5855 passed,
31 skipped, 4 xfailed`.

- **What it does.** `search.word_forms` in `config.json` names a local file the operator supplies, one
  `lemma<TAB>form` pair per line, further columns ignored (the UniMorph shape; a BOM and CRLF are
  tolerated; lines without a tab, with an empty field or with a space or hyphen in one are skipped).
  Nothing is bundled or fetched; a `://` value, a non-UTF-8 file and a file over 64 MiB (the note names
  the cap) are refused; a missing file is a note and the output stays what it was. `query --text WORD
  --forms` looks the typed word up, folded as the index folds it, as a lemma and as a form; each other
  member of its family is searched as a **whole word**, and passages found only that way are a list of
  their own, apart from the first list, headed "by another form: zahlte (zahlen)". Never mixed into
  the first list, never a hit for the typed word. Without the flag the output is meant to be
  byte-identical to before. At most 40 forms per typed word, a cut said; it works beside `--synonyms`
  and `--letters-only` without changing their lists; per run, not saved, not in the workshop
  (decision 10).
- **Decided in the build; confirmed by the owner on 24 November 2026 ("Ja, so lassen"; questions 5
  and 6 of [the proposal](#questions-only-the-owner-can-answer)).** A form with several lemmas expands
  to all of them, each named. The umlaut fold collides here too (zahlte, zählte): the narrow rule of
  wave 140 applies, a form is left out, counted and named, only where its spelling really collides in
  this archive.
- **Collisions, as the re-checks left them.** A form is left out and named where its spelling collides:
  an accented form the file also spells as another term with that fold; a form the file also spells with
  another case in either column (`stand` beside the noun `Stand`: the index folds case); a form with an
  accent or holding `a`, `o`, `u` or `ss` (`form_hits.TWIN_LETTERS`) when this archive holds another
  spelling under its fold. A form whose archive spelling cannot be read to the end (more than 2000
  passages, or the 20000-passage budget spent) is a separate group with that reason. A form is named by
  the spelling its own line writes, with the lemmas that line gives it; a unit found by a synonym and a
  form says so in one line.
- **No index change for the forms**; the same change raises `INDEX_VERSION` from 18 to 19 for a reason
  of its own (an index built on this branch before the merge with main could not be told from one built
  after; [`UPDATING_ARCHIVE.md`](../../UPDATING_ARCHIVE.md), *After wave 141*).
- **Where it differs from this page.** The acceptance said "build time and size stay within the bound
  if a table is added"; no table was added. The inspection of the file that the module table said it
  would begin with was not done as a decision: no file has been chosen, and the reader was built from
  the format; the real UniMorph German file was read by it afterwards, for the measurements.
- **Measured by the verify-agent (wave 141):** loading the real 18.9 MB file takes a median 1.1 s and
  about 256 MiB; a file at the 64 MiB cap about 4.5 s and 852 MiB; a flagged query on the gate archive
  adds a median 1.47 s (worst 1.56 s); without the flag 0 differences of 230 comparisons against
  `HEAD`; 48 of 53 hand-labelled form passages right by meaning, on a generated archive. **Not
  measured:** precision on real mail, how many real forms the case-twin rule leaves out, and whether
  `match_fold` equals the tokenizer's fold in every case.
- **Closed, low (wave 141, N1 to N3):** a ß/ss collision only the archive holds is now left out and
  named (the form scan keeps ß; synonyms still read ß and ss as one word); the note counts the forms
  the archive holds ("N of them in this archive, S searched"); a plain typed word's own lemmas are the
  ones whose lines spell it exactly (case aside), and ß/ss is treated like the diacritic fold.
- **Closed, low (wave 141, V1):** a word typed with ß is held to its own spelling as an accent is
  (typed `Straße` no longer gets the family of the lemma `Strass`) and a note says it is searched as
  its fold. Three docs findings (V2 to V4) were corrected on the wave page. The suite then ended
  `5856 passed, 31 skipped, 4 xfailed`.
- **Closed, low and nit (wave 141, W1, W3):** a typed ß word takes forms only from the pair lines whose
  lemma is written in one of its own lemma spellings, not those stated only under its ss twin; the note
  says the index folds "accents, umlauts and ß". The suite then ended `5859 passed, 31 skipped, 4 xfailed`.
  A later check made this hold for a ß word that also has an umlaut or accent (`grüßen`) and for a
  capital ẞ, and names each form of a ß word by the spelling its own line writes (wave 141, W4 to W6).
- **Left out:** derivation (Zahlung from zahlen), bundling, fetching the file, an index
  table, a workshop flag. The choice of file and licence was made by the owner afterwards (24 November
  2026, the proposal's **Decided:** paragraph).

## Sources for word forms: a proposal for the owner

**One agent's research, not reviewed by a second hand, not adjudicated.** Module 5 (other forms of a
word: `zahlen` finds `zahlte` and `gezahlt`) needs a local file of word forms, and none among the three
sources the owner named has one ([section 2.2](#22-inflected-forms)). On 23 November 2026 the owner
answered "Quellen suchen und vorschlagen": look for sources and propose. **Nothing is built, nothing
is downloaded into the repository, and no source is chosen.** The research agent worked in a scratch
folder outside the repository, sent no archive word and no personal data (generic test words only), and
did not use the host the owner excluded as a source. Marks: **[R]** the agent opened, read or measured
it on 23 November 2026; **[M]** from memory or a search snippet, unverified.

### What the network allowed

Reachable [R]: raw.githubusercontent.com, pypi.org and files.pythonhosted.org, registry.npmjs.org,
huggingface.co, archive.ubuntu.com. Refused by the proxy [R]: github.com pages and archives,
api.github.com, sourceforge.net, kaikki.org, zenodo.org, dumps.wikimedia.org, www.dwds.de, the
Leipzig, IDS, Zürich and Munich sites, universaldependencies.org, extensions.libreoffice.org,
deb.debian.org, arxiv.org. Sources hosted only there were not measured.

### The candidates

Six lists were downloaded and tested on the same checks (zahlte, gezahlt, Fristen, Kündigungen, ging,
Häuser, erläutert, größeren, gesamten, übersendet, Mietzahlungen, Kündigungsfristen).

| source | licence and obligations | size and format | opened / measured [R] against memory [M] |
|---|---|---|---|
| **UniMorph deu** | CC BY-SA 3.0, stated in the README; no LICENSE file [R]. Private use: nothing while the file stays local; attribution and share-alike if passed on [M, the agent's reading, not legal advice] | 18.9 MB, 519,143 lines, TSV `lemma form features`; 206,105 distinct forms, 39,373 lemmas [R]. No build step | Downloaded and tested [R]. zahlte, gezahlt, Fristen, Kündigungen, ging, Häuser, erläutert ok; größeren, gesamten, übersendet, Mietzahlungen, Kündigungsfristen missing. 1,726 forms with more than one lemma (0.8 %). Last commits July 2024 [R] |
| **DEMorphy dictionary** | **Contradictory** [R]: LICENSE file CC BY-SA 4.0 (changed 29 April 2026), README still says MIT, the analyser code is MIT. Origin of the lexicon not established | 37.8 MB zipped, 356 MB text; 2,092,265 forms, 1,133,857 lemmas; a block per form, then `lemma tags` lines [R]. A filter step advisable | Downloaded and tested [R]: all 14 checks found. 22 % of forms (462,339) have more than one lemma, and plurals appear as lemmas of their own. Data from 2017/2018. Paper not opened (arxiv.org refused) |
| **simplemma 2.0.0, German data** | Code MIT; the data is a merge of lemmatization-lists (ODbL), Wiktionary via Kaikki, FreeLing, spaCy lookups, UniMorph and Wikinflection (CC BY 4.0); no single licence covers the German file [R] | 1.3 MB inside a 19 MB PyPI wheel; own binary format in lzma, decoded by the agent with about 30 lines [R]; 1,116,464 forms, 334,456 lemmas | Downloaded and tested [R]: all 14 checks found, one lemma per form. Its first-ranked source names the Deutsches Morphologie-Lexikon, hosted on the host the owner excluded [R]. Coverage of the thesaurus terms not measured |
| **lemmatization-lists (German)** | ODbL 1.0, LICENCE file present [R]. Attribution and share-alike for a database passed on; nothing for private use [M] | 9.2 MB, 358,473 pairs, `lemma<TAB>form`, UTF-8 with BOM, CRLF; 354,969 forms, 90,366 lemmas [R] | Downloaded and tested [R]; Kündigungsfristen missing; the lemma itself is not listed as a form. Its README names the excluded host's lexicon and OpenOffice Hunspell dictionaries as sources, so it is that source at one remove. Last change January 2022 |
| **spaCy lookups, German** | Package MIT; no German data licence file found in the package or repository [R] | 1.2 MB gzipped JSON, form to one lemma; 355,354 forms, 90,533 lemmas [R] | Downloaded and tested [R]; same gaps as lemmatization-lists. That it derives from it is the agent's inference [M] |
| **german-nouns** | CC BY-SA 4.0, LICENSE file present [R]; derived from German Wiktionary | 20 MB CSV, one row per noun lemma with case and number columns; 266,774 forms, 92,861 lemmas [R] | Downloaded and tested [R]. Nouns only: zahlte and gezahlt missing |
| **Wiktionary via kaikki.org / wiktextract** | Extraction code MIT; the data follows Wiktionary, CC BY-SA [M] | JSONL, a conversion step to form/lemma pairs needed; sizes and German form counts not known | **Not downloadable here** (host refused). Hugging Face mirror cstr/de-wiktionary-extracted tagged cc-by-sa-4.0: card read, data not inspected [R] |
| **Hunspell de_DE (igerman98, frami)** | GPL 2 or 3 [R] | `.dic` 4.4 MB, 258,220 entries, plus `.aff` | Read [R]. **Unsuitable**: stems are not lemmas (`ging`, `gezahlt`, `zahl` and `zahlen` are separate entries), so expansion never links ging to gehen |
| **DWDSmor Open Edition** | GPL-2.0-only; rests on "a sample selection of DWDS lemmas", the full edition "only upon request for research purposes" [R] | Finite-state automata, needs the SFST bindings; not a list | Package inspected, not run. Coverage not measured |
| **Zmorge, SMORLemma** | GPL (Zmorge) [R]; the SMOR lexicon's licence not verified | Build needs SFST; precompiled analysers on a refused host | README read only [R] |
| **IWNLP, GermaLemma, UD German-HDT, HanTa, IDS DeReWo, Leipzig Wortschatz, Morphy** | IWNLP data licence not stated; GermaLemma "non-commercial", unmaintained; HDT text "for academic use"; HanTa LGPL-3.0-or-later; DeReWo reported as non-commercial [M, search snippets]; Leipzig and Morphy unverified | IWNLP a JSON dump (not downloaded); GermaLemma needs the TIGER corpus; HDT is a treebank; HanTa a trained model; DeReWo and Leipzig frequency lists | READMEs or snippets only; none downloaded or measured |

Coverage of the 96,323 letters-only single-word OpenThesaurus terms as lemmas, by the agent's own
filter (wave 138 counts 96,275 single-word terms by another count) [R]: DEMorphy 73.4 % (70,733),
UniMorph 23.8 % (22,892), lemmatization-lists 22.1 % (21,297); simplemma not measured.

### The recommendation (the research agent's)

1. **UniMorph deu first.** One licence stated by its maintainer, a plain TSV, no build step, 19 MB,
   six of the requested checks pass, low ambiguity. Weakness: about a quarter of the thesaurus terms
   as lemmas, weak on comparatives and on compounds.
2. **DEMorphy as the larger alternative**, if the owner accepts its open points: 73 % coverage and
   every check, but a contradictory licence, an unknown origin and 22 % of forms with several lemmas.
3. **Not recommended:** lemmatization-lists, spaCy lookups and simplemma, because they lead back to the
   source the owner excluded; Hunspell, because its stems are not lemmas.

**Since [wave 141](../waves/141-another-form-of-a-word-is-listed-apart-and-names-its-lemma.md)** the
reader of the format is built (`search.word_forms`, `lemma<TAB>form` per line, further columns
ignored, so both the UniMorph and the lemmatization-lists shapes read); **the owner has chosen the
file** (24 November 2026, below) and questions 2 to 4 below are not needed. The UniMorph German
file was run through the reader by the verify-agent; DEMorphy and the lemmatization lists were not.
The two defaults built for questions 5 and 6 were confirmed by the owner (see the page's Module 5 part).

**Decided:** the owner chose "UniMorph Deutsch" on 24 November 2026: the German UniMorph file, under the
licence CC BY-SA as this proposal states it. Nothing is bundled or fetched by the program as a
result: the operator still downloads the file himself and names it in `search.word_forms`. Choosing it
also answers question 1 below (the licence, for a file the operator fetches himself). It does not
answer questions 2 to 4 on their merits, which concern DEMorphy, lists derived from the excluded host
and kaikki.org; the owner then closed the feature ("Ja, dann fertig", 24 November 2026) and they are
recorded as **not needed**, because he chose UniMorph.

Either fits the shape of decision 11: a file the operator downloads and names by path, nothing bundled.
The recommendation rests on one agent's measurement of downloaded files and on licence readings that
are the agent's summary, not advice.

### Questions only the owner can answer

1. Is CC BY-SA (share-alike on passing the list on, nothing for private local use) acceptable for a
   file the operator fetches himself? *Answered by the choice of UniMorph German, 24 November 2026
   (above).*
2. Does the exclusion of the host also cover lists derived from it (lemmatization-lists, spaCy lookups,
   simplemma)? **Decided:** not needed (24 November 2026, "Ja, dann fertig"). He chose UniMorph; nobody
   answered this on its merits.
3. DEMorphy: accept a source whose README and LICENSE disagree and whose origin is unverified, or ask
   the maintainer first? **Decided:** not needed, same reason and date as 2.
4. Should kaikki.org be allowed in the network settings so the German Wiktionary extract can be
   measured? The agent thinks it probably the largest cleanly licensed source. **Decided:** not
   needed, same reason and date as 2; kaikki.org stays unmeasured.
5. A form with several lemmas (`gezahlt` as verb form and adjective): expand to all, or only when
   unambiguous?

   **Decided:** expand to all, as built. On 24 November 2026 the owner answered "Ja, so lassen".
6. The umlaut fold applies here too (`zahlte` and `zählte` fold together): the same narrow collision
   rule as the synonyms ([wave 140](../waves/140-a-synonym-is-left-out-only-when-its-spelling-really-collides.md))?

   **Decided:** the narrow rule, as built. On 24 November 2026 the owner answered "Ja, so lassen".

### Not verified

Anything on kaikki.org; IDS DeReWo, Leipzig, the Zmorge binaries, the SMOR lexicon licence, Morphy's
terms; the DEMorphy paper and its lexicon's origin; that spaCy's table derives from lemmatization-lists;
IWNLP, UD German-HDT, DWDSmor Open Edition coverage and the Hugging Face mirror's content; simplemma's
coverage of the thesaurus terms and the source of each of its German entries; the legal reading of what
CC BY-SA and ODbL ask of a private user. No second agent re-ran any measurement. The agent's scratch
folder holds the files and scripts and is not part of the record.
