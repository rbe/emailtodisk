---
id: H-2026-12-13-timeline-page
title: The timeline becomes a React page
status: started
adrs: [ADR-0014, ADR-2026-12-13-r22]
skills: [r-plan, r-develop, r-node, r-python, r-review]
roadmap: []
proposals: [P-10]
---

# The timeline becomes a React page

## Plan

[P-10](../proposals/P-10.md) cuts [W-25](../roadmap/W-25.md) into one slice for each page, with the timeline first. The owner chose on 13 December 2026: the timeline as `/classic` has it. Declined: person filters and groups in the same slice, and the query page first. Person filters and groups stay in [W-25](../roadmap/W-25.md).

The slice: `corpus serve` serves the React page at `/timeline`, and the UI package has the route `timeline`. The page shows the months of `POST /api/timeline`, opens a month, centres a record, follows its edges, adds a note, sets how a note ended, and corrects or hides an event with `POST /api/correct`. A hidden record leaves the timeline, so Restore stays on the unit view, as in `/classic`. Out of scope: the document view of the query page; the page links to `/classic/query?unit=<path>` only when it runs on its own.

Boundary: the server owns each state and count ([ADR-0014](../adr/ADR-0014.md)); the page calls only `apiBase` plus `/api` ([ADR-2026-12-13-r22](../adr/ADR-2026-12-13-r22.md)).

- security: no new route, no secret; the page writes through existing routes.
- privacy: the page shows what `/classic/timeline` shows.
- ux-ui-design: German and English; a keyboard reaches each control; empty and error states.
- api-design: no route changes; `/timeline` serves the page.
- observability: no new output.
- performance: one request for each month or record that the reader selects.

## Develop

A Sonnet agent wrote `ui/src/timeline/` (page, hook, record card, note form, Correct and Hide, who line), the calls in `ui/src/api.ts`, the texts in `ui/src/language.ts`, the route `/timeline` in `App.tsx` and `timeline` in `package.tsx`, and `/timeline` in `APP_PAGES`. The orchestrator checked the correction body against `corrections.js` and added the `unit` parameter to `/classic/query` in `static/app.js`, so the link opens the unit. Tests: `ui/src/timeline/TimelinePage.test.tsx` (18), `tests/test_serve_timeline_page.py` (1), one in `package.test.tsx`, one in `tests/test_serve_overview.py` for the `unit` parameter. `/timeline` left the list of old classic paths that answer 404. `App.test.tsx` has one more Tab step for the new link. `r-review` runs the gates.

## Review

`TOOLS=host make gates` passed in a cloud session without Podman: 6190 Python tests, 102 UI tests, contract check. `vite build` passed. Not run: the page in a browser.

- security: no new route; the page writes only through `/api/annotate` and `/api/correct`. No finding.
- privacy: fixtures hold invented names only. No finding.
- ux-ui-design: each text in German and English; the German texts are not reviewed by the owner yet. Open.
- api-design: no route change. No finding.
- observability: no new output. No finding.
- performance: one request for each month or record. No finding.

## Release

Not invoked yet.
