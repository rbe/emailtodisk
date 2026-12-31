import type { Translate } from "./language";

// German words for the fixed values that the server stores and sends. The page
// only shows them: a request always carries the value itself. English shows the
// value, because the values are English words.
const GERMAN: Record<string, string> = {
  // Kinds of a record, EventKind in analysis/schema.py.
  appointment: "Termin",
  deadline: "Frist",
  payment: "Zahlung",
  decision: "Entscheidung",
  request: "Bitte",
  commitment: "Zusage",
  statement: "Aussage",
  other: "Sonstiges",
  // Sources and registers, archive/units.py.
  mail: "E-Mail",
  document: "Dokument",
  chat: "Chat",
  webpage: "Webseite",
  correspondence: "Korrespondenz",
  knowledge: "Wissen",
  // Entries of people.json, index/people_edit.py.
  kept: "übernommen",
  stub: "Entwurf",
  ignore: "ignoriert",
  review: "Prüfung",
  distinct: "verschieden",
  place: "Ort",
  role: "Rolle",
  org: "Organisation",
  building: "Gebäude",
  // Kinds of a chronology, index/chronology.py, and of an entry.
  person: "Person",
  topic: "Thema",
  dispute: "Streitpunkt",
  // Grades of a quote, query/form.ts.
  verified: "geprüft",
  near_miss: "fast gleich",
  unsupported: "nicht belegt",
  // Fields of a correction, unit/fields.ts.
  minute: "Minute",
  day: "Tag",
  month: "Monat",
  year: "Jahr",
  unknown: "unbekannt",
  sender_receives: "Absender erhält",
  sender_pays: "Absender zahlt",
  unstated: "nicht genannt",
  due: "fällig",
  paid: "bezahlt",
  accepted: "angenommen",
  refused: "abgelehnt",
};

// A value without a word shows as the server names it. `english` is the label
// of the server where it has a longer one than the value.
export function valueName(
  value: string,
  t: Translate,
  english: string = value,
): string {
  if (t("languageCode") !== "de") return english;
  return Object.hasOwn(GERMAN, value) ? GERMAN[value]! : english;
}
