import { useCallback, useEffect, useState } from "react";
import { WROTE_EVENT, fetchIndexState, rebuildIndex } from "./api";
import { useApiBase } from "./apiBase";
import type { Translate } from "./language";

// The index resolves names through people.json when it is built. This notice
// says when the file has changed since. The reader rebuilds the index with the
// button, and nothing rebuilds it unasked. A failed check keeps a shown notice,
// and otherwise says that the state of the index is not known.
export function StaleIndex({ t }: { t: Translate }) {
  const apiBase = useApiBase();
  const [stale, setStale] = useState(false);
  const [failed, setFailed] = useState(false);
  const [busy, setBusy] = useState(false);

  const [checkFailed, setCheckFailed] = useState(false);

  const check = useCallback(() => {
    fetchIndexState(apiBase).then(
      (state) => {
        setCheckFailed(false);
        setStale(state.people_changed === true);
      },
      () => setCheckFailed(true),
    );
  }, [apiBase]);

  useEffect(() => {
    check();
    // A change made with `corpus people` while this tab was in the background.
    const onVisible = () => {
      if (!document.hidden) check();
    };
    document.addEventListener("visibilitychange", onVisible);
    document.addEventListener(WROTE_EVENT, check);
    return () => {
      document.removeEventListener("visibilitychange", onVisible);
      document.removeEventListener(WROTE_EVENT, check);
    };
  }, [check]);

  async function rebuild() {
    setBusy(true);
    setFailed(false);
    try {
      await rebuildIndex(apiBase);
      setStale(false);
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }

  if (!stale && checkFailed) {
    return (
      <section className="notice" role="status">
        <p>{t("indexStateUnknown")}</p>
      </section>
    );
  }
  if (!stale) return null;
  return (
    <section className="notice" role="status">
      <p>{t("indexStale")}</p>
      {failed ? <p role="alert">{t("queueRebuildFailed")}</p> : null}
      <button type="button" disabled={busy} onClick={() => void rebuild()}>
        {t("queueRebuild")}
      </button>
    </section>
  );
}
