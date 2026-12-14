import type { DirectoryRow } from "../api";

// A person or a spelling is chosen by its name and its status: one name can
// stand in two places of people.json.
export interface Selection {
  name: string;
  status: string;
}

// The search of the people pages looks at the name, the status, the
// aliases, and the address.
export function rowMatches(row: DirectoryRow, needle: string): boolean {
  const wanted = needle.trim().toLowerCase();
  if (!wanted) return true;
  const haystack =
    `${row.name} ${row.status} ${(row.aliases ?? []).join(" ")} ${row.address ?? ""}`.toLowerCase();
  return haystack.includes(wanted);
}

// The row of a name. The exact status wins, else the first row of the name.
export function findRow(
  rows: readonly DirectoryRow[],
  name: string,
  status?: string,
): DirectoryRow | null {
  if (status) {
    const exact = rows.find(
      (row) => row.name === name && row.status === status,
    );
    if (exact) return exact;
  }
  return rows.find((row) => row.name === name) ?? null;
}

// The name of one row, as the key of a list.
export function rowKey(row: DirectoryRow): string {
  return `${row.kind}|${row.name}|${row.status}`;
}

export interface Identity {
  value: string;
  kind: "name" | "address";
  removable: boolean;
}

// The names and addresses on a person: the display name first, then each
// alias and the address, once each. The display name stays.
export function identitiesOf(row: DirectoryRow): Identity[] {
  const display = row.name.trim();
  const seen = new Set<string>();
  const items: Identity[] = [];
  const add = (value: string | undefined) => {
    const text = (value ?? "").trim();
    const key = text.toLowerCase();
    if (!text || seen.has(key)) return;
    seen.add(key);
    items.push({
      value: text,
      kind: text.includes("@") ? "address" : "name",
      removable: key !== display.toLowerCase(),
    });
  };
  add(display);
  (row.aliases ?? []).forEach(add);
  add(row.address);
  return items;
}

// The aliases that Save and Add send: each identity that Remove can drop,
// and the display name of the form.
export function aliasValues(row: DirectoryRow, display: string): string[] {
  return identitiesOf(row)
    .filter((item) => item.removable)
    .map((item) => item.value)
    .concat([display.trim()])
    .filter(Boolean);
}

function rank(row: DirectoryRow): number {
  if (row.status === "kept") return 0;
  return row.kind === "person" ? 1 : 2;
}

// The rows that the editor can merge into: people and review spellings,
// not the open one. A kept person comes first, then the most mentioned.
export function mergeCandidates(
  rows: readonly DirectoryRow[],
  open: Selection,
): DirectoryRow[] {
  return rows
    .filter(
      (row) =>
        row.name !== open.name &&
        (row.kind === "person" || row.kind === "review"),
    )
    .sort(
      (a, b) =>
        rank(a) - rank(b) ||
        b.mentions - a.mentions ||
        a.name.localeCompare(b.name),
    );
}

function isKeptPerson(row: DirectoryRow | null): boolean {
  return Boolean(row && row.kind === "person" && row.status === "kept");
}

function isPerson(row: DirectoryRow | null): boolean {
  return Boolean(row && row.kind === "person");
}

export interface MergeSides {
  source: string;
  target: string;
}

// Which spelling folds into which when the reader merges the open row with
// the clicked name: the kept person stays, whichever side is open. Two
// rows that are not people give no answer (null).
export function mergeSides(
  rows: readonly DirectoryRow[],
  open: Selection,
  clicked: string,
): MergeSides | null {
  if (!clicked || clicked === open.name) return null;
  const openRow = findRow(rows, open.name, open.status);
  const clickedRow = findRow(rows, clicked);
  if (isKeptPerson(openRow) && !isKeptPerson(clickedRow)) {
    return { source: clicked, target: open.name };
  }
  if (!isKeptPerson(openRow) && isKeptPerson(clickedRow)) {
    return { source: open.name, target: clicked };
  }
  if (
    isPerson(openRow) &&
    (isPerson(clickedRow) || clickedRow?.kind === "review")
  ) {
    return { source: clicked, target: open.name };
  }
  if (isPerson(clickedRow)) return { source: open.name, target: clicked };
  return null;
}
