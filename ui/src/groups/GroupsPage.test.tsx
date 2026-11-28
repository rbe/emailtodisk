// id: ADR-0016
// id: ADR-0014
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Groups } from "../api";
import { GroupsPage } from "./GroupsPage";

const GROUPS: Groups = {
  has_people_file: true,
  people: ["Anna Beispiel", "Bob Muster"],
  groups: [
    {
      name: "Side A",
      members: [
        { name: "Anna Beispiel", known: true },
        { name: "Emil", known: false },
      ],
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

// The path and the JSON body of the request number `call`.
function sent(fetchMock: ReturnType<typeof serverAnswers>, call: number) {
  const [path, init] = fetchMock.mock.calls[call] ?? [];
  return { path, body: JSON.parse(String(init?.body)) as unknown };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("the page Groups", () => {
  it("shows each group with one check box for each person", async () => {
    serverAnswers(answer(200, GROUPS));

    render(<GroupsPage language="en" />);

    const side = await screen.findByRole("region", { name: "Side A" });
    const members = within(side).getByRole("group", {
      name: "People in the group Side A",
    });
    expect(
      within(members).getByRole("checkbox", { name: "Anna Beispiel" }),
    ).toBeChecked();
    expect(
      within(members).getByRole("checkbox", { name: "Bob Muster" }),
    ).not.toBeChecked();
  });

  it("creates a group and empties the field", async () => {
    const created = {
      ...GROUPS,
      groups: [...GROUPS.groups, { name: "Family", members: [] }],
      undo: { keys: { groups: {} } },
    };
    const fetchMock = serverAnswers(answer(200, GROUPS), answer(200, created));
    render(<GroupsPage language="en" />);
    const field = await screen.findByRole("textbox", {
      name: "Name of the new group",
    });

    await userEvent.type(field, "Family");
    await userEvent.click(screen.getByRole("button", { name: "Create group" }));

    expect(await screen.findByRole("region", { name: "Family" })).toBeVisible();
    expect(sent(fetchMock, 1)).toEqual({
      path: "/api/groups/create",
      body: { name: "Family" },
    });
    expect(field).toHaveValue("");
    expect(screen.getByRole("status")).toHaveTextContent(
      "The change is saved.",
    );
  });

  it("puts a person into a group and takes the person out", async () => {
    const both = {
      ...GROUPS,
      groups: [
        {
          name: "Side A",
          members: [
            { name: "Anna Beispiel", known: true },
            { name: "Bob Muster", known: true },
          ],
        },
      ],
      undo: { keys: {} },
    };
    const fetchMock = serverAnswers(
      answer(200, GROUPS),
      answer(200, both),
      answer(200, { ...GROUPS, undo: { keys: {} } }),
    );
    render(<GroupsPage language="en" />);

    await userEvent.click(
      await screen.findByRole("checkbox", { name: "Bob Muster" }),
    );

    expect(
      await screen.findByRole("checkbox", {
        name: "Bob Muster",
        checked: true,
      }),
    ).toBeVisible();
    expect(sent(fetchMock, 1)).toEqual({
      path: "/api/groups/member",
      body: { group: "Side A", person: "Bob Muster", member: true },
    });

    await userEvent.click(screen.getByRole("checkbox", { name: "Bob Muster" }));

    expect(sent(fetchMock, 2).body).toEqual({
      group: "Side A",
      person: "Bob Muster",
      member: false,
    });
  });

  it("renames a group", async () => {
    const renamed = {
      ...GROUPS,
      groups: [{ name: "Family", members: [] }],
      undo: { keys: {} },
    };
    const fetchMock = serverAnswers(answer(200, GROUPS), answer(200, renamed));
    render(<GroupsPage language="en" />);
    const field = await screen.findByRole("textbox", {
      name: "Name of the group Side A",
    });

    await userEvent.clear(field);
    await userEvent.type(field, "Family{Enter}");

    expect(await screen.findByRole("region", { name: "Family" })).toBeVisible();
    expect(sent(fetchMock, 1)).toEqual({
      path: "/api/groups/rename",
      body: { name: "Side A", new_name: "Family" },
    });
  });

  it("asks before it deletes a group, and deletes nothing on Cancel", async () => {
    const fetchMock = serverAnswers(answer(200, GROUPS));
    render(<GroupsPage language="en" />);

    await userEvent.click(
      await screen.findByRole("button", { name: "Delete the group Side A" }),
    );

    expect(
      screen.getByText(
        "Delete the group Side A? The people stay in people.json.",
      ),
    ).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(
      screen.getByRole("button", { name: "Delete the group Side A" }),
    ).toBeVisible();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it("deletes a group after the reader confirms", async () => {
    const fetchMock = serverAnswers(
      answer(200, GROUPS),
      answer(200, { ...GROUPS, groups: [], undo: { keys: {} } }),
    );
    render(<GroupsPage language="en" />);

    await userEvent.click(
      await screen.findByRole("button", { name: "Delete the group Side A" }),
    );
    await userEvent.click(screen.getByRole("button", { name: "Delete" }));

    expect(await screen.findByText("No group exists.")).toBeVisible();
    expect(sent(fetchMock, 1)).toEqual({
      path: "/api/groups/delete",
      body: { name: "Side A" },
    });
  });

  it("takes the last change back with the undo of the server", async () => {
    const undo = { keys: { groups: { kind: "list" } } };
    const fetchMock = serverAnswers(
      answer(200, GROUPS),
      answer(200, { ...GROUPS, groups: [], undo }),
      answer(200, GROUPS),
    );
    render(<GroupsPage language="en" />);
    await userEvent.click(
      await screen.findByRole("button", { name: "Delete the group Side A" }),
    );
    await userEvent.click(screen.getByRole("button", { name: "Delete" }));

    await userEvent.click(
      await screen.findByRole("button", { name: "Undo the last change" }),
    );

    expect(await screen.findByRole("region", { name: "Side A" })).toBeVisible();
    expect(sent(fetchMock, 2)).toEqual({
      path: "/api/groups/undo",
      body: { undo },
    });
    expect(
      screen.queryByRole("button", { name: "Undo the last change" }),
    ).not.toBeInTheDocument();
  });

  it("shows the refusal of the server and keeps the input", async () => {
    serverAnswers(
      answer(200, GROUPS),
      answer(400, { error: "A group of that name already exists." }),
    );
    render(<GroupsPage language="en" />);
    const field = await screen.findByRole("textbox", {
      name: "Name of the new group",
    });

    await userEvent.type(field, "side a{Enter}");

    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("Status 400")).toBeVisible();
    expect(
      within(alert).getByText("A group of that name already exists."),
    ).toBeVisible();
    expect(field).toHaveValue("side a");
    expect(screen.getByRole("region", { name: "Side A" })).toBeVisible();
  });

  it("says so when the server does not answer a change", async () => {
    serverAnswers(answer(200, GROUPS), new TypeError("no connection"));
    render(<GroupsPage language="en" />);

    await userEvent.click(
      await screen.findByRole("checkbox", { name: "Bob Muster" }),
    );

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The server did not answer.",
    );
  });

  it("names a member that people.json does not hold and removes it", async () => {
    const fetchMock = serverAnswers(
      answer(200, GROUPS),
      answer(200, { ...GROUPS, undo: { keys: {} } }),
    );
    render(<GroupsPage language="en" />);

    expect(
      await screen.findByText("people.json does not hold this person."),
    ).toBeVisible();
    await userEvent.click(
      screen.getByRole("button", {
        name: "Remove Emil from the group Side A",
      }),
    );

    expect(sent(fetchMock, 1).body).toEqual({
      group: "Side A",
      person: "Emil",
      member: false,
    });
  });

  it("names the command and the queue when the archive has no people.json", async () => {
    serverAnswers(
      answer(200, { has_people_file: false, people: [], groups: [] }),
    );

    render(<GroupsPage language="en" />);

    expect(
      await screen.findByRole("heading", {
        name: "The archive has no people.json",
      }),
    ).toBeVisible();
    expect(screen.getByText("corpus people --draft")).toBeVisible();
    expect(
      screen.getByRole("link", {
        name: "Open the queue of people in the classic UI",
      }),
    ).toHaveAttribute("href", "/classic/people");
    expect(
      screen.queryByRole("button", { name: "Create group" }),
    ).not.toBeInTheDocument();
  });

  it("links to the queue when people.json holds no person that the reader kept", async () => {
    serverAnswers(
      answer(200, { has_people_file: true, people: [], groups: [] }),
    );

    render(<GroupsPage language="en" />);

    expect(
      await screen.findByText(/people.json holds no person that you kept/),
    ).toBeVisible();
    expect(
      screen.getByRole("link", {
        name: "Open the queue of people in the classic UI",
      }),
    ).toBeVisible();
    expect(screen.getByText("No group exists.")).toBeVisible();
  });

  it("shows the status and the message when the groups do not load, and loads again", async () => {
    const fetchMock = serverAnswers(
      answer(409, { error: "people.json exists but is not readable JSON." }),
      answer(200, GROUPS),
    );
    render(<GroupsPage language="en" />);

    const alert = await screen.findByRole("alert");
    expect(
      within(alert).getByRole("heading", { name: "The groups did not load" }),
    ).toBeVisible();
    expect(within(alert).getByText("Status 409")).toBeVisible();
    await userEvent.click(screen.getByRole("button", { name: "Reload" }));

    expect(await screen.findByRole("region", { name: "Side A" })).toBeVisible();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("says so when the server does not answer the first request", async () => {
    serverAnswers(new TypeError("no connection"));

    render(<GroupsPage language="en" />);

    expect(await screen.findByText("The server did not answer.")).toBeVisible();
  });

  it("shows German texts when the language is German", async () => {
    serverAnswers(answer(200, GROUPS));

    render(<GroupsPage language="de" />);

    expect(
      await screen.findByRole("heading", { level: 1, name: "Gruppen" }),
    ).toBeVisible();
    expect(
      screen.getByRole("button", { name: "Gruppe Side A löschen" }),
    ).toBeVisible();
    expect(
      screen.getByRole("group", { name: "Personen in der Gruppe Side A" }),
    ).toBeVisible();
  });

  it("reaches each control of a group with the keyboard", async () => {
    serverAnswers(answer(200, GROUPS));
    render(<GroupsPage language="en" />);
    await screen.findByRole("region", { name: "Side A" });

    await userEvent.tab();
    expect(
      screen.getByRole("textbox", { name: "Name of the new dispute" }),
    ).toHaveFocus();
    await userEvent.tab();
    expect(
      screen.getByRole("button", { name: "Create dispute" }),
    ).toHaveFocus();
    await userEvent.tab();
    expect(
      screen.getByRole("textbox", { name: "Name of the new group" }),
    ).toHaveFocus();
    await userEvent.tab();
    expect(screen.getByRole("button", { name: "Create group" })).toHaveFocus();
    await userEvent.tab();
    expect(
      screen.getByRole("textbox", { name: "Name of the group Side A" }),
    ).toHaveFocus();
    await userEvent.tab();
    expect(screen.getByRole("button", { name: "Rename" })).toHaveFocus();
    await userEvent.tab();
    expect(
      screen.getByRole("combobox", { name: "Dispute of the group Side A" }),
    ).toHaveFocus();
    await userEvent.tab();
    expect(
      screen.getByRole("combobox", { name: "Colour of the group Side A" }),
    ).toHaveFocus();
    await userEvent.tab();
    expect(
      screen.getByRole("textbox", { name: "Description of the group Side A" }),
    ).toHaveFocus();
    await userEvent.tab();
    expect(
      screen.getByRole("button", { name: "Save description" }),
    ).toHaveFocus();
    await userEvent.tab();
    expect(
      screen.getByRole("checkbox", { name: "Anna Beispiel" }),
    ).toHaveFocus();
  });
});
