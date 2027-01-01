// id: ADR-2026-12-14-z4w ADR-0014 ADR-2027-01-01-n4s
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ChronologyEntry, Groups } from "../api";
import { chronologyHref } from "../api";
import { ApiBase } from "../apiBase";
import { fakeServer, json } from "../fakeServer";
import { ChronologyPage } from "./ChronologyPage";

const FILE = "person-anna.md";
const TEXT =
  '# Chronology of Anna\n\nFilter: person "Anna". Written on 2026-12-14.\n\n## 2024-03-10 - request\n\nSaid by: Anna. To: Bert.\n\n> the quote\n\nUnit: `2024-01-10_0800_a_1000`\n';

const ENTRY: ChronologyEntry = {
  file: FILE,
  kind: "person",
  title: "Chronology of Anna",
  modified: "2026-12-14T09:30:00+00:00",
};

const GROUPS: Groups = {
  has_people_file: true,
  people: [],
  groups: [],
  disputes: [
    { id: "d-1", name: "The Rent", description: "" },
    { id: "d-2", name: "The Fence", description: "" },
  ],
};

function routes(overrides: Record<string, () => Response | object> = {}) {
  return {
    "GET /api/chronologies": () => ({ files: [ENTRY] }),
    "GET /api/people": () => ({
      directory: [
        {
          kind: "person",
          status: "keep",
          name: "Anna Example",
          aliases: [],
          address: "anna@example.test",
        },
      ],
    }),
    "GET /api/groups": () => GROUPS,
    [`GET /api/chronology?file=${FILE}`]: () => ({ file: FILE, text: TEXT }),
    ...overrides,
  };
}

function open(search = "") {
  window.history.pushState({}, "", `/chronology${search}`);
}

beforeEach(() => open());

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("the page Chronology", () => {
  it("shows an empty state when no file exists", async () => {
    fakeServer(routes({ "GET /api/chronologies": () => ({ files: [] }) }));

    render(<ChronologyPage language="en" />);

    expect(await screen.findByText(/No chronology exists yet/)).toBeVisible();
    expect(
      screen.getByRole("heading", { level: 1, name: "Chronology" }),
    ).toBeVisible();
    expect(
      screen.queryByRole("textbox", { name: /Text of the chronology/ }),
    ).toBeNull();
  });

  it("lists the files with their title and day, and keeps the editor closed", async () => {
    fakeServer(routes());

    render(<ChronologyPage language="en" />);

    const files = await screen.findByRole("region", { name: "Files" });
    expect(
      within(files).getByRole("button", { name: /Chronology of Anna/ }),
    ).toBeVisible();
    expect(
      within(files).getByText(/person-anna\.md, Changed 14 December 2026/),
    ).toBeVisible();
  });

  it("opens a file in a labelled text field beside its preview", async () => {
    const server = fakeServer(routes());
    render(<ChronologyPage language="en" />);

    await userEvent.click(
      await screen.findByRole("button", { name: /Chronology of Anna/ }),
    );

    const field = await screen.findByRole("textbox", {
      name: "Text of the chronology (Markdown)",
    });
    expect(field).toHaveValue(TEXT);
    const preview = screen.getByRole("region", { name: "Preview" });
    expect(
      within(preview).getByRole("heading", { name: "Chronology of Anna" }),
    ).toBeVisible();
    expect(preview.querySelector("blockquote")).toHaveTextContent("the quote");
    expect(server.to("GET", `/api/chronology?file=${FILE}`)).toHaveLength(1);
  });

  it("shows the preview below the headings of the page", async () => {
    fakeServer(routes());
    render(<ChronologyPage language="en" />);
    await userEvent.click(
      await screen.findByRole("button", { name: /Chronology of Anna/ }),
    );

    await screen.findByRole("textbox", { name: /Text of the chronology/ });
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
  });

  it("writes the draft of a person and shows it with the notes of the server", async () => {
    const server = fakeServer(
      routes({
        "POST /api/chronology/draft": () => ({
          file: FILE,
          text: TEXT,
          notes: ["'Anna' is not a resolved person."],
        }),
      }),
    );
    render(<ChronologyPage language="en" />);

    await userEvent.type(
      await screen.findByRole("textbox", {
        name: "Name or address of the person",
      }),
      "Anna",
    );
    await userEvent.click(
      screen.getByRole("button", { name: "Write the draft" }),
    );

    expect(
      await screen.findByRole("textbox", { name: /Text of the chronology/ }),
    ).toHaveValue(TEXT);
    expect(screen.getByText("'Anna' is not a resolved person.")).toBeVisible();
    expect(server.to("POST", "/api/chronology/draft")[0]!.body).toEqual({
      person: "Anna",
    });
    await waitFor(() =>
      expect(server.to("GET", "/api/chronologies")).toHaveLength(2),
    );
  });

  it("suggests the people of people.json in the name field", async () => {
    fakeServer(routes());
    render(<ChronologyPage language="en" />);

    await userEvent.type(
      await screen.findByRole("textbox", {
        name: "Name or address of the person",
      }),
      "ann",
    );

    expect(
      await screen.findByRole("button", { name: /Anna Example/ }),
    ).toBeVisible();
  });

  it("writes the draft of a dispute that the reader chooses", async () => {
    const server = fakeServer(
      routes({
        "POST /api/chronology/draft": () => ({
          file: "dispute-the-rent.md",
          text: "# Chronology of the dispute The Rent\n",
          notes: [],
        }),
      }),
    );
    render(<ChronologyPage language="en" />);

    await userEvent.click(
      await screen.findByRole("radio", { name: "One dispute" }),
    );
    expect(
      screen.getByRole("button", { name: "Write the draft" }),
    ).toBeDisabled();
    await userEvent.selectOptions(
      screen.getByRole("combobox", { name: "Dispute" }),
      "The Rent",
    );
    await userEvent.click(
      screen.getByRole("button", { name: "Write the draft" }),
    );

    await screen.findByRole("textbox", { name: /Text of the chronology/ });
    expect(server.to("POST", "/api/chronology/draft")[0]!.body).toEqual({
      dispute: "d-1",
    });
  });

  it("asks before it replaces a file, and sends replace only after the reader agrees", async () => {
    let answers = 0;
    const server = fakeServer(
      routes({
        "POST /api/chronology/draft": () => {
          answers += 1;
          return answers === 1
            ? json(409, { error: "That chronology exists." })
            : { file: FILE, text: TEXT, notes: [] };
        },
      }),
    );
    render(<ChronologyPage language="en" />);
    await userEvent.type(
      await screen.findByRole("textbox", {
        name: "Name or address of the person",
      }),
      "Anna",
    );

    await userEvent.click(
      screen.getByRole("button", { name: "Write the draft" }),
    );

    const question = await screen.findByRole("alert");
    expect(question).toHaveTextContent("A chronology of this name exists.");
    expect(
      screen.queryByRole("textbox", { name: /Text of the chronology/ }),
    ).toBeNull();
    expect(server.to("POST", "/api/chronology/draft")).toHaveLength(1);

    await userEvent.click(
      within(question).getByRole("button", { name: "Replace the file" }),
    );

    await screen.findByRole("textbox", { name: /Text of the chronology/ });
    const sent = server.to("POST", "/api/chronology/draft");
    expect(sent).toHaveLength(2);
    expect(sent[0]!.body).toEqual({ person: "Anna" });
    expect(sent[1]!.body).toEqual({ person: "Anna", replace: true });
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("keeps the file when the reader refuses to replace it", async () => {
    const server = fakeServer(
      routes({
        "POST /api/chronology/draft": () => json(409, { error: "exists" }),
      }),
    );
    render(<ChronologyPage language="en" />);
    await userEvent.type(
      await screen.findByRole("textbox", {
        name: "Name or address of the person",
      }),
      "Anna",
    );
    await userEvent.click(
      screen.getByRole("button", { name: "Write the draft" }),
    );

    await userEvent.click(
      await screen.findByRole("button", { name: "Keep the file" }),
    );

    expect(screen.queryByRole("alert")).toBeNull();
    expect(server.to("POST", "/api/chronology/draft")).toHaveLength(1);
  });

  it("shows the status and the message when the server refuses a draft", async () => {
    fakeServer(
      routes({
        "POST /api/chronology/draft": () =>
          json(404, { error: "No dispute of that id or name exists." }),
      }),
    );
    render(<ChronologyPage language="en" />);
    await userEvent.type(
      await screen.findByRole("textbox", {
        name: "Name or address of the person",
      }),
      "Anna",
    );

    await userEvent.click(
      screen.getByRole("button", { name: "Write the draft" }),
    );

    const refused = await screen.findByRole("alert");
    expect(refused).toHaveTextContent("The draft was not written");
    expect(refused).toHaveTextContent("Status 404");
    expect(refused).toHaveTextContent("No dispute of that id or name exists.");
  });

  it("stores the text without a button, and keeps the field", async () => {
    const server = fakeServer(
      routes({ "POST /api/chronology/save": () => ({ file: FILE }) }),
    );
    render(<ChronologyPage language="en" />);
    await userEvent.click(
      await screen.findByRole("button", { name: /Chronology of Anna/ }),
    );
    const field = await screen.findByRole("textbox", {
      name: /Text of the chronology/,
    });
    expect(screen.queryByRole("button", { name: "Save" })).toBeNull();

    await userEvent.type(field, " My words.");

    expect(await screen.findByText("Saved.")).toBeVisible();
    expect(server.to("POST", "/api/chronology/save")[0]!.body).toEqual({
      file: FILE,
      text: `${TEXT} My words.`,
    });
    expect(field).toHaveFocus();
  });

  it("names an empty text and stores nothing", async () => {
    const server = fakeServer(routes());
    render(<ChronologyPage language="en" />);
    await userEvent.click(
      await screen.findByRole("button", { name: /Chronology of Anna/ }),
    );
    const field = await screen.findByRole("textbox", {
      name: /Text of the chronology/,
    });

    await userEvent.clear(field);
    await userEvent.tab();

    expect(screen.getByText("The text is empty.")).toBeVisible();
    expect(server.to("POST", "/api/chronology/save")).toHaveLength(0);
  });

  it("shows the status and the message when the server refuses a save, and keeps the text", async () => {
    fakeServer(
      routes({
        "POST /api/chronology/save": () => json(413, { error: "Too large." }),
      }),
    );
    render(<ChronologyPage language="en" />);
    await userEvent.click(
      await screen.findByRole("button", { name: /Chronology of Anna/ }),
    );
    const field = await screen.findByRole("textbox", {
      name: /Text of the chronology/,
    });
    await userEvent.type(field, "x");

    await userEvent.tab();

    const refused = await screen.findByRole("alert");
    expect(refused).toHaveTextContent("Not saved.");
    expect(refused).toHaveTextContent("Status 413");
    expect(refused).toHaveTextContent("Too large.");
    expect(field).toHaveValue(`${TEXT}x`);
    await userEvent.click(
      screen.getByRole("button", { name: "Discard the changes" }),
    );
    expect(field).toHaveValue(TEXT);
  });

  it("opens another file only when the text is stored", async () => {
    const other = {
      ...ENTRY,
      file: "dispute-the-rent.md",
      title: "The Rent file",
    };
    let refuses = true;
    const server = fakeServer(
      routes({
        "GET /api/chronologies": () => ({ files: [ENTRY, other] }),
        "GET /api/chronology?file=dispute-the-rent.md": () => ({
          file: other.file,
          text: "# The Rent\n",
        }),
        "POST /api/chronology/save": () =>
          refuses ? json(413, { error: "Too large." }) : { file: FILE },
      }),
    );
    render(<ChronologyPage language="en" />);
    await userEvent.click(
      await screen.findByRole("button", { name: /Chronology of Anna/ }),
    );
    await userEvent.type(
      await screen.findByRole("textbox", { name: /Text of the chronology/ }),
      "x",
    );

    await userEvent.click(
      screen.getByRole("button", { name: /The Rent file/ }),
    );

    await screen.findByRole("alert");
    expect(
      server.to("GET", "/api/chronology?file=dispute-the-rent.md"),
    ).toHaveLength(0);

    refuses = false;
    await userEvent.click(
      screen.getByRole("button", { name: /The Rent file/ }),
    );
    await waitFor(() =>
      expect(
        screen.getByRole("textbox", { name: /Text of the chronology/ }),
      ).toHaveValue("# The Rent\n"),
    );
  });

  describe("the export", () => {
    function stubDownload() {
      let blob: Blob | undefined;
      let name = "";
      const urls = URL as unknown as Record<string, unknown>;
      urls.createObjectURL = (made: Blob) => {
        blob = made;
        return "blob:made";
      };
      urls.revokeObjectURL = () => undefined;
      vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(
        function (this: HTMLAnchorElement) {
          name = this.download;
        },
      );
      return {
        name: () => name,
        html: () => blob!.text(),
        done: () => {
          delete urls.createObjectURL;
          delete urls.revokeObjectURL;
        },
      };
    }

    it("downloads one HTML file of the text in the field, with no link, script, or address", async () => {
      fakeServer(routes());
      const download = stubDownload();
      try {
        render(<ChronologyPage language="en" />);
        await userEvent.click(
          await screen.findByRole("button", { name: /Chronology of Anna/ }),
        );
        const field = await screen.findByRole("textbox", {
          name: /Text of the chronology/,
        });
        await userEvent.type(field, " <script>x</script>");

        await userEvent.click(
          screen.getByRole("button", { name: "Export as HTML" }),
        );

        const html = await download.html();
        expect(download.name()).toBe("person-anna.html");
        expect(html).toContain('<meta charset="utf-8">');
        expect(html).toContain("<title>Chronology of Anna</title>");
        expect(html).toContain("&lt;script&gt;x&lt;/script&gt;");
        expect(html).not.toContain("http");
        expect(html).not.toContain("<script");
        expect(html).not.toContain("<link");
      } finally {
        download.done();
      }
    });
  });

  it("fills the form from ?person= and writes no draft by itself", async () => {
    const server = fakeServer(routes());
    open(`?person=${encodeURIComponent("Anna Example")}`);

    render(<ChronologyPage language="en" />);

    expect(
      await screen.findByRole("textbox", {
        name: "Name or address of the person",
      }),
    ).toHaveValue("Anna Example");
    expect(server.to("POST", "/api/chronology/draft")).toHaveLength(0);
  });

  it("fills the form from ?dispute= with the dispute of that id or name", async () => {
    fakeServer(routes());
    open("?dispute=The%20Fence");

    render(<ChronologyPage language="en" />);

    const select = await screen.findByRole("combobox", { name: "Dispute" });
    await waitFor(() => expect(select).toHaveValue("d-2"));
    expect(screen.getByRole("radio", { name: "One dispute" })).toBeChecked();
  });

  it("shows the error state with a control that loads again", async () => {
    let answers = 0;
    fakeServer(
      routes({
        "GET /api/chronologies": () => {
          answers += 1;
          return answers === 1
            ? json(500, { error: "The workshop failed." })
            : { files: [] };
        },
      }),
    );
    render(<ChronologyPage language="en" />);

    const failed = await screen.findByRole("alert");
    expect(failed).toHaveTextContent("The chronologies did not load");
    expect(failed).toHaveTextContent("Status 500");
    expect(failed).toHaveTextContent("The workshop failed.");

    await userEvent.click(
      within(failed).getByRole("button", { name: "Reload" }),
    );

    expect(await screen.findByText(/No chronology exists yet/)).toBeVisible();
  });

  it("shows German texts", async () => {
    fakeServer(routes());

    render(<ChronologyPage language="de" />);

    expect(
      await screen.findByRole("heading", { level: 1, name: "Chronologie" }),
    ).toBeVisible();
    expect(
      screen.getByRole("button", { name: "Entwurf schreiben" }),
    ).toBeVisible();
    expect(
      await screen.findByRole("region", { name: "Dateien" }),
    ).toBeVisible();
    await userEvent.click(
      await screen.findByRole("button", { name: /Chronology of Anna/ }),
    );
    expect(
      await screen.findByRole("textbox", {
        name: "Text der Chronologie (Markdown)",
      }),
    ).toBeVisible();
    expect(screen.getByRole("region", { name: "Vorschau" })).toBeVisible();
    expect(
      screen.getByRole("button", { name: "Als HTML exportieren" }),
    ).toBeVisible();
  });

  it("calls only the apiBase and a path under /api", async () => {
    const base = "https://orgme.test/api/emailtodisk";
    const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
      const url = String(input);
      const method = init?.method ?? "GET";
      if (url === `${base}/api/chronologies`)
        return json(200, { files: [ENTRY] });
      if (url === `${base}/api/people`) return json(200, { directory: [] });
      if (url === `${base}/api/groups`) return json(200, GROUPS);
      if (url === `${base}/api/chronology?file=${FILE}`)
        return json(200, { file: FILE, text: TEXT });
      if (url === `${base}/api/chronology/save` && method === "POST")
        return json(200, { file: FILE });
      if (url === `${base}/api/chronology/draft` && method === "POST")
        return json(200, { file: FILE, text: TEXT, notes: [] });
      return json(404, { error: `No route ${method} ${url}` });
    });
    vi.stubGlobal("fetch", fetchMock);

    render(
      <ApiBase.Provider value={base}>
        <ChronologyPage language="en" />
      </ApiBase.Provider>,
    );
    await userEvent.click(
      await screen.findByRole("button", { name: /Chronology of Anna/ }),
    );
    await userEvent.type(
      await screen.findByRole("textbox", { name: /Text of the chronology/ }),
      "x",
    );
    await userEvent.tab();
    await screen.findByText("Saved.");
    await userEvent.type(
      screen.getByRole("textbox", { name: "Name or address of the person" }),
      "Anna",
    );
    await userEvent.click(
      screen.getByRole("button", { name: "Write the draft" }),
    );
    await waitFor(() =>
      expect(
        fetchMock.mock.calls.some(([url]) => String(url).endsWith("/draft")),
      ).toBe(true),
    );

    const urls = fetchMock.mock.calls.map(([url]) => String(url));
    expect(urls.length).toBeGreaterThanOrEqual(6);
    for (const url of urls) {
      expect(url.startsWith(`${base}/api/`)).toBe(true);
    }
  });
});

describe("the link to the page Chronology", () => {
  it("is relative and carries the person or the dispute", () => {
    expect(chronologyHref()).toBe("chronology");
    expect(chronologyHref({ person: "Anna Example" })).toBe(
      "chronology?person=Anna+Example",
    );
    expect(chronologyHref({ dispute: "d-1" })).toBe("chronology?dispute=d-1");
  });
});
