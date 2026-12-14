import { useCallback, useRef, useState } from "react";
import { asRequestFailed, rebuildIndex, reanalyzeUnits } from "../api";

export interface JobFailure {
  status: number;
  message: string;
}

export type JobState<Done> =
  | { phase: "idle" }
  | { phase: "running" }
  | { phase: "done"; done: Done }
  | { phase: "failed"; failure: JobFailure };

export interface Job<Done, Args extends unknown[]> {
  state: JobState<Done>;
  run: (...args: Args) => Promise<void>;
  // Forgets the last answer, as a new card starts.
  reset: () => void;
}

// One request that the reader starts by a click. A second click while it
// runs does nothing. `Done` is what the server answered.
function useJob<Done, Args extends unknown[]>(
  work: (...args: Args) => Promise<Done>,
): Job<Done, Args> {
  const [state, setState] = useState<JobState<Done>>({ phase: "idle" });
  const running = useRef(false);
  const run = useCallback(
    async (...args: Args) => {
      if (running.current) return;
      running.current = true;
      setState({ phase: "running" });
      try {
        setState({ phase: "done", done: await work(...args) });
      } catch (cause) {
        const failed = asRequestFailed(cause);
        setState({
          phase: "failed",
          failure: { status: failed.status, message: failed.message },
        });
      } finally {
        running.current = false;
      }
    },
    [work],
  );
  const reset = useCallback(() => setState({ phase: "idle" }), []);
  return { state, run, reset };
}

// Puts the units of the open card on the Redo list. It answers with the
// number of units that the server added.
export function useReanalyze(apiBase: string) {
  const work = useCallback(
    async (paths: string[], name: string) =>
      (await reanalyzeUnits(apiBase, paths, `queue card: ${name}`)).added ?? 0,
    [apiBase],
  );
  return useJob<number, [string[], string]>(work);
}

// Builds the index again. `after` reads the people again. It answers with
// the number of units that the server counted.
export function useRebuild(apiBase: string, after: () => Promise<void>) {
  const work = useCallback(async () => {
    const built = await rebuildIndex(apiBase);
    await after();
    return built.units;
  }, [apiBase, after]);
  return useJob<number, []>(work);
}
