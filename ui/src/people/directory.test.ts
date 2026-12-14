// id: ADR-0008
import { describe, expect, it } from "vitest";
import { ANNA, BERND, B_MUSTER, MUSTER_B, RATHAUS } from "./peopleFixtures";
import {
  aliasValues,
  identitiesOf,
  mergeCandidates,
  mergeSides,
} from "./directory";

const ROWS = [ANNA, BERND, B_MUSTER, MUSTER_B, RATHAUS];
const open = (row: { name: string; status: string }) => ({
  name: row.name,
  status: row.status,
});

describe("the merge of the editor of people", () => {
  it("keeps the kept person, whichever side is open", () => {
    expect(mergeSides(ROWS, open(ANNA), "Bernd Muster")).toEqual({
      source: "Bernd Muster",
      target: "Anna Beispiel",
    });
    expect(mergeSides(ROWS, open(BERND), "Anna Beispiel")).toEqual({
      source: "Bernd Muster",
      target: "Anna Beispiel",
    });
  });

  it("takes the open stub as the target of a review spelling", () => {
    expect(mergeSides(ROWS, open(BERND), "B. Muster")).toEqual({
      source: "B. Muster",
      target: "Bernd Muster",
    });
  });

  it("gives no pair for two review spellings, for the open name, or for no name", () => {
    expect(mergeSides(ROWS, open(B_MUSTER), "Muster, B.")).toBeNull();
    expect(mergeSides(ROWS, open(ANNA), "Anna Beispiel")).toBeNull();
    expect(mergeSides(ROWS, open(ANNA), "")).toBeNull();
  });

  it("offers people and review spellings, a kept person first, then by mentions", () => {
    expect(mergeCandidates(ROWS, open(RATHAUS)).map((row) => row.name)).toEqual(
      ["Anna Beispiel", "Bernd Muster", "B. Muster", "Muster, B."],
    );
  });

  it("lists each identity once and lets the reader remove all but the display name", () => {
    expect(
      identitiesOf(ANNA).map((item) => [item.value, item.removable]),
    ).toEqual([
      ["Anna Beispiel", false],
      ["anna@example.test", true],
      ["A. Beispiel", true],
    ]);
    expect(aliasValues(ANNA, " Anna B. ")).toEqual([
      "anna@example.test",
      "A. Beispiel",
      "Anna B.",
    ]);
  });
});
