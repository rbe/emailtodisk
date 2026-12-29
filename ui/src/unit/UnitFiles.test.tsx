// id: ADR-0014
import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { UnitFile } from "../api";
import {
  PATH,
  openUnit,
  renderPage,
  server,
  unitOf,
  unitRoutes,
} from "./unitFixtures";

const BASE = "/api/subsystems/emailtodisk";

function file(name: string, kind: string, more: Partial<UnitFile> = {}) {
  return {
    filename: name,
    role: "attachment",
    kind,
    path: `${PATH}/${name}`,
    ...more,
  };
}

function fileUrl(base: string, name: string) {
  return `${base}/api/file?path=${encodeURIComponent(`${PATH}/${name}`)}`;
}

function text(body: string) {
  return new Response(body, { status: 200 });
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

describe("the message tab: a cut body", () => {
  const CUT = {
    body: "The first part of a long letter.",
    excerpt_truncated: true,
    excerpt_chars: 36112,
    excerpt_cap: 8000,
    excerpt_path: `${PATH}/body.md`,
  };

  it("says that the text is cut and loads the full text from the excerpt path under apiBase on a plain click", async () => {
    const api = server(
      {
        ...unitRoutes(unitOf(CUT)),
        [`GET ${fileUrl("", "body.md")}`]: () =>
          text("The first part of a long letter.\n\nAnd the rest.\n"),
      },
      BASE,
    );
    renderPage(BASE);

    expect(
      await screen.findByText("Showing the first 8,000 of 36,112 characters."),
    ).toBeVisible();
    const link = screen.getByRole("link", { name: "Open the full text" });
    expect(link).toHaveAttribute("href", fileUrl(BASE, "body.md"));
    await userEvent.click(link);

    expect(await screen.findByText(/And the rest\./)).toBeVisible();
    expect(screen.getByText("Showing all 36,112 characters.")).toBeVisible();
    expect(
      screen.queryByRole("link", { name: "Open the full text" }),
    ).toBeNull();
    expect(api.to("GET", fileUrl("", "body.md"))).toHaveLength(1);
  });

  it("names the file when the full text cannot be read, and offers the link again", async () => {
    server({
      ...unitRoutes(unitOf(CUT)),
    });
    renderPage();

    await userEvent.click(
      await screen.findByRole("link", { name: "Open the full text" }),
    );

    expect(
      await screen.findByText(`Could not read ${PATH}/body.md`),
    ).toBeVisible();
    expect(
      screen.getByRole("link", { name: "Open the full text" }),
    ).toBeVisible();
  });

  it("shows no note for a body that the server did not cut", async () => {
    server(unitRoutes(unitOf()));

    renderPage();

    await screen.findByText("Please send the key.");
    expect(screen.queryByText(/Showing the first/)).toBeNull();
  });
});

describe("the contents tab", () => {
  const FILES = [
    file("body.md", "body", { role: "body" }),
    file("scan.png", "image"),
    file("notes.txt", "text"),
    file("notes.txt.md", "sidecar", { edited: true }),
  ];

  async function openContents() {
    await userEvent.click(await screen.findByRole("tab", { name: "Contents" }));
  }

  it("lists the files, marks the one that was edited by hand with a text, and shows the image first with a URL under apiBase", async () => {
    server(
      {
        ...unitRoutes(unitOf({ files: FILES })),
        [`GET ${fileUrl("", "notes.txt.md")}`]: () => text("Corrected"),
      },
      BASE,
    );
    renderPage(BASE);
    await openContents();

    const picker = screen.getByRole("group", { name: "Files of the unit" });
    const names = within(picker)
      .getAllByRole("button")
      .map((button) => button.textContent);
    expect(names).toEqual([
      "scan.png",
      "notes.txt",
      "notes.txt.md · edited by hand",
    ]);
    expect(
      within(picker).getByRole("button", { name: "scan.png" }),
    ).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByAltText("scan.png")).toHaveAttribute(
      "src",
      fileUrl(BASE, "scan.png"),
    );
    expect(
      within(screen.getByRole("tabpanel", { name: "Contents" })).getByText(
        /notes\.txt\.md was corrected by hand in an editor/,
      ),
    ).toBeVisible();
  });

  it("shows a text file when the reader picks it, and cuts a long one with a way to the rest", async () => {
    const long = `${"a".repeat(8000)}THE-END`;
    const api = server(
      {
        ...unitRoutes(unitOf({ files: FILES })),
        [`GET ${fileUrl("", "notes.txt")}`]: () => text(long),
      },
      BASE,
    );
    renderPage(BASE);
    await openContents();

    expect(api.to("GET", fileUrl("", "notes.txt"))).toHaveLength(0);
    await userEvent.click(screen.getByRole("button", { name: "notes.txt" }));

    expect(
      await screen.findByText("Showing the first part of this file."),
    ).toBeVisible();
    expect(screen.queryByText(/THE-END/)).toBeNull();
    await userEvent.click(
      screen.getByRole("link", { name: "Show the whole file" }),
    );

    expect(await screen.findByText(/THE-END/)).toBeVisible();
    expect(
      screen.queryByText("Showing the first part of this file."),
    ).toBeNull();
    expect(api.to("GET", fileUrl("", "notes.txt"))).toHaveLength(1);
  });

  it("says that a file could not be read", async () => {
    server(unitRoutes(unitOf({ files: FILES })));
    renderPage();
    await openContents();

    await userEvent.click(screen.getByRole("button", { name: "notes.txt" }));

    expect(await screen.findByText("Could not read notes.txt")).toBeVisible();
  });

  it("shows a PDF in a frame and audio in a player with a download link", async () => {
    server(
      unitRoutes(
        unitOf({
          body: "",
          files: [file("letter.pdf", "pdf"), file("call.mp3", "audio")],
        }),
      ),
      BASE,
    );
    renderPage(BASE);

    const frame = await screen.findByTitle("letter.pdf");
    expect(frame).toHaveAttribute("src", fileUrl(BASE, "letter.pdf"));
    await userEvent.click(screen.getByRole("button", { name: "call.mp3" }));

    const link = screen.getByRole("link", { name: "download" });
    expect(link).toHaveAttribute("href", fileUrl(BASE, "call.mp3"));
    expect(link).toHaveAttribute("download", "call.mp3");
    expect(document.querySelector("audio")).toHaveAttribute(
      "src",
      fileUrl(BASE, "call.mp3"),
    );
  });

  it("offers a download for audio that the browser cannot play, and keeps the next player", async () => {
    server(
      unitRoutes(
        unitOf({
          body: "",
          files: [file("broken.mp3", "audio"), file("voice.wav", "audio")],
        }),
      ),
    );
    renderPage();

    await screen.findByRole("link", { name: "download" });
    const broken = document.querySelector("audio")!;
    fireEvent.error(broken);
    expect(document.querySelector("audio")).toBeNull();
    expect(screen.getByRole("link", { name: "download" })).toHaveAttribute(
      "download",
      "broken.mp3",
    );

    await userEvent.click(screen.getByRole("button", { name: "voice.wav" }));
    // An error of the first player that arrives late does not reach the second.
    fireEvent.error(broken);
    expect(document.querySelector("audio")).toHaveAttribute(
      "src",
      fileUrl("", "voice.wav"),
    );
  });

  it("shows a stored web page in a frame with its own form and a link to the WARC file", async () => {
    server(
      unitRoutes(unitOf({ body: "", files: [file("page.warc", "webpage")] })),
      BASE,
    );
    renderPage(BASE);

    const frame = await screen.findByTitle("page.warc");
    const page = `${BASE}/api/webpage?path=${encodeURIComponent(`${PATH}/page.warc`)}`;
    expect(frame).toHaveAttribute("src", page);
    expect(frame).toHaveAttribute(
      "sandbox",
      "allow-popups allow-popups-to-escape-sandbox",
    );
    expect(screen.getByRole("link", { name: "WARC file" })).toHaveAttribute(
      "href",
      fileUrl(BASE, "page.warc"),
    );
    await userEvent.click(
      screen.getByRole("link", { name: "As the server sent it" }),
    );

    expect(screen.getByTitle("page.warc")).toHaveAttribute(
      "src",
      `${page}&form=sent`,
    );
    expect(screen.getByRole("link", { name: "As rendered" })).toHaveAttribute(
      "href",
      page,
    );
  });

  it("shows an HTML attachment of a unit with a body in a frame that runs nothing", async () => {
    server(
      unitRoutes(
        unitOf({ files: [file("body.md", "body"), file("mail.html", "html")] }),
      ),
    );
    renderPage();
    await openContents();

    const frame = screen.getByTitle("mail.html");
    expect(frame).toHaveAttribute("sandbox", "");
  });

  it("says that the unit has no files", async () => {
    server(unitRoutes(unitOf({ files: [file("body.md", "body")] })));
    renderPage();
    await openContents();

    expect(
      screen.getByText("No attachments or extracted files."),
    ).toBeVisible();
  });
});

describe("a file that is not a text", () => {
  it("offers a download and does not fetch the file", async () => {
    const api = server(
      unitRoutes(unitOf({ body: "", files: [file("clip.mp4", "file")] })),
      BASE,
    );
    renderPage(BASE);

    const link = await screen.findByRole("link", { name: "download" });

    expect(link).toHaveAttribute("href", fileUrl(BASE, "clip.mp4"));
    expect(link).toHaveAttribute("download", "clip.mp4");
    expect(api.to("GET", fileUrl("", "clip.mp4"))).toHaveLength(0);
  });
});
