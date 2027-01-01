---
id: H-2027-01-01-safe-long-runs
title: One bad file or one tool that hangs no longer stops a run
adrs: [ADR-0005, ADR-0006, ADR-0007, ADR-0009, ADR-0012, ADR-0020, ADR-2026-12-22-yzx]
skills: [r-plan, r-record, r-develop, r-python, r-review, r-security, r-privacy, r-ux-ui-design, r-api-design, r-observability, r-performance]
roadmap: [W-2026-12-27-eud, W-2026-12-27-t4t]
proposals: []
---

# One bad file or one tool that hangs no longer stops a run

## Plan

One file that cannot be read or written, or one external tool that hangs, counts as failed, and an import, `convert`, `summarize`, `reverify`, or `render` goes on with the next one. An interrupted `convert` keeps the manifest rows of the files it finished.

Out of scope: a library inside the Python process that hangs (MarkItDown, pdfminer), the build of the index, a time limit that the owner can set, and the Keychain call of `secrets.py`, which waits for a person. [W-2026-12-27-jee](../roadmap/W-2026-12-27-jee.md) is about a page that contacts a host, so it is no part of this slice.

The owner asked for it on 1 January 2027: one bad file or a hanging tool no longer stops a whole import or summary run.

- size: large, because tests and code together are more than 20 files. No storage format changes.
- plan review: eight findings of an independent agent. Seven changed the plan: the meaning of an `openssl` that hangs, a half-written certificate pair, the page count inside Poppler calls, a rotation that was not measured, Ctrl-C with several workers, an analysis that is stored while its summary is not, and the callers that would report success. One was not adopted, the mixed PDF in `Decided:` of Develop.
- boundary: each stage owns the loop over its items and is the only place that turns an error of one item into a failed item, and a converter starts a tool only with a time limit from `convert/limits.py`. The pattern is the one that exists: `convert_file` returns a failure, and the loop counts it.

What changes:

1. `summarize`: an error of one unit, before or after the model call, counts the unit as failed, prints its name, and goes on. When the archive refuses to store the answer for three units in a row, the run ends with that reason, because each further answer of the model would be lost.
2. The page Import names what failed, and the page Redo answers an error when its one unit failed, and `refile` says so in its note. Without this, they would report success, because the error no longer reaches them.
3. `reverify` and `render`: the same for one unit. `render` still shows such a unit in the timeline.
4. `convert`: an unexpected error around one file counts the file as failed. The manifest of a folder is written when the last file of the folder is done. Ctrl-C writes the rows of the finished files of the other folders and then ends the run.
5. `import-files`: a unit with a file that cannot be read counts as failed, its half-copied folder is removed, and the import goes on. `import-chat`: a burst with a media file that cannot be copied counts as failed, and the next import tries it again.
6. Time limits, each for one call:
   - Tesseract and Poppler: 5 minutes for one page, and 30 minutes for a whole PDF whose page count cannot be read. In a PDF with a text layer, the program stops to read scanned pages after three pages that ran into the limit, and marks the rest as not read.
   - ffmpeg: 5 minutes plus 6 seconds for each minute of `extraction.asr_max_minutes` (11 minutes with the default of 60).
   - whisper-cli: 10 minutes plus 5 times the length of the recording.
   - `openssl`: 30 seconds. `whisper-cli --version`: 30 seconds.
   - The browser that renders a web page: 30 seconds to hand over the page after it has loaded. Then the browser is ended, and the page is stored as the server sent it.

Questions and answers:

- The row asks `r-plan` for the limits. They are constants, easy to change later, so the agent chose them (see `Decided:` in Develop).
- A limit for sound from `asr_max_minutes` alone would let a voice note of 20 seconds wait for hours. So whisper-cli gets a limit from the length of the recording, which is known before it starts and is never above `asr_max_minutes`.
- Ctrl-C with several workers: the files in work end soon, because no further program starts after it. A file that Python itself reads is read to its end.
- The same run again: a failed file has no sidecar, so the next `convert` reads it again, as today.

Checks:

- security: no listener and no secret; the one new signal goes to the browser that the program started, by the process id that this browser reports.
- privacy: a new message names the unit and the kind of error, and no content; the answer of `corpus serve` holds fixed text.
- ux-ui-design: no new control; the page Redo shows the error text it already shows for a failed request.
- api-design: `POST /api/reanalyze/summarize` answers 500 with a fixed text when the unit failed; the contract already names 500. `process_mailbox_timeline` returns what happened in place of a text.
- observability: each failed item prints one line, and the last line of the run counts them.
- performance: one manifest write for each folder, as before; no file is read more often, except one `pdfinfo` call before scanned pages of a mixed PDF.

Declined: a wait for the file in work after the first Ctrl-C, as `summarize` does, because a transcription can take an hour.

## Develop

What changed: the six points of the plan, in the stages `import-files`, `import-chat`, `convert`, `summarize`, `reverify`, and `render`, and in `corpus serve`. The new module `convert/limits.py` holds the time limits of `convert`. The version is 0.12.1.

python: the language skill for the Python files.

- The fault of the browser was made to appear with a real Chromium: on a page with an endless script, `content()` did not return within 25 seconds. When the browser process was ended, the call returned at once.
- Each new group of tests ran on the old code too, with only the new names added there. The tests of a fault failed there with the fault itself: the error of one unit ended the run, or the program waited until the program that hangs had ended.
- Left alone: Tesseract, whisper-cli, and a full disk were not run for real. The tests start real processes that hang in their place.
- Decided: the limits of plan point 6, because each is far above what a readable file needs. If wrong: a very slow machine counts a readable file as failed, and the next `convert` tries it again.
- Decided: a PDF with a text layer and a page that hangs stays converted, with a marker for that page, because a failed file would keep its good text from the model. If wrong: the last lines of a run do not count the lost page.
- Decided: `summarize` ends after three analyses in a row that the archive did not store. If wrong: a run ends although the next unit could be stored.
- Decided: a chat burst with a file that cannot be copied fails as a whole and is tried again by the next import, because a burst without its file would count as imported for ever. If wrong: the text of that burst is missing until the file can be read.
- Decided: a text that a worker finished after Ctrl-C is not stored, because Ctrl-C also ends the tools, and the text can lack a part. If wrong: the next run reads those files again.
- Decided: in a ZIP, three files that ran into the limit end the attempts for that kind of file, and the ZIP counts as converted when another file gave text, because its good text is worth more. If wrong: a picture in that ZIP stays unread until `convert --force`.
- Decided: a mail that could not be fetched and a file that could not be converted do not make an import job `failed`, as before this change, because the next import or `convert` tries them again. If wrong: the person sees them only in the log.
- Failed: one test that raised the interrupt inside a worker thread, because Ctrl-C reaches only the main thread. The test now sends the real signal.
- Missed check: no test started a program that hangs, and no test let a step other than the model call fail. Both groups of tests exist now.

`r-review` runs the gates.

## Review

- security: two minor findings, both fixed. A key file that a killed run left behind is removed before `openssl` writes. A chat file named like a file of the archive gets another name.
- privacy: four findings, fixed. An error of the analysis or an answer that is no JSON is printed without text of the mail.
- ux-ui-design: four findings, fixed. The page Import counts what failed, and it does not say "Nothing imported" under a failure.
- api-design: four findings, fixed. `POST /api/reanalyze/summarize` answers `500` also when `analysis.json` cannot be read. The shape of no answer changed.
- observability: four findings, fixed. A message about a file that cannot be copied names the file.
- performance: one finding, fixed. The files of a ZIP stop after three files of one kind that ran into the limit.
- `r-reviewer`, first session: seven findings, all fixed. An import with failed parts ended as `done`, a second Ctrl-C did not end `convert`, and a stored burst kept one of two new files were the most important ones.
- `r-reviewer`, second session, on the fixes: nine findings. Eight are fixed. One is a decision in Develop: a mail or a conversion that failed does not make an import job `failed`. Without each of eight fixed lines, one new test fails.
- pattern: each stage counts a failed item in its own loop, and a converter takes its limit from `convert/limits.py`, as the plan says.
- gates: `make gates TOOLS=host` passed: `editorconfig`, `format`, `lint`, `test` (6567 and 475 tests), `integration` (this repository has none), and `coverage` (98% of the changed lines).
- Skipped tests: 33. 27 need a local model, 4 need Tesseract, and 1 needs whisper.cpp with a model; none of these run here. In 1, the prompt has no example to check. None of them proves a point of this change.
- project-gaps: [ADR-0015](../adr/ADR-0015.md) and [ADR-0017](../adr/ADR-0017.md) have no test. This change touches neither of them.
- Left alone: Tesseract, whisper-cli, Podman, and a full disk did not run here. The owner sees them on the Mac.
- plan: proven: `summarize` goes on after an error of one unit and ends after three answers that it cannot store, tests/test_summarize_one_bad_unit.py.
- plan: proven: the pages Import and Redo and `refile` name what failed, tests/test_import_one_bad_file.py and tests/test_summarize_one_bad_unit.py.
- plan: proven: `reverify` and `render` go on after one unit, tests/test_summarize_one_bad_unit.py.
- plan: proven: `convert` goes on after one file, writes the manifest for each folder, and keeps the rows on Ctrl-C, tests/test_convert_one_bad_file.py.
- plan: proven: `import-files` and `import-chat` go on after one unit, leave no half unit, and try it again, tests/test_import_one_bad_file.py.
- plan: proven: the time limits end a program that hangs, tests/test_convert_time_limits.py, tests/test_page_render.py, and tests/test_serve_tls.py.

regression: test_a_unit_that_cannot_be_loaded_fails_alone and the tests of the time limits failed on the old code.
