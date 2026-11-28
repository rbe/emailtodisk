# Glossary

Each row is one term that the user and the agents use for one thing. `r-record` writes each row. The communication contract says when an agent reads this file.

| Term | Meaning | Path |
| --- | --- | --- |
| group | A named set of people, an entry of the key `groups` in `people.json`. | `src/email_to_disk/index/people_groups.py` |
| person | One human being with names and addresses, an entry of the key `people` in `people.json`. | `src/email_to_disk/index/people_edit.py` |
| topic | A name that is not a person: a place, a role, an organisation, or a building, an entry of the key `topics` in `people.json`. | `src/email_to_disk/index/people_edit.py` |
