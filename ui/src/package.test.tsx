// id: ADR-2026-12-13-r22
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Overview } from "./api";
import { emailtodiskUi, navGroup, navGroups, routes } from "./package";

const API_BASE = "/api/subsystems/emailtodisk";

const OVERVIEW: Overview = {
  has_index: true,
  built_at: "2026-11-26T10:00:00",
  time_span: { first: "2023-11-30", last: "2024-03-02" },
  units: 2,
  records: 3,
  records_by_kind: [{ kind: "request", records: 3 }],
  people: [
    {
      key: "anna@example.test",
      name: "Anna Beispiel",
      address: "anna@example.test",
      conversation: "",
      records: 3,
    },
  ],
};

function serverAnswers(body: unknown) {
  const fetchMock = vi.fn<typeof fetch>(
    async () => new Response(JSON.stringify(body)),
  );
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

// The requests of the page itself. The notice of a stale index asks the state
// of the index on each page, and the tests of the notice cover that request.
function pageUrls(fetchMock: ReturnType<typeof vi.fn<typeof fetch>>): string[] {
  return fetchMock.mock.calls
    .map((call) => String(call[0]))
    .filter((url) => !url.endsWith("/api/index/state"));
}

afterEach(() => {
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

describe("the UI package emailtodisk/ui", () => {
  it("names one route for each item of its group in the sidebar", () => {
    expect(navGroup.id).toBe("emailtodisk");
    // The routes unit and person have no item: they are reached by a link.
    expect(navGroup.items.map((item) => item.href)).toEqual(
      routes
        .filter((route) => route.path !== "unit" && route.path !== "person")
        .map((route) => route.path),
    );
    expect(emailtodiskUi).toEqual({ navGroup, navGroups, routes });
  });

  it("has the same items in German and in English, with the labels of each language", () => {
    const places = (group: typeof navGroup) =>
      group.items.map(({ id, href }) => ({ id, href }));

    expect(places(navGroups.en)).toEqual(places(navGroups.de));
    expect(navGroup).toBe(navGroups.de);
    expect(navGroups.de.items[0]!.label).toBe("Übersicht");
    expect(navGroups.en.items[0]!.label).toBe("Overview");
  });

  it("follows the language of the shell and shows no switch then", async () => {
    window.localStorage.setItem("corpus.language", "en");
    serverAnswers(OVERVIEW);
    const Overview = routes[0]!.Page;

    const { rerender } = render(<Overview apiBase={API_BASE} language="de" />);

    expect(
      await screen.findByRole("heading", { level: 1, name: "Übersicht" }),
    ).toBeVisible();
    expect(screen.queryByRole("button", { name: "English" })).toBeNull();

    rerender(<Overview apiBase={API_BASE} language="en" />);

    expect(
      screen.getByRole("heading", { level: 1, name: "Overview" }),
    ).toBeVisible();
    expect(window.localStorage.getItem("corpus.language")).toBe("en");
  });

  it("keeps its own switch in a shell that gives no language", async () => {
    window.localStorage.setItem("corpus.language", "en");
    serverAnswers(OVERVIEW);
    const Overview = routes[0]!.Page;

    render(<Overview apiBase={API_BASE} />);
    await userEvent.click(screen.getByRole("button", { name: "Deutsch" }));

    expect(
      await screen.findByRole("heading", { level: 1, name: "Übersicht" }),
    ).toBeVisible();
  });

  it("asks the API under apiBase and links a person to the relative page of that person", async () => {
    window.localStorage.setItem("corpus.language", "en");
    const fetchMock = serverAnswers(OVERVIEW);
    const Overview = routes[0]!.Page;

    render(<Overview apiBase={API_BASE} />);

    const anna = await screen.findByRole("link", { name: /Anna Beispiel/ });
    expect(pageUrls(fetchMock)[0]).toBe(`${API_BASE}/api/overview`);
    expect(anna.getAttribute("href")).toMatch(/^person\?name=/);
  });

  it("asks the state of the index under apiBase and shows the stale notice inside OrgMe", async () => {
    window.localStorage.setItem("corpus.language", "en");
    const fetchMock = serverAnswers({ ...OVERVIEW, people_changed: true });
    const Overview = routes[0]!.Page;

    render(<Overview apiBase={API_BASE} />);

    expect(
      await screen.findByText(/^people.json changed after the index was built/),
    ).toBeVisible();
    const urls = fetchMock.mock.calls.map((call) => String(call[0]));
    expect(urls).toContain(`${API_BASE}/api/index/state`);
  });

  it("names the route timeline with the item Zeitleiste and asks the timeline under apiBase", async () => {
    window.localStorage.setItem("corpus.language", "en");
    const fetchMock = vi.fn<typeof fetch>(async (input) =>
      String(input).endsWith("/api/lookups")
        ? new Response(JSON.stringify({ event_kinds: [] }))
        : new Response(
            JSON.stringify({
              focus: null,
              note: "",
              months: [],
              undated: {
                key: "undated",
                label: "Undated",
                count: 0,
                open: false,
                records: [],
              },
            }),
          ),
    );
    vi.stubGlobal("fetch", fetchMock);
    const route = routes.find((candidate) => candidate.path === "timeline");

    expect(route).toBeDefined();
    expect(navGroup.items).toContainEqual(
      expect.objectContaining({ href: "timeline", label: "Zeitleiste" }),
    );
    const Timeline = route!.Page;
    render(<Timeline apiBase={API_BASE} />);

    expect(await screen.findByText("No records in the index.")).toBeVisible();
    const urls = fetchMock.mock.calls.map((call) => String(call[0]));
    expect(urls).toContain(`${API_BASE}/api/timeline`);
    expect(urls.every((url) => url.startsWith(`${API_BASE}/api/`))).toBe(true);
  });

  it("names the route query with the item Suche and asks the query under apiBase", async () => {
    window.localStorage.setItem("corpus.language", "en");
    const fetchMock = vi.fn<typeof fetch>(async (input) =>
      String(input).endsWith("/api/query")
        ? new Response(JSON.stringify({ matched_units: 0, units: [] }))
        : new Response(
            JSON.stringify({
              event_kinds: [],
              directory: [],
              names: [],
              queries: {},
            }),
          ),
    );
    vi.stubGlobal("fetch", fetchMock);
    const route = routes.find((candidate) => candidate.path === "query");

    expect(route).toBeDefined();
    expect(navGroup.items).toContainEqual(
      expect.objectContaining({ href: "query", label: "Suche" }),
    );
    const Query = route!.Page;
    render(<Query apiBase={API_BASE} />);

    expect(await screen.findByText("No hits.")).toBeVisible();
    const urls = fetchMock.mock.calls.map((call) => String(call[0]));
    expect(urls).toContain(`${API_BASE}/api/query`);
    expect(urls.every((url) => url.startsWith(`${API_BASE}/api/`))).toBe(true);
    expect(screen.queryByRole("link")).toBeNull();
  });

  it("names the route people with the item Personen and asks the people under apiBase", async () => {
    window.localStorage.setItem("corpus.language", "en");
    const fetchMock = vi.fn<typeof fetch>(async (input) =>
      String(input).endsWith("/api/lookups")
        ? new Response(JSON.stringify({ event_kinds: [], person_statuses: [] }))
        : new Response(
            JSON.stringify({
              directory: [],
              people: 0,
              review: 0,
              ignore: 0,
              distinct: 0,
              topics: 0,
              queue: 0,
            }),
          ),
    );
    vi.stubGlobal("fetch", fetchMock);
    const route = routes.find((candidate) => candidate.path === "people");

    expect(route).toBeDefined();
    expect(navGroup.items).toContainEqual(
      expect.objectContaining({ href: "people", label: "Personen" }),
    );
    const People = route!.Page;
    render(<People apiBase={API_BASE} />);

    expect(
      await screen.findByText("people.json holds no entry yet."),
    ).toBeVisible();
    const urls = pageUrls(fetchMock).sort();
    expect(urls).toEqual([`${API_BASE}/api/lookups`, `${API_BASE}/api/people`]);
  });

  it("names the route queue with the item Warteschlange and asks the queue and the card under apiBase", async () => {
    window.localStorage.setItem("corpus.language", "en");
    const state = {
      directory: [],
      people: 0,
      review: 0,
      ignore: 0,
      distinct: 0,
      topics: 0,
      queue: 1,
      queue_items: [
        { kind: "stub", name: "Carla Probe", mentions: 1, frequent: false },
      ],
    };
    const card = {
      kind: "stub",
      name: "Carla Probe",
      mentions: 1,
      quotes: [],
      units: 0,
      addresses: [],
      identities: [],
      clusters: [],
    };
    const fetchMock = vi.fn<typeof fetch>(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/lookups"))
        return new Response(JSON.stringify({ event_kinds: [] }));
      return new Response(JSON.stringify(url.includes("/card") ? card : state));
    });
    vi.stubGlobal("fetch", fetchMock);
    const route = routes.find((candidate) => candidate.path === "queue");

    expect(route).toBeDefined();
    expect(navGroup.items).toContainEqual(
      expect.objectContaining({ href: "queue", label: "Warteschlange" }),
    );
    const Queue = route!.Page;
    render(<Queue apiBase={API_BASE} />);

    expect(
      await screen.findByRole("heading", { level: 2, name: "Carla Probe" }),
    ).toBeVisible();
    // The card is asked after the queue shows its first name, so wait for it.
    await waitFor(() =>
      expect(pageUrls(fetchMock).sort()).toEqual([
        `${API_BASE}/api/lookups`,
        `${API_BASE}/api/people`,
        `${API_BASE}/api/people/card?name=Carla%20Probe`,
      ]),
    );
  });

  // id: ADR-2026-12-14-z4w
  it("names the route chronology with the item Chronologie and asks the files under apiBase", async () => {
    window.localStorage.setItem("corpus.language", "en");
    const fetchMock = vi.fn<typeof fetch>(
      async (input) =>
        new Response(
          JSON.stringify(
            String(input) === `${API_BASE}/api/chronologies`
              ? { files: [] }
              : { directory: [], groups: [], people: [] },
          ),
        ),
    );
    vi.stubGlobal("fetch", fetchMock);
    const route = routes.find((candidate) => candidate.path === "chronology");

    expect(route).toBeDefined();
    expect(navGroup.items).toContainEqual(
      expect.objectContaining({ href: "chronology", label: "Chronologie" }),
    );
    const Chronology = route!.Page;
    render(<Chronology apiBase={API_BASE} />);

    expect(await screen.findByText(/No chronology exists yet/)).toBeVisible();
    const urls = pageUrls(fetchMock).sort();
    expect(urls).toEqual([
      `${API_BASE}/api/chronologies`,
      `${API_BASE}/api/groups`,
      `${API_BASE}/api/people`,
    ]);
  });

  it("names the route unit without an item of the sidebar and asks the unit under apiBase", async () => {
    window.localStorage.setItem("corpus.language", "en");
    window.history.pushState({}, "", "/subsystems/emailtodisk/unit?path=u");
    const fetchMock = vi.fn<typeof fetch>(
      async () =>
        new Response(JSON.stringify({ error: "No unit." }), { status: 404 }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const route = routes.find((candidate) => candidate.path === "unit");

    expect(route).toBeDefined();
    expect(navGroup.items.map((item) => item.href)).not.toContain("unit");
    const Unit = route!.Page;
    render(<Unit apiBase={API_BASE} />);

    expect(
      await screen.findByRole("heading", { name: "The unit does not exist" }),
    ).toBeVisible();
    const urls = fetchMock.mock.calls.map((call) => String(call[0]));
    expect(urls).toContain(`${API_BASE}/api/unit?path=u`);
    expect(urls.every((url) => url.startsWith(`${API_BASE}/api/`))).toBe(true);
    window.history.pushState({}, "", "/");
  });

  it("names the route person without an item of the sidebar and asks the card under apiBase", async () => {
    window.localStorage.setItem("corpus.language", "en");
    window.history.pushState(
      {},
      "",
      "/subsystems/emailtodisk/person?name=Carla",
    );
    const fetchMock = vi.fn<typeof fetch>(
      async () =>
        new Response(JSON.stringify({ error: "No such person." }), {
          status: 404,
        }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const route = routes.find((candidate) => candidate.path === "person");

    expect(route).toBeDefined();
    expect(navGroup.items.map((item) => item.href)).not.toContain("person");
    const Person = route!.Page;
    render(<Person apiBase={API_BASE} />);

    expect(
      await screen.findByText("Carla is not in people.json."),
    ).toBeVisible();
    const urls = fetchMock.mock.calls.map((call) => String(call[0]));
    expect(urls).toContain(`${API_BASE}/api/people/card?name=Carla`);
    expect(urls.every((url) => url.startsWith(`${API_BASE}/api/`))).toBe(true);
    window.history.pushState({}, "", "/");
  });

  it("switches the page to German without the language of the shell", async () => {
    window.localStorage.setItem("corpus.language", "en");
    document.documentElement.lang = "xx";
    serverAnswers({ has_index: false, built_at: "" });
    const Overview = routes[0]!.Page;

    const { container } = render(<Overview apiBase={API_BASE} />);
    await userEvent.click(screen.getByRole("button", { name: "Deutsch" }));

    expect(container.firstElementChild).toHaveAttribute("lang", "de");
    expect(container.firstElementChild).toHaveClass("emailtodisk-ui");
    expect(document.documentElement.lang).toBe("xx");
  });
});

describe("the pages that exist only on the origin of corpus serve", () => {
  // id: ADR-0014
  it("has no route and no item in the sidebar for Redo and Import", () => {
    const paths = routes.map((route) => route.path);
    const hrefs = navGroup.items.map((item) => item.href);

    for (const page of ["redo", "import"]) {
      expect(paths).not.toContain(page);
      expect(hrefs).not.toContain(page);
    }
  });
});
