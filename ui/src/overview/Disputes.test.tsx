// id: ADR-0018
// id: ADR-0016
import { render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { GroupCount, Overview } from "../api";
import { OverviewPage } from "./OverviewPage";

function group(name: string, extra: Partial<GroupCount> = {}): GroupCount {
  return {
    name,
    dispute: "",
    colour: "",
    description: "",
    records: 2,
    members: [{ name: "Anna Beispiel", records: 2, state: "counted" }],
    ...extra,
  };
}

const OVERVIEW: Overview = {
  has_index: true,
  built_at: "2026-11-28T10:00:00",
  units: 3,
  records: 4,
  records_by_kind: [],
  people: [],
  people_in_no_group: [],
  disputes: [
    { id: "d-1", name: "Residence", description: "Where the children live" },
    { id: "d-2", name: "Contact", description: "" },
  ],
  groups: [
    group("Side Mother", {
      dispute: "d-1",
      colour: "red",
      description: "Mother and grandmother",
    }),
    group("Side Father", { dispute: "d-1", colour: "blue" }),
    group("Family"),
    group("Lost side", { dispute: "d-9" }),
  ],
};

function serverAnswers(body: unknown) {
  vi.stubGlobal(
    "fetch",
    vi
      .fn<typeof fetch>()
      .mockResolvedValue(new Response(JSON.stringify(body), { status: 200 })),
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("the disputes on the page Overview", () => {
  it("shows the sides of each dispute beside each other in the order of the groups", async () => {
    serverAnswers(OVERVIEW);

    render(<OverviewPage language="en" />);

    const residence = await screen.findByRole("region", {
      name: "Sides of the dispute Residence",
    });
    expect(
      within(residence).getByText("Where the children live"),
    ).toBeVisible();
    const sides = within(residence)
      .getAllByRole("heading", { level: 4 })
      .map((heading) => heading.textContent);
    expect(sides).toEqual(["Side Mother 2 records", "Side Father 2 records"]);
    const mother = within(residence).getByRole("region", {
      name: "Side Mother",
    });
    expect(mother).toHaveClass("colour-red");
    expect(within(mother).getByText("Mother and grandmother")).toBeVisible();
  });

  it("says that no group names a dispute", async () => {
    serverAnswers(OVERVIEW);

    render(<OverviewPage language="en" />);

    const contact = await screen.findByRole("region", {
      name: "Sides of the dispute Contact",
    });
    expect(
      within(contact).getByText("No group names this dispute."),
    ).toBeVisible();
  });

  it("lists a group with no dispute or an unknown dispute under Other groups", async () => {
    serverAnswers(OVERVIEW);

    render(<OverviewPage language="en" />);

    expect(
      await screen.findByRole("heading", { level: 3, name: "Other groups" }),
    ).toBeVisible();
    expect(screen.getByRole("region", { name: "Family" })).toBeVisible();
    expect(screen.getByRole("region", { name: "Lost side" })).toBeVisible();
  });

  it("shows the groups as before when no dispute exists", async () => {
    serverAnswers({ ...OVERVIEW, disputes: [], groups: [group("Family")] });

    render(<OverviewPage language="en" />);

    expect(await screen.findByRole("region", { name: "Family" })).toBeVisible();
    expect(screen.queryByText("Other groups")).toBeNull();
  });

  it("shows the message of the server when disputes.json is not readable", async () => {
    serverAnswers({
      ...OVERVIEW,
      disputes: [],
      disputes_problem: "disputes.json exists but is not readable JSON.",
    });

    render(<OverviewPage language="en" />);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "disputes.json exists but is not readable JSON.",
    );
  });

  it("names the sides in German", async () => {
    serverAnswers(OVERVIEW);

    render(<OverviewPage language="de" />);

    expect(
      await screen.findByRole("region", {
        name: "Seiten des Streitpunkts Residence",
      }),
    ).toBeVisible();
    expect(
      screen.getByRole("heading", { level: 3, name: "Weitere Gruppen" }),
    ).toBeVisible();
  });
});
