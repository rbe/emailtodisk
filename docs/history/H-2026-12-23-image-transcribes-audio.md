---
id: H-2026-12-23-image-transcribes-audio
title: The container image transcribes audio with whisper.cpp
status: closed
adrs: [ADR-0006, ADR-0013, ADR-0019]
skills: [r-develop, r-review, r-record, r-python, r-shell, r-security]
roadmap: []
proposals: []
---

# The container image transcribes audio with whisper.cpp

## Plan

`r-plan` was not invoked. The owner asked for it on 23 December 2026, and [ADR-0006](../adr/ADR-0006.md) names the engine. Declined: the model in the image, because it has 1.6 GB.

## Develop

The image compiles whisper.cpp 1.9.6 and holds a static ffmpeg. The launcher, `make run`, and `make corpus` mount the Hugging Face cache read-only. `make speech-model` fills it. Version 0.9.0.

## Review

`r-security-check` found no fault. `r-reviewer` found 5: missing tests, an outdated sentence in [ADR-0013](../adr/ADR-0013.md), and two limits that the documents did not name. All are fixed. The image transcribed a synthetic voice message and a video on x86. No Mac and no `linux/arm64` build ran here. The Debian packages came from an Ubuntu mirror for that test.

## Release

The merge of the branch `feature/project-thread-04nzx9` into `main` ships this slice.
