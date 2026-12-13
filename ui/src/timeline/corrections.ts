import type { TimelineRecord } from "../api";

// The four fields of an event that the timeline carries and Correct offers.
export const CORRECTION_FIELDS = [
  "date",
  "kind",
  "subtype",
  "description",
] as const;

export type CorrectionField = (typeof CORRECTION_FIELDS)[number];

export type CorrectionValues = Record<CorrectionField, string>;

// What the record says now in each field, as the form shows it.
export function currentValues(record: TimelineRecord): CorrectionValues {
  return {
    date: record.date,
    kind: record.kind,
    subtype: record.subtype,
    description: record.description,
  };
}

function sameValue(field: CorrectionField, before: string, after: string) {
  const left = before.trim();
  const right = after.trim();
  return field === "kind"
    ? left.toLowerCase() === right.toLowerCase()
    : left === right;
}

// Only the fields that the reader changed. The server refuses a no-op, and a
// field sent unchanged would be recorded as a claim the reader never made.
export function changedValues(
  record: TimelineRecord,
  typed: CorrectionValues,
): Record<string, string> {
  const before = currentValues(record);
  const set: Record<string, string> = {};
  for (const field of CORRECTION_FIELDS) {
    if (!sameValue(field, before[field], typed[field])) {
      set[field] = typed[field].trim();
    }
  }
  return set;
}

// The date of a note as the server takes it: YYYY, YYYY-MM or YYYY-MM-DD.
// The server checks the calendar again.
const NOTE_DATE = /^\d{4}(?:-\d{2}(?:-\d{2})?)?$/;

export function isNoteDate(value: string): boolean {
  const on = value.trim();
  return on === "" || NOTE_DATE.test(on);
}

// The outcomes of a note that archive/annotations.py takes. "" says nothing.
export const OUTCOMES = ["responded", "fulfilled", "refused"] as const;
