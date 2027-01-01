import { type Autosave, useAutosave } from "@rbe/orgme-ui";
import {
  type KeyboardEvent,
  type RefObject,
  useEffect,
  useRef,
  useState,
} from "react";
import type { Translate } from "../language";
import { SaveLine } from "../SaveLine";
import { useStoredWrite } from "../storedWrite";

export interface PersonValues {
  name: string;
  notes: string;
}

// The name and the notes of a person or a collective. Each change is stored at
// once. The name counts when the reader leaves its field or presses Enter: a
// rename keeps the old name as an alias, so a half typed name must not be one.
export function PersonFields({
  initial,
  write,
  locked,
  saveRef,
  t,
}: {
  initial: PersonValues;
  write: (values: PersonValues) => Promise<void>;
  // True while a write runs whose answer starts the fields again.
  locked: boolean;
  // Lets the page ask whether it may leave the person (mayLeave).
  saveRef: RefObject<Autosave | null>;
  t: Translate;
}) {
  const [typed, setTyped] = useState(initial.name);
  const [name, setName] = useState(initial.name);
  const [notes, setNotes] = useState(initial.notes);
  const stored = useRef(initial);
  const send = useStoredWrite(write, t);
  const save = useAutosave(
    name.trim() ? { name: name.trim(), notes } : null,
    async (values) => {
      await send(values);
      stored.current = values;
    },
    { typed: { name: typed, notes }, ref: saveRef },
  );

  // A name that counts goes out at once: its field has lost the focus.
  const { flush } = save;
  useEffect(() => {
    // One step later: the flush of the blur that counted the name is over then.
    queueMicrotask(() => void flush());
  }, [name, flush]);

  // The browser asks before it closes a page with a name that does not count yet.
  const uncounted = typed !== name;
  useEffect(() => {
    if (!uncounted) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [uncounted]);

  function onKeyDown(event: KeyboardEvent<HTMLInputElement>): void {
    if (event.key === "Enter") setName(typed);
  }

  function showStored(): void {
    setTyped(stored.current.name);
    setName(stored.current.name);
    setNotes(stored.current.notes);
  }

  return (
    <div className="editor-form" onBlur={save.onBlur}>
      <label>
        {t("peopleDisplayName")}
        <input
          type="text"
          autoComplete="off"
          value={typed}
          readOnly={locked}
          onChange={(event) => setTyped(event.target.value)}
          onBlur={() => setName(typed)}
          onKeyDown={onKeyDown}
        />
      </label>
      <label>
        {t("peopleNotes")}
        <textarea
          placeholder={t("peopleNotesExample")}
          value={notes}
          readOnly={locked}
          onChange={(event) => setNotes(event.target.value)}
        />
      </label>
      <SaveLine
        save={save}
        invalid={t("nameMissing")}
        onUndo={showStored}
        t={t}
      />
    </div>
  );
}
