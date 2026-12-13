import { useCallback, useEffect, useState } from "react";
import {
  type ChangeTarget,
  type DisputeAction,
  type GroupAction,
  type Groups,
  asRequestFailed,
  changeGroups,
  fetchGroups,
} from "../api";

export type GroupsState =
  | { phase: "loading" }
  | { phase: "failed"; status: number; message: string }
  | { phase: "loaded"; groups: Groups };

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

export interface GroupsControl {
  state: GroupsState;
  // True while the server works on a change. The page then takes no second change.
  busy: boolean;
  refused: Refused | null;
  // The undo of the last change, or null when no change can be taken back.
  undo: LastUndo | null;
  reload: () => void;
  // Sends one change. The promise says whether the server made the change.
  change: (
    action: GroupAction | DisputeAction,
    body: Record<string, unknown>,
    target?: ChangeTarget,
  ) => Promise<boolean>;
}

// Loads the groups and the disputes, and sends each change of the reader to
// the server. The server owns both: the page shows what each answer holds.
export function useGroups(apiBase: string): GroupsControl {
  const [state, setState] = useState<GroupsState>({ phase: "loading" });
  const [attempt, setAttempt] = useState(0);
  const [busy, setBusy] = useState(false);
  const [refused, setRefused] = useState<Refused | null>(null);
  const [undo, setUndo] = useState<LastUndo | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetchGroups(apiBase, controller.signal).then(
      (groups) => setState({ phase: "loaded", groups }),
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
    setUndo(null);
    setAttempt((count) => count + 1);
  }, []);

  const change = useCallback(
    async (
      action: GroupAction | DisputeAction,
      body: Record<string, unknown>,
      target: ChangeTarget = "groups",
    ) => {
      setBusy(true);
      setRefused(null);
      try {
        const groups = await changeGroups(apiBase, action, body, target);
        setState({ phase: "loaded", groups });
        setUndo(groups.undo ? { target, undo: groups.undo } : null);
        return true;
      } catch (cause) {
        const failed = asRequestFailed(cause);
        setRefused({ status: failed.status, message: failed.message });
        return false;
      } finally {
        setBusy(false);
      }
    },
    [apiBase],
  );

  return { state, busy, refused, undo, reload, change };
}
