# A page is not a conversation

Built without a prior proposal, so this page was written after the fact — like [19](19-absence-queries.md) and [36](36-a-diagnostic-bundle-instead-of-a-paste.md). Part of the set indexed in [`docs/features/README.md`](README.md).

---

## The problem

The archive could take mail, a directory of files, and a chat export. A handbook, a statute, a PDF that lives at an `https://` URL was still a copy-by-hand problem. And every unit was treated as correspondence: `summarize` always called the model and asked for events and action items. A page of opening hours is not a letter; extracting obligations from it is the wrong job.

## What shipped

`corpus import-url URL` GETs one `https://` address. HTML plus document-like links on that page (suffixes the convert registry already knows, except further HTML and, since [wave 93](../waves/93-a-doc-is-whatever-the-sender-called-one.md) made ZIPs readable, `.zip`) become **one** `document` unit. A linked `.doc` or `.ics` is fetched like a linked PDF; a linked ZIP is as often a software download, or a bundle of the documents linked beside it, as a document. A PDF or office file at the URL is a one-file unit. Linked HTML is not fetched — that would be a site, not a page. Redirects that leave HTTPS are refused. Since [wave 102](../waves/102-an-import-took-whatever-its-source-pointed-at.md), a link or a redirect hop that leaves the typed origin is fetched only when its host resolves to public addresses alone, and `user:password@` in a URL is dropped, never sent, stored or printed. Bytes are copied into the owned archive; `unit_metadata.json` records `source_url`, `source_url_final` after redirects, and `register`. Most tests inject the fetcher; `tests/test_import_url_hosts.py` serves HTTPS on 127.0.0.1 behind a resolver table and a guard that refuses every other connection, so nothing in the suite leaves the machine.

`--knowledge` on `import-url` and `import-files` writes `register: knowledge`. Missing on an older unit is correspondence. `UnitKind` is still the source (`mail` / `document` / `chat`); register is the job.

`summarize` files a knowledge unit without creating a provider: `analysis.json` with `strategy: knowledge`, empty events and action items, `inference_local: true`, `inference_provider: none`. The gist is a bounded copy of the converted text. Convert still runs. Prompts are not edited.

`INDEX_VERSION` is **9**. `units.register` is a column. Knowledge converted text is indexed in FTS as field `source` so `query --text` can find a handbook that has no event quotes. `query --register knowledge` / `--register correspondence` filters; empty means both. The workshop paints the same checkboxes from `/api/lookups`.

`--process` on `import-url` (and the other import commands) converts and summarises **only the unit this GET wrote**. See [wave 79](../waves/79-the-import-converted-the-archive-it-was-adding-to.md). The workshop `/import` page is [wave 80](../waves/80-the-hits-sat-under-the-form.md).

**Decided: one URL is one unit**, including the documents linked from that page. Splitting each attachment into its own unit was the alternative; the operator said the page-with-attachments shape matches mail.

**Decided: inbound HTTPS is not `--remote`.** `--remote` is correspondence leaving for a hosted model. `import-url` is an explicit GET that copies bytes in. It is still network, still per-run, never a crawl and never a config default.

**Decided: knowledge is not a fourth `UnitKind` and not an EventKind.** A scan of a letter is still a document unit; a handbook imported as knowledge is still a document unit. The difference is the job, recorded on the unit.

## What shipped: filing an existing unit ([wave 83](../waves/83-the-page-sat-among-the-letters.md))

**Decided:** `corpus refile UNIT --register knowledge` (or `--register
correspondence`) rewrites the flag acquisition wrote. Knowledge
re-summarises that folder without a model so invented events go away,
then rebuilds the index. Correspondence is queued on Redo. The
workshop unit has **File as knowledge** / **File as correspondence**.
Re-importing the same URL still says already imported.

## What it deliberately left alone

- **JavaScript-rendered pages.** v1 GETs the URL as returned. Credentials in the URL are dropped, not sent ([wave 102](../waves/102-an-import-took-whatever-its-source-pointed-at.md)). Login was left alone here too, until the owner reversed that on 13 November: since [wave 116](../waves/116-what-each-module-left-was-still-on-the-list.md), `--cookies FILE`, `--user NAME` and `--header NAME`, sent to the typed origin only.
- **`http://`.** Only `https://`.
- **Prompt files.** Skipping the model on knowledge units is how obligation extraction is skipped without a `prompt_id` change.
- **People / places on a knowledge page.** Mentions still resolve if they appear in the gist or source text; there is no separate "associated with" graph.
- **Calling the model from refile.** Obligations on a unit filed back as correspondence wait for Redo / `summarize --unit --force`.
