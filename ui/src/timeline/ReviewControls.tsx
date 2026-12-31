import { type FormEvent, useState } from "react";
import type { CorrectionBody, TimelineRecord } from "../api";
import type { Translate } from "../language";
import { valueName } from "../valueNames";
import {
  type CorrectionValues,
  changedValues,
  currentValues,
} from "./corrections";
import { Refused } from "./Refused";
import type { Refusal, TimelineControl } from "./useTimeline";

type Mode = "correct" | "hide" | null;

function KindSelect({
  value,
  kinds,
  onChange,
  t,
}: {
  value: string;
  kinds: string[];
  onChange: (value: string) => void;
  t: Translate;
}) {
  const options = value && !kinds.includes(value) ? [value, ...kinds] : kinds;
  return (
    <select value={value} onChange={(event) => onChange(event.target.value)}>
      {value ? null : <option value="">—</option>}
      {options.map((kind) => (
        <option key={kind} value={kind}>
          {valueName(kind, t)}
        </option>
      ))}
    </select>
  );
}

function bodyFor(
  record: TimelineRecord,
  action: "amend" | "hide",
  reason: string,
  set?: Record<string, string>,
): CorrectionBody {
  const body: CorrectionBody = {
    path: record.path,
    record: "event",
    position: record.ordinal,
    action,
  };
  if (set) body.set = set;
  if (reason.trim()) body.reason = reason.trim();
  return body;
}

function Actions({
  mode,
  busy,
  cancel,
  submitLabel,
  t,
}: {
  mode: "correct" | "hide";
  busy: boolean;
  cancel: () => void;
  submitLabel: string;
  t: Translate;
}) {
  return (
    <div className="row tight">
      <button type="submit" disabled={busy} data-mode={mode}>
        {submitLabel}
      </button>
      <button type="button" className="secondary" onClick={cancel}>
        {t("cancel")}
      </button>
    </div>
  );
}

// Correct sends only the fields that the reader changed: the server refuses
// a no-op, and a field sent unchanged would be recorded as a claim the
// reader never made.
function CorrectForm({
  record,
  control,
  close,
  t,
}: {
  record: TimelineRecord;
  control: TimelineControl;
  close: () => void;
  t: Translate;
}) {
  const [values, setValues] = useState<CorrectionValues>(currentValues(record));
  const [reason, setReason] = useState("");
  const [problem, setProblem] = useState("");
  const [refused, setRefused] = useState<Refusal | null>(null);
  const set = (field: keyof CorrectionValues) => (value: string) =>
    setValues((current) => ({ ...current, [field]: value }));

  async function save(event: FormEvent) {
    event.preventDefault();
    setRefused(null);
    const changed = changedValues(record, values);
    if (Object.keys(changed).length === 0) {
      setProblem(t("nothingChanged"));
      return;
    }
    setProblem("");
    const answer = await control.review(
      record,
      bodyFor(record, "amend", reason, changed),
    );
    if (answer) setRefused(answer);
    else close();
  }

  return (
    <form className="review-form" onSubmit={(event) => void save(event)}>
      <div className="grid">
        <label>
          {t("fieldDate")}
          <input
            type="text"
            value={values.date}
            autoFocus
            autoComplete="off"
            placeholder="2026-03-15, 2026-03 or 2026-03-15T09:30"
            onChange={(event) => set("date")(event.target.value)}
          />
        </label>
        <label>
          {t("kind")}
          <KindSelect
            value={values.kind}
            kinds={control.eventKinds}
            onChange={set("kind")}
            t={t}
          />
        </label>
        <label>
          {t("fieldSubtype")}
          <input
            type="text"
            value={values.subtype}
            autoComplete="off"
            onChange={(event) => set("subtype")(event.target.value)}
          />
        </label>
      </div>
      <label>
        {t("fieldDescription")}
        <textarea
          rows={2}
          value={values.description}
          onChange={(event) => set("description")(event.target.value)}
        />
      </label>
      <label>
        {t("reasonLabel")}
        <input
          type="text"
          value={reason}
          autoComplete="off"
          placeholder={t("reasonHint")}
          onChange={(event) => setReason(event.target.value)}
        />
      </label>
      <p className="caption">{t("correctHelp")}</p>
      {problem ? (
        <p className="error" role="alert">
          {problem}
        </p>
      ) : null}
      {refused ? (
        <Refused title="correctionRefused" refusal={refused} t={t} />
      ) : null}
      <Actions
        mode="correct"
        busy={control.busy}
        cancel={close}
        submitLabel={t("saveCorrection")}
        t={t}
      />
    </form>
  );
}

function HideForm({
  record,
  control,
  close,
  t,
}: {
  record: TimelineRecord;
  control: TimelineControl;
  close: () => void;
  t: Translate;
}) {
  const [reason, setReason] = useState("");
  const [refused, setRefused] = useState<Refusal | null>(null);

  async function hide(event: FormEvent) {
    event.preventDefault();
    setRefused(null);
    const answer = await control.review(
      record,
      bodyFor(record, "hide", reason),
    );
    if (answer) setRefused(answer);
    else close();
  }

  return (
    <form className="review-form" onSubmit={(event) => void hide(event)}>
      <label>
        {t("reasonOptional")}
        <input
          type="text"
          value={reason}
          autoFocus
          autoComplete="off"
          placeholder={t("reasonHint")}
          onChange={(event) => setReason(event.target.value)}
        />
      </label>
      <p className="caption">{t("hideHelp")}</p>
      {refused ? (
        <Refused title="correctionRefused" refusal={refused} t={t} />
      ) : null}
      <Actions
        mode="hide"
        busy={control.busy}
        cancel={close}
        submitLabel={t("hideRecord")}
        t={t}
      />
    </form>
  );
}

// Correct and Hide of one record. A hidden record has no control. A record
// that review added is withdrawn from its unit.
// The timeline carries no correction numbers, so it offers no Restore and no
// Withdraw.
export function ReviewControls({
  record,
  control,
  t,
}: {
  record: TimelineRecord;
  control: TimelineControl;
  t: Translate;
}) {
  const [mode, setMode] = useState<Mode>(null);
  if (record.review === "hidden") return null;
  if (record.review === "added") {
    return <p className="caption">{t("addedByReview")}</p>;
  }
  const close = () => setMode(null);
  return (
    <div className="review">
      <div className="review-actions row tight">
        <button
          type="button"
          className="secondary"
          aria-expanded={mode === "correct"}
          onClick={() => setMode(mode === "correct" ? null : "correct")}
        >
          {t("correct")}
        </button>
        <button
          type="button"
          className="secondary"
          aria-expanded={mode === "hide"}
          onClick={() => setMode(mode === "hide" ? null : "hide")}
        >
          {t("hide")}
        </button>
      </div>
      {mode === "correct" ? (
        <CorrectForm record={record} control={control} close={close} t={t} />
      ) : null}
      {mode === "hide" ? (
        <HideForm record={record} control={control} close={close} t={t} />
      ) : null}
    </div>
  );
}
