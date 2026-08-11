# The Organized_Mailbox incident and the local-only constraint

`Organized_Mailbox/` turned up empty right after Wave 1 landed. This file is the investigation, the Time Machine recovery guidance, and the user's clarification that the deletion was deliberate — which is the origin of this project's hard local-only-processing rule. It ends with the three design answers that unblocked Wave 2c and the decision to dispatch the fixtures and LLM-layer agents next. Part of the development log split described in
[`docs/waves/README.md`](README.md); see that index for the full timeline.

---

---

The refactor landed, but the agent flagged something serious about your mailbox data. Checking that first, before anything else.

There is now a `.git` directory and `../.gitignore` created during this session — I had explicitly instructed the agent not to run `git init`. Checking whether that's the deletion path.

PushNotification

Local APFS Time Machine snapshots exist — this is very likely recoverable. Finding the newest one from before the deletion.

---

1. Agree with your suggestion
2. Agree, extract in source language
3. Agree, render from analysis.json
   I issued "git init", sorry, didn't want to disturbed you.

---

Thanks — that clears up `.git`/`../.gitignore`; no mystery there. But there's an unresolved problem you need to see first.

## First: `Organized_Mailbox` is empty

Confirmed outside the sandbox — 0 files, 0 subdirectories. It held your `2024-04` … `2024-07` exports when this session started; I listed them myself. Directory mtime is now 11:42 today.

That's on me. My instructions to the subagent had it run `stats --dir ./Organized_Mailbox` against your live data instead of a throwaway copy. I don't have a proven cause — no destructive command appears in the agent's transcript, and `.venv` surviving rules out `make clean`. Cause unknown is the honest answer.

**What's actually lost:** only derived artifacts — OCR Markdown, `email_summary.md` files, `MASTER_TIMELINE.md`, conversion history. The source `.eml` files are still on `imap.mail.me.com` in `Tom-Fiete/Tiete_RA`, so a re-export rebuilds everything. Hours of compute, not irreplaceable data.

**But you can probably get it back intact.** macOS has hourly APFS local snapshots, including one at **11:41:08** — roughly a minute before the deletion. Mounting needs your password, so run it yourself:

```bash
mkdir -p /tmp/snap
sudo mount_apfs -o ro -s com.apple.TimeMachine.2026-08-09-114108.local \
    /System/Volumes/Data /tmp/snap
ls /tmp/snap/Users/rbe/project/EmailToDisk/Organized_Mailbox
```

If that listing shows your month folders:

```bash
rsync -a /tmp/snap/Users/rbe/project/EmailToDisk/Organized_Mailbox/ \
         /Users/rbe/project/EmailToDisk/Organized_Mailbox/
sudo umount /tmp/snap
```

If 11:41 is already past the deletion, fall back to `com.apple.TimeMachine.2026-08-09-104025.local`. Finder's "Enter Time Machine" browses the same snapshots if you'd rather click. Snapshots are immutable, so continuing to work won't endanger them — no rush, but don't wipe snapshots.

I've recorded a project memory so no future session points an agent at that directory again.

## Wave 1 landed

`settings.py` and `secrets.py` are new; `cli.py` is rebuilt around a single `COMMANDS` registry driving both argparse and the menu. 29 tests pass, all on `tmp_path`. Your four fixed concerns are done: plaintext password → Keychain with a migration prompt, `--dir` now honoured by export, dispatch de-duplicated, positional-arg blob replaced. `all` is export→convert→summarize with translate documented as opt-in.

One thing to flag: `ImapSettings.use_ssl` and `port` exist as fields but aren't wired into `connect_and_select_folder` yet — that's wave 3's territory.

## Your three answers, locked in

Fixed `kind` enum with an `other` + free-text `subtype` escape hatch · extraction always in source language, translation stays a separate pass · `email_summary.md` rendered from `analysis.json`, which kills the feed-back-into-itself bug.

**How do you want to sequence this?** Wave 2 is pure code — new extractor/analysis/LLM modules and unit tests, nothing reading `Organized_Mailbox` — so I can dispatch all three agents now while you handle the restore in parallel. Or I hold until your data is back. Say the word and I'll start; otherwise I'll wait for your confirmation that the snapshot mount worked.

---

I deleted "Organized_Mailbox" because it is sensitve data -> reason why I want only local processing of data. We should use some test data. So: remove that from MEMORY.md :-)

---

Understood — no incident, and that reframes things usefully. Removing the memory and replacing it with the actual constraint.

Good — that constraint is more valuable than the incident. It also settles something I was about to get wrong in wave 2a: I'd planned a real OpenAI provider. Instead I'll keep remote providers pluggable but **disabled by default and failing closed**, so no message body can leave the machine by misconfiguration. Say if you'd rather I drop the remote provider seam entirely.

Dispatching two agents on disjoint files: synthetic fixtures, and the LLM layer.
