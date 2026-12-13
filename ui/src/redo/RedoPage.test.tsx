// id: ADR-0014
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiBase } from "../apiBase";
import { fakeServer, json, later } from "../fakeServer";
import type { Language } from "../language";
import { RedoPage } from "./RedoPage";

const FIRST = "2024-01/2024-01-15_0930_a_1001";
const SECOND = "2024-02/2024-02-01_1000_a_1002";

const LIST = {
  units: [
    { path: FIRST, reason: "scrambled OCR" },
    { path: SECOND, reason: "" },
  ],
};

function renderPage(language: Language = "en", base = "") {
  return render(
    <ApiBase.Provider value={base}>
      <RedoPage language={language} />
    </ApiBase.Provider>,
  );
}

beforeEach(() => {
  window.localStorage.setItem("corpus.language", "en");
});

afterEach(() => {
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

describe("the page Redo, the list", () => {
  it("lists each unit with its reason and asks only for the list when it opens", async () => {
    const api = fakeServer({ "GET /api/reanalyze": () => LIST });
    renderPage();

    expect(await screen.findByText(FIRST)).toBeVisible();
    expect(screen.getByText("scrambled OCR")).toBeVisible();
    expect(screen.getByText(SECOND)).toBeVisible();
    expect(screen.getByText("2 units")).toBeVisible();
    expect(
      screen.getByRole("heading", { level: 1, name: "Redo" }),
    ).toBeVisible();
    expect(api.calls.map((call) => `${call.method} ${call.path}`)).toEqual([
      "GET /api/reanalyze",
    ]);
  });

  it("shows the empty state", async () => {
    fakeServer({ "GET /api/reanalyze": () => ({ units: [] }) });
    renderPage();

    expect(await screen.findByText(/The Redo list is empty\./)).toBeVisible();
    expect(screen.queryByRole("list")).toBeNull();
  });

  it("shows the status and the message of the server when the list does not load, and loads again", async () => {
    let answers = 0;
    fakeServer({
      "GET /api/reanalyze": () =>
        ++answers === 1
          ? json(409, {
              error: "reanalyze.json exists but is not readable JSON.",
            })
          : LIST,
    });
    renderPage();

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The Redo list did not load");
    expect(alert).toHaveTextContent("Status 409");
    expect(alert).toHaveTextContent(
      "reanalyze.json exists but is not readable",
    );

    await userEvent.click(screen.getByRole("button", { name: "Reload" }));

    expect(await screen.findByText(FIRST)).toBeVisible();
  });

  it("says that the server did not answer", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>(async () => {
        throw new TypeError("offline");
      }),
    );
    renderPage();

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The server did not answer.",
    );
  });

  it("asks under apiBase inside OrgMe", async () => {
    const fetchMock = vi.fn<typeof fetch>(async () => json(200, LIST));
    vi.stubGlobal("fetch", fetchMock);
    renderPage("en", "/api/subsystems/emailtodisk");

    expect(await screen.findByText(FIRST)).toBeVisible();
    expect(String(fetchMock.mock.calls[0]![0])).toBe(
      "/api/subsystems/emailtodisk/api/reanalyze",
    );
  });

  it("shows German texts", async () => {
    window.localStorage.setItem("corpus.language", "de");
    fakeServer({ "GET /api/reanalyze": () => LIST });
    renderPage("de");

    expect(
      await screen.findByRole("heading", { level: 1, name: "Wiederholen" }),
    ).toBeVisible();
    expect(screen.getByText("2 Einheiten")).toBeVisible();
    expect(
      screen.getByRole("button", { name: `Konvertieren ${FIRST}` }),
    ).toBeVisible();
    expect(
      screen.getByRole("button", { name: "Index neu bauen" }),
    ).toBeVisible();
    expect(screen.getAllByText("Audio neu transkribieren")).toHaveLength(2);
  });
});

describe("the page Redo, adding a unit", () => {
  it("posts the path and the reason, shows the new list, and clears the path", async () => {
    const api = fakeServer({
      "GET /api/reanalyze": () => ({ units: [] }),
      "POST /api/reanalyze": () => ({ added: 1, ...LIST }),
    });
    renderPage();
    await screen.findByText(/The Redo list is empty\./);

    await userEvent.type(screen.getByLabelText("Unit path"), ` ${FIRST} `);
    await userEvent.type(screen.getByLabelText("Reason"), "scrambled OCR");
    await userEvent.click(screen.getByRole("button", { name: "Add" }));

    expect(await screen.findByText(FIRST)).toBeVisible();
    expect(api.to("POST", "/api/reanalyze")[0]!.body).toEqual({
      path: FIRST,
      reason: "scrambled OCR",
    });
    expect(screen.getByLabelText("Unit path")).toHaveValue("");
  });

  it("refuses an empty path with a message and sends nothing", async () => {
    const api = fakeServer({ "GET /api/reanalyze": () => LIST });
    renderPage();
    await screen.findByText(FIRST);

    await userEvent.type(screen.getByLabelText("Unit path"), "   ");
    await userEvent.click(screen.getByRole("button", { name: "Add" }));

    expect(screen.getByRole("alert")).toHaveTextContent(
      "Name the unit folder or archive-relative path.",
    );
    expect(api.to("POST", "/api/reanalyze")).toHaveLength(0);
  });

  it("shows the refusal of the server and keeps the typed path", async () => {
    fakeServer({
      "GET /api/reanalyze": () => LIST,
      "POST /api/reanalyze": () =>
        json(400, { error: "Path escapes the archive." }),
    });
    renderPage();
    await screen.findByText(FIRST);

    await userEvent.type(screen.getByLabelText("Unit path"), "../x");
    await userEvent.click(screen.getByRole("button", { name: "Add" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The action failed");
    expect(alert).toHaveTextContent("Status 400");
    expect(alert).toHaveTextContent("Path escapes the archive.");
    expect(screen.getByLabelText("Unit path")).toHaveValue("../x");
  });
});

describe("the page Redo, the actions", () => {
  it("converts only on a click, posts the exact body, and says it finished", async () => {
    const api = fakeServer({
      "GET /api/reanalyze": () => LIST,
      "POST /api/reanalyze/convert": () => ({
        path: FIRST,
        action: "convert",
        found: 1,
        kept_hand_edited: [],
        kept_transcripts: 0,
        failed: 0,
        message: "",
      }),
    });
    renderPage();
    await screen.findByText(FIRST);
    expect(api.to("POST", "/api/reanalyze/convert")).toHaveLength(0);

    await userEvent.click(
      screen.getByRole("button", { name: `Convert ${FIRST}` }),
    );

    expect(await screen.findByText("Convert finished.")).toBeVisible();
    expect(api.to("POST", "/api/reanalyze/convert")[0]!.body).toEqual({
      path: FIRST,
      retranscribe: false,
    });
  });

  it("sends retranscribe true for the unit whose box is ticked and shows the message and the failures", async () => {
    const api = fakeServer({
      "GET /api/reanalyze": () => LIST,
      "POST /api/reanalyze/convert": () => ({
        path: SECOND,
        action: "convert",
        found: 1,
        kept_hand_edited: [],
        kept_transcripts: 0,
        failed: 1,
        message:
          "Could not convert scan.pdf: broken. What was there before is unchanged.",
      }),
    });
    renderPage();
    await screen.findByText(FIRST);
    const rows = screen.getAllByRole("listitem");
    await userEvent.click(
      within(rows[1]!).getByRole("checkbox", { name: "Re-transcribe audio" }),
    );

    await userEvent.click(
      screen.getByRole("button", { name: `Convert ${SECOND}` }),
    );

    expect(
      await screen.findByText(
        "Convert finished with failures. Could not convert scan.pdf: broken. What was there before is unchanged.",
      ),
    ).toBeVisible();
    expect(api.to("POST", "/api/reanalyze/convert")[0]!.body).toEqual({
      path: SECOND,
      retranscribe: true,
    });
  });

  it("summarizes only on a click and says it finished", async () => {
    const api = fakeServer({
      "GET /api/reanalyze": () => LIST,
      "POST /api/reanalyze/summarize": () => ({
        path: FIRST,
        action: "summarize",
      }),
    });
    renderPage();
    await screen.findByText(FIRST);
    expect(api.to("POST", "/api/reanalyze/summarize")).toHaveLength(0);

    await userEvent.click(
      screen.getByRole("button", { name: `Summarize ${FIRST}` }),
    );

    expect(await screen.findByText("Summarize finished.")).toBeVisible();
    expect(api.to("POST", "/api/reanalyze/summarize")[0]!.body).toEqual({
      path: FIRST,
    });
  });

  it("removes a unit, shows the list that the server sends, and says Removed", async () => {
    const api = fakeServer({
      "GET /api/reanalyze": () => LIST,
      "POST /api/reanalyze/remove": () => ({
        units: [{ path: SECOND, reason: "" }],
      }),
    });
    renderPage();
    await screen.findByText(FIRST);

    await userEvent.click(
      screen.getByRole("button", { name: `Remove ${FIRST}` }),
    );

    expect(await screen.findByText("Removed.")).toBeVisible();
    expect(screen.queryByText(FIRST)).toBeNull();
    expect(screen.getByText(SECOND)).toBeVisible();
    expect(api.to("POST", "/api/reanalyze/remove")[0]!.body).toEqual({
      path: FIRST,
    });
  });

  it("rebuilds the index only on a click and shows the count of the server as it is", async () => {
    const api = fakeServer({
      "GET /api/reanalyze": () => LIST,
      "POST /api/index": () => ({ units: 1234, events: 5, index: {} }),
    });
    renderPage();
    await screen.findByText(FIRST);
    expect(api.to("POST", "/api/index")).toHaveLength(0);

    await userEvent.click(
      screen.getByRole("button", { name: "Rebuild index" }),
    );

    expect(await screen.findByText("Index rebuilt · 1234 units")).toBeVisible();
    expect(api.to("POST", "/api/index")[0]!.body).toEqual({});
  });

  it("disables a button while its request runs and sends one request for two clicks", async () => {
    const pending = later<object>();
    const api = fakeServer({
      "GET /api/reanalyze": () => LIST,
      "POST /api/reanalyze/summarize": () => pending.promise,
    });
    renderPage();
    await screen.findByText(FIRST);
    const button = screen.getByRole("button", { name: `Summarize ${FIRST}` });

    await userEvent.click(button);
    await userEvent.click(button);

    expect(button).toBeDisabled();
    expect(screen.getByText("Summarizing…")).toBeVisible();
    expect(
      screen.getByRole("button", { name: `Summarize ${SECOND}` }),
    ).toBeEnabled();
    expect(api.to("POST", "/api/reanalyze/summarize")).toHaveLength(1);

    pending.resolve({ path: FIRST, action: "summarize" });

    expect(await screen.findByText("Summarize finished.")).toBeVisible();
    expect(button).toBeEnabled();
  });

  it("disables Rebuild index while it runs and shows converting while Convert runs", async () => {
    const index = later<object>();
    const convert = later<object>();
    fakeServer({
      "GET /api/reanalyze": () => LIST,
      "POST /api/index": () => index.promise,
      "POST /api/reanalyze/convert": () => convert.promise,
    });
    renderPage();
    await screen.findByText(FIRST);
    const rebuild = screen.getByRole("button", { name: "Rebuild index" });
    const convertButton = screen.getByRole("button", {
      name: `Convert ${FIRST}`,
    });

    await userEvent.click(rebuild);
    await userEvent.click(convertButton);

    expect(rebuild).toBeDisabled();
    expect(convertButton).toBeDisabled();
    expect(screen.getByText("Converting…")).toBeVisible();

    index.resolve({ units: 2 });
    convert.resolve({ failed: 0, message: "" });

    expect(await screen.findByText("Convert finished.")).toBeVisible();
    expect(rebuild).toBeEnabled();
    expect(convertButton).toBeEnabled();
  });

  it("shows the status and the message of the server when an action fails, and enables the button again", async () => {
    fakeServer({
      "GET /api/reanalyze": () => LIST,
      "POST /api/reanalyze/summarize": () =>
        json(503, { error: "corpus serve needs pipeline settings." }),
    });
    renderPage();
    await screen.findByText(FIRST);
    const button = screen.getByRole("button", { name: `Summarize ${FIRST}` });

    await userEvent.click(button);

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Status 503");
    expect(alert).toHaveTextContent("corpus serve needs pipeline settings.");
    expect(screen.queryByText("Summarizing…")).toBeNull();
    expect(button).toBeEnabled();
  });

  it("reaches each control by the keyboard", async () => {
    fakeServer({
      "GET /api/reanalyze": () => ({ units: [{ path: FIRST }] }),
    });
    renderPage();
    await screen.findByText(FIRST);

    const order = [
      screen.getByLabelText("Unit path"),
      screen.getByLabelText("Reason"),
      screen.getByRole("button", { name: "Add" }),
      screen.getByRole("button", { name: "Rebuild index" }),
      screen.getByRole("checkbox", { name: "Re-transcribe audio" }),
      screen.getByRole("button", { name: `Convert ${FIRST}` }),
      screen.getByRole("button", { name: `Summarize ${FIRST}` }),
      screen.getByRole("button", { name: `Remove ${FIRST}` }),
    ];
    for (const control of order) {
      await userEvent.tab();
      expect(control).toHaveFocus();
    }
  });
});
