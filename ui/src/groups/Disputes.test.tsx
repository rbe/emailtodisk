// id: ADR-0018
// id: ADR-0016
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Groups } from "../api";
import { GroupsPage } from "./GroupsPage";

const COLOURS = [
  "blue",
  "orange",
  "green",
  "red",
  "purple",
  "brown",
  "pink",
  "grey",
];

const GROUPS: Groups = {
  has_people_file: true,
  people: ["Anna Beispiel"],
  colours: COLOURS,
  disputes: [{ id: "d-1", name: "Residence", description: "" }],
  disputes_problem: "",
  groups: [
    {
      name: "Side A",
      dispute: "d-1",
      colour: "red",
      description: "",
      members: [],
    },
    { name: "Side B", dispute: "", colour: "", description: "", members: [] },
  ],
};

function answer(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status });
}

function serverAnswers(...responses: Response[]) {
  const fetchMock = vi.fn<typeof fetch>();
  for (const response of responses) fetchMock.mockResolvedValueOnce(response);
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function sent(fetchMock: ReturnType<typeof serverAnswers>, call: number) {
  const [path, init] = fetchMock.mock.calls[call] ?? [];
  return { path, body: JSON.parse(String(init?.body)) as unknown };
}

const UNDO = { keys: { disputes: { kind: "list" } } };

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("the disputes on the page Groups", () => {
  it("creates a dispute and empties the field", async () => {
    const created = {
      ...GROUPS,
      disputes: [
        ...(GROUPS.disputes ?? []),
        { id: "d-2", name: "Contact", description: "" },
      ],
      undo: UNDO,
    };
    const fetchMock = serverAnswers(answer(200, GROUPS), answer(200, created));
    render(<GroupsPage language="en" />);
    const field = await screen.findByRole("textbox", {
      name: "Name of the new dispute",
    });

    await userEvent.type(field, "Contact");
    await userEvent.click(
      screen.getByRole("button", { name: "Create dispute" }),
    );

    expect(
      await screen.findByRole("region", { name: "Contact" }),
    ).toBeVisible();
    expect(sent(fetchMock, 1)).toEqual({
      path: "/api/disputes/create",
      body: { name: "Contact" },
    });
    expect(field).toHaveValue("");
  });

  it("renames and describes a dispute by its id", async () => {
    const fetchMock = serverAnswers(
      answer(200, GROUPS),
      answer(200, { ...GROUPS, undo: UNDO }),
      answer(200, { ...GROUPS, undo: UNDO }),
    );
    render(<GroupsPage language="en" />);
    const residence = await screen.findByRole("region", { name: "Residence" });

    const name = within(residence).getByRole("textbox", {
      name: "Name of the dispute Residence",
    });
    await userEvent.clear(name);
    await userEvent.type(name, "Home");
    await userEvent.click(
      within(residence).getByRole("button", { name: "Rename" }),
    );
    await userEvent.type(
      within(residence).getByRole("textbox", {
        name: "Description of the dispute Residence",
      }),
      "Since 2024",
    );
    await userEvent.click(
      within(residence).getByRole("button", { name: "Save description" }),
    );

    expect(sent(fetchMock, 1)).toEqual({
      path: "/api/disputes/rename",
      body: { id: "d-1", new_name: "Home" },
    });
    expect(sent(fetchMock, 2)).toEqual({
      path: "/api/disputes/describe",
      body: { id: "d-1", description: "Since 2024" },
    });
  });

  it("asks before it deletes a dispute and shows a refusal of the server", async () => {
    const fetchMock = serverAnswers(
      answer(200, GROUPS),
      answer(400, { error: "These groups name this dispute: Side A." }),
    );
    render(<GroupsPage language="en" />);

    await userEvent.click(
      await screen.findByRole("button", {
        name: "Delete the dispute Residence",
      }),
    );
    await userEvent.click(screen.getByRole("button", { name: "Delete" }));

    expect(sent(fetchMock, 1)).toEqual({
      path: "/api/disputes/delete",
      body: { id: "d-1" },
    });
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "These groups name this dispute: Side A.",
    );
  });

  it("takes a change of a dispute back with the undo route of the disputes", async () => {
    const fetchMock = serverAnswers(
      answer(200, GROUPS),
      answer(200, { ...GROUPS, undo: UNDO }),
      answer(200, GROUPS),
    );
    render(<GroupsPage language="en" />);
    await userEvent.type(
      await screen.findByRole("textbox", { name: "Name of the new dispute" }),
      "Contact",
    );
    await userEvent.click(
      screen.getByRole("button", { name: "Create dispute" }),
    );

    await userEvent.click(
      await screen.findByRole("button", { name: "Undo the last change" }),
    );

    expect(sent(fetchMock, 2)).toEqual({
      path: "/api/disputes/undo",
      body: { undo: UNDO },
    });
  });

  it("shows the message of the server when disputes.json is not readable", async () => {
    serverAnswers(
      answer(200, {
        ...GROUPS,
        disputes: [],
        disputes_problem: "disputes.json exists but is not readable JSON.",
      }),
    );

    render(<GroupsPage language="en" />);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "disputes.json exists but is not readable JSON.",
    );
  });
});

describe("the dispute, the colour, the description and the place of a group", () => {
  it("shows the dispute and the colour that the group has", async () => {
    serverAnswers(answer(200, GROUPS));

    render(<GroupsPage language="en" />);

    const side = await screen.findByRole("region", { name: "Side A" });
    expect(side).toHaveClass("colour-red");
    expect(
      within(side).getByRole("combobox", {
        name: "Dispute of the group Side A",
      }),
    ).toHaveValue("d-1");
    expect(
      within(side).getByRole("combobox", {
        name: "Colour of the group Side A",
      }),
    ).toHaveDisplayValue("Red");
  });

  it("sends a dispute, a colour and a description of a group", async () => {
    const fetchMock = serverAnswers(
      answer(200, GROUPS),
      answer(200, { ...GROUPS, undo: UNDO }),
      answer(200, { ...GROUPS, undo: UNDO }),
      answer(200, { ...GROUPS, undo: UNDO }),
    );
    render(<GroupsPage language="en" />);
    const side = await screen.findByRole("region", { name: "Side B" });

    await userEvent.selectOptions(
      within(side).getByRole("combobox", {
        name: "Dispute of the group Side B",
      }),
      "Residence",
    );
    await userEvent.selectOptions(
      within(side).getByRole("combobox", {
        name: "Colour of the group Side B",
      }),
      "Green",
    );
    await userEvent.type(
      within(side).getByRole("textbox", {
        name: "Description of the group Side B",
      }),
      "Father",
    );
    await userEvent.click(
      within(side).getByRole("button", { name: "Save description" }),
    );

    expect(sent(fetchMock, 1)).toEqual({
      path: "/api/groups/dispute",
      body: { name: "Side B", dispute: "d-1" },
    });
    expect(sent(fetchMock, 2)).toEqual({
      path: "/api/groups/colour",
      body: { name: "Side B", colour: "green" },
    });
    expect(sent(fetchMock, 3)).toEqual({
      path: "/api/groups/describe",
      body: { name: "Side B", description: "Father" },
    });
  });

  it("moves a group up and offers no move past an end of the list", async () => {
    const fetchMock = serverAnswers(
      answer(200, GROUPS),
      answer(200, { ...GROUPS, undo: UNDO }),
    );
    render(<GroupsPage language="en" />);

    expect(
      await screen.findByRole("button", { name: "Move the group Side A up" }),
    ).toBeDisabled();
    expect(
      screen.getByRole("button", { name: "Move the group Side B down" }),
    ).toBeDisabled();
    await userEvent.click(
      screen.getByRole("button", { name: "Move the group Side B up" }),
    );

    expect(sent(fetchMock, 1)).toEqual({
      path: "/api/groups/move",
      body: { name: "Side B", direction: "up" },
    });
  });

  it("names the colours and the controls in German", async () => {
    serverAnswers(answer(200, GROUPS));

    render(<GroupsPage language="de" />);

    const side = await screen.findByRole("region", { name: "Side A" });
    expect(
      within(side).getByRole("combobox", { name: "Farbe der Gruppe Side A" }),
    ).toHaveDisplayValue("Rot");
    expect(
      within(side).getByRole("button", {
        name: "Gruppe Side A nach unten verschieben",
      }),
    ).toBeVisible();
    expect(
      screen.getByRole("heading", { level: 2, name: "Streitpunkte" }),
    ).toBeVisible();
  });
});
