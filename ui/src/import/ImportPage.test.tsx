// id: ADR-0014
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiBase } from "../apiBase";
import { fakeServer, json, later } from "../fakeServer";
import type { Language } from "../language";
import { ImportPage } from "./ImportPage";

const CREATED = [
  "2024-03/2024-03-04_0900_a_2001",
  "2024-03/2024-03-05_1000_a_2002",
];

function answer(kind: string, created: string[] = CREATED, processed = true) {
  return { kind, created, processed, log: "Wrote two units.\n" };
}

function renderPage(language: Language = "en", base = "") {
  return render(
    <ApiBase.Provider value={base}>
      <ImportPage language={language} />
    </ApiBase.Provider>,
  );
}

function card(name: string) {
  return screen.getByRole("heading", { name }).closest("article")!;
}

beforeEach(() => {
  window.localStorage.setItem("corpus.language", "en");
});

afterEach(() => {
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

describe("the page Import", () => {
  it("shows the four cards, the warning of the Mail card, and sends no request on load", () => {
    const api = fakeServer({});
    renderPage();

    expect(
      screen.getByRole("heading", { level: 1, name: "Import" }),
    ).toBeVisible();
    for (const name of ["Mail", "Documents", "Chat", "URL"]) {
      expect(screen.getByRole("heading", { name })).toBeVisible();
    }
    expect(card("Mail")).toHaveTextContent(
      "This imports the live mailbox that this file names.",
    );
    expect(card("Mail")).toHaveTextContent("config.json");
    expect(screen.getByText("Nothing imported this session.")).toBeVisible();
    expect(api.calls).toEqual([]);
  });

  it("ticks Convert and summarize and URL knowledge at the start, and the others not", () => {
    fakeServer({});
    renderPage();

    expect(
      screen.getByRole("checkbox", {
        name: "Convert and summarize only these new units",
      }),
    ).toBeChecked();
    expect(
      within(card("URL")).getByRole("checkbox", { name: /knowledge/ }),
    ).toBeChecked();
    expect(
      within(card("Documents")).getByRole("checkbox", { name: /knowledge/ }),
    ).not.toBeChecked();
    expect(
      within(card("Chat")).getByRole("checkbox", { name: /refresh/ }),
    ).not.toBeChecked();
  });

  it("posts the mail import with process true", async () => {
    const api = fakeServer({ "POST /api/import": () => answer("imap") });
    renderPage();

    await userEvent.click(screen.getByRole("button", { name: "Import mail" }));

    expect(await screen.findByText(/2 new unit\(s\)\./)).toBeVisible();
    expect(api.to("POST", "/api/import")[0]!.body).toEqual({
      kind: "imap",
      process: true,
    });
  });

  it("posts the documents import with its directory, knowledge, and process false when unticked", async () => {
    const api = fakeServer({
      "POST /api/import": () => answer("files", [], false),
    });
    renderPage();
    await userEvent.click(
      screen.getByRole("checkbox", {
        name: "Convert and summarize only these new units",
      }),
    );
    const documents = card("Documents");
    await userEvent.type(
      within(documents).getByLabelText("Directory"),
      " /tmp/example-documents ",
    );
    await userEvent.click(
      within(documents).getByRole("checkbox", { name: /knowledge/ }),
    );

    await userEvent.click(
      within(documents).getByRole("button", { name: "Import documents" }),
    );

    expect(await screen.findByText("Nothing new.")).toBeVisible();
    expect(api.to("POST", "/api/import")[0]!.body).toEqual({
      kind: "files",
      process: false,
      source: "/tmp/example-documents",
      knowledge: true,
    });
  });

  it("posts the chat import with its export and refresh", async () => {
    const api = fakeServer({ "POST /api/import": () => answer("chat") });
    renderPage();
    const chat = card("Chat");
    await userEvent.type(
      within(chat).getByLabelText("Export"),
      "/tmp/example/_chat.txt",
    );
    await userEvent.click(
      within(chat).getByRole("checkbox", { name: /refresh/ }),
    );

    await userEvent.click(
      within(chat).getByRole("button", { name: "Import chat" }),
    );

    expect(await screen.findByText(/2 new unit\(s\)\./)).toBeVisible();
    expect(api.to("POST", "/api/import")[0]!.body).toEqual({
      kind: "chat",
      process: true,
      source: "/tmp/example/_chat.txt",
      refresh: true,
    });
  });

  it("posts the URL import with its page and knowledge", async () => {
    const api = fakeServer({ "POST /api/import": () => answer("url") });
    renderPage();
    const url = card("URL");
    await userEvent.type(
      within(url).getByLabelText("https:// page"),
      "https://example.com/page",
    );

    await userEvent.click(
      within(url).getByRole("button", { name: "Import URL" }),
    );

    expect(await screen.findByText(/2 new unit\(s\)\./)).toBeVisible();
    expect(api.to("POST", "/api/import")[0]!.body).toEqual({
      kind: "url",
      process: true,
      source: "https://example.com/page",
      knowledge: true,
    });
  });

  it("shows the meta line, the created paths, and the log of the server", async () => {
    fakeServer({ "POST /api/import": () => answer("imap") });
    renderPage();

    await userEvent.click(screen.getByRole("button", { name: "Import mail" }));

    expect(
      await screen.findByText(
        "2 new unit(s). Convert and summarize ran on those units only. Rebuild the index if you query.",
      ),
    ).toBeVisible();
    const result = screen.getByRole("region", {
      name: "Result of the last import",
    });
    expect(
      within(result)
        .getAllByRole("listitem")
        .map((item) => item.textContent),
    ).toEqual(CREATED);
    expect(within(result).getByText("Wrote two units.")).toBeVisible();
  });

  it("shows Done when the log is empty and says that nothing is new", async () => {
    fakeServer({
      "POST /api/import": () => ({
        kind: "imap",
        created: [],
        processed: false,
        log: "",
      }),
    });
    renderPage();

    await userEvent.click(screen.getByRole("button", { name: "Import mail" }));

    expect(await screen.findByText("Nothing new.")).toBeVisible();
    expect(screen.getByText("Done.")).toBeVisible();
  });

  it("disables the button of a running import, shows Importing, and sends one request for two clicks", async () => {
    const pending = later<object>();
    const api = fakeServer({ "POST /api/import": () => pending.promise });
    renderPage();
    const button = screen.getByRole("button", { name: "Import mail" });

    await userEvent.click(button);
    await userEvent.click(button);

    expect(button).toBeDisabled();
    expect(screen.getByText("Importing…")).toBeVisible();
    expect(
      screen.getByRole("button", { name: "Import documents" }),
    ).toBeEnabled();
    expect(api.to("POST", "/api/import")).toHaveLength(1);

    pending.resolve(answer("imap"));

    expect(await screen.findByText(/2 new unit\(s\)\./)).toBeVisible();
    expect(button).toBeEnabled();
    expect(screen.queryByText("Importing…")).toBeNull();
  });

  it("shows the status and the message of the server when the import fails, and enables the button again", async () => {
    fakeServer({
      "POST /api/import": () =>
        json(409, { error: "corpus nest has something to move." }),
    });
    renderPage();
    const button = screen.getByRole("button", { name: "Import mail" });

    await userEvent.click(button);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The import failed");
    expect(alert).toHaveTextContent("Status 409");
    expect(alert).toHaveTextContent("corpus nest has something to move.");
    expect(button).toBeEnabled();
  });

  it("says that the server did not answer", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>(async () => {
        throw new TypeError("offline");
      }),
    );
    renderPage();

    await userEvent.click(screen.getByRole("button", { name: "Import mail" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The server did not answer.",
    );
  });

  it("posts under apiBase inside OrgMe code paths too", async () => {
    const fetchMock = vi.fn<typeof fetch>(async () =>
      json(200, answer("imap")),
    );
    vi.stubGlobal("fetch", fetchMock);
    renderPage("en", "/api/subsystems/emailtodisk");

    await userEvent.click(screen.getByRole("button", { name: "Import mail" }));

    await screen.findByText(/2 new unit\(s\)\./);
    expect(String(fetchMock.mock.calls[0]![0])).toBe(
      "/api/subsystems/emailtodisk/api/import",
    );
  });

  it("shows German texts", async () => {
    window.localStorage.setItem("corpus.language", "de");
    fakeServer({ "POST /api/import": () => answer("imap") });
    renderPage("de");

    expect(
      screen.getByRole("heading", { level: 1, name: "Import" }),
    ).toBeVisible();
    expect(
      screen.getByRole("checkbox", {
        name: "Nur diese neuen Einheiten konvertieren und zusammenfassen",
      }),
    ).toBeChecked();
    expect(card("E-Mail")).toHaveTextContent("echte Postfach");
    expect(
      screen.getByText("In dieser Sitzung wurde nichts importiert."),
    ).toBeVisible();

    await userEvent.click(
      screen.getByRole("button", { name: "E-Mails importieren" }),
    );

    expect(await screen.findByText(/2 neue Einheit\(en\)\./)).toBeVisible();
  });

  it("reaches each control of a card by the keyboard", async () => {
    fakeServer({});
    renderPage();
    const url = card("URL");

    const order = [
      within(url).getByLabelText("https:// page"),
      within(url).getByRole("checkbox", { name: /knowledge/ }),
      within(url).getByRole("button", { name: "Import URL" }),
    ];
    order[0]!.focus();
    for (const control of order.slice(1)) {
      await userEvent.tab();
      expect(control).toHaveFocus();
    }
  });
});
