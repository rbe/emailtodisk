import type { Stated, UnitActionItem, UnitEvent } from "../api";
import type { TextKey } from "../language";

// The fields that Correct offers for each record of a unit, with what the
// server of analysis/review.py accepts. The kinds of an event come from
// GET /api/lookups, not from this file.
export type ReviewKind = "event" | "action_item" | "gist";

export interface FieldSpec {
  name: string;
  label: TextKey;
  type: "text" | "textarea" | "select" | "list";
  options?: readonly string[];
  placeholder?: string;
  // "kinds" takes its options from the lookups of the server.
  from?: "kinds";
}

const PRECISIONS = ["minute", "day", "month", "year", "unknown"];
const PAYMENT_DIRECTIONS = ["sender_receives", "sender_pays", "unstated"];
const PAYMENT_STATES = ["due", "paid", "unstated"];
const DECISION_OUTCOMES = ["accepted", "refused", "unstated"];
const STATED_FIELDS = new Set([
  "payment_direction",
  "payment_state",
  "decision_outcome",
]);

const DATE_HINT = "2026-03-15, 2026-03 or 2026-03-15T09:30";

export function correctionFields(kind: ReviewKind): FieldSpec[] {
  if (kind === "gist") {
    return [{ name: "gist", label: "fieldGist", type: "textarea" }];
  }
  if (kind === "action_item") {
    return [
      { name: "description", label: "fieldDescription", type: "textarea" },
      { name: "owner", label: "fieldOwner", type: "text" },
      {
        name: "due",
        label: "fieldDue",
        type: "text",
        placeholder: "2026-03-15",
      },
      { name: "said_by", label: "labelSaidBy", type: "text" },
      { name: "said_to", label: "labelSaidTo", type: "list" },
    ];
  }
  return [
    {
      name: "date",
      label: "fieldDate",
      type: "text",
      placeholder: DATE_HINT,
    },
    {
      name: "precision",
      label: "fieldPrecision",
      type: "select",
      options: PRECISIONS,
    },
    { name: "kind", label: "kind", type: "select", from: "kinds" },
    { name: "subtype", label: "fieldSubtype", type: "text" },
    { name: "description", label: "fieldDescription", type: "textarea" },
    {
      name: "amount",
      label: "fieldAmount",
      type: "text",
      placeholder: "250.00",
    },
    {
      name: "currency",
      label: "fieldCurrency",
      type: "text",
      placeholder: "EUR",
    },
    {
      name: "payment_direction",
      label: "fieldPaymentDirection",
      type: "select",
      options: PAYMENT_DIRECTIONS,
    },
    {
      name: "payment_state",
      label: "fieldPaymentState",
      type: "select",
      options: PAYMENT_STATES,
    },
    {
      name: "decision_outcome",
      label: "fieldDecisionOutcome",
      type: "select",
      options: DECISION_OUTCOMES,
    },
    { name: "actors", label: "fieldActors", type: "list" },
    { name: "said_by", label: "labelSaidBy", type: "text" },
    { name: "said_to", label: "labelSaidTo", type: "list" },
  ];
}

export function hasStatedFields(fields: FieldSpec[]): boolean {
  return fields.some((field) => STATED_FIELDS.has(field.name));
}

export function hasListFields(fields: FieldSpec[]): boolean {
  return fields.some((field) => field.type === "list");
}

export type Values = Record<string, string>;

type Shown = Stated & Partial<UnitEvent & UnitActionItem> & { gist?: string };

function partyNames(record: Stated, role: string): string[] {
  const list = record.roles?.[role];
  const names = (Array.isArray(list) ? list : [])
    .map((party) => (party.person || party.value || "").trim())
    .filter(Boolean);
  return [...new Set(names)];
}

function listOf(value: string | string[]): string[] {
  const items = Array.isArray(value) ? value : value.split(";");
  return items.map((item) => item.trim()).filter(Boolean);
}

// What the record says now in one field, as the form shows it.
export function currentValue(record: Shown, name: string): string {
  if (name === "said_by") return partyNames(record, "speaker")[0] ?? "";
  if (name === "said_to") return partyNames(record, "addressee").join("; ");
  if (name === "actors") return (record.actors ?? []).join("; ");
  const value = (record as Record<string, unknown>)[name];
  return value == null ? "" : String(value);
}

export function currentValues(record: Shown, fields: FieldSpec[]): Values {
  const values: Values = {};
  for (const field of fields)
    values[field.name] = currentValue(record, field.name);
  return values;
}

function sameValue(name: string, before: string, after: string): boolean {
  if (name === "actors" || name === "said_to") {
    return listOf(before).join("\u0000") === listOf(after).join("\u0000");
  }
  const left = before.trim();
  const right = after.trim();
  if (name === "amount" && left && right) {
    const one = Number(left.replace(",", "."));
    const other = Number(right.replace(",", "."));
    if (!Number.isNaN(one) && !Number.isNaN(other)) return one === other;
  }
  if (name === "kind" || name === "precision" || STATED_FIELDS.has(name)) {
    return left.toLowerCase() === right.toLowerCase();
  }
  return left === right;
}

// Only the fields that the reader changed. The server refuses a no-op, and a
// field sent unchanged would be recorded as a claim the reader never made.
export function changedValues(
  fields: FieldSpec[],
  record: Shown,
  typed: Values,
): Record<string, string | string[]> {
  const set: Record<string, string | string[]> = {};
  for (const field of fields) {
    const value = typed[field.name];
    if (value === undefined) continue;
    if (sameValue(field.name, currentValue(record, field.name), value))
      continue;
    set[field.name] = field.type === "list" ? listOf(value) : value.trim();
  }
  return set;
}
