import type {
  CardCluster,
  CardQuote,
  DirectoryRow,
  PersonCard,
  QueueItem,
} from "../api";

// Where the cursor stands after the queue changed. The name that the reader
// had open wins while the queue still holds it. Else the old position
// holds, so the next card takes the place of a card that a write removed.
export function resolveCursor(
  items: readonly QueueItem[],
  name: string | null,
  cursor: number,
): number {
  if (items.length === 0) return 0;
  if (name !== null) {
    const found = items.findIndex((item) => item.name === name);
    if (found >= 0) return found;
  }
  return Math.min(Math.max(cursor, 0), items.length - 1);
}

// The position after a step. The queue is a ring: Next on the last card
// opens the first.
export function stepCursor(length: number, cursor: number, step: number) {
  if (length === 0) return 0;
  return (((cursor + step) % length) + length) % length;
}

function addTo(
  found: string[],
  seen: Set<string>,
  value: string | undefined,
): void {
  const text = (value ?? "").trim();
  const key = text.toLowerCase();
  if (!text || seen.has(key)) return;
  seen.add(key);
  found.push(text);
}

// The words of a typed draft: addresses split at spaces, commas, and
// semicolons.
export function draftAddresses(draft: string): string[] {
  return draft
    .split(/[\s,;]+/)
    .map((part) => part.trim())
    .filter(Boolean);
}

// The addresses that Keep sends: the pressed chips in the order of the
// presses, then the words of the draft, each address once.
export function collectedAddresses(
  picked: readonly string[],
  draft: string,
): string[] {
  const found: string[] = [];
  const seen = new Set<string>();
  picked.forEach((address) => addTo(found, seen, address));
  draftAddresses(draft).forEach((address) => addTo(found, seen, address));
  return found;
}

// The pressed chips after a press on one address.
export function toggled(picked: readonly string[], address: string): string[] {
  return picked.includes(address)
    ? picked.filter((item) => item !== address)
    : [...picked, address];
}

// The pressed chips after addresses were taken in: new ones at the end.
export function withAddresses(
  picked: readonly string[],
  addresses: readonly string[],
): string[] {
  const next = [...picked];
  addresses.forEach((address) => {
    if (!next.includes(address)) next.push(address);
  });
  return next;
}

export type KeepRequest =
  | { refused: true }
  | {
      refused: false;
      action: "keep" | "attach";
      body: Record<string, unknown>;
    };

// What Keep writes. A stub becomes a person with the addresses, if any. An
// ambiguous name ("review") needs one address at least, else Keep refuses.
export function keepRequest(
  item: QueueItem,
  addresses: readonly string[],
): KeepRequest {
  const [first = "", ...rest] = addresses;
  if (item.kind === "review") {
    if (!first) return { refused: true };
    return {
      refused: false,
      action: "attach",
      body: {
        name: item.name,
        address: first,
        addresses: rest,
        display: item.name,
      },
    };
  }
  return {
    refused: false,
    action: "keep",
    body: { name: item.name, address: first, addresses: rest },
  };
}

// The body of "This is that person": the mailbox, and the other picked
// addresses beside it.
export function attachBody(
  item: QueueItem,
  address: string,
  display: string,
  collected: readonly string[],
): Record<string, unknown> {
  return {
    name: item.name,
    address,
    addresses: collected.filter(
      (other) => other.toLowerCase() !== address.toLowerCase(),
    ),
    display: display || item.name,
  };
}

// The person of people.json that already holds an address or a name, not
// counting the open name itself. An empty text means that none does.
export function personHolding(
  rows: readonly DirectoryRow[],
  value: string,
  skipName: string,
): string {
  const key = value.trim().toLowerCase();
  if (!key) return "";
  const holder = rows.find((row) => {
    if (row.kind !== "person" || row.name === skipName) return false;
    return [row.name, row.address, ...(row.aliases ?? [])]
      .map((item) => (item ?? "").toLowerCase())
      .includes(key);
  });
  return holder?.name ?? "";
}

// The units that the card shows, once each: the messages of the clusters
// first, then the quotes.
export function cardUnitPaths(card: PersonCard): string[] {
  const paths = [
    ...card.clusters.map((cluster: CardCluster) => cluster.path),
    ...card.quotes.map((quote: CardQuote) => quote.path),
  ].filter(Boolean);
  return [...new Set(paths)];
}

export interface AddressGroups {
  clusters: { cluster: CardCluster; addresses: string[] }[];
  leftover: string[];
}

// The chips of the card: each cluster with its addresses, then the addresses
// that no cluster holds.
export function addressGroups(card: PersonCard): AddressGroups {
  const clustered = new Set<string>();
  const clusters = card.clusters.map((cluster) => {
    const addresses = cluster.addresses
      .map((row) => row.address)
      .filter(Boolean);
    addresses.forEach((address) => clustered.add(address.toLowerCase()));
    return { cluster, addresses };
  });
  const leftover = card.addresses
    .map((row) => row.address)
    .filter((address) => address && !clustered.has(address.toLowerCase()));
  return { clusters, leftover };
}
