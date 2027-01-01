import { type KeyboardEvent, useState } from "react";
import type { DirectoryRow } from "../api";
import type { Translate } from "../language";
import { valueName } from "../valueNames";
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

// "editor": folds the open spelling into a kept person, or a kept person's
// other spelling into the open one, and the editor stays on the kept person.
// "queue": folds the open name of the Queue into the chosen person, and only
// people are offered.
export type MergeMode = "editor" | "queue";

function sidesFor(
  mode: MergeMode,
  rows: readonly DirectoryRow[],
  open: Selection,
  clicked: string,
) {
  if (mode === "editor") return mergeSides(rows, open, clicked);
  return clicked && clicked !== open.name
    ? { source: open.name, target: clicked }
    : null;
}

export function MergePanel({
  open,
  openName,
  leave,
  rows,
  control,
  choose,
  refuse,
  t,
  mode = "editor",
}: {
  open: Selection;
  // The name of the open entry when the merge goes out, which a rename that
  // waits before it can change.
  openName?: () => string;
  // Says whether the editor may go: everything in it is stored.
  leave?: () => Promise<boolean>;
  rows: readonly DirectoryRow[];
  control: PeopleWrite<WriteLabel>;
  choose?: (selection: Selection) => void;
  refuse: () => void;
  t: Translate;
  mode?: MergeMode;
}) {
  const [needle, setNeedle] = useState("");
  // The person that the reader clicked in the list of the Queue.
  const [picked, setPicked] = useState("");
  const [needsPick, setNeedsPick] = useState(false);
  const queue = mode === "queue";
  const shown = mergeCandidates(rows, open)
    .filter((row) => !queue || row.kind === "person")
    .filter((row) => rowMatches(row, needle));

  async function merge(name: string): Promise<void> {
    const sides = sidesFor(mode, rows, open, name);
    if (!sides) {
      refuse();
      return;
    }
    if (leave && !(await leave())) return;
    const now = (side: string) =>
      side === open.name && openName ? openName() : side;
    const named = () => ({
      source: now(sides.source),
      target: now(sides.target),
    });
    void control.write(
      "merge",
      named,
      () => ({ kind: "merged", ...named() }),
      () => choose?.({ name: now(sides.target), status: "kept" }),
    );
  }

  // Enter in the search merges when one person is left. Otherwise it repeats
  // the pick of the reader.
  function onEnter(event: KeyboardEvent<HTMLInputElement>): void {
    if (!queue || event.key !== "Enter") return;
    event.preventDefault();
    const only = shown.length === 1 ? shown[0] : undefined;
    if (only) {
      void merge(only.name);
    } else if (picked && picked !== open.name) {
      void merge(picked);
    } else {
      setNeedsPick(true);
    }
  }

  return (
    <div className="picker merge-panel">
      <h3>{t("peopleMergeHeading")}</h3>
      <p className="caption">
        {t(queue ? "queueMergeIntro" : "peopleMergeIntro")}
      </p>
      <label>
        {t("peopleSearchPeople")}
        <input
          type="search"
          autoComplete="off"
          // The reader opened the panel to search at once.
          autoFocus={queue}
          placeholder={t("peopleSearchPeopleExample")}
          value={needle}
          onChange={(event) => {
            setNeedle(event.target.value);
            setNeedsPick(false);
          }}
          onKeyDown={onEnter}
        />
      </label>
      {needsPick ? <p role="alert">{t("queueMergePickFirst")}</p> : null}
      {shown.length === 0 ? (
        <p className="muted">{t("peopleNoMatch")}</p>
      ) : (
        <ul className="directory">
          {shown.map((row) => (
            <li key={`${row.kind}|${row.name}|${row.status}`}>
              <span className="badge">{valueName(row.status, t)}</span>
              {queue ? (
                <button
                  type="button"
                  className="who-name"
                  aria-pressed={picked === row.name}
                  aria-label={t("queuePick", { name: row.name })}
                  onClick={() => {
                    setPicked(row.name);
                    setNeedsPick(false);
                  }}
                >
                  {row.name}
                </button>
              ) : (
                <span className="who-name">{row.name}</span>
              )}
              {queue && picked === row.name ? (
                <span className="badge">{t("queuePicked")}</span>
              ) : null}
              <button
                type="button"
                className="merge"
                aria-label={`${t("peopleMerge")} ${row.name}`}
                disabled={control.busy}
                onClick={() => void merge(row.name)}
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
