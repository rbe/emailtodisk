import type { UnitDetail } from "../api";
import type { Translate } from "../language";
import { editedNames } from "./unitText";

// Which files the owner corrected by hand, and what that means for the unit.
export function EditedHint({ unit, t }: { unit: UnitDetail; t: Translate }) {
  const names = editedNames(unit);
  if (names.length === 0) return null;
  return (
    <p className="caption review-hint">
      {t(names.length === 1 ? "editedHintOne" : "editedHintMany", {
        names: names.join(", "),
      })}
    </p>
  );
}
