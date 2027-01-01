// The UI package of corpus serve (docs/adr/ADR-2026-12-13-r22.md, rule 9 of the
// contract of rbe/orgme-contract). OrgMe imports "emailtodisk/ui". The
// consumer provides react, react-dom, @rbe/orgme-contract, and @rbe/orgme-ui.
// The package loads the colour variables of @rbe/orgme-ui. The fonts come
// with "@rbe/orgme-ui/styles.css" of the consumer.
import type {
  SubsystemNavGroup,
  SubsystemPageProps,
  SubsystemRoute,
  SubsystemUiPackage,
} from "@rbe/orgme-contract";
import { type ComponentType, useMemo } from "react";
import "@rbe/orgme-ui/tokens.css";
import { StaleIndex } from "./StaleIndex";
import { ApiBase } from "./apiBase";
import { ReadShellPersons } from "./shellPersons";
import { type Language, type TextKey, translator } from "./language";
import { LanguageSwitch, useLanguage } from "./LanguageSwitch";
import { ChronologyPage } from "./chronology/ChronologyPage";
import { GroupsPage } from "./groups/GroupsPage";
import { NotesPage } from "./notes/NotesPage";
import { OverviewPage } from "./overview/OverviewPage";
import { PeoplePage } from "./people/PeoplePage";
import { PersonPage } from "./person/PersonPage";
import { QueryPage } from "./query/QueryPage";
import { QueuePage } from "./queue/QueuePage";
import { TimelinePage } from "./timeline/TimelinePage";
import { UnitPage } from "./unit/UnitPage";
import "./styles.css";

// One page of the package: the API of the shell and the page. The shell owns
// the navigation, the body, and the language. Without a language of the shell,
// the page has its own switch.
function packagePage(
  Page: ComponentType<{ language: Language }>,
): ComponentType<SubsystemPageProps> {
  function PackagePage({
    apiBase,
    language: ofShell,
    persons,
  }: SubsystemPageProps) {
    const [chosen, choose] = useLanguage();
    const language = ofShell ?? chosen;
    const t = useMemo(() => translator(language), [language]);
    return (
      <ApiBase.Provider value={apiBase}>
        <div className="emailtodisk-ui" lang={language}>
          {!ofShell && (
            <LanguageSwitch language={language} choose={choose} t={t} />
          )}
          <StaleIndex t={t} />
          <ReadShellPersons.Provider value={persons ?? null}>
            <Page language={language} />
          </ReadShellPersons.Provider>
        </div>
      </ApiBase.Provider>
    );
  }
  return PackagePage;
}

export const OverviewPackagePage = packagePage(OverviewPage);
export const GroupsPackagePage = packagePage(GroupsPage);
export const NotesPackagePage = packagePage(NotesPage);
export const TimelinePackagePage = packagePage(TimelinePage);
export const QueryPackagePage = packagePage(QueryPage);
export const UnitPackagePage = packagePage(UnitPage);
export const PeoplePackagePage = packagePage(PeoplePage);
export const PersonPackagePage = packagePage(PersonPage);
export const QueuePackagePage = packagePage(QueuePage);
export const ChronologyPackagePage = packagePage(ChronologyPage);

/** The pages of corpus serve. Each path is relative to the mount place. */
export const routes: SubsystemRoute[] = [
  { path: "", Page: OverviewPackagePage },
  { path: "groups", Page: GroupsPackagePage },
  { path: "notes", Page: NotesPackagePage },
  { path: "timeline", Page: TimelinePackagePage },
  { path: "query", Page: QueryPackagePage },
  { path: "people", Page: PeoplePackagePage },
  { path: "queue", Page: QueuePackagePage },
  { path: "chronology", Page: ChronologyPackagePage },
  // No item in the sidebar: a unit is reached by a link.
  { path: "unit", Page: UnitPackagePage },
  // No item either: a person is reached by a link of the overview.
  { path: "person", Page: PersonPackagePage },
];

/** The group of corpus serve in the sidebar. Each href is relative to the mount place. */
function navGroupIn(language: Language): SubsystemNavGroup {
  const t = translator(language);
  const item = (id: string, label: TextKey, href: string) => ({
    id: `emailtodisk-${id}`,
    label: t(label),
    href,
  });
  return {
    id: "emailtodisk",
    title: "EmailToDisk",
    items: [
      item("overview", "overview", ""),
      item("groups", "groups", "groups"),
      item("notes", "notes", "notes"),
      item("timeline", "timeline", "timeline"),
      item("query", "query", "query"),
      item("people", "peopleNav", "people"),
      item("queue", "queueNav", "queue"),
      item("chronology", "chronology", "chronology"),
    ],
  };
}

export const navGroups = { de: navGroupIn("de"), en: navGroupIn("en") };

/** The group for a shell without languages. */
export const navGroup = navGroups.de;

/** The whole package, for a shell that takes the exports as one value. */
export const emailtodiskUi: SubsystemUiPackage = {
  navGroup,
  navGroups,
  routes,
};
