// id: ADR-0014
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiBase } from "../apiBase";
import { type ImportJob, WROTE_EVENT } from "../api";
import { type Handler, fakeServer, json } from "../fakeServer";
import type { Language } from "../language";
import { ImportPage } from "./ImportPage";

const CREATED = [
  "2024-03/2024-03-04_0900_a_2001",
  "2024-03/2024-03-05_1000_a_2002",
];

function answer(kind: string, created: string[] = CREATED, processed = true) {
  return {
    kind,
    created,
    processed,
    stopped: false,
  };
}

const HOST = {
  available: true,
  kinds: ["chat", "files", "imap", "url"],
  folder: null,
};
const CONTAINER = { ...HOST, kinds: ["url"] };

const JOB = "/jobs/0a1b";
// Longer than the wait between two questions of the page.
const SLOW = { timeout: 3000 };

function job(change: Partial<ImportJob>): ImportJob {
  return {
    id: "0a1b",
    state: "running",
    progress: null,
    result: null,
    error: null,
    step: null,
    stopping: false,
    log: "",
    ...change,
  };
}

function done(result: object, log = "Wrote two units.\n") {
  return job({
    state: "done",
    progress: 1,
    result: result as ImportJob["result"],
    log,
  });
}

// A server with no import yet. A start answers the job that `follow` reports.
function importServer(follow: Handler, more: Record<string, Handler> = {}) {
  return fakeServer({
    "GET /api/import": () => ({ ...HOST, job: null }),
    "POST /api/import": () => json(202, { id: "0a1b" }),
    [`GET ${JOB}`]: follow,
    ...more,
  });
}

function clickImportMail() {
  return userEvent.click(screen.getByRole("button", { name: "Import mail" }));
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
  it("shows the four cards, the warning of the Mail card, and starts no import on load", () => {
    const api = importServer(() => done({}));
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
    expect(api.to("POST", "/api/import")).toEqual([]);
  });

  it("ticks Convert and summarize and URL knowledge at the start, and the others not", () => {
    importServer(() => done({}));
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
    const api = importServer(() => done(answer("imap")));
    renderPage();

    await userEvent.click(screen.getByRole("button", { name: "Import mail" }));

    expect(await screen.findByText(/2 new unit\(s\)\./)).toBeVisible();
    expect(api.to("POST", "/api/import")[0]!.body).toEqual({
      kind: "imap",
      process: true,
    });
  });

  it("posts the documents import with its directory, knowledge, and process false when unticked", async () => {
    const api = importServer(() => done(answer("files", [], false)));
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

  it.each([
    ["en", "Signal and Messages bring all chats at once."],
    ["de", "Signal und Messages bringen alle Chats auf einmal."],
  ] as const)("says what each chat app gives in %s", async (language, text) => {
    importServer(() => done(answer("chat")));
    await renderPage(language);

    expect(card("Chat")).toHaveTextContent(text);
  });

  it("posts the chat import with its export and refresh", async () => {
    const api = importServer(() => done(answer("chat")));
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
    const api = importServer(() => done(answer("url")));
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
    importServer(() => done(answer("imap")));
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
    importServer(() => done(answer("imap", [], false), ""));
    renderPage();

    await userEvent.click(screen.getByRole("button", { name: "Import mail" }));

    expect(await screen.findByText("Nothing new.")).toBeVisible();
    expect(screen.getByText("Done.")).toBeVisible();
  });

  it("shows the step and the bar of a running import, blocks each other import, and shows the result at the end", async () => {
    const answers = [
      job({}),
      job({
        progress: 0.4,
        step: { name: "convert", done: 1, total: 5 },
      }),
      done(answer("imap")),
    ];
    const api = importServer(() => answers.shift()!);
    const wrote = vi.fn();
    document.addEventListener(WROTE_EVENT, wrote);
    renderPage();
    const button = screen.getByRole("button", { name: "Import mail" });

    await userEvent.click(button);
    await userEvent.click(button);

    expect(await screen.findByText("Importing…")).toBeVisible();
    const bar = screen.getByRole("progressbar", {
      name: "Progress of the import",
    });
    expect(bar).not.toHaveAttribute("value");
    for (const name of ["Mail", "documents", "chat", "URL"]) {
      expect(
        screen.getByRole("button", {
          name: new RegExp(`^Import ${name}$`, "i"),
        }),
      ).toBeDisabled();
    }
    expect(
      await screen.findByText("Converting the attachments", undefined, SLOW),
    ).toBeVisible();
    expect(screen.getByText("2 of 5")).toBeVisible();
    expect(bar).toHaveAttribute("value", "0.4");

    expect(
      await screen.findByText(/2 new unit\(s\)\./, undefined, SLOW),
    ).toBeVisible();
    expect(button).toBeEnabled();
    expect(screen.queryByRole("progressbar")).toBeNull();
    expect(api.to("POST", "/api/import")).toHaveLength(1);
    // Once for the start and once for the end.
    expect(wrote).toHaveBeenCalledTimes(2);
    document.removeEventListener(WROTE_EVENT, wrote);
  });

  it("finds the import that runs after a reload and stops it", async () => {
    let stopped = false;
    const api = importServer(
      () =>
        stopped
          ? done({ ...answer("files", [CREATED[0]!], false), stopped: true })
          : job({ step: { name: "summarize", done: 0, total: 3 } }),
      {
        "GET /api/import": () => ({ ...HOST, job: "0a1b" }),
        [`POST ${JOB}/stop`]: () => {
          stopped = true;
          return job({ stopping: true });
        },
      },
    );
    renderPage();
    expect(await screen.findByText("Summarizing the units")).toBeVisible();

    await userEvent.click(
      screen.getByRole("button", { name: "Stop the import" }),
    );

    expect(
      await screen.findByText("Stopping after the item in work…"),
    ).toBeVisible();
    expect(
      screen.getByRole("button", { name: "Stop the import" }),
    ).toBeDisabled();
    expect(
      await screen.findByText(
        /^Stopped\. Run the same import again for the rest\. .* 1 new unit\(s\)\./,
        undefined,
        SLOW,
      ),
    ).toBeVisible();
    expect(api.to("POST", "/api/import")).toEqual([]);
  });

  it("shows the text of a failed import without a status", async () => {
    importServer(() =>
      job({
        state: "failed",
        error: "IMAP is not configured.",
        log: "No folder is named.",
      }),
    );
    renderPage();

    await clickImportMail();

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The import failed");
    expect(screen.queryByText("Nothing imported this session.")).toBeNull();
    expect(alert).toHaveTextContent("IMAP is not configured.");
    expect(screen.getByText("No folder is named.")).toBeVisible();
    expect(alert).not.toHaveTextContent("Status");
    expect(alert).not.toHaveTextContent("did not answer");
    expect(screen.getByRole("button", { name: "Import mail" })).toBeEnabled();
  });

  it.each([
    ["no answer", () => Promise.reject(new TypeError("offline")), /did not/],
    ["a 502", () => json(502, { error: "Bad gateway" }), /Status 502/],
  ])("keeps asking after %s", async (_name, broken, text) => {
    let asked = 0;
    importServer(() => {
      asked += 1;
      return asked === 1 ? broken() : done(answer("imap"));
    });
    renderPage();

    await clickImportMail();

    expect(await screen.findByRole("alert")).toHaveTextContent(text);
    expect(
      screen.getByRole("progressbar", { name: "Progress of the import" }),
    ).toBeVisible();
    expect(
      await screen.findByText(/2 new unit\(s\)\./, undefined, SLOW),
    ).toBeVisible();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("frees the page when the server started again and knows no such import", async () => {
    importServer(() => json(404, { error: "This server knows no such job." }));
    renderPage();

    await clickImportMail();

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This server knows no such job.",
    );
    expect(screen.getByRole("button", { name: "Import mail" })).toBeEnabled();
  });

  it("imports only from the folder of the container and points to the command for mail", async () => {
    const api = importServer(() => done(answer("files")), {
      "GET /api/import": () => ({
        ...CONTAINER,
        kinds: ["chat", "files", "url"],
        folder: "/home/example/Akten",
        job: null,
      }),
    });
    renderPage();

    const note = await screen.findByRole("note");
    expect(note).toHaveTextContent("only in /home/example/Akten");
    expect(note).toHaveTextContent(
      'make corpus ARGS="import-imap --archive-dir',
    );
    expect(screen.getByRole("button", { name: "Import mail" })).toBeDisabled();
    expect(
      screen.getByRole("checkbox", {
        name: "Convert and summarize only these new units",
      }),
    ).toBeChecked();
    const field = within(card("Documents")).getByRole("textbox");
    expect(field).toHaveValue("/home/example/Akten");

    await userEvent.type(field, "/2024");
    await userEvent.click(
      screen.getByRole("button", { name: "Import documents" }),
    );

    expect(
      await screen.findByText(
        /Convert and summarize ran on those units only\./,
      ),
    ).toBeVisible();
    expect(api.to("POST", "/api/import")[0]).toMatchObject({
      body: { kind: "files", source: "/home/example/Akten/2024" },
    });
  });

  it("names IMPORT_DIR when the container sees no folder, and still imports a web page", async () => {
    importServer(() => done({}), {
      "GET /api/import": () => ({ ...CONTAINER, job: null }),
    });
    renderPage();

    expect(await screen.findByRole("note")).toHaveTextContent(
      "make run IMPORT_DIR=/path/to/folder",
    );
    expect(
      screen.getByRole("button", { name: "Import documents" }),
    ).toBeDisabled();
    expect(screen.getByRole("button", { name: "Import chat" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Import URL" })).toBeEnabled();
  });

  it("names the folder that the host reads, and imports mail there", async () => {
    importServer(() => done({}), {
      "GET /api/import": () => ({
        ...HOST,
        folder: "/home/example/Akten",
        job: null,
      }),
    });
    renderPage();

    const note = await screen.findByRole("note");
    expect(note).toHaveTextContent("only in /home/example/Akten");
    expect(note).not.toHaveTextContent("import-imap");
    expect(screen.getByRole("button", { name: "Import mail" })).toBeEnabled();
  });

  it("names CORPUS_IMPORT_DIR when the host reads no folder", async () => {
    importServer(() => done({}), {
      "GET /api/import": () => ({
        ...HOST,
        kinds: ["imap", "url"],
        job: null,
      }),
    });
    renderPage();

    expect(await screen.findByRole("note")).toHaveTextContent(
      "CORPUS_IMPORT_DIR=/path/to/folder",
    );
    expect(
      screen.getByRole("button", { name: "Import documents" }),
    ).toBeDisabled();
    expect(screen.getByRole("button", { name: "Import mail" })).toBeEnabled();
  });

  it("says that the pod of OrgMe runs no import and disables each button", async () => {
    importServer(() => done({}), {
      "GET /api/import": () => ({
        ...CONTAINER,
        available: false,
        kinds: [],
        job: null,
      }),
    });
    renderPage();

    expect(await screen.findByRole("note")).toHaveTextContent(
      "runs in the pod of OrgMe",
    );
    expect(screen.getByRole("button", { name: "Import mail" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Import URL" })).toBeDisabled();
  });

  it("shows the status and the message of the server when the import fails, and enables the button again", async () => {
    importServer(() => done({}), {
      "POST /api/import": () => json(409, { error: "An import runs already." }),
    });
    renderPage();
    const button = screen.getByRole("button", { name: "Import mail" });

    await userEvent.click(button);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The import failed");
    expect(alert).toHaveTextContent("Status 409");
    expect(alert).toHaveTextContent("An import runs already.");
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

  it("asks each route under apiBase", async () => {
    const base = "/api/subsystems/emailtodisk";
    const api = fakeServer({
      [`GET ${base}/api/import`]: () => ({ ...HOST, job: null }),
      [`POST ${base}/api/import`]: () => json(202, { id: "0a1b" }),
      [`GET ${base}${JOB}`]: () => done(answer("imap")),
    });
    renderPage("en", base);

    await clickImportMail();

    await screen.findByText(/2 new unit\(s\)\./);
    expect(api.calls.every((call) => call.path.startsWith(base))).toBe(true);
  });

  it("shows German texts", async () => {
    window.localStorage.setItem("corpus.language", "de");
    importServer(() => done(answer("imap")));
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
    importServer(() => done({}));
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
