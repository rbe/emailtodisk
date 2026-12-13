---
id: H-2026-12-13-serve-https-only
title: corpus serve speaks HTTPS only
status: closed
adrs: [ADR-0020]
skills: [r-develop, r-python, r-security, r-record]
roadmap: []
proposals: []
---

# corpus serve speaks HTTPS only

## Plan

`r-plan` was not invoked. On 2026-12-13 the owner set the rule "https only" for every project. [ADR-0020](../adr/ADR-0020.md) holds it.

## Develop

`serve/tls.py` finds or writes `cert.pem` and `key.pem` with `openssl`. `make_server` wraps the socket with TLS. The Origin check accepts only `https://` origins. The Makefile drops its http smoke check.

## Review

`tests/test_serve_tls.py` proves the pair, the folder, an HTTPS answer, and no answer to plain HTTP. The tests of the serve hardening run over TLS.

## Release

The merge of the branch `claude/project-thread-liuxgr` into `main` ships this slice.
