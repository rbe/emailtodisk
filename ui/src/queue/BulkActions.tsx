import type { QueueItem } from "../api";
import type { Translate } from "../language";
import type { WriteLabel } from "../people/UndoBar";
import type { PeopleWrite } from "../people/usePeopleWrite";
import type { Job } from "./useQueueJobs";

// The two actions on the whole file: Ignore below this count takes the
// mention count of the open card as the threshold, as the classic UI does.
// Rebuild index reads the archive again and uses no model. Each runs only on
// a click.
export function BulkActions({
  item,
  control,
  rebuild,
  t,
}: {
  item: QueueItem | null;
  control: PeopleWrite<WriteLabel>;
  rebuild: Job<number, []>;
  t: Translate;
}) {
  const threshold = item?.mentions ?? 0;

  function ignoreBelow(): void {
    if (threshold < 1) return;
    void control.write(
      "ignore-below",
      { threshold },
      { kind: "ignoredBelow", count: threshold },
    );
  }

  const state = rebuild.state;
  return (
    <section className="bulk">
      <div className="row">
        <button
          type="button"
          className="secondary"
          disabled={threshold < 1 || control.busy}
          aria-describedby="ignore-below-help"
          onClick={ignoreBelow}
        >
          {t("queueIgnoreBelow")}
        </button>
        <button
          type="button"
          className="secondary"
          disabled={state.phase === "running"}
          aria-describedby="rebuild-help"
          onClick={() => void rebuild.run()}
        >
          {t("queueRebuild")}
        </button>
      </div>
      <p className="caption" id="ignore-below-help">
        {threshold >= 1
          ? t("queueIgnoreBelowHelp", { count: threshold })
          : t("queueIgnoreBelowNoCard")}
      </p>
      <p className="caption" id="rebuild-help">
        {t("queueRebuildHelp")}
      </p>
      {state.phase === "running" ? (
        <p role="status">{t("queueRebuilding")}</p>
      ) : null}
      {state.phase === "done" ? (
        <p role="status">{t("queueRebuilt", { units: state.done })}</p>
      ) : null}
      {state.phase === "failed" ? (
        <section className="notice" role="alert">
          <h2>{t("queueRebuildFailed")}</h2>
          <p>
            {state.failure.status
              ? t("errorStatus", { status: state.failure.status })
              : t("errorNoAnswer")}
          </p>
          {state.failure.message ? <p>{state.failure.message}</p> : null}
        </section>
      ) : null}
    </section>
  );
}
