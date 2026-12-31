// id: ADR-0014
import { describe, expect, it } from "vitest";
import { translator } from "./language";
import { valueName } from "./valueNames";

const de = translator("de");
const en = translator("en");

describe("the word for a fixed value of the server", () => {
  it("is German on a German page and the value itself on an English page", () => {
    expect(valueName("payment", de)).toBe("Zahlung");
    expect(valueName("payment", en)).toBe("payment");
  });

  it("is the longer label of the server on an English page", () => {
    expect(valueName("kept", en, "kept person")).toBe("kept person");
    expect(valueName("kept", de, "kept person")).toBe("übernommen");
  });

  it("is the value for a value that the page does not know", () => {
    expect(valueName("constructor", de)).toBe("constructor");
    expect(valueName("", de)).toBe("");
  });
});
