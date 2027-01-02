---
id: H-2027-01-02-login-service
title: corpus serve of make run asks for a sign-in
adrs: [ADR-0009, ADR-0019, ADR-2026-12-13-r22]
skills: [r-plan, r-record, r-develop, r-python, r-node, r-shell, r-review, r-security, r-privacy, r-ux-ui-design, r-api-design, r-observability, r-performance]
roadmap: []
proposals: []
---

# corpus serve of make run asks for a sign-in

## Plan

The `corpus serve` of `make run` lets the login service `rbe/orgme-login` sign the browser in, when its image is on the machine. Out of scope: the pod of OrgMe, where OrgMe asks with a token, the launcher, `make corpus`, and `corpus serve` on the host.

- rule change: [ADR-0019](../adr/ADR-0019.md): "Own login service", 2027-01-01. The serve of `make run` follows rule 20 of the contract.
- rule change: [ADR-2026-12-13-r22](../adr/ADR-2026-12-13-r22.md): "Own login service", 2027-01-01. Outside the pod, a signed-in browser passes beside the token.
- rule change: [ADR-0009](../adr/ADR-0009.md): "Own login service", 2027-01-01. A stored web page is shown without its comments, because the parser and a browser can end a comment at different places.
- size: large, because it changes who may read the archive and adds a protocol.
- boundary: `serve/login_gate.py` decides who may pass, and only it asks `serve/login_service.py`. The routes know nothing of the sign-in.
- pattern: the gate of `rbe/reelbox`, in Python with the standard library.
- security: two new open routes, one secret read from a folder, one new outbound address on this machine. The links of a stored web page carry a link pass, because their frame sends no cookie.
- privacy: no new personal data. No token, no code, and no path in the log.
- ux-ui-design: a link to the sign-out in the menu, and a notice when the sign-in ended while a page is open. Both in German and English.
- api-design: each route can answer `503`. `shared/openapi.json` says so. The pages of the sign-in are a named exception.
- observability: one line for each refused sign-in and for each silence of the service.
- performance: at most one question a minute for each token.
- plan review: `r-reviewer` reads the plan together with the code, see Review.

## Develop

- python: the language skill for the gate, the client of the service, and the tests.
- node: the language skill for the sign-out link and the notice.
- shell: `scripts/login-service.sh`, the same script as in `rbe/reelbox`.
- Decided: a link pass for the links of a stored web page, and not a cookie that every site can make the browser send. If wrong: the frame could open a link through a message to the page around it.
- Decided: a script needs the token of `ORGME_TOKEN_FILE` when the login service is on the machine. If wrong: a switch can turn the sign-in off.

## Review

- `r-reviewer` read the plan and the code and found three defects. All are fixed.
  - A prepared stored page could send its link pass to another site. The pass now opens only the pages of the same WARC file, and the rewriter drops comments and `<![...]>`, and it rewrites `xlink:href`.
  - `ORGME_TOKEN_FILE` without the login service locked the browser out of `make run`. `make run` now says that it does not use the file.
  - `docs/artifacts.md` said that every request needs the token.
- security: two open routes, `/login` and `/login/callback`. The secret and the token file are mounted read-only. No defect is open.
- privacy: the log holds no token, no code, and no path.
- ux-ui-design: the sign-out link and the notice were seen in Chromium, in German.
- api-design: `shared/openapi.json` names `503` at each route except `/health`.
- observability: one line for each refused sign-in and each silence of the service.
- performance: one question a minute for each token.
- Tested in Chromium with the real login service: sign-in, a link in the frame of a stored page, sign-out, and the notice after one minute. The image held no Tesseract and no whisper.cpp there, because the package server of Debian is not reachable from the cloud. CI builds the full image.
- Not tested: a Mac.
- plan: proven: only a signed-in browser or the token passes, tests/test_serve_login.py.
- plan: proven: `make run` starts the login service only with its image and on the port 8447, tests/test_login_script.py.
- plan: proven: the links of a stored web page work without a cookie and open only their own WARC file, tests/test_serve_login.py and Chromium.
- plan: proven: the page shows the sign-out and the notice, ui/src/Login.test.tsx.
- plan: proven: the pod of OrgMe has no sign-in, `test_only_a_serve_that_runs_alone_has_a_sign_in`.
- regression: none, this change fixes no fault.
- The six gates passed with `TOOLS=host`.
