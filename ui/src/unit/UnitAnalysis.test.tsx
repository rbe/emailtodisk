// id: ADR-0014 ADR-2027-01-01-n4s
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { UnitCorrection } from "../api";
import {
  PATH,
  PAYMENT,
  REQUEST,
  UNIT_URL,
  json,
  openUnit,
  renderPage,
  server,
  unitOf,
  unitRoutes,
} from "./unitFixtures";

const BASE = "/api/subsystems/emailtodisk";

function entry(more: Partial<UnitCorrection>): UnitCorrection {
  return {
    number: 1,
    record: "event",
    action: "amend",
    source_file: "body.md",
    quote: "please send the key",
    set: {},
    was: {},
    reason: "",
    created_at: "2024-04-01T10:00:00",
    withdrawn_at: "",
    state: "applied",
    index: 0,
    ...more,
  };
}

const HIDE_ENTRY = entry({
  number: 1,
  action: "hide",
  index: 1,
  reason: "dup",
});
const AMEND_ENTRY = entry({
  number: 2,
  set: { description: "Anna asks for the key" },
  reason: "typo",
});

async function openAnalysis() {
  await userEvent.click(await screen.findByRole("tab", { name: "Analysis" }));
}

function card(name: string) {
  return screen.getByRole("group", { name });
}

beforeEach(() => {
  window.localStorage.setItem("corpus.language", "en");
  openUnit();
});

afterEach(() => {
  vi.unstubAllGlobals();
  window.localStorage.clear();
  window.history.pushState({}, "", "/");
});

describe("the analysis tab: what the model extracted", () => {
  it("shows the gist, the summary, the roles note, the records with who said them, the action items, and the path", async () => {
    server(
      unitRoutes(
        unitOf({ roles_note: "The index is older.", corrections: [] }),
      ),
    );
    renderPage();
    await openAnalysis();

    const panel = screen.getByRole("tabpanel", { name: "Analysis" });
    expect(within(panel).getByText("Anna asks Bob for the key.")).toBeVisible();
    expect(within(panel).getByText("A short summary.")).toBeVisible();
    expect(within(panel).getByText("The index is older.")).toBeVisible();
    const request = card("Anna Example asks for the key");
    expect(within(request).getByText("request")).toBeVisible();
    expect(within(request).getByText(/by/)).toBeVisible();
    expect(
      within(panel).getByText("Action items", { selector: "p" }),
    ).toBeVisible();
    expect(
      within(card("Send the key")).getByText(
        /owner Anna Example · due 2024-03-10/,
      ),
    ).toBeVisible();
    expect(within(panel).getByText(PATH, { selector: ".path" })).toBeVisible();
  });

  // id: ADR-0014
  it("marks an action item that the server says comes from edited text or from a transcript", async () => {
    server(
      unitRoutes(
        unitOf({
          action_items: [
            {
              ordinal: 0,
              description: "Send the key",
              owner: "Anna Example",
              due: "2024-03-10",
              review: "",
              review_was: {},
              source: { file: "voice.txt", quote: "send the key" },
              from_edited_text: true,
              from_transcript: true,
            },
          ],
        }),
      ),
    );
    renderPage();
    await openAnalysis();

    const item = card("Send the key");
    expect(within(item).getByText("from hand-corrected text")).toBeVisible();
    expect(within(item).getByText("from a transcript")).toBeVisible();
  });

  it("links the unit of a quoted copy to its page with a relative href, also inside OrgMe", async () => {
    server(unitRoutes(unitOf()), BASE);
    renderPage(BASE);
    await openAnalysis();

    const link = within(card("Anna Example asks for the key")).getByRole(
      "link",
      {
        name: "2024-03-01_0800_a_2000",
      },
    );
    expect(link).toHaveAttribute(
      "href",
      `unit?path=${encodeURIComponent("2024-03-01_0800_a_2000")}`,
    );
  });

  it("lists a hidden record apart, collapsed and labelled, with Restore", async () => {
    server(unitRoutes(unitOf({ corrections: [HIDE_ENTRY] })));
    renderPage();
    await openAnalysis();

    const group = screen.getByText("Hidden by review").closest("details")!;
    expect(group).not.toHaveAttribute("open");
    expect(
      within(group).getByRole("button", { name: "Restore" }),
    ).toHaveAttribute("title", expect.stringContaining("correction 1"));
    expect(within(group).getByText("hidden by review")).toBeInTheDocument();
    expect(within(group).queryByRole("button", { name: "Correct" })).toBeNull();
  });

  it("lists the associated messages as links to their pages", async () => {
    server(
      unitRoutes(unitOf({ thread_mates: ["2024-03-05_1000_a_2002", "x/y"] })),
    );
    renderPage();
    await openAnalysis();

    expect(screen.getByText("Associated messages")).toBeVisible();
    expect(
      screen.getByRole("link", { name: "2024-03-05_1000_a_2002" }),
    ).toHaveAttribute("href", "unit?path=2024-03-05_1000_a_2002");
    expect(screen.getByRole("link", { name: "x/y" })).toHaveAttribute(
      "href",
      "unit?path=x%2Fy",
    );
  });

  it("shows the corrections list with the state and a note for what needs a look", async () => {
    server(
      unitRoutes(
        unitOf({
          corrections: [
            AMEND_ENTRY,
            entry({
              number: 3,
              state: "dangling",
              index: null,
              action: "hide",
            }),
            entry({
              number: 4,
              state: "withdrawn",
              withdrawn_at: "2024-04-02",
              action: "hide",
              index: null,
            }),
          ],
        }),
      ),
    );
    renderPage();
    await openAnalysis();

    const log = screen.getByRole("region", { name: "Corrections" });
    expect(within(log).getAllByRole("listitem")).toHaveLength(3);
    expect(within(log).getByText(/dangling: applied to nothing/)).toBeVisible();
    expect(
      within(log).getByText(/description=Anna asks for the key/),
    ).toBeVisible();
    expect(within(log).getByText("(2024-04-02)")).toBeVisible();
    expect(
      within(log).getAllByRole("button", { name: "Withdraw" }),
    ).toHaveLength(2);
  });

  it("shows the hint for a file that was edited by hand", async () => {
    server(
      unitRoutes(
        unitOf({
          files: [
            {
              filename: "body.md",
              role: "body",
              kind: "body",
              path: `${PATH}/body.md`,
              edited: true,
            },
          ],
        }),
      ),
    );
    renderPage();
    await openAnalysis();

    expect(
      within(screen.getByRole("tabpanel", { name: "Analysis" })).getByText(
        /body\.md was corrected by hand in an editor/,
      ),
    ).toBeVisible();
  });
});

describe("the analysis tab: review controls", () => {
  it("posts only the changed field of an event, reloads the unit, stays on the tab, and says what the server took", async () => {
    const api = server({
      ...unitRoutes(unitOf()),
      "POST /api/correct": () => ({ path: PATH, number: 3, state: "applied" }),
    });
    renderPage();
    await openAnalysis();

    const request = card("Anna Example asks for the key");
    await userEvent.click(
      within(request).getByRole("button", { name: "Correct" }),
    );
    const description = within(request).getByLabelText("Description");
    await userEvent.clear(description);
    await userEvent.type(description, "Anna asks for the key");
    await userEvent.type(within(request).getByLabelText("Reason"), "typo");
    await userEvent.click(
      within(request).getByRole("button", { name: "Add the correction" }),
    );

    expect(
      await screen.findByText("Correction 3 saved (applied)."),
    ).toBeVisible();
    expect(api.to("POST", "/api/correct")[0]!.body).toEqual({
      path: PATH,
      record: "event",
      position: 0,
      action: "amend",
      set: { description: "Anna asks for the key" },
      reason: "typo",
    });
    expect(api.to("GET", UNIT_URL)).toHaveLength(2);
    expect(screen.getByRole("tab", { name: "Analysis" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
  });

  it("offers the kinds of the server and sends a list field as a list", async () => {
    const api = server({
      ...unitRoutes(unitOf()),
      "POST /api/correct": () => ({ path: PATH, number: 3, state: "applied" }),
    });
    renderPage();
    await openAnalysis();

    const request = card("Anna Example asks for the key");
    await userEvent.click(
      within(request).getByRole("button", { name: "Correct" }),
    );
    const kind = within(request).getByLabelText("Kind");
    expect(
      within(kind)
        .getAllByRole("option")
        .map((option) => option.textContent),
    ).toEqual(["request", "payment", "statement"]);
    await userEvent.selectOptions(kind, "statement");
    await userEvent.type(within(request).getByLabelText("Actors"), "Anna; Bob");
    await userEvent.click(
      within(request).getByRole("button", { name: "Add the correction" }),
    );

    await screen.findByText("Correction 3 saved (applied).");
    expect(api.to("POST", "/api/correct")[0]!.body).toEqual({
      path: PATH,
      record: "event",
      position: 0,
      action: "amend",
      set: { kind: "statement", actors: ["Anna", "Bob"] },
    });
  });

  it("offers what a payment states as selects, sends only the changed one, and clears an amount", async () => {
    const paid = {
      ...PAYMENT,
      review: "",
      payment_direction: "sender_receives",
      payment_state: "due",
      actors: ["Example, Anna"],
    };
    const api = server({
      ...unitRoutes(unitOf({ events: [paid] })),
      "POST /api/correct": () => ({ path: PATH, number: 3, state: "applied" }),
    });
    renderPage();
    await openAnalysis();

    const payment = card("Bob Example pays the invoice");
    await userEvent.click(
      within(payment).getByRole("button", { name: "Correct" }),
    );
    const values = (label: string) =>
      within(within(payment).getByLabelText(label))
        .getAllByRole<HTMLOptionElement>("option")
        .map((option) => option.value);
    expect(values("Payment direction")).toEqual([
      "sender_receives",
      "sender_pays",
      "unstated",
    ]);
    expect(values("Payment state")).toEqual(["due", "paid", "unstated"]);
    expect(values("Decision outcome")).toEqual([
      "accepted",
      "refused",
      "unstated",
    ]);
    expect(within(payment).getByLabelText("Payment state")).toHaveValue("due");
    await userEvent.selectOptions(
      within(payment).getByLabelText("Payment state"),
      "paid",
    );
    await userEvent.clear(within(payment).getByLabelText("Amount"));
    await userEvent.click(
      within(payment).getByRole("button", { name: "Add the correction" }),
    );

    await screen.findByText("Correction 3 saved (applied).");
    expect(api.to("POST", "/api/correct")[0]!.body).toMatchObject({
      set: { payment_state: "paid", amount: "" },
    });
    expect(api.to("POST", "/api/correct")[0]!.body.set).not.toHaveProperty(
      "actors",
    );
  });

  it("sends nothing when no field changed", async () => {
    const api = server(unitRoutes(unitOf()));
    renderPage();
    await openAnalysis();

    const request = card("Anna Example asks for the key");
    await userEvent.click(
      within(request).getByRole("button", { name: "Correct" }),
    );
    await userEvent.click(
      within(request).getByRole("button", { name: "Add the correction" }),
    );

    expect(
      within(request).getByText(
        "Nothing changed: edit a field first, or cancel.",
      ),
    ).toBeVisible();
    expect(api.to("POST", "/api/correct")).toHaveLength(0);
  });

  it("corrects the gist without a position, and offers no Hide for it", async () => {
    const api = server({
      ...unitRoutes(unitOf()),
      "POST /api/correct": () => ({ path: PATH, number: 3, state: "applied" }),
    });
    renderPage();
    await openAnalysis();

    const gist = card("Gist");
    expect(within(gist).queryByRole("button", { name: "Hide" })).toBeNull();
    await userEvent.click(
      within(gist).getByRole("button", { name: "Correct" }),
    );
    const box = within(gist).getByRole("textbox", { name: "Gist" });
    await userEvent.clear(box);
    await userEvent.type(box, "Anna wants the key.");
    await userEvent.click(
      within(gist).getByRole("button", { name: "Add the correction" }),
    );

    await screen.findByText("Correction 3 saved (applied).");
    expect(api.to("POST", "/api/correct")[0]!.body).toEqual({
      path: PATH,
      record: "gist",
      action: "amend",
      set: { gist: "Anna wants the key." },
    });
  });

  it("says that a gist written as prose is corrected through its records", async () => {
    server(unitRoutes(unitOf({ strategy: "prose" })));
    renderPage();
    await openAnalysis();

    expect(within(card("Gist")).getByText(/Summarised as prose/)).toBeVisible();
    expect(within(card("Gist")).queryByRole("button")).toBeNull();
  });

  it("hides an action item with a reason", async () => {
    const api = server({
      ...unitRoutes(unitOf()),
      "POST /api/correct": () => ({ path: PATH, number: 3, state: "applied" }),
    });
    renderPage();
    await openAnalysis();

    const item = card("Send the key");
    await userEvent.click(within(item).getByRole("button", { name: "Hide" }));
    await userEvent.type(
      within(item).getByLabelText("Reason (optional)"),
      "done",
    );
    await userEvent.click(
      within(item).getByRole("button", { name: "Hide this record" }),
    );

    await screen.findByText("Correction 3 saved (applied).");
    expect(api.to("POST", "/api/correct")[0]!.body).toEqual({
      path: PATH,
      record: "action_item",
      position: 0,
      action: "hide",
      reason: "done",
    });
  });

  it("restores a hidden record and undoes an amendment by withdrawing the latest correction", async () => {
    const api = server({
      ...unitRoutes(
        unitOf({
          events: [
            {
              ...REQUEST,
              review: "amended",
              review_was: { description: "Anna ask for the key" },
            },
            PAYMENT,
          ],
          corrections: [HIDE_ENTRY, AMEND_ENTRY],
        }),
      ),
      "POST /api/correct": (body) => ({ path: PATH, withdrawn: body.withdraw }),
    });
    renderPage();
    await openAnalysis();

    await userEvent.click(
      within(card("Anna Example asks for the key")).getByRole("button", {
        name: "Undo",
      }),
    );
    expect(await screen.findByText("Correction 2 withdrawn.")).toBeVisible();
    await userEvent.click(
      within(card("Bob Example pays the invoice")).getByRole("button", {
        name: "Restore",
      }),
    );

    await waitFor(() =>
      expect(screen.getByText("Correction 1 withdrawn.")).toBeVisible(),
    );
    expect(api.to("POST", "/api/correct").map((call) => call.body)).toEqual([
      { path: PATH, withdraw: 2 },
      { path: PATH, withdraw: 1 },
    ]);
  });

  it("withdraws a correction from the corrections list", async () => {
    const api = server({
      ...unitRoutes(unitOf({ corrections: [AMEND_ENTRY] })),
      "POST /api/correct": (body) => ({ path: PATH, withdrawn: body.withdraw }),
    });
    renderPage();
    await openAnalysis();

    await userEvent.click(
      within(screen.getByRole("region", { name: "Corrections" })).getByRole(
        "button",
        { name: "Withdraw" },
      ),
    );

    expect(await screen.findByText("Correction 2 withdrawn.")).toBeVisible();
    expect(api.to("POST", "/api/correct")[0]!.body).toEqual({
      path: PATH,
      withdraw: 2,
    });
  });

  it("shows the refusal of the server in the form and keeps the form open", async () => {
    server({
      ...unitRoutes(unitOf()),
      "POST /api/correct": () => json(400, { error: "Nothing to change." }),
    });
    renderPage();
    await openAnalysis();

    const request = card("Anna Example asks for the key");
    await userEvent.click(
      within(request).getByRole("button", { name: "Hide" }),
    );
    await userEvent.click(
      within(request).getByRole("button", { name: "Hide this record" }),
    );

    const refused = await within(request).findByRole("alert");
    expect(refused).toHaveTextContent("The server did not save the correction");
    expect(refused).toHaveTextContent("Status 400");
    expect(refused).toHaveTextContent("Nothing to change.");
    expect(
      within(request).getByRole("button", { name: "Hide this record" }),
    ).toBeVisible();
  });
});

describe("the analysis tab: File as and Re-analyze", () => {
  it("files the unit, loads it again, and says so", async () => {
    let register = "correspondence";
    const api = server({
      ...unitRoutes(() => unitOf({ register })),
      "POST /api/refile": (body) => {
        register = String(body.register);
        return {
          path: PATH,
          register,
          previous: "correspondence",
          summarized: false,
          queued_redo: false,
          note: "The unit is summarized again on the next run.",
        };
      },
    });
    renderPage();
    await openAnalysis();
    expect(
      screen.getByRole("button", { name: "File as correspondence" }),
    ).toHaveAttribute("aria-pressed", "true");

    await userEvent.click(
      screen.getByRole("button", { name: "File as knowledge" }),
    );

    expect(
      await screen.findByText(
        "The unit is filed as knowledge. The unit is summarized again on the next run.",
      ),
    ).toBeVisible();
    expect(api.to("POST", "/api/refile")[0]!.body).toEqual({
      path: PATH,
      register: "knowledge",
    });
    expect(api.to("GET", UNIT_URL)).toHaveLength(2);
    await waitFor(() =>
      expect(
        screen.getByRole("button", { name: "File as knowledge" }),
      ).toHaveAttribute("aria-pressed", "true"),
    );
    expect(screen.getByRole("tab", { name: "Analysis" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
  });

  it("shows the refusal of a refile", async () => {
    server({
      ...unitRoutes(unitOf()),
      "POST /api/refile": () => json(409, { error: "A run is writing." }),
    });
    renderPage();
    await openAnalysis();

    await userEvent.click(
      screen.getByRole("button", { name: "File as knowledge" }),
    );

    const refused = await screen.findByRole("alert");
    expect(refused).toHaveTextContent("Status 409");
    expect(refused).toHaveTextContent("A run is writing.");
  });

  it("queues the unit for re-analysis only when the reader presses the button, and links to the Redo page on its own origin", async () => {
    const api = server({
      ...unitRoutes(unitOf()),
      "POST /api/reanalyze": () => ({ added: 1 }),
    });
    renderPage();
    await openAnalysis();
    expect(api.to("POST", "/api/reanalyze")).toHaveLength(0);

    await userEvent.click(screen.getByRole("button", { name: "Re-analyze" }));

    expect(
      await screen.findByText(/The unit is queued for re-analysis\./),
    ).toBeVisible();
    expect(api.to("POST", "/api/reanalyze")).toHaveLength(1);
    expect(api.to("POST", "/api/reanalyze")[0]!.body).toEqual({
      path: PATH,
      reason: "open unit",
    });
    expect(
      screen.getByRole("link", {
        name: "Open the Redo list",
      }),
    ).toHaveAttribute("href", "/redo");
  });

  it("shows no link to the page Redo inside OrgMe", async () => {
    const api = server(
      {
        ...unitRoutes(unitOf()),
        "POST /api/reanalyze": () => ({ added: 1 }),
      },
      BASE,
    );
    renderPage(BASE);
    await openAnalysis();

    await userEvent.click(screen.getByRole("button", { name: "Re-analyze" }));

    expect(
      await screen.findByText("The unit is queued for re-analysis."),
    ).toBeVisible();
    expect(api.to("POST", "/api/reanalyze")).toHaveLength(1);
    expect(screen.queryByRole("link", { name: /Redo list/ })).toBeNull();
  });

  it("never re-analyzes when the page loads or when the reader moves between tabs", async () => {
    const api = server(unitRoutes(unitOf()));
    renderPage();
    await openAnalysis();
    await userEvent.click(screen.getByRole("tab", { name: "Contents" }));
    await userEvent.click(screen.getByRole("tab", { name: "Message" }));

    expect(api.calls.filter((call) => call.path.includes("reanalyze"))).toEqual(
      [],
    );
  });
});
