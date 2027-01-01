// id: ADR-0014 ADR-2027-01-01-n4s
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { Timeline, TimelineMonth, TimelineRecord } from "../api";
import { ApiBase } from "../apiBase";
import { TimelinePage } from "./TimelinePage";

const OTHER: TimelineRecord = {
  path: "2024-03-01_0800_a_2000",
  ordinal: 0,
  date: "2024-03-01",
  period: "2024-03",
  date_problem: "",
  kind: "payment",
  subtype: "",
  description: "Bob Example pays the invoice",
  verified: true,
  subject: "Invoice",
  source_file: "body.md",
  quote: "paid today",
  center: false,
  notes: [],
  edges: [],
  review: "",
  review_was: {},
};

const CENTRE: TimelineRecord = {
  path: "2024-03-04_0900_a_2001",
  ordinal: 1,
  date: "2024-03-04",
  period: "2024-03",
  date_problem: "",
  kind: "request",
  subtype: "",
  description: "Anna Example asks for the key",
  verified: true,
  subject: "The key",
  source_file: "body.md",
  quote: "please send the key",
  center: true,
  notes: [
    {
      on: "2024-03-06",
      medium: "phone",
      note: "Called, key sent",
      outcome: "",
    },
  ],
  edges: [
    {
      direction: "out",
      type: "reply",
      derivation: "model",
      outcome: "",
      path: OTHER.path,
      ordinal: 0,
      description: "Bob Example pays the invoice",
    },
  ],
  review: "amended",
  review_was: { kind: "statement" },
  roles: {
    speaker: [{ person: "Anna Example", evidence: "header", resolved: true }],
    addressee: [{ person: "Bob Example", evidence: "header", resolved: true }],
  },
  location: "found",
  said_at_shown: "2024-03-04 09:00",
  said_at_evidence: "header",
};

const MARCH: TimelineMonth = {
  key: "2024-03",
  label: "2024-03",
  count: 2,
  open: true,
  records: [{ ...OTHER }, { ...CENTRE, center: false, notes: [], edges: [] }],
};

const FEBRUARY: TimelineMonth = {
  key: "2024-02",
  label: "2024-02",
  count: 3,
  open: false,
  records: [],
};

const NO_UNDATED: TimelineMonth = {
  key: "undated",
  label: "Undated",
  count: 0,
  open: false,
  records: [],
};

const LATEST: Timeline = {
  focus: null,
  note: "",
  months: [FEBRUARY, MARCH],
  undated: NO_UNDATED,
};

const FEBRUARY_OPEN: Timeline = {
  ...LATEST,
  months: [
    {
      ...FEBRUARY,
      open: true,
      records: [
        {
          ...OTHER,
          path: "2024-02-10_1000_a_1999",
          date: "2024-02-10",
          period: "2024-02",
          description: "Anna Example sends the draft",
        },
      ],
    },
    { ...MARCH, open: false, records: [] },
  ],
};

const CENTRED: Timeline = {
  focus: { path: CENTRE.path, ordinal: CENTRE.ordinal },
  note: "",
  months: [FEBRUARY, { ...MARCH, records: [OTHER, CENTRE] }],
  undated: NO_UNDATED,
};

const KINDS = {
  event_kinds: [
    { value: "request", label: "request" },
    { value: "payment", label: "payment" },
    { value: "statement", label: "statement" },
  ],
};

interface Call {
  method: string;
  path: string;
  body: Record<string, unknown>;
}

type Handler = (body: Record<string, unknown>) => Response | object;

function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status });
}

// A server that answers by method and path, whatever the order of requests.
function server(handlers: Record<string, Handler>, base = "") {
  const calls: Call[] = [];
  const fetchMock = vi.fn<typeof fetch>(async (input, init) => {
    const url = String(input);
    const path = url.slice(base.length);
    const method = init?.method ?? "GET";
    const body = init?.body
      ? (JSON.parse(String(init.body)) as Record<string, unknown>)
      : {};
    calls.push({ method, path, body });
    const handler = handlers[`${method} ${path}`];
    if (!handler) return json(404, { error: `No route ${method} ${path}` });
    const answer = handler(body);
    return answer instanceof Response ? answer : json(200, answer);
  });
  vi.stubGlobal("fetch", fetchMock);
  return {
    calls,
    to(path: string) {
      return calls.filter((call) => call.path === path);
    },
  };
}

function timelineBy(rule: (body: Record<string, unknown>) => Timeline) {
  return {
    "POST /api/timeline": rule,
    "GET /api/lookups": () => KINDS,
  };
}

function renderPage(base = "") {
  return render(
    <ApiBase.Provider value={base}>
      <TimelinePage language="en" />
    </ApiBase.Provider>,
  );
}

function centreCard() {
  return screen.findByRole("article", { name: CENTRE.description });
}

beforeEach(() => {
  window.localStorage.setItem("corpus.language", "en");
});

afterEach(() => {
  vi.unstubAllGlobals();
  window.localStorage.clear();
});

describe("the months of the timeline", () => {
  // id: ADR-0014
  it("shows each month with its count and the records of the open month", async () => {
    server(timelineBy(() => LATEST));

    renderPage();

    expect(
      await screen.findByRole("button", { name: "2024-02 · 3" }),
    ).toHaveAttribute("aria-expanded", "false");
    expect(screen.getByRole("button", { name: "2024-03 · 2" })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
    expect(
      screen.getByRole("button", { name: /Bob Example pays the invoice/ }),
    ).toBeVisible();
  });

  // id: ADR-0014
  it("explains months, notes, links, and where Restore is, in a closed details element", async () => {
    server(timelineBy(() => LATEST));

    renderPage();

    const summary = await screen.findByText("How to read the timeline");
    const details = summary.closest("details");
    expect(details).not.toHaveAttribute("open");
    await userEvent.click(summary);
    expect(details).toHaveAttribute("open");
    expect(screen.getByText(/A note is a phone call/)).toBeVisible();
    expect(
      screen.getByText(
        /Restore, Undo, and Withdraw are on the page of the unit/,
      ),
    ).toBeVisible();
  });

  // id: ADR-0014
  it("opens a month with its key and shows the records that the server sends", async () => {
    const answers = server(
      timelineBy((body) => (body.month === "2024-02" ? FEBRUARY_OPEN : LATEST)),
    );
    renderPage();

    await userEvent.click(
      await screen.findByRole("button", { name: "2024-02 · 3" }),
    );

    expect(
      await screen.findByRole("button", {
        name: /Anna Example sends the draft/,
      }),
    ).toBeVisible();
    expect(answers.to("/api/timeline").map((call) => call.body)).toEqual([
      {},
      { month: "2024-02" },
    ]);
  });

  // id: ADR-0014
  it("goes back to the latest month when the reader selects the open month again", async () => {
    const answers = server(
      timelineBy((body) => (body.month === "2024-02" ? FEBRUARY_OPEN : LATEST)),
    );
    renderPage();
    await userEvent.click(
      await screen.findByRole("button", { name: "2024-02 · 3" }),
    );
    await screen.findByRole("button", { name: /Anna Example sends the draft/ });

    await userEvent.click(screen.getByRole("button", { name: "2024-02 · 3" }));

    await waitFor(() =>
      expect(answers.to("/api/timeline").map((call) => call.body)).toEqual([
        {},
        { month: "2024-02" },
        {},
      ]),
    );
  });
});

describe("the selected record", () => {
  // id: ADR-0014
  it("sends the path and the ordinal when the reader selects a record", async () => {
    const answers = server(
      timelineBy((body) => (body.path ? CENTRED : LATEST)),
    );
    renderPage();

    await userEvent.click(
      await screen.findByRole("button", { name: /Anna Example asks/ }),
    );

    const card = await centreCard();
    expect(answers.to("/api/timeline")[1]!.body).toEqual({
      path: CENTRE.path,
      ordinal: CENTRE.ordinal,
    });
    expect(within(card).getByText("Selected record")).toBeVisible();
  });

  // id: ADR-0014
  it("selects a record with Enter and with Space", async () => {
    const answers = server(
      timelineBy((body) => (body.path ? CENTRED : LATEST)),
    );
    renderPage();
    const record = await screen.findByRole("button", {
      name: /Anna Example asks/,
    });

    record.focus();
    await userEvent.keyboard("{Enter}");
    await centreCard();
    await userEvent.keyboard(" ");

    expect(answers.to("/api/timeline")[1]!.body).toEqual({
      path: CENTRE.path,
      ordinal: CENTRE.ordinal,
    });
  });

  // id: ADR-0014
  it("shows the notes, the who line, the review marks, and the edges of the selected record", async () => {
    server(timelineBy(() => CENTRED));
    renderPage();

    const card = await centreCard();

    expect(within(card).getByText(/Called, key sent/)).toBeVisible();
    expect(within(card).getByText(/outcome not stated/)).toBeVisible();
    expect(within(card).getByText("amended by review")).toBeVisible();
    expect(within(card).getByText("was: kind statement")).toBeVisible();
    expect(within(card).getByText(/^by/)).toHaveTextContent(
      "by Anna Example [header] · to Bob Example [header] · on 2024-03-04 09:00 [header]",
    );
    expect(
      within(card).getByRole("button", {
        name: "reply to · confirmed by relate: Bob Example pays the invoice",
      }),
    ).toBeVisible();
  });

  // id: ADR-0008
  it("says how each edge is known, and never shows a refusal as an answer", async () => {
    const edge = { ...CENTRE.edges[0]!, type: "fulfilment", description: "x" };
    const edges = [
      { ...edge, derivation: "reply-edge", outcome: "responded" },
      { ...edge, derivation: "heuristic", outcome: "" },
      { ...edge, derivation: "model", outcome: "refused" },
    ];
    server(
      timelineBy(() => ({
        ...CENTRED,
        months: [{ ...MARCH, records: [{ ...CENTRE, edges }] }],
      })),
    );
    renderPage();

    const card = await centreCard();

    for (const name of [
      "fulfilment to · in a reply: x",
      "fulfilment to · candidate, not adjudicated: x",
      "refused to · confirmed by relate: x",
    ]) {
      expect(within(card).getByRole("button", { name })).toBeVisible();
    }
  });

  // id: ADR-0009
  it("shows a name, a note, and a copy that hold markup as text", async () => {
    const markup = "<img src=x onerror=alert(1)>";
    const hostile: TimelineRecord = {
      ...CENTRE,
      description: markup,
      notes: [{ on: "", medium: "", note: markup, outcome: "refused" }],
      roles: {
        speaker: [{ person: markup, evidence: "header", resolved: true }],
      },
      copy_of: "2024-03-01_0800_a_2000#3",
      span_kind: "document",
    };
    server(
      timelineBy(() => ({
        ...CENTRED,
        months: [{ ...MARCH, records: [hostile] }],
      })),
    );
    renderPage();

    const card = await screen.findByRole("article", { name: markup });

    expect(
      within(card).getByText(markup, { selector: ".party" }),
    ).toBeVisible();
    expect(within(card).getByText(/^by/)).toHaveTextContent(
      "copy of 2024-03-01_0800_a_2000, read from the same attachment",
    );
    expect(within(card).queryByText(/quoted copy/)).toBeNull();
    expect(within(card).queryByText(/outcome not stated/)).toBeNull();
    expect(card.querySelector("img")).toBeNull();
  });

  // id: ADR-0014
  it("selects the target of an edge", async () => {
    const answers = server(
      timelineBy((body) => (body.path === OTHER.path ? LATEST : CENTRED)),
    );
    renderPage();
    const card = await centreCard();

    await userEvent.click(
      within(card).getByRole("button", { name: /reply to/ }),
    );

    await waitFor(() =>
      expect(answers.to("/api/timeline").at(-1)!.body).toEqual({
        path: OTHER.path,
        ordinal: 0,
      }),
    );
  });

  // id: ADR-0014
  it("says why a date does not file a record", async () => {
    const dated = {
      ...CENTRE,
      date: "next spring",
      date_problem: "unreadable",
    };
    server(
      timelineBy(() => ({
        ...CENTRED,
        months: [{ ...MARCH, records: [dated] }],
      })),
    );
    renderPage();

    expect(
      await screen.findByText(
        "“next spring” is not a date this archive reads. Filed as undated.",
      ),
    ).toBeVisible();
  });

  // id: ADR-0014
  it("links to the page of the unit with a relative href, on its own and inside OrgMe", async () => {
    server(timelineBy(() => CENTRED));
    const { unmount } = renderPage();
    const alone = await screen.findByRole("link", {
      name: "Open the document",
    });
    expect(alone).toHaveAttribute(
      "href",
      `unit?path=${encodeURIComponent(CENTRE.path)}`,
    );
    unmount();

    server(
      timelineBy(() => CENTRED),
      "/api/subsystems/emailtodisk",
    );
    renderPage("/api/subsystems/emailtodisk");
    await centreCard();

    expect(
      screen.getByRole("link", { name: "Open the document" }),
    ).toHaveAttribute("href", `unit?path=${encodeURIComponent(CENTRE.path)}`);
  });
});

describe("the notes of a record", () => {
  // id: ADR-0014
  it("refuses a note with a bad date and sends no request", async () => {
    const answers = server({
      ...timelineBy(() => CENTRED),
      "POST /api/annotate": () => ({}),
    });
    renderPage();
    const card = await centreCard();

    await userEvent.type(
      within(card).getByLabelText("What happened"),
      "Called",
    );
    await userEvent.type(within(card).getByLabelText("When"), "3 June");
    await userEvent.click(
      within(card).getByRole("button", { name: "Add the note" }),
    );

    expect(await within(card).findByRole("alert")).toHaveTextContent(
      "“3 June” is not a date this archive reads.",
    );
    expect(answers.to("/api/annotate")).toHaveLength(0);
  });

  // id: ADR-0014
  it("posts a valid note with the quote of the record and loads the timeline again", async () => {
    const answers = server({
      ...timelineBy(() => CENTRED),
      "POST /api/annotate": () => ({}),
    });
    renderPage();
    const card = await centreCard();

    await userEvent.type(
      within(card).getByLabelText("What happened"),
      "Key handed over",
    );
    await userEvent.type(within(card).getByLabelText("When"), "2024-03");
    await userEvent.type(within(card).getByLabelText("With"), "Anna Example");
    await userEvent.selectOptions(
      within(card).getAllByLabelText("How it ended")[1]!,
      "fulfilled",
    );
    await userEvent.click(
      within(card).getByRole("button", { name: "Add the note" }),
    );

    await waitFor(() => expect(answers.to("/api/annotate")).toHaveLength(1));
    expect(answers.to("/api/annotate")[0]!.body).toEqual({
      path: CENTRE.path,
      source_file: "body.md",
      quote: "please send the key",
      note: "Key handed over",
      on: "2024-03",
      medium: "phone",
      with: "Anna Example",
      outcome: "fulfilled",
    });
    expect(await screen.findByText("The note is saved.")).toBeVisible();
    await waitFor(() => expect(answers.to("/api/timeline")).toHaveLength(2));
  });

  // id: ADR-0014
  it("shows the refusal of the server under the form", async () => {
    server({
      ...timelineBy(() => CENTRED),
      "POST /api/annotate": () => json(400, { error: "The note is empty." }),
    });
    renderPage();
    const card = await centreCard();

    await userEvent.click(
      within(card).getByRole("button", { name: "Add the note" }),
    );

    const refused = await within(card).findByRole("alert");
    expect(refused).toHaveTextContent("Status 400");
    expect(refused).toHaveTextContent("The note is empty.");
  });

  // id: ADR-0014
  it("sets the outcome of a stored note with set_outcome", async () => {
    const answers = server({
      ...timelineBy(() => CENTRED),
      "POST /api/annotate": () => ({}),
    });
    renderPage();
    const card = await centreCard();

    await userEvent.selectOptions(
      within(card).getAllByLabelText("How it ended")[0]!,
      "fulfilled",
    );

    await waitFor(() => expect(answers.to("/api/annotate")).toHaveLength(1));
    expect(answers.to("/api/annotate")[0]!.body).toEqual({
      set_outcome: true,
      path: CENTRE.path,
      source_file: "body.md",
      quote: "please send the key",
      on: "2024-03-06",
      note: "Called, key sent",
      outcome: "fulfilled",
    });
  });
});

describe("the correction of an event", () => {
  // id: ADR-0014
  it("sends only the fields that the reader changed", async () => {
    const answers = server({
      ...timelineBy(() => CENTRED),
      "POST /api/correct": () => ({ number: 4, state: "applied" }),
    });
    renderPage();
    const card = await centreCard();

    await userEvent.click(
      within(card).getByRole("button", { name: "Correct" }),
    );
    const description = within(card).getByLabelText("Description");
    await userEvent.clear(description);
    await userEvent.type(description, "Anna Example asks for the spare key");
    await userEvent.selectOptions(
      within(card).getByLabelText("Kind"),
      "statement",
    );
    await userEvent.type(within(card).getByLabelText("Reason"), "wrong kind");
    await userEvent.click(
      within(card).getByRole("button", { name: "Add the correction" }),
    );

    await waitFor(() => expect(answers.to("/api/correct")).toHaveLength(1));
    expect(answers.to("/api/correct")[0]!.body).toEqual({
      path: CENTRE.path,
      record: "event",
      position: 1,
      action: "amend",
      set: {
        kind: "statement",
        description: "Anna Example asks for the spare key",
      },
      reason: "wrong kind",
    });
    expect(
      await screen.findByText("Correction 4 saved (applied)."),
    ).toBeVisible();
    await waitFor(() =>
      expect(answers.to("/api/timeline").at(-1)!.body).toEqual({
        path: CENTRE.path,
        ordinal: 1,
      }),
    );
  });

  // id: ADR-0014
  it("sends no request when the reader changed nothing", async () => {
    const answers = server({
      ...timelineBy(() => CENTRED),
      "POST /api/correct": () => ({}),
    });
    renderPage();
    const card = await centreCard();

    await userEvent.click(
      within(card).getByRole("button", { name: "Correct" }),
    );
    await userEvent.click(
      within(card).getByRole("button", { name: "Add the correction" }),
    );

    expect(await within(card).findByRole("alert")).toHaveTextContent(
      "Nothing changed",
    );
    expect(answers.to("/api/correct")).toHaveLength(0);
  });

  // id: ADR-0014
  it("posts the hide body and gives way to the month of a hidden selected record", async () => {
    const answers = server({
      ...timelineBy((body) => (body.month ? LATEST : CENTRED)),
      "POST /api/correct": () => ({ number: 5, state: "applied" }),
    });
    renderPage();
    const card = await centreCard();

    await userEvent.click(within(card).getByRole("button", { name: "Hide" }));
    await userEvent.click(
      within(card).getByRole("button", { name: "Hide this record" }),
    );

    await waitFor(() => expect(answers.to("/api/correct")).toHaveLength(1));
    expect(answers.to("/api/correct")[0]!.body).toEqual({
      path: CENTRE.path,
      record: "event",
      position: 1,
      action: "hide",
    });
    await waitFor(() =>
      expect(answers.to("/api/timeline").at(-1)!.body).toEqual({
        month: "2024-03",
      }),
    );
  });

  // id: ADR-0014
  it("offers no control on a hidden record and says where to withdraw an added one", async () => {
    server(
      timelineBy(() => ({
        ...CENTRED,
        months: [
          {
            ...MARCH,
            records: [
              { ...OTHER, review: "hidden" },
              { ...CENTRE, review: "added", center: false },
            ],
          },
        ],
      })),
    );
    renderPage();

    expect(
      await screen.findByText("Added by review: withdraw it from its unit."),
    ).toBeVisible();
    expect(
      screen.queryByRole("button", { name: "Correct" }),
    ).not.toBeInTheDocument();
    expect(screen.getByText("hidden by review")).toBeVisible();
  });
});

describe("the states of the page", () => {
  // id: ADR-0014
  it("shows the empty state when the index holds no record", async () => {
    server(
      timelineBy(() => ({
        focus: null,
        note: "",
        months: [],
        undated: NO_UNDATED,
      })),
    );

    renderPage();

    expect(await screen.findByText("No records in the index.")).toBeVisible();
  });

  // id: ADR-0014
  it("shows the status and the message of the server and loads again on reload", async () => {
    let answered = 0;
    server({
      ...timelineBy(() => LATEST),
      "POST /api/timeline": () => {
        answered += 1;
        return answered === 1
          ? json(404, { error: "The archive has no index." })
          : LATEST;
      },
    });
    renderPage();

    const failed = await screen.findByRole("alert");
    expect(failed).toHaveTextContent("The timeline did not load");
    expect(failed).toHaveTextContent("Status 404");
    expect(failed).toHaveTextContent("The archive has no index.");

    await userEvent.click(screen.getByRole("button", { name: "Reload" }));

    expect(
      await screen.findByRole("button", { name: "2024-03 · 2" }),
    ).toBeVisible();
  });

  // id: ADR-0014
  it("shows the page in German", async () => {
    window.localStorage.setItem("corpus.language", "de");
    server(timelineBy(() => LATEST));

    render(<TimelinePage language="de" />);

    expect(
      await screen.findByRole("heading", { name: "Zeitleiste" }),
    ).toBeVisible();
  });

  // id: ADR-2026-12-13-r22
  it("calls only apiBase plus a path under /api", async () => {
    const base = "/api/subsystems/emailtodisk";
    const answers = server(
      {
        "POST /api/timeline": () => LATEST,
        "GET /api/lookups": () => KINDS,
      },
      base,
    );

    renderPage(base);
    await screen.findByRole("button", { name: "2024-03 · 2" });

    const urls = (vi.mocked(fetch).mock.calls as [RequestInfo][]).map((call) =>
      String(call[0]),
    );
    // The filter bar reads the groups and the people for its fields.
    expect(urls.sort()).toEqual([
      `${base}/api/groups`,
      `${base}/api/lookups`,
      `${base}/api/people`,
      `${base}/api/timeline`,
    ]);
    expect(answers.calls.map((call) => call.path).sort()).toEqual([
      "/api/groups",
      "/api/lookups",
      "/api/people",
      "/api/timeline",
    ]);
  });
});
