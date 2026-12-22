import { useCallback, useEffect, useRef, useState } from "react";
import {
  type ImportBody,
  type ImportJob,
  type ImportState,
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

export type ImportPlace = Omit<ImportState, "job">;

// What the page assumes until the server has answered.
const WHOLE_MACHINE: ImportPlace = {
  available: true,
  kinds: ["imap", "files", "chat", "url"],
  folder: null,
  summarizes: true,
};

export interface ImportControl {
  // What this server can import, and from where.
  place: ImportPlace;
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
  const [place, setPlace] = useState(WHOLE_MACHINE);
  const [followed, setFollowed] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const [job, setJob] = useState<ImportJob | null>(null);
  const [failure, setFailure] = useState<ImportFailure | null>(null);
  const clicked = useRef(false);
  // The job that this page started: it can end before the first question.
  const own = useRef<string | null>(null);

  const fail = useCallback((cause: unknown) => {
    setFailure(failureOf(cause));
  }, []);

  useEffect(() => {
    const abort = new AbortController();
    fetchImportState(apiBase, abort.signal).then(
      ({ job: last, ...here }) => {
        setPlace(here);
        // A click before this answer follows its own job.
        setFollowed((current) => current ?? last);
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
    let sawItRun = own.current === followed;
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
          // Only 404 ends it: the server started again and knows no such job.
          // Any other failure says nothing about the import.
          if (asRequestFailed(cause).status === 404) setFollowed(null);
          else askAgain();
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
          own.current = id;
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
    const showStop = (answer: ImportJob) =>
      // The import can end before this answer arrives.
      setJob((current) => (current && isOver(current) ? current : answer));
    stopJob(apiBase, followed).then(showStop, (cause: unknown) => {
      // 409: the import ended before the click arrived. The next answer says so.
      if (asRequestFailed(cause).status !== 409) fail(cause);
    });
  }, [apiBase, followed, fail]);

  const running =
    starting || (followed !== null && (job === null || !isOver(job)));
  return {
    place,
    job,
    running,
    blocked: running || !place.available,
    failure,
    run,
    stop,
  };
}
