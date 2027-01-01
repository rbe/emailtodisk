// id: ADR-0014
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Groups, PersonCard, Timeline } from "../api";
import { fakeServer, json } from "../fakeServer";
import { ReadShellPersons } from "../shellPersons";
import { PersonPage } from "./PersonPage";

const NAME = "Anna Example";
const CARD_URL = `/api/people/card?name=${encodeURIComponent(NAME)}`;

const CARD: PersonCard = {
  kind: "person",
  name: NAME,
  mentions: 7,
  quotes: [],
  units: 4,
  addresses: [{ name: NAME, address: "anna@example.test" }],
  identities: [
    {
      name: "A. Example",
      address: "a.example@example.test",
      person: NAME,
      units: 2,
    },
  ],
  clusters: [],
};

const GROUPS: Groups = {
  has_people_file: true,
  people: [NAME],
  groups: [
    { name: "Team", members: [{ name: NAME, known: true }] },
    { name: "Family", members: [{ name: "Bob Example", known: true }] },
  ],
};

const EMPTY_TIMELINE: Timeline = {
  focus: null,
  note: "",
  months: [],
  undated: { key: "undated", label: "", count: 0, open: false, records: [] },
};

function routes(overrides: Record<string, () => Response | object> = {}) {
  return {
    [`GET ${CARD_URL}`]: () => CARD,
    "GET /api/groups": () => GROUPS,
    "POST /api/timeline": () => EMPTY_TIMELINE,
    "GET /api/lookups": () => ({ event_kinds: [] }),
    "GET /api/people": () => ({ directory: [] }),
    ...overrides,
  };
}

function open(name: string) {
  window.history.pushState({}, "", `/person?name=${encodeURIComponent(name)}`);
}

beforeEach(() => {
  window.localStorage.setItem("corpus.language", "en");
  open(NAME);
});

afterEach(() => {
  vi.unstubAllGlobals();
  window.localStorage.clear();
  window.history.pushState({}, "", "/");
});

describe("the page of one person", () => {
  it("shows the name, the card, and the identities from the server", async () => {
    fakeServer(routes());

    render(<PersonPage language="en" />);

    expect(
      await screen.findByRole("heading", { level: 1, name: NAME }),
    ).toBeVisible();
    const card = await screen.findByRole("region", { name: "Person" });
    expect(await within(card).findByText("person")).toBeVisible();
    expect(within(card).getByText("7")).toBeVisible();
    expect(within(card).getByText("4")).toBeVisible();
    expect(within(card).getByText(`${NAME} anna@example.test`)).toBeVisible();
    expect(
      within(card).getByText(
        `A. Example a.example@example.test · 2 units · entry in people.json: ${NAME}`,
      ),
    ).toBeVisible();
  });

  it("lists the groups that hold the name and links each to the timeline of the group", async () => {
    fakeServer(routes());

    render(<PersonPage language="en" />);

    const groups = await screen.findByRole("region", { name: "Groups" });
    const link = await within(groups).findByRole("link", { name: "Team" });
    expect(link).toHaveAttribute("href", "timeline?group=Team");
    expect(within(groups).queryByText("Family")).toBeNull();
  });

  it("says in words that the person is in no group", async () => {
    fakeServer(
      routes({ "GET /api/groups": () => ({ ...GROUPS, groups: [] }) }),
    );

    render(<PersonPage language="en" />);

    expect(await screen.findByText("The person is in no group.")).toBeVisible();
  });

  it("says in words that the groups did not load, and does not claim no group", async () => {
    fakeServer(
      routes({ "GET /api/groups": () => json(500, { error: "broken" }) }),
    );

    render(<PersonPage language="en" />);

    expect(await screen.findByText("The groups did not load.")).toBeVisible();
    expect(screen.queryByText("The person is in no group.")).toBeNull();
  });

  it("links to the full timeline with the person filter", async () => {
    fakeServer(routes());

    render(<PersonPage language="en" />);

    const link = await screen.findByRole("link", {
      name: "Open the full timeline with this filter",
    });
    expect(link).toHaveAttribute("href", "timeline?person=Anna+Example");
  });

  // id: ADR-2026-12-14-z4w
  it("links to the page Chronology with the person in the form", async () => {
    fakeServer(routes());

    render(<PersonPage language="en" />);

    const link = await screen.findByRole("link", {
      name: "Write a chronology",
    });
    expect(link).toHaveAttribute("href", "chronology?person=Anna+Example");
  });

  it("asks the timeline for this person in every role", async () => {
    const api = fakeServer(routes());

    render(<PersonPage language="en" />);

    await screen.findByRole("heading", {
      level: 2,
      name: "Timeline of the person",
    });
    const calls = api.to("POST", "/api/timeline");
    expect(calls).toHaveLength(1);
    expect(calls[0]!.body).toEqual({
      people: [NAME],
      roles: ["said_by", "said_to", "about"],
    });
  });

  it("asks the timeline again with the roles that the reader ticks", async () => {
    const api = fakeServer(routes());
    render(<PersonPage language="en" />);
    await screen.findByRole("heading", {
      level: 2,
      name: "Timeline of the person",
    });

    await userEvent.click(screen.getByRole("checkbox", { name: /About/ }));
    await userEvent.click(screen.getByRole("button", { name: "Apply filter" }));

    await waitFor(() =>
      expect(api.to("POST", "/api/timeline")).toHaveLength(2),
    );
    expect(api.to("POST", "/api/timeline")[1]!.body).toEqual({
      people: [NAME],
      roles: ["said_by", "said_to"],
    });
  });

  it("says that a name is not in people.json and still shows the timeline", async () => {
    const api = fakeServer(
      routes({
        [`GET ${CARD_URL}`]: () => json(404, { error: "No such person." }),
      }),
    );

    render(<PersonPage language="en" />);

    expect(
      await screen.findByText("Anna Example is not in people.json."),
    ).toBeVisible();
    expect(screen.queryByRole("alert")).toBeNull();
    await waitFor(() =>
      expect(api.to("POST", "/api/timeline")[0]!.body).toEqual({
        people: [NAME],
        roles: ["said_by", "said_to", "about"],
      }),
    );
  });

  it("shows the error state with a reload control when the card fails", async () => {
    const api = fakeServer(
      routes({
        [`GET ${CARD_URL}`]: () => json(500, { error: "The index is broken." }),
      }),
    );

    render(<PersonPage language="en" />);

    const alert = await screen.findByRole("alert");
    expect(within(alert).getByText("The person did not load")).toBeVisible();
    expect(within(alert).getByText("Status 500")).toBeVisible();
    expect(within(alert).getByText("The index is broken.")).toBeVisible();
    await userEvent.click(
      within(alert).getByRole("button", { name: "Reload" }),
    );
    await waitFor(() => expect(api.to("GET", CARD_URL)).toHaveLength(2));
  });

  it("shows an empty state and asks nothing when the address names no person", async () => {
    window.history.pushState({}, "", "/person");
    const api = fakeServer(routes());

    render(<PersonPage language="en" />);

    expect(
      screen.getByRole("heading", { level: 1, name: "No person chosen" }),
    ).toBeVisible();
    expect(api.calls).toHaveLength(0);
  });

  it("shows the texts in German", async () => {
    window.localStorage.setItem("corpus.language", "de");
    fakeServer(routes());

    render(<PersonPage language="de" />);

    expect(
      await screen.findByRole("region", { name: "Gruppen" }),
    ).toBeVisible();
    expect(await screen.findByText("Erwähnungen")).toBeVisible();
    expect(
      await screen.findByRole("link", {
        name: "Die ganze Zeitleiste mit diesem Filter öffnen",
      }),
    ).toBeVisible();
    expect(
      await screen.findByRole("heading", {
        level: 2,
        name: "Zeitleiste der Person",
      }),
    ).toBeVisible();
  });

  it("reaches each link and control by keyboard", async () => {
    fakeServer(routes());
    render(<PersonPage language="en" />);
    const link = await screen.findByRole("link", {
      name: "Open the full timeline with this filter",
    });

    link.focus();

    expect(link).toHaveFocus();
    expect(link).not.toHaveAttribute("tabindex", "-1");
    expect(
      await screen.findByRole("button", { name: "Apply filter" }),
    ).not.toHaveAttribute("tabindex", "-1");
  });
});

// id: ADR-2027-01-01-uph
describe("the link to OrgMe on the page of a person", () => {
  async function openCard(orgme_person: string) {
    fakeServer(
      routes({ [`GET ${CARD_URL}`]: () => ({ ...CARD, orgme_person }) }),
    );
    const read = vi.fn(async () => [
      { id: "id-anna", name: "Anna in OrgMe", href: "/entity/id-anna" },
    ]);
    render(
      <ReadShellPersons.Provider value={read}>
        <PersonPage language="en" />
      </ReadShellPersons.Provider>,
    );
    await screen.findByText("anna@example.test", { exact: false });
    return read;
  }

  it("leads to the linked person", async () => {
    await openCard("id-anna");
    expect(
      await screen.findByRole("link", { name: "Anna in OrgMe" }),
    ).toHaveAttribute("href", "/entity/id-anna");
  });

  it("leads to the page People when the linked person is deleted", async () => {
    await openCard("id-gone");
    expect(
      await screen.findByRole("link", {
        name: "Remove the link on the page People",
      }),
    ).toHaveAttribute("href", "people");
  });

  it("does not ask OrgMe without a link", async () => {
    expect(await openCard("")).not.toHaveBeenCalled();
  });
});
