import type { Translate } from "../language";
import type { PeopleWrite, WriteFailure } from "./usePeopleWrite";

// What a write of people.json did. The page turns it into text in the
// language of the reader, so a switch of language changes the offer too.
export type WriteLabel =
  | { kind: "saved"; name: string }
  | { kind: "detached"; name: string; alias: string }
  | { kind: "added"; name: string; alias: string }
  | { kind: "merged"; source: string; target: string }
  | { kind: "status"; name: string; status: string }
  | { kind: "kept"; name: string }
  | { kind: "ignored"; name: string }
  | { kind: "filed"; name: string; topic: string }
  | { kind: "attached"; name: string; address: string }
  | { kind: "linked"; name: string; target: string }
  | { kind: "unlinked"; name: string }
  | { kind: "distinct"; name: string }
  | { kind: "ignoredBelow"; count: number };

export function writeLabelText(label: WriteLabel, t: Translate): string {
  if (label.kind === "kept") return t("queueKept", { name: label.name });
  if (label.kind === "ignored") return t("queueIgnored", { name: label.name });
  if (label.kind === "filed")
    return t("queueFiled", { name: label.name, topic: label.topic });
  if (label.kind === "attached")
    return t("queueAttached", { name: label.name, address: label.address });
  if (label.kind === "distinct")
    return t("queueMarkedDistinct", { name: label.name });
  if (label.kind === "ignoredBelow")
    return t("queueIgnoredBelow", { count: label.count });
  if (label.kind === "saved") return t("peopleSaved", { name: label.name });
  if (label.kind === "detached")
    return t("peopleDetached", { name: label.name, alias: label.alias });
  if (label.kind === "added")
    return t("peopleAdded", { name: label.name, alias: label.alias });
  if (label.kind === "merged")
    return t("peopleMerged", { source: label.source, target: label.target });
  if (label.kind === "linked")
    return t("orgmeLinked", { name: label.name, target: label.target });
  if (label.kind === "unlinked")
    return t("orgmeUnlinked", { name: label.name });
  return t("peopleStatusSet", { name: label.name, status: label.status });
}

// The error of a write: the status and the message of the server.
export function WriteFailed({
  failure,
  t,
}: {
  failure: WriteFailure;
  t: Translate;
}) {
  return (
    <section className="notice" role="alert">
      <h2>{t("peopleWriteFailed")}</h2>
      <p>
        {failure.status
          ? t("errorStatus", { status: failure.status })
          : t("errorNoAnswer")}
      </p>
      {failure.message ? <p>{failure.message}</p> : null}
    </section>
  );
}

// The result of the last write with the Undo that the server offered.
export function UndoBar({
  control,
  t,
}: {
  control: PeopleWrite<WriteLabel>;
  t: Translate;
}) {
  const { offer } = control;
  if (!offer) return null;
  return (
    <p className="saved undo-bar" role="status">
      <span>{writeLabelText(offer.label, t)}.</span>{" "}
      <button
        type="button"
        className="secondary"
        disabled={control.busy}
        title={t("peopleUndoHint")}
        onClick={() => void control.undo()}
      >
        {t("peopleUndo")}
      </button>{" "}
      <span className="muted">{t("peopleUndoUntil")}</span>
    </p>
  );
}
