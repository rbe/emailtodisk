// id: ADR-0014
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { type Timeline, timelineHref } from "../api";
import { ApiBase } from "../apiBase";
import type { Language } from "../language";
import { TimelinePage } from "./TimelinePage";

const NO_UNDATED = {
  key: "undated",
  label: "Undated",
  count: 0,
  open: false,
  records: [],
};

const EMPTY: Timeline = {
  focus: null,
  note: "",
  months: [],
  undated: NO_UNDATED,
};

const PEOPLE = {
  directory: [
    {
      kind: "person",
      status: "kept",
      name: "Anna Example",
      aliases: [],
      address: "anna@example.test",
    },
    {
      kind: "person",
      status: "kept",
      name: "Bert Example",
      aliases: [],
      address: "bert@example.test",
    },
  ],
};

const GROUPS = {
  has_people_file: true,
  people: ["Anna Example"],
  groups: [{ name: "Team", members: [{ name: "Anna Example", known: true }] }],
};

type Body = Record<string, unknown>;

function serve(answer: (body: Body) => Timeline = () => EMPTY) {
  const bodies: Body[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn<typeof fetch>(async (input, init) => {
      const path = String(input);
      const reply = (value: unknown) =>
        new Response(JSON.stringify(value), { status: 200 });
      if (path === "/api/timeline") {
        const body = JSON.parse(String(init?.body)) as Body;
        bodies.push(body);
        return reply(answer(body));
      }
      if (path === "/api/people") return reply(PEOPLE);
      if (path === "/api/groups") return reply(GROUPS);
      if (path === "/api/lookups") return reply({ event_kinds: [] });
      return new Response("{}", { status: 404 });
    }),
  );
  return bodies;
}

function renderPage(language: Language = "en") {
  return render(
    <ApiBase.Provider value="">
      <TimelinePage language={language} />
    </ApiBase.Provider>,
  );
}

beforeEach(() => {
  window.localStorage.setItem("corpus.language", "en");
  window.history.replaceState(null, "", "/timeline");
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("the person filter of the timeline", () => {
  it("sends no filter field before the reader applies one", async () => {
    const bodies = serve();
    renderPage();
    await screen.findByRole("group", { name: "Filter the timeline by people" });
    expect(bodies).toEqual([{}]);
  });

  it("sends the people and the three roles on apply", async () => {
    const user = userEvent.setup();
    const bodies = serve();
    renderPage();
    await user.type(
      await screen.findByLabelText(/^People/),
      "Anna Example; bert@example.test",
    );
    await user.click(screen.getByRole("button", { name: "Apply filter" }));
    await waitFor(() => expect(bodies).toHaveLength(2));
    expect(bodies[1]).toEqual({
      people: ["Anna Example", "bert@example.test"],
      roles: ["said_by", "said_to", "about"],
    });
  });

  it("offers the people of people.json as suggestions", async () => {
    const user = userEvent.setup();
    const bodies = serve();
    renderPage();
    await user.type(await screen.findByLabelText(/^People/), "bert");
    await user.click(
      await screen.findByRole("button", { name: /Bert Example/ }),
    );
    await user.click(screen.getByRole("button", { name: "Apply filter" }));
    await waitFor(() => expect(bodies).toHaveLength(2));
    expect(bodies[1]!.people).toEqual(["Bert Example"]);
  });

  it("sends only the roles that are ticked", async () => {
    const user = userEvent.setup();
    const bodies = serve();
    renderPage();
    await user.type(await screen.findByLabelText(/^People/), "Anna Example");
    await user.click(screen.getByRole("checkbox", { name: "Said to" }));
    await user.click(screen.getByRole("checkbox", { name: "About" }));
    await user.click(screen.getByRole("button", { name: "Apply filter" }));
    await waitFor(() => expect(bodies).toHaveLength(2));
    expect(bodies[1]!.roles).toEqual(["said_by"]);
  });

  it("takes no filter when no role is ticked", async () => {
    const user = userEvent.setup();
    serve();
    renderPage();
    await user.type(await screen.findByLabelText(/^People/), "Anna Example");
    for (const name of ["Said by", "Said to", "About"]) {
      await user.click(screen.getByRole("checkbox", { name }));
    }
    expect(screen.getByText("Tick at least one role.")).toBeTruthy();
    expect(
      (
        screen.getByRole("button", {
          name: "Apply filter",
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(true);
  });

  it("sends the group that the select names", async () => {
    const user = userEvent.setup();
    const bodies = serve();
    renderPage();
    await screen.findByRole("option", { name: "Team" });
    await user.selectOptions(screen.getByLabelText("Group"), "Team");
    await user.click(screen.getByRole("button", { name: "Apply filter" }));
    await waitFor(() => expect(bodies).toHaveLength(2));
    expect(bodies[1]).toEqual({
      group: "Team",
      roles: ["said_by", "said_to", "about"],
    });
  });

  it("reads person and group from the address on load", async () => {
    window.history.replaceState(
      null,
      "",
      "/timeline?person=Anna%20Example%3B%20Bert%20Example&group=Team",
    );
    const bodies = serve();
    renderPage();
    await screen.findByRole("group", { name: "Filter the timeline by people" });
    expect(bodies[0]).toEqual({
      people: ["Anna Example", "Bert Example"],
      group: "Team",
      roles: ["said_by", "said_to", "about"],
    });
    expect((screen.getByLabelText(/^People/) as HTMLInputElement).value).toBe(
      "Anna Example; Bert Example",
    );
  });

  it("clears the filter and asks for the whole timeline", async () => {
    const user = userEvent.setup();
    window.history.replaceState(null, "", "/timeline?person=Anna");
    const bodies = serve();
    renderPage();
    await screen.findByRole("group", { name: "Filter the timeline by people" });
    await user.click(screen.getByRole("button", { name: "Clear filter" }));
    await waitFor(() => expect(bodies).toHaveLength(2));
    expect(bodies[1]).toEqual({});
    expect((screen.getByLabelText(/^People/) as HTMLInputElement).value).toBe(
      "",
    );
  });

  it("shows the note of the server and the empty state of a filter", async () => {
    window.history.replaceState(null, "", "/timeline?group=Nobody");
    serve(() => ({
      ...EMPTY,
      note: "No group named 'Nobody' in people.json.",
    }));
    renderPage();
    expect(
      await screen.findByText("No group named 'Nobody' in people.json."),
    ).toBeTruthy();
    expect(screen.getByText("No record matches this filter.")).toBeTruthy();
  });

  it("keeps the text for an archive without records when no filter is set", async () => {
    serve();
    renderPage();
    expect(await screen.findByText("No records in the index.")).toBeTruthy();
  });

  it("shows German texts", async () => {
    window.localStorage.setItem("corpus.language", "de");
    serve();
    renderPage("de");
    expect(
      await screen.findByRole("group", {
        name: "Zeitleiste nach Personen filtern",
      }),
    ).toBeTruthy();
    expect(screen.getByLabelText("Gruppe")).toBeTruthy();
    expect(screen.getByRole("checkbox", { name: "Gesagt von" })).toBeTruthy();
    expect(
      screen.getByRole("button", { name: "Filter anwenden" }),
    ).toBeTruthy();
    expect(
      screen.getByRole("button", { name: "Filter entfernen" }),
    ).toBeTruthy();
  });
});

describe("timelineHref", () => {
  it("returns a relative link with the person and the group", () => {
    expect(timelineHref({ person: "Anna Example", group: "Team" })).toBe(
      "timeline?person=Anna+Example&group=Team",
    );
    expect(timelineHref({ group: "A&B" })).toBe("timeline?group=A%26B");
    expect(timelineHref()).toBe("timeline");
    expect(timelineHref({ person: "x" }).startsWith("/")).toBe(false);
  });
});
