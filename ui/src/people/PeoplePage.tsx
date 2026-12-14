import { useMemo, useState } from "react";
import { useApiBase } from "../apiBase";
import { Failed } from "../Failed";
import { type Language, type Translate, translator } from "../language";
import { PersonEditor } from "./PersonEditor";
import { UndoBar, WriteFailed, type WriteLabel } from "./UndoBar";
import { type Selection, findRow, rowKey, rowMatches } from "./directory";
import { usePeopleList } from "./usePeopleList";
import { usePeopleWrite } from "./usePeopleWrite";
import type { PeopleState } from "../api";

function Counts({ state, t }: { state: PeopleState; t: Translate }) {
  return (
    <p className="caption">
      {t("peopleCounts", {
        queue: state.queue,
        people: state.people,
        review: state.review,
        ignore: state.ignore,
        distinct: state.distinct,
        topics: state.topics,
      })}
    </p>
  );
}

// The List of the classic UI: the directory of people.json and the editor of
// one entry. Each write reloads the directory and keeps the editor on the
// entry that the write kept.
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
      <Counts state={list.state} t={t} />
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
                    <span className="badge">{row.status}</span>{" "}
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
