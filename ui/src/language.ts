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
    groups: "Groups",
    groupsIntro:
      "A group is a name that you choose, with the people that you put into it. One person can be in several groups.",
    loadingGroups: "Loading the groups.",
    groupsErrorTitle: "The groups did not load",
    noGroups: "No group exists.",
    manageGroups: "Create and change groups",
    peopleInNoGroup: "People in no group, with the most records",
    groupRecords: "{count} records",
    noMembers: "The group has no person.",
    memberNotIndexed:
      "The index does not hold this person yet. Run corpus index.",
    memberUnknown: "people.json does not hold this person.",
    noPeopleFileTitle: "The archive has no people.json",
    noPeopleFileText:
      "A group holds people of people.json. Write the file with this command, then keep people in the queue:",
    noEligiblePeople:
      "people.json holds no person that you kept. Keep a person in the queue first.",
    openQueue: "Open the queue of people in the classic UI",
    newGroupName: "Name of the new group",
    createGroup: "Create group",
    groupName: "Name of the group {name}",
    renameGroup: "Rename",
    deleteGroup: "Delete the group {name}",
    confirmDelete: "Delete the group {name}? The people stay in people.json.",
    confirmDeleteYes: "Delete",
    cancel: "Cancel",
    membersOf: "People in the group {name}",
    removeMember: "Remove {person} from the group {name}",
    disputes: "Disputes",
    disputesIntro:
      "A dispute is one subject that the people argue about. A group that names a dispute is a side of that dispute.",
    noDisputes: "No dispute exists.",
    newDisputeName: "Name of the new dispute",
    createDispute: "Create dispute",
    disputeName: "Name of the dispute {name}",
    disputeDescription: "Description of the dispute {name}",
    deleteDispute: "Delete the dispute {name}",
    confirmDeleteDispute:
      "Delete the dispute {name}? The server refuses while a group names it.",
    groupDescription: "Description of the group {name}",
    saveDescription: "Save description",
    groupDispute: "Dispute of the group {name}",
    noDispute: "No dispute",
    groupColour: "Colour of the group {name}",
    noColour: "No colour",
    saveChoice: "Save",
    moveUp: "Move the group {name} up",
    moveDown: "Move the group {name} down",
    up: "Up",
    down: "Down",
    sidesOf: "Sides of the dispute {name}",
    noSides: "No group names this dispute.",
    otherGroups: "Other groups",
    colour_blue: "Blue",
    colour_orange: "Orange",
    colour_green: "Green",
    colour_red: "Red",
    colour_purple: "Purple",
    colour_brown: "Brown",
    colour_pink: "Pink",
    colour_grey: "Grey",
    changeSaved: "The change is saved.",
    undoLastChange: "Undo the last change",
    changeRefused: "The server did not make the change",
    notes: "Notes",
    notesIntro:
      "A note is your text about a matter that ended outside the archive. A note closes an obligation only when it has an outcome. A note that you wrote after the last build of the index appears here after the next build.",
    loadingNotes: "Loading the notes.",
    notesErrorTitle: "The notes did not load",
    notesWithoutOutcome: "Notes without an outcome",
    notesWithOutcome: "Notes with an outcome",
    showAllNotes: "Show all notes",
    noNotes: "The archive has no note.",
    noOpenNotes: "Each note has an outcome.",
    indexOlder: "The index is older than the notes.",
    indexOlderEffect:
      "The outcomes are saved. The timeline and the query show them after the index is built.",
    buildIndex: "Build the index",
    buildingIndex: "The server builds the index.",
    indexBuildRefused: "The server did not build the index",
    citingRecords: "Records that cite this quote",
    notCited:
      "No record cites this quote. You can set an outcome all the same.",
    noteOn: "Date of the note",
    noteMedium: "Medium",
    noteParticipants: "Participants",
    openSource: "Open the file {file} of the unit {unit}",
    outcomeOf: "Outcome of the note: {note}",
    noOutcome: "No outcome",
    outcomeSaved: "The outcome is saved.",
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
    groups: "Gruppen",
    groupsIntro:
      "Eine Gruppe ist ein Name, den Sie wählen, mit den Personen, die Sie zuordnen. Eine Person kann in mehreren Gruppen sein.",
    loadingGroups: "Die Gruppen werden geladen.",
    groupsErrorTitle: "Die Gruppen wurden nicht geladen",
    noGroups: "Es gibt keine Gruppe.",
    manageGroups: "Gruppen anlegen und ändern",
    peopleInNoGroup: "Personen ohne Gruppe mit den meisten Einträgen",
    groupRecords: "{count} Einträge",
    noMembers: "Die Gruppe hat keine Person.",
    memberNotIndexed:
      "Der Index enthält diese Person noch nicht. Führen Sie corpus index aus.",
    memberUnknown: "people.json enthält diese Person nicht.",
    noPeopleFileTitle: "Das Archiv hat keine people.json",
    noPeopleFileText:
      "Eine Gruppe enthält Personen aus people.json. Schreiben Sie die Datei mit diesem Befehl und übernehmen Sie dann Personen in der Warteschlange:",
    noEligiblePeople:
      "people.json enthält keine Person, die Sie übernommen haben. Übernehmen Sie zuerst eine Person in der Warteschlange.",
    openQueue:
      "Warteschlange der Personen in der klassischen Oberfläche öffnen",
    newGroupName: "Name der neuen Gruppe",
    createGroup: "Gruppe anlegen",
    groupName: "Name der Gruppe {name}",
    renameGroup: "Umbenennen",
    deleteGroup: "Gruppe {name} löschen",
    confirmDelete:
      "Gruppe {name} löschen? Die Personen bleiben in people.json.",
    confirmDeleteYes: "Löschen",
    cancel: "Abbrechen",
    membersOf: "Personen in der Gruppe {name}",
    removeMember: "{person} aus der Gruppe {name} entfernen",
    disputes: "Streitpunkte",
    disputesIntro:
      "Ein Streitpunkt ist ein Thema, über das die Personen streiten. Eine Gruppe, die einen Streitpunkt nennt, ist eine Seite dieses Streitpunkts.",
    noDisputes: "Es gibt keinen Streitpunkt.",
    newDisputeName: "Name des neuen Streitpunkts",
    createDispute: "Streitpunkt anlegen",
    disputeName: "Name des Streitpunkts {name}",
    disputeDescription: "Beschreibung des Streitpunkts {name}",
    deleteDispute: "Streitpunkt {name} löschen",
    confirmDeleteDispute:
      "Streitpunkt {name} löschen? Der Server lehnt das ab, solange eine Gruppe ihn nennt.",
    groupDescription: "Beschreibung der Gruppe {name}",
    saveDescription: "Beschreibung speichern",
    groupDispute: "Streitpunkt der Gruppe {name}",
    noDispute: "Kein Streitpunkt",
    groupColour: "Farbe der Gruppe {name}",
    noColour: "Keine Farbe",
    saveChoice: "Speichern",
    moveUp: "Gruppe {name} nach oben verschieben",
    moveDown: "Gruppe {name} nach unten verschieben",
    up: "Nach oben",
    down: "Nach unten",
    sidesOf: "Seiten des Streitpunkts {name}",
    noSides: "Keine Gruppe nennt diesen Streitpunkt.",
    otherGroups: "Weitere Gruppen",
    colour_blue: "Blau",
    colour_orange: "Orange",
    colour_green: "Grün",
    colour_red: "Rot",
    colour_purple: "Lila",
    colour_brown: "Braun",
    colour_pink: "Rosa",
    colour_grey: "Grau",
    changeSaved: "Die Änderung ist gespeichert.",
    undoLastChange: "Letzte Änderung rückgängig machen",
    changeRefused: "Der Server hat die Änderung nicht ausgeführt",
    notes: "Notizen",
    notesIntro:
      "Eine Notiz ist Ihr Text zu einer Sache, die außerhalb des Archivs endete. Eine Notiz schließt eine Verpflichtung nur, wenn sie einen Ausgang hat. Eine Notiz, die Sie nach der letzten Erstellung des Index geschrieben haben, erscheint hier nach der nächsten Erstellung.",
    loadingNotes: "Die Notizen werden geladen.",
    notesErrorTitle: "Die Notizen wurden nicht geladen",
    notesWithoutOutcome: "Notizen ohne Ausgang",
    notesWithOutcome: "Notizen mit Ausgang",
    showAllNotes: "Alle Notizen anzeigen",
    noNotes: "Das Archiv hat keine Notiz.",
    noOpenNotes: "Jede Notiz hat einen Ausgang.",
    indexOlder: "Der Index ist älter als die Notizen.",
    indexOlderEffect:
      "Die Ausgänge sind gespeichert. Die Zeitleiste und die Abfrage zeigen sie, nachdem der Index erstellt wurde.",
    buildIndex: "Index erstellen",
    buildingIndex: "Der Server erstellt den Index.",
    indexBuildRefused: "Der Server hat den Index nicht erstellt",
    citingRecords: "Einträge, die dieses Zitat nennen",
    notCited:
      "Kein Eintrag nennt dieses Zitat. Sie können trotzdem einen Ausgang setzen.",
    noteOn: "Datum der Notiz",
    noteMedium: "Medium",
    noteParticipants: "Beteiligte",
    openSource: "Datei {file} der Einheit {unit} öffnen",
    outcomeOf: "Ausgang der Notiz: {note}",
    noOutcome: "Kein Ausgang",
    outcomeSaved: "Der Ausgang ist gespeichert.",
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

// The name of a colour of a group. A colour that the page has no text for
// shows as the server names it.
export function colourName(colour: string, t: Translate): string {
  const key = `colour_${colour}`;
  return key in TEXTS.en ? t(key as TextKey) : colour;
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
