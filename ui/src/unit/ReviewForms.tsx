import { type FormEvent, useState } from "react";
import type { UnitCorrectionBody } from "../api";
import type { Translate } from "../language";
import { Refused } from "../timeline/Refused";
import type { Refusal } from "../timeline/useTimeline";
import { valueName } from "../valueNames";
import {
  type FieldSpec,
  type Values,
  changedValues,
  currentValues,
  hasListFields,
  hasStatedFields,
} from "./fields";
import type { ReviewSubject } from "./ReviewCard";

function Select({
  field,
  value,
  kinds,
  onChange,
  t,
}: {
  field: FieldSpec;
  value: string;
  kinds: string[];
  onChange: (value: string) => void;
  t: Translate;
}) {
  const listed = field.from === "kinds" ? kinds : [...(field.options ?? [])];
  const options =
    value && !listed.includes(value) ? [value, ...listed] : listed;
  return (
    <select
      value={value}
      onChange={(event) => onChange(event.target.value)}
      aria-label={t(field.label)}
    >
      {value ? null : <option value="">—</option>}
      {options.map((option) => (
        <option key={option} value={option}>
          {valueName(option, t)}
        </option>
      ))}
    </select>
  );
}

function Field({
  field,
  value,
  kinds,
  onChange,
  t,
}: {
  field: FieldSpec;
  value: string;
  kinds: string[];
  onChange: (value: string) => void;
  t: Translate;
}) {
  if (field.type === "select") {
    return (
      <label>
        {t(field.label)}
        <Select
          field={field}
          value={value}
          kinds={kinds}
          onChange={onChange}
          t={t}
        />
      </label>
    );
  }
  if (field.type === "textarea") {
    return (
      <label>
        {t(field.label)}
        <textarea
          rows={field.name === "gist" ? 4 : 2}
          value={value}
          onChange={(event) => onChange(event.target.value)}
        />
      </label>
    );
  }
  return (
    <label>
      {t(field.label)}
      <input
        type="text"
        value={value}
        autoComplete="off"
        placeholder={
          field.placeholder ??
          (field.type === "list" ? "name; name" : undefined)
        }
        onChange={(event) => onChange(event.target.value)}
      />
    </label>
  );
}

function bodyFor(
  subject: ReviewSubject,
  action: "amend" | "hide",
  reason: string,
  set?: Record<string, string | string[]>,
): UnitCorrectionBody {
  const body: UnitCorrectionBody = {
    path: subject.path,
    record: subject.kind,
    action,
  };
  if (subject.kind !== "gist") body.position = subject.ordinal ?? 0;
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

// Correct sends only the fields that the reader changed: the server refuses a
// no-op, and a field sent unchanged would be recorded as a claim the reader
// never made.
export function CorrectForm({
  subject,
  fields,
  kinds,
  busy,
  send,
  close,
  t,
}: {
  subject: ReviewSubject;
  fields: FieldSpec[];
  kinds: string[];
  busy: boolean;
  send: (body: UnitCorrectionBody) => Promise<Refusal | null>;
  close: () => void;
  t: Translate;
}) {
  const [values, setValues] = useState<Values>(
    currentValues(subject.record, fields),
  );
  const [reason, setReason] = useState("");
  const [problem, setProblem] = useState("");
  const [refused, setRefused] = useState<Refusal | null>(null);
  const wide = fields.filter((field) => field.type === "textarea");
  const narrow = fields.filter((field) => field.type !== "textarea");
  const field = (spec: FieldSpec) => (
    <Field
      key={spec.name}
      field={spec}
      value={values[spec.name] ?? ""}
      kinds={kinds}
      onChange={(value) =>
        setValues((current) => ({ ...current, [spec.name]: value }))
      }
      t={t}
    />
  );

  async function save(event: FormEvent) {
    event.preventDefault();
    setRefused(null);
    const set = changedValues(fields, subject.record, values);
    if (Object.keys(set).length === 0) {
      setProblem(t("nothingChanged"));
      return;
    }
    setProblem("");
    const answer = await send(bodyFor(subject, "amend", reason, set));
    if (answer) setRefused(answer);
    else close();
  }

  const hints = [
    t("correctHelpUnit"),
    hasListFields(fields) ? t("namesHint") : "",
    hasStatedFields(fields) ? t("statedHint") : "",
  ]
    .filter(Boolean)
    .join(" ");
  return (
    <form className="review-form" onSubmit={(event) => void save(event)}>
      {wide.map(field)}
      {narrow.length > 0 ? (
        <div className="grid">{narrow.map(field)}</div>
      ) : null}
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
      <p className="caption">{hints}</p>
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
        busy={busy}
        cancel={close}
        submitLabel={t("saveCorrection")}
        t={t}
      />
    </form>
  );
}

export function HideForm({
  subject,
  busy,
  send,
  close,
  t,
}: {
  subject: ReviewSubject;
  busy: boolean;
  send: (body: UnitCorrectionBody) => Promise<Refusal | null>;
  close: () => void;
  t: Translate;
}) {
  const [reason, setReason] = useState("");
  const [refused, setRefused] = useState<Refusal | null>(null);

  async function hide(event: FormEvent) {
    event.preventDefault();
    setRefused(null);
    const answer = await send(bodyFor(subject, "hide", reason));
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
        busy={busy}
        cancel={close}
        submitLabel={t("hideRecord")}
        t={t}
      />
    </form>
  );
}
