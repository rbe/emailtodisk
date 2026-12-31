import { useMemo, useState } from "react";
import { useApiBase } from "../apiBase";
import { Failed } from "../Failed";
import { type Language, translator } from "../language";
import { valueName } from "../valueNames";
import { PeopleCounts } from "./PeopleCounts";
import { PersonEditor } from "./PersonEditor";
import { UndoBar, WriteFailed, type WriteLabel } from "./UndoBar";
import { type Selection, findRow, rowKey, rowMatches } from "./directory";
import { usePeopleList } from "./usePeopleList";
import { usePeopleWrite } from "./usePeopleWrite";

// The directory of people.json and the editor of one entry. Each write
// reloads the directory and keeps the editor on the entry that the write kept.
export function PeoplePage({ language }: { language: Language }) {
  const t = useMemo(() => translator(language), [language]);
  const apiBase = useApiBase();
  const { list, reload, refresh } = usePeopleList(apiBase);
  const control = usePeopleWrite<WriteLabel>(apiBase, refresh);
  const [needle, setNeedle] = useState("");
  const [selected, choose] = useState<Selection | null>(null);

  if (list.phase === "failed") {
    return (
      <Failed
        title="peopleErrorTitle"
        status={list.status}
        message={list.message}
        reload={reload}
        t={t}
      />
    );
  }
  if (list.phase === "loading") {
    return (
      <>
        <h1>{t("peopleNav")}</h1>
        <p role="status">{t("loadingPeople")}</p>
      </>
    );
  }

  const rows = list.state.directory;
  const shown = rows.filter((row) => rowMatches(row, needle));
  // The open entry is the one that the directory still holds. An entry that
  // a write removed closes the editor.
  const open = selected ? findRow(rows, selected.name, selected.status) : null;
  return (
    <>
      <h1>{t("peopleNav")}</h1>
      <p className="caption">{t("peopleIntro")}</p>
      <PeopleCounts state={list.state} t={t} />
      {control.failure ? <WriteFailed failure={control.failure} t={t} /> : null}
      <UndoBar control={control} t={t} />
      <div className="people-panes">
        <section className="people-list" aria-label={t("peopleDirectory")}>
          <label>
            {t("peopleSearch")}
            <input
              type="search"
              autoComplete="off"
              placeholder={t("peopleSearchExample")}
              value={needle}
              onChange={(event) => setNeedle(event.target.value)}
            />
          </label>
          {rows.length === 0 ? (
            <p className="empty">{t("peopleEmpty")}</p>
          ) : shown.length === 0 ? (
            <p className="muted">{t("peopleNoMatch")}</p>
          ) : (
            <ul className="directory">
              {shown.map((row) => (
                <li key={rowKey(row)}>
                  <button
                    type="button"
                    className="secondary person-row"
                    aria-pressed={open === row}
                    onClick={() =>
                      choose({ name: row.name, status: row.status })
                    }
                  >
                    <span className="badge">{valueName(row.status, t)}</span>{" "}
                    <span className="who-name">{row.name}</span>{" "}
                    <span className="muted">{row.mentions}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </section>
        <div className="people-detail">
          {open ? (
            <PersonEditor
              key={`${rowKey(open)}|${list.revision}`}
              row={open}
              rows={rows}
              statuses={list.statuses}
              control={control}
              choose={choose}
              t={t}
            />
          ) : (
            <p className="muted">{t("peopleSelect")}</p>
          )}
        </div>
      </div>
    </>
  );
}
