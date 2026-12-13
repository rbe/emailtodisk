import { useCallback, useEffect, useRef, useState } from "react";
import {
  type RedoUnit,
  addRedoUnit,
  asRequestFailed,
  convertRedoUnit,
  fetchRedoList,
  rebuildIndex,
  removeRedoUnit,
  summarizeRedoUnit,
} from "../api";

export type ListState =
  | { phase: "loading" }
  | { phase: "failed"; status: number; message: string }
  | { phase: "loaded"; units: RedoUnit[] };

// What the last action did. The page turns it into text in the language of
// the reader. `message` is the text of the server, shown as it is.
export type RedoStatus =
  | { kind: "converting" }
  | { kind: "summarizing" }
  | { kind: "converted"; failed: boolean; message: string }
  | { kind: "summarized" }
  | { kind: "removed" }
  | { kind: "indexRebuilt"; units: number };

export interface ActionFailure {
  status: number;
  message: string;
}

export interface RedoControl {
  list: ListState;
  status: RedoStatus | null;
  failure: ActionFailure | null;
  // True while the request of this button runs. Keys: "add", "index",
  // and "convert", "summarize", "remove" followed by "|" and the path.
  isBusy: (key: string) => boolean;
  reload: () => void;
  add: (path: string, reason: string) => Promise<boolean>;
  convert: (path: string, retranscribe: boolean) => void;
  summarize: (path: string) => void;
  remove: (path: string) => void;
  rebuild: () => void;
}

export function busyKey(action: string, path = ""): string {
  return path ? `${action}|${path}` : action;
}

// The state of the page Redo. The page asks for the list when it opens. It
// converts, summarizes, and rebuilds the index only after a click, and each
// button runs one request at a time (the model runs once for each click).
export function useRedo(apiBase: string): RedoControl {
  const [list, setList] = useState<ListState>({ phase: "loading" });
  const [status, setStatus] = useState<RedoStatus | null>(null);
  const [failure, setFailure] = useState<ActionFailure | null>(null);
  const [busy, setBusy] = useState<ReadonlySet<string>>(new Set());
  const running = useRef(new Set<string>());
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    fetchRedoList(apiBase, controller.signal).then(
      (answer) => setList({ phase: "loaded", units: answer.units ?? [] }),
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

  const reload = useCallback(() => {
    setList({ phase: "loading" });
    setAttempt((n) => n + 1);
  }, []);

  const guarded = useCallback(
    async (key: string, work: () => Promise<void>): Promise<boolean> => {
      if (running.current.has(key)) return false;
      running.current.add(key);
      setBusy(new Set(running.current));
      setFailure(null);
      try {
        await work();
        return true;
      } catch (cause) {
        const failed = asRequestFailed(cause);
        setStatus(null);
        setFailure({ status: failed.status, message: failed.message });
        return false;
      } finally {
        running.current.delete(key);
        setBusy(new Set(running.current));
      }
    },
    [],
  );

  const keep = useCallback((units: RedoUnit[]) => {
    setList({ phase: "loaded", units });
  }, []);

  return {
    list,
    status,
    failure,
    isBusy: (key) => busy.has(key),
    reload,
    add: (path, reason) =>
      guarded(busyKey("add"), async () => {
        keep((await addRedoUnit(apiBase, path, reason)).units ?? []);
      }),
    convert: (path, retranscribe) => {
      void guarded(busyKey("convert", path), async () => {
        setStatus({ kind: "converting" });
        const answer = await convertRedoUnit(apiBase, path, retranscribe);
        setStatus({
          kind: "converted",
          failed: Boolean(answer.failed),
          message: String(answer.message ?? "").trim(),
        });
      });
    },
    summarize: (path) => {
      void guarded(busyKey("summarize", path), async () => {
        setStatus({ kind: "summarizing" });
        await summarizeRedoUnit(apiBase, path);
        setStatus({ kind: "summarized" });
      });
    },
    remove: (path) => {
      void guarded(busyKey("remove", path), async () => {
        keep((await removeRedoUnit(apiBase, path)).units ?? []);
        setStatus({ kind: "removed" });
      });
    },
    rebuild: () => {
      void guarded(busyKey("index"), async () => {
        const answer = await rebuildIndex(apiBase);
        setStatus({ kind: "indexRebuilt", units: answer.units });
      });
    },
  };
}
