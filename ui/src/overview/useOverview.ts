import { useCallback, useEffect, useState } from "react";
import { type Overview, RequestFailed, fetchOverview } from "../api";

export type OverviewState =
  | { phase: "loading" }
  | { phase: "failed"; status: number; message: string }
  | { phase: "loaded"; overview: Overview };

// Loads the overview once, and again on each call of `reload`.
export function useOverview(): { state: OverviewState; reload: () => void } {
  const [state, setState] = useState<OverviewState>({ phase: "loading" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    fetchOverview(controller.signal).then(
      (overview) => setState({ phase: "loaded", overview }),
      (cause: unknown) => {
        if (controller.signal.aborted) return;
        const failed =
          cause instanceof RequestFailed ? cause : new RequestFailed(0, "");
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
    setAttempt((count) => count + 1);
  }, []);

  return { state, reload };
}
