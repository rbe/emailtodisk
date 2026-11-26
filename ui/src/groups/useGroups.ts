import { useCallback, useEffect, useState } from "react";
import {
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

export interface GroupsControl {
  state: GroupsState;
  // True while the server works on a change. The page then takes no second change.
  busy: boolean;
  refused: Refused | null;
  // The undo of the last change, or null when no change can be taken back.
  undo: unknown;
  reload: () => void;
  // Sends one change. The promise says whether the server made the change.
  change: (
    action: GroupAction,
    body: Record<string, unknown>,
  ) => Promise<boolean>;
}

// Loads the groups, and sends each change of the reader to the server. The
// server owns the groups: the page shows what each answer holds.
export function useGroups(): GroupsControl {
  const [state, setState] = useState<GroupsState>({ phase: "loading" });
  const [attempt, setAttempt] = useState(0);
  const [busy, setBusy] = useState(false);
  const [refused, setRefused] = useState<Refused | null>(null);
  const [undo, setUndo] = useState<unknown>(null);

  useEffect(() => {
    const controller = new AbortController();
    fetchGroups(controller.signal).then(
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
  }, [attempt]);

  const reload = useCallback(() => {
    setState({ phase: "loading" });
    setRefused(null);
    setUndo(null);
    setAttempt((count) => count + 1);
  }, []);

  const change = useCallback(
    async (action: GroupAction, body: Record<string, unknown>) => {
      setBusy(true);
      setRefused(null);
      try {
        const groups = await changeGroups(action, body);
        setState({ phase: "loaded", groups });
        setUndo(groups.undo ?? null);
        return true;
      } catch (cause) {
        const failed = asRequestFailed(cause);
        setRefused({ status: failed.status, message: failed.message });
        return false;
      } finally {
        setBusy(false);
      }
    },
    [],
  );

  return { state, busy, refused, undo, reload, change };
}
