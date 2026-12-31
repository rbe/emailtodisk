import { useId, useState } from "react";
import type { PersonEntry } from "../api";
import type { Translate } from "../language";
import { valueName } from "../valueNames";
import type { QueryForm } from "./form";

// The page shows people and topics. Another kind of entry is not a name to ask for.
export function isAskable(entry: PersonEntry): boolean {
  return !entry.kind || entry.kind === "person" || entry.kind === "topic";
}

function matches(entry: PersonEntry, needle: string): boolean {
  const haystack =
    `${entry.name} ${entry.status} ${(entry.aliases ?? []).join(" ")} ${entry.address ?? ""}`.toLowerCase();
  return haystack.includes(needle);
}

// The person that the question is about, and in which role: named in the
// text, the sender, or the recipient.
export function PersonPicker({
  form,
  people,
  change,
  t,
}: {
  form: QueryForm;
  people: PersonEntry[];
  change: (fields: Partial<QueryForm>) => void;
  t: Translate;
}) {
  const [needle, setNeedle] = useState("");
  const id = useId();
  const chosen = form.person;
  const search = needle.trim().toLowerCase();
  const rows = people
    .filter(isAskable)
    .filter((entry) =>
      search ? matches(entry, search) : entry.name === chosen,
    )
    .slice(0, 12);
  const listed = Boolean(search || chosen);

  function clear() {
    setNeedle("");
    change({
      person: "",
      mentioned: true,
      sender: false,
      recipient: false,
    });
  }

  return (
    <fieldset className="picker">
      <legend>{t("personLegend")}</legend>
      <label>
        {t("searchPeople")}
        <input
          type="search"
          autoComplete="off"
          placeholder={t("namePlaceholder")}
          value={needle}
          onChange={(event) => setNeedle(event.target.value)}
        />
      </label>
      <div className="row tight">
        <label>
          <input
            type="checkbox"
            checked={form.mentioned}
            onChange={(event) => change({ mentioned: event.target.checked })}
          />{" "}
          {t("roleMentioned")}
        </label>
        <label>
          <input
            type="checkbox"
            checked={form.sender}
            onChange={(event) => change({ sender: event.target.checked })}
          />{" "}
          {t("roleSender")}
        </label>
        <label>
          <input
            type="checkbox"
            checked={form.recipient}
            onChange={(event) => change({ recipient: event.target.checked })}
          />{" "}
          {t("roleRecipient")}
        </label>
      </div>
      <p className="caption" id={`${id}-chosen`} role="status">
        {chosen ? t("personSelected", { name: chosen }) : t("noPersonSelected")}
      </p>
      {chosen ? (
        <button type="button" className="secondary" onClick={clear}>
          {t("clearPerson")}
        </button>
      ) : null}
      {listed ? (
        <ul className="directory">
          {rows.length === 0 ? (
            <li className="muted">{t("nothingMatches")}</li>
          ) : (
            rows.map((entry) => (
              <li key={`${entry.name}#${entry.status}`}>
                <button
                  type="button"
                  className="secondary"
                  aria-pressed={entry.name === chosen}
                  onClick={() => change({ person: entry.name })}
                >
                  <span className="badge">
                    {valueName(entry.status ?? "", t)}
                  </span>{" "}
                  <span className="who-name">{entry.name}</span>
                </button>
              </li>
            ))
          )}
        </ul>
      ) : null}
    </fieldset>
  );
}
