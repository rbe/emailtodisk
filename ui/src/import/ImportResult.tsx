import type { ImportAnswer } from "../api";
import type { Translate } from "../language";
import type { ImportControl } from "./useImport";

function metaText(result: ImportAnswer, t: Translate): string {
  const count = result.created.length;
  const processed = result.processed ? ` ${t("importProcessed")}` : "";
  return count
    ? `${t("importNew", { count })}${processed} ${t("importRebuildHint")}`
    : `${t("importNothingNew")}${processed}`;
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
  const { result, failure, running } = control;
  return (
    <>
      {running ? (
        <p className="saved" role="status">
          {t("importing")}
        </p>
      ) : null}
      {failure ? (
        <section className="notice" role="alert">
          <h2>{t("importFailed")}</h2>
          <p>
            {failure.status
              ? t("errorStatus", { status: failure.status })
              : t("errorNoAnswer")}
          </p>
          {failure.message ? <p>{failure.message}</p> : null}
        </section>
      ) : null}
      <section aria-label={t("importResult")}>
        <p className="caption" role="status">
          {result ? metaText(result, t) : t("importNothingYet")}
        </p>
        {result ? (
          <>
            <ul className="files">
              {result.created.map((path) => (
                <li key={path} className="path">
                  {path}
                </li>
              ))}
            </ul>
            <pre className="excerpt">
              {String(result.log ?? "").trim() || t("importDone")}
            </pre>
          </>
        ) : null}
      </section>
    </>
  );
}
