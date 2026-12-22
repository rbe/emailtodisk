// id: ADR-0014
import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiBase } from "../apiBase";
import { json, later } from "../fakeServer";
import type { Language } from "../language";
import { QueuePage } from "./QueuePage";
import {
  CARDS,
  CARLA_ITEM,
  FIRST_UNIT,
  ITEMS,
  MUSTER_ITEM,
  UNDO,
  queueServer,
} from "./queueFixtures";

function renderPage(language: Language = "en", base = "") {
  return render(
    <ApiBase.Provider value={base}>
      <QueuePage language={language} />
    </ApiBase.Provider>,
  );
}

const CARD_OF = (name: string) =>
  `GET /api/people/card?name=${encodeURIComponent(name)}`;

async function openPage() {
  const user = userEvent.setup();
  await screen.findByRole("heading", { level: 2, name: "Bernd Muster" });
  return user;
}

async function nextCard(
  user: ReturnType<typeof userEvent.setup>,
  name: string,
) {
  await user.click(screen.getByRole("button", { name: "Next" }));
  await screen.findByRole("heading", { level: 2, name });
}

beforeEach(() => {
  window.localStorage.setItem("corpus.language", "en");
});

afterEach(() => {
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

describe("the page Queue, the card", () => {
  it("shows the first card with the counts of the server and asks for the directory, the lookups, and the card", async () => {
    const api = queueServer();
    renderPage();
    await openPage();

    expect(
      screen.getByRole("heading", { level: 1, name: "Queue" }),
    ).toBeVisible();
    expect(screen.getByText("1 of 3")).toBeVisible();
    expect(
      screen.getByText(
        "3 in queue · 3 people · 1 review · 0 ignored · 0 distinct · 0 collectives",
      ),
    ).toBeVisible();
    expect(screen.getByText("stub")).toBeVisible();
    expect(screen.getByText("3 mentions")).toBeVisible();
    expect(
      screen.getByText(/A stub is a name that is not yet a person/),
    ).toBeVisible();
    expect(
      screen.getByText(/Mentions is how often this spelling occurs/),
    ).toBeVisible();
    expect(
      await screen.findByText("Bernd Muster wrote the minutes."),
    ).toBeVisible();
    expect(
      api.calls.map((call) => `${call.method} ${call.path}`).sort(),
    ).toEqual(
      ["GET /api/lookups", "GET /api/people", CARD_OF("Bernd Muster")].sort(),
    );
  });

  it("links each quote and each message to the page of its unit", async () => {
    queueServer();
    renderPage();
    await openPage();

    const links = await screen.findAllByRole("link", { name: FIRST_UNIT });
    expect(links).toHaveLength(2);
    for (const link of links) {
      expect(link).toHaveAttribute(
        "href",
        `unit?path=${encodeURIComponent(FIRST_UNIT)}`,
      );
    }
  });

  it("shows the empty state of the queue with a link to the page People", async () => {
    const api = queueServer([]);
    renderPage();

    expect(
      await screen.findByText(
        /The queue is empty\. Everyone still in people\.json is on the page People\./,
      ),
    ).toBeVisible();
    expect(
      screen.getByRole("link", { name: "Open the page People" }),
    ).toHaveAttribute("href", "people");
    expect(
      screen.queryByRole("button", { name: "Keep" }),
    ).not.toBeInTheDocument();
    expect(api.calls.some((call) => call.path.includes("/card"))).toBe(false);
  });

  it("shows an ambiguous name with its mailboxes and the button for two different people", async () => {
    queueServer([MUSTER_ITEM]);
    renderPage();

    expect(
      await screen.findByRole("heading", { level: 2, name: "B. Muster" }),
    ).toBeVisible();
    expect(screen.getByText("ambiguous name")).toBeVisible();
    expect(
      await screen.findByText(
        "bernd@example.test · 4 messages · not yet a person",
      ),
    ).toBeVisible();
    expect(
      screen.getByText(
        "anna@example.test · in the index · already in people.json as Anna Beispiel",
      ),
    ).toBeVisible();
    expect(
      screen.getByRole("button", { name: "These are two different people" }),
    ).toBeVisible();
  });

  it("offers the button for two different people on an ambiguous name only", async () => {
    queueServer();
    renderPage();
    await openPage();

    expect(
      screen.queryByRole("button", { name: "These are two different people" }),
    ).not.toBeInTheDocument();
  });

  it("offers the kinds of collective that the server supplies", async () => {
    queueServer();
    renderPage();
    await openPage();

    const group = screen.getByRole("group", { name: "File as a collective" });
    expect(group).toBeVisible();
    expect(screen.getByRole("button", { name: "Place" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Organisation" })).toBeVisible();
  });

  it("lists the keyboard shortcuts", async () => {
    queueServer();
    renderPage();
    await openPage();

    const keys = screen.getByRole("list", { name: "Keyboard shortcuts" });
    expect(keys).toHaveTextContent("previous / next");
    expect(keys).toHaveTextContent("K keep");
    expect(keys).toHaveTextContent("D two different people");
    expect(keys).toHaveTextContent("I ignore");
    expect(keys).toHaveTextContent("M merge");
    expect(keys).toHaveTextContent("U undo");
  });
});

describe("the page Queue, the address chips", () => {
  it("presses and releases a chip, shows the pressed state in aria-pressed, and names the person who holds an address", async () => {
    queueServer();
    renderPage();
    const user = await openPage();

    const chip = await screen.findByRole("button", {
      name: "bernd@example.test",
    });
    expect(chip).toHaveAttribute("aria-pressed", "false");
    expect(
      screen.getByText(
        "Keep marks this stub as a person. Add an address now or later.",
      ),
    ).toBeVisible();
    expect(
      screen.getByRole("button", { name: "anna@example.test · Anna Beispiel" }),
    ).toBeVisible();

    await user.click(chip);
    expect(chip).toHaveAttribute("aria-pressed", "true");
    expect(
      screen.getByText("Keep will attach: bernd@example.test."),
    ).toBeVisible();

    await user.click(chip);
    expect(chip).toHaveAttribute("aria-pressed", "false");
  });

  it("takes all addresses of one message at once", async () => {
    queueServer();
    renderPage();
    const user = await openPage();

    await user.click(
      await screen.findByRole("button", { name: /^All on this message/ }),
    );

    expect(
      screen.getByRole("button", { name: "bernd@example.test" }),
    ).toHaveAttribute("aria-pressed", "true");
    expect(
      screen.getByRole("button", { name: "b.muster@example.test" }),
    ).toHaveAttribute("aria-pressed", "true");
    expect(
      screen.getByText(
        "Keep will attach: bernd@example.test, b.muster@example.test.",
      ),
    ).toBeVisible();
  });

  it("puts typed addresses on the selection with Add, and refuses an empty draft", async () => {
    queueServer();
    renderPage();
    const user = await openPage();
    const field = screen.getByRole("textbox", { name: "Address" });

    await user.click(screen.getByRole("button", { name: "Add" }));
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Type an address first, then Add.",
    );

    await user.type(field, "x@example.test, y@example.test");
    expect(
      screen.getByText("Keep will attach: x@example.test, y@example.test."),
    ).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Add" }));

    expect(field).toHaveValue("");
    expect(
      screen.getByText("Keep will attach: x@example.test, y@example.test."),
    ).toBeVisible();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});

describe("the page Queue, Keep and the other writes", () => {
  it("keeps a stub with the pressed chips and the typed draft, then opens the next card and offers undo", async () => {
    const api = queueServer();
    renderPage();
    const user = await openPage();

    await user.click(
      await screen.findByRole("button", { name: "bernd@example.test" }),
    );
    await user.type(
      screen.getByRole("textbox", { name: "Address" }),
      "extra@example.test",
    );
    await user.click(screen.getByRole("button", { name: "Keep" }));

    expect(
      await screen.findByRole("heading", { level: 2, name: "B. Muster" }),
    ).toBeVisible();
    expect(api.to("POST", "/api/people/keep")[0]!.body).toEqual({
      name: "Bernd Muster",
      address: "bernd@example.test",
      addresses: ["extra@example.test"],
    });
    expect(screen.getByText("1 of 2")).toBeVisible();
    expect(screen.getByText("Kept “Bernd Muster”.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Undo" })).toBeVisible();
  });

  it("keeps a stub with no address", async () => {
    const api = queueServer();
    renderPage();
    const user = await openPage();

    await user.click(screen.getByRole("button", { name: "Keep" }));

    expect(await screen.findByText("Kept “Bernd Muster”.")).toBeVisible();
    expect(api.to("POST", "/api/people/keep")[0]!.body).toEqual({
      name: "Bernd Muster",
      address: "",
      addresses: [],
    });
  });

  it("keeps a stub with Enter in the address field", async () => {
    const api = queueServer();
    renderPage();
    const user = await openPage();

    await user.type(
      screen.getByRole("textbox", { name: "Address" }),
      "e@example.test{Enter}",
    );

    expect(await screen.findByText("Kept “Bernd Muster”.")).toBeVisible();
    expect(api.to("POST", "/api/people/keep")[0]!.body).toMatchObject({
      address: "e@example.test",
    });
  });

  it("refuses to keep an ambiguous name without an address, and attaches it with one", async () => {
    const api = queueServer();
    renderPage();
    const user = await openPage();
    await nextCard(user, "B. Muster");

    expect(
      await screen.findByText(/^Keep needs at least one address\./),
    ).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Keep" }));
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Click every address that belongs to this person, then Keep. Or say they are two different people.",
    );
    expect(api.to("POST", "/api/people/attach")).toHaveLength(0);
    expect(api.to("POST", "/api/people/keep")).toHaveLength(0);

    await user.click(
      await screen.findByRole("button", { name: "bernd@example.test" }),
    );
    await user.click(screen.getByRole("button", { name: "Keep" }));

    expect(await screen.findByText("Kept “B. Muster”.")).toBeVisible();
    expect(api.to("POST", "/api/people/attach")[0]!.body).toEqual({
      name: "B. Muster",
      address: "bernd@example.test",
      addresses: [],
      display: "B. Muster",
    });
  });

  it("attaches an ambiguous name to a mailbox that is already in the file", async () => {
    const api = queueServer();
    renderPage();
    const user = await openPage();
    await nextCard(user, "B. Muster");
    await user.type(
      screen.getByRole("textbox", { name: "Address" }),
      "z@example.test",
    );

    await user.click(
      await screen.findByRole("button", {
        name: "This is that person: anna@example.test",
      }),
    );

    expect(
      await screen.findByText("Attached “B. Muster” to anna@example.test."),
    ).toBeVisible();
    expect(api.to("POST", "/api/people/attach")[0]!.body).toEqual({
      name: "B. Muster",
      address: "anna@example.test",
      addresses: ["z@example.test"],
      display: "Anna Beispiel",
    });
  });

  it("attaches to a mailbox that no person holds with the name as display", async () => {
    const api = queueServer();
    renderPage();
    const user = await openPage();
    await nextCard(user, "B. Muster");

    await user.click(
      await screen.findByRole("button", {
        name: "This is that person: bernd@example.test",
      }),
    );

    await screen.findByText("Attached “B. Muster” to bernd@example.test.");
    expect(api.to("POST", "/api/people/attach")[0]!.body).toMatchObject({
      display: "B. Muster",
    });
  });

  it("removes a mailbox from the person who holds it", async () => {
    const api = queueServer();
    renderPage();
    const user = await openPage();
    await nextCard(user, "B. Muster");

    await user.click(
      await screen.findByRole("button", { name: "Remove anna@example.test" }),
    );

    expect(
      await screen.findByText(
        "Removed “anna@example.test” from “Anna Beispiel”.",
      ),
    ).toBeVisible();
    expect(api.to("POST", "/api/people/detach")[0]!.body).toEqual({
      name: "Anna Beispiel",
      alias: "anna@example.test",
    });
    expect(
      screen.queryByRole("button", { name: "Remove bernd@example.test" }),
    ).not.toBeInTheDocument();
  });

  it("marks an ambiguous name as two different people", async () => {
    const api = queueServer();
    renderPage();
    const user = await openPage();
    await nextCard(user, "B. Muster");

    await user.click(
      screen.getByRole("button", { name: "These are two different people" }),
    );

    expect(
      await screen.findByText("Marked “B. Muster” as two different people."),
    ).toBeVisible();
    expect(api.to("POST", "/api/people/distinct")[0]!.body).toEqual({
      name: "B. Muster",
    });
  });

  it("ignores a name", async () => {
    const api = queueServer();
    renderPage();
    const user = await openPage();

    await user.click(screen.getByRole("button", { name: "Ignore" }));

    expect(await screen.findByText("Ignored “Bernd Muster”.")).toBeVisible();
    expect(api.to("POST", "/api/people/ignore")[0]!.body).toEqual({
      name: "Bernd Muster",
    });
  });

  it("files a name as a collective", async () => {
    const api = queueServer();
    renderPage();
    const user = await openPage();

    await user.click(screen.getByRole("button", { name: "Place" }));

    expect(
      await screen.findByText("Filed “Bernd Muster” as Place."),
    ).toBeVisible();
    expect(api.to("POST", "/api/people/status")[0]!.body).toEqual({
      name: "Bernd Muster",
      status: "place",
    });
  });

  it("allows one write at a time", async () => {
    const slow = later<object>();
    const api = queueServer(ITEMS, {
      "POST /api/people/ignore": () => slow.promise,
    });
    renderPage();
    const user = await openPage();

    await user.click(screen.getByRole("button", { name: "Ignore" }));
    await user.keyboard("i");
    await user.keyboard("k");

    expect(api.to("POST", "/api/people/ignore")).toHaveLength(1);
    expect(api.to("POST", "/api/people/keep")).toHaveLength(0);
    slow.resolve({ reindexed: false, state: {}, undo: UNDO });
    expect(await screen.findByText("Ignored “Bernd Muster”.")).toBeVisible();
    expect(api.to("POST", "/api/people/ignore")).toHaveLength(1);
  });
});

describe("the page Queue, the merge", () => {
  it("offers the people only, merges the open name into the chosen one, and keeps the panel open", async () => {
    const api = queueServer();
    renderPage();
    const user = await openPage();

    await user.click(screen.getByRole("button", { name: "Merge into…" }));

    expect(
      screen.getByRole("button", { name: "Merge Anna Beispiel" }),
    ).toBeVisible();
    expect(
      screen.getByRole("button", { name: "Merge Carla Probe" }),
    ).toBeVisible();
    expect(
      screen.queryByRole("button", { name: "Merge B. Muster" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Merge Bernd Muster" }),
    ).not.toBeInTheDocument();

    await user.click(
      screen.getByRole("button", { name: "Merge Anna Beispiel" }),
    );

    expect(
      await screen.findByText("Merged “Bernd Muster” into “Anna Beispiel”."),
    ).toBeVisible();
    expect(api.to("POST", "/api/people/merge")[0]!.body).toEqual({
      source: "Bernd Muster",
      target: "Anna Beispiel",
    });
    expect(
      await screen.findByRole("heading", { level: 2, name: "B. Muster" }),
    ).toBeVisible();
    expect(
      screen.getByRole("searchbox", { name: "Search people" }),
    ).toBeVisible();
  });

  it("merges with Enter when one person is left in the search", async () => {
    const api = queueServer();
    renderPage();
    const user = await openPage();
    await user.click(screen.getByRole("button", { name: "Merge into…" }));

    const search = screen.getByRole("searchbox", { name: "Search people" });
    expect(search).toHaveFocus();
    await user.type(search, "carla{Enter}");

    expect(
      await screen.findByText("Merged “Bernd Muster” into “Carla Probe”."),
    ).toBeVisible();
    expect(api.to("POST", "/api/people/merge")[0]!.body).toEqual({
      source: "Bernd Muster",
      target: "Carla Probe",
    });
  });

  it("does not merge with Enter while several people match", async () => {
    const api = queueServer();
    renderPage();
    const user = await openPage();
    await user.click(screen.getByRole("button", { name: "Merge into…" }));

    await user.type(
      screen.getByRole("searchbox", { name: "Search people" }),
      "{Enter}",
    );

    expect(api.to("POST", "/api/people/merge")).toHaveLength(0);
  });

  it("merges the picked person with Enter while several people match", async () => {
    const api = queueServer();
    renderPage();
    const user = await openPage();
    await user.click(screen.getByRole("button", { name: "Merge into…" }));

    const pick = screen.getByRole("button", { name: "Pick Anna Beispiel" });
    await user.click(pick);
    expect(pick).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText("picked")).toBeVisible();
    await user.type(
      screen.getByRole("searchbox", { name: "Search people" }),
      "{Enter}",
    );

    expect(api.to("POST", "/api/people/merge")[0]!.body).toEqual({
      source: "Bernd Muster",
      target: "Anna Beispiel",
    });
  });

  it("says what to do when Enter finds no pick and several people match", async () => {
    queueServer();
    renderPage();
    const user = await openPage();
    await user.click(screen.getByRole("button", { name: "Merge into…" }));

    await user.type(
      screen.getByRole("searchbox", { name: "Search people" }),
      "{Enter}",
    );

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Type until one person remains",
    );
  });
});

describe("the page Queue, the cursor", () => {
  it("steps through the queue with Previous and Next as a ring and asks for the card of each name", async () => {
    const api = queueServer();
    renderPage();
    const user = await openPage();

    await nextCard(user, "B. Muster");
    expect(screen.getByText("2 of 3")).toBeVisible();
    await nextCard(user, "Carla Probe");
    await nextCard(user, "Bernd Muster");
    expect(screen.getByText("1 of 3")).toBeVisible();

    await user.click(screen.getByRole("button", { name: "Previous" }));
    expect(
      await screen.findByRole("heading", { level: 2, name: "Carla Probe" }),
    ).toBeVisible();
    expect(
      api.to("GET", CARD_OF("Carla Probe").slice(4)).length,
    ).toBeGreaterThan(0);
  });

  it("opens the card that takes the place of the one that a write removed", async () => {
    queueServer();
    renderPage();
    const user = await openPage();
    await nextCard(user, "B. Muster");

    await user.click(screen.getByRole("button", { name: "Ignore" }));

    expect(
      await screen.findByRole("heading", { level: 2, name: "Carla Probe" }),
    ).toBeVisible();
    expect(screen.getByText("2 of 2")).toBeVisible();
  });

  it("opens the new last card when the last one was removed", async () => {
    queueServer();
    renderPage();
    const user = await openPage();
    await nextCard(user, "B. Muster");
    await nextCard(user, "Carla Probe");

    await user.click(screen.getByRole("button", { name: "Ignore" }));

    expect(
      await screen.findByRole("heading", { level: 2, name: "B. Muster" }),
    ).toBeVisible();
    expect(screen.getByText("2 of 2")).toBeVisible();
  });

  it("shows the empty state after the last card is gone", async () => {
    queueServer([CARLA_ITEM]);
    renderPage();
    const user = userEvent.setup();
    await screen.findByRole("heading", { level: 2, name: "Carla Probe" });

    await user.click(screen.getByRole("button", { name: "Ignore" }));

    expect(await screen.findByText(/The queue is empty/)).toBeVisible();
    expect(screen.getByText("Ignored “Carla Probe”.")).toBeVisible();
  });

  it("drops the answer for a card that the reader moved past", async () => {
    const slow = later<object>();
    queueServer(ITEMS, { [CARD_OF("Bernd Muster")]: () => slow.promise });
    renderPage();
    const user = userEvent.setup();
    await screen.findByRole("heading", { level: 2, name: "Bernd Muster" });

    await nextCard(user, "B. Muster");
    expect(await screen.findByText("B. Muster will call back.")).toBeVisible();
    slow.resolve(CARDS["Bernd Muster"]!);
    await new Promise((resolve) => setTimeout(resolve, 20));

    expect(
      screen.queryByText("Bernd Muster wrote the minutes."),
    ).not.toBeInTheDocument();
    expect(screen.getByText("B. Muster will call back.")).toBeVisible();
  });

  it("starts each card without the pressed chips of the one before", async () => {
    queueServer();
    renderPage();
    const user = await openPage();
    await user.click(
      await screen.findByRole("button", { name: "bernd@example.test" }),
    );
    await user.type(
      screen.getByRole("textbox", { name: "Address" }),
      "draft@example.test",
    );

    await nextCard(user, "B. Muster");

    expect(screen.getByRole("textbox", { name: "Address" })).toHaveValue("");
    expect(screen.queryByText(/Keep will attach/)).not.toBeInTheDocument();
  });
});

describe("the page Queue, the keyboard", () => {
  it("steps with the arrow keys and the brackets", async () => {
    queueServer();
    renderPage();
    const user = await openPage();

    await user.keyboard("{ArrowRight}");
    expect(
      await screen.findByRole("heading", { level: 2, name: "B. Muster" }),
    ).toBeVisible();
    await user.keyboard("]");
    expect(
      await screen.findByRole("heading", { level: 2, name: "Carla Probe" }),
    ).toBeVisible();
    await user.keyboard("{ArrowLeft}");
    expect(
      await screen.findByRole("heading", { level: 2, name: "B. Muster" }),
    ).toBeVisible();
    // In the syntax of user-event, a doubled bracket is the key "[".
    await user.keyboard("[[");
    expect(
      await screen.findByRole("heading", { level: 2, name: "Bernd Muster" }),
    ).toBeVisible();
  });

  it("keeps with K, ignores with I, and asks for two different people with D on an ambiguous name only", async () => {
    const api = queueServer();
    renderPage();
    const user = await openPage();

    await user.keyboard("d");
    expect(api.to("POST", "/api/people/distinct")).toHaveLength(0);

    await user.keyboard("K");
    expect(await screen.findByText("Kept “Bernd Muster”.")).toBeVisible();
    expect(api.to("POST", "/api/people/keep")).toHaveLength(1);

    await screen.findByRole("heading", { level: 2, name: "B. Muster" });
    await user.keyboard("d");
    expect(
      await screen.findByText("Marked “B. Muster” as two different people."),
    ).toBeVisible();

    await screen.findByRole("heading", { level: 2, name: "Carla Probe" });
    await user.keyboard("I");
    expect(await screen.findByText("Ignored “Carla Probe”.")).toBeVisible();
  });

  it("opens and closes the merge panel with M", async () => {
    queueServer();
    renderPage();
    const user = await openPage();

    await user.keyboard("m");
    expect(
      screen.getByRole("searchbox", { name: "Search people" }),
    ).toBeVisible();
    // The search has the focus, so M is a letter there.
    await user.keyboard("m");
    expect(
      screen.getByRole("searchbox", { name: "Search people" }),
    ).toHaveValue("m");
    await user.click(screen.getByRole("heading", { level: 1 }));
    await user.keyboard("m");
    expect(
      screen.queryByRole("searchbox", { name: "Search people" }),
    ).not.toBeInTheDocument();
  });

  it("undoes the last write with U, also when the queue is empty", async () => {
    const api = queueServer([CARLA_ITEM]);
    renderPage();
    const user = userEvent.setup();
    await screen.findByRole("heading", { level: 2, name: "Carla Probe" });
    await user.click(screen.getByRole("button", { name: "Ignore" }));
    await screen.findByText(/The queue is empty/);

    await user.keyboard("u");

    expect(api.to("POST", "/api/people/restore")[0]!.body).toEqual({
      undo: UNDO,
    });
    expect(
      screen.queryByRole("button", { name: "Undo" }),
    ).not.toBeInTheDocument();
  });

  it("does nothing while the focus is in a text field", async () => {
    const api = queueServer();
    renderPage();
    const user = await openPage();

    await user.type(screen.getByRole("textbox", { name: "Address" }), "kid");

    expect(screen.getByRole("textbox", { name: "Address" })).toHaveValue("kid");
    expect(api.calls.filter((call) => call.method === "POST")).toHaveLength(0);
    expect(
      screen.getByRole("heading", { level: 2, name: "Bernd Muster" }),
    ).toBeVisible();
  });

  it("does nothing for the repeats of a held key", async () => {
    const api = queueServer();
    renderPage();
    await openPage();

    for (const key of ["k", "i", "ArrowRight"]) {
      fireEvent.keyDown(window, { key, repeat: true });
    }

    expect(api.calls.filter((call) => call.method === "POST")).toHaveLength(0);
    expect(
      screen.getByRole("heading", { level: 2, name: "Bernd Muster" }),
    ).toBeVisible();
  });

  it("does nothing with Ctrl held", async () => {
    const api = queueServer();
    renderPage();
    const user = await openPage();

    await user.keyboard("{Control>}k{/Control}");

    expect(api.calls.filter((call) => call.method === "POST")).toHaveLength(0);
  });
});

describe("the page Queue, undo", () => {
  it("puts the entries back with the undo of the server and removes the offer", async () => {
    const api = queueServer();
    renderPage();
    const user = await openPage();
    await user.click(screen.getByRole("button", { name: "Ignore" }));
    await screen.findByText("Ignored “Bernd Muster”.");

    await user.click(screen.getByRole("button", { name: "Undo" }));

    expect(api.to("POST", "/api/people/restore")[0]!.body).toEqual({
      undo: UNDO,
    });
    await vi.waitFor(() =>
      expect(
        screen.queryByRole("button", { name: "Undo" }),
      ).not.toBeInTheDocument(),
    );
  });
});

describe("the page Queue, Re-analyze", () => {
  it("sends the unit paths of the card only on a click", async () => {
    const api = queueServer();
    renderPage();
    const user = await openPage();
    await screen.findByText("Bernd Muster wrote the minutes.");
    expect(api.to("POST", "/api/reanalyze")).toHaveLength(0);

    await user.click(screen.getByRole("button", { name: "Re-analyze" }));

    expect(
      await screen.findByText("Put on the Redo list: 2 new units."),
    ).toBeVisible();
    expect(api.to("POST", "/api/reanalyze")).toHaveLength(1);
    expect(api.to("POST", "/api/reanalyze")[0]!.body).toEqual({
      paths: [FIRST_UNIT],
      reason: "queue card: Bernd Muster",
    });
  });

  it("sends nothing for a card with no unit path", async () => {
    const api = queueServer();
    renderPage();
    const user = await openPage();
    await nextCard(user, "B. Muster");
    await nextCard(user, "Carla Probe");
    await screen.findByText("No quotes in the index for this spelling.");

    await user.click(screen.getByRole("button", { name: "Re-analyze" }));

    expect(screen.getByRole("alert")).toHaveTextContent(
      "This card has no unit path to re-analyze.",
    );
    expect(api.to("POST", "/api/reanalyze")).toHaveLength(0);
  });

  it("shows the status and the message of the server when Re-analyze fails", async () => {
    queueServer(ITEMS, {
      "POST /api/reanalyze": () =>
        json(409, { error: "reanalyze.json is not readable." }),
    });
    renderPage();
    const user = await openPage();
    await screen.findByText("Bernd Muster wrote the minutes.");

    await user.click(screen.getByRole("button", { name: "Re-analyze" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Re-analyze failed");
    expect(alert).toHaveTextContent("Status 409");
    expect(alert).toHaveTextContent("reanalyze.json is not readable.");
  });
});

describe("the page Queue, Ignore below and Rebuild", () => {
  it("ignores every name below the mention count of the open card, only on a click", async () => {
    const api = queueServer();
    renderPage();
    const user = await openPage();
    await nextCard(user, "B. Muster");
    expect(
      screen.getByText(/fewer mentions than this card \(2\)/),
    ).toBeVisible();
    expect(api.to("POST", "/api/people/ignore-below")).toHaveLength(0);

    await user.click(
      screen.getByRole("button", { name: "Ignore below this count" }),
    );

    expect(
      await screen.findByText("Ignored every unedited name under 2 mentions."),
    ).toBeVisible();
    expect(api.to("POST", "/api/people/ignore-below")[0]!.body).toEqual({
      threshold: 2,
    });
  });

  it("disables Ignore below this count when no card is open", async () => {
    queueServer([]);
    renderPage();
    await screen.findByText(/The queue is empty/);

    expect(
      screen.getByRole("button", { name: "Ignore below this count" }),
    ).toBeDisabled();
    expect(
      screen.getByText(
        /Open a card first, so that Ignore below this count knows/,
      ),
    ).toBeVisible();
  });

  it("rebuilds the index only on a click, shows the units of the server, and reads the queue again", async () => {
    const api = queueServer();
    renderPage();
    const user = await openPage();
    expect(api.to("POST", "/api/index")).toHaveLength(0);
    const readsBefore = api.to("GET", "/api/people").length;

    await user.click(screen.getByRole("button", { name: "Rebuild index" }));

    expect(
      await screen.findByText("The index was rebuilt: 12 units."),
    ).toBeVisible();
    expect(api.to("POST", "/api/index")).toHaveLength(1);
    expect(api.to("GET", "/api/people").length).toBe(readsBefore + 1);
  });

  it("shows the status and the message of the server when the rebuild fails", async () => {
    queueServer(ITEMS, {
      "POST /api/index": () => json(500, { error: "The index is locked." }),
    });
    renderPage();
    const user = await openPage();

    await user.click(screen.getByRole("button", { name: "Rebuild index" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The index was not rebuilt");
    expect(alert).toHaveTextContent("Status 500");
    expect(alert).toHaveTextContent("The index is locked.");
  });
});

describe("the page Queue, errors", () => {
  it("shows the status and the message of the server when the queue does not load, and loads again", async () => {
    const api = queueServer();
    vi.mocked(fetch).mockImplementationOnce(async () =>
      json(409, { error: "people.json is not readable JSON." }),
    );
    renderPage();
    const user = userEvent.setup();

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The queue did not load");
    expect(alert).toHaveTextContent("Status 409");
    expect(alert).toHaveTextContent("people.json is not readable JSON.");

    await user.click(screen.getByRole("button", { name: "Reload" }));
    expect(
      await screen.findByRole("heading", { level: 2, name: "Bernd Muster" }),
    ).toBeVisible();
    expect(api.calls.length).toBeGreaterThan(2);
  });

  it("shows the error of the card beside the card, and asks again on Reload", async () => {
    let answers = 0;
    queueServer(ITEMS, {
      [CARD_OF("Bernd Muster")]: () => {
        answers += 1;
        return answers === 1
          ? json(404, { error: "That name is not in people.json." })
          : CARDS["Bernd Muster"]!;
      },
    });
    renderPage();
    const user = await openPage();

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The card did not load");
    expect(alert).toHaveTextContent("That name is not in people.json.");
    expect(screen.getByRole("button", { name: "Keep" })).toBeVisible();

    await user.click(screen.getByRole("button", { name: "Reload" }));
    expect(
      await screen.findByText("Bernd Muster wrote the minutes."),
    ).toBeVisible();
  });

  it("shows a failed write as an alert and keeps the card", async () => {
    queueServer(ITEMS, {
      "POST /api/people/ignore": () =>
        json(400, { error: "Name is not in the queue." }),
    });
    renderPage();
    const user = await openPage();

    await user.click(screen.getByRole("button", { name: "Ignore" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The change failed");
    expect(alert).toHaveTextContent("Status 400");
    expect(alert).toHaveTextContent("Name is not in the queue.");
    expect(
      screen.getByRole("heading", { level: 2, name: "Bernd Muster" }),
    ).toBeVisible();
    expect(
      screen.queryByRole("button", { name: "Undo" }),
    ).not.toBeInTheDocument();
  });

  it("shows that the server did not answer", async () => {
    queueServer();
    vi.mocked(fetch).mockImplementationOnce(async () => {
      throw new TypeError("network");
    });
    renderPage();

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The server did not answer.",
    );
  });
});

describe("the page Queue in German", () => {
  it("shows the texts in German", async () => {
    window.localStorage.setItem("corpus.language", "de");
    queueServer();
    renderPage("de");

    expect(
      await screen.findByRole("heading", { level: 1, name: "Warteschlange" }),
    ).toBeVisible();
    expect(
      await screen.findByRole("heading", { level: 2, name: "Bernd Muster" }),
    ).toBeVisible();
    expect(screen.getByText("1 von 3")).toBeVisible();
    expect(screen.getByText("Entwurf")).toBeVisible();
    expect(screen.getByRole("button", { name: "Übernehmen" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Ignorieren" })).toBeVisible();
    expect(
      screen.getByRole("button", { name: "Zusammenführen mit…" }),
    ).toBeVisible();
    expect(
      screen.getByRole("button", { name: "Neu analysieren" }),
    ).toBeVisible();
    expect(
      screen.getByRole("button", { name: "Index neu aufbauen" }),
    ).toBeVisible();
    expect(screen.getByRole("list", { name: "Tastenkürzel" })).toBeVisible();
    expect(
      screen.getByText(
        "3 in der Warteschlange · 3 Personen · 1 zur Prüfung · 0 ignoriert · 0 verschieden · 0 Sammelbegriffe",
      ),
    ).toBeVisible();
  });

  it("shows the write offer in German", async () => {
    window.localStorage.setItem("corpus.language", "de");
    queueServer();
    renderPage("de");
    const user = userEvent.setup();
    await screen.findByRole("heading", { level: 2, name: "Bernd Muster" });

    await user.click(screen.getByRole("button", { name: "Ignorieren" }));

    expect(await screen.findByText("„Bernd Muster“ ignoriert.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Rückgängig" })).toBeVisible();
  });
});
