---
id: H-2026-12-10-serve-warc-page
title: serve shows a web page from its WARC file as it looked
status: closed
adrs: [ADR-0001, ADR-0005, ADR-0009]
skills: [r-plan, r-develop, r-review, r-python, r-security, r-privacy, r-ux-ui-design, r-api-design]
roadmap: [W-61]
proposals: []
---

# serve shows a web page from its WARC file as it looked

## Plan

Row W-61. The owner asked to start it on 10 December 2026. The row's three questions were answered so: the page shows as rendered when the WARC holds a `resource` record for it, and as the server sent it with `form=sent`, so both stay reachable; images and stylesheets stored in the WARC are put into the served document as `data:` URIs and `<style>` elements, so the policy `FILE_CSP` of `/api/file` needs no `img-src 'self'` and no second route for parts; the work does not wait for the UI in OrgMe, because the route is on the Python side and the page `/classic` shows it in its Contents tab. The owner answered the one choice the owner would notice, the links, on 10 December 2026: a page or file in the WARC opens locally, every other link opens the live web, marked so the reader always knows. Boundary: `index/webpage_view.py` reads the WARC and rewrites the HTML, `serve/http.py` maps the result onto HTTP, and the path checks of `unit_file` are shared as `unit_file_target`. security: the document runs no script and loads nothing; only a click on a marked link leaves the archive. privacy: that click sends no referrer. api-design: one GET route, refusals as JSON errors with 400, 404 and 413.

## Develop

`index/webpage_view.py` indexes the WARC's `response` and `resource` records by offset in one pass and reads only the bodies it needs, at most 32 MB each. It re-emits the HTML token by token through the standard library's `HTMLParser`: it removes `<script>`, `<link>`, `<base>`, `<meta http-equiv>`, `on...` attributes, `srcset`, `ping`, `action`, `formaction`, and the `src` of frames and media; in the rendered form it also removes `<noscript>`. Images that the WARC holds become `data:` URIs, at most 64 MB per page; CSS `url()` of an image the WARC lacks becomes `none`. A link to a stored response points at `/api/webpage` again; an `https`, `http` or `mailto` link gets `target="_blank"`, `rel="noopener noreferrer"`, an explaining `title`, and a visible mark "live web"; another scheme loses its `href`. HTML is served under `WEBPAGE_CSP`, which is `FILE_CSP` plus `allow-popups allow-popups-to-escape-sandbox`; other stored responses keep `FILE_CSP`. `unit_detail` names a `.warc` file kind `webpage`, and the Contents tab of `/classic` shows it in a frame with the same sandbox flags and a caption with the sent form and the WARC download. [ADR-0009](../adr/ADR-0009.md) states the route. `tests/test_serve_webpage.py` adds 8 tests. The line pin of `serve/http.py` in `tests/test_m9_review_actors_and_rebuilds.py` moved from 424 to 430. Language skill: r-python.

## Review

The agent ran `build/w61/check.py` on 10 December 2026 with the Chromium at `/opt/pw-browsers/chromium-1243`: in a frame with the UI's sandbox flags, the stored stylesheet applied (heading colour `rgb(200, 0, 0)`), the stored image loaded (width 4), the mark "live web" was visible, a click on the stored link "About" showed the stored page in the frame, and a click on the live link opened a new tab. The only requests that left loopback were the two of that new tab; the script, the preconnect, the stylesheet host and the tracking images of the page made none. The gates result is in the pull request. ux-ui: the mark is styled inline with `all:initial`, so ordinary rules of the page do not restyle it; a rule of the page marked `!important`, or a hidden parent, can still hide it. observability: no new output; the server logs no path.

## Release

Not invoked yet.
