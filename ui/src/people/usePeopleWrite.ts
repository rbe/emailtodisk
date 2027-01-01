import { useCallback, useRef, useState } from "react";
import {
  type DirectoryRow,
  type PeopleAction,
  type PeopleState,
  asRequestFailed,
  changePeople,
} from "../api";
import { useWriteQueue } from "../writeQueue";

export interface WriteFailure {
  status: number;
  message: string;
}

// One undo that the server offered with its last write. `label` says what
// the write did, as data that the page turns into text in its language.
export interface UndoOffer<Label> {
  label: Label;
  undo: unknown;
}

// A value that names a person is built when the write goes out: a rename that
// waits before it can change the name.
export type Lazy<T> = T | (() => T);

export interface PeopleWrite<Label> {
  failure: WriteFailure | null;
  offer: UndoOffer<Label> | null;
  // True while a write of a button runs.
  busy: boolean;
  // Counts the undos, so that an editor starts again from the file.
  undone: number;
  // The directory as the last write left it, or null before the first write.
  directory: () => readonly DirectoryRow[] | null;
  // The write of a button. A second button while one runs does nothing. After
  // the write the page reloads and runs `after`.
  write: (
    action: PeopleAction,
    body: Lazy<Record<string, unknown>>,
    label: Lazy<Label>,
    after?: () => void,
  ) => Promise<void>;
  // The write of a field. It waits for the writes before it and rejects when
  // the server did not make the change. The caller shows the failure.
  store: (
    action: PeopleAction,
    body: Lazy<Record<string, unknown>>,
    label: Lazy<Label>,
    after?: () => void,
  ) => Promise<void>;
  // Shows a failure on the page.
  report: (cause: unknown) => void;
  undo: () => Promise<void>;
}

function valueOf<T>(lazy: Lazy<T>): T {
  return typeof lazy === "function" ? (lazy as () => T)() : lazy;
}

// The writes of people.json that the people pages share. Each write answers
// with its own undo. The page holds one undo: the last write's, until the
// next write replaces it, it is used, or the page closes. `reload` reads
// the directory again.
export function usePeopleWrite<Label>(
  apiBase: string,
  reload: (before?: (state: PeopleState) => void) => Promise<void>,
): PeopleWrite<Label> {
  const [failure, setFailure] = useState<WriteFailure | null>(null);
  const [offer, setOffer] = useState<UndoOffer<Label> | null>(null);
  const [busy, setBusy] = useState(false);
  const [undone, setUndone] = useState(0);
  const pressed = useRef(false);
  const latest = useRef<UndoOffer<Label> | null>(null);
  const rows = useRef<readonly DirectoryRow[] | null>(null);
  const queue = useWriteQueue();

  const keepOffer = useCallback((next: UndoOffer<Label> | null) => {
    latest.current = next;
    setOffer(next);
  }, []);

  const report = useCallback((cause: unknown) => {
    const failed = asRequestFailed(cause);
    setFailure({ status: failed.status, message: failed.message });
  }, []);

  // Reads the directory again. `after` runs once, in the same step as the page
  // gets the new directory, and also when the read fails.
  const readBack = useCallback(
    async (after?: () => void) => {
      let ran = false;
      const finish = () => {
        if (!ran) after?.();
        ran = true;
      };
      try {
        await reload((state) => {
          rows.current = state.directory ?? null;
          finish();
        });
      } finally {
        finish();
      }
    },
    [reload],
  );

  const send = useCallback(
    async (
      action: PeopleAction,
      body: Lazy<Record<string, unknown>>,
      label: Lazy<Label>,
    ) => {
      const said = valueOf(label);
      const answer = await changePeople(apiBase, action, valueOf(body));
      keepOffer(answer.undo ? { label: said, undo: answer.undo } : null);
    },
    [apiBase, keepOffer],
  );

  const store = useCallback<PeopleWrite<Label>["store"]>(
    (action, body, label, after) =>
      queue(async () => {
        await send(action, body, label);
        setFailure(null);
        // The change is stored. A failed read is not a failure of the write.
        await readBack(after).catch(report);
      }),
    [queue, send, readBack, report],
  );

  const press = useCallback(
    async (work: () => Promise<void>) => {
      if (pressed.current) return;
      pressed.current = true;
      setBusy(true);
      setFailure(null);
      try {
        await queue(work);
      } catch (cause) {
        report(cause);
      } finally {
        pressed.current = false;
        setBusy(false);
      }
    },
    [queue, report],
  );

  const write = useCallback<PeopleWrite<Label>["write"]>(
    (action, body, label, after) =>
      press(async () => {
        await send(action, body, label);
        await readBack(after);
      }),
    [press, send, readBack],
  );

  // The undo is read when its turn comes: a field that lost the focus to the
  // Undo button is stored first, and that is then the last change.
  const undo = useCallback(
    () =>
      press(async () => {
        const held = latest.current;
        if (!held) return;
        // The server refuses an undo when the entries changed since, and
        // writes nothing. It would refuse the same undo again, so it goes.
        keepOffer(null);
        await changePeople(apiBase, "restore", { undo: held.undo });
        await readBack(() => setUndone((count) => count + 1));
      }),
    [apiBase, press, keepOffer, readBack],
  );

  const directory = useCallback(() => rows.current, []);

  return {
    failure,
    offer,
    busy,
    undone,
    directory,
    write,
    store,
    report,
    undo,
  };
}
