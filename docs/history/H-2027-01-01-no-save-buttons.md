---
id: H-2027-01-01-no-save-buttons
title: Remove the save buttons
adrs: [ADR-2027-01-01-n4s, ADR-0014]
skills: [r-plan, r-record, r-develop, r-node, r-review, r-release]
roadmap: []
proposals: []
---

# Remove the save buttons

## Plan

No form of the page of `corpus serve` has a save button, and each change of a stored record is stored at once. Out of scope: the server, which does not change.

The owner was asked whether the save buttons on the other OrgMe pages should go too, and wrote on 2027-01-01: "Yes, all "Save"-buttons should go, each action persists".

- Empty case: an empty name or an empty chronology is not stored, and the page says why.
- Error case: the form keeps the text, names the problem, and offers another try.
- size: large, because it changes more than 20 files.
- boundary: the form owns when it writes, `ui/src/writeQueue.ts` owns the order, and the server owns the files.
- Two actions at the same time: "Undo" takes back only the change that the page offered at the click. A text that the reader typed after it stays.
- A stop in the middle: when the server made a change and its answer got lost, the page reads the list again before the next change.
- plan review: `r-reviewer` read the plan with the first code and found eight points. All are fixed: a status that the arrow keys pass over is not stored, "Undo" does not take back a newer text, an undo in one group keeps the text of another group, a link asks before it leaves a change that cannot be stored, a failed read does not write an old value back, a rename goes on after a lost answer, a discarded text does not stay in the file, and a failed write shows also when the page is gone.
- rule change: [ADR-2027-01-01-n4s](../adr/ADR-2027-01-01-n4s.md): "Yes, all "Save"-buttons should go, each action persists", 2027-01-01.
- security: no new listener, no secret, and no new input.
- privacy: no new personal data is stored or logged. The test data is invented.
- ux: a state line, and a reason for a field that is not valid.
- api: no route changes.
- observability: a failed write shows at its field, and in a dialog of the browser when the field is gone.
- performance: no write rebuilds the index. A change of a person reads the list of the people again, as before.

## Develop

- r-node: TypeScript. `@rbe/orgme-ui` goes to v0.3.0, and no dependency is new.
- Decided: an entry with the status "review" or "ignore" does not show the fields for the name and the notes. The old save button never stored them for such an entry. If wrong: the reader cannot read a note there.

## Review

- security: no secret, no listener, no HTML from text.
- privacy: no log line, and the test data is invented.
- ux-ui: each button has a text, an error is an alert, the state is a status line, and a renamed group or person keeps the focus.
- api-design: no finding. No route changed.
- observability: a failed write shows at its field and offers another try.
- performance: no finding.
- The session that made the fixes of the plan review read them again, with a test for each point that loses a change.
- plan: proven: a change is stored without a button, and an empty name is not, `GroupsPage.test.tsx` and `PeoplePage.test.tsx`.
- plan: proven: the chronology stores its text and waits before another file opens, `ChronologyPage.test.tsx`.
- plan: proven: a status of the keyboard waits for Enter or the end of the focus, `PeoplePage.test.tsx`.
- plan: proven: a new record has a button that names it, `TimelinePage.test.tsx`, `UnitAnalysis.test.tsx`, and `QueryPage.test.tsx`.
- plan: proven: no later write, undo, or lost answer drops a text, `lostChanges.test.tsx` and `PeoplePage.test.tsx`.
- regression: not a fault.
