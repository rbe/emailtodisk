// id: ADR-0014 ADR-2027-01-01-n4s
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type {
  PersonEntry,
  QueryAnswer,
  QueryRecord,
  QueryUnit,
  SavedQueries,
} from "../api";
import { ApiBase } from "../apiBase";
import type { Language } from "../language";
import { QueryPage } from "./QueryPage";

const ANNA = {
  person: "Anna Example",
  evidence: "header",
  resolved: true,
};

const ASKS: QueryRecord = {
  kind: "request",
  ordinal: 1,
  date: "2024-03-04",
  description: "Anna Example asks for the key",
  verified: true,
  quote: "please send the key",
  roles: { speaker: [ANNA], addressee: [{ ...ANNA, person: "Bob Example" }] },
  location: "found",
  said_at_shown: "2024-03-04 09:00",
};

const PAYS: QueryRecord = {
  kind: "payment",
  ordinal: 2,
  description: "Bob Example pays the invoice",
  verified: false,
  review: "amended",
  review_was: { kind: "statement" },
  from_hand_corrected_text: true,
};

const MAIL: QueryUnit = {
  path: "2024-03-04_0900_a_2001",
  date: "2024-03-04T09:00:00",
  date_shown: "2024-03-04 09:00:00 (sent 2024-03-04 10:00:00 +01:00)",
  subject: "The key",
  source_kind: "mail",
  gist: "Anna Example asks for the key",
  records: [ASKS, PAYS],
  passages: [
    {
      file: "body.md",
      snippet: "please send the key",
      roles: { speaker: [ANNA] },
      from_transcript: true,
      suspect: true,
    },
  ],
};

const CHAT: QueryUnit = {
  path: "2024-03-05_1000_chat_2002",
  date: "2024-03-05",
  subject: "",
  conversation: "Family",
  source_kind: "chat",
  gist: "Plans for the weekend",
  records: [],
  passages: [],
};

function answerOf(units: QueryUnit[], more: Partial<QueryAnswer> = {}) {
  const records = units.reduce((n, unit) => n + (unit.records ?? []).length, 0);
  return {
    matched_units: units.length,
    shown_units: units.length,
    matched_records: records,
    offset: 0,
    limit: 25,
    notes: [],
    quoted_copies_hidden: 0,
    units,
    ...more,
  } satisfies QueryAnswer;
}

const PEOPLE: PersonEntry[] = [
  {
    kind: "person",
    status: "kept",
    name: "Anna Example",
    aliases: ["anna@example.invalid"],
    address: "anna@example.invalid",
  },
  {
    kind: "person",
    status: "stub",
    name: "Bob Example",
    aliases: [],
    address: "",
  },
  {
    kind: "review",
    status: "review",
    name: "Carol Review",
    aliases: [],
    address: "",
  },
];

const LOOKUPS = {
  event_kinds: [
    { value: "request", label: "request" },
    { value: "payment", label: "payment" },
  ],
  source_kinds: [
    { value: "mail", label: "mail" },
    { value: "chat", label: "chat" },
  ],
  registers: [
    { value: "correspondence", label: "correspondence" },
    { value: "knowledge", label: "knowledge" },
  ],
};

const NO_SAVED: SavedQueries = { names: [], queries: {} };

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
  const all: Record<string, Handler> = {
    "POST /api/query": () => answerOf([MAIL, CHAT]),
    "GET /api/lookups": () => LOOKUPS,
    "GET /api/people": () => ({ directory: PEOPLE }),
    "GET /api/queries": () => NO_SAVED,
    ...handlers,
  };
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn<typeof fetch>(async (input, init) => {
      const path = String(input).slice(base.length);
      const method = init?.method ?? "GET";
      const body = init?.body
        ? (JSON.parse(String(init.body)) as Record<string, unknown>)
        : {};
      calls.push({ method, path, body });
      const handler = all[`${method} ${path}`];
      if (!handler) return json(404, { error: `No route ${method} ${path}` });
      const answer = handler(body);
      return answer instanceof Response ? answer : json(200, answer);
    }),
  );
  return {
    calls,
    queries() {
      return calls.filter((call) => call.path === "/api/query");
    },
    last() {
      return this.queries().at(-1)!.body;
    },
  };
}

function renderPage(base = "", language: Language = "en") {
  return render(
    <ApiBase.Provider value={base}>
      <QueryPage language={language} />
    </ApiBase.Provider>,
  );
}

async function run(serverState: ReturnType<typeof server>) {
  const before = serverState.queries().length;
  await userEvent.click(screen.getByRole("button", { name: "Run" }));
  await waitFor(() =>
    expect(serverState.queries().length).toBeGreaterThan(before),
  );
}

async function openDetails(name: string) {
  await userEvent.click(screen.getByText(name, { selector: "summary" }));
}

beforeEach(() => {
  window.localStorage.setItem("corpus.language", "en");
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("the query page: the first answer", () => {
  it("asks the documents with no filter and shows the units", async () => {
    const api = server({});

    renderPage();

    expect(
      await screen.findByText("2 units · 2 on this page (1–2)"),
    ).toBeVisible();
    expect(api.queries()[0]!.body).toEqual({
      limit: 25,
      offset: 0,
      registers: ["correspondence"],
    });
    expect(screen.getByRole("heading", { name: "The key" })).toBeVisible();
    expect(screen.getByRole("heading", { name: "Family" })).toBeVisible();
    expect(
      screen.getByText("2024-03-04 09:00 (sent 2024-03-04 10:00:00 +01:00)"),
    ).toBeVisible();
    expect(screen.getByText("Plans for the weekend")).toBeVisible();
  });

  it("shows the passage that matched, who said it, and where its text comes from", async () => {
    server({});

    renderPage();

    await screen.findByRole("heading", { name: "The key" });
    expect(screen.getByText("body.md")).toBeVisible();
    expect(screen.getByText("from a transcript")).toBeVisible();
    expect(screen.getByText("possibly not speech")).toBeVisible();
    expect(
      screen.getByText("Anna Example", { selector: ".party" }),
    ).toBeVisible();
  });

  it("says when a passage matched only inside a longer word, and when it may be from a transcript", async () => {
    const passage = {
      file: "voices.zip.md",
      snippet: "die Mietzahlung",
      inside_a_longer_word: true,
      may_be_transcript: true,
    };
    server({
      "POST /api/query": () => answerOf([{ ...MAIL, passages: [passage] }]),
    });

    renderPage();

    expect(await screen.findByText("inside a longer word")).toBeVisible();
    expect(screen.getByText("may be from a transcript")).toBeVisible();
    expect(screen.queryByText("from a transcript")).toBeNull();
  });

  it("lists the records of a unit only when the question asks for records", async () => {
    server({});

    renderPage();

    await screen.findByRole("heading", { name: "The key" });
    expect(screen.queryByText(/Bob Example pays/)).not.toBeInTheDocument();
  });

  it("names a unit without a subject by its conversation, its people, or its kind", async () => {
    const people = {
      participants: [
        { name: "Anna Example" },
        { address: "bob@example.invalid" },
        { name: "Carol Example" },
        { name: "Dan Example" },
      ],
    };
    server({
      "POST /api/query": () =>
        answerOf([
          { ...CHAT, path: "a", conversation: "", ...people },
          { ...CHAT, path: "b", conversation: "", participants: [] },
          { path: "c", source_kind: "document" },
          { path: "d", source_kind: "webpage" },
          { path: "e", source_kind: "mail" },
          { path: "f", source_kind: "audio" },
        ]),
    });

    renderPage();

    expect(
      await screen.findByRole("heading", {
        name: "Anna Example, bob@example.invalid, Carol Example",
      }),
    ).toBeVisible();
    for (const name of ["Chat", "Document", "Web page", "Mail", "Message"]) {
      expect(screen.getByRole("heading", { name })).toBeVisible();
    }
    expect(screen.getByText("audio")).toBeVisible();
    expect(screen.getByText("web page")).toBeVisible();
  });

  it("shows the notes of the server after the count", async () => {
    server({
      "POST /api/query": () =>
        answerOf([MAIL], { notes: ["The index is older.", ""] }),
    });

    renderPage();

    expect(
      await screen.findByText(
        "1 units · 1 on this page (1–1) - The index is older.",
      ),
    ).toBeVisible();
  });

  it("falls back to the gist, then to a record, for the blurb of a unit", async () => {
    server({
      "POST /api/query": () =>
        answerOf([
          { path: "a", source_kind: "chat", subject: "A", records: [ASKS] },
          { path: "b", source_kind: "chat", subject: "B" },
        ]),
    });

    renderPage();

    await screen.findByRole("heading", { name: "A" });
    expect(screen.getByText("Anna Example asks for the key")).toBeVisible();
  });

  it("shows the empty state and the count 0 when nothing matches", async () => {
    server({ "POST /api/query": () => answerOf([]) });

    renderPage();

    expect(await screen.findByText("0 units")).toBeVisible();
    expect(screen.getByText("No hits.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Next page" })).toBeNull();
  });

  it("shows how many quoted copies the answer left out", async () => {
    server({
      "POST /api/query": () => answerOf([MAIL], { quoted_copies_hidden: 3 }),
    });

    renderPage();

    expect(await screen.findByText("3 hidden")).toBeVisible();
  });
});

describe("the query page: links to the unit", () => {
  it("links each hit to the page of the unit with a relative href", async () => {
    server({});

    renderPage();

    const link = await screen.findByRole("link", { name: "The key" });
    expect(link).toHaveAttribute(
      "href",
      `unit?path=${encodeURIComponent(MAIL.path)}`,
    );
    expect(screen.getByRole("link", { name: "Family" })).toBeVisible();
  });

  it("links the same relative href inside OrgMe and keeps the path as a text", async () => {
    const api = server({}, "/orgme/api/emailtodisk");

    renderPage("/orgme/api/emailtodisk");

    const link = await screen.findByRole("link", { name: "The key" });
    expect(link).toHaveAttribute(
      "href",
      `unit?path=${encodeURIComponent(MAIL.path)}`,
    );
    expect(screen.getByText(MAIL.path)).toBeVisible();
    expect(api.calls.every((call) => call.path.startsWith("/api/"))).toBe(true);
  });
});

describe("the query page: the three grains", () => {
  it("asks the records and shows each one with who said it and what review did", async () => {
    const api = server({
      "POST /api/query": (body) =>
        body.registers
          ? answerOf([MAIL, CHAT])
          : answerOf([MAIL], { matched_units: 1 }),
    });
    renderPage();
    await screen.findByRole("heading", { name: "The key" });

    await userEvent.click(screen.getByRole("button", { name: "Records" }));

    expect(
      await screen.findByText("2 records · 1 units on this page (1–1)"),
    ).toBeVisible();
    expect(api.last().registers).toBeUndefined();
    expect(screen.getByRole("button", { name: "Records" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.getByRole("button", { name: "Documents" })).toHaveAttribute(
      "aria-pressed",
      "false",
    );
    expect(
      screen.getByRole("heading", { name: "Anna Example asks for the key" }),
    ).toBeVisible();
    expect(
      screen.getByRole("heading", { name: "~ Bob Example pays the invoice" }),
    ).toBeVisible();
    expect(screen.getByText("amended by review")).toBeVisible();
    expect(screen.getByText("was: kind statement")).toBeVisible();
    expect(screen.getByText("from hand-corrected text")).toBeVisible();
    expect(screen.queryByText(/please send the key/)).toBeNull();
  });

  it("shows the quote of a record when the question asks who said it", async () => {
    server({
      "POST /api/query": () =>
        answerOf([MAIL], {
          role_coverage: {
            said_by: {
              records: 2,
              resolved: 1,
              unknown: 1,
              unresolved: 0,
              ambiguous: 0,
              shared: 0,
            },
          },
        }),
    });
    renderPage();
    await screen.findByRole("heading", { name: "The key" });

    await userEvent.click(screen.getByRole("button", { name: "Records" }));

    expect(await screen.findByText("“please send the key”")).toBeVisible();
    expect(
      screen.getByText(
        "Said by: 1 of 2 record(s) in scope name a resolved person as speaker or signer. The others match no one: 1 unknown (nothing states one), 0 unresolved, 0 ambiguous, 0 naming an organisation or role.",
      ),
    ).toBeVisible();
  });

  it("shows an empty state for the records when the page holds none", async () => {
    server({ "POST /api/query": () => answerOf([CHAT]) });
    renderPage();
    await screen.findByRole("heading", { name: "Family" });

    await userEvent.click(screen.getByRole("button", { name: "Records" }));

    expect(await screen.findByText("No records on this page.")).toBeVisible();
    expect(
      screen.getByText("0 records · 1 units on this page (1–1)"),
    ).toBeVisible();
  });

  it("asks the register knowledge for the grain Knowledge", async () => {
    const api = server({});
    renderPage();
    await screen.findByRole("heading", { name: "The key" });

    await userEvent.click(screen.getByRole("button", { name: "Knowledge" }));

    await waitFor(() => expect(api.last().registers).toEqual(["knowledge"]));
  });

  it("lists the units that carry a record when the question is about records", async () => {
    server({
      "POST /api/query": () => answerOf([MAIL], { said_at_unknown: 0 }),
    });

    renderPage();

    expect(
      await screen.findByText("Bob Example pays the invoice", { exact: false }),
    ).toBeVisible();
    expect(screen.getByText("request", { selector: ".kind" })).toBeVisible();
  });
});

describe("the query page: obligations and refusals", () => {
  const OWED: QueryRecord = {
    kind: "request",
    ordinal: 3,
    description: "Send the key",
    verified: false,
    uncertain_because: "The thread graph is incomplete.",
    overdue: true,
    owner_side: "payer",
    possibly_answered: true,
    candidates: [
      {
        record: "u2#0",
        kind: "other",
        subtype: "promise",
        description: "I will   send it",
        detail: "same thread",
      },
    ],
    notes: [{ note: "Called back", on: "2024-03-06", medium: "phone" }],
  };

  const ASKED: QueryAnswer = answerOf([{ ...MAIL, records: [OWED] }], {
    minimum_grade: "verified",
    overdue: { as_of: "2024-12-31", total: 1 },
    uncertain: 1,
    uses_mentions: true,
    people_coverage: {
      mentions: 5,
      resolved: 3,
      ambiguous: 1,
      shared: 0,
      unresolved: 1,
    },
    says_attached: { units_with_a_recorded_list: 4, findings: 1, unknown: 2 },
    refused: {
      total: 2,
      obligations: [
        {
          path: "u3",
          record: {
            kind: "request",
            description: "Pay the bill",
            closed_by: {
              derivation: "reply-edge",
              record: "u4#0",
              kind: "statement",
              description: "No, I will not.",
            },
          },
        },
        {
          path: "u5",
          record: {
            kind: "request",
            description: "Return the book",
            verified: false,
            closed_by: {
              note: { note: "Phoned", on: "2024-06-01" },
            },
          },
        },
      ],
    },
  });

  it("lists the marks, the candidates, and the notes under an obligation", async () => {
    server({ "POST /api/query": () => ASKED });

    renderPage();

    expect(
      await screen.findByText(
        "uncertain · overdue · you owe · possibly answered",
      ),
    ).toBeVisible();
    expect(
      screen.getByText(
        'candidate, not adjudicated: u2#0 promise "I will send it" (same thread)',
      ),
    ).toBeVisible();
    expect(
      screen.getByText(
        "note (2024-03-06, phone): “Called back” - outcome not stated",
      ),
    ).toBeVisible();
    expect(screen.getByText("The thread graph is incomplete.")).toBeVisible();
  });

  it("says in sentences what the answer could not see", async () => {
    server({ "POST /api/query": () => ASKED });

    renderPage();

    await screen.findByText(
      "uncertain · overdue · you owe · possibly answered",
    );
    const list = screen.getByRole("list", {
      name: "What the answer could not see",
    });
    const lines = within(list)
      .getAllByRole("listitem")
      .map((item) => item.textContent);
    expect(lines).toEqual([
      "Asked at grade verified: an obligation resting on a weaker quote is not listed (choose a lower grade to include it).",
      "Of 4 unit(s) that recorded an attachments list, 1 unit(s) claim a file that the list does not hold (2 more recorded no list and cannot say).",
      "Of those, already past their own date as of 2024-12-31: 1",
      "1 marked uncertain because the thread graph is incomplete.",
      "~ marks a record whose quote did not verify. Tick verified only to leave them out.",
      "People: 3 of 5 name mentions resolved; 1 ambiguous, 0 naming an organisation or role, 1 unresolved and unreachable by this query.",
    ]);
  });

  it("shows the obligations that a refusal closed, apart from the list, with what refused them", async () => {
    server({ "POST /api/query": () => ASKED });

    renderPage();

    const section = (
      await screen.findByRole("heading", {
        name: "Refused: closed by a refusal, not answered: 2 obligation(s)",
      })
    ).closest("section")!;
    expect(
      within(section).getByText(
        'refused in a reply: u4#0 statement "No, I will not."',
      ),
    ).toBeVisible();
    expect(
      within(section).getByText(
        "refused in an off-channel note (2024-06-01): “Phoned”",
      ),
    ).toBeVisible();
    expect(
      within(section).getByRole("heading", { name: "~ Return the book" }),
    ).toBeVisible();
    expect(within(section).getByRole("link", { name: "u3" })).toBeVisible();
  });

  it("names the other refusals by their derivation", async () => {
    const closed = (derivation: string) => ({
      path: derivation,
      record: {
        kind: "request",
        description: derivation,
        closed_by: { derivation },
      },
    });
    server({
      "POST /api/query": () =>
        answerOf([], {
          minimum_grade: "unsupported",
          refused: {
            obligations: [closed("model"), closed("guess")],
          },
        }),
    });

    renderPage();

    expect(await screen.findByText("refused, relate judged")).toBeVisible();
    expect(screen.getByText("refused (guess)")).toBeVisible();
    expect(
      screen.getByText(
        "Refused: closed by a refusal, not answered: 2 obligation(s)",
      ),
    ).toBeVisible();
    expect(
      screen.getByText("Nothing matched at grade unsupported."),
    ).toBeVisible();
    expect(
      screen.getByText(/Nothing here means nothing at this grade/),
    ).toBeVisible();
  });

  it("says that an attachments question found nothing, and lists the answer for the grade unsupported", async () => {
    server({
      "POST /api/query": () => answerOf([], { says_attached: { findings: 0 } }),
    });
    renderPage();
    expect(
      await screen.findByText(/Nothing here means no unit that recorded/),
    ).toBeVisible();
  });

  it("states the grade unsupported without the warning about a weaker quote", async () => {
    server({
      "POST /api/query": () =>
        answerOf([MAIL], { minimum_grade: "unsupported" }),
    });
    renderPage();
    expect(
      await screen.findByText(
        "Asked at grade unsupported: every obligation is listed, whatever its quote.",
      ),
    ).toBeVisible();
  });
});

describe("the query page: the form", () => {
  it("builds the question from the person, the roles, the names, and the filters", async () => {
    const api = server({});
    renderPage();
    await screen.findByRole("heading", { name: "The key" });

    await userEvent.type(screen.getByLabelText("Text"), "key");
    await userEvent.type(screen.getByLabelText("Search people"), "anna@");
    await userEvent.click(screen.getByRole("button", { name: /Anna Example/ }));
    expect(screen.getByText("Selected: Anna Example")).toBeVisible();
    await userEvent.click(screen.getByLabelText("mentioned"));
    await userEvent.click(screen.getByLabelText("sender"));
    await userEvent.type(screen.getByLabelText("Said by"), "Schmidt, Anna; bo");
    await userEvent.click(screen.getByRole("button", { name: /Bob Example/ }));
    expect(screen.getByLabelText("Said by")).toHaveValue(
      "Schmidt, Anna; Bob Example",
    );
    await userEvent.type(screen.getByLabelText("Said to"), "Carol");
    expect(screen.queryByRole("button", { name: /Carol Review/ })).toBeNull();
    await userEvent.type(screen.getByLabelText("About"), "Dan");
    await userEvent.type(screen.getByLabelText("Said since"), "2024-03-05T14");
    await userEvent.type(screen.getByLabelText("Records dated until"), "2024");
    await userEvent.click(screen.getByLabelText("show quoted copies"));
    await openDetails("Kind, source, register");
    await userEvent.click(screen.getByLabelText("request"));
    await userEvent.click(screen.getByLabelText("chat"));
    await userEvent.click(screen.getByLabelText("unresolved people"));
    await userEvent.click(screen.getByLabelText("says attached"));
    await userEvent.click(screen.getByLabelText("verified only"));

    await run(api);

    expect(api.last()).toEqual({
      limit: 25,
      offset: 0,
      text: "key",
      sender: "Anna Example",
      until: "2024",
      said_since: "2024-03-05T14",
      said_by: ["Schmidt, Anna", "Bob Example"],
      said_to: ["Carol"],
      about: ["Dan"],
      with_quoted_copies: true,
      kinds: ["request"],
      unresolved_people: true,
      says_attached: true,
      verified_only: true,
      source_kinds: ["chat"],
      registers: ["correspondence"],
    });
  });

  it("clears the person and puts the role back to mentioned", async () => {
    const api = server({});
    renderPage();
    await screen.findByRole("heading", { name: "The key" });
    await userEvent.type(screen.getByLabelText("Search people"), "bob");
    await userEvent.click(screen.getByRole("button", { name: /Bob Example/ }));
    await userEvent.click(screen.getByLabelText("recipient"));

    await userEvent.click(screen.getByRole("button", { name: "Clear person" }));

    expect(screen.getByText("No person selected.")).toBeVisible();
    expect(screen.getByLabelText("recipient")).not.toBeChecked();
    expect(screen.getByLabelText("mentioned")).toBeChecked();
    await run(api);
    expect(api.last().person).toBeUndefined();
  });

  it("tells the reader when no person matches, and offers no suggestion for a complete name", async () => {
    server({});
    renderPage();
    await screen.findByRole("heading", { name: "The key" });

    await userEvent.type(screen.getByLabelText("Search people"), "zzz");
    expect(screen.getByText("Nothing matches.")).toBeVisible();
    await userEvent.type(screen.getByLabelText("About"), "Bob Example");

    expect(screen.queryByRole("button", { name: /Bob Example/ })).toBeNull();
  });

  it("closes the suggestions with the key Escape", async () => {
    server({});
    renderPage();
    await screen.findByRole("heading", { name: "The key" });
    await userEvent.type(screen.getByLabelText("Said by"), "ann");
    expect(screen.getByRole("button", { name: /Anna Example/ })).toBeVisible();

    await userEvent.keyboard("{Escape}");

    expect(screen.queryByRole("button", { name: /Anna Example/ })).toBeNull();
  });

  it("closes the suggestions when the focus leaves the field", async () => {
    server({});
    renderPage();
    await screen.findByRole("heading", { name: "The key" });
    await userEvent.type(screen.getByLabelText("Said by"), "ann");

    await userEvent.click(screen.getByLabelText("About"));

    expect(screen.queryByRole("button", { name: /Anna Example/ })).toBeNull();
  });

  it("offers the kinds, sources, and registers of the server and no list of its own", async () => {
    server({ "GET /api/lookups": () => ({ event_kinds: [] }) });
    renderPage();
    await screen.findByRole("heading", { name: "The key" });

    await openDetails("Kind, source, register");

    expect(screen.queryByLabelText("request")).toBeNull();
    expect(screen.queryByLabelText("mail")).toBeNull();
    expect(screen.queryByText("Kind")).toBeNull();
  });

  it("offers the registers only for the grain Records", async () => {
    server({});
    renderPage();
    await screen.findByRole("heading", { name: "The key" });
    expect(screen.queryByLabelText("knowledge")).toBeNull();

    await userEvent.click(screen.getByRole("button", { name: "Records" }));

    expect(await screen.findByLabelText("knowledge")).toBeInTheDocument();
    expect(screen.getByText("Register")).toBeInTheDocument();
  });

  it("sends the ticked registers for the grain Records", async () => {
    const api = server({});
    renderPage();
    await screen.findByRole("heading", { name: "The key" });
    await userEvent.click(screen.getByRole("button", { name: "Records" }));
    await waitFor(() => expect(api.queries()).toHaveLength(2));

    await userEvent.click(screen.getByLabelText("knowledge"));
    await run(api);

    expect(api.last().registers).toEqual(["knowledge"]);
  });

  it("sends the grade and the day of unanswered", async () => {
    const api = server({});
    renderPage();
    await screen.findByRole("heading", { name: "The key" });
    expect(screen.queryByLabelText("Grade")).toBeNull();

    await userEvent.click(screen.getByLabelText("unanswered"));
    await userEvent.selectOptions(screen.getByLabelText("Grade"), "near_miss");
    await userEvent.type(screen.getByLabelText("As of"), "2024-12-31");
    await run(api);

    expect(api.last()).toMatchObject({
      unanswered: true,
      grade: "near_miss",
      as_of: "2024-12-31",
    });
  });

  it("refuses an unreadable date, marks the field, and asks nothing", async () => {
    const api = server({});
    renderPage();
    await screen.findByRole("heading", { name: "The key" });
    const since = screen.getByLabelText("Records dated since");

    await userEvent.type(since, "05.03.2024");
    await userEvent.click(screen.getByRole("button", { name: "Run" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Records dated since: “05.03.2024” is not a date this archive reads.",
    );
    expect(since).toHaveAttribute("aria-invalid", "true");
    expect(since).toHaveFocus();
    expect(api.queries()).toHaveLength(1);
    await userEvent.clear(since);
    await run(api);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(since).not.toHaveAttribute("aria-invalid");
  });

  it("refuses an unreadable day of unanswered", async () => {
    const api = server({});
    renderPage();
    await screen.findByRole("heading", { name: "The key" });

    await userEvent.click(screen.getByLabelText("unanswered"));
    await userEvent.type(screen.getByLabelText("As of"), "soon");
    await userEvent.click(screen.getByRole("button", { name: "Run" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "As of: “soon” is not a date this archive reads.",
    );
    expect(screen.getByLabelText("As of")).toHaveAttribute(
      "aria-invalid",
      "true",
    );
    expect(api.queries()).toHaveLength(1);
  });

  it("asks when the reader presses Enter in the text field", async () => {
    const api = server({});
    renderPage();
    await screen.findByRole("heading", { name: "The key" });

    await userEvent.type(screen.getByLabelText("Text"), "key{Enter}");

    await waitFor(() => expect(api.last().text).toBe("key"));
  });
});

describe("the query page: pages of 25", () => {
  function paged(total: number) {
    return (body: Record<string, unknown>) => {
      const offset = Number(body.offset);
      const left = Math.max(0, Math.min(25, total - offset));
      const units = Array.from({ length: left }, (_, position) => ({
        path: `unit-${offset + position}`,
        source_kind: "mail",
        subject: `Subject ${offset + position}`,
      }));
      return answerOf(units, { matched_units: total, offset });
    };
  }

  it("asks the next and the previous page by 25", async () => {
    const api = server({ "POST /api/query": paged(60) });
    renderPage();
    expect(
      await screen.findByText("60 units · 25 on this page (1–25)"),
    ).toBeVisible();
    const previous = screen.getByRole("button", { name: "Previous page" });
    expect(previous).toBeDisabled();

    await userEvent.click(screen.getByRole("button", { name: "Next page" }));
    expect(
      await screen.findByText("60 units · 25 on this page (26–50)"),
    ).toBeVisible();
    expect(api.last().offset).toBe(25);

    await userEvent.click(screen.getByRole("button", { name: "Next page" }));
    expect(
      await screen.findByText("60 units · 10 on this page (51–60)"),
    ).toBeVisible();
    expect(api.last().offset).toBe(50);
    expect(screen.getByRole("button", { name: "Next page" })).toBeDisabled();

    await userEvent.click(
      screen.getByRole("button", { name: "Previous page" }),
    );
    await screen.findByText("60 units · 25 on this page (26–50)");
    expect(api.last().offset).toBe(25);
  });

  it("goes back to the first page when the reader asks again", async () => {
    const api = server({ "POST /api/query": paged(60) });
    renderPage();
    await screen.findByText("60 units · 25 on this page (1–25)");
    await userEvent.click(screen.getByRole("button", { name: "Next page" }));
    await screen.findByText("60 units · 25 on this page (26–50)");

    await run(api);

    expect(api.last().offset).toBe(0);
    await userEvent.click(screen.getByRole("button", { name: "Next page" }));
    await screen.findByText("60 units · 25 on this page (26–50)");
    await userEvent.click(screen.getByRole("button", { name: "Knowledge" }));
    await waitFor(() => expect(api.last().offset).toBe(0));
  });

  it("shows no pager for one page", async () => {
    server({ "POST /api/query": paged(10) });
    renderPage();
    await screen.findByText("10 units · 10 on this page (1–10)");
    expect(screen.queryByRole("button", { name: "Next page" })).toBeNull();
  });
});

describe("the query page: a query that failed", () => {
  it("shows the status, the message, and a control that asks again", async () => {
    let failing = true;
    const api = server({
      "POST /api/query": () =>
        failing
          ? json(500, { error: "The index is broken." })
          : answerOf([MAIL]),
    });
    renderPage();

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The query did not run");
    expect(alert).toHaveTextContent("Status 500");
    expect(alert).toHaveTextContent("The index is broken.");
    failing = false;
    await userEvent.click(screen.getByRole("button", { name: "Reload" }));

    expect(
      await screen.findByRole("heading", { name: "The key" }),
    ).toBeVisible();
    expect(api.queries()).toHaveLength(2);
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("says that the server did not answer", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn<typeof fetch>(async () => {
        throw new TypeError("offline");
      }),
    );

    renderPage();

    expect(await screen.findByText("The server did not answer.")).toBeVisible();
  });

  it("keeps the form while the answer is an error", async () => {
    server({
      "POST /api/query": (body) =>
        body.text ? json(404, { error: "No index." }) : answerOf([MAIL]),
    });
    renderPage();
    await screen.findByRole("heading", { name: "The key" });

    await userEvent.type(screen.getByLabelText("Text"), "key{Enter}");

    expect(await screen.findByText("No index.")).toBeVisible();
    expect(screen.getByLabelText("Text")).toHaveValue("key");
  });
});

describe("the saved queries", () => {
  const SAVED: SavedQueries = {
    names: ["payments", "rent"],
    queries: {
      payments: {
        text: "pay",
        person: ["Bob Example"],
        registers: ["knowledge"],
      },
      rent: { text: "rent", kinds: ["payment"] },
    },
  };

  it("puts a saved query in the form and asks it", async () => {
    const api = server({ "GET /api/queries": () => SAVED });
    renderPage();
    await screen.findByRole("heading", { name: "The key" });
    await openDetails("Saved queries");
    await waitFor(() =>
      expect(screen.getByRole("option", { name: "payments" })).toBeVisible(),
    );

    await userEvent.click(screen.getByRole("button", { name: "Load" }));

    await waitFor(() => expect(api.queries()).toHaveLength(2));
    expect(api.last()).toMatchObject({
      text: "pay",
      person: "Bob Example",
      registers: ["knowledge"],
      offset: 0,
    });
    expect(screen.getByLabelText("Text")).toHaveValue("pay");
    expect(screen.getByText("Selected: Bob Example")).toBeVisible();
    expect(screen.getByRole("button", { name: "Knowledge" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });

  it("loads the saved query that the reader picked", async () => {
    const api = server({ "GET /api/queries": () => SAVED });
    renderPage();
    await screen.findByRole("heading", { name: "The key" });
    await waitFor(() =>
      expect(screen.getByRole("option", { name: "rent" })).toBeInTheDocument(),
    );

    await userEvent.selectOptions(screen.getByLabelText("Saved"), "rent");
    await userEvent.click(screen.getByRole("button", { name: "Load" }));

    await waitFor(() => expect(api.queries()).toHaveLength(2));
    expect(api.last()).toMatchObject({ text: "rent", kinds: ["payment"] });
  });

  it("reads the list again when a saved query is not in the list that it has", async () => {
    let reads = 0;
    const api = server({
      "GET /api/queries": () => {
        reads += 1;
        return reads === 1
          ? { names: ["rent"], queries: {} }
          : { names: ["rent"], queries: SAVED.queries };
      },
    });
    renderPage();
    await screen.findByRole("heading", { name: "The key" });
    await waitFor(() =>
      expect(screen.getByRole("option", { name: "rent" })).toBeInTheDocument(),
    );

    await userEvent.click(screen.getByRole("button", { name: "Load" }));

    await waitFor(() => expect(api.queries()).toHaveLength(2));
    expect(api.last().text).toBe("rent");
  });

  it("shows the refusal when the list cannot be read on loading", async () => {
    let reads = 0;
    server({
      "GET /api/queries": () => {
        reads += 1;
        return reads === 1
          ? { names: ["rent"], queries: {} }
          : json(409, { error: "queries.json is not readable." });
      },
    });
    renderPage();
    await screen.findByRole("heading", { name: "The key" });
    await waitFor(() =>
      expect(screen.getByRole("option", { name: "rent" })).toBeInTheDocument(),
    );

    await userEvent.click(screen.getByRole("button", { name: "Load" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "queries.json is not readable.",
    );
  });

  it("refuses an empty name with a message and saves nothing", async () => {
    const api = server({});
    renderPage();
    await screen.findByRole("heading", { name: "The key" });

    await userEvent.click(screen.getByRole("button", { name: "Add query" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Name the query first.",
    );
    await userEvent.type(screen.getByLabelText("Name of the new query"), "   ");
    await userEvent.click(screen.getByRole("button", { name: "Add query" }));
    expect(
      api.calls.filter((call) => call.path === "/api/query/save"),
    ).toHaveLength(0);
  });

  it("saves the form under the name and reads the list again", async () => {
    let saved: SavedQueries = NO_SAVED;
    const api = server({
      "GET /api/queries": () => saved,
      "POST /api/query/save": (body) => {
        saved = { names: [String(body.name)], queries: { rent: {} } };
        return { name: body.name };
      },
    });
    renderPage();
    await screen.findByRole("heading", { name: "The key" });
    await userEvent.type(screen.getByLabelText("Text"), "rent");
    await openDetails("Saved queries");
    await userEvent.type(
      screen.getByLabelText("Name of the new query"),
      " rent-2024 ",
    );

    await userEvent.click(screen.getByRole("button", { name: "Add query" }));

    expect(
      await screen.findByText("The query is saved as rent-2024."),
    ).toBeVisible();
    const save = api.calls.find((call) => call.path === "/api/query/save")!;
    expect(save.body).toEqual({
      name: "rent-2024",
      text: "rent",
      limit: 25,
      offset: 0,
      registers: ["correspondence"],
    });
    expect(
      await screen.findByRole("option", { name: "rent-2024" }),
    ).toBeInTheDocument();
  });

  it("shows the status and the message when the server refuses the name", async () => {
    server({
      "POST /api/query/save": () =>
        json(400, {
          error: "Name must be lowercase letters, digits and hyphens.",
        }),
    });
    renderPage();
    await screen.findByRole("heading", { name: "The key" });
    await userEvent.type(
      screen.getByLabelText("Name of the new query"),
      "Rent 2024",
    );

    await userEvent.click(screen.getByRole("button", { name: "Add query" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("The server did not save the query");
    expect(alert).toHaveTextContent("Status 400");
    expect(alert).toHaveTextContent("Name must be lowercase letters");
  });

  it("refuses to save a question with an unreadable date", async () => {
    const api = server({});
    renderPage();
    await screen.findByRole("heading", { name: "The key" });
    await userEvent.type(screen.getByLabelText("Records dated since"), "x");
    await userEvent.type(
      screen.getByLabelText("Name of the new query"),
      "rent",
    );

    await userEvent.click(screen.getByRole("button", { name: "Add query" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "“x” is not a date",
    );
    expect(
      api.calls.filter((call) => call.path === "/api/query/save"),
    ).toHaveLength(0);
  });

  it("says that no query is saved, and that the list did not load", async () => {
    server({
      "GET /api/queries": () =>
        json(409, { error: "queries.json is not JSON." }),
    });
    renderPage();
    await screen.findByRole("heading", { name: "The key" });
    await openDetails("Saved queries");

    expect(
      await screen.findByText(/The saved queries did not load\./),
    ).toBeVisible();
    expect(screen.getByText("No query is saved.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Load" })).toBeDisabled();
  });
});

describe("the query page: the group filter", () => {
  const GROUPS = {
    groups: [{ name: "Team" }, { name: "Others" }],
    people: [],
  };

  afterEach(() => {
    window.history.pushState({}, "", "/");
  });

  it("sends neither field when no group is chosen", async () => {
    const api = server({ "GET /api/groups": () => GROUPS });
    renderPage();
    await screen.findByRole("heading", { name: "The key" });

    await run(api);

    expect(api.last()).toEqual({
      limit: 25,
      offset: 0,
      registers: ["correspondence"],
    });
  });

  it("offers the groups of the server and sends the group with the ticked roles", async () => {
    const api = server({ "GET /api/groups": () => GROUPS });
    renderPage();
    await screen.findByRole("heading", { name: "The key" });
    await waitFor(() =>
      expect(screen.getByRole("option", { name: "Team" })).toBeInTheDocument(),
    );

    await userEvent.selectOptions(screen.getByLabelText("Group"), "Team");
    await userEvent.click(screen.getByLabelText("said to a member"));
    await run(api);

    expect(api.last()).toEqual({
      limit: 25,
      offset: 0,
      registers: ["correspondence"],
      group: "Team",
      group_roles: ["said_by", "about"],
    });
  });

  it("keeps one role ticked and reaches each control with the keyboard", async () => {
    server({ "GET /api/groups": () => GROUPS });
    renderPage();
    await screen.findByRole("heading", { name: "The key" });
    await waitFor(() =>
      expect(screen.getByRole("option", { name: "Team" })).toBeInTheDocument(),
    );
    await userEvent.selectOptions(screen.getByLabelText("Group"), "Team");

    await userEvent.click(screen.getByLabelText("said to a member"));
    await userEvent.click(screen.getByLabelText("about a member"));

    expect(screen.getByLabelText("said by a member")).toBeChecked();
    expect(screen.getByLabelText("said by a member")).toBeDisabled();
    expect(screen.getByText("At least one role stays ticked.")).toBeVisible();
    await userEvent.click(screen.getByLabelText("said to a member"));
    expect(screen.getByLabelText("said to a member")).toBeChecked();
    expect(screen.getByLabelText("said by a member")).toBeEnabled();
  });

  it("makes each control of the group filter a focusable form control", async () => {
    server({ "GET /api/groups": () => GROUPS });
    renderPage();
    await screen.findByRole("heading", { name: "The key" });

    const group = screen.getByLabelText("Group");
    group.focus();

    expect(group).toHaveFocus();
    expect(group.tagName).toBe("SELECT");
    expect(screen.getByLabelText("said by a member")).toHaveAttribute(
      "type",
      "checkbox",
    );
  });

  it("shows a note of the server about an unknown group after the count", async () => {
    server({
      "GET /api/groups": () => GROUPS,
      "POST /api/query": (body) =>
        body.group
          ? answerOf([], { notes: ["No group named 'Gone' in people.json."] })
          : answerOf([MAIL]),
    });
    window.history.pushState({}, "", "/?group=Gone");

    renderPage();

    expect(
      await screen.findByText(
        "0 units - No group named 'Gone' in people.json.",
      ),
    ).toBeVisible();
    expect(screen.getByRole("option", { name: "Gone" })).toBeInTheDocument();
  });

  it("asks the group that the address names in the first question", async () => {
    const api = server({ "GET /api/groups": () => GROUPS });
    window.history.pushState({}, "", "/?group=Team");

    renderPage();

    await screen.findByRole("heading", { name: "The key" });
    expect(api.queries()[0]!.body).toEqual({
      limit: 25,
      offset: 0,
      registers: ["correspondence"],
      group: "Team",
      group_roles: ["said_by", "said_to", "about"],
    });
    await waitFor(() =>
      expect(screen.getByLabelText("Group")).toHaveValue("Team"),
    );
  });

  // id: ADR-0014
  it("fills the person field, ticks mentioned, and asks the person that the address names", async () => {
    const api = server({});
    window.history.pushState({}, "", "/?person=Anna%20Beispiel");

    renderPage();

    await screen.findByRole("heading", { name: "The key" });
    expect(api.queries()[0]!.body).toMatchObject({
      person: "Anna Beispiel",
      limit: 25,
    });
    expect(await screen.findByText("Selected: Anna Beispiel")).toBeVisible();
    expect(screen.getByLabelText("mentioned")).toBeChecked();
  });

  it("puts the group of a saved query in the form and saves it again", async () => {
    const api = server({
      "GET /api/groups": () => GROUPS,
      "GET /api/queries": () => ({
        names: ["team"],
        queries: { team: { group: "Team", group_roles: ["about"] } },
      }),
    });
    renderPage();
    await screen.findByRole("heading", { name: "The key" });
    await waitFor(() =>
      expect(screen.getByRole("option", { name: "team" })).toBeInTheDocument(),
    );

    await userEvent.click(screen.getByRole("button", { name: "Load" }));

    await waitFor(() => expect(api.queries()).toHaveLength(2));
    expect(api.last()).toMatchObject({ group: "Team", group_roles: ["about"] });
    expect(screen.getByLabelText("Group")).toHaveValue("Team");
    expect(screen.getByLabelText("about a member")).toBeChecked();
    expect(screen.getByLabelText("said by a member")).not.toBeChecked();
  });

  it("shows the group filter in German", async () => {
    server({ "GET /api/groups": () => GROUPS });

    renderPage("", "de");

    await screen.findByRole("heading", { name: "Suche" });
    expect(screen.getByText("Gruppe von Personen")).toBeVisible();
    expect(screen.getByLabelText("Gruppe")).toBeVisible();
    expect(screen.getByRole("option", { name: "Keine Gruppe" })).toBeVisible();
    expect(screen.getByText("Rollen der Mitglieder")).toBeVisible();
    expect(screen.getByLabelText("von einem Mitglied gesagt")).toBeVisible();
    expect(screen.getByLabelText("zu einem Mitglied gesagt")).toBeVisible();
    expect(screen.getByLabelText("über ein Mitglied")).toBeVisible();
  });
});

describe("the query page in German", () => {
  it("shows the page in German", async () => {
    server({});

    renderPage("", "de");

    expect(
      await screen.findByText("2 Einheiten · 2 auf dieser Seite (1–2)"),
    ).toBeVisible();
    expect(screen.getByRole("heading", { name: "Suche" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Suchen" })).toBeVisible();
    expect(screen.getByRole("button", { name: "Dokumente" })).toBeVisible();
    expect(screen.getByText("E-Mail", { selector: ".kind" })).toBeVisible();
  });

  it("writes the refusal of a date in German", async () => {
    server({});
    renderPage("", "de");
    await screen.findByRole("heading", { name: "Suche" });

    await userEvent.type(
      screen.getByLabelText("Einträge datiert ab"),
      "gestern",
    );
    await userEvent.click(screen.getByRole("button", { name: "Suchen" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Einträge datiert ab: „gestern“ ist kein Datum, das dieses Archiv liest.",
    );
  });
});
