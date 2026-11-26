// id: ADR-0014
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  formatDay,
  formatNumber,
  initialLanguage,
  rememberLanguage,
  translator,
} from "./language";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("the two languages of the page", () => {
  it("puts a value into a text", () => {
    expect(translator("en")("errorStatus", { status: 404 })).toBe("Status 404");
    expect(translator("de")("timeSpanFromTo", { first: "A", last: "B" })).toBe(
      "A bis B",
    );
  });

  it("starts in German when the browser is set to German", () => {
    vi.spyOn(window.navigator, "language", "get").mockReturnValue("de-AT");

    expect(initialLanguage()).toBe("de");
  });

  it("starts in English for each other browser language", () => {
    vi.spyOn(window.navigator, "language", "get").mockReturnValue("fr-FR");

    expect(initialLanguage()).toBe("en");
  });

  it("prefers the stored choice to the browser language", () => {
    vi.spyOn(window.navigator, "language", "get").mockReturnValue("de-DE");
    rememberLanguage("en");

    expect(initialLanguage()).toBe("en");
  });

  it("works when the browser refuses storage", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("refused");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("refused");
    });
    vi.spyOn(window.navigator, "language", "get").mockReturnValue("en-US");

    expect(() => rememberLanguage("de")).not.toThrow();
    expect(initialLanguage()).toBe("en");
  });

  it("formats a day and a number for each language", () => {
    expect(formatDay("2024-03-02", "de")).toBe("2. März 2024");
    expect(formatDay("2024-03-02T23:30:00+02:00", "en")).toBe("2 March 2024");
    expect(formatNumber(1250, "de")).toBe("1.250");
  });

  it("leaves a text that is no date as it is", () => {
    expect(formatDay("Anfang März", "de")).toBe("Anfang März");
    expect(formatDay("2024-13-45", "en")).toBe("2024-13-45");
  });
});
