import { useState } from "react";
import type { RedoUnit } from "../api";
import type { Translate } from "../language";
import { type RedoControl, busyKey } from "./useRedo";

// One unit of the Redo list with its actions. Convert and Summarize use the
// local model, so each runs only on a click.
export function RedoUnitRow({
  unit,
  control,
  t,
}: {
  unit: RedoUnit;
  control: RedoControl;
  t: Translate;
}) {
  const [retranscribe, setRetranscribe] = useState(false);
  const { path } = unit;
  return (
    <li>
      <div>
        <p className="path">{path}</p>
        {unit.reason ? <p className="caption">{unit.reason}</p> : null}
      </div>
      <div className="row">
        <label className="caption" title={t("redoRetranscribeHint")}>
          <input
            type="checkbox"
            checked={retranscribe}
            onChange={(event) => setRetranscribe(event.target.checked)}
          />{" "}
          {t("redoRetranscribe")}
        </label>
        <button
          type="button"
          className="keep"
          aria-label={`${t("redoConvert")} ${path}`}
          disabled={control.isBusy(busyKey("convert", path))}
          onClick={() => control.convert(path, retranscribe)}
        >
          {t("redoConvert")}
        </button>
        <button
          type="button"
          className="merge"
          aria-label={`${t("redoSummarize")} ${path}`}
          disabled={control.isBusy(busyKey("summarize", path))}
          onClick={() => control.summarize(path)}
        >
          {t("redoSummarize")}
        </button>
        <button
          type="button"
          className="secondary"
          aria-label={`${t("redoRemove")} ${path}`}
          disabled={control.isBusy(busyKey("remove", path))}
          onClick={() => control.remove(path)}
        >
          {t("redoRemove")}
        </button>
      </div>
    </li>
  );
}
