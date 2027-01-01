import type { ShellPerson } from "@rbe/orgme-contract";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
} from "react";

// The persons of OrgMe (rule 9 of rbe/orgme-contract), which the UI package
// gets as the prop `persons`. Null when the page runs on its own.
export const ReadShellPersons = createContext<
  (() => Promise<ShellPerson[]>) | null
>(null);

export type ShellPersonsState =
  | { phase: "alone" }
  | { phase: "loading" }
  | { phase: "failed" }
  | { phase: "loaded"; persons: LabelledPerson[] };

// Two persons of OrgMe can have one name. The label then has a number.
export interface LabelledPerson extends ShellPerson {
  label: string;
}

export interface ShellPersonsControl {
  shell: ShellPersonsState;
  reload: () => void;
}

// A failed read is not an empty list: the page then does not say that a
// linked person is deleted.
export function useShellPersons(): ShellPersonsControl {
  const read = useContext(ReadShellPersons);
  const [shell, setShell] = useState<ShellPersonsState>({ phase: "loading" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!read) return;
    let current = true;
    read().then(
      (persons) =>
        current && setShell({ phase: "loaded", persons: labelled(persons) }),
      () => current && setShell({ phase: "failed" }),
    );
    return () => {
      current = false;
    };
  }, [read, attempt]);

  const reload = useCallback(() => {
    setShell({ phase: "loading" });
    setAttempt((count) => count + 1);
  }, []);

  return { shell: read ? shell : { phase: "alone" }, reload };
}

const key = (name: string) => name.trim().replace(/\s+/g, " ").toLowerCase();

function labelled(persons: readonly ShellPerson[]): LabelledPerson[] {
  return persons.map((person, index) => {
    const same = (other: ShellPerson) => key(other.name) === key(person.name);
    if (persons.filter(same).length === 1)
      return { ...person, label: person.name };
    const number = persons.slice(0, index + 1).filter(same).length;
    return { ...person, label: `${person.name} (${number})` };
  });
}

// The persons of OrgMe whose name equals one of the names. It is a hint: the
// reader makes the link.
export function sameName(
  persons: readonly LabelledPerson[],
  names: readonly string[],
): LabelledPerson[] {
  const wanted = new Set(names.map(key).filter(Boolean));
  return persons.filter((person) => wanted.has(key(person.name)));
}
