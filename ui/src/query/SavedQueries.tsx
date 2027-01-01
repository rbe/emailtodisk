import { useState } from "react";
import type { Translate } from "../language";
import type { QueryControl } from "./useQueryPage";

function NoticeLine({
  notice,
  t,
}: {
  notice: NonNullable<QueryControl["notice"]>;
  t: Translate;
}) {
  if (notice.kind === "saved") {
    return <p role="status">{t("querySaved", { name: notice.name })}</p>;
  }
  if (notice.kind === "unnamed") {
    return <p role="alert">{t("nameTheQuery")}</p>;
  }
  return (
    <div className="refused" role="alert">
      <p>
        <strong>{t("querySaveRefused")}</strong>
      </p>
      <p>
        {notice.status
          ? t("errorStatus", { status: notice.status })
          : t("errorNoAnswer")}
      </p>
      {notice.message ? <p>{notice.message}</p> : null}
    </div>
  );
}

// The named questions of the archive: save the form under a name, or put a
// saved question in the form and ask it.
export function SavedQueries({
  control,
  t,
}: {
  control: QueryControl;
  t: Translate;
}) {
  const [name, setName] = useState("");
  const [picked, setPicked] = useState("");
  const { names } = control.saved;
  const chosen = names.includes(picked) ? picked : (names[0] ?? "");
  return (
    <details className="more-filters">
      <summary>{t("savedQueries")}</summary>
      {control.savedFailure ? (
        <p role="alert">
          {t("savedNotLoaded")}{" "}
          {control.savedFailure.status
            ? t("errorStatus", { status: control.savedFailure.status })
            : t("errorNoAnswer")}{" "}
          {control.savedFailure.message}
        </p>
      ) : null}
      <div className="row tight">
        <label>
          {t("newQueryName")}
          <input
            type="text"
            autoComplete="off"
            placeholder="payments"
            value={name}
            onChange={(event) => setName(event.target.value)}
          />
        </label>
        <button
          type="button"
          className="secondary"
          onClick={() => control.save(name)}
        >
          {t("addQuery")}
        </button>
      </div>
      <p className="caption">{t("saveNameHint")}</p>
      {control.notice ? <NoticeLine notice={control.notice} t={t} /> : null}
      <div className="row tight">
        <label>
          {t("savedList")}
          <select
            value={chosen}
            onChange={(event) => setPicked(event.target.value)}
          >
            {names.map((saved) => (
              <option key={saved} value={saved}>
                {saved}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          className="secondary"
          disabled={!chosen}
          onClick={() => control.load(chosen)}
        >
          {t("loadQuery")}
        </button>
      </div>
      {names.length === 0 ? (
        <p className="muted">{t("noSavedQueries")}</p>
      ) : null}
    </details>
  );
}
