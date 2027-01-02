# Glossary

Each row is one term that the user and the agents use for one thing. `r-record` writes each row. The communication contract says when an agent reads this file.

| Term | Meaning | Path |
| --- | --- | --- |
| acquire | The first pipeline stage: it copies mail, chats, files, or web pages into the archive as units. | `src/email_to_disk/acquire` |
| action item | A record of a task that a message asks for, with a source reference to its quote. | `src/email_to_disk/analysis/schema.py` |
| ADR | An architecture decision record: one file that states an architecture or development rule. | `docs/adr` |
| AI service | The program of `rbe/orgme-ai` that holds the AI settings of the owner and asks the model for each app of OrgMe. | `src/email_to_disk/llm/ai_service.py` |
| analysis.json | The file in a unit folder that holds the records that `summarize` extracted, with a schema version. | `src/email_to_disk/analysis/store.py` |
| archive | The folder tree on disk that holds all units, their converted text, and the files derived from them. | `src/email_to_disk/archive/storage.py` |
| attachment | A file that a message carries, saved in the unit folder and converted to a sidecar. | `src/email_to_disk/acquire/attachments.py` |
| board | The documents under `docs/` that hold the roadmap, the ADRs, the proposals, and the history files. | `docs/README.md` |
| config.json | The settings file of the operator. Its values rank above the defaults and below the environment variables. | `src/email_to_disk/settings.py` |
| convert | The pipeline stage that extracts text from each attachment and writes a sidecar. | `src/email_to_disk/convert` |
| correction | A human fix to a record, stored in `corrections.json` beside `analysis.json`, so a re-run does not erase it. | `src/email_to_disk/archive/corrections.py` |
| dispute | One subject that the people argue about, an entry of `disputes.json` with a fixed id. | `src/email_to_disk/index/disputes.py` |
| envelope | The facts of one span: who wrote it, to whom, who passed it on, and when. | `src/email_to_disk/archive/envelope.py` |
| event | A record of something that happened on a date, with a source reference to its quote. | `src/email_to_disk/analysis/schema.py` |
| fact corpus | The fixed set of synthetic units that `scripts/bench_prompt.py` analyses to measure a change of prompt, schema, or model. | `tests/fixtures/corpus.py` |
| gates | The six `make` targets that must pass before a change is done: editorconfig, format, lint, test, integration, coverage. | `.claude/skills/r-project-setup/rules.md` |
| group | A named set of people, an entry of the key `groups` in `people.json`. | `src/email_to_disk/index/people_groups.py` |
| history file | The file in `docs/history/` that records the facts of one started slice. | `docs/README.md` |
| host target | A `make` target that runs on the host and not in Podman, because it needs the Keychain, whisper.cpp, Homebrew, or the files of the machine. | `docs/adr/ADR-0013.md` |
| import job | One import that `corpus serve` runs beside its requests, with a state, a progress, and a result. | `src/email_to_disk/serve/import_jobs.py` |
| index | The derived SQLite database `.index.sqlite3` that `corpus index` builds by reading the archive. | `src/email_to_disk/index/build.py` |
| knowledge | The register of a unit that holds reference text, which `summarize` keeps searchable without a model call. | `src/email_to_disk/analysis/knowledge.py` |
| link pass | The value in a link of a stored web page that stands for the sign-in of the owner, because the frame of that page sends no cookie. | `src/email_to_disk/serve/login_gate.py` |
| local model | The language model on the machine of the operator, such as one of Ollama or oMLX, that the AI service names. | `src/email_to_disk/llm/factory.py` |
| login service | The program of `rbe/orgme-login` that signs the browser of the owner in, for OrgMe and each app that runs on its own. | `src/email_to_disk/serve/login_service.py` |
| No Text Found | The outcome of `convert` for an attachment that it read and that holds no text or no speech; only `convert --force` reads it again. | `src/email_to_disk/archive/provenance.py` |
| people.json | The file in the archive root that holds the people, groups, and topics that the operator maintains. | `src/email_to_disk/index/people.py` |
| person | One human being with names and addresses, an entry of the key `people` in `people.json`. | `src/email_to_disk/index/people_edit.py` |
| proposal | The plan of one roadmap row, a file in `docs/proposals/` that is deleted when its slice closes. | `docs/proposals` |
| query | A question that `corpus query` answers from the index, described by a `QuerySpec`. | `src/email_to_disk/index/query_spec.py` |
| record | One typed item in `analysis.json`: an event, an action item, or a participant. | `src/email_to_disk/analysis/schema.py` |
| refile | The command that changes the register of an existing unit between knowledge and correspondence. | `src/email_to_disk/archive/refile.py` |
| upgrade | The command that rewrites `unit_metadata.json` and `analysis.json` of older units to what the pipeline writes now. | `src/email_to_disk/archive/upgrade.py` |
| webpage | The unit kind of a page that `import-url` fetched and stored. | `src/email_to_disk/archive/units.py` |
| register | The job of a unit: `correspondence` or `knowledge`. It differs from the kind, which names the source. | `src/email_to_disk/archive/units.py` |
| remote provider | A hosted model that a run may use only when the operator passes `--remote` for that run. | `src/email_to_disk/llm/factory.py` |
| render | The pipeline stage that writes unit summaries and the timeline from stored records, with no model call. | `src/email_to_disk/analysis/render.py` |
| reverify | The command that checks each record quote again against its source file and rewrites `analysis.json` if the result changed. | `src/email_to_disk/analysis/verify.py` |
| roadmap | The files in `docs/roadmap/`, one for each open feature, defect, or question. | `docs/roadmap/` |
| schema version | The number in `analysis.json` that names the layout of its records. | `src/email_to_disk/analysis/schema.py` |
| side | A group that names a dispute with its key `dispute`. It is no stored item of its own. | `src/email_to_disk/index/people_groups.py` |
| sidecar | The Markdown file `<attachment>.<ext>.md` that holds the text that `convert` extracted from one attachment. | `src/email_to_disk/convert/sidecar.py` |
| stream | One source below a source folder, for example one mail account and folder, with its own tree of units. | `src/email_to_disk/archive/layout.py` |
| summarize | The pipeline stage that extracts typed records from each unit with the local model and writes `analysis.json`. | `src/email_to_disk/analysis/pipeline.py` |
| demo archive | The invented archive that `make demo-data` writes and `make run DEMO=1` starts, with files to import by hand. | `tests/fixtures/demo_data.py` |
| synthetic mailbox | A mailbox of invented messages that `make testdata` builds into `.bench/mailbox/`, so no real mail is used. | `tests/fixtures/mailbox.py` |
| thread | The messages that headers such as `In-Reply-To` and `References` join into one conversation. | `src/email_to_disk/analysis/threads.py` |
| timeline | The Markdown files per month and the index that `render` writes, ordered by the date of each event. | `src/email_to_disk/analysis/shards.py` |
| topic | A name that is not a person: a place, a role, an organisation, or a building, an entry of the key `topics` in `people.json`. | `src/email_to_disk/index/people_edit.py` |
| unit | One stored item of the archive: a mail, a document, or a chat, in one folder with its metadata. | `src/email_to_disk/archive/units.py` |
| verification grade | How well the source supports the quote of a record: `verified`, `near_miss`, or `unsupported`. | `src/email_to_disk/analysis/schema.py` |
| workshop | The browser page of `corpus serve`, where the operator edits people and groups, queries, and queues units. | `src/email_to_disk/serve/__init__.py` |
