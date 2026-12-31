import { type FocusEvent, useRef, useState } from "react";
import type { PersonEntry } from "../api";
import type { Translate } from "../language";
import { valueName } from "../valueNames";
import { isAskable } from "./PersonPicker";

// The most suggestions under a field.
const MOST = 8;

// The people whose name, alias, or address holds the name that is being typed
// (the part after the last ";"). A name that is already complete is not offered.
function suggestionsFor(value: string, people: PersonEntry[]): PersonEntry[] {
  const parts = value.split(";");
  const needle = parts[parts.length - 1]!.trim().toLowerCase();
  if (!needle) return [];
  return people
    .filter((entry) => {
      if (!isAskable(entry) || !entry.name) return false;
      const haystack =
        `${entry.name} ${(entry.aliases ?? []).join(" ")} ${entry.address ?? ""}`.toLowerCase();
      return haystack.includes(needle) && entry.name.toLowerCase() !== needle;
    })
    .slice(0, MOST);
}

// A field that takes several names, separated by ";". Choosing a suggestion
// replaces the name that is being typed.
export function NameField({
  label,
  value,
  people,
  placeholder,
  onChange,
  t,
}: {
  label: string;
  value: string;
  people: PersonEntry[];
  placeholder: string;
  onChange: (value: string) => void;
  t: Translate;
}) {
  const [open, setOpen] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const rows = open ? suggestionsFor(value, people) : [];

  function pick(name: string) {
    const kept = value
      .split(";")
      .slice(0, -1)
      .map((part) => part.trim())
      .filter(Boolean);
    onChange([...kept, name].join("; "));
    setOpen(false);
    input.current?.focus();
  }

  // Focus that leaves the field and its suggestions closes the suggestions.
  function leave(event: FocusEvent<HTMLDivElement>) {
    if (!event.currentTarget.contains(event.relatedTarget)) setOpen(false);
  }

  return (
    <div onBlur={leave}>
      <label>
        {label}
        <input
          ref={input}
          type="text"
          autoComplete="off"
          placeholder={placeholder}
          value={value}
          onChange={(event) => {
            onChange(event.target.value);
            setOpen(true);
          }}
          onKeyDown={(event) => {
            if (event.key === "Escape" || event.key === "Enter") setOpen(false);
          }}
        />
      </label>
      {rows.length ? (
        <ul className="directory suggest">
          {rows.map((entry) => (
            <li key={`${entry.name}#${entry.status}`}>
              <button
                type="button"
                className="secondary"
                onClick={() => pick(entry.name)}
              >
                <span className="badge">
                  {valueName(entry.status ?? "", t)}
                </span>{" "}
                <span className="who-name">{entry.name}</span>
              </button>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}
