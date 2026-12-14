// id: ADR-0014
import { describe, expect, it } from "vitest";
import { ANNA } from "../people/peopleFixtures";
import {
  BERND_ITEM,
  CARDS,
  CARLA_ITEM,
  ITEMS,
  MUSTER_ITEM,
} from "./queueFixtures";
import {
  addressGroups,
  attachBody,
  cardUnitPaths,
  collectedAddresses,
  draftAddresses,
  keepRequest,
  personHolding,
  resolveCursor,
  stepCursor,
  toggled,
  withAddresses,
} from "./queue";

describe("the cursor of the queue", () => {
  it("stays on the open name while the queue holds it", () => {
    expect(resolveCursor(ITEMS, "B. Muster", 0)).toBe(1);
  });

  it("keeps the position when the name is gone, so the next card takes its place", () => {
    const left = [BERND_ITEM, CARLA_ITEM];
    expect(resolveCursor(left, "B. Muster", 1)).toBe(1);
  });

  it("clamps the position to the last card, and to 0 for an empty queue", () => {
    expect(resolveCursor([BERND_ITEM], "gone", 5)).toBe(0);
    expect(resolveCursor([], "gone", 5)).toBe(0);
    expect(resolveCursor(ITEMS, null, -2)).toBe(0);
  });

  it("is a ring: Next on the last card opens the first", () => {
    expect(stepCursor(3, 2, 1)).toBe(0);
    expect(stepCursor(3, 0, -1)).toBe(2);
    expect(stepCursor(0, 0, 1)).toBe(0);
  });
});

describe("the addresses of a card", () => {
  it("splits a draft at spaces, commas, and semicolons", () => {
    expect(
      draftAddresses(" a@example.test, b@example.test;c@example.test "),
    ).toEqual(["a@example.test", "b@example.test", "c@example.test"]);
  });

  it("collects the pressed chips first and the draft after, each address once", () => {
    expect(
      collectedAddresses(
        ["b@example.test", "A@example.test"],
        "a@example.test c@example.test",
      ),
    ).toEqual(["b@example.test", "A@example.test", "c@example.test"]);
  });

  it("presses and releases a chip, and takes in many addresses", () => {
    expect(toggled(["a"], "b")).toEqual(["a", "b"]);
    expect(toggled(["a", "b"], "a")).toEqual(["b"]);
    expect(withAddresses(["a"], ["a", "b"])).toEqual(["a", "b"]);
  });

  it("finds the person who holds an address, but not the open name", () => {
    const rows = [ANNA];
    expect(personHolding(rows, "ANNA@example.test", "Bernd Muster")).toBe(
      "Anna Beispiel",
    );
    expect(personHolding(rows, "anna@example.test", "Anna Beispiel")).toBe("");
    expect(personHolding(rows, "", "x")).toBe("");
  });

  it("groups the chips by message and leaves out the addresses that a message holds", () => {
    const groups = addressGroups(CARDS["Bernd Muster"]!);
    expect(groups.clusters[0]!.addresses).toEqual([
      "bernd@example.test",
      "b.muster@example.test",
    ]);
    expect(groups.leftover).toEqual(["anna@example.test"]);
  });

  it("lists the units of a card once", () => {
    expect(cardUnitPaths(CARDS["Bernd Muster"]!)).toEqual([
      "2024-01/2024-01-15_0930_a_1001",
    ]);
    expect(cardUnitPaths(CARDS["Carla Probe"]!)).toEqual([]);
  });
});

describe("what Keep writes", () => {
  it("keeps a stub with no address, or with the first address and the rest", () => {
    expect(keepRequest(BERND_ITEM, [])).toEqual({
      refused: false,
      action: "keep",
      body: { name: "Bernd Muster", address: "", addresses: [] },
    });
    expect(
      keepRequest(BERND_ITEM, ["a@example.test", "b@example.test"]),
    ).toEqual({
      refused: false,
      action: "keep",
      body: {
        name: "Bernd Muster",
        address: "a@example.test",
        addresses: ["b@example.test"],
      },
    });
  });

  it("refuses an ambiguous name without an address, and attaches it with one", () => {
    expect(keepRequest(MUSTER_ITEM, [])).toEqual({ refused: true });
    expect(keepRequest(MUSTER_ITEM, ["a@example.test"])).toEqual({
      refused: false,
      action: "attach",
      body: {
        name: "B. Muster",
        address: "a@example.test",
        addresses: [],
        display: "B. Muster",
      },
    });
  });

  it("attaches to a mailbox and sends the other addresses beside it", () => {
    expect(
      attachBody(MUSTER_ITEM, "a@example.test", "", [
        "A@example.test",
        "b@example.test",
      ]),
    ).toEqual({
      name: "B. Muster",
      address: "a@example.test",
      addresses: ["b@example.test"],
      display: "B. Muster",
    });
  });
});
