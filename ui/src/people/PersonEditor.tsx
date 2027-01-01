import { type FormEvent, useState } from "react";
import type { DirectoryRow, LookupOption } from "../api";
import type { TextKey, Translate } from "../language";
import { valueName } from "../valueNames";
import { MergePanel } from "./MergePanel";
import { OrgmeLink } from "./OrgmeLink";
import { type Selection, aliasValues, identitiesOf } from "./directory";
import type { PeopleWrite } from "./usePeopleWrite";
import type { WriteLabel } from "./UndoBar";

// The editor of one entry of people.json. It starts from the file each time
// the page opens it or reloads the directory, so an edit that was not saved
// is gone then. A write that fails keeps the form.
export function PersonEditor({
  row,
  rows,
  statuses,
  control,
  choose,
  t,
}: {
  row: DirectoryRow;
  rows: readonly DirectoryRow[];
  statuses: readonly LookupOption[];
  control: PeopleWrite<WriteLabel>;
  choose: (selection: Selection) => void;
  t: Translate;
}) {
  const known = statuses.some((option) => option.value === row.status);
  const [display, setDisplay] = useState(row.name);
  const [status, setStatus] = useState(known ? row.status : "kept");
  const [notes, setNotes] = useState(row.notes ?? "");
  const [extra, setExtra] = useState("");
  const [notice, setNotice] = useState<TextKey | null>(null);
  const open: Selection = { name: row.name, status: row.status };

  function renamed(): void {
    const name = display.trim();
    if (name) choose({ name, status: "kept" });
  }

  function applyStatus(): void {
    setNotice(null);
    const name = display.trim() || row.name;
    void control.write(
      "status",
      { name, status },
      { kind: "status", name, status },
      () => choose({ name, status }),
    );
  }

  function save(): void {
    if (row.kind !== "person" && row.kind !== "topic") {
      applyStatus();
      return;
    }
    setNotice(null);
    void control.write(
      "save",
      {
        name: row.name,
        display: display.trim(),
        address: "",
        aliases: aliasValues(row, display),
        notes,
      },
      { kind: "saved", name: row.name },
      renamed,
    );
  }

  function detach(alias: string): void {
    setNotice(null);
    void control.write(
      "detach",
      { name: row.name, alias },
      { kind: "detached", name: row.name, alias },
    );
  }

  function add(event: FormEvent): void {
    event.preventDefault();
    const alias = extra.trim();
    if (!alias) {
      setNotice("peopleAliasMissing");
      return;
    }
    setNotice(null);
    const aliases = aliasValues(row, display);
    if (!aliases.includes(alias)) aliases.push(alias);
    void control.write(
      "save",
      {
        name: row.name,
        display: display.trim() || row.name,
        address: alias.includes("@") ? alias : "",
        aliases,
        notes,
      },
      { kind: "added", name: row.name, alias },
      renamed,
    );
  }

  const identities = identitiesOf(row);
  return (
    <section
      className="card editor"
      aria-label={t("peopleEditor", { name: row.name })}
    >
      <h2>{row.name}</h2>
      <p className="caption">
        {valueName(row.status, t)} ·{" "}
        {t("peopleMentions", { count: row.mentions })}
      </p>
      <p className="caption">{t("peopleEditorIntro")}</p>
      <div className="editor-form">
        <label>
          {t("peopleDisplayName")}
          <input
            type="text"
            autoComplete="off"
            value={display}
            onChange={(event) => setDisplay(event.target.value)}
          />
        </label>
        <label>
          {t("peopleStatus")}
          <select
            value={status}
            onChange={(event) => setStatus(event.target.value)}
          >
            {statuses.map((option) => (
              <option key={option.value} value={option.value}>
                {valueName(option.value, t, option.label)}
              </option>
            ))}
          </select>
        </label>
        <h3>{t("peopleIdentities")}</h3>
        {identities.length === 0 ? (
          <p className="muted">{t("peopleNoIdentities")}</p>
        ) : (
          <ul className="identities">
            {identities.map((item) => (
              <li key={item.value}>
                <span>
                  {item.value} ·{" "}
                  {t(
                    item.kind === "address"
                      ? "peopleIdentityAddress"
                      : "peopleIdentityName",
                  )}
                </span>
                {item.removable ? (
                  <button
                    type="button"
                    className="secondary"
                    aria-label={`${t("peopleRemove")} ${item.value}`}
                    disabled={control.busy}
                    onClick={() => detach(item.value)}
                  >
                    {t("peopleRemove")}
                  </button>
                ) : null}
              </li>
            ))}
          </ul>
        )}
        <form className="row" onSubmit={add}>
          <label>
            {t("peopleAddAlias")}
            <input
              type="text"
              autoComplete="off"
              placeholder={t("peopleAddAliasExample")}
              value={extra}
              aria-invalid={notice === "peopleAliasMissing"}
              onChange={(event) => setExtra(event.target.value)}
            />
          </label>
          <button type="submit" className="secondary" disabled={control.busy}>
            {t("peopleAdd")}
          </button>
        </form>
        <label>
          {t("peopleNotes")}
          <textarea
            placeholder={t("peopleNotesExample")}
            value={notes}
            onChange={(event) => setNotes(event.target.value)}
          />
        </label>
        <div className="row">
          <button
            type="button"
            className="keep"
            disabled={control.busy}
            onClick={save}
          >
            {t("peopleSave")}
          </button>
          <button
            type="button"
            className="secondary"
            disabled={control.busy}
            onClick={applyStatus}
          >
            {t("peopleApplyStatus")}
          </button>
        </div>
        {notice ? <p role="alert">{t(notice)}</p> : null}
      </div>
      {row.kind === "person" ? (
        <OrgmeLink row={row} control={control} t={t} />
      ) : null}
      <MergePanel
        open={open}
        rows={rows}
        control={control}
        choose={choose}
        refuse={() => setNotice("peopleMergeRefused")}
        t={t}
      />
    </section>
  );
}
