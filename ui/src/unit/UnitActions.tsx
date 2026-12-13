import { useState } from "react";
import type { Register } from "../api";
import type { Translate } from "../language";
import { Refused } from "../timeline/Refused";
import type { Refusal } from "../timeline/useTimeline";
import type { UnitControl } from "./useUnit";

// File as knowledge, File as correspondence, and Re-analyze. Re-analyze runs
// only when the reader presses the button: it puts the unit on the Redo list.
export function UnitActions({
  register,
  control,
  t,
}: {
  register: string;
  control: UnitControl;
  t: Translate;
}) {
  const [refused, setRefused] = useState<Refusal | null>(null);
  const filed: Register =
    register === "knowledge" ? "knowledge" : "correspondence";

  async function run(work: () => Promise<Refusal | null>) {
    setRefused(null);
    const answer = await work();
    if (answer) setRefused(answer);
  }

  return (
    <>
      <div className="row">
        <button
          type="button"
          className="secondary"
          aria-pressed={filed === "knowledge"}
          disabled={control.busy}
          onClick={() => void run(() => control.refile("knowledge"))}
        >
          {t("fileAsKnowledge")}
        </button>
        <button
          type="button"
          className="secondary"
          aria-pressed={filed === "correspondence"}
          disabled={control.busy}
          onClick={() => void run(() => control.refile("correspondence"))}
        >
          {t("fileAsCorrespondence")}
        </button>
        <button
          type="button"
          className="secondary"
          disabled={control.busy}
          onClick={() => void run(() => control.reanalyze())}
        >
          {t("reanalyze")}
        </button>
      </div>
      {refused ? (
        <Refused title="changeRefused" refusal={refused} t={t} />
      ) : null}
    </>
  );
}
