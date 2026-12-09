---
id: H-2026-12-08-import-url-warc
title: import-url keeps a whole web page as one WARC file
status: closed
adrs: [ADR-0001, ADR-0005]
skills: [r-plan, r-develop, r-review, r-python]
roadmap: [W-58]
proposals: []
---

# import-url keeps a whole web page as one WARC file

## Plan

Row W-58. The owner answered on 7 and 8 December 2026: Chromium through Playwright as an optional dependency; linked pages one level deep on the typed site only; images and documents from any public site, private and local addresses refused as `HostPolicy` does; default limits of 200 files, 32 MB per file and 500 MB per run, raised with `--max-files` and `--max-bytes`; one WARC file per unit; `convert` reads the text after the page's scripts ran; old `import-url` units keep their folder form. The work comes in three slices, one pull request each: (1) `convert` reads a `.warc` file, (2) `import-url` writes the WARC with linked pages, images, documents and the limits, (3) the optional browser renders the page through `HostPolicy`. The WARC library is `warcio` 1.8.2 (Apache 2.0, one dependency `six`). The file is uncompressed with the suffix `.warc`, because the registry dispatches on the last suffix only and `.gz` would claim every gzip file.

## Develop

Slice 1: a Sonnet agent wrote `convert/warc.py` (`WarcConverter`, registered after `ZipConverter`) and `tests/test_warc_converter.py` (7 tests); the orchestrator read the module and ran the tests. It follows `ZipConverter`: one sidecar `<name>.warc.md`; each part is written to a private temporary file and read by the converter for its suffix; the first response is the page, and a `resource` record that names it in `WARC-Concurrent-To` and is HTML replaces its text (the rendered page); later HTML responses are linked pages, later responses with a suffix the registry reads are documents; images are counted, not read; non-200 responses and other content are listed under "Not read"; limits of 32 MB per record, 256 MB per file and 100 parts. `warcio` is imported inside the call, so `email_to_disk.cli` still loads no converter library at start. Language skill: r-python.

Slice 2: a Sonnet agent changed `acquire/import_url.py`; the orchestrator read the fetch, limit and WARC code and ran the gates. `import-url` fetches the page, then its images (`<img src>` and `srcset`), its documents, and the pages it links on the typed origin (no suffix, `.html` or `.htm`), and writes them as one WARC file through a temporary name. `Fetched` gained `status`, `reason` and `headers`; the WARC record drops `Transfer-Encoding` and `Content-Encoding` and states the stored length. `--max-attachments` is replaced by `--max-files` (200) and `--max-bytes` (500 MB); the page is always kept and counts in both. The identity is the old rule over the page and its documents; an image whose suffix `convert` reads keeps the place it had among the documents, so a page imported in folder form is still "Already imported". [ADR-0001](../adr/ADR-0001.md), [ADR-0005](../adr/ADR-0005.md) and `docs/artifacts.md` state the new form. `tests/test_import_url_warc.py` adds 15 tests; 6 existing test files now read the parts from the WARC and check the same behaviour.

Slice 3: a Sonnet agent wrote `acquire/page_render.py` and its tests; the orchestrator read the module, narrowed a silent `except Exception` around the idle wait to Playwright's `TimeoutError`, and ran a real Chromium against it. With the optional extra `browser` (Playwright 1.65.3), `import-url` renders the HTML page in headless Chromium after the fetch. Chromium starts with `--host-resolver-rules=MAP * ~NOTFOUND`, WebRTC limited to proxied UDP, and a closed port as proxy; every request goes through one route handler, which serves the page and the parts already fetched from memory, aborts a scheme that is not https and a host `HostPolicy` refuses, and fetches the rest through the run's own `fetch_https` within `--max-files` and `--max-bytes`. Web sockets are closed and service workers blocked. The HTML after the scripts ran is a `resource` record with `WARC-Concurrent-To` the page's response; the responses the browser loaded follow as `response` records. Without Playwright, or when the browser fails, the run says so in one line and stores the server HTML. `--no-browser` skips the browser. Unit metadata gains `rendered` and `warc_parts.loaded`. Row W-58 is deleted; row [W-61](../ROADMAP.md#w-61) holds what `serve` still lacks: showing the stored page as it looked.

## Review

The orchestrator ran `build/real_render.py` on 8 December 2026 with the Chromium at `/opt/pw-browsers/chromium` and a fake fetcher, so no network was used: the text that the page's script wrote and the text it loaded with `fetch()` were in the rendered HTML; the image at `127.0.0.1` and the `fetch()` to `10.0.0.1` were refused (2); 3 other requests went through the fetcher; the web socket reached nothing. The gates result is in the pull request. security: the browser resolves no name and reaches the network only through the vetted fetch ([ADR-0001](../adr/ADR-0001.md)). privacy: no cookie is stored in the browser context; `Set-Cookie` is not passed to it. performance: one browser per run, at most 30 s for the load and 5 s for the idle wait. observability: one line each for a missing browser, a failed render, and the counts of loaded, refused and failed requests. ux-ui and api-design: no screen and no HTTP route changed.

## Release

Not invoked yet.
