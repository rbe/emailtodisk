import {
  TIMELINE_ROLES,
  type QueryPayload,
  type SavedQuery,
  type TimelineRole,
} from "../api";
import type { TextKey, Translate } from "../language";

// The page asks for this many units at a time.
export const PAGE = 25;

export type Grain = "documents" | "records" | "knowledge";

export const GRAINS: readonly Grain[] = ["documents", "records", "knowledge"];

export const GRADES = ["verified", "near_miss", "unsupported"] as const;

export type Grade = (typeof GRADES)[number];

// What the reader typed and ticked. A name field holds the names as typed,
// separated by ";", because a display name is often "Schmidt, Anna".
export interface QueryForm {
  text: string;
  since: string;
  until: string;
  person: string;
  mentioned: boolean;
  sender: boolean;
  recipient: boolean;
  saidBy: string;
  saidTo: string;
  about: string;
  // The name of one group of people.json, "" for none, and the roles in
  // which a member of it must appear. At least one role stays ticked.
  group: string;
  groupRoles: TimelineRole[];
  saidSince: string;
  saidUntil: string;
  withCopies: boolean;
  kinds: string[];
  sourceKinds: string[];
  registers: string[];
  unresolved: boolean;
  unanswered: boolean;
  says: boolean;
  verified: boolean;
  grade: Grade;
  asOf: string;
}

export const EMPTY_FORM: QueryForm = {
  text: "",
  since: "",
  until: "",
  person: "",
  mentioned: true,
  sender: false,
  recipient: false,
  saidBy: "",
  saidTo: "",
  about: "",
  group: "",
  groupRoles: [...TIMELINE_ROLES],
  saidSince: "",
  saidUntil: "",
  withCopies: false,
  kinds: [],
  sourceKinds: [],
  registers: [],
  unresolved: false,
  unanswered: false,
  says: false,
  verified: false,
  grade: "verified",
  asOf: "",
};

// The form that the address names: `group` and `person` of the query string.
// A person fills the person field and ticks "mentioned", as the Overview
// links to it. Without either the form is empty.
export function formFromLocation(): QueryForm {
  const params = new URLSearchParams(window.location.search);
  return {
    ...EMPTY_FORM,
    group: params.get("group")?.trim() ?? "",
    person: params.get("person")?.trim() ?? "",
  };
}

// The roles of a saved question. A saved question without roles reads all three.
function rolesIn(value: unknown): TimelineRole[] {
  const named = listOf(value);
  const chosen = TIMELINE_ROLES.filter((role) => named.includes(role));
  return chosen.length ? chosen : [...TIMELINE_ROLES];
}

export type DateField = "since" | "until" | "saidSince" | "saidUntil" | "asOf";

interface DateRule {
  field: DateField;
  payload: "since" | "until" | "said_since" | "said_until" | "as_of";
  label: TextKey;
  // The said fields also take a time of day, to the second.
  time: boolean;
}

// The records dated and the records said are two questions: the first bounds
// the date a record is about, the second bounds when it was said.
const DATE_RULES: readonly DateRule[] = [
  { field: "since", payload: "since", label: "labelSince", time: false },
  { field: "until", payload: "until", label: "labelUntil", time: false },
  {
    field: "saidSince",
    payload: "said_since",
    label: "labelSaidSince",
    time: true,
  },
  {
    field: "saidUntil",
    payload: "said_until",
    label: "labelSaidUntil",
    time: true,
  },
];

const AS_OF: DateRule = {
  field: "asOf",
  payload: "as_of",
  label: "labelAsOf",
  time: false,
};

// The question is refused before it is sent: the index compares dates as
// text, so a date that it cannot read would filter nothing, without a word.
// The refusal holds what the sentence needs, so that the page writes it in
// the language of the reader.
export class QueryRefusal extends Error {
  readonly field: DateField;
  readonly label: TextKey;
  readonly value: string;
  readonly time: boolean;

  constructor(rule: DateRule, value: string) {
    super(`${rule.field}: ${value}`);
    this.name = "QueryRefusal";
    this.field = rule.field;
    this.label = rule.label;
    this.value = value;
    this.time = rule.time;
  }
}

// The sentence for the reader: what is wrong, what to write, and that
// nothing was asked.
export function refusalText(refusal: QueryRefusal, t: Translate): string {
  return t(refusal.time ? "badDateTime" : "badDate", {
    label: t(refusal.label),
    value: refusal.value,
  });
}

const DAY = /^(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?$/;
const TIME = /^(\d{4}-\d{2}-\d{2})[T ](\d{2})(?::(\d{2})(?::(\d{2}))?)?$/;

// YYYY, YYYY-MM or YYYY-MM-DD, naming a real period.
function isDay(text: string): boolean {
  const match = DAY.exec(text);
  if (!match) return false;
  const [, year, month, day] = match;
  if (month === undefined) return true;
  const monthNumber = Number(month);
  if (monthNumber < 1 || monthNumber > 12) return false;
  if (day === undefined) return true;
  const last = new Date(Date.UTC(Number(year), monthNumber, 0)).getUTCDate();
  return Number(day) >= 1 && Number(day) <= last;
}

// A day, a space or T, and a time to the second.
function isTime(text: string): boolean {
  const match = TIME.exec(text);
  if (!match) return false;
  const [, day, hour, minute, second] = match;
  return (
    isDay(day!) &&
    Number(hour) <= 23 &&
    Number(minute ?? 0) <= 59 &&
    Number(second ?? 0) <= 59
  );
}

// An empty date is no filter. A date is readable when it is a day, or a time
// where the field takes one.
export function isReadable(value: string, time: boolean): boolean {
  const text = value.trim();
  return !text || isDay(text) || (time && isTime(text));
}

function checked(form: QueryForm, rule: DateRule): string {
  const text = form[rule.field].trim();
  if (!isReadable(text, rule.time)) throw new QueryRefusal(rule, text);
  return text;
}

// The names of one field: separated by ";", never ",".
export function namesIn(text: string): string[] {
  return text
    .split(";")
    .map((part) => part.trim())
    .filter(Boolean);
}

function withPerson(payload: QueryPayload, form: QueryForm): void {
  const who = form.person.trim();
  if (!who) return;
  if (form.mentioned || (!form.sender && !form.recipient)) payload.person = who;
  if (form.sender) payload.sender = who;
  if (form.recipient) payload.recipient = who;
}

function withDates(payload: QueryPayload, form: QueryForm) {
  for (const rule of DATE_RULES) {
    const text = checked(form, rule);
    if (text) payload[rule.payload] = text;
  }
}

// Grade and As of are sent only with unanswered, the one question that they
// change. The grade verified is the default and stays out, as in the command.
function withUnanswered(payload: QueryPayload, form: QueryForm) {
  if (!form.unanswered) return;
  payload.unanswered = true;
  if (form.grade !== "verified") payload.grade = form.grade;
  const asOf = checked(form, AS_OF);
  if (asOf) payload.as_of = asOf;
}

function withRegisters(payload: QueryPayload, form: QueryForm, grain: Grain) {
  if (grain === "documents") payload.registers = ["correspondence"];
  else if (grain === "knowledge") payload.registers = ["knowledge"];
  else if (form.registers.length) payload.registers = form.registers;
}

// The body of POST /api/query and of POST /api/query/save. An empty field
// does not filter and is left out. Throws a QueryRefusal for a date that the
// archive cannot read.
export function buildPayload(
  form: QueryForm,
  grain: Grain,
  offset: number,
): QueryPayload {
  const payload: QueryPayload = { limit: PAGE, offset };
  const text = form.text.trim();
  if (text) payload.text = text;
  withPerson(payload, form);
  withDates(payload, form);
  const names = {
    said_by: namesIn(form.saidBy),
    said_to: namesIn(form.saidTo),
    about: namesIn(form.about),
  };
  for (const [key, list] of Object.entries(names)) {
    if (list.length) payload[key as keyof typeof names] = list;
  }
  const group = form.group.trim();
  if (group) {
    payload.group = group;
    payload.group_roles = form.groupRoles;
  }
  if (form.withCopies) payload.with_quoted_copies = true;
  if (form.kinds.length) payload.kinds = form.kinds;
  if (form.unresolved) payload.unresolved_people = true;
  withUnanswered(payload, form);
  if (form.says) payload.says_attached = true;
  if (form.verified) payload.verified_only = true;
  if (form.sourceKinds.length) payload.source_kinds = form.sourceKinds;
  withRegisters(payload, form, grain);
  return payload;
}

function listOf(value: unknown): string[] {
  const items = Array.isArray(value) ? value : value ? [value] : [];
  return items.map((item) => String(item ?? "").trim()).filter(Boolean);
}

function textOf(value: unknown): string {
  return typeof value === "string" ? value : "";
}

// A saved question puts its fields back in the form. A saved question that
// names one person for two roles keeps the first role that names someone.
export function formFromSaved(spec: SavedQuery): QueryForm {
  const person = listOf(spec.person)[0] ?? "";
  const sender = listOf(spec.sender)[0] ?? "";
  const recipient = listOf(spec.recipient)[0] ?? "";
  const who = person || sender || recipient;
  const roles = {
    mentioned: Boolean(person) && person === who,
    sender: Boolean(sender) && sender === who,
    recipient: Boolean(recipient) && recipient === who,
  };
  if (!roles.mentioned && !roles.sender && !roles.recipient) {
    roles.mentioned = true;
  }
  const grade = textOf(spec.grade);
  const sources = new Set(listOf(spec.source_kinds));
  return {
    ...EMPTY_FORM,
    ...roles,
    text: textOf(spec.text),
    since: textOf(spec.since),
    until: textOf(spec.until),
    person: who,
    saidBy: listOf(spec.said_by).join("; "),
    saidTo: listOf(spec.said_to).join("; "),
    about: listOf(spec.about).join("; "),
    group: textOf(spec.group).trim(),
    groupRoles: rolesIn(spec.group_roles),
    saidSince: textOf(spec.said_since),
    saidUntil: textOf(spec.said_until),
    withCopies: Boolean(spec.with_quoted_copies),
    kinds: listOf(spec.kinds),
    sourceKinds: [...sources].map((kind) => (kind === "email" ? "mail" : kind)),
    registers: listOf(spec.registers),
    unresolved: Boolean(spec.unresolved_people),
    unanswered: Boolean(spec.unanswered),
    says: Boolean(spec.says_attached),
    verified: Boolean(spec.verified_only),
    grade: GRADES.find((item) => item === grade) ?? "verified",
    asOf: textOf(spec.as_of),
  };
}

// The grain after a saved question loaded: one register "knowledge" is the
// grain Knowledge. A grain Knowledge without that register falls back to Documents.
export function grainAfterLoad(current: Grain, registers: string[]): Grain {
  if (registers.length === 1 && registers[0] === "knowledge") {
    return "knowledge";
  }
  if (current === "knowledge" && !registers.includes("knowledge")) {
    return "documents";
  }
  return current;
}
