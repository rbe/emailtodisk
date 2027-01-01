// id: ADR-2027-01-01-uph
import type { ShellPerson } from "@rbe/orgme-contract";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { DirectoryRow } from "../api";
import { PeoplePackagePage } from "../package";
import { ANNA, BERND, peopleServer } from "./peopleFixtures";

const BASE = "";
// Invented persons of OrgMe.
const SHELL: ShellPerson[] = [
  { id: "id-anna", name: "anna  beispiel", href: "/entity/id-anna" },
  { id: "id-carla", name: "Carla Muster", href: "/entity/id-carla" },
];

async function openPerson(
  row: DirectoryRow,
  persons?: () => Promise<ShellPerson[]>,
) {
  const api = peopleServer([row], {
    link: (_body, now) => now,
    unlink: (_body, now) => now,
  });
  render(<PeoplePackagePage apiBase={BASE} language="en" persons={persons} />);
  const user = userEvent.setup();
  await user.click(
    await screen.findByRole("button", { name: new RegExp(row.name) }),
  );
  return { api, user };
}

const linkPanel = () =>
  screen.findByRole("region", { name: "Person in OrgMe" });

afterEach(() => {
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

describe("the link of a person to OrgMe", () => {
  it("suggests the equal name and links only after a click", async () => {
    const { api, user } = await openPerson(ANNA, async () => SHELL);
    const button = await within(await linkPanel()).findByRole("button", {
      name: /Link to anna/,
    });
    expect(api.to("POST", "/api/people/link")).toHaveLength(0);

    await user.click(button);

    expect(api.to("POST", "/api/people/link")[0]?.body).toEqual({
      name: "Anna Beispiel",
      orgme_person: "id-anna",
    });
  });

  it("suggests nobody without an equal name and links the chosen person", async () => {
    const { api, user } = await openPerson(BERND, async () => SHELL);
    const panel = within(await linkPanel());
    await user.selectOptions(
      await panel.findByRole("combobox", { name: "Another person" }),
      "Carla Muster",
    );
    expect(panel.queryByText("Same name in OrgMe:")).toBeNull();
    await user.click(panel.getByRole("button", { name: "Link" }));
    expect(api.to("POST", "/api/people/link")[0]?.body).toEqual({
      name: "Bernd Muster",
      orgme_person: "id-carla",
    });
  });

  it("shows the linked person with its page in OrgMe and removes the link", async () => {
    const row = { ...ANNA, orgme_person: "id-carla" };
    const { api, user } = await openPerson(row, async () => SHELL);
    const panel = within(await linkPanel());
    expect(
      await panel.findByRole("link", { name: "Carla Muster" }),
    ).toHaveAttribute("href", "/entity/id-carla");
    await user.click(panel.getByRole("button", { name: "Remove the link" }));
    expect(api.to("POST", "/api/people/unlink")[0]?.body).toEqual({
      name: "Anna Beispiel",
    });
  });

  it("changes the link of a linked person in one step", async () => {
    const row = { ...ANNA, orgme_person: "id-anna" };
    const { api, user } = await openPerson(row, async () => SHELL);
    const panel = within(await linkPanel());
    const choice = await panel.findByRole("combobox", {
      name: "Another person",
    });
    expect(within(choice).queryByRole("option", { name: /anna/ })).toBeNull();
    await user.selectOptions(choice, "Carla Muster");
    await user.click(panel.getByRole("button", { name: "Link" }));
    expect(api.to("POST", "/api/people/link")[0]?.body).toEqual({
      name: "Anna Beispiel",
      orgme_person: "id-carla",
    });
  });

  it("numbers two persons of OrgMe with one name", async () => {
    const twin = { id: "id-2", name: "Anna Beispiel", href: "/entity/id-2" };
    const { api, user } = await openPerson(ANNA, async () => [...SHELL, twin]);
    await user.click(
      await within(await linkPanel()).findByRole("button", {
        name: "Link to Anna Beispiel (2)",
      }),
    );
    expect(api.to("POST", "/api/people/link")[0]?.body).toEqual({
      name: "Anna Beispiel",
      orgme_person: "id-2",
    });
  });

  it("names loading and an empty list", async () => {
    let answer: (persons: ShellPerson[]) => void = () => {};
    await openPerson(ANNA, () => new Promise((done) => (answer = done)));
    expect(
      await screen.findByText("Loading the persons of OrgMe."),
    ).toBeVisible();
    answer([]);
    expect(await screen.findByText("OrgMe has no persons yet.")).toBeVisible();
  });

  it("says that a linked person is deleted in OrgMe and keeps the link", async () => {
    const row = { ...ANNA, orgme_person: "id-gone" };
    const { api } = await openPerson(row, async () => SHELL);
    expect(
      await screen.findByText("The linked person is deleted in OrgMe."),
    ).toBeVisible();
    expect(
      screen.getByRole("button", { name: "Remove the link" }),
    ).toBeVisible();
    expect(api.to("POST", "/api/people/unlink")).toHaveLength(0);
  });

  it("does not say deleted when the persons of OrgMe did not load", async () => {
    const row = { ...ANNA, orgme_person: "id-anna" };
    const read = vi
      .fn<() => Promise<ShellPerson[]>>()
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValue(SHELL);
    const { user } = await openPerson(row, read);
    expect(
      await screen.findByText(/persons of OrgMe did not load/),
    ).toBeVisible();
    expect(screen.queryByText(/is deleted in OrgMe/)).toBeNull();

    await user.click(
      within(await linkPanel()).getByRole("button", { name: "Reload" }),
    );
    expect(
      await screen.findByRole("link", { name: "anna beispiel" }),
    ).toBeVisible();
  });

  it("shows nothing of OrgMe when the page runs on its own", async () => {
    await openPerson(ANNA);
    expect(screen.queryByText("Person in OrgMe")).toBeNull();
  });
});
