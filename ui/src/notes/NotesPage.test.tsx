// id: ADR-0009
// id: ADR-0014
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Note, Notes } from "../api";
import { NotesPage } from "./NotesPage";

const KEY: Note = {
  path: "2024-01-15_0930_a_1001",
  source_file: "body.md",
  quote: "please send the key",
  note: "Handed over at the door",
  on: "2024-01-20",
  medium: "meeting",
  participants: ["Anna Beispiel"],
  outcome: "",
  cited: true,
  records: [
    {
      kind: "request",
      date: "2024-01-15",
      description: "Anna asks for the key",
    },
  ],
};

const CASH: Note = {
  path: "2024-02-01_1000_b_1002",
  source_file: "body.md",
  quote: "please pay 40 euros",
  note: "Paid in cash",
  on: "2024-02-03",
  medium: "meeting",
  participants: [],
  outcome: "fulfilled",
  cited: true,
  records: [],
};

const NOTES: Notes = {
  has_index: true,
  built_at: "2024-03-01T10:00:00+00:00",
  outcomes: ["responded", "fulfilled", "refused"],
  index_older: false,
  without_outcome: 1,
  with_outcome: 1,
  notes: [KEY, CASH],
};

const KEY_SET: Notes = {
  ...NOTES,
  index_older: true,
  without_outcome: 0,
  with_outcome: 2,
  notes: [{ ...KEY, outcome: "fulfilled" }, CASH],
};

function answer(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status });
}

function serverAnswers(...responses: (Response | Error)[]) {
  const fetchMock = vi.fn<typeof fetch>();
  for (const response of responses) {
    if (response instanceof Error) fetchMock.mockRejectedValueOnce(response);
    else fetchMock.mockResolvedValueOnce(response);
  }
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function keyCard() {
  return screen.findByRole("region", { name: "Handed over at the door" });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("the page Notes", () => {
  it("opens with each note without an outcome and the counts of the server", async () => {
    serverAnswers(answer(200, NOTES));

    render(<NotesPage language="en" />);

    const card = await keyCard();
    expect(within(card).getByText("please send the key")).toBeVisible();
    expect(
      within(card).getByText("15 January 2024, request: Anna asks for the key"),
    ).toBeVisible();
    expect(within(card).getByText("20 January 2024")).toBeVisible();
    expect(within(card).getByText("meeting")).toBeVisible();
    expect(within(card).getByText("Anna Beispiel")).toBeVisible();
    expect(
      within(card).getByRole("link", {
        name: "Open the file body.md of the unit 2024-01-15_0930_a_1001",
      }),
    ).toHaveAttribute(
      "href",
      "/api/file?path=2024-01-15_0930_a_1001%2Fbody.md",
    );
    expect(
      screen.queryByRole("region", { name: "Paid in cash" }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByText("Notes without an outcome").nextElementSibling,
    ).toHaveTextContent("1");
    expect(
      screen.getByText("Notes with an outcome").nextElementSibling,
    ).toHaveTextContent("1");
    expect(
      screen.queryByText("The index is older than the notes."),
    ).not.toBeInTheDocument();
  });

  it("adds each note with an outcome when the reader asks for all notes", async () => {
    serverAnswers(answer(200, NOTES));
    render(<NotesPage language="en" />);
    await keyCard();

    await userEvent.click(
      screen.getByRole("checkbox", { name: "Show all notes" }),
    );

    const cash = screen.getByRole("region", { name: "Paid in cash" });
    expect(
      within(cash).getByRole("radio", { name: "fulfilled" }),
    ).toBeChecked();
  });

  it("has one choice for each outcome of the server and one for no outcome", async () => {
    serverAnswers(answer(200, NOTES));

    render(<NotesPage language="en" />);

    const choices = within(await keyCard()).getByRole("group", {
      name: "Outcome of the note: Handed over at the door",
    });
    expect(
      within(choices)
        .getAllByRole("radio")
        .map((radio) => radio.parentElement?.textContent?.trim()),
    ).toEqual(["No outcome", "responded", "fulfilled", "refused"]);
    expect(
      within(choices).getByRole("radio", { name: "No outcome" }),
    ).toBeChecked();
  });

  it("sends a chosen outcome, keeps the note in the list, and says that the index is older", async () => {
    const fetchMock = serverAnswers(answer(200, NOTES), answer(200, KEY_SET));
    render(<NotesPage language="en" />);
    const card = await keyCard();

    await userEvent.click(
      within(card).getByRole("radio", { name: "fulfilled" }),
    );

    expect(
      await within(card).findByText("The outcome is saved."),
    ).toBeVisible();
    const [path, init] = fetchMock.mock.calls[1] ?? [];
    expect(path).toBe("/api/notes/outcome");
    expect(JSON.parse(String(init?.body))).toEqual({
      path: "2024-01-15_0930_a_1001",
      source_file: "body.md",
      quote: "please send the key",
      on: "2024-01-20",
      note: "Handed over at the door",
      outcome: "fulfilled",
    });
    expect(
      within(card).getByRole("radio", { name: "fulfilled" }),
    ).toBeChecked();
    expect(
      screen.getByText("The index is older than the notes."),
    ).toBeVisible();
    expect(
      screen.getByText("Notes without an outcome").nextElementSibling,
    ).toHaveTextContent("0");
  });

  it("builds the index when the reader presses the button, then loads the notes", async () => {
    const fetchMock = serverAnswers(
      answer(200, KEY_SET),
      answer(200, { units: 2, events: 2 }),
      answer(200, { ...KEY_SET, index_older: false }),
    );
    render(<NotesPage language="en" />);

    await userEvent.click(
      await screen.findByRole("button", { name: "Build the index" }),
    );

    expect(await screen.findByText("Each note has an outcome.")).toBeVisible();
    expect(fetchMock.mock.calls[1]?.[0]).toBe("/api/index");
    expect(fetchMock.mock.calls[1]?.[1]?.method).toBe("POST");
    expect(fetchMock.mock.calls[2]?.[0]).toBe("/api/notes");
    expect(
      screen.queryByText("The index is older than the notes."),
    ).not.toBeInTheDocument();
  });

  it("shows the status and the reason when the server does not build the index", async () => {
    serverAnswers(answer(200, KEY_SET), answer(500, { error: "No space." }));
    render(<NotesPage language="en" />);

    await userEvent.click(
      await screen.findByRole("button", { name: "Build the index" }),
    );

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The server did not build the index");
    expect(alert).toHaveTextContent("Status 500");
    expect(alert).toHaveTextContent("No space.");
    expect(
      screen.getByText("The index is older than the notes."),
    ).toBeVisible();
  });

  it("shows the status and the reason of a refused outcome at its note", async () => {
    serverAnswers(
      answer(200, NOTES),
      answer(404, { error: "No note against that quote in this unit." }),
    );
    render(<NotesPage language="en" />);
    const card = await keyCard();

    await userEvent.click(within(card).getByRole("radio", { name: "refused" }));

    const alert = await within(card).findByRole("alert");
    expect(alert).toHaveTextContent("The server did not make the change");
    expect(alert).toHaveTextContent("Status 404");
    expect(alert).toHaveTextContent("No note against that quote in this unit.");
    expect(
      within(card).getByRole("radio", { name: "No outcome" }),
    ).toBeChecked();
  });

  it("says that the server did not answer when a change gets no answer", async () => {
    serverAnswers(answer(200, NOTES), new TypeError("no network"));
    render(<NotesPage language="en" />);
    const card = await keyCard();

    await userEvent.click(within(card).getByRole("radio", { name: "refused" }));

    expect(await within(card).findByRole("alert")).toHaveTextContent(
      "The server did not answer.",
    );
  });

  it("says that no record cites the quote of a note, and still takes an outcome", async () => {
    const loose = { ...KEY, cited: false, records: [] };
    serverAnswers(answer(200, { ...NOTES, notes: [loose] }));

    render(<NotesPage language="en" />);

    const card = await keyCard();
    expect(
      within(card).getByText(
        "No record cites this quote. You can set an outcome all the same.",
      ),
    ).toBeVisible();
    expect(within(card).getByRole("radio", { name: "refused" })).toBeEnabled();
  });

  it("says that the archive has no note", async () => {
    serverAnswers(
      answer(200, { ...NOTES, without_outcome: 0, with_outcome: 0, notes: [] }),
    );

    render(<NotesPage language="en" />);

    expect(await screen.findByText("The archive has no note.")).toBeVisible();
  });

  it("says that each note has an outcome when no note is without one", async () => {
    serverAnswers(answer(200, { ...NOTES, without_outcome: 0, notes: [CASH] }));

    render(<NotesPage language="en" />);

    expect(await screen.findByText("Each note has an outcome.")).toBeVisible();
  });

  it("names the command when the archive has no index", async () => {
    serverAnswers(
      answer(200, { ...NOTES, has_index: false, built_at: "", notes: [] }),
    );

    render(<NotesPage language="en" />);

    expect(
      await screen.findByRole("heading", { name: "The archive has no index" }),
    ).toBeVisible();
    expect(screen.getByText("corpus index")).toBeVisible();
  });

  it("shows the error state with a control that loads again", async () => {
    serverAnswers(answer(500, { error: "Broken." }), answer(200, NOTES));
    render(<NotesPage language="en" />);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The notes did not load");
    expect(alert).toHaveTextContent("Status 500");
    await userEvent.click(screen.getByRole("button", { name: "Reload" }));

    expect(await keyCard()).toBeVisible();
  });

  it("shows each text in German", async () => {
    serverAnswers(answer(200, NOTES));

    render(<NotesPage language="de" />);

    expect(
      await screen.findByRole("heading", { level: 1, name: "Notizen" }),
    ).toBeVisible();
    expect(screen.getByText("20. Januar 2024")).toBeVisible();
    expect(screen.getByRole("radio", { name: "Kein Ausgang" })).toBeChecked();
    expect(
      screen.getByRole("checkbox", { name: "Alle Notizen anzeigen" }),
    ).toBeVisible();
  });

  it("reaches each choice of a note with the keyboard", async () => {
    const fetchMock = serverAnswers(answer(200, NOTES), answer(200, KEY_SET));
    render(<NotesPage language="en" />);
    const card = await keyCard();

    await userEvent.tab();
    expect(
      screen.getByRole("checkbox", { name: "Show all notes" }),
    ).toHaveFocus();
    await userEvent.tab();
    expect(within(card).getByRole("link")).toHaveFocus();
    await userEvent.tab();
    expect(
      within(card).getByRole("radio", { name: "No outcome" }),
    ).toHaveFocus();
    await userEvent.keyboard("{ArrowDown}");

    expect(
      await within(card).findByText("The outcome is saved."),
    ).toBeVisible();
    expect(
      JSON.parse(String(fetchMock.mock.calls[1]?.[1]?.body)),
    ).toMatchObject({ outcome: "responded" });
  });
});
