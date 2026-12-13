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
    timeline: "Timeline",
    timelineCaptionCentred:
      "Centred on the selected record. Other months are counts.",
    timelineCaptionLatest:
      "The latest month is open. Select a record to put it in the middle.",
    loadingTimeline: "Loading the timeline.",
    timelineErrorTitle: "The timeline did not load",
    noTimelineRecords: "No records in the index.",
    undated: "Undated",
    emptyStretch: "Nothing in this stretch.",
    recordFallback: "Record",
    selectedRecord: "Selected record",
    dateContradicted: "Date contradicts its quote. Filed as undated.",
    dateUnreadable:
      "“{date}” is not a date this archive reads. Filed as undated.",
    openDocument: "Open the document",
    reviewHidden: "hidden by review",
    reviewAmended: "amended by review",
    reviewAdded: "added by review",
    reviewWas: "was: {was}",
    fromEditedText: "from hand-corrected text",
    fromTranscript: "from a transcript",
    mayBeTranscript: "may be from a transcript",
    correct: "Correct",
    hide: "Hide",
    addedByReview: "Added by review: withdraw it from its unit.",
    fieldDate: "Date",
    fieldSubtype: "Subtype",
    fieldDescription: "Description",
    reasonLabel: "Reason",
    reasonOptional: "Reason (optional)",
    reasonHint: "why, in a few words",
    correctHelp:
      "Only the fields you change are sent. An empty date clears the date.",
    saveCorrection: "Save correction",
    hideRecord: "Hide this record",
    hideHelp:
      "A hidden record stays in analysis.json and in the index, flagged.",
    nothingChanged: "Nothing changed: edit a field first, or cancel.",
    correctionSaved: "Correction {number} saved.",
    correctionSavedState: "Correction {number} saved ({state}).",
    correctionRefused: "The server did not save the correction",
    noteRefused: "The server did not save the note",
    offChannel: "off-channel",
    outcomeNotStated: "outcome not stated",
    howItEnded: "How it ended",
    outcomeUnset: "not stated",
    outcome_responded: "responded",
    outcome_fulfilled: "fulfilled",
    outcome_refused: "refused",
    noQuoteForNote: "This record has no quote to attach a note to.",
    noteAgainst: "Against: {quote}",
    noteWhat: "What happened",
    noteWhen: "When",
    noteWhenHint: "YYYY, YYYY-MM or YYYY-MM-DD",
    noteWith: "With",
    noteWithHint: "names, comma separated",
    noteClosesHint:
      "A note closes the obligation only when it says how it ended.",
    saveNote: "Save note",
    badNoteDate:
      "“{value}” is not a date this archive reads. Write YYYY, YYYY-MM or YYYY-MM-DD (for example 2024-06-03).",
    noteSaved: "The note is saved.",
    notesOfRecord: "Notes on this record",
    edgesOfRecord: "Related records",
    edgeFrom: "from",
    edgeTo: "to",
    edgeRelation: "relation",
    edgeRefused: "refused",
    edgeReply: "in a reply",
    edgeModel: "confirmed by relate",
    edgeHeuristic: "candidate, not adjudicated",
    whoBy: "by {who}",
    whoSignedBy: "signed by {who}",
    whoTo: "to {who}",
    whoPublic: "to the public",
    whoOn: "on {when}",
    whoWhenUnknown: "when unknown",
    whoWhenUnreadable: "when unknown (“{value}” does not read as a date)",
    whoPassedOn: "passed on by {who}",
    whoPassedOnWhen: "passed on by {who} on {when}",
    whoAbout: "about {who}",
    whoCopyOf: "copy of {unit}, read from the same attachment",
    whoQuotedCopyOf: "quoted copy of {unit}",
    whoQuotedFrom: "quoted from {unit}",
    whoFromQuotedHistory: "from quoted history",
    whoMore: "and {count} more",
    whoUnknown: "unknown",
    whoUnknownWhy: "unknown ({why})",
    whoNothingStates: "nothing states one",
    whyAmbiguous: "the quote lies in more than one person's text",
    whyUnlocated: "the quote was not found in its file",
    whyNoSource: "the file it cites could not be read",
    partyDisputed: "disputed",
    partyAmbiguous: "ambiguous",
    partyShared: "shared name",
    partyUnresolved: "unresolved",
    evidenceUnknown: "unknown",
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
    timeline: "Zeitleiste",
    timelineCaptionCentred:
      "Auf den gewählten Eintrag zentriert. Die anderen Monate sind Zahlen.",
    timelineCaptionLatest:
      "Der letzte Monat ist offen. Wählen Sie einen Eintrag, um ihn in die Mitte zu setzen.",
    loadingTimeline: "Die Zeitleiste wird geladen.",
    timelineErrorTitle: "Die Zeitleiste wurde nicht geladen",
    noTimelineRecords: "Der Index enthält keine Einträge.",
    undated: "Ohne Datum",
    emptyStretch: "In diesem Abschnitt ist nichts.",
    recordFallback: "Eintrag",
    selectedRecord: "Gewählter Eintrag",
    dateContradicted:
      "Das Datum widerspricht seinem Zitat. Ohne Datum abgelegt.",
    dateUnreadable:
      "„{date}“ ist kein Datum, das dieses Archiv liest. Ohne Datum abgelegt.",
    openDocument: "Dokument öffnen",
    reviewHidden: "durch Prüfung ausgeblendet",
    reviewAmended: "durch Prüfung geändert",
    reviewAdded: "durch Prüfung ergänzt",
    reviewWas: "war: {was}",
    fromEditedText: "aus von Hand korrigiertem Text",
    fromTranscript: "aus einer Abschrift",
    mayBeTranscript: "möglicherweise aus einer Abschrift",
    correct: "Korrigieren",
    hide: "Ausblenden",
    addedByReview:
      "Durch Prüfung ergänzt: Nehmen Sie es in seiner Einheit zurück.",
    fieldDate: "Datum",
    fieldSubtype: "Unterart",
    fieldDescription: "Beschreibung",
    reasonLabel: "Grund",
    reasonOptional: "Grund (optional)",
    reasonHint: "warum, in wenigen Worten",
    correctHelp:
      "Es werden nur die Felder gesendet, die Sie ändern. Ein leeres Datum löscht das Datum.",
    saveCorrection: "Korrektur speichern",
    hideRecord: "Diesen Eintrag ausblenden",
    hideHelp:
      "Ein ausgeblendeter Eintrag bleibt in analysis.json und im Index, mit Markierung.",
    nothingChanged:
      "Nichts geändert: Ändern Sie zuerst ein Feld oder brechen Sie ab.",
    correctionSaved: "Korrektur {number} gespeichert.",
    correctionSavedState: "Korrektur {number} gespeichert ({state}).",
    correctionRefused: "Der Server hat die Korrektur nicht gespeichert",
    noteRefused: "Der Server hat die Notiz nicht gespeichert",
    offChannel: "außerhalb des Kanals",
    outcomeNotStated: "Ausgang nicht angegeben",
    howItEnded: "Wie es endete",
    outcomeUnset: "nicht angegeben",
    outcome_responded: "beantwortet",
    outcome_fulfilled: "erfüllt",
    outcome_refused: "abgelehnt",
    noQuoteForNote:
      "Dieser Eintrag hat kein Zitat, an das eine Notiz gehängt werden kann.",
    noteAgainst: "Zu: {quote}",
    noteWhat: "Was geschah",
    noteWhen: "Wann",
    noteWhenHint: "JJJJ, JJJJ-MM oder JJJJ-MM-TT",
    noteWith: "Mit",
    noteWithHint: "Namen, durch Komma getrennt",
    noteClosesHint:
      "Eine Notiz schließt die Verpflichtung nur, wenn sie sagt, wie es endete.",
    saveNote: "Notiz speichern",
    badNoteDate:
      "„{value}“ ist kein Datum, das dieses Archiv liest. Schreiben Sie JJJJ, JJJJ-MM oder JJJJ-MM-TT (zum Beispiel 2024-06-03).",
    noteSaved: "Die Notiz ist gespeichert.",
    notesOfRecord: "Notizen zu diesem Eintrag",
    edgesOfRecord: "Verwandte Einträge",
    edgeFrom: "von",
    edgeTo: "zu",
    edgeRelation: "Beziehung",
    edgeRefused: "abgelehnt",
    edgeReply: "in einer Antwort",
    edgeModel: "von relate bestätigt",
    edgeHeuristic: "Kandidat, nicht entschieden",
    whoBy: "von {who}",
    whoSignedBy: "unterschrieben von {who}",
    whoTo: "an {who}",
    whoPublic: "an die Öffentlichkeit",
    whoOn: "am {when}",
    whoWhenUnknown: "Zeitpunkt unbekannt",
    whoWhenUnreadable:
      "Zeitpunkt unbekannt („{value}“ lässt sich nicht als Datum lesen)",
    whoPassedOn: "weitergegeben von {who}",
    whoPassedOnWhen: "weitergegeben von {who} am {when}",
    whoAbout: "über {who}",
    whoCopyOf: "Kopie von {unit}, aus demselben Anhang gelesen",
    whoQuotedCopyOf: "zitierte Kopie von {unit}",
    whoQuotedFrom: "zitiert aus {unit}",
    whoFromQuotedHistory: "aus zitiertem Verlauf",
    whoMore: "und {count} weitere",
    whoUnknown: "unbekannt",
    whoUnknownWhy: "unbekannt ({why})",
    whoNothingStates: "nichts nennt eine Person",
    whyAmbiguous: "das Zitat liegt im Text von mehr als einer Person",
    whyUnlocated: "das Zitat wurde in seiner Datei nicht gefunden",
    whyNoSource: "die genannte Datei konnte nicht gelesen werden",
    partyDisputed: "umstritten",
    partyAmbiguous: "mehrdeutig",
    partyShared: "gemeinsamer Name",
    partyUnresolved: "nicht aufgelöst",
    evidenceUnknown: "unbekannt",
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
