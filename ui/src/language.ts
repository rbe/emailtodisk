// The page has German and English. The reader switches the language,
// and the browser keeps the choice.

export type Language = "de" | "en";

export const LANGUAGES: readonly Language[] = ["de", "en"];

const STORAGE_KEY = "corpus.language";

const TEXTS = {
  en: {
    appName: "corpus",
    skipToContent: "Skip to content",
    navigation: "Pages",
    overview: "Overview",
    classicUi: "Classic UI",
    language: "Language",
    german: "Deutsch",
    english: "English",
    loading: "Loading the overview.",
    timeSpan: "Time span",
    timeSpanFromTo: "{first} to {last}",
    noDatedRecord: "No record has a date.",
    units: "Units",
    records: "Records",
    indexBuilt: "The index was built on {date}.",
    recordsByKind: "Records for each kind",
    kind: "Kind",
    people: "People with the most records",
    person: "Person",
    noRecords: "The archive has no records.",
    noPeople: "The index names no person.",
    openPersonQuery: "Open the query for {name} in the classic UI",
    noIndexTitle: "The archive has no index",
    noIndexText: "Build the index with this command, then reload the page:",
    errorTitle: "The overview did not load",
    errorStatus: "Status {status}",
    errorNoAnswer: "The server did not answer.",
    reload: "Reload",
  },
  de: {
    appName: "corpus",
    skipToContent: "Zum Inhalt springen",
    navigation: "Seiten",
    overview: "Übersicht",
    classicUi: "Klassische Oberfläche",
    language: "Sprache",
    german: "Deutsch",
    english: "English",
    loading: "Die Übersicht wird geladen.",
    timeSpan: "Zeitraum",
    timeSpanFromTo: "{first} bis {last}",
    noDatedRecord: "Kein Eintrag hat ein Datum.",
    units: "Einheiten",
    records: "Einträge",
    indexBuilt: "Der Index wurde am {date} erstellt.",
    recordsByKind: "Einträge je Art",
    kind: "Art",
    people: "Personen mit den meisten Einträgen",
    person: "Person",
    noRecords: "Das Archiv hat keine Einträge.",
    noPeople: "Der Index nennt keine Person.",
    openPersonQuery: "Abfrage für {name} in der klassischen Oberfläche öffnen",
    noIndexTitle: "Das Archiv hat keinen Index",
    noIndexText:
      "Erstellen Sie den Index mit diesem Befehl und laden Sie die Seite neu:",
    errorTitle: "Die Übersicht wurde nicht geladen",
    errorStatus: "Status {status}",
    errorNoAnswer: "Der Server hat nicht geantwortet.",
    reload: "Neu laden",
  },
} as const;

export type TextKey = keyof (typeof TEXTS)["en"];

export type Translate = (
  key: TextKey,
  values?: Record<string, string | number>,
) => string;

export function translator(language: Language): Translate {
  return (key, values = {}) =>
    Object.entries(values).reduce(
      (text, [name, value]) => text.replace(`{${name}}`, String(value)),
      TEXTS[language][key] as string,
    );
}

function isLanguage(value: unknown): value is Language {
  return value === "de" || value === "en";
}

// The stored choice wins. Without one, a browser set to German starts in German.
export function initialLanguage(): Language {
  try {
    const stored = window.localStorage.getItem(STORAGE_KEY);
    if (isLanguage(stored)) return stored;
  } catch {
    // A browser can refuse storage. The page then starts from the browser language.
  }
  return window.navigator.language.toLowerCase().startsWith("de") ? "de" : "en";
}

export function rememberLanguage(language: Language): void {
  try {
    window.localStorage.setItem(STORAGE_KEY, language);
  } catch {
    // The choice then holds until the page is closed.
  }
}

const LOCALES: Record<Language, string> = { de: "de-DE", en: "en-GB" };

export function formatNumber(value: number, language: Language): string {
  return new Intl.NumberFormat(LOCALES[language]).format(value);
}

// An ISO day or an ISO instant, shown as a day. A text that is no date stays as it is.
export function formatDay(value: string, language: Language): string {
  const day = /^\d{4}-\d{2}-\d{2}/.exec(value)?.[0];
  if (!day) return value;
  const date = new Date(`${day}T00:00:00Z`);
  if (Number.isNaN(date.getTime())) return value;
  return new Intl.DateTimeFormat(LOCALES[language], {
    dateStyle: "long",
    timeZone: "UTC",
  }).format(date);
}
