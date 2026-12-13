import { useCallback, useEffect, useState } from "react";
import {
  type Note,
  type Notes,
  asRequestFailed,
  buildIndex,
  fetchNotes,
  setNoteOutcome,
} from "../api";

export type NotesState =
  | { phase: "loading" }
  | { phase: "failed"; status: number; message: string }
  | { phase: "loaded"; notes: Notes };

// A request that the server refused, or did not answer. `key` names the note
// of a refused outcome, and is empty for a refused build of the index.
export interface Refused {
  key: string;
  status: number;
  message: string;
}

export interface NotesControl {
  state: NotesState;
  // True while the server works. The page then takes no second change.
  busy: boolean;
  // True while the server builds the index.
  building: boolean;
  refused: Refused | null;
  // The keys of the notes whose outcome the reader set on this visit.
  saved: ReadonlySet<string>;
  reload: () => void;
  setOutcome: (note: Note, outcome: string) => Promise<void>;
  build: () => Promise<void>;
}

// What names one note: its unit, its file, its quote, its date, and its text.
export function noteKey(note: Note): string {
  return [note.path, note.source_file, note.quote, note.on, note.note].join(
    "\n",
  );
}

// Loads the notes, and sends each outcome of the reader to the server. The
// server owns the notes: the page shows what each answer holds.
export function useNotes(apiBase: string): NotesControl {
  const [state, setState] = useState<NotesState>({ phase: "loading" });
  const [attempt, setAttempt] = useState(0);
  const [busy, setBusy] = useState(false);
  const [building, setBuilding] = useState(false);
  const [refused, setRefused] = useState<Refused | null>(null);
  const [saved, setSaved] = useState<ReadonlySet<string>>(new Set());

  useEffect(() => {
    const controller = new AbortController();
    fetchNotes(apiBase, controller.signal).then(
      (notes) => setState({ phase: "loaded", notes }),
      (cause: unknown) => {
        if (controller.signal.aborted) return;
        const failed = asRequestFailed(cause);
        setState({
          phase: "failed",
          status: failed.status,
          message: failed.message,
        });
      },
    );
    return () => controller.abort();
  }, [apiBase, attempt]);

  const reload = useCallback(() => {
    setState({ phase: "loading" });
    setRefused(null);
    setSaved(new Set());
    setAttempt((count) => count + 1);
  }, []);

  const setOutcome = useCallback(
    async (note: Note, outcome: string) => {
      const key = noteKey(note);
      setBusy(true);
      setRefused(null);
      try {
        const notes = await setNoteOutcome(apiBase, note, outcome);
        setState({ phase: "loaded", notes });
        setSaved((keys) => new Set(keys).add(key));
      } catch (cause) {
        const failed = asRequestFailed(cause);
        setRefused({ key, status: failed.status, message: failed.message });
      } finally {
        setBusy(false);
      }
    },
    [apiBase],
  );

  const build = useCallback(async () => {
    setBusy(true);
    setBuilding(true);
    setRefused(null);
    try {
      await buildIndex(apiBase);
      setState({ phase: "loaded", notes: await fetchNotes(apiBase) });
    } catch (cause) {
      const failed = asRequestFailed(cause);
      setRefused({ key: "", status: failed.status, message: failed.message });
    } finally {
      setBuilding(false);
      setBusy(false);
    }
  }, [apiBase]);

  return { state, busy, building, refused, saved, reload, setOutcome, build };
}
