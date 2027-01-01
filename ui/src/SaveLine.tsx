import { type Autosave, SAVE_LABELS, SaveState } from "@rbe/orgme-ui";
import { asRequestFailed } from "./api";
import type { Language, Translate } from "./language";

// Says whether a form without a save button is stored (ADR-2027-01-01-k7d of
// rbe/orgme-ui), and what the server said when it is not.
export function SaveLine({
  save,
  invalid,
  onUndo,
  t,
}: {
  save: Autosave;
  // Why the form is not valid.
  invalid?: string;
  // Shows what is stored again.
  onUndo: () => void;
  t: Translate;
}) {
  const labels = SAVE_LABELS[t("languageCode") as Language];

  function problemText(error: unknown): string {
    const { status, message } = asRequestFailed(error);
    const said = status
      ? `${t("errorStatus", { status })}. ${message}`
      : t("errorNoAnswer");
    return `${labels.failed} ${said}`;
  }

  return (
    <SaveState
      save={save}
      labels={labels}
      invalid={invalid}
      problemText={problemText}
      onUndo={onUndo}
    />
  );
}
