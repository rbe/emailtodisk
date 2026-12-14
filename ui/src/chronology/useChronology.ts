import { useCallback, useEffect, useState } from "react";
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
  saveChronology,
  writeChronologyDraft,
} from "../api";

export type ListState =
  | { phase: "loading" }
  | { phase: "failed"; status: number; message: string }
  | { phase: "loaded"; files: ChronologyEntry[] };

// The step that the server refused, or did not answer.
export interface Refused {
  step: "draft" | "open" | "save";
  status: number;
  message: string;
}

// The file in the editor. `saved` is the text that the server holds, `text`
// is the text in the field.
export interface Opened {
  file: string;
  saved: string;
  text: string;
}

export interface ChronologyControl {
  list: ListState;
  opened: Opened | null;
  // True when the field holds a text that the server does not hold.
  dirty: boolean;
  busy: boolean;
  refused: Refused | null;
  // The notes of the server on the last draft.
  notes: string[];
  // The filter of a draft that the server refused because the file exists.
  // The page asks the reader before it replaces the file.
  replacing: ChronologyFilter | null;
  // True after a save, until the reader types again.
  saved: boolean;
  people: PersonEntry[];
  disputes: Dispute[];
  reload: () => void;
  open: (file: string) => Promise<void>;
  edit: (text: string) => void;
  save: () => Promise<void>;
  draft: (filter: ChronologyFilter) => Promise<void>;
  confirmReplace: () => Promise<void>;
  keepFile: () => void;
}

// Loads the files, writes a draft, and saves the text of the reader. The
// server owns each file: the page shows what each answer holds. A reader who
// opens another file while the field holds unsaved text answers
// `discardQuestion` first.
export function useChronology(
  apiBase: string,
  discardQuestion: string,
): ChronologyControl {
  const [list, setList] = useState<ListState>({ phase: "loading" });
  const [attempt, setAttempt] = useState(0);
  const [opened, setOpened] = useState<Opened | null>(null);
  const [busy, setBusy] = useState(false);
  const [refused, setRefused] = useState<Refused | null>(null);
  const [notes, setNotes] = useState<string[]>([]);
  const [replacing, setReplacing] = useState<ChronologyFilter | null>(null);
  const [saved, setSaved] = useState(false);
  const [people, setPeople] = useState<PersonEntry[]>([]);
  const [disputes, setDisputes] = useState<Dispute[]>([]);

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

  const dirty = opened !== null && opened.text !== opened.saved;

  const open = useCallback(
    async (file: string) => {
      if (dirty && !window.confirm(discardQuestion)) return;
      setBusy(true);
      setRefused(null);
      try {
        const answer = await fetchChronology(apiBase, file);
        setOpened({ file: answer.file, saved: answer.text, text: answer.text });
        setNotes([]);
        setSaved(false);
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
    [apiBase, dirty, discardQuestion],
  );

  const edit = useCallback((text: string) => {
    setSaved(false);
    setOpened((current) => (current ? { ...current, text } : current));
  }, []);

  const save = useCallback(async () => {
    if (!opened) return;
    const sent = opened;
    setBusy(true);
    setRefused(null);
    try {
      await saveChronology(apiBase, sent.file, sent.text);
      setOpened((current) =>
        current && current.file === sent.file
          ? { ...current, saved: sent.text }
          : current,
      );
      setSaved(true);
    } catch (cause) {
      const failed = asRequestFailed(cause);
      setRefused({
        step: "save",
        status: failed.status,
        message: failed.message,
      });
    } finally {
      setBusy(false);
    }
  }, [apiBase, opened]);

  const write = useCallback(
    async (filter: ChronologyFilter, replace: boolean) => {
      setBusy(true);
      setRefused(null);
      setReplacing(null);
      try {
        const answer = await writeChronologyDraft(apiBase, filter, replace);
        setOpened({ file: answer.file, saved: answer.text, text: answer.text });
        setNotes(answer.notes);
        setSaved(false);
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
    [apiBase],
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
    dirty,
    busy,
    refused,
    notes,
    replacing,
    saved,
    people,
    disputes,
    reload,
    open,
    edit,
    save,
    draft,
    confirmReplace,
    keepFile,
  };
}
