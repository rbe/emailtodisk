// id: ADR-0014 ADR-2027-01-01-n4s
import { fireEvent, render, screen, within } from "@testing-library/react";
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

const saving = {
  save: (body: Record<string, unknown>, now: typeof DIRECTORY) =>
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
};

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

  it("offers the status that the server names, and chooses none for an unknown one", async () => {
    peopleServer([{ ...BERND, status: "odd" }]);
    renderPage();
    await openEditor("Bernd Muster");

    const select = screen.getByLabelText("Status");
    expect(select).toHaveValue("");
    expect(
      within(select)
        .getAllByRole("option")
        .map((option) => option.textContent),
    ).toContain("two different people");
  });

  it("stores an edit before it shows another entry", async () => {
    const api = peopleServer(DIRECTORY, saving);
    renderPage();
    const user = await openEditor("Anna Beispiel");
    await user.type(screen.getByLabelText("Notes"), " and more");

    const directory = screen.getByRole("region", {
      name: "Directory of people.json",
    });
    await user.click(
      within(directory).getByRole("button", { name: /Bernd Muster/ }),
    );

    await vi.waitFor(() =>
      expect(screen.getByLabelText("Display name")).toHaveValue("Bernd Muster"),
    );
    expect(api.to("POST", "/api/people/save")[0]!.body).toMatchObject({
      name: "Anna Beispiel",
      notes: "Colleague from the club and more",
    });
  });

  it("stores a new name when its field is left, stays on the person, and keeps the focus", async () => {
    const api = peopleServer(DIRECTORY, saving);
    renderPage();
    const user = await openEditor("Anna Beispiel");

    const display = screen.getByLabelText("Display name");
    await user.clear(display);
    await user.type(display, "Anna B.");
    expect(api.to("POST", "/api/people/save")).toHaveLength(0);
    await user.tab();
    await user.type(screen.getByLabelText("Notes"), "!");

    expect(
      await screen.findByRole("heading", { level: 2, name: "Anna B." }),
    ).toBeVisible();
    await vi.waitFor(() =>
      expect(api.to("POST", "/api/people/save")).toHaveLength(2),
    );
    expect(api.to("POST", "/api/people/save")[0]!.body).toEqual({
      name: "Anna Beispiel",
      display: "Anna B.",
      address: "",
      aliases: ["anna@example.test", "A. Beispiel", "Anna B."],
      notes: "Colleague from the club",
    });
    expect(api.to("POST", "/api/people/save")[1]!.body).toMatchObject({
      name: "Anna B.",
      display: "Anna B.",
      notes: "Colleague from the club!",
    });
    expect(screen.getByLabelText("Notes")).toHaveFocus();
    expect(screen.getByLabelText("Display name")).toHaveValue("Anna B.");
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();
  });

  it("names an empty display name and stores nothing", async () => {
    const api = peopleServer(DIRECTORY, saving);
    renderPage();
    const user = await openEditor("Anna Beispiel");

    await user.clear(screen.getByLabelText("Display name"));
    await user.tab();

    expect(screen.getByText("The name is missing.")).toBeVisible();
    expect(api.to("POST", "/api/people/save")).toHaveLength(0);
    await user.click(
      screen.getByRole("button", { name: "Discard the changes" }),
    );
    expect(screen.getByLabelText("Display name")).toHaveValue("Anna Beispiel");
  });

  it("stores a status at once, and shows the entry under its new status", async () => {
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

    expect(await screen.findByText("ignore · 3 mentions")).toBeVisible();
    expect(api.to("POST", "/api/people/status")[0]!.body).toEqual({
      name: "Bernd Muster",
      status: "ignore",
    });
    expect(screen.getByLabelText("Status")).toHaveValue("ignore");
  });

  it("has no name and no notes for an entry that is neither a person nor a topic", async () => {
    peopleServer(DIRECTORY);
    renderPage();
    await openEditor("B. Muster");

    expect(screen.getByLabelText("Status")).toHaveValue("review");
    expect(screen.queryByLabelText("Display name")).toBeNull();
    expect(screen.queryByLabelText("Notes")).toBeNull();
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

  it("keeps what a failed write did not store, stays on the person, and can give it up", async () => {
    peopleServer(DIRECTORY, {
      save: () =>
        json(400, { error: "That name already belongs to another person." }),
    });
    renderPage();
    const user = await openEditor("Anna Beispiel");
    const display = screen.getByLabelText("Display name");
    await user.clear(display);
    await user.type(display, "Bernd Muster");
    await user.tab();

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(
      "Not saved. Status 400. That name already belongs to another person.",
    );
    expect(screen.getByLabelText("Display name")).toHaveValue("Bernd Muster");

    const other = { name: "review B. Muster 2" };
    await user.click(screen.getByRole("button", other));
    expect(
      screen.getByRole("heading", { level: 2, name: "Anna Beispiel" }),
    ).toBeVisible();

    await user.click(
      screen.getByRole("button", { name: "Discard the changes" }),
    );
    expect(screen.getByLabelText("Display name")).toHaveValue("Anna Beispiel");
    await user.click(screen.getByRole("button", other));
    expect(
      await screen.findByRole("heading", { level: 2, name: "B. Muster" }),
    ).toBeVisible();
  });

  it("stores a change of a field behind a write of a button, and drops neither", async () => {
    const answer = later<Response>();
    const api = peopleServer(DIRECTORY, {
      ...saving,
      detach: (_body, now) => now,
    });
    renderPage();
    const user = await openEditor("Anna Beispiel");
    vi.mocked(fetch).mockImplementationOnce(() => answer.promise);

    await user.click(
      screen.getByRole("button", { name: "Remove A. Beispiel" }),
    );
    expect(
      screen.getByRole("button", { name: "Remove A. Beispiel" }),
    ).toBeDisabled();
    await user.type(screen.getByLabelText("Notes"), "!");
    await user.tab();
    expect(api.to("POST", "/api/people/save")).toHaveLength(0);
    answer.resolve(json(200, { reindexed: false, state: {}, undo: UNDO }));

    await vi.waitFor(() =>
      expect(api.to("POST", "/api/people/save")).toHaveLength(1),
    );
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
    const bar = (await screen.findByText("Available until your next change."))
      .parentElement!;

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

    await user.type(screen.getByLabelText("Notes"), "!");
    await user.tab();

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
    expect(screen.queryByRole("button", { name: "Speichern" })).toBeNull();

    await user.click(
      screen.getByRole("button", { name: "Entfernen A. Beispiel" }),
    );

    expect(
      await screen.findByText(/„A. Beispiel“ von „Anna Beispiel“ entfernt\./),
    ).toBeVisible();
    expect(screen.getByRole("button", { name: "Rückgängig" })).toBeVisible();
  });
});

describe("the page People, changes that must not get lost", () => {
  it("stores a name on Enter", async () => {
    const api = peopleServer(DIRECTORY, saving);
    renderPage();
    const user = await openEditor("Anna Beispiel");
    await user.type(screen.getByLabelText("Display name"), "a{Enter}");

    await vi.waitFor(() =>
      expect(api.to("POST", "/api/people/save")[0]?.body).toMatchObject({
        name: "Anna Beispiel",
        display: "Anna Beispiela",
      }),
    );
  });

  it("stores a status of the keyboard only when the reader leaves the field", async () => {
    const api = peopleServer(DIRECTORY, { status: (_body, now) => now });
    renderPage();
    const user = await openEditor("Bernd Muster");
    const select = screen.getByLabelText("Status");
    select.focus();
    fireEvent.keyDown(select, { key: "ArrowDown" });
    fireEvent.change(select, { target: { value: "ignore" } });
    fireEvent.keyDown(select, { key: "ArrowDown" });
    fireEvent.change(select, { target: { value: "place" } });
    expect(
      screen.getByText("Stored when you press Enter or leave the field."),
    ).toBeVisible();
    expect(api.to("POST", "/api/people/status")).toHaveLength(0);

    await user.tab();

    await vi.waitFor(() =>
      expect(api.to("POST", "/api/people/status").map((c) => c.body)).toEqual([
        { name: "Bernd Muster", status: "place" },
      ]),
    );
  });

  it("does not take back a text that the reader typed after the offered undo", async () => {
    const api = peopleServer(DIRECTORY, {
      ...saving,
      detach: (_body, now) => now,
      restore: (_body, now) => now,
    });
    renderPage();
    const user = await openEditor("Anna Beispiel");
    await user.click(
      screen.getByRole("button", { name: "Remove A. Beispiel" }),
    );
    await screen.findByText("Available until your next change.");
    await user.type(screen.getByLabelText("Notes"), "!");

    await user.click(screen.getByRole("button", { name: "Undo" }));

    await vi.waitFor(() =>
      expect(api.to("POST", "/api/people/save")).toHaveLength(1),
    );
    await vi.waitFor(() =>
      expect(screen.getByRole("button", { name: "Undo" })).toBeEnabled(),
    );
    expect(api.to("POST", "/api/people/restore")).toHaveLength(0);
    expect(screen.getByLabelText("Notes")).toHaveValue(
      "Colleague from the club!",
    );
  });

  it("reads the directory again before a change that follows a failed read", async () => {
    const api = peopleServer(DIRECTORY, saving);
    renderPage();
    const user = await openEditor("Anna Beispiel");
    const real = vi.mocked(fetch).getMockImplementation()!;
    let broken = true;
    vi.mocked(fetch).mockImplementation(async (input, init) => {
      if (broken && !init?.method && api.to("POST", "/api/people/save").length)
        return json(500, { error: "No read." });
      return real(input, init);
    });
    const display = screen.getByLabelText("Display name");
    await user.clear(display);
    await user.type(display, "Anna Neu{Enter}");
    await screen.findByText("No read.");
    expect(screen.getByLabelText("Display name")).toHaveValue("Anna Neu");

    broken = false;
    await user.type(screen.getByLabelText("Notes"), "!");
    await user.tab();

    await vi.waitFor(() =>
      expect(api.to("POST", "/api/people/save")[1]?.body).toMatchObject({
        name: "Anna Neu",
        notes: "Colleague from the club!",
      }),
    );
  });
});
