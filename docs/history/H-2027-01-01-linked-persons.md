---
id: H-2027-01-01-linked-persons
title: A person of people.json links to a person of OrgMe
adrs: [ADR-2027-01-01-uph, ADR-2026-12-13-r22]
skills: [r-plan, r-develop, r-review, corpus-pipeline, r-python, r-node, r-security, r-privacy, r-ux-ui-design, r-api-design, r-observability, r-performance]
roadmap: []
proposals: []
---

# A person of people.json links to a person of OrgMe

## Plan

The operator links a person of `people.json` to a person of OrgMe on the page People, and OrgMe asks `GET /persons` for the linked persons. Out of scope: a link made by the assistant or by a command, a button that creates a person in OrgMe, and the page of OrgMe that shows the linked persons.

- Question: may a person point to OrgMe? Answer of the owner, 2027-01-01: yes, in all apps, and each app still runs alone.
- Question: link equal names automatically, suggest them, or only by hand? Answer of the owner, 2027-01-01: suggest, and the owner confirms.
- rule change: ADR-2026-12-13-r22, ADR-2027-01-01-uph: "Persons in all apps (you asked for erechnung and emailtodisk) should link to OrgMe", 2027-01-01.
- size: large, because the change adds a key to the format of `people.json` and two routes that write it.
- boundary: `index/people_link.py` owns the key `orgme_person`, `serve/http.py` checks the input and calls it, and the page gets the persons of OrgMe only through the prop `persons` of the shell. The pattern is the existing change of `people.json` with its undo.
- plan review: the design is rule 19 of rbe/orgme-contract, which an independent reviewer read against this code (rbe/orgme-contract#74). It added the merge of two links and the undo.
- security: the id is an input with 1 to 200 characters, and the routes need the token of OrgMe.
- privacy: the archive stores only the id. `GET /persons` answers names and addresses of the linked persons to OrgMe on the same machine.
- ux-ui-design: the editor of a person has a part "Person in OrgMe" with the suggestion, a choice, and the removal. It names loading, a failed load, a deleted person, and an empty list.
- api-design: 200 with the state and the undo, 400 for a wrong id, 404 for an unknown person.
- observability: no new output.
- performance: `GET /persons` reads `people.json` once.

## Develop

`index/people_link.py` stores and removes the link, answers the linked persons, and decides the link of a merge. The page People has the part "Person in OrgMe", and the page of a person names the linked person. `r-python` and `r-node` were used. The version is 0.13.0, and the contract is v0.18.0. `r-review` runs the gates.

- Decided: a merge of two persons with different links is refused, because only the operator knows which link is right. If wrong: one more click before the merge.
- Decided: `people --draft --force` keeps the linked persons, because only the operator removes a link. If wrong: one more row to ignore by hand.
- Decided: `GET /persons` shows at most three other names and addresses of a person, because the row in OrgMe stays one line. If wrong: a name is visible only on the page of emailtodisk.

## Review

Not invoked yet.
