import type { ImportAnswer } from "../api";
import type { Translate } from "../language";
import type { ImportControl } from "./useImport";

function metaText(
  result: ImportAnswer,
  summarizes: boolean,
  t: Translate,
): string {
  const count = result.created.length;
  const steps = summarizes ? "importProcessed" : "importConverted";
  const processed = result.processed ? ` ${t(steps)}` : "";
  const stopped = result.stopped ? `${t("importStopped")} ` : "";
  return count
    ? `${stopped}${t("importNew", { count })}${processed} ${t("importRebuildHint")}`
    : `${stopped}${t("importNothingNew")}${processed}`;
}

// What the last import did: the paths of the new units and the log of the
// server. The page counts nothing but the list of paths.
export function ImportResult({
  control,
  t,
}: {
  control: ImportControl;
  t: Translate;
}) {
  const { failure, running } = control;
  const result = control.job?.result ?? null;
  const log = control.job?.log.trim() ?? "";
  return (
    <>
      {failure ? (
        <section className="notice" role="alert">
          {running ? null : <h2>{t("importFailed")}</h2>}
          {failure.status === null ? null : (
            <p>
              {failure.status
                ? t("errorStatus", { status: failure.status })
                : t("errorNoAnswer")}
            </p>
          )}
          {failure.message ? <p>{failure.message}</p> : null}
        </section>
      ) : null}
      <section aria-label={t("importResult")}>
        <p className="caption" role="status">
          {result
            ? metaText(result, control.place.summarizes, t)
            : t("importNothingYet")}
        </p>
        {result ? (
          <ul className="files">
            {result.created.map((path) => (
              <li key={path} className="path">
                {path}
              </li>
            ))}
          </ul>
        ) : null}
        {result || log ? (
          <pre className="excerpt">{log || t("importDone")}</pre>
        ) : null}
      </section>
    </>
  );
}
