// id: ADR-0014
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "./App";

beforeEach(() => {
  vi.stubGlobal(
    "fetch",
    vi.fn<typeof fetch>(
      async () =>
        new Response(JSON.stringify({ has_index: false, built_at: "" })),
    ),
  );
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("the frame of the page", () => {
  it("links to the classic UI and marks the page Overview as the current page", async () => {
    render(<App />);

    expect(screen.getByRole("link", { name: "Classic UI" })).toHaveAttribute(
      "href",
      "/classic",
    );
    expect(screen.getByRole("link", { name: "Overview" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(
      await screen.findByRole("heading", { name: "The archive has no index" }),
    ).toBeVisible();
  });

  it("shows the notice of a stale index at the top of the main area", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>(
        async () =>
          new Response(
            JSON.stringify({
              has_index: false,
              built_at: "",
              people_changed: true,
            }),
          ),
      ),
    );

    render(<App />);

    expect(
      await screen.findByText(/^people.json changed after the index was built/),
    ).toBeVisible();
  });

  it("switches to German, marks the pressed button, and keeps the choice", async () => {
    render(<App />);

    await userEvent.click(screen.getByRole("button", { name: "Deutsch" }));

    expect(screen.getByRole("link", { name: "Übersicht" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Deutsch" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.getByRole("button", { name: "English" })).toHaveAttribute(
      "aria-pressed",
      "false",
    );
    expect(document.documentElement.lang).toBe("de");
    expect(window.localStorage.getItem("corpus.language")).toBe("de");
  });

  it("starts in the language that the reader chose before", () => {
    window.localStorage.setItem("corpus.language", "de");

    render(<App />);

    expect(
      screen.getByRole("link", { name: "Klassische Oberfläche" }),
    ).toBeVisible();
  });

  it("reaches each control with the keyboard", async () => {
    render(<App />);

    await userEvent.tab();
    expect(screen.getByRole("link", { name: "Skip to content" })).toHaveFocus();
    await userEvent.tab();
    expect(screen.getByRole("link", { name: "Overview" })).toHaveFocus();
    await userEvent.tab();
    expect(screen.getByRole("link", { name: "Groups" })).toHaveFocus();
    await userEvent.tab();
    expect(screen.getByRole("link", { name: "Notes" })).toHaveFocus();
    await userEvent.tab();
    expect(screen.getByRole("link", { name: "Timeline" })).toHaveFocus();
    await userEvent.tab();
    expect(screen.getByRole("link", { name: "Query" })).toHaveFocus();
    await userEvent.tab();
    expect(screen.getByRole("link", { name: "People" })).toHaveFocus();
    await userEvent.tab();
    expect(screen.getByRole("link", { name: "Queue" })).toHaveFocus();
    await userEvent.tab();
    expect(screen.getByRole("link", { name: "Chronology" })).toHaveFocus();
    await userEvent.tab();
    expect(screen.getByRole("link", { name: "Redo" })).toHaveFocus();
    await userEvent.tab();
    expect(screen.getByRole("link", { name: "Import" })).toHaveFocus();
    await userEvent.tab();
    expect(screen.getByRole("link", { name: "Classic UI" })).toHaveFocus();
    await userEvent.tab();
    expect(screen.getByRole("button", { name: "Deutsch" })).toHaveFocus();
    await userEvent.keyboard("{Enter}");
    expect(document.documentElement.lang).toBe("de");
  });

  // id: ADR-0016
  it("shows the page Groups at /groups and marks it as the current page", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>(
        async () =>
          new Response(
            JSON.stringify({ has_people_file: true, people: [], groups: [] }),
          ),
      ),
    );
    window.history.pushState({}, "", "/groups");

    render(<App />);

    expect(
      await screen.findByRole("heading", { level: 1, name: "Groups" }),
    ).toBeVisible();
    expect(screen.getByRole("link", { name: "Groups" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(screen.getByRole("link", { name: "Overview" })).not.toHaveAttribute(
      "aria-current",
    );
    window.history.pushState({}, "", "/");
  });

  it("shows the page Query at /query and marks it as the current page", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>(
        async (input) =>
          new Response(
            JSON.stringify(
              String(input) === "/api/query"
                ? { matched_units: 0, units: [] }
                : { event_kinds: [], directory: [], names: [], queries: {} },
            ),
          ),
      ),
    );
    window.history.pushState({}, "", "/query");

    render(<App />);

    expect(
      await screen.findByRole("heading", { level: 1, name: "Query" }),
    ).toBeVisible();
    expect(await screen.findByText("No hits.")).toBeVisible();
    expect(screen.getByRole("link", { name: "Query" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(screen.getByRole("link", { name: "Overview" })).not.toHaveAttribute(
      "aria-current",
    );
    window.history.pushState({}, "", "/");
  });

  // id: ADR-0014
  it("shows the page Unit at /unit with no nav link of its own and no page marked as current", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>(async (input) =>
        String(input).startsWith("/api/unit")
          ? new Response(
              JSON.stringify({
                path: "2024-03-04_0900_a_2001",
                date: "",
                date_shown: "",
                subject: "The key",
                source_kind: "mail",
                register: "correspondence",
                gist: "",
                events: [],
                action_items: [],
                corrections: [],
                participants: [],
                body: "Please send the key.",
                summary: "",
                excerpt_truncated: false,
                excerpt_chars: 20,
                excerpt_cap: 8000,
                excerpt_path: "",
                thread_mates: [],
                files: [],
                roles_note: "",
              }),
            )
          : new Response(JSON.stringify({ event_kinds: [] })),
      ),
    );
    window.history.pushState({}, "", "/unit?path=2024-03-04_0900_a_2001");

    render(<App />);

    expect(
      await screen.findByRole("heading", { level: 1, name: "The key" }),
    ).toBeVisible();
    expect(screen.getByRole("link", { name: "Overview" })).not.toHaveAttribute(
      "aria-current",
    );
    window.history.pushState({}, "", "/");
  });

  // id: ADR-0014
  it("shows the page Person at /person with no nav link of its own and no page marked as current", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>(async (input) =>
        String(input).startsWith("/api/people/card")
          ? new Response(JSON.stringify({ error: "No such person." }), {
              status: 404,
            })
          : new Response(
              JSON.stringify({
                event_kinds: [],
                groups: [],
                directory: [],
                focus: null,
                note: "",
                months: [],
                undated: {
                  key: "undated",
                  label: "",
                  count: 0,
                  open: false,
                  records: [],
                },
              }),
            ),
      ),
    );
    window.history.pushState({}, "", "/person?name=Anna%20Example");

    render(<App />);

    expect(
      await screen.findByRole("heading", { level: 1, name: "Anna Example" }),
    ).toBeVisible();
    expect(screen.getByRole("link", { name: "Overview" })).not.toHaveAttribute(
      "aria-current",
    );
    window.history.pushState({}, "", "/");
  });

  // id: ADR-0009
  it("shows the page Notes at /notes and marks it as the current page", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>(
        async () =>
          new Response(
            JSON.stringify({
              has_index: true,
              built_at: "",
              outcomes: [],
              index_older: false,
              without_outcome: 0,
              with_outcome: 0,
              notes: [],
            }),
          ),
      ),
    );
    window.history.pushState({}, "", "/notes");

    render(<App />);

    expect(
      await screen.findByRole("heading", { level: 1, name: "Notes" }),
    ).toBeVisible();
    expect(screen.getByRole("link", { name: "Notes" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(screen.getByRole("link", { name: "Overview" })).not.toHaveAttribute(
      "aria-current",
    );
    window.history.pushState({}, "", "/");
  });
});

describe("the pages Redo and Import of corpus serve", () => {
  // id: ADR-0014
  it.each([
    ["/redo", "Redo", "The Redo list is empty."],
    ["/import", "Import", "Nothing imported this session."],
  ])(
    "shows %s with a nav link that is the current page",
    async (path, name, text) => {
      vi.stubGlobal(
        "fetch",
        vi.fn<typeof fetch>(
          async () => new Response(JSON.stringify({ units: [] })),
        ),
      );
      window.history.pushState({}, "", path);

      render(<App />);

      expect(
        await screen.findByRole("heading", { level: 1, name }),
      ).toBeVisible();
      expect(await screen.findByText(new RegExp(text))).toBeVisible();
      expect(screen.getByRole("link", { name })).toHaveAttribute(
        "aria-current",
        "page",
      );
      expect(
        screen.getByRole("link", { name: "Overview" }),
      ).not.toHaveAttribute("aria-current");
      window.history.pushState({}, "", "/");
    },
  );
});

describe("the page People of corpus serve", () => {
  // id: ADR-0014
  it("shows /people with a nav link that is the current page", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>(
        async (input) =>
          new Response(
            JSON.stringify(
              String(input) === "/api/lookups"
                ? { event_kinds: [], person_statuses: [] }
                : {
                    directory: [],
                    people: 0,
                    review: 0,
                    ignore: 0,
                    distinct: 0,
                    topics: 0,
                    queue: 0,
                  },
            ),
          ),
      ),
    );
    window.history.pushState({}, "", "/people");

    render(<App />);

    expect(
      await screen.findByRole("heading", { level: 1, name: "People" }),
    ).toBeVisible();
    expect(
      await screen.findByText(/people.json holds no entry yet\./),
    ).toBeVisible();
    expect(screen.getByRole("link", { name: "People" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(screen.getByRole("link", { name: "Overview" })).not.toHaveAttribute(
      "aria-current",
    );
    window.history.pushState({}, "", "/");
  });
});

describe("the page Chronology of corpus serve", () => {
  // id: ADR-2026-12-14-z4w
  it("shows /chronology with a nav link that is the current page", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>(async (input) => {
        const url = String(input);
        if (url === "/api/chronologies")
          return new Response(JSON.stringify({ files: [] }));
        if (url === "/api/groups")
          return new Response(JSON.stringify({ groups: [], people: [] }));
        return new Response(JSON.stringify({ directory: [] }));
      }),
    );
    window.history.pushState({}, "", "/chronology");

    render(<App />);

    expect(
      await screen.findByRole("heading", { level: 1, name: "Chronology" }),
    ).toBeVisible();
    expect(await screen.findByText(/No chronology exists yet/)).toBeVisible();
    expect(screen.getByRole("link", { name: "Chronology" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(screen.getByRole("link", { name: "Overview" })).not.toHaveAttribute(
      "aria-current",
    );
    window.history.pushState({}, "", "/");
  });
});

describe("the page Queue of corpus serve", () => {
  // id: ADR-0014
  it("shows /queue with a nav link that is the current page", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>(
        async (input) =>
          new Response(
            JSON.stringify(
              String(input) === "/api/lookups"
                ? { event_kinds: [], topic_kinds: [] }
                : {
                    directory: [],
                    people: 0,
                    review: 0,
                    ignore: 0,
                    distinct: 0,
                    topics: 0,
                    queue: 0,
                    queue_items: [],
                  },
            ),
          ),
      ),
    );
    window.history.pushState({}, "", "/queue");

    render(<App />);

    expect(
      await screen.findByRole("heading", { level: 1, name: "Queue" }),
    ).toBeVisible();
    expect(await screen.findByText(/The queue is empty\./)).toBeVisible();
    expect(screen.getByRole("link", { name: "Queue" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(screen.getByRole("link", { name: "Overview" })).not.toHaveAttribute(
      "aria-current",
    );
    window.history.pushState({}, "", "/");
  });
});
