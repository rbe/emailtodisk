import { useAutosave } from "@rbe/orgme-ui";
import {
  type FormEvent,
  useEffect,
  useEffectEvent,
  useId,
  useRef,
  useState,
} from "react";
import type { Translate } from "../language";
import { SaveLine } from "../SaveLine";
import { useStoredWrite } from "../storedWrite";

interface FieldProps {
  label: string;
  initial: string;
  // Why an empty text is not stored. Without it, empty removes the text.
  missing?: string;
  long?: boolean;
  write: (text: string) => Promise<void>;
  // Counts the undos of the page, which can change the text in the file.
  undone: number;
  t: Translate;
}

// One stored text. Each change is stored at once. After an undo it starts from
// the file again, but only when the undo changed this text, and never while
// the field holds a text that is not stored.
export function StoredText(props: FieldProps) {
  const [start, setStart] = useState({ text: props.initial, count: 0 });
  return (
    <TextField
      {...props}
      key={start.count}
      initial={start.text}
      inFile={props.initial}
      restart={(text) => setStart(({ count }) => ({ text, count: count + 1 }))}
    />
  );
}

function TextField({
  label,
  initial,
  inFile,
  missing,
  long = false,
  write,
  undone,
  restart,
  t,
}: FieldProps & { inFile: string; restart: (text: string) => void }) {
  const [text, setText] = useState(initial);
  const stored = useRef(initial);
  const id = useId();
  const tidy = text.trim();
  const send = useStoredWrite(write, t);
  const save = useAutosave(
    missing && !tidy ? null : tidy,
    async (value) => {
      await send(value);
      stored.current = value;
    },
    { typed: text },
  );

  const afterUndo = useEffectEvent(() => {
    const isStored = tidy === stored.current.trim();
    if (isStored && inFile !== stored.current) restart(inFile);
  });
  useEffect(() => afterUndo(), [undone]);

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
