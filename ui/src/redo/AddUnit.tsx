import { type FormEvent, useId, useState } from "react";
import type { Translate } from "../language";
import type { RedoControl } from "./useRedo";

// Puts one unit on the Redo list. An empty path is refused here, with a
// message that stays until the next try.
export function AddUnit({
  control,
  t,
}: {
  control: RedoControl;
  t: Translate;
}) {
  const [path, setPath] = useState("");
  const [reason, setReason] = useState("");
  const [missing, setMissing] = useState(false);
  const missingId = useId();
  const adding = control.isBusy("add");

  async function submit(event: FormEvent) {
    event.preventDefault();
    const wanted = path.trim();
    setMissing(wanted === "");
    if (wanted === "") return;
    if (await control.add(wanted, reason.trim())) setPath("");
  }

  return (
    <form className="row" onSubmit={(event) => void submit(event)}>
      <label>
        {t("redoUnitPath")}
        <input
          type="text"
          autoComplete="off"
          placeholder={t("redoPathExample")}
          value={path}
          aria-invalid={missing}
          aria-describedby={missing ? missingId : undefined}
          onChange={(event) => setPath(event.target.value)}
        />
      </label>
      <label>
        {t("redoReason")}
        <input
          type="text"
          autoComplete="off"
          placeholder={t("redoReasonExample")}
          value={reason}
          onChange={(event) => setReason(event.target.value)}
        />
      </label>
      <button type="submit" className="keep" disabled={adding}>
        {t("redoAdd")}
      </button>
      <button
        type="button"
        className="secondary"
        disabled={control.isBusy("index")}
        onClick={control.rebuild}
      >
        {t("redoRebuildIndex")}
      </button>
      {missing ? (
        <p id={missingId} role="alert">
          {t("redoPathMissing")}
        </p>
      ) : null}
    </form>
  );
}
