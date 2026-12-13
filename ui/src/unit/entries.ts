import type { UnitCorrection } from "../api";
import type { ReviewKind } from "./fields";

// A correction that is in force. "agrees" and the two that matched nothing are not.
const APPLYING = new Set(["applied", "changed"]);

// The correction behind the state of a record: the latest one that applies to
// it. The server names the record of each correction in `index`. A gist is
// one record, so its corrections carry no index.
export function findCorrection(
  entries: UnitCorrection[],
  kind: ReviewKind,
  ordinal: number | null,
  action: string,
): number | null {
  const found = entries.filter((entry) => {
    if (!APPLYING.has(entry.state)) return false;
    if (entry.record !== kind || entry.action !== action) return false;
    if (kind === "gist") return true;
    return entry.index !== null && entry.index === ordinal;
  });
  if (found.length === 0) return null;
  return Math.max(...found.map((entry) => entry.number));
}
