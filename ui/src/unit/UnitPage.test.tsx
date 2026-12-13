// id: ADR-0014
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  PATH,
  UNIT_URL,
  json,
  openUnit,
  renderPage,
  server,
  unitOf,
  unitRoutes,
} from "./unitFixtures";

beforeEach(() => {
  window.localStorage.setItem("corpus.language", "en");
  openUnit();
});

afterEach(() => {
  vi.unstubAllGlobals();
  window.localStorage.clear();
  window.history.pushState({}, "", "/");
});

describe("the unit page: header and tabs", () => {
  it("shows the kind, the subject, when it was sent, and who took part", async () => {
    const api = server(unitRoutes(unitOf()));

    renderPage();

    expect(
      await screen.findByRole("heading", { level: 1, name: "The key" }),
    ).toBeVisible();
    expect(screen.getByText("mail")).toBeVisible();
    expect(
      screen.getByText("2024-03-04 09:00 (sent 2024-03-04 08:00:00 +00:00)"),
    ).toBeVisible();
    expect(
      screen.getByText(
        "Anna Example anna@example.test · Bob Example bob@example.test",
      ),
    ).toBeVisible();
    expect(api.to("GET", UNIT_URL)).toHaveLength(1);
  });

  it("names a unit without a subject by its kind", async () => {
    server(unitRoutes(unitOf({ subject: "", participants: [] })));

    renderPage();

    expect(
      await screen.findByRole("heading", { level: 1, name: "Mail" }),
    ).toBeVisible();
  });

  it("offers the three tabs with the roles of a tab list", async () => {
    server(unitRoutes(unitOf()));

    renderPage();

    const list = await screen.findByRole("tablist", {
      name: "Parts of the unit",
    });
    const tabs = screen.getAllByRole("tab");
    expect(list).toBeVisible();
    expect(tabs.map((tab) => tab.textContent)).toEqual([
      "Message",
      "Contents",
      "Analysis",
    ]);
    expect(tabs[0]).toHaveAttribute("aria-selected", "true");
    expect(tabs[0]).toHaveAttribute("tabindex", "0");
    expect(tabs[1]).toHaveAttribute("tabindex", "-1");
    expect(screen.getByRole("tabpanel", { name: "Message" })).toBeVisible();
    expect(screen.queryByRole("tabpanel", { name: "Analysis" })).toBeNull();
  });

  it("moves between the tabs with the arrow keys, Home, and End", async () => {
    server(unitRoutes(unitOf()));
    renderPage();
    const message = await screen.findByRole("tab", { name: "Message" });
    message.focus();

    await userEvent.keyboard("{ArrowRight}");
    expect(screen.getByRole("tab", { name: "Contents" })).toHaveFocus();
    expect(screen.getByRole("tab", { name: "Contents" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    expect(screen.getByRole("tabpanel", { name: "Contents" })).toBeVisible();

    await userEvent.keyboard("{End}");
    expect(screen.getByRole("tab", { name: "Analysis" })).toHaveFocus();
    await userEvent.keyboard("{ArrowRight}");
    expect(screen.getByRole("tab", { name: "Message" })).toHaveFocus();
    await userEvent.keyboard("{ArrowLeft}");
    expect(screen.getByRole("tab", { name: "Analysis" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    await userEvent.keyboard("{Home}");
    expect(screen.getByRole("tab", { name: "Message" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
  });

  it("starts on the Message tab when the unit has a body text", async () => {
    server(unitRoutes(unitOf()));

    renderPage();

    expect(await screen.findByText("Please send the key.")).toBeVisible();
    expect(screen.getByRole("tab", { name: "Message" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
  });

  it("starts on the Message tab with the HTML of a mail that has no body text, in a frame that runs nothing", async () => {
    server(
      unitRoutes(
        unitOf({
          body: "",
          files: [
            {
              filename: "message_body.html",
              role: "body",
              kind: "html",
              path: `${PATH}/message_body.html`,
            },
          ],
        }),
      ),
    );

    renderPage();

    const frame = await screen.findByTitle("message_body.html");
    expect(frame).toHaveAttribute(
      "src",
      `/api/file?path=${encodeURIComponent(`${PATH}/message_body.html`)}`,
    );
    expect(frame).toHaveAttribute("sandbox", "");
    expect(screen.getByRole("tab", { name: "Message" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
  });

  it("starts on the Contents tab when there is no text but there are files", async () => {
    server(
      unitRoutes(
        unitOf({
          body: "",
          files: [
            {
              filename: "scan.png",
              role: "attachment",
              kind: "image",
              path: `${PATH}/scan.png`,
            },
          ],
        }),
      ),
    );

    renderPage();

    expect(
      await screen.findByRole("tab", { name: "Contents", selected: true }),
    ).toBeVisible();
  });

  it("starts on the Analysis tab when there is no text and no file, and says that the body is missing", async () => {
    server(unitRoutes(unitOf({ body: "", files: [] })));

    renderPage();

    expect(
      await screen.findByRole("tab", { name: "Analysis", selected: true }),
    ).toBeVisible();
    await userEvent.click(screen.getByRole("tab", { name: "Message" }));
    expect(screen.getByText("No original body in this unit.")).toBeVisible();
  });
});

describe("the unit page: states", () => {
  it("shows a clear state when the address names no unit", async () => {
    window.history.pushState({}, "", "/unit");
    const api = server({});

    renderPage();

    expect(
      await screen.findByRole("heading", { name: "No unit chosen" }),
    ).toBeVisible();
    expect(screen.getByRole("link", { name: "Query" })).toHaveAttribute(
      "href",
      "query",
    );
    expect(api.calls).toHaveLength(0);
  });

  it("shows a not-found state for a 404 of the server", async () => {
    server({
      [`GET ${UNIT_URL}`]: () => json(404, { error: "No unit at 'x'." }),
      "GET /api/lookups": () => ({ event_kinds: [] }),
    });

    renderPage();

    expect(
      await screen.findByRole("heading", { name: "The unit does not exist" }),
    ).toBeVisible();
    expect(screen.getByText(PATH)).toBeVisible();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("shows the error state with a control that loads again", async () => {
    let answers = 0;
    const api = server({
      [`GET ${UNIT_URL}`]: () => {
        answers += 1;
        return answers === 1
          ? json(500, { error: "The archive is locked." })
          : unitOf();
      },
      "GET /api/lookups": () => ({ event_kinds: [] }),
    });

    renderPage();

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The unit did not load");
    expect(alert).toHaveTextContent("Status 500");
    expect(alert).toHaveTextContent("The archive is locked.");
    await userEvent.click(screen.getByRole("button", { name: "Reload" }));

    expect(
      await screen.findByRole("heading", { level: 1, name: "The key" }),
    ).toBeVisible();
    expect(api.to("GET", UNIT_URL)).toHaveLength(2);
  });

  it("asks the unit under apiBase inside OrgMe", async () => {
    const base = "/api/subsystems/emailtodisk";
    const api = server(unitRoutes(unitOf()), base);

    renderPage(base);

    await screen.findByRole("heading", { level: 1, name: "The key" });
    expect(api.to("GET", UNIT_URL)).toHaveLength(1);
  });

  it("shows the texts in German", async () => {
    window.localStorage.setItem("corpus.language", "de");
    server(unitRoutes(unitOf()));

    renderPage("", "de");

    expect(await screen.findByRole("tab", { name: "Nachricht" })).toBeVisible();
    expect(screen.getByRole("tab", { name: "Inhalt" })).toBeVisible();
    expect(screen.getByRole("tab", { name: "Analyse" })).toBeVisible();
    expect(
      screen.getByRole("tablist", { name: "Teile der Einheit" }),
    ).toBeVisible();
    await userEvent.click(screen.getByRole("tab", { name: "Analyse" }));
    expect(
      screen.getByRole("button", { name: "Als Wissen ablegen" }),
    ).toBeVisible();
    expect(
      screen.getByRole("button", { name: "Neu analysieren" }),
    ).toBeVisible();
    await waitFor(() =>
      expect(
        screen.getAllByRole("button", { name: "Korrigieren" }),
      ).not.toHaveLength(0),
    );
  });
});
