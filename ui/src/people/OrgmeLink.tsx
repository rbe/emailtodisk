import { useState } from "react";
import type { DirectoryRow } from "../api";
import type { Translate } from "../language";
import { LinkedShellPerson } from "../person/LinkedShellPerson";
import { sameName, useShellPersons } from "../shellPersons";
import type { WriteLabel } from "./UndoBar";
import { identitiesOf } from "./directory";
import type { PeopleWrite } from "./usePeopleWrite";

// The link of one person to a person of OrgMe. The page suggests equal names,
// and only a click of the reader makes the link. Without OrgMe it shows nothing.
export function OrgmeLink({
  row,
  currentName,
  control,
  t,
}: {
  row: DirectoryRow;
  // The name of the person when the write goes out.
  currentName: () => string;
  control: PeopleWrite<WriteLabel>;
  t: Translate;
}) {
  const shellPersons = useShellPersons();
  const [chosen, setChosen] = useState("");
  const { shell } = shellPersons;
  if (shell.phase === "alone") return null;
  const linked = row.orgme_person ?? "";
  const persons = shell.phase === "loaded" ? shell.persons : [];
  const names = identitiesOf(row).map((identity) => identity.value);

  function link(id: string, target: string): void {
    void control.write(
      "link",
      () => ({ name: currentName(), orgme_person: id }),
      () => ({ kind: "linked", name: currentName(), target }),
    );
  }

  function unlink(): void {
    void control.write(
      "unlink",
      () => ({ name: currentName() }),
      () => ({ kind: "unlinked", name: currentName() }),
    );
  }

  const picked = persons.find(
    (person) => person.id === chosen && person.id !== linked,
  );
  return (
    <section className="picker" aria-label={t("orgmePerson")}>
      <h3>{t("orgmePerson")}</h3>
      {linked || shell.phase !== "loaded" ? (
        <LinkedShellPerson id={linked} control={shellPersons} t={t} />
      ) : (
        sameName(persons, names).map((person) => (
          <p key={person.id}>
            {t("orgmeSameName")} <a href={person.href}>{person.label}</a>{" "}
            <button
              type="button"
              disabled={control.busy}
              onClick={() => link(person.id, person.name)}
            >
              {t("orgmeLink", { name: person.label })}
            </button>
          </p>
        ))
      )}
      {shell.phase === "loaded" && persons.length === 0 ? (
        <p className="muted">{t("orgmeNoPersons")}</p>
      ) : null}
      {persons.length > 0 ? (
        <div className="row">
          <label>
            {t("orgmeChoose")}
            <select
              value={chosen}
              onChange={(event) => setChosen(event.target.value)}
            >
              <option value="">{t("orgmeNobody")}</option>
              {persons
                .filter((person) => person.id !== linked)
                .map((person) => (
                  <option key={person.id} value={person.id}>
                    {person.label}
                  </option>
                ))}
            </select>
          </label>
          <button
            type="button"
            className="secondary"
            disabled={control.busy || !picked}
            onClick={() => picked && link(picked.id, picked.name)}
          >
            {t("orgmeLinkChosen")}
          </button>
        </div>
      ) : null}
      {linked ? (
        <button
          type="button"
          className="secondary"
          disabled={control.busy}
          onClick={unlink}
        >
          {t("orgmeUnlink")}
        </button>
      ) : null}
    </section>
  );
}
