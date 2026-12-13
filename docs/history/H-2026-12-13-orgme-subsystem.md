---
id: H-2026-12-13-orgme-subsystem
title: corpus serve becomes the OrgMe subsystem emailtodisk
status: started
adrs: [ADR-2026-12-13-r22]
skills: [r-plan, r-security, r-privacy, r-ux-ui-design, r-api-design, r-observability, r-performance]
roadmap: [W-65, W-68]
proposals: []
---

# corpus serve becomes the OrgMe subsystem emailtodisk

## Plan

The owner asked on 7 December 2026 what emailtodisk needs to be shown in the OrgMe UI. The agent answered with nine gaps against contract version 2 of rbe/orgme-contract. On 13 December 2026 the owner answered: implement the health route, the token file, the contract file, the UI package, and the React pages for the views of `/classic`.

Questions and answers:

- Which rules hold for the health route, the token file, the error body, and the UI package? Answer: [ADR-0001](../adr/ADR-0001.md) of rbe/orgme-contract, which is accepted. No question to the owner.
- Does `corpus serve` take its archive folder from `ORGME_SUBSYSTEM_DIR`? The owner said on 13 December 2026 that the ports of RalfSkills should comply with the contract. Contract rule 12 also names the folder, so this slice reads the variable.
- Which port in the OrgMe pod? The owner chose on 13 December 2026: 8447 alone and in the pod. rbe/orgme-contract PR 37 moves `emailtodisk` to 8447. Main of rbe/orgme-contract had already taken version 3 and tag v0.3.0 for HTTPS in rule 12, so PR 37 became version 4. Declined: 8766 in the pod and 8447 alone, because `corpus serve` would switch its port by a variable.
- How does an import work in the OrgMe pod? The owner chose on 13 December 2026: imports stay on the Mac for now, and the UI package gets no import page. Declined: `POST /api/import` as a job of contract rule 4 now, because an import in the pod fails without the model, OCR, and the Keychain.
- Does `corpus serve` serve HTTPS in the pod? Yes. Contract version 3 (tag v0.3.0, owner ruling of 13 December 2026) makes rule 12 HTTPS only, with `tls/cert.pem` and `tls/key.pem` in the data folder. No question to the owner.
- Do the React pages of the views of `/classic` ship in this slice? No. [W-25](../roadmap/W-25.md) holds them, and each page is its own slice after this one.
- Do the pages keep their own colours? No. They take the variables of `@rbe/orgme-ui` (ADR-0026 decision 1 of rbe/finanzdesk). The group colours of [ADR-0016](../adr/ADR-0016.md) stay, because the design package has no group palette.

Boundary and pattern: `serve/subsystem.py` owns the contract values (name, version, token file, folder, port), and `serve/http.py` calls it in the gate before any route; the pages of `ui/src` own no state of the archive and call only `apiBase` plus `/api`.

Lines of the check skills:

- security: `corpus serve` already listens; the slice adds a secret, the token file, created with mode `0600`, compared with `hmac.compare_digest`, and never printed.
- privacy: no new personal data; the token file holds no personal data; the pages show what they showed before.
- ux-ui-design: the pages keep their layout and their German and English texts; the colours come from `@rbe/orgme-ui`; the link to `/classic` shows only when the page runs on its own.
- api-design: new route `GET /health`; new answer `401` on every route when a token is set; `shared/openapi.json` describes the routes under `/api`; the package exports `navGroup`, `routes`, and `emailtodiskUi`.
- observability: `corpus serve` prints one line when a token is required, without the token, and one line that names the token file and the mode when it refuses to start.
- performance: the token check is one comparison per request; `GET /health` reads no file.

## Develop

- `src/email_to_disk/serve/subsystem.py` (new): `GET /health` body with contract 4, the token file of `ORGME_TOKEN_FILE`, the folder of `ORGME_SUBSYSTEM_DIR`, and the self-signed pair in `tls/`.
- `src/email_to_disk/serve/http.py`: the route `/health`, the token check after the `Host` check, `make_server(..., tls=)`, and `run_serve` with the folder, the fixed address, and HTTPS. The type `.woff2` for the fonts of `@rbe/orgme-ui`.
- `shared/openapi.json` (new): 51 operations, bearer scheme. `make contract-check` and `make test` run `orgme-contract-check` on it.
- `package.json` (new, root): package `emailtodisk` 0.2.0, export `./ui`. `ui/src/package.tsx` (new) holds `navGroup`, `routes`, and `emailtodiskUi`. The pages take `apiBase` and the tokens of `@rbe/orgme-ui`; `ui/src/styles.css` is scoped under `.emailtodisk-ui`.
- `pyproject.toml`: version 0.2.0 and the direct dependency `cryptography>=50.0.0`, which `uv.lock` already held through `pdfminer-six`.
- `ui/package.json`: `@rbe/orgme-contract#v0.3.0` and `@rbe/orgme-ui#v0.1.0`. The Makefile fetches them with `DEPS_TOKEN`.
- `tests/test_m9_review_actors_and_rebuilds.py` names the line of the one allowed `build_index` call. The new imports moved that line from 430 to 457; the call is the same.
- Tests: `tests/test_serve_subsystem.py` (30), `tests/test_serve_openapi.py` (3), `ui/src/package.test.tsx` (3), and one test in `ui/src/api.test.ts`, each with `id: ADR-2026-12-13-r22`. `r-review` runs the gates.

## Review

`TOOLS=host make gates` passed in a cloud session without Podman, after the last code edit: editorconfig, format, lint, test (6173 Python tests passed, 31 skipped, 4 xfailed; 80 UI tests; `orgme-contract-check` exit 0), integration, and coverage. No gate was skipped. The page was not opened in a browser, and `vite build` with the fonts ran only inside `make build`, which did not run.

- security: the token is 64 hex characters in a file with mode 0600, compared in constant time, and in no output line. In the pod the server speaks only TLS 1.2 or later with the key of mode 0600. No finding.
- privacy: the token file and the key hold no personal data. No finding.
- ux-ui-design: the colours of the group chips against the new surfaces are not measured. Open, not a defect yet.
- api-design: `GET /health`, `401` with `WWW-Authenticate: Bearer` on every route with a token, 51 operations in `shared/openapi.json`, and a test that keeps the file and the routes equal. No finding.
- observability: each refusal at start prints one line that names the file and exits with 1. No finding.
- performance: one comparison per request; the TLS handshake runs in the thread of the request. No finding.

### Merge of main on 13 December 2026

`main` gained PR 92 (HTTPS only, [ADR-0020](../adr/ADR-0020.md)), PR 95 (port 8447 without arguments), and the board in the RalfSkills v0.39.0 form while this slice was open.

- The ADR of this slice was [ADR-0020](../adr/ADR-0020.md), the id that PR 92 took. It is now [ADR-2026-12-13-r22](../adr/ADR-2026-12-13-r22.md), the form of `make id KIND=ADR`. [W-65](../roadmap/W-65.md) and [W-68](../roadmap/W-68.md) are files in `docs/roadmap/`.
- One certificate writer: `serve/tls.py` of PR 92 writes the pair with `openssl`, under OrgMe in `tls/` of `ORGME_SUBSYSTEM_DIR`. The writer with `cryptography` in `serve/subsystem.py`, its five tests, and the direct dependency `cryptography` are gone. `tests/test_serve_tls.py` covers the pair.
- `make_server(settings, host, port, tls_context, token="")`: TLS is always on.

## Release

Not invoked yet.
