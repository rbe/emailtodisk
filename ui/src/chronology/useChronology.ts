import { type Autosave, mayLeave } from "@rbe/orgme-ui";
import {
  type RefObject,
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";
import {
  type ChronologyEntry,
  type ChronologyFilter,
  type Dispute,
  type PersonEntry,
  RequestFailed,
  asRequestFailed,
  fetchChronologies,
  fetchChronology,
  fetchGroups,
  fetchPeople,
  writeChronologyDraft,
} from "../api";

export type ListState =
  | { phase: "loading" }
  | { phase: "failed"; status: number; message: string }
  | { phase: "loaded"; files: ChronologyEntry[] };

// The step that the server refused, or did not answer.
export interface Refused {
  step: "draft" | "open";
  status: number;
  message: string;
}

// The file in the editor, with its text as the server sent it. `nr` counts the
// answers, so that the editor starts again with each one.
export interface Opened {
  file: string;
  text: string;
  nr: number;
}

export interface ChronologyControl {
  list: ListState;
  opened: Opened | null;
  // The form of the editor. The page asks it before it shows another text.
  editor: RefObject<Autosave | null>;
  busy: boolean;
  refused: Refused | null;
  // The notes of the server on the last draft.
  notes: string[];
  // The filter of a draft that the server refused because the file exists.
  // The page asks the reader before it replaces the file.
  replacing: ChronologyFilter | null;
  people: PersonEntry[];
  disputes: Dispute[];
  reload: () => void;
  open: (file: string) => Promise<void>;
  draft: (filter: ChronologyFilter) => Promise<void>;
  confirmReplace: () => Promise<void>;
  keepFile: () => void;
}

// Loads the files and writes a draft. The server owns each file: the page
// shows what each answer holds. The editor stores the text of the reader, and
// another text comes only when that text is stored.
export function useChronology(apiBase: string): ChronologyControl {
  const [list, setList] = useState<ListState>({ phase: "loading" });
  const [attempt, setAttempt] = useState(0);
  const [opened, setOpened] = useState<Opened | null>(null);
  const [busy, setBusy] = useState(false);
  const [refused, setRefused] = useState<Refused | null>(null);
  const [notes, setNotes] = useState<string[]>([]);
  const [replacing, setReplacing] = useState<ChronologyFilter | null>(null);
  const [people, setPeople] = useState<PersonEntry[]>([]);
  const [disputes, setDisputes] = useState<Dispute[]>([]);
  const editor = useRef<Autosave | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetchChronologies(apiBase, controller.signal).then(
      (answer) => setList({ phase: "loaded", files: answer.files }),
      (cause: unknown) => {
        if (controller.signal.aborted) return;
        const failed = asRequestFailed(cause);
        setList({
          phase: "failed",
          status: failed.status,
          message: failed.message,
        });
      },
    );
    return () => controller.abort();
  }, [apiBase, attempt]);

  useEffect(() => {
    const controller = new AbortController();
    fetchPeople(apiBase, controller.signal).then(
      (answer) => setPeople(answer.directory ?? []),
      () => {
        // Without people.json the field has no suggestions. A typed name still works.
      },
    );
    fetchGroups(apiBase, controller.signal).then(
      (answer) => setDisputes(answer.disputes ?? []),
      () => {
        // Without disputes the select offers none.
      },
    );
    return () => controller.abort();
  }, [apiBase]);

  const reload = useCallback(() => {
    setList({ phase: "loading" });
    setRefused(null);
    setAttempt((count) => count + 1);
  }, []);

  const show = useCallback(
    (file: string, text: string) =>
      setOpened((now) => ({ file, text, nr: (now?.nr ?? 0) + 1 })),
    [],
  );

  const open = useCallback(
    async (file: string) => {
      if (!(await mayLeave(editor))) return;
      setBusy(true);
      setRefused(null);
      try {
        const answer = await fetchChronology(apiBase, file);
        show(answer.file, answer.text);
        setNotes([]);
      } catch (cause) {
        const failed = asRequestFailed(cause);
        setRefused({
          step: "open",
          status: failed.status,
          message: failed.message,
        });
      } finally {
        setBusy(false);
      }
    },
    [apiBase, show],
  );

  const write = useCallback(
    async (filter: ChronologyFilter, replace: boolean) => {
      // A change that waits must not go out over the new draft.
      if (!(await mayLeave(editor))) return;
      setBusy(true);
      setRefused(null);
      setReplacing(null);
      try {
        const answer = await writeChronologyDraft(apiBase, filter, replace);
        show(answer.file, answer.text);
        setNotes(answer.notes);
        setAttempt((count) => count + 1);
      } catch (cause) {
        const failed = asRequestFailed(cause);
        if (failed instanceof RequestFailed && failed.status === 409) {
          setReplacing(filter);
        } else {
          setRefused({
            step: "draft",
            status: failed.status,
            message: failed.message,
          });
        }
      } finally {
        setBusy(false);
      }
    },
    [apiBase, show],
  );

  const draft = useCallback(
    (filter: ChronologyFilter) => write(filter, false),
    [write],
  );

  const confirmReplace = useCallback(async () => {
    if (replacing) await write(replacing, true);
  }, [replacing, write]);

  const keepFile = useCallback(() => setReplacing(null), []);

  return {
    list,
    opened,
    editor,
    busy,
    refused,
    notes,
    replacing,
    people,
    disputes,
    reload,
    open,
    draft,
    confirmReplace,
    keepFile,
  };
}
