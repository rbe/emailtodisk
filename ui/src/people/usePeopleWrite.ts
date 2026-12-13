import { useCallback, useRef, useState } from "react";
import { type PeopleAction, asRequestFailed, changePeople } from "../api";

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

export interface PeopleWrite<Label> {
  failure: WriteFailure | null;
  offer: UndoOffer<Label> | null;
  busy: boolean;
  // One write at a time: a second call while one runs does nothing. After
  // the write the page reloads and runs `after`.
  write: (
    action: PeopleAction,
    body: Record<string, unknown>,
    label: Label,
    after?: () => void,
  ) => Promise<void>;
  undo: () => Promise<void>;
}

// The writes of people.json that the people pages share. Each write answers
// with its own undo. The page holds one undo: the last write's, until the
// next write replaces it, it is used, or the page closes. `reload` reads
// the directory again.
export function usePeopleWrite<Label>(
  apiBase: string,
  reload: () => Promise<void>,
): PeopleWrite<Label> {
  const [failure, setFailure] = useState<WriteFailure | null>(null);
  const [offer, setOffer] = useState<UndoOffer<Label> | null>(null);
  const [busy, setBusy] = useState(false);
  const running = useRef(false);
  const latest = useRef<UndoOffer<Label> | null>(null);

  const keepOffer = useCallback((next: UndoOffer<Label> | null) => {
    latest.current = next;
    setOffer(next);
  }, []);

  const guarded = useCallback(async (work: () => Promise<void>) => {
    if (running.current) return;
    running.current = true;
    setBusy(true);
    setFailure(null);
    try {
      await work();
    } catch (cause) {
      const failed = asRequestFailed(cause);
      setFailure({ status: failed.status, message: failed.message });
    } finally {
      running.current = false;
      setBusy(false);
    }
  }, []);

  const write = useCallback<PeopleWrite<Label>["write"]>(
    (action, body, label, after) =>
      guarded(async () => {
        const answer = await changePeople(apiBase, action, body);
        keepOffer(answer.undo ? { label, undo: answer.undo } : null);
        after?.();
        await reload();
      }),
    [apiBase, guarded, keepOffer, reload],
  );

  const undo = useCallback(
    () =>
      guarded(async () => {
        const held = latest.current;
        if (!held) return;
        // The server refuses an undo when the entries changed since, and
        // writes nothing. It would refuse the same undo again, so it goes.
        keepOffer(null);
        await changePeople(apiBase, "restore", { undo: held.undo });
        await reload();
      }),
    [apiBase, guarded, keepOffer, reload],
  );

  return { failure, offer, busy, write, undo };
}
