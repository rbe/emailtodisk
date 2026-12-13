// A fake server and one unit for the tests of the unit page. No real data.
import { render } from "@testing-library/react";
import { vi } from "vitest";
import type { UnitDetail, UnitEvent } from "../api";
import { ApiBase } from "../apiBase";
import { UnitPage } from "./UnitPage";

export const PATH = "2024-03-04_0900_a_2001";
export const UNIT_URL = `/api/unit?path=${encodeURIComponent(PATH)}`;

export const KINDS = {
  event_kinds: [
    { value: "request", label: "request" },
    { value: "payment", label: "payment" },
    { value: "statement", label: "statement" },
  ],
};

const EVENT_DEFAULTS = {
  precision: "day",
  subtype: "",
  actors: [],
  amount: null,
  currency: "",
  payment_direction: "unstated",
  payment_state: "unstated",
  decision_outcome: "unstated",
  review: "",
  review_was: {},
};

export const REQUEST: UnitEvent = {
  ...EVENT_DEFAULTS,
  ordinal: 0,
  date: "2024-03-04",
  kind: "request",
  description: "Anna Example asks for the key",
  source: { file: "body.md", quote: "please send the key" },
  roles: {
    speaker: [{ person: "Anna Example", evidence: "header", resolved: true }],
    addressee: [{ person: "Bob Example", evidence: "header", resolved: true }],
  },
  location: "found",
  said_at_shown: "2024-03-04 09:00",
  said_at_evidence: "header",
  copy_of: "2024-03-01_0800_a_2000#3",
  span_kind: "quoted",
};

export const PAYMENT: UnitEvent = {
  ...EVENT_DEFAULTS,
  ordinal: 1,
  date: "2024-03-05",
  kind: "payment",
  description: "Bob Example pays the invoice",
  amount: 250,
  currency: "EUR",
  review: "hidden",
  source: { file: "body.md", quote: "paid" },
};

export function unitOf(more: Partial<UnitDetail> = {}): UnitDetail {
  return {
    path: PATH,
    date: "2024-03-04T09:00:00",
    date_shown: "2024-03-04 09:00 (sent 2024-03-04 08:00:00 +00:00)",
    subject: "The key",
    source_kind: "mail",
    register: "correspondence",
    gist: "Anna asks Bob for the key.",
    events: [REQUEST, PAYMENT],
    action_items: [
      {
        ordinal: 0,
        description: "Send the key",
        owner: "Anna Example",
        due: "2024-03-10",
        review: "",
        review_was: {},
        source: { file: "body.md", quote: "please send the key" },
      },
    ],
    corrections: [],
    participants: [
      { name: "Anna Example", address: "anna@example.test", role: "from" },
      { name: "Bob Example", address: "bob@example.test", role: "to" },
    ],
    body: "Please send the key.",
    summary: "A short summary.",
    excerpt_truncated: false,
    excerpt_chars: 20,
    excerpt_cap: 8000,
    excerpt_path: `${PATH}/body.md`,
    thread_mates: [],
    files: [
      {
        filename: "body.md",
        role: "body",
        kind: "body",
        path: `${PATH}/body.md`,
      },
    ],
    roles_note: "",
    ...more,
  };
}

export interface Call {
  method: string;
  path: string;
  body: Record<string, unknown>;
}

type Handler = (body: Record<string, unknown>) => Response | object;

export function json(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), { status });
}

// A server that answers by method and path, whatever the order of requests.
export function server(handlers: Record<string, Handler>, base = "") {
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
    to(method: string, path: string) {
      return calls.filter(
        (call) => call.method === method && call.path === path,
      );
    },
  };
}

// The routes that every unit page asks for.
export function unitRoutes(unit: UnitDetail | (() => UnitDetail)) {
  return {
    [`GET ${UNIT_URL}`]: () => (typeof unit === "function" ? unit() : unit),
    "GET /api/lookups": () => KINDS,
  };
}

export function openUnit(path: string = PATH) {
  window.history.pushState({}, "", `/unit?path=${encodeURIComponent(path)}`);
}

export function renderPage(base = "", language: "en" | "de" = "en") {
  return render(
    <ApiBase.Provider value={base}>
      <UnitPage language={language} />
    </ApiBase.Provider>,
  );
}
