import { useCallback, useEffect, useRef, useState } from "react";
import {
  type ImportBody,
  type ImportJob,
  WROTE_EVENT,
  asRequestFailed,
  fetchImportState,
  fetchJob,
  startImport,
  stopJob,
} from "../api";

// `status` is null when the import itself failed: the server did answer.
export interface ImportFailure {
  status: number | null;
  message: string;
}

export interface ImportControl {
  // False in the container image, which has no tools to import.
  available: boolean;
  // The import that runs, or the last one of this server.
  job: ImportJob | null;
  running: boolean;
  // No import can start: one runs, or none can run here.
  blocked: boolean;
  failure: ImportFailure | null;
  run: (body: ImportBody) => void;
  stop: () => void;
}

// How long the page waits before it asks again how far the import is.
export const POLL_MILLISECONDS = 1000;

function isOver(job: ImportJob): boolean {
  return job.state === "done" || job.state === "failed";
}

function failureOf(cause: unknown): ImportFailure {
  const { status, message } = asRequestFailed(cause);
  return { status, message };
}

// The state of the page Import. An import runs only after a click, and one
// import runs at a time. It runs in the server, so a reload of the page finds
// it again.
export function useImport(apiBase: string): ImportControl {
  const [available, setAvailable] = useState(true);
  const [followed, setFollowed] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const [job, setJob] = useState<ImportJob | null>(null);
  const [failure, setFailure] = useState<ImportFailure | null>(null);
  const clicked = useRef(false);

  const fail = useCallback((cause: unknown) => {
    setFailure(failureOf(cause));
  }, []);

  useEffect(() => {
    const abort = new AbortController();
    fetchImportState(apiBase, abort.signal).then(
      (state) => {
        setAvailable(state.available);
        // A click before this answer follows its own job.
        setFollowed((current) => current ?? state.job);
      },
      (cause: unknown) => {
        if (!abort.signal.aborted) fail(cause);
      },
    );
    return () => abort.abort();
  }, [apiBase, fail]);

  useEffect(() => {
    if (!followed) return;
    const abort = new AbortController();
    let timer: number | undefined;
    let sawItRun = false;
    const askAgain = () => {
      timer = window.setTimeout(ask, POLL_MILLISECONDS);
    };
    const ask = () => {
      fetchJob(apiBase, followed, abort.signal).then(
        (answer) => {
          setJob(answer);
          setFailure(
            answer.error ? { status: null, message: answer.error } : null,
          );
          if (!isOver(answer)) {
            sawItRun = true;
            askAgain();
          } else if (sawItRun) {
            // The import wrote units: the notice of a stale index asks again.
            document.dispatchEvent(
              new CustomEvent(WROTE_EVENT, { detail: { path: "/api/import" } }),
            );
          }
        },
        (cause: unknown) => {
          if (abort.signal.aborted) return;
          fail(cause);
          // No answer is not the end of the import. An answer such as 404 is:
          // the server started again and knows no such job.
          if (asRequestFailed(cause).status === 0) askAgain();
          else setFollowed(null);
        },
      );
    };
    ask();
    return () => {
      abort.abort();
      window.clearTimeout(timer);
    };
  }, [apiBase, followed, fail]);

  const run = useCallback(
    (body: ImportBody) => {
      if (clicked.current) return;
      clicked.current = true;
      setStarting(true);
      setFailure(null);
      startImport(apiBase, body)
        .then(({ id }) => {
          setJob(null);
          setFollowed(id);
        }, fail)
        .finally(() => {
          clicked.current = false;
          setStarting(false);
        });
    },
    [apiBase, fail],
  );

  const stop = useCallback(() => {
    if (!followed) return;
    stopJob(apiBase, followed).then(setJob, (cause: unknown) => {
      // 409: the import ended before the click arrived. The next answer says so.
      if (asRequestFailed(cause).status !== 409) fail(cause);
    });
  }, [apiBase, followed, fail]);

  const running =
    starting || (followed !== null && (job === null || !isOver(job)));
  return {
    available,
    job,
    running,
    blocked: running || !available,
    failure,
    run,
    stop,
  };
}
