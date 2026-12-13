import { useCallback, useEffect, useState } from "react";
import { type Overview, asRequestFailed, fetchOverview } from "../api";

export type OverviewState =
  | { phase: "loading" }
  | { phase: "failed"; status: number; message: string }
  | { phase: "loaded"; overview: Overview };

// Loads the overview once, and again on each call of `reload`.
export function useOverview(apiBase: string): {
  state: OverviewState;
  reload: () => void;
} {
  const [state, setState] = useState<OverviewState>({ phase: "loading" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    fetchOverview(apiBase, controller.signal).then(
      (overview) => setState({ phase: "loaded", overview }),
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
    setAttempt((count) => count + 1);
  }, []);

  return { state, reload };
}
