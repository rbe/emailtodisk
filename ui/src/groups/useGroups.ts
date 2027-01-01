import { useCallback, useEffect, useRef, useState } from "react";
import {
  type ChangeTarget,
  type DisputeAction,
  type GroupAction,
  type Groups,
  asRequestFailed,
  changeGroups,
  fetchGroups,
} from "../api";
import { useWriteQueue } from "../writeQueue";
import { type CardKeys, NO_CARD_KEYS, cardKeys } from "./cardKeys";

export type GroupsState =
  | { phase: "loading" }
  | { phase: "failed"; status: number; message: string }
  | { phase: "loaded"; groups: Groups; keys: CardKeys };

// A change that the server refused, or did not answer.
export interface Refused {
  status: number;
  message: string;
}

// The undo of the last change, and the file that the change wrote.
export interface LastUndo {
  target: ChangeTarget;
  undo: unknown;
}

// A body that names a group is built when the change goes out: a rename that
// waits before it can change the name.
export type ChangeBody = () => Record<string, unknown>;

export interface GroupsControl {
  state: GroupsState;
  // True while the server works on a change of a button or a choice.
  busy: boolean;
  refused: Refused | null;
  // The undo of the last change, or null when no change can be taken back.
  undo: LastUndo | null;
  // Counts the undos, so that each field starts again from the file.
  undone: number;
  reload: () => void;
  // Sends one change of a button or a choice. The promise says whether the
  // server made the change.
  change: (
    action: GroupAction | DisputeAction,
    body: ChangeBody,
    target?: ChangeTarget,
  ) => Promise<boolean>;
  // Stores the change of a field. It waits for the changes before it, and it
  // rejects when the server did not make it. `after` runs before the next one.
  store: (
    action: GroupAction | DisputeAction,
    body: ChangeBody,
    target?: ChangeTarget,
    after?: () => void,
  ) => Promise<void>;
  // Takes the last change back.
  takeBack: () => Promise<void>;
}

// Loads the groups and the disputes, and sends each change of the reader to
// the server. The server owns both: the page shows what each answer holds.
export function useGroups(apiBase: string): GroupsControl {
  const [state, setState] = useState<GroupsState>({ phase: "loading" });
  const [attempt, setAttempt] = useState(0);
  const [busy, setBusy] = useState(false);
  const [refused, setRefused] = useState<Refused | null>(null);
  const [undo, setUndo] = useState<LastUndo | null>(null);
  const [undone, setUndone] = useState(0);
  const latestUndo = useRef<LastUndo | null>(null);
  const queue = useWriteQueue();

  const offer = useCallback((next: LastUndo | null) => {
    latestUndo.current = next;
    setUndo(next);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    fetchGroups(apiBase, controller.signal).then(
      (groups) =>
        setState({
          phase: "loaded",
          groups,
          keys: cardKeys(
            NO_CARD_KEYS,
            groups.groups.map((group) => group.name),
          ),
        }),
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
    offer(null);
    setAttempt((count) => count + 1);
  }, [offer]);

  const show = useCallback(
    (groups: Groups, renamed?: { from: string; to: string }) =>
      setState((now) => ({
        phase: "loaded",
        groups,
        keys: cardKeys(
          now.phase === "loaded" ? now.keys : NO_CARD_KEYS,
          groups.groups.map((group) => group.name),
          renamed,
        ),
      })),
    [],
  );

  const send = useCallback(
    async (
      action: GroupAction | DisputeAction,
      body: ChangeBody,
      target: ChangeTarget,
      after?: () => void,
    ) => {
      const sent = body();
      const groups = await changeGroups(apiBase, action, sent, target);
      const renamed =
        target === "groups" && action === "rename"
          ? { from: String(sent.name), to: String(sent.new_name).trim() }
          : undefined;
      show(groups, renamed);
      setRefused(null);
      offer(groups.undo ? { target, undo: groups.undo } : null);
      after?.();
    },
    [apiBase, offer, show],
  );

  const store = useCallback<GroupsControl["store"]>(
    (action, body, target = "groups", after) =>
      queue(() => send(action, body, target, after)),
    [queue, send],
  );

  const guarded = useCallback(async (work: () => Promise<void>) => {
    setBusy(true);
    setRefused(null);
    try {
      await work();
      return true;
    } catch (cause) {
      const failed = asRequestFailed(cause);
      setRefused({ status: failed.status, message: failed.message });
      return false;
    } finally {
      setBusy(false);
    }
  }, []);

  const change = useCallback<GroupsControl["change"]>(
    (action, body, target) => guarded(() => store(action, body, target)),
    [guarded, store],
  );

  // The undo is read when its turn comes: a field that lost the focus to the
  // Undo button is stored first, and that is then the last change.
  const takeBack = useCallback(async () => {
    await guarded(() =>
      queue(async () => {
        const held = latestUndo.current;
        if (!held) return;
        await send("undo", () => ({ undo: held.undo }), held.target);
        setUndone((count) => count + 1);
      }),
    );
  }, [guarded, queue, send]);

  return {
    state,
    busy,
    refused,
    undo,
    undone,
    reload,
    change,
    store,
    takeBack,
  };
}
