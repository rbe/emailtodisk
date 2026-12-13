import type { QueryRecord, QueryUnit } from "../api";
import type { Translate } from "../language";
import { clip } from "../timeline/RecordCard";
import { formatWhen } from "../timeline/when";

// A text that the server wrote, on one line.
export function oneLine(text: string | undefined): string {
  return (text ?? "").trim().split(/\s+/).join(" ");
}

// The kind of a unit as a word. A kind that the page has no word for shows as
// the server names it.
export function sourceLabel(kind: string | undefined, t: Translate): string {
  if (kind === "mail" || kind === "email") return t("sourceMail");
  if (kind === "chat") return t("sourceChat");
  if (kind === "document") return t("sourceDocument");
  if (kind === "webpage") return t("sourceWebpage");
  return kind || t("sourceMessage");
}

// A chat without a subject is named by its conversation, or by its first
// three people.
function chatHeading(unit: QueryUnit, t: Translate): string {
  const conversation = (unit.conversation ?? "").trim();
  if (conversation) return conversation;
  const people = (unit.participants ?? [])
    .map((person) => person.name || person.address)
    .filter(Boolean);
  return people.length ? people.slice(0, 3).join(", ") : t("headingChat");
}

export function unitHeading(unit: QueryUnit, t: Translate): string {
  const kind = unit.source_kind;
  const subject = (unit.subject ?? "").trim();
  if (subject) return subject;
  if (kind === "mail" || kind === "email") return t("headingMail");
  if (kind === "chat") return chatHeading(unit, t);
  if (kind === "document") return t("headingDocument");
  if (kind === "webpage") return t("headingWebpage");
  return t("headingMessage");
}

// With a text, the first matching passage is the blurb: the words that were
// asked for, not the gist.
export function unitBlurb(unit: QueryUnit): string {
  const snippet = unit.passages?.[0]?.snippet;
  if (snippet) return clip(snippet, 220);
  const gist = (unit.gist ?? "").trim();
  if (gist) return clip(gist, 220);
  const record = (unit.records ?? []).find((row) => row.description);
  return record ? clip(record.description ?? "", 220) : "";
}

// When a unit was sent, and the clock of the sender where it differs, as the
// server wrote it into `date_shown`.
export function sentText(unit: QueryUnit): string {
  const when = formatWhen(unit.date);
  const note = /\(sent [^)]*\)$/.exec(unit.date_shown ?? "");
  return note && when ? `${when} ${note[0]}` : when;
}

export function recordLabel(record: QueryRecord): string {
  return record.subtype && record.kind === "other"
    ? record.subtype
    : record.kind;
}

// A record whose quote did not verify has a mark before its text.
export function recordTitle(record: QueryRecord, t: Translate): string {
  const mark = record.verified === false ? "~ " : "";
  return mark + (record.description || t("recordFallback"));
}
