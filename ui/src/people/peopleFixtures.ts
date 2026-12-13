// Invented people for the tests of the page People. No real data.
import type { DirectoryRow, PeopleState } from "../api";
import { type Handler, fakeServer, json } from "../fakeServer";

export const ANNA: DirectoryRow = {
  kind: "person",
  status: "kept",
  name: "Anna Beispiel",
  aliases: ["Anna Beispiel", "anna@example.test", "A. Beispiel"],
  address: "anna@example.test",
  notes: "Colleague from the club",
  mentions: 7,
};

export const BERND: DirectoryRow = {
  kind: "person",
  status: "stub",
  name: "Bernd Muster",
  aliases: ["Bernd Muster"],
  address: "",
  notes: "",
  mentions: 3,
};

export const B_MUSTER: DirectoryRow = {
  kind: "review",
  status: "review",
  name: "B. Muster",
  aliases: [],
  address: "",
  mentions: 2,
};

export const MUSTER_B: DirectoryRow = {
  kind: "review",
  status: "review",
  name: "Muster, B.",
  aliases: [],
  address: "",
  mentions: 1,
};

export const RATHAUS: DirectoryRow = {
  kind: "topic",
  status: "place",
  name: "Rathaus Beispielstadt",
  aliases: ["Rathaus Beispielstadt"],
  address: "",
  notes: "",
  mentions: 1,
};

export const STATUSES = [
  { value: "kept", label: "kept person" },
  { value: "stub", label: "stub (back in the queue)" },
  { value: "ignore", label: "ignore" },
  { value: "review", label: "review (identity question)" },
  { value: "distinct", label: "two different people" },
  { value: "place", label: "place" },
];

export function stateOf(directory: DirectoryRow[]): PeopleState {
  return {
    directory,
    people: directory.filter((row) => row.kind === "person").length,
    review: directory.filter((row) => row.kind === "review").length,
    ignore: directory.filter((row) => row.kind === "ignore").length,
    distinct: 0,
    topics: directory.filter((row) => row.kind === "topic").length,
    queue: 5,
    frequent: 0,
    frequent_at: 10,
    has_index: true,
    queue_items: [],
    people_names: directory.map((row) => row.name),
  };
}

export const UNDO = { keys: { people: { kind: "value" } } };

// A server that holds the directory. A write handler changes it and the
// next GET /api/people shows the change.
export function peopleServer(
  start: DirectoryRow[],
  writes: Record<
    string,
    (
      body: Record<string, unknown>,
      now: DirectoryRow[],
    ) => DirectoryRow[] | Response
  > = {},
) {
  let directory = start;
  const handlers: Record<string, Handler> = {
    "GET /api/people": () => stateOf(directory),
    "GET /api/lookups": () => ({ event_kinds: [], person_statuses: STATUSES }),
  };
  for (const [route, change] of Object.entries(writes)) {
    handlers[`POST /api/people/${route}`] = (body) => {
      const next = change(body, directory);
      if (next instanceof Response) return next;
      directory = next;
      return { reindexed: false, state: stateOf(directory), undo: UNDO };
    };
  }
  return fakeServer(handlers);
}

export { json };
