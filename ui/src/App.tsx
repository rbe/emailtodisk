import { useEffect, useMemo } from "react";
import { type Language, translator } from "./language";
import { LanguageSwitch, useLanguage } from "./LanguageSwitch";
import { ChronologyPage } from "./chronology/ChronologyPage";
import { GroupsPage } from "./groups/GroupsPage";
import { NotesPage } from "./notes/NotesPage";
import { StaleIndex } from "./StaleIndex";
import { ImportPage } from "./import/ImportPage";
import { OverviewPage } from "./overview/OverviewPage";
import { PeoplePage } from "./people/PeoplePage";
import { PersonPage } from "./person/PersonPage";
import { QueryPage } from "./query/QueryPage";
import { QueuePage } from "./queue/QueuePage";
import { RedoPage } from "./redo/RedoPage";
import { TimelinePage } from "./timeline/TimelinePage";
import { UnitPage } from "./unit/UnitPage";

// The server serves this page at each of these paths (ADR-0009, ADR-0016).
const GROUPS_PATH = "/groups";
const NOTES_PATH = "/notes";
const TIMELINE_PATH = "/timeline";
const QUERY_PATH = "/query";
const UNIT_PATH = "/unit";
const REDO_PATH = "/redo";
const IMPORT_PATH = "/import";
const PEOPLE_PATH = "/people";
const PERSON_PATH = "/person";
const QUEUE_PATH = "/queue";
const CHRONOLOGY_PATH = "/chronology";

function Page({ path, language }: { path: string; language: Language }) {
  if (path === GROUPS_PATH) return <GroupsPage language={language} />;
  if (path === NOTES_PATH) return <NotesPage language={language} />;
  if (path === TIMELINE_PATH) return <TimelinePage language={language} />;
  if (path === QUERY_PATH) return <QueryPage language={language} />;
  if (path === UNIT_PATH) return <UnitPage language={language} />;
  if (path === REDO_PATH) return <RedoPage language={language} />;
  if (path === IMPORT_PATH) return <ImportPage language={language} />;
  if (path === PEOPLE_PATH) return <PeoplePage language={language} />;
  if (path === PERSON_PATH) return <PersonPage language={language} />;
  if (path === QUEUE_PATH) return <QueuePage language={language} />;
  if (path === CHRONOLOGY_PATH) return <ChronologyPage language={language} />;
  return <OverviewPage language={language} />;
}

// The page of corpus serve on its own. Inside OrgMe, src/package.tsx shows
// the same pages without this header.
export function App() {
  const [language, choose] = useLanguage();
  const t = useMemo(() => translator(language), [language]);
  const path = window.location.pathname;
  const onGroups = path === GROUPS_PATH;
  const onNotes = path === NOTES_PATH;
  const onTimeline = path === TIMELINE_PATH;
  const onQuery = path === QUERY_PATH;
  const onUnit = path === UNIT_PATH;
  const onRedo = path === REDO_PATH;
  const onImport = path === IMPORT_PATH;
  const onPeople = path === PEOPLE_PATH;
  const onPerson = path === PERSON_PATH;
  const onQueue = path === QUEUE_PATH;
  const onChronology = path === CHRONOLOGY_PATH;

  useEffect(() => {
    document.documentElement.lang = language;
  }, [language]);

  return (
    <div className="emailtodisk-ui">
      <a className="skip" href="#main">
        {t("skipToContent")}
      </a>
      <header className="top">
        <p className="mark">{t("appName")}</p>
        <nav aria-label={t("navigation")}>
          <a
            href="/"
            aria-current={
              onGroups ||
              onNotes ||
              onTimeline ||
              onQuery ||
              onUnit ||
              onRedo ||
              onImport ||
              onPeople ||
              onPerson ||
              onQueue ||
              onChronology
                ? undefined
                : "page"
            }
          >
            {t("overview")}
          </a>
          <a href={GROUPS_PATH} aria-current={onGroups ? "page" : undefined}>
            {t("groups")}
          </a>
          <a href={NOTES_PATH} aria-current={onNotes ? "page" : undefined}>
            {t("notes")}
          </a>
          <a
            href={TIMELINE_PATH}
            aria-current={onTimeline ? "page" : undefined}
          >
            {t("timeline")}
          </a>
          <a href={QUERY_PATH} aria-current={onQuery ? "page" : undefined}>
            {t("query")}
          </a>
          <a href={PEOPLE_PATH} aria-current={onPeople ? "page" : undefined}>
            {t("peopleNav")}
          </a>
          <a href={QUEUE_PATH} aria-current={onQueue ? "page" : undefined}>
            {t("queueNav")}
          </a>
          <a
            href={CHRONOLOGY_PATH}
            aria-current={onChronology ? "page" : undefined}
          >
            {t("chronology")}
          </a>
          <a href={REDO_PATH} aria-current={onRedo ? "page" : undefined}>
            {t("redo")}
          </a>
          <a href={IMPORT_PATH} aria-current={onImport ? "page" : undefined}>
            {t("import")}
          </a>
          <a href="/classic">{t("classicUi")}</a>
        </nav>
        <LanguageSwitch language={language} choose={choose} t={t} />
      </header>
      <main id="main" tabIndex={-1}>
        <StaleIndex t={t} />
        <Page path={path} language={language} />
      </main>
    </div>
  );
}
