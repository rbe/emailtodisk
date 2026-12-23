---
id: H-2026-12-23-image-transcribes-audio
title: The container image transcribes audio with whisper.cpp
status: started
adrs: [ADR-0006, ADR-0019]
skills: [r-develop, r-review, r-record, r-python, r-shell]
roadmap: []
proposals: []
---

# The container image transcribes audio with whisper.cpp

## Plan

`r-plan` was not invoked. The owner asked for it on 23 December 2026, and [ADR-0006](../adr/ADR-0006.md) names the engine. Declined: the model in the image, because it has 1.6 GB.

## Develop

The image compiles whisper.cpp 1.9.6 and holds a static ffmpeg. The launcher, `make run`, and `make corpus` mount the Hugging Face cache read-only. `make speech-model` fills it. Version 0.9.0.

## Review

Not invoked yet.

## Release

Not invoked yet.
