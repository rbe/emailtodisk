import { useCallback, useEffect, useState } from "react";
import {
  type LookupOption,
  type PeopleState,
  asRequestFailed,
  fetchLookups,
  fetchPeopleState,
} from "../api";

export type PeopleListState =
  | { phase: "loading" }
  | { phase: "failed"; status: number; message: string }
  | {
      phase: "loaded";
      state: PeopleState;
      statuses: LookupOption[];
      // The kinds of collective that the Queue files a name under.
      topicKinds: LookupOption[];
      // Counts each answer, so that an editor starts again from the file.
      revision: number;
    };

export interface PeopleListControl {
  list: PeopleListState;
  // Loads again behind the page that shows the error.
  reload: () => void;
  // Reads the directory again and keeps the page. `before` runs in the same
  // step as the page gets the answer. A failure throws.
  refresh: (before?: (state: PeopleState) => void) => Promise<void>;
}

// The directory of people.json and the statuses that the server offers.
// The page asks for both when it opens. The Queue reuses this hook.
export function usePeopleList(apiBase: string): PeopleListControl {
  const [list, setList] = useState<PeopleListState>({ phase: "loading" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    Promise.all([
      fetchPeopleState(apiBase, controller.signal),
      fetchLookups(apiBase, controller.signal),
    ]).then(
      ([state, lookups]) =>
        setList({
          phase: "loaded",
          state,
          statuses: lookups.person_statuses ?? [],
          topicKinds: lookups.topic_kinds ?? [],
          revision: 0,
        }),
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

  const refresh = useCallback(
    async (before?: (state: PeopleState) => void) => {
      const state = await fetchPeopleState(apiBase);
      before?.(state);
      setList((now) =>
        now.phase === "loaded"
          ? { ...now, state, revision: now.revision + 1 }
          : now,
      );
    },
    [apiBase],
  );

  return { list, reload, refresh };
}
