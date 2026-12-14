// Invented names, addresses on example.test, and a fake server that holds the
// queue, for the tests of the page Queue. No real data.
import type { DirectoryRow, PersonCard, QueueItem } from "../api";
import { type Handler, fakeServer, json } from "../fakeServer";
import { ANNA, STATUSES, UNDO, stateOf } from "../people/peopleFixtures";

export const FIRST_UNIT = "2024-01/2024-01-15_0930_a_1001";
export const SECOND_UNIT = "2024-02/2024-02-01_1000_a_1002";

export const BERND_ITEM: QueueItem = {
  kind: "stub",
  name: "Bernd Muster",
  mentions: 3,
  frequent: false,
};
export const MUSTER_ITEM: QueueItem = {
  kind: "review",
  name: "B. Muster",
  mentions: 2,
  frequent: false,
};
export const CARLA_ITEM: QueueItem = {
  kind: "stub",
  name: "Carla Probe",
  mentions: 1,
  frequent: false,
};

export const ITEMS = [BERND_ITEM, MUSTER_ITEM, CARLA_ITEM];

const BERND_ROW: DirectoryRow = {
  kind: "person",
  status: "stub",
  name: "Bernd Muster",
  aliases: ["Bernd Muster"],
  address: "",
  notes: "",
  mentions: 3,
};
const MUSTER_ROW: DirectoryRow = {
  kind: "review",
  status: "review",
  name: "B. Muster",
  aliases: [],
  address: "",
  mentions: 2,
};
const CARLA_ROW: DirectoryRow = {
  kind: "person",
  status: "stub",
  name: "Carla Probe",
  aliases: ["Carla Probe"],
  address: "",
  notes: "",
  mentions: 1,
};

export const DIRECTORY = [ANNA, BERND_ROW, MUSTER_ROW, CARLA_ROW];

export const TOPIC_KINDS = [
  { value: "place", label: "Place" },
  { value: "org", label: "Organisation" },
];

const NO_EVIDENCE: PersonCard = {
  kind: "stub",
  name: "",
  mentions: 0,
  quotes: [],
  units: 0,
  addresses: [],
  identities: [],
  clusters: [],
};

export const CARDS: Record<string, PersonCard> = {
  "Bernd Muster": {
    ...NO_EVIDENCE,
    name: "Bernd Muster",
    mentions: 3,
    units: 2,
    quotes: [
      {
        quote: "Bernd Muster wrote the minutes.",
        source_file: "body.md",
        path: FIRST_UNIT,
        date: "2024-01-15",
      },
    ],
    addresses: [
      { address: "bernd@example.test", name: "Bernd" },
      { address: "b.muster@example.test", name: "" },
      { address: "anna@example.test", name: "Anna" },
    ],
    clusters: [
      {
        path: FIRST_UNIT,
        date: "2024-01-15",
        addresses: [
          { address: "bernd@example.test", name: "Bernd" },
          { address: "b.muster@example.test", name: "" },
        ],
      },
    ],
  },
  "B. Muster": {
    ...NO_EVIDENCE,
    kind: "review",
    name: "B. Muster",
    mentions: 2,
    units: 1,
    quotes: [
      {
        quote: "B. Muster will call back.",
        source_file: "body.md",
        path: SECOND_UNIT,
        date: "2024-02-01",
      },
    ],
    addresses: [
      { address: "bernd@example.test", name: "B. Muster" },
      { address: "anna@example.test", name: "B. Muster" },
    ],
    identities: [
      {
        name: "B. Muster",
        address: "bernd@example.test",
        person: "",
        units: 4,
      },
      {
        name: "B. Muster",
        address: "anna@example.test",
        person: "Anna Beispiel",
        units: 0,
      },
    ],
  },
  "Carla Probe": { ...NO_EVIDENCE, name: "Carla Probe", mentions: 1 },
};

export type Change = (
  body: Record<string, unknown>,
  now: QueueItem[],
) => QueueItem[];

const without =
  (field: "name" | "source"): Change =>
  (body, now) =>
    now.filter((item) => item.name !== body[field]);

// Each write removes the name that it handled from the queue.
export const DEFAULT_WRITES: Record<string, Change> = {
  keep: without("name"),
  attach: without("name"),
  distinct: without("name"),
  ignore: without("name"),
  status: without("name"),
  merge: without("source"),
  detach: (_body, now) => now,
  "ignore-below": (body, now) =>
    now.filter((item) => item.mentions >= Number(body.threshold)),
};

// A server that holds the queue. A write changes it, and the next GET
// /api/people shows the change. `extra` replaces or adds a route.
export function queueServer(
  start: QueueItem[] = ITEMS,
  extra: Record<string, Handler> = {},
  cards: Record<string, PersonCard> = CARDS,
) {
  let items = start;
  const handlers: Record<string, Handler> = {
    "GET /api/people": () => ({
      ...stateOf(DIRECTORY),
      queue: items.length,
      queue_items: items,
    }),
    "GET /api/lookups": () => ({
      event_kinds: [],
      person_statuses: STATUSES,
      topic_kinds: TOPIC_KINDS,
    }),
    "POST /api/people/restore": () => ({
      reindexed: false,
      state: { ...stateOf(DIRECTORY), queue: items.length, queue_items: items },
    }),
    "POST /api/index": () => ({ units: 12, events: 30 }),
    "POST /api/reanalyze": () => ({ added: 2, units: [] }),
  };
  for (const [name, card] of Object.entries(cards)) {
    handlers[`GET /api/people/card?name=${encodeURIComponent(name)}`] = () =>
      card;
  }
  for (const [route, change] of Object.entries(DEFAULT_WRITES)) {
    handlers[`POST /api/people/${route}`] = (body) => {
      items = change(body, items);
      return {
        reindexed: false,
        state: {
          ...stateOf(DIRECTORY),
          queue: items.length,
          queue_items: items,
        },
        undo: UNDO,
      };
    };
  }
  return fakeServer({ ...handlers, ...extra });
}

export { json, UNDO };
