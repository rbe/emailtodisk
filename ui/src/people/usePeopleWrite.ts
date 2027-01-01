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

// What a field does around its write.
export interface StoreSteps {
  // Runs when the page has the directory with the change.
  after: () => void;
  // Says whether the directory holds the change. The page asks when the server
  // did not answer the write, because it can have made the change.
  holds: (rows: readonly DirectoryRow[]) => boolean;
}

export interface PeopleWrite<Label> {
  failure: WriteFailure | null;
  offer: UndoOffer<Label> | null;
  // True while a write of a button runs.
  busy: boolean;
  // True while a write runs that gives the editor another entry or starts it
  // again. A text that the reader types then would get lost.
  replacing: boolean;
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
    steps: StoreSteps,
  ) => Promise<void>;
  // Takes back the change of `offer`. It does nothing when a later change
  // replaced that offer, because the reader did not ask for that one.
  undo: (offer: UndoOffer<Label> | null) => Promise<void>;
}

function valueOf<T>(lazy: Lazy<T>): T {
  return typeof lazy === "function" ? (lazy as () => T)() : lazy;
}

// The directory that the next write builds on. A read that failed after a
// write is due again before the next write, with the steps that wait for it:
// an old directory would write an old value back.
function useDirectory(
  reload: (before?: (state: PeopleState) => void) => Promise<void>,
) {
  const rows = useRef<readonly DirectoryRow[] | null>(null);
  const due = useRef<(() => void)[] | null>(null);

  // `after` runs once, in the same step as the page gets the directory.
  const readBack = useCallback(
    async (after?: () => void) => {
      due.current = [...(due.current ?? []), ...(after ? [after] : [])];
      await reload((state) => {
        rows.current = state.directory ?? null;
        const steps = due.current ?? [];
        due.current = null;
        steps.forEach((step) => step());
      });
    },
    [reload],
  );

  const catchUp = useCallback(async () => {
    if (due.current) await readBack();
  }, [readBack]);

  // The server did not answer, so only the next read says what it holds.
  const doubt = useCallback(({ after, holds }: StoreSteps) => {
    due.current = [
      ...(due.current ?? []),
      () => {
        if (holds(rows.current ?? [])) after();
      },
    ];
  }, []);

  const directory = useCallback(() => rows.current, []);
  return { readBack, catchUp, doubt, directory };
}

const REPLACES: readonly PeopleAction[] = ["status", "merge", "restore"];

const NO_STEPS: StoreSteps = { after: () => {}, holds: () => false };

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
  const [running, setRunning] = useState<PeopleAction | null>(null);
  const [undone, setUndone] = useState(0);
  const pressed = useRef(false);
  const latest = useRef<UndoOffer<Label> | null>(null);
  const { readBack, catchUp, doubt, directory } = useDirectory(reload);
  const queue = useWriteQueue();

  const keepOffer = useCallback((next: UndoOffer<Label> | null) => {
    latest.current = next;
    setOffer(next);
  }, []);

  const report = useCallback((cause: unknown) => {
    const failed = asRequestFailed(cause);
    setFailure({ status: failed.status, message: failed.message });
  }, []);

  const send = useCallback(
    async (
      action: PeopleAction,
      body: Lazy<Record<string, unknown>>,
      label: Lazy<Label>,
      steps: StoreSteps,
    ) => {
      await catchUp();
      const said = valueOf(label);
      try {
        const answer = await changePeople(apiBase, action, valueOf(body));
        keepOffer(answer.undo ? { label: said, undo: answer.undo } : null);
      } catch (cause) {
        if (asRequestFailed(cause).status === 0) doubt(steps);
        throw cause;
      }
    },
    [apiBase, catchUp, doubt, keepOffer],
  );

  const store = useCallback<PeopleWrite<Label>["store"]>(
    (action, body, label, steps) =>
      queue(async () => {
        await send(action, body, label, steps);
        setFailure(null);
        // The change is stored. A failed read is not a failure of the write.
        await readBack(steps.after).catch(report);
      }),
    [queue, send, readBack, report],
  );

  const press = useCallback(
    async (action: PeopleAction, work: () => Promise<void>) => {
      if (pressed.current) return;
      pressed.current = true;
      setRunning(action);
      setFailure(null);
      try {
        await queue(work);
      } catch (cause) {
        report(cause);
      } finally {
        pressed.current = false;
        setRunning(null);
      }
    },
    [queue, report],
  );

  const write = useCallback<PeopleWrite<Label>["write"]>(
    (action, body, label, after) =>
      press(action, async () => {
        await send(action, body, label, NO_STEPS);
        await readBack(after);
      }),
    [press, send, readBack],
  );

  const undo = useCallback<PeopleWrite<Label>["undo"]>(
    (held) =>
      press("restore", async () => {
        if (!held || latest.current !== held) return;
        // The server refuses an undo when the entries changed since, and
        // writes nothing. It would refuse the same undo again, so it goes.
        keepOffer(null);
        await changePeople(apiBase, "restore", { undo: held.undo });
        await readBack(() => setUndone((count) => count + 1));
      }),
    [apiBase, press, keepOffer, readBack],
  );

  const busy = running !== null;
  const replacing = busy && REPLACES.includes(running);
  return {
    failure,
    offer,
    busy,
    replacing,
    undone,
    directory,
    write,
    store,
    undo,
  };
}
