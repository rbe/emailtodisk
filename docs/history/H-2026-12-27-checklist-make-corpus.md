---
id: H-2026-12-27-checklist-make-corpus
title: The update checklist runs in Podman with make corpus
adrs: []
skills: [r-develop, r-review, corpus-pipeline]
roadmap: [W-2026-12-27-q2p]
proposals: []
---

# The update checklist runs in Podman with make corpus

## Plan

The owner has no `uv` on the machine and asked for this change, so `r-plan` was not invoked.

## Develop

Each command of `UPDATING_ARCHIVE.md` is now `make corpus ARGS="..."`. The introduction says how to name the archive and how to quote a value. Four places changed in content, because the image differs from the machine: it has no Keychain, it holds whisper.cpp, a sidecar path is relative to the archive, and the model server runs outside the image. The step with `make test-asr` is gone, because that target needs whisper.cpp on the machine.

## Review

Each `make corpus` line of the file ran through the recipe of the Makefile with a stand-in for Podman, and the parser of `corpus` accepted the arguments of each one. No command ran in the real image or on an archive. `make gates TOOLS=host` passed.

security, privacy, ux-ui-design, api-design, observability, performance: only a document changed. Left alone: `README.md` still shows `uv run corpus` in its examples.
