import { type Autosave, mayLeave } from "@rbe/orgme-ui";
import { type FormEvent, type RefObject, useRef, useState } from "react";
import type { DirectoryRow, LookupOption } from "../api";
import type { TextKey, Translate } from "../language";
import { valueName } from "../valueNames";
import { MergePanel } from "./MergePanel";
import { OrgmeLink } from "./OrgmeLink";
import { PersonFields, type PersonValues } from "./PersonFields";
import {
  type Selection,
  aliasValues,
  findRow,
  identitiesOf,
} from "./directory";
import type { PeopleWrite } from "./usePeopleWrite";
import type { WriteLabel } from "./UndoBar";

// The editor of one entry of people.json. Each change is stored at once. It
// starts from the file each time the page opens it or after an undo. A write
// that fails keeps what the reader typed.
export function PersonEditor({
  row,
  rows,
  statuses,
  control,
  choose,
  follow,
  saveRef,
  t,
}: {
  row: DirectoryRow;
  rows: readonly DirectoryRow[];
  statuses: readonly LookupOption[];
  control: PeopleWrite<WriteLabel>;
  // Opens another entry.
  choose: (selection: Selection) => void;
  // Stays on this entry after a write changed its name or status.
  follow: (selection: Selection) => void;
  saveRef: RefObject<Autosave | null>;
  t: Translate;
}) {
  const known = statuses.some((option) => option.value === row.status);
  const [picked, setPicked] = useState<string | null>(null);
  const [extra, setExtra] = useState("");
  const [notice, setNotice] = useState<TextKey | null>(null);
  const open: Selection = { name: row.name, status: row.status };
  // Which entry a write that waits in the queue is about.
  const entry = useRef<Selection>(open);
  const name = () => entry.current.name;
  const currentRow = () =>
    findRow(
      control.directory() ?? rows,
      entry.current.name,
      entry.current.status,
    ) ?? row;

  function stay(next: Selection): void {
    entry.current = next;
    follow(next);
  }

  function storeFields({ name: display, notes }: PersonValues): Promise<void> {
    return control.store(
      "save",
      () => ({
        name: name(),
        display,
        address: "",
        aliases: aliasValues(currentRow(), display),
        notes,
      }),
      () => ({ kind: "saved", name: name() }),
      () => stay({ name: display, status: "kept" }),
    );
  }

  async function storeStatus(status: string): Promise<void> {
    setNotice(null);
    setPicked(status);
    if (await mayLeave(saveRef)) {
      await control
        .store(
          "status",
          () => ({ name: name(), status }),
          () => ({ kind: "status", name: name(), status }),
          () => stay({ name: name(), status }),
        )
        .catch(control.report);
    }
    setPicked((now) => (now === status ? null : now));
  }

  function detach(alias: string): void {
    setNotice(null);
    void control.write(
      "detach",
      () => ({ name: name(), alias }),
      () => ({ kind: "detached", name: name(), alias }),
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
    void control.write(
      "save",
      () => {
        const now = currentRow();
        const aliases = aliasValues(now, name());
        if (!aliases.includes(alias)) aliases.push(alias);
        return {
          name: name(),
          display: name(),
          address: alias.includes("@") ? alias : "",
          aliases,
          notes: now.notes ?? "",
        };
      },
      () => ({ kind: "added", name: name(), alias }),
      () => setExtra(""),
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
      {row.kind === "person" || row.kind === "topic" ? (
        <PersonFields
          key={row.kind}
          initial={{ name: row.name, notes: row.notes ?? "" }}
          write={storeFields}
          saveRef={saveRef}
          t={t}
        />
      ) : null}
      <div className="editor-form">
        <label>
          {t("peopleStatus")}
          <select
            value={picked ?? (known ? row.status : "")}
            onChange={(event) => void storeStatus(event.target.value)}
          >
            {known ? null : (
              <option value="" disabled>
                —
              </option>
            )}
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
        {notice ? <p role="alert">{t(notice)}</p> : null}
      </div>
      {row.kind === "person" ? (
        <OrgmeLink row={row} currentName={name} control={control} t={t} />
      ) : null}
      <MergePanel
        open={open}
        openName={name}
        leave={() => mayLeave(saveRef)}
        rows={rows}
        control={control}
        choose={choose}
        refuse={() => setNotice("peopleMergeRefused")}
        t={t}
      />
    </section>
  );
}
