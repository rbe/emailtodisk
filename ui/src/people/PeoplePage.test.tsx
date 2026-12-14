// id: ADR-0014
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiBase } from "../apiBase";
import { json, later } from "../fakeServer";
import type { Language } from "../language";
import { PeoplePage } from "./PeoplePage";
import {
  ANNA,
  BERND,
  B_MUSTER,
  MUSTER_B,
  RATHAUS,
  UNDO,
  peopleServer,
} from "./peopleFixtures";

function renderPage(language: Language = "en", base = "") {
  return render(
    <ApiBase.Provider value={base}>
      <PeoplePage language={language} />
    </ApiBase.Provider>,
  );
}

const DIRECTORY = [ANNA, BERND, B_MUSTER, MUSTER_B, RATHAUS];

async function openEditor(name: string) {
  const user = userEvent.setup();
  await user.click(
    await screen.findByRole("button", { name: new RegExp(name) }),
  );
  return user;
}

beforeEach(() => {
  window.localStorage.setItem("corpus.language", "en");
});

afterEach(() => {
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

describe("the page People, the directory", () => {
  it("lists each entry with the counts of the server and asks only for the directory and the statuses", async () => {
    const api = peopleServer(DIRECTORY);
    renderPage();

    expect(
      await screen.findByRole("heading", { level: 1, name: "People" }),
    ).toBeVisible();
    expect(
      screen.getByText(
        "5 in queue · 2 people · 2 review · 0 ignored · 0 distinct · 1 collectives",
      ),
    ).toBeVisible();
    const directory = screen.getByRole("region", {
      name: "Directory of people.json",
    });
    expect(
      within(directory)
        .getAllByRole("button")
        .map((button) => button.textContent),
    ).toEqual([
      "kept Anna Beispiel 7",
      "stub Bernd Muster 3",
      "review B. Muster 2",
      "review Muster, B. 1",
      "place Rathaus Beispielstadt 1",
    ]);
    expect(
      api.calls.map((call) => `${call.method} ${call.path}`).sort(),
    ).toEqual(["GET /api/lookups", "GET /api/people"]);
    expect(screen.getByText("Select an entry to edit it.")).toBeVisible();
  });

  it("filters by name, by address, and by status", async () => {
    peopleServer(DIRECTORY);
    renderPage();
    const user = userEvent.setup();
    const search = await screen.findByRole("searchbox", { name: "Search" });
    const names = () =>
      screen
        .getAllByRole("button", { name: /\d$/ })
        .map((button) => button.querySelector(".who-name")?.textContent);

    await user.type(search, "muster");
    expect(names()).toEqual(["Bernd Muster", "B. Muster", "Muster, B."]);

    await user.clear(search);
    await user.type(search, "ANNA@example");
    expect(names()).toEqual(["Anna Beispiel"]);

    await user.clear(search);
    await user.type(search, "place");
    expect(names()).toEqual(["Rathaus Beispielstadt"]);

    await user.clear(search);
    await user.type(search, "zzz");
    expect(screen.getByText("Nothing matches.")).toBeVisible();
  });

  it("shows the empty state", async () => {
    peopleServer([]);
    renderPage();

    expect(
      await screen.findByText("people.json holds no entry yet."),
    ).toBeVisible();
  });

  it("shows the status and the message of the server when the directory does not load, and loads again", async () => {
    const api = peopleServer(DIRECTORY);
    vi.mocked(fetch).mockImplementationOnce(async () =>
      json(409, { error: "people.json is not readable JSON." }),
    );
    renderPage();

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The people did not load");
    expect(alert).toHaveTextContent("Status 409");
    expect(alert).toHaveTextContent("people.json is not readable JSON.");

    await userEvent
      .setup()
      .click(screen.getByRole("button", { name: "Reload" }));

    expect(await screen.findByText("Anna Beispiel")).toBeVisible();
    expect(api.to("GET", "/api/people").length).toBeGreaterThan(0);
  });

  it("asks under the base of the API", async () => {
    peopleServer(DIRECTORY);
    vi.mocked(fetch).mockImplementation(async (input) =>
      String(input).endsWith("/api/lookups")
        ? json(200, { event_kinds: [], person_statuses: [] })
        : json(200, {
            directory: [],
            people: 0,
            review: 0,
            ignore: 0,
            distinct: 0,
            topics: 0,
            queue: 0,
          }),
    );
    renderPage("en", "/api/subsystems/emailtodisk");

    await screen.findByText("people.json holds no entry yet.");
    expect(
      vi
        .mocked(fetch)
        .mock.calls.map((call) => String(call[0]))
        .sort(),
    ).toEqual([
      "/api/subsystems/emailtodisk/api/lookups",
      "/api/subsystems/emailtodisk/api/people",
    ]);
  });

  it("opens the editor from the keyboard", async () => {
    peopleServer(DIRECTORY);
    renderPage();
    const row = await screen.findByRole("button", { name: /Anna Beispiel/ });
    const user = userEvent.setup();

    row.focus();
    await user.keyboard("{Enter}");

    expect(
      screen.getByRole("heading", { level: 2, name: "Anna Beispiel" }),
    ).toBeVisible();
    expect(row).toHaveAttribute("aria-pressed", "true");
  });
});

describe("the page People, the editor", () => {
  it("shows the fields of the entry and its identities", async () => {
    peopleServer(DIRECTORY);
    renderPage();
    await openEditor("Anna Beispiel");

    expect(screen.getByLabelText("Display name")).toHaveValue("Anna Beispiel");
    expect(screen.getByLabelText("Status")).toHaveValue("kept");
    expect(screen.getByLabelText("Notes")).toHaveValue(
      "Colleague from the club",
    );
    expect(screen.getByText("kept · 7 mentions")).toBeVisible();
    const identities = screen.getByRole("heading", { name: "Identities" })
      .nextElementSibling as HTMLElement;
    expect(
      within(identities)
        .getAllByRole("listitem")
        .map((item) => item.textContent),
    ).toEqual([
      "Anna Beispiel · name",
      "anna@example.test · addressRemove",
      "A. Beispiel · nameRemove",
    ]);
    expect(
      screen.queryByRole("button", { name: "Remove Anna Beispiel" }),
    ).toBeNull();
    expect(
      screen.getByRole("button", { name: "Remove anna@example.test" }),
    ).toBeVisible();
  });

  it("offers the status that the server names, and falls back to kept for an unknown one", async () => {
    peopleServer([{ ...BERND, status: "odd" }]);
    renderPage();
    await openEditor("Bernd Muster");

    const select = screen.getByLabelText("Status");
    expect(select).toHaveValue("kept");
    expect(
      within(select)
        .getAllByRole("option")
        .map((option) => option.textContent),
    ).toContain("two different people");
  });

  it("drops an edit that was not saved when the reader picks another entry (as the classic UI)", async () => {
    peopleServer(DIRECTORY);
    renderPage();
    const user = await openEditor("Anna Beispiel");
    await user.type(screen.getByLabelText("Notes"), " and more");
    expect(screen.getByLabelText("Notes")).toHaveValue(
      "Colleague from the club and more",
    );

    const directory = screen.getByRole("region", {
      name: "Directory of people.json",
    });
    await user.click(
      within(directory).getByRole("button", { name: /Bernd Muster/ }),
    );
    expect(screen.getByLabelText("Display name")).toHaveValue("Bernd Muster");
    await user.click(
      within(directory).getByRole("button", { name: /Anna Beispiel/ }),
    );

    expect(screen.getByLabelText("Notes")).toHaveValue(
      "Colleague from the club",
    );
  });

  it("sends Save with the display name, the aliases, and the notes, reloads, and stays on the renamed person", async () => {
    const api = peopleServer(DIRECTORY, {
      save: (body, now) =>
        now.map((row) =>
          row.name === body.name
            ? {
                ...row,
                name: String(body.display),
                notes: String(body.notes),
                aliases: body.aliases as string[],
              }
            : row,
        ),
    });
    renderPage();
    const user = await openEditor("Anna Beispiel");

    const display = screen.getByLabelText("Display name");
    await user.clear(display);
    await user.type(display, "Anna B.");
    await user.type(screen.getByLabelText("Notes"), "!");
    await user.click(screen.getByRole("button", { name: "Save" }));

    expect(
      await screen.findByRole("heading", { level: 2, name: "Anna B." }),
    ).toBeVisible();
    expect(api.to("POST", "/api/people/save")[0]!.body).toEqual({
      name: "Anna Beispiel",
      display: "Anna B.",
      address: "",
      aliases: ["anna@example.test", "A. Beispiel", "Anna B."],
      notes: "Colleague from the club!",
    });
    expect(api.to("GET", "/api/people")).toHaveLength(2);
    expect(screen.getByLabelText("Display name")).toHaveValue("Anna B.");
  });

  it("sends Apply status with the name and the status, and shows the entry under its new status", async () => {
    const api = peopleServer(DIRECTORY, {
      status: (body, now) =>
        now.map((row) =>
          row.name === body.name
            ? { ...row, status: String(body.status) }
            : row,
        ),
    });
    renderPage();
    const user = await openEditor("Bernd Muster");

    await user.selectOptions(screen.getByLabelText("Status"), "ignore");
    await user.click(screen.getByRole("button", { name: "Apply status" }));

    expect(await screen.findByText("ignore · 3 mentions")).toBeVisible();
    expect(api.to("POST", "/api/people/status")[0]!.body).toEqual({
      name: "Bernd Muster",
      status: "ignore",
    });
    expect(screen.getByLabelText("Status")).toHaveValue("ignore");
  });

  it("sends Save as a status change for an entry that is neither a person nor a topic", async () => {
    const api = peopleServer(DIRECTORY, {
      status: (_body, now) => now,
    });
    renderPage();
    const user = await openEditor("B. Muster");

    await user.click(screen.getByRole("button", { name: "Save" }));

    await screen.findByText(/Set “B. Muster” to review\./);
    expect(api.to("POST", "/api/people/status")[0]!.body).toEqual({
      name: "B. Muster",
      status: "review",
    });
    expect(api.to("POST", "/api/people/save")).toHaveLength(0);
  });

  it("removes an identity with detach and reloads", async () => {
    const api = peopleServer(DIRECTORY, {
      detach: (body, now) =>
        now.map((row) =>
          row.name === body.name
            ? { ...row, aliases: row.aliases.filter((a) => a !== body.alias) }
            : row,
        ),
    });
    renderPage();
    const user = await openEditor("Anna Beispiel");

    await user.click(
      screen.getByRole("button", { name: "Remove A. Beispiel" }),
    );

    await screen.findByText(/Removed “A. Beispiel” from “Anna Beispiel”\./);
    expect(api.to("POST", "/api/people/detach")[0]!.body).toEqual({
      name: "Anna Beispiel",
      alias: "A. Beispiel",
    });
    expect(
      screen.queryByRole("button", { name: "Remove A. Beispiel" }),
    ).toBeNull();
  });

  it("adds an address with Save, the address field, and the aliases", async () => {
    const api = peopleServer(DIRECTORY, {
      save: (body, now) =>
        now.map((row) =>
          row.name === body.name
            ? { ...row, aliases: body.aliases as string[] }
            : row,
        ),
    });
    renderPage();
    const user = await openEditor("Anna Beispiel");

    await user.type(
      screen.getByLabelText("Add name or address"),
      "anna.b@example.test",
    );
    await user.click(screen.getByRole("button", { name: "Add" }));

    await screen.findByText(/Added “anna.b@example.test” to “Anna Beispiel”\./);
    expect(api.to("POST", "/api/people/save")[0]!.body).toEqual({
      name: "Anna Beispiel",
      display: "Anna Beispiel",
      address: "anna.b@example.test",
      aliases: [
        "anna@example.test",
        "A. Beispiel",
        "Anna Beispiel",
        "anna.b@example.test",
      ],
      notes: "Colleague from the club",
    });
    expect(
      screen.getByRole("button", { name: "Remove anna.b@example.test" }),
    ).toBeVisible();
  });

  it("adds a name with an empty address field, from the keyboard", async () => {
    const api = peopleServer(DIRECTORY, { save: (_body, now) => now });
    renderPage();
    const user = await openEditor("Anna Beispiel");

    await user.type(
      screen.getByLabelText("Add name or address"),
      "Anni{Enter}",
    );

    await screen.findByText(/Added “Anni” to “Anna Beispiel”\./);
    expect(api.to("POST", "/api/people/save")[0]!.body).toMatchObject({
      address: "",
    });
  });

  it("refuses an empty name or address with an alert and sends nothing", async () => {
    const api = peopleServer(DIRECTORY, { save: (_body, now) => now });
    renderPage();
    const user = await openEditor("Anna Beispiel");

    await user.click(screen.getByRole("button", { name: "Add" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Type a name or address, then Add.",
    );
    expect(api.to("POST", "/api/people/save")).toHaveLength(0);
  });

  it("shows the status and the message of the server when a write fails, and keeps the edit", async () => {
    peopleServer(DIRECTORY, {
      save: () =>
        json(400, { error: "That name already belongs to another person." }),
    });
    renderPage();
    const user = await openEditor("Anna Beispiel");
    const display = screen.getByLabelText("Display name");
    await user.clear(display);
    await user.type(display, "Bernd Muster");

    await user.click(screen.getByRole("button", { name: "Save" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The change failed");
    expect(alert).toHaveTextContent("Status 400");
    expect(alert).toHaveTextContent(
      "That name already belongs to another person.",
    );
    expect(screen.getByLabelText("Display name")).toHaveValue("Bernd Muster");
  });

  it("runs one write at a time", async () => {
    const answer = later<Response>();
    peopleServer(DIRECTORY, { save: (_body, now) => now });
    renderPage();
    const user = await openEditor("Anna Beispiel");
    vi.mocked(fetch).mockImplementationOnce(() => answer.promise);

    await user.click(screen.getByRole("button", { name: "Save" }));

    expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Apply status" })).toBeDisabled();
    expect(
      screen.getByRole("button", { name: "Remove A. Beispiel" }),
    ).toBeDisabled();
    answer.resolve(json(200, { reindexed: false, state: {}, undo: UNDO }));
    await screen.findByText(/Saved “Anna Beispiel”\./);
    expect(screen.getByRole("button", { name: "Save" })).toBeEnabled();
  });
});

describe("the page People, the merge panel", () => {
  const merges = {
    merge: (body: Record<string, unknown>, now: typeof DIRECTORY) =>
      now.filter((row) => row.name !== body.source),
  };

  it("lists the people and the review spellings except the open one, the kept person first", async () => {
    peopleServer(DIRECTORY);
    renderPage();
    await openEditor("Bernd Muster");

    const panel = screen.getByRole("heading", { name: "Merge" }).parentElement!;
    expect(
      within(panel)
        .getAllByRole("button", { name: /^Merge / })
        .map((b) => b.getAttribute("aria-label")),
    ).toEqual(["Merge Anna Beispiel", "Merge B. Muster", "Merge Muster, B."]);

    await userEvent
      .setup()
      .type(
        within(panel).getByRole("searchbox", { name: "Search people" }),
        "anna@",
      );
    expect(
      within(panel).getAllByRole("button", { name: /^Merge / }),
    ).toHaveLength(1);
  });

  it("folds the open stub into the kept person and opens the kept person", async () => {
    const api = peopleServer(DIRECTORY, merges);
    renderPage();
    const user = await openEditor("Bernd Muster");

    await user.click(
      screen.getByRole("button", { name: "Merge Anna Beispiel" }),
    );

    expect(
      await screen.findByRole("heading", { level: 2, name: "Anna Beispiel" }),
    ).toBeVisible();
    expect(api.to("POST", "/api/people/merge")[0]!.body).toEqual({
      source: "Bernd Muster",
      target: "Anna Beispiel",
    });
    expect(
      screen.getByText(/Merged “Bernd Muster” into “Anna Beispiel”\./),
    ).toBeVisible();
  });

  it("folds a clicked spelling into the open kept person and keeps that person open", async () => {
    const api = peopleServer(DIRECTORY, merges);
    renderPage();
    const user = await openEditor("Anna Beispiel");

    await user.click(screen.getByRole("button", { name: "Merge B. Muster" }));

    await screen.findByText(/Merged “B. Muster” into “Anna Beispiel”\./);
    expect(api.to("POST", "/api/people/merge")[0]!.body).toEqual({
      source: "B. Muster",
      target: "Anna Beispiel",
    });
    expect(
      screen.getByRole("heading", { level: 2, name: "Anna Beispiel" }),
    ).toBeVisible();
  });

  it("folds the open review spelling into a clicked stub", async () => {
    const api = peopleServer(DIRECTORY, merges);
    renderPage();
    const user = await openEditor("B. Muster");

    await user.click(
      screen.getByRole("button", { name: "Merge Bernd Muster" }),
    );

    await screen.findByText(/Merged “B. Muster” into “Bernd Muster”\./);
    expect(api.to("POST", "/api/people/merge")[0]!.body).toEqual({
      source: "B. Muster",
      target: "Bernd Muster",
    });
  });

  it("refuses to merge two review spellings and sends nothing", async () => {
    const api = peopleServer(DIRECTORY, merges);
    renderPage();
    const user = await openEditor("B. Muster");

    await user.click(screen.getByRole("button", { name: "Merge Muster, B." }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Pick a kept person this spelling belongs to.",
    );
    expect(api.to("POST", "/api/people/merge")).toHaveLength(0);
  });
});

describe("the page People, undo", () => {
  it("offers the undo of the server after a write and sends it back on a click", async () => {
    const api = peopleServer(DIRECTORY, {
      detach: (_body, now) => now,
      restore: (_body, now) => now,
    });
    renderPage();
    const user = await openEditor("Anna Beispiel");
    await user.click(
      screen.getByRole("button", { name: "Remove A. Beispiel" }),
    );
    const bar = await screen.findByRole("status");
    expect(bar).toHaveTextContent("Available until your next change.");

    await user.click(within(bar).getByRole("button", { name: "Undo" }));

    await vi.waitFor(() =>
      expect(screen.queryByRole("button", { name: "Undo" })).toBeNull(),
    );
    expect(api.to("POST", "/api/people/restore")[0]!.body).toEqual({
      undo: UNDO,
    });
    expect(api.to("GET", "/api/people")).toHaveLength(3);
  });

  it("offers no undo when the server sends none", async () => {
    peopleServer(DIRECTORY);
    vi.mocked(fetch).mockImplementation(async (input, init) => {
      const path = String(input);
      if (init?.method === "POST")
        return json(200, { reindexed: false, state: {} });
      return json(
        200,
        path.endsWith("/api/lookups")
          ? { event_kinds: [], person_statuses: [] }
          : {
              directory: [ANNA],
              people: 1,
              review: 0,
              ignore: 0,
              distinct: 0,
              topics: 0,
              queue: 0,
            },
      );
    });
    renderPage();
    const user = await openEditor("Anna Beispiel");

    await user.click(screen.getByRole("button", { name: "Save" }));

    await vi.waitFor(() =>
      expect(
        vi
          .mocked(fetch)
          .mock.calls.filter((call) => call[1]?.method === "POST"),
      ).toHaveLength(1),
    );
    expect(screen.queryByRole("button", { name: "Undo" })).toBeNull();
  });

  it("drops an undo that the server refuses and shows the message", async () => {
    peopleServer(DIRECTORY, {
      detach: (_body, now) => now,
      restore: () => json(409, { error: "The entries changed since." }),
    });
    renderPage();
    const user = await openEditor("Anna Beispiel");
    await user.click(
      screen.getByRole("button", { name: "Remove A. Beispiel" }),
    );

    await user.click(await screen.findByRole("button", { name: "Undo" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Status 409");
    expect(alert).toHaveTextContent("The entries changed since.");
    expect(screen.queryByRole("button", { name: "Undo" })).toBeNull();
  });
});

describe("the page People in German", () => {
  it("shows the texts, the counts, and the undo in German", async () => {
    peopleServer(DIRECTORY, { detach: (_body, now) => now });
    renderPage("de");

    expect(
      await screen.findByRole("heading", { level: 1, name: "Personen" }),
    ).toBeVisible();
    expect(
      screen.getByText(
        "5 in der Warteschlange · 2 Personen · 2 zur Prüfung · 0 ignoriert · 0 verschieden · 1 Sammelbegriffe",
      ),
    ).toBeVisible();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: /Anna Beispiel/ }));
    expect(screen.getByLabelText("Anzeigename")).toBeVisible();
    expect(screen.getByRole("button", { name: "Speichern" })).toBeVisible();
    expect(
      screen.getByRole("button", { name: "Status anwenden" }),
    ).toBeVisible();

    await user.click(
      screen.getByRole("button", { name: "Entfernen A. Beispiel" }),
    );

    expect(
      await screen.findByText(/„A. Beispiel“ von „Anna Beispiel“ entfernt\./),
    ).toBeVisible();
    expect(screen.getByRole("button", { name: "Rückgängig" })).toBeVisible();
  });
});
