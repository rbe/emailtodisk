import { useCallback, useEffect, useState } from "react";
import {
  type CorrectionAnswer,
  type Register,
  type UnitCorrectionBody,
  type UnitDetail,
  type WithdrawBody,
  asRequestFailed,
  correct,
  fetchLookups,
  fetchUnit,
  reanalyzeUnit,
  refileUnit,
} from "../api";
import type { Refusal, Written } from "../timeline/useTimeline";

export type UnitState =
  | { phase: "loading" }
  | { phase: "notFound" }
  | { phase: "failed"; status: number; message: string }
  | { phase: "loaded"; unit: UnitDetail };

// What the server took last, for the line above the tabs.
export type Said =
  | { kind: "correction"; answer: CorrectionAnswer }
  | { kind: "refiled"; register: Register; note: string }
  | { kind: "queued" };

export interface UnitControl {
  state: UnitState;
  eventKinds: string[];
  // True while a write runs. The page then takes no second write.
  busy: boolean;
  said: Said | null;
  reload: () => void;
  review: (body: UnitCorrectionBody | WithdrawBody) => Promise<Written>;
  refile: (register: Register) => Promise<Written>;
  reanalyze: () => Promise<Written>;
}

function refusal(cause: unknown): Refusal {
  const failed = asRequestFailed(cause);
  return { status: failed.status, message: failed.message };
}

// Loads one unit, and sends each write to the server. After a write the page
// loads the unit again and keeps the old unit on the screen meanwhile: the
// server owns each record and each state.
export function useUnit(apiBase: string, path: string): UnitControl {
  const [state, setState] = useState<UnitState>({ phase: "loading" });
  const [attempt, setAttempt] = useState(0);
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState<Said | null>(null);
  const [kinds, setKinds] = useState<string[]>([]);

  useEffect(() => {
    const controller = new AbortController();
    fetchUnit(apiBase, path, controller.signal).then(
      (unit) => setState({ phase: "loaded", unit }),
      (cause: unknown) => {
        if (controller.signal.aborted) return;
        const failed = asRequestFailed(cause);
        setState(
          failed.status === 404
            ? { phase: "notFound" }
            : {
                phase: "failed",
                status: failed.status,
                message: failed.message,
              },
        );
      },
    );
    return () => controller.abort();
  }, [apiBase, path, attempt]);

  useEffect(() => {
    const controller = new AbortController();
    fetchLookups(apiBase, controller.signal).then(
      (lookups) => setKinds(lookups.event_kinds.map((row) => row.value)),
      () => {
        // Without the lookups the select of kinds offers the kind of the record only.
      },
    );
    return () => controller.abort();
  }, [apiBase]);

  const reload = useCallback(() => {
    setState({ phase: "loading" });
    setSaid(null);
    setAttempt((count) => count + 1);
  }, []);

  const write = useCallback(
    async (work: () => Promise<Said>): Promise<Written> => {
      setBusy(true);
      let result: Said;
      try {
        result = await work();
      } catch (cause) {
        return refusal(cause);
      } finally {
        setBusy(false);
      }
      setSaid(result);
      setAttempt((count) => count + 1);
      return null;
    },
    [],
  );

  const review = useCallback(
    (body: UnitCorrectionBody | WithdrawBody) =>
      write(async () => ({
        kind: "correction",
        answer: await correct(apiBase, body),
      })),
    [apiBase, write],
  );

  const refile = useCallback(
    (register: Register) =>
      write(async () => {
        const answer = await refileUnit(apiBase, path, register);
        return { kind: "refiled", register, note: answer.note };
      }),
    [apiBase, path, write],
  );

  const reanalyze = useCallback(
    () =>
      write(async () => {
        await reanalyzeUnit(apiBase, path, "open unit");
        return { kind: "queued" };
      }),
    [apiBase, path, write],
  );

  return {
    state,
    eventKinds: kinds,
    busy,
    said,
    reload,
    review,
    refile,
    reanalyze,
  };
}
