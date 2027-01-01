import { useCallback, useRef } from "react";

// Runs one write after the other, in the order of the calls, so that the answer
// of an older write never replaces the answer of a newer one. A write that
// fails rejects for its caller and does not stop the writes behind it.
export function useWriteQueue(): <T>(work: () => Promise<T>) => Promise<T> {
  const last = useRef<Promise<unknown>>(Promise.resolve());
  return useCallback(<T>(work: () => Promise<T>): Promise<T> => {
    const run = last.current.then(work);
    // The caller of `work` gets the error. The chain only waits for the end.
    last.current = run.catch(() => undefined);
    return run;
  }, []);
}
