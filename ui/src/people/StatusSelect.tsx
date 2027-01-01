import { type KeyboardEvent, useRef, useState } from "react";
import type { LookupOption } from "../api";
import type { Translate } from "../language";
import { valueName } from "../valueNames";

// The status of an entry. A click on a status stores it at once. The arrow keys
// pass over the statuses between two of them, and "ignore" removes the notes
// and the addresses of a person. So a status of the keyboard is stored when the
// reader presses Enter or leaves the field.
export function StatusSelect({
  status,
  statuses,
  store,
  t,
}: {
  // The stored status, or "" when the server offers no such status.
  status: string;
  statuses: readonly LookupOption[];
  store: (status: string) => void;
  t: Translate;
}) {
  const [passed, setPassed] = useState<string | null>(null);
  const byKeyboard = useRef(false);

  function change(next: string): void {
    if (byKeyboard.current) setPassed(next);
    else store(next);
  }

  function settle(): void {
    byKeyboard.current = false;
    setPassed(null);
    if (passed !== null && passed !== status) store(passed);
  }

  function onKeyDown(event: KeyboardEvent): void {
    if (event.key === "Enter") settle();
    else byKeyboard.current = true;
  }

  return (
    <label>
      {t("peopleStatus")}
      <select
        value={passed ?? status}
        onPointerDown={() => (byKeyboard.current = false)}
        onKeyDown={onKeyDown}
        onBlur={settle}
        onChange={(event) => change(event.target.value)}
      >
        {status === "" ? (
          <option value="" disabled>
            —
          </option>
        ) : null}
        {statuses.map((option) => (
          <option key={option.value} value={option.value}>
            {valueName(option.value, t, option.label)}
          </option>
        ))}
      </select>
      {passed !== null && passed !== status ? (
        <span className="caption" role="status">
          {t("peopleStatusWaits")}
        </span>
      ) : null}
    </label>
  );
}
