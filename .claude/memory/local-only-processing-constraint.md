---
name: local-only-processing-constraint
description: EmailToDisk processes sensitive personal correspondence — all inference and extraction must stay on-device; develop against synthetic fixtures
type: project
---

EmailToDisk is designed around a hard constraint: the mail it processes is
sensitive personal correspondence, so **no content may leave the machine**.
That is the reason Ollama is the default LLM backend, not a convenience choice.

**Why:** the user deletes real mailbox exports rather than leave them on disk.
Any design that ships message bodies, attachments, or extracted facts to a
hosted API defeats the purpose of the tool.

**How to apply:** keep remote LLM providers pluggable but disabled by default
and failing closed. Never develop or verify against a real mailbox export —
build synthetic fixture mailboxes under `tests/` instead, and point every
example command at those. Do not add cloud OCR, cloud translation, or telemetry.
