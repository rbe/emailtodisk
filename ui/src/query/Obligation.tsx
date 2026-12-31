import type { ClosedBy, QueryNote, QueryRecord, RecordRef } from "../api";
import type { Translate } from "../language";
import { clip } from "../timeline/RecordCard";
import { valueName } from "../valueNames";
import { oneLine } from "./hitText";

function refLabel(ref: RecordRef, t: Translate): string {
  return ref.kind === "other" && ref.subtype
    ? ref.subtype
    : valueName(ref.kind ?? "", t);
}

// "<unit path>#<ordinal> kind "description" (detail)".
function recordRefText(ref: RecordRef, t: Translate): string {
  const detail = ref.detail ? ` (${ref.detail})` : "";
  return `${ref.record ?? ""} ${refLabel(ref, t)} "${clip(oneLine(ref.description), 160)}"${detail}`;
}

// The words of the owner, whole.
function noteText(written: QueryNote, t: Translate): string {
  const when = [written.on, written.medium].filter(Boolean).join(", ");
  return t(when ? "noteTextWhen" : "noteText", {
    when,
    note: oneLine(written.note),
  });
}

// Where a refusal was found, by the derivation of the relation that carries it.
export function closedByText(closed: ClosedBy, t: Translate): string {
  if (closed.note) {
    return t("refusedOffChannel", { note: noteText(closed.note, t) });
  }
  const derivation = closed.derivation ?? "";
  const words =
    derivation === "reply-edge"
      ? t("refusedInReply")
      : derivation === "model"
        ? t("refusedByRelate")
        : t("refusedBy", { derivation });
  return closed.record ? `${words}: ${recordRefText(closed, t)}` : words;
}

// Under an obligation that the question lists: whether it is uncertain,
// overdue, or possibly answered, each candidate beside it, and each note on it
// that does not say how it ended. Nothing for a record that another question found.
export function ObligationLines({
  record,
  t,
}: {
  record: QueryRecord;
  t: Translate;
}) {
  if (!Array.isArray(record.candidates)) return null;
  const marks: string[] = [];
  if (record.uncertain_because) marks.push(t("obligationUncertain"));
  if (record.overdue) marks.push(t("obligationOverdue"));
  if (record.owner_side === "payer") marks.push(t("ownerPayer"));
  if (record.owner_side === "payee") marks.push(t("ownerPayee"));
  if (record.possibly_answered || record.candidates.length) {
    marks.push(t("obligationPossiblyAnswered"));
  }
  const lines: string[] = [];
  if (record.uncertain_because) lines.push(record.uncertain_because);
  for (const ref of record.candidates) {
    lines.push(t("candidateLine", { ref: recordRefText(ref, t) }));
  }
  for (const written of record.notes ?? []) {
    lines.push(t("noteNoOutcome", { note: noteText(written, t) }));
  }
  return (
    <>
      {marks.length ? (
        <p className="caption obligation-marks">{marks.join(" · ")}</p>
      ) : null}
      {lines.length ? (
        <ul className="obligation-lines">
          {lines.map((line, position) => (
            <li key={position}>{line}</li>
          ))}
        </ul>
      ) : null}
    </>
  );
}
