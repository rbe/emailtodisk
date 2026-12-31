---
id: H-2026-12-31-look-and-language
title: The pages follow the language of OrgMe and take its look
status: open
adrs: [ADR-0014, ADR-2026-12-13-r22]
skills: [r-plan, r-develop, r-review, r-record, r-node, r-ux-ui-design]
roadmap: []
proposals: []
---

# The pages follow the language of OrgMe and take its look

## Plan

size: normal. The owner said on 2026-12-31: "Yes, all should look the same and integrate seamless with OrgMe!". Out of scope: the texts that the pipeline writes, and the words that `corpus serve` answers.

boundary: OrgMe owns the language, the margins, the plain elements, and the `ui-` classes. The page owns its texts and only the styles that the package has no class for. Pattern: rule 9 of rbe/orgme-contract v0.16.0.

- security: no listener, no secret, no new input. Each text is a React text node.
- privacy: the browser keeps only the chosen language.
- ux-ui-design: the empty and the error states stay and are in both languages.
- api-design: `navGroups` and the prop `language` are new and optional, contract rule 9 of v0.16.0. No route changes.
- observability: no new message of the server.
- performance: the texts are in the bundle, no new request. A change of the language loads nothing again.

## Develop

`r-node`. The prop `language` wins over the stored choice and hides the switch. On its own, the page stands in `Shell` and `Sidebar` of the package. `valueNames.ts` holds German words for the fixed values of the server. The link to the groups on the overview was broken inside OrgMe and is relative now. `ui/` moves from v0.7.0 to v0.16.0 of the contract.
Decided: [ADR-0014](../adr/ADR-0014.md) said that the page shows a kind as the server names it. A German page now shows a German word. The list of the kinds stays with the server, and an unknown kind shows as it is. If wrong: delete `valueNames.ts`.

## Review

plan: met. regression: `package.test.tsx` proves the prop, the hidden switch, and the same places in both groups. `valueNames.test.ts` proves the words. `App.test.tsx` proves the order of the keyboard.
Looked at in Chromium inside OrgMe and alone: German in light, English in dark, and a phone at 390 px. No page scrolls sideways. Not looked at on a Mac.
