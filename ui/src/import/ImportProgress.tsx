import type { ImportJob } from "../api";
import type { Translate } from "../language";
import type { ImportControl } from "./useImport";

function stepText(job: ImportJob, t: Translate): string {
  if (job.stopping) return t("importStopping");
  const { step } = job;
  if (!step?.total) return t("importing");
  // `done` items are finished, so the next one is in work.
  const inWork = Math.min(step.done + 1, step.total);
  return t(`importStep_${step.name}`, { done: inWork, total: step.total });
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
      <p>{job ? stepText(job, t) : t("importing")}</p>
      <div className="row">
        <progress
          aria-label={t("importProgress")}
          value={job?.progress ?? undefined}
          max={1}
        />
        <button type="button" disabled={!job || job.stopping} onClick={stop}>
          {t("importStop")}
        </button>
      </div>
    </section>
  );
}
