import type { ImportJob } from "../api";
import type { Translate } from "../language";
import type { ImportControl } from "./useImport";

function stepText(job: ImportJob | null, t: Translate): string {
  if (job?.stopping) return t("importStopping");
  return job?.step ? t(`importStep_${job.step.name}`) : t("importing");
}

function countText(job: ImportJob | null, t: Translate): string {
  const step = job?.step;
  if (!step?.total) return "";
  // `done` items are finished, so the next one is in work.
  const inWork = Math.min(step.done + 1, step.total);
  return t("importCount", { done: inWork, total: step.total });
}

// The import that runs: its step, its bar, and the button that stops it.
export function ImportProgress({
  control,
  t,
}: {
  control: ImportControl;
  t: Translate;
}) {
  const { job, running, stop } = control;
  if (!running) return null;
  return (
    <section className="notice older" aria-label={t("importProgress")}>
      {/* The step only: a screen reader would read out each change of the count. */}
      <p role="status">{stepText(job, t)}</p>
      <div className="row">
        <progress
          aria-label={t("importProgress")}
          value={job?.progress ?? undefined}
          max={1}
        />
        <span>{countText(job, t)}</span>
        <button type="button" disabled={!job || job.stopping} onClick={stop}>
          {t("importStop")}
        </button>
      </div>
    </section>
  );
}
