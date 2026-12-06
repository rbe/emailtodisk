---
id: H-2026-12-06-transcribe-video
title: Transcribe the sound track of a video, count a sticker as no document
status: closed
adrs: [ADR-0006]
skills: [r-develop, r-review, r-python, corpus-pipeline]
roadmap: [W-40]
proposals: []
---

# Transcribe the sound track of a video, count a sticker as no document

## Plan

`r-plan` was not invoked. The owner answered "Ok!" on 6 December 2026 to the question whether videos are transcribed and `.tgs` stickers count as "Not A Document". Scope: `.mp4` and `.mov`, as in the owner's archive. Declined: `.mkv`, `.webm`, `.3gp`, because the owner's archive holds none.

## Develop

The audio converter reads `HEARD_SUFFIXES`, which are `AUDIO_SUFFIXES` plus `VIDEO_SUFFIXES` (`.mp4`, `.mov`). `is_heard_name` replaces `is_audio_name` where a sidecar is a transcript. The chat media-line linking keeps `is_audio_name`. `decode` fails with "no sound track, so nothing to transcribe" when ffmpeg finds no sound track. `.tgs` is in `NOT_DOCUMENT_SUFFIXES`. [ADR-0006](../adr/ADR-0006.md), README, UPDATING_ARCHIVE and the pipeline reference name video. Language skill: r-python. `r-review` runs the gates.

## Review

`make gates TOOLS=host` passed on 6 December 2026: editorconfig, format, lint, test (6050 passed, 31 skipped, 4 xfailed), integration, and coverage. No gate was skipped. The run was repeated on the final tree of the branch. python: the change follows r-python. security: no new listener and no secret; ffmpeg keeps its protocol and demuxer whitelists. privacy: no new stored or printed personal data. performance: a video is decoded for its sound track only, capped by `extraction.asr_max_minutes`. observability: a video with no sound track prints its own reason. No finding. Left alone: the workshop plays no video, and `.mkv`, `.webm` and `.3gp` stay unread.

## Release

Not invoked yet.
