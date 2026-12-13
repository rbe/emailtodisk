import { type ReactNode, useMemo, useState } from "react";
import type { UnitDetail } from "../api";
import { useApiBase } from "../apiBase";
import { Failed } from "../Failed";
import { type Language, type Translate, translator } from "../language";
import { AnalysisTab } from "./AnalysisTab";
import { ContentsTab } from "./ContentsTab";
import { MessageTab } from "./MessageTab";
import { SaidLine } from "./SaidLine";
import { UnitHeader } from "./UnitHeader";
import { UnitTabs, panelId, tabId } from "./UnitTabs";
import { type TabName, startTab, unitPathFromLocation } from "./unitText";
import { type UnitControl, useUnit } from "./useUnit";

function Panel({
  name,
  current,
  children,
}: {
  name: TabName;
  current: TabName;
  children: ReactNode;
}) {
  return (
    <div
      role="tabpanel"
      id={panelId(name)}
      aria-labelledby={tabId(name)}
      hidden={current !== name}
      tabIndex={0}
    >
      {children}
    </div>
  );
}

// The unit, in three tabs. The reader's tab stays after a write, so a
// correction on the Analysis tab does not throw the reader back.
function UnitView({
  unit,
  control,
  language,
  t,
}: {
  unit: UnitDetail;
  control: UnitControl;
  language: Language;
  t: Translate;
}) {
  const [chosen, choose] = useState<TabName | null>(null);
  const current = chosen ?? startTab(unit);
  return (
    <>
      <UnitHeader unit={unit} t={t} />
      {control.said ? <SaidLine said={control.said} t={t} /> : null}
      <UnitTabs current={current} choose={choose} t={t} />
      <Panel name="message" current={current}>
        <MessageTab unit={unit} language={language} t={t} />
      </Panel>
      <Panel name="contents" current={current}>
        <ContentsTab unit={unit} active={current === "contents"} t={t} />
      </Panel>
      <Panel name="analysis" current={current}>
        <AnalysisTab unit={unit} control={control} t={t} />
      </Panel>
    </>
  );
}

function LoadedUnit({
  path,
  language,
  t,
}: {
  path: string;
  language: Language;
  t: Translate;
}) {
  const control = useUnit(useApiBase(), path);
  const { state } = control;
  if (state.phase === "loading") return <p role="status">{t("loadingUnit")}</p>;
  if (state.phase === "notFound") {
    return (
      <section className="notice">
        <h1>{t("unitNotFoundTitle")}</h1>
        <p>{t("unitNotFoundText")}</p>
        <p className="path">{path}</p>
        <p>
          <a href="query">{t("query")}</a>
        </p>
      </section>
    );
  }
  if (state.phase === "failed") {
    return (
      <Failed
        title="unitErrorTitle"
        status={state.status}
        message={state.message}
        reload={control.reload}
        t={t}
      />
    );
  }
  return (
    <UnitView unit={state.unit} control={control} language={language} t={t} />
  );
}

// The page of one unit, at /unit?path=<unit path>. A hit of the query and a
// record of the timeline link to it.
export function UnitPage({ language }: { language: Language }) {
  const t = useMemo(() => translator(language), [language]);
  const path = useMemo(() => unitPathFromLocation(), []);
  if (!path) {
    return (
      <section className="notice">
        <h1>{t("unitNoPathTitle")}</h1>
        <p>{t("unitNoPathText")}</p>
        <p>
          <a href="query">{t("query")}</a>
        </p>
      </section>
    );
  }
  return <LoadedUnit path={path} language={language} t={t} />;
}
