import { useCallback, useEffect, useState } from "react";
import { type PersonCard, asRequestFailed, fetchPersonCard } from "../api";

export type CardState =
  | { name: string; phase: "loading" }
  | { name: string; phase: "failed"; status: number; message: string }
  | { name: string; phase: "loaded"; card: PersonCard };

export interface QueueCardControl {
  card: CardState | null;
  // Asks for the card again behind the error.
  reload: () => void;
}

// The evidence of the open name. Each request is aborted when the name or
// `revision` changes, so the answer for a card that the reader moved past is
// never shown. An answer for another name is dropped too. A new revision of
// the same name keeps the old evidence until the new one arrives.
export function useQueueCard(
  apiBase: string,
  name: string | null,
  revision: number,
): QueueCardControl {
  const [held, setHeld] = useState<CardState | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (name === null) return;
    const controller = new AbortController();
    fetchPersonCard(apiBase, name, controller.signal).then(
      (card) => {
        if (controller.signal.aborted || (card.name && card.name !== name))
          return;
        setHeld({ name, phase: "loaded", card });
      },
      (cause: unknown) => {
        if (controller.signal.aborted) return;
        const failed = asRequestFailed(cause);
        setHeld({
          name,
          phase: "failed",
          status: failed.status,
          message: failed.message,
        });
      },
    );
    return () => controller.abort();
  }, [apiBase, name, revision, attempt]);

  const reload = useCallback(() => {
    setHeld((now) => (now ? { name: now.name, phase: "loading" } : now));
    setAttempt((n) => n + 1);
  }, []);

  // A card of another name is not shown: the new name starts without it.
  const card: CardState | null =
    name === null
      ? null
      : held && held.name === name
        ? held
        : { name, phase: "loading" };
  return { card, reload };
}
