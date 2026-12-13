import { useMemo } from "react";
import { useApiBase } from "../apiBase";
import { Failed } from "../Failed";
import { type Language, type Translate, translator } from "../language";
import { AddUnit } from "./AddUnit";
import { RedoUnitRow } from "./RedoUnitRow";
import { type RedoControl, type RedoStatus, useRedo } from "./useRedo";

function statusText(status: RedoStatus, t: Translate): string {
  if (status.kind === "converting") return t("redoConverting");
  if (status.kind === "summarizing") return t("redoSummarizing");
  if (status.kind === "summarized") return t("redoSummarized");
  if (status.kind === "removed") return t("redoRemoved");
  if (status.kind === "indexRebuilt")
    return t("redoIndexRebuilt", { units: status.units });
  const done = t(status.failed ? "redoConvertFailed" : "redoConverted");
  return status.message ? `${done} ${status.message}` : done;
}

function Outcome({ control, t }: { control: RedoControl; t: Translate }) {
  const { failure, status } = control;
  if (failure) {
    return (
      <section className="notice" role="alert">
        <h2>{t("redoActionFailed")}</h2>
        <p>
          {failure.status
            ? t("errorStatus", { status: failure.status })
            : t("errorNoAnswer")}
        </p>
        {failure.message ? <p>{failure.message}</p> : null}
      </section>
    );
  }
  return status ? (
    <p className="saved" role="status">
      {statusText(status, t)}
    </p>
  ) : null;
}

export function RedoPage({ language }: { language: Language }) {
  const t = useMemo(() => translator(language), [language]);
  const control = useRedo(useApiBase());
  const { list } = control;
  if (list.phase === "failed") {
    return (
      <Failed
        title="redoErrorTitle"
        status={list.status}
        message={list.message}
        reload={control.reload}
        t={t}
      />
    );
  }
  return (
    <>
      <h1>{t("redo")}</h1>
      <p className="caption">{t("redoIntro")}</p>
      <AddUnit control={control} t={t} />
      <Outcome control={control} t={t} />
      {list.phase === "loading" ? (
        <p role="status">{t("loadingRedo")}</p>
      ) : list.units.length === 0 ? (
        <p className="empty">{t("redoEmpty")}</p>
      ) : (
        <>
          <p className="caption">
            {t("redoUnitsCount", { count: list.units.length })}
          </p>
          <ul className="jobs">
            {list.units.map((unit) => (
              <RedoUnitRow
                key={unit.path}
                unit={unit}
                control={control}
                t={t}
              />
            ))}
          </ul>
        </>
      )}
    </>
  );
}
