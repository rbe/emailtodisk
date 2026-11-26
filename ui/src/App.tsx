import { useEffect, useMemo, useState } from "react";
import {
  LANGUAGES,
  type Language,
  initialLanguage,
  rememberLanguage,
  translator,
} from "./language";
import { OverviewPage } from "./overview/OverviewPage";

export function App() {
  const [language, setLanguage] = useState<Language>(initialLanguage);
  const t = useMemo(() => translator(language), [language]);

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
          <a href="/" aria-current="page">
            {t("overview")}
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
        <OverviewPage language={language} />
      </main>
    </>
  );
}
