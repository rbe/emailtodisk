import { useAutosave } from "@rbe/orgme-ui";
import { type FormEvent, useId, useRef, useState } from "react";
import type { Translate } from "../language";
import { SaveLine } from "../SaveLine";

// One stored text. Each change is stored at once.
export function StoredText({
  label,
  initial,
  missing,
  long = false,
  write,
  t,
}: {
  label: string;
  initial: string;
  // Why an empty text is not stored. Without it, empty removes the text.
  missing?: string;
  long?: boolean;
  write: (text: string) => Promise<void>;
  t: Translate;
}) {
  const [text, setText] = useState(initial);
  const stored = useRef(initial);
  const id = useId();
  const tidy = text.trim();
  const save = useAutosave(
    missing && !tidy ? null : tidy,
    async (value) => {
      await write(value);
      stored.current = value;
    },
    { typed: text },
  );

  function submit(event: FormEvent) {
    event.preventDefault();
    void save.flush();
  }

  return (
    <form className="row" onSubmit={submit} onBlur={save.onBlur}>
      <label htmlFor={id}>{label}</label>
      {long ? (
        <textarea
          id={id}
          rows={2}
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
      ) : (
        <input
          id={id}
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
      )}
      <SaveLine
        save={save}
        invalid={missing}
        onUndo={() => setText(stored.current)}
        t={t}
      />
    </form>
  );
}
