// id: ADR-0014
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Overview } from "../api";
import { OverviewPage } from "./OverviewPage";

const OVERVIEW: Overview = {
  has_index: true,
  built_at: "2026-11-26T10:00:00",
  time_span: { first: "2023-11-30", last: "2024-03-02" },
  units: 1250,
  records: 4,
  records_by_kind: [
    { kind: "request", records: 3 },
    { kind: "payment", records: 1 },
  ],
  people: [
    {
      key: "anna@example.test",
      name: "Anna Beispiel",
      address: "anna@example.test",
      conversation: "",
      records: 3,
    },
    {
      key: "manual:bob",
      name: "Bob Muster",
      address: "",
      conversation: "",
      records: 1,
    },
  ],
};

function answer(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status });
}

function serverAnswers(...responses: (Response | Error)[]) {
  const fetchMock = vi.fn<typeof fetch>();
  for (const response of responses) {
    if (response instanceof Error) fetchMock.mockRejectedValueOnce(response);
    else fetchMock.mockResolvedValueOnce(response);
  }
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("the page Overview", () => {
  it("shows the time span, the counts, the kinds and the people", async () => {
    serverAnswers(answer(200, OVERVIEW));

    render(<OverviewPage language="en" />);

    expect(
      await screen.findByRole("heading", { level: 1, name: "Overview" }),
    ).toBeVisible();
    expect(screen.getByText("30 November 2023 to 2 March 2024")).toBeVisible();
    expect(
      within(screen.getByRole("region", { name: "Units" })).getByText("1,250"),
    ).toBeVisible();
    const kinds = screen.getByRole("region", { name: "Records for each kind" });
    expect(within(kinds).getByRole("row", { name: "request 3" })).toBeVisible();
    const people = screen.getByRole("region", {
      name: "People with the most records",
    });
    expect(within(people).getAllByRole("row")).toHaveLength(3);
    expect(
      screen.getByText("The index was built on 26 November 2026."),
    ).toBeVisible();
  });

  it("links each person to the query of the classic UI", async () => {
    serverAnswers(answer(200, OVERVIEW));

    render(<OverviewPage language="en" />);

    const anna = await screen.findByRole("link", {
      name: "Open the query for Anna Beispiel in the classic UI",
    });
    expect(anna).toHaveAttribute(
      "href",
      "/classic/query?person=anna%40example.test",
    );
    const bob = screen.getByRole("link", { name: /Bob Muster/ });
    expect(bob).toHaveAttribute("href", "/classic/query?person=Bob%20Muster");
  });

  it("tells two people with one name apart by their conversation", async () => {
    const anna = { name: "Anna", address: "", records: 2 };
    serverAnswers(
      answer(200, {
        ...OVERVIEW,
        people: [
          { ...anna, key: "chat:1:anna", conversation: "Family chat" },
          { ...anna, key: "chat:2:anna", conversation: "School chat" },
        ],
      }),
    );

    render(<OverviewPage language="en" />);

    expect(
      await screen.findByRole("row", { name: /Family chat 2$/ }),
    ).toBeVisible();
    expect(screen.getByRole("row", { name: /School chat 2$/ })).toBeVisible();
  });

  it("shows German texts, dates and numbers when the language is German", async () => {
    serverAnswers(answer(200, OVERVIEW));

    render(<OverviewPage language="de" />);

    expect(
      await screen.findByRole("heading", { level: 1, name: "Übersicht" }),
    ).toBeVisible();
    expect(
      screen.getByText("30. November 2023 bis 2. März 2024"),
    ).toBeVisible();
    expect(screen.getByText("1.250")).toBeVisible();
  });

  it("names the command corpus index when the archive has no index", async () => {
    serverAnswers(answer(200, { has_index: false, built_at: "" }));

    render(<OverviewPage language="en" />);

    expect(
      await screen.findByRole("heading", { name: "The archive has no index" }),
    ).toBeVisible();
    expect(screen.getByText("corpus index")).toBeVisible();
  });

  it("says so when the index holds no record and no person", async () => {
    serverAnswers(
      answer(200, {
        has_index: true,
        built_at: "",
        time_span: { first: "", last: "" },
        units: 0,
        records: 0,
        records_by_kind: [],
        people: [],
      }),
    );

    render(<OverviewPage language="en" />);

    expect(await screen.findByText("No record has a date.")).toBeVisible();
    expect(screen.getByText("The archive has no records.")).toBeVisible();
    expect(screen.getByText("The index names no person.")).toBeVisible();
  });

  it("shows the status and the message of the server when a request fails", async () => {
    serverAnswers(
      answer(500, { error: "The workshop failed on this request (KeyError)." }),
    );

    render(<OverviewPage language="en" />);

    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("Status 500")).toBeVisible();
    expect(
      within(alert).getByText(
        "The workshop failed on this request (KeyError).",
      ),
    ).toBeVisible();
  });

  it("loads again when the reader presses Reload", async () => {
    const fetchMock = serverAnswers(
      new TypeError("no connection"),
      answer(200, OVERVIEW),
    );

    render(<OverviewPage language="en" />);

    expect(await screen.findByText("The server did not answer.")).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Reload" }));
    expect(
      await screen.findByRole("heading", { level: 1, name: "Overview" }),
    ).toBeVisible();
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(fetchMock.mock.calls[0]?.[0]).toBe("/api/overview");
  });
});

// id: ADR-0016
describe("the groups on the page Overview", () => {
  const GROUPED: Overview = {
    ...OVERVIEW,
    groups: [
      {
        name: "Side A",
        records: 1250,
        members: [
          { name: "Anna Beispiel", records: 3, state: "counted" },
          { name: "Dora Neu", records: 0, state: "not_indexed" },
          { name: "Emil", records: 0, state: "unknown" },
        ],
      },
      { name: "Family", records: 0, members: [] },
    ],
    people_in_no_group: [
      {
        key: "manual:bob",
        name: "Bob Muster",
        address: "",
        conversation: "",
        records: 1,
      },
    ],
    groups_problem: "",
  };

  it("shows each group with its records and its members", async () => {
    serverAnswers(answer(200, GROUPED));

    render(<OverviewPage language="en" />);

    const side = await screen.findByRole("region", { name: "Side A" });
    expect(within(side).getByText("1,250 records")).toBeVisible();
    expect(
      within(side).getByRole("row", {
        name: /Anna Beispiel in the classic UI 3$/,
      }),
    ).toBeVisible();
    expect(
      within(side).getByRole("link", {
        name: "Open the query for Anna Beispiel in the classic UI",
      }),
    ).toHaveAttribute("href", "/classic/query?person=Anna%20Beispiel");
    const family = screen.getByRole("region", { name: "Family" });
    expect(within(family).getByText("The group has no person.")).toBeVisible();
  });

  it("says in words why a member has no count", async () => {
    serverAnswers(answer(200, GROUPED));

    render(<OverviewPage language="en" />);

    const side = await screen.findByRole("region", { name: "Side A" });
    expect(
      within(side).getByRole("row", {
        name: "Dora Neu The index does not hold this person yet. Run corpus index. 0",
      }),
    ).toBeVisible();
    expect(
      within(side).getByRole("row", {
        name: "Emil people.json does not hold this person. 0",
      }),
    ).toBeVisible();
    expect(
      within(side).queryByRole("link", { name: /Emil/ }),
    ).not.toBeInTheDocument();
  });

  it("lists the people in no group apart from the groups", async () => {
    serverAnswers(answer(200, GROUPED));

    render(<OverviewPage language="en" />);

    const others = await screen.findByRole("region", {
      name: "People in no group, with the most records",
    });
    expect(within(others).getAllByRole("row")).toHaveLength(2);
    expect(
      within(others).getByRole("link", { name: /Bob Muster/ }),
    ).toBeVisible();
  });

  it("says that no group exists and links to the page Groups", async () => {
    serverAnswers(answer(200, { ...OVERVIEW, groups: [] }));

    render(<OverviewPage language="en" />);

    const groups = await screen.findByRole("region", { name: "Groups" });
    expect(within(groups).getByText("No group exists.")).toBeVisible();
    expect(
      within(groups).getByRole("link", { name: "Create and change groups" }),
    ).toHaveAttribute("href", "/groups");
    expect(
      screen.getByRole("region", { name: "People with the most records" }),
    ).toBeVisible();
  });

  it("shows the message of the server when people.json is not readable", async () => {
    serverAnswers(
      answer(200, {
        ...OVERVIEW,
        groups: [],
        groups_problem: "people.json exists but is not readable JSON.",
      }),
    );

    render(<OverviewPage language="en" />);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "people.json exists but is not readable JSON.",
    );
  });

  it("shows the groups in German", async () => {
    serverAnswers(answer(200, GROUPED));

    render(<OverviewPage language="de" />);

    const side = await screen.findByRole("region", { name: "Side A" });
    expect(within(side).getByText("1.250 Einträge")).toBeVisible();
    expect(
      screen.getByRole("link", { name: "Gruppen anlegen und ändern" }),
    ).toBeVisible();
  });
});
