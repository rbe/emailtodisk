import { useCallback, useRef, useState } from "react";
import {
  type ImportAnswer,
  type ImportBody,
  type ImportKind,
  asRequestFailed,
  runImport,
} from "../api";

export interface ImportFailure {
  status: number;
  message: string;
}

export interface ImportControl {
  // The kind that runs now, or null.
  running: ImportKind | null;
  result: ImportAnswer | null;
  failure: ImportFailure | null;
  run: (body: ImportBody) => void;
}

// The state of the page Import. An import runs only after a click, and one
// import runs at a time: each one can reach the mailbox or use the model.
export function useImport(apiBase: string): ImportControl {
  const [running, setRunning] = useState<ImportKind | null>(null);
  const [result, setResult] = useState<ImportAnswer | null>(null);
  const [failure, setFailure] = useState<ImportFailure | null>(null);
  const started = useRef(new Set<ImportKind>());

  const run = useCallback(
    (body: ImportBody) => {
      if (started.current.has(body.kind)) return;
      started.current.add(body.kind);
      setRunning(body.kind);
      setFailure(null);
      runImport(apiBase, body)
        .then(setResult, (cause: unknown) => {
          const failed = asRequestFailed(cause);
          setFailure({ status: failed.status, message: failed.message });
        })
        .finally(() => {
          started.current.delete(body.kind);
          setRunning(null);
        });
    },
    [apiBase],
  );

  return { running, result, failure, run };
}
