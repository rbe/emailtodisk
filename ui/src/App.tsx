import { useEffect, useMemo, useState } from "react";
import {
  LANGUAGES,
  type Language,
  initialLanguage,
  rememberLanguage,
  translator,
} from "./language";
import { GroupsPage } from "./groups/GroupsPage";
import { NotesPage } from "./notes/NotesPage";
import { OverviewPage } from "./overview/OverviewPage";

// The server serves this page at each of these paths (ADR-0009, ADR-0016).
const GROUPS_PATH = "/groups";
const NOTES_PATH = "/notes";

function Page({ path, language }: { path: string; language: Language }) {
  if (path === GROUPS_PATH) return <GroupsPage language={language} />;
  if (path === NOTES_PATH) return <NotesPage language={language} />;
  return <OverviewPage language={language} />;
}

export function App() {
  const [language, setLanguage] = useState<Language>(initialLanguage);
  const t = useMemo(() => translator(language), [language]);
  const path = window.location.pathname;
  const onGroups = path === GROUPS_PATH;
  const onNotes = path === NOTES_PATH;

  useEffect(() => {
    document.documentElement.lang = language;
  }, [language]);

  function chooseLanguage(next: Language) {
    rememberLanguage(next);
    setLanguage(next);
  }

  return (
    <>
      <a className="skip" href="#main">
        {t("skipToContent")}
      </a>
      <header className="top">
        <p className="mark">{t("appName")}</p>
        <nav aria-label={t("navigation")}>
          <a href="/" aria-current={onGroups || onNotes ? undefined : "page"}>
            {t("overview")}
          </a>
          <a href={GROUPS_PATH} aria-current={onGroups ? "page" : undefined}>
            {t("groups")}
          </a>
          <a href={NOTES_PATH} aria-current={onNotes ? "page" : undefined}>
            {t("notes")}
          </a>
          <a href="/classic">{t("classicUi")}</a>
        </nav>
        <div className="languages" role="group" aria-label={t("language")}>
          {LANGUAGES.map((code) => (
            <button
              key={code}
              type="button"
              lang={code}
              aria-pressed={code === language}
              onClick={() => chooseLanguage(code)}
            >
              {t(code === "de" ? "german" : "english")}
            </button>
          ))}
        </div>
      </header>
      <main id="main" tabIndex={-1}>
        <Page path={path} language={language} />
      </main>
    </>
  );
}
