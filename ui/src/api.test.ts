// id: ADR-0014
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  RequestFailed,
  classicPersonQuery,
  fetchOverview,
  unitHref,
} from "./api";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("the request for the overview", () => {
  it("gives the status when the error body is not JSON", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>(async () => new Response("<html>", { status: 502 })),
    );

    const failed = await fetchOverview("").catch((cause: unknown) => cause);

    expect(failed).toBeInstanceOf(RequestFailed);
    expect((failed as RequestFailed).status).toBe(502);
    expect((failed as RequestFailed).message).toBe("");
  });

  it("does not report a request that the page cancelled as a failure of the server", async () => {
    const cancelled = new DOMException("cancelled", "AbortError");
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>(async () => {
        throw cancelled;
      }),
    );

    await expect(fetchOverview("")).rejects.toBe(cancelled);
  });

  it("asks the API under apiBase, which is a route of OrgMe inside OrgMe", async () => {
    // id: ADR-2026-12-13-r22
    const requested: string[] = [];
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>(async (input) => {
        requested.push(String(input));
        return new Response('{"has_index": false, "built_at": ""}');
      }),
    );

    await fetchOverview("/api/subsystems/emailtodisk");

    expect(requested).toEqual(["/api/subsystems/emailtodisk/api/overview"]);
  });

  it("names a person by the name when the index has no address", () => {
    expect(
      classicPersonQuery({
        key: "manual:die-sachbearbeiterin",
        conversation: "",
        name: "die Sachbearbeiterin",
        address: "",
        records: 2,
      }),
    ).toBe("/classic/query?person=die%20Sachbearbeiterin");
  });
});

describe("the link to the page of a unit", () => {
  // id: ADR-0014
  it("is relative and encodes the path", () => {
    expect(unitHref("2024-03/a b_2001")).toBe("unit?path=2024-03%2Fa%20b_2001");
    expect(unitHref("x").startsWith("/")).toBe(false);
  });
});
