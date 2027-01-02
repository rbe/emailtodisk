import { type ComponentType, useEffect, useMemo } from "react";
import { Shell, Sidebar } from "@rbe/orgme-ui";
import { type Language, translator } from "./language";
import { LanguageSwitch, useLanguage } from "./LanguageSwitch";
import { ChronologyPage } from "./chronology/ChronologyPage";
import { GroupsPage } from "./groups/GroupsPage";
import { NotesPage } from "./notes/NotesPage";
import { SignedOutNotice, SignOutLink } from "./Login";
import { StaleIndex } from "./StaleIndex";
import { ImportPage } from "./import/ImportPage";
import { OverviewPage } from "./overview/OverviewPage";
import { navGroups } from "./package";
import { PeoplePage } from "./people/PeoplePage";
import { PersonPage } from "./person/PersonPage";
import { QueryPage } from "./query/QueryPage";
import { QueuePage } from "./queue/QueuePage";
import { RedoPage } from "./redo/RedoPage";
import { TimelinePage } from "./timeline/TimelinePage";
import { UnitPage } from "./unit/UnitPage";

// The server serves this page at each of these paths (ADR-0009, ADR-0016).
// Each other path shows the overview.
const PAGES: Record<string, ComponentType<{ language: Language }>> = {
  "/groups": GroupsPage,
  "/notes": NotesPage,
  "/timeline": TimelinePage,
  "/query": QueryPage,
  "/unit": UnitPage,
  "/redo": RedoPage,
  "/import": ImportPage,
  "/people": PeoplePage,
  "/person": PersonPage,
  "/queue": QueuePage,
  "/chronology": ChronologyPage,
};

// The group of the UI package, and the two pages that only the own page has.
function ownNavGroup(language: Language) {
  const t = translator(language);
  const group = navGroups[language];
  return {
    ...group,
    items: [
      ...group.items.map((item) => ({ ...item, href: `/${item.href}` })),
      { id: "emailtodisk-redo", label: t("redo"), href: "/redo" },
      { id: "emailtodisk-import", label: t("import"), href: "/import" },
    ],
  };
}

// The page of corpus serve on its own: the bar of the design package with only
// this group (ADR-0026 decision 6 of rbe/orgme). Inside OrgMe,
// src/package.tsx shows the same pages in the shell of OrgMe.
export function App() {
  const [language, choose] = useLanguage();
  const t = useMemo(() => translator(language), [language]);
  const group = useMemo(() => ownNavGroup(language), [language]);
  const path = window.location.pathname;
  const Page = PAGES[path] ?? OverviewPage;
  const currentPath = path in PAGES ? path : "/";
  const currentId = group.items.find((item) => item.href === currentPath)?.id;

  useEffect(() => {
    document.documentElement.lang = language;
  }, [language]);

  return (
    <>
      <a className="skip" href="#main">
        {t("skipToContent")}
      </a>
      <Shell
        title={group.title}
        labels={{
          openMenu: t("openMenu"),
          closeMenu: t("closeMenu"),
          navigation: t("navigation"),
        }}
        sidebar={(closeDrawer) => (
          <Sidebar
            brand={t("appName")}
            groups={[group]}
            currentId={currentId}
            onNavigate={closeDrawer}
            footer={
              <>
                <LanguageSwitch language={language} choose={choose} t={t} />
                <SignOutLink t={t} />
              </>
            }
          />
        )}
      >
        <div id="main" className="emailtodisk-ui" tabIndex={-1}>
          <SignedOutNotice t={t} />
          <StaleIndex t={t} />
          <Page language={language} />
        </div>
      </Shell>
    </>
  );
}
