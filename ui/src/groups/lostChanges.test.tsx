// id: ADR-0016 ADR-2027-01-01-n4s
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import type { Groups } from "../api";
import { type Handler, fakeServer, json } from "../fakeServer";
import { GroupsPage } from "./GroupsPage";

const START: Groups = {
  has_people_file: true,
  people: [],
  colours: ["red"],
  groups: [
    { name: "Side A", members: [] },
    { name: "Side B", members: [] },
  ],
};
const UNDO = { keys: {} };

function openPage(handlers: Record<string, Handler>) {
  const api = fakeServer({ "GET /api/groups": () => START, ...handlers });
  const page = render(<GroupsPage language="en" />);
  return { api, page };
}

const field = (name: string) => screen.findByRole("textbox", { name });

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("keeps a refused text of one group over the undo in another group", async () => {
  openPage({
    "POST /api/groups/describe": () => json(400, { error: "Too long." }),
    "POST /api/groups/colour": () => ({ ...START, undo: UNDO }),
    "POST /api/groups/undo": () => START,
  });
  const text = await field("Description of the group Side B");
  await userEvent.type(text, "Long");
  await userEvent.tab();
  await screen.findByText(/Too long\./);
  await userEvent.selectOptions(
    screen.getByLabelText("Colour of the group Side A"),
    "red",
  );

  await userEvent.click(
    await screen.findByRole("button", { name: "Undo the last change" }),
  );

  await vi.waitFor(() =>
    expect(
      screen.queryByRole("button", { name: "Undo the last change" }),
    ).toBeNull(),
  );
  expect(text).toBeInTheDocument();
  expect(text).toHaveValue("Long");
});

it("takes back only the change that the page offered at the click", async () => {
  const { api } = openPage({
    "POST /api/groups/describe": () => ({ ...START, undo: UNDO }),
    "POST /api/groups/colour": () => ({ ...START, undo: UNDO }),
  });
  await field("Description of the group Side A");
  await userEvent.selectOptions(
    screen.getByLabelText("Colour of the group Side A"),
    "red",
  );
  const undo = await screen.findByRole("button", {
    name: "Undo the last change",
  });
  await userEvent.type(await field("Description of the group Side A"), "Close");

  await userEvent.click(undo);

  await vi.waitFor(() =>
    expect(api.to("POST", "/api/groups/describe")).toHaveLength(1),
  );
  await vi.waitFor(() => expect(undo).toBeEnabled());
  expect(api.to("POST", "/api/groups/undo")).toHaveLength(0);
});

it("goes on with the new name when the answer to a rename got lost", async () => {
  let groups = START;
  const { api } = openPage({
    "GET /api/groups": () => groups,
    "POST /api/groups/rename": () => {
      groups = { ...START, groups: [{ name: "Family", members: [] }] };
      throw new TypeError("Failed to fetch");
    },
    "POST /api/groups/describe": () => groups,
  });
  const name = await field("Name of the group Side A");
  await userEvent.clear(name);
  await userEvent.type(name, "Family");
  await userEvent.tab();
  await userEvent.click(
    await screen.findByRole("button", { name: "Try to save again" }),
  );
  await userEvent.type(await field("Description of the group Family"), "Close");
  await userEvent.tab();

  await vi.waitFor(() =>
    expect(api.to("POST", "/api/groups/describe")[0]?.body).toEqual({
      name: "Family",
      description: "Close",
    }),
  );
  expect(api.to("POST", "/api/groups/rename")).toHaveLength(1);
});

it("says that a change is lost when the page is gone", async () => {
  const say = vi.spyOn(window, "alert").mockImplementation(() => {});
  const { page } = openPage({
    "POST /api/groups/describe": () => json(409, { error: "Busy." }),
  });
  await userEvent.type(await field("Description of the group Side A"), "x");

  page.unmount();

  await vi.waitFor(() =>
    expect(say).toHaveBeenCalledWith("Your last change is not stored. Busy."),
  );
});
