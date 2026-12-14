import { useState } from "react";
import type { DirectoryRow } from "../api";
import type { Translate } from "../language";
import {
  type Selection,
  mergeCandidates,
  mergeSides,
  rowMatches,
} from "./directory";
import type { PeopleWrite } from "./usePeopleWrite";
import type { WriteLabel } from "./UndoBar";

function otherNames(row: DirectoryRow): string {
  return (row.aliases ?? [])
    .filter((alias) => alias !== row.name)
    .slice(0, 4)
    .join(" · ");
}

// Folds the open spelling into a kept person, or a kept person's other
// spelling into the open one. The editor then stays on the kept person.
export function MergePanel({
  open,
  rows,
  control,
  choose,
  refuse,
  t,
}: {
  open: Selection;
  rows: readonly DirectoryRow[];
  control: PeopleWrite<WriteLabel>;
  choose: (selection: Selection) => void;
  refuse: () => void;
  t: Translate;
}) {
  const [needle, setNeedle] = useState("");
  const shown = mergeCandidates(rows, open).filter((row) =>
    rowMatches(row, needle),
  );

  function merge(name: string): void {
    const sides = mergeSides(rows, open, name);
    if (!sides) {
      refuse();
      return;
    }
    void control.write(
      "merge",
      { ...sides },
      { kind: "merged", ...sides },
      () => choose({ name: sides.target, status: "kept" }),
    );
  }

  return (
    <div className="picker merge-panel">
      <h3>{t("peopleMergeHeading")}</h3>
      <p className="caption">{t("peopleMergeIntro")}</p>
      <label>
        {t("peopleSearchPeople")}
        <input
          type="search"
          autoComplete="off"
          placeholder={t("peopleSearchPeopleExample")}
          value={needle}
          onChange={(event) => setNeedle(event.target.value)}
        />
      </label>
      {shown.length === 0 ? (
        <p className="muted">{t("peopleNoMatch")}</p>
      ) : (
        <ul className="directory">
          {shown.map((row) => (
            <li key={`${row.kind}|${row.name}|${row.status}`}>
              <span className="badge">{row.status}</span>
              <span className="who-name">{row.name}</span>
              <button
                type="button"
                className="merge"
                aria-label={`${t("peopleMerge")} ${row.name}`}
                disabled={control.busy}
                onClick={() => merge(row.name)}
              >
                {t("peopleMerge")}
              </button>
              {otherNames(row) ? (
                <span className="muted">{otherNames(row)}</span>
              ) : null}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
