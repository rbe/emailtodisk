import { type ReactNode, useState } from "react";
import type {
  UnitActionItem,
  UnitCorrection,
  UnitCorrectionBody,
  UnitDetail,
  UnitEvent,
  WithdrawBody,
} from "../api";
import type { Translate } from "../language";
import { Refused } from "../timeline/Refused";
import { Badges } from "../timeline/RecordCard";
import type { Refusal, Written } from "../timeline/useTimeline";
import { findCorrection } from "./entries";
import { type ReviewKind, correctionFields } from "./fields";
import { CorrectForm, HideForm } from "./ReviewForms";

// What a card reviews: the unit, the kind of record, its ordinal (a gist has
// none), and the record as the server sent it.
export interface ReviewSubject {
  path: string;
  kind: ReviewKind;
  ordinal: number | null;
  record: UnitEvent | UnitActionItem | GistRecord;
}

// The gist as a record: its words, and what review did to it.
export interface GistRecord {
  gist: string;
  review: string;
  review_was: Record<string, unknown>;
}

export interface Writer {
  review: (body: UnitCorrectionBody | WithdrawBody) => Promise<Written>;
  busy: boolean;
  eventKinds: string[];
}

type Mode = "correct" | "hide" | null;

function ActionButtons({
  subject,
  entries,
  mode,
  setMode,
  withdraw,
  busy,
  t,
}: {
  subject: ReviewSubject;
  entries: UnitCorrection[];
  mode: Mode;
  setMode: (mode: Mode) => void;
  withdraw: (number: number) => void;
  busy: boolean;
  t: Translate;
}) {
  const { kind, ordinal, record } = subject;
  const toggle = (name: "correct" | "hide") =>
    setMode(mode === name ? null : name);
  const withdrawButton = (
    label: "restore" | "undo" | "withdraw",
    number: number,
  ) => (
    <button
      type="button"
      className="secondary"
      disabled={busy}
      title={t("withdrawLatestTitle", { number })}
      onClick={() => withdraw(number)}
    >
      {t(label)}
    </button>
  );
  if (record.review === "hidden") {
    const found = findCorrection(entries, kind, ordinal, "hide");
    return found === null ? null : withdrawButton("restore", found);
  }
  if (record.review === "added") {
    const found = findCorrection(entries, kind, ordinal, "add");
    return found === null ? null : withdrawButton("withdraw", found);
  }
  const undo =
    record.review === "amended"
      ? findCorrection(entries, kind, ordinal, "amend")
      : null;
  return (
    <>
      <button
        type="button"
        className="secondary"
        aria-expanded={mode === "correct"}
        onClick={() => toggle("correct")}
      >
        {t("correct")}
      </button>
      {kind === "gist" ? null : (
        <button
          type="button"
          className="secondary"
          aria-expanded={mode === "hide"}
          onClick={() => toggle("hide")}
        >
          {t("hide")}
        </button>
      )}
      {undo === null ? null : withdrawButton("undo", undo)}
    </>
  );
}

// One record of the unit with what review did to it, and the controls that
// correct it: Correct, Hide, Restore, Undo, and Withdraw. A refusal shows in
// the card where the reader made the request.
export function ReviewCard({
  subject,
  unit,
  writer,
  label,
  children,
  t,
}: {
  subject: ReviewSubject;
  unit: UnitDetail;
  writer: Writer;
  // Names the card, so that the controls of one record are told from the next.
  label: string;
  children: ReactNode;
  t: Translate;
}) {
  const [mode, setMode] = useState<Mode>(null);
  const [refused, setRefused] = useState<Refusal | null>(null);
  const close = () => setMode(null);
  const send = (body: UnitCorrectionBody) => writer.review(body);

  async function withdraw(number: number) {
    setRefused(null);
    const answer = await writer.review({
      path: subject.path,
      withdraw: number,
    });
    if (answer) setRefused(answer);
  }

  const prose = subject.kind === "gist" && unit.strategy === "prose";
  return (
    <div
      role="group"
      aria-label={label}
      className={
        subject.record.review === "hidden"
          ? "review-card is-hidden"
          : "review-card"
      }
    >
      <div className="review-body">{children}</div>
      <Badges record={subject.record} t={t} />
      {prose ? (
        <p className="caption">{t("proseNote")}</p>
      ) : (
        <div className="review-actions row tight">
          <ActionButtons
            subject={subject}
            entries={unit.corrections}
            mode={mode}
            setMode={setMode}
            withdraw={(number) => void withdraw(number)}
            busy={writer.busy}
            t={t}
          />
        </div>
      )}
      {mode === "correct" ? (
        <CorrectForm
          subject={subject}
          fields={correctionFields(subject.kind)}
          kinds={writer.eventKinds}
          busy={writer.busy}
          send={send}
          close={close}
          t={t}
        />
      ) : null}
      {mode === "hide" ? (
        <HideForm
          subject={subject}
          busy={writer.busy}
          send={send}
          close={close}
          t={t}
        />
      ) : null}
      {refused ? (
        <Refused title="correctionRefused" refusal={refused} t={t} />
      ) : null}
    </div>
  );
}
