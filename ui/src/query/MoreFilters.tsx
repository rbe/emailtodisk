import type { LookupOption } from "../api";
import type { Translate } from "../language";
import { valueName } from "../valueNames";
import {
  GRADES,
  type DateField,
  type Grade,
  type Grain,
  type QueryForm,
} from "./form";

// A group of boxes, one for each value that the server offers.
function Choices({
  legend,
  options,
  chosen,
  change,
  t,
}: {
  legend: string;
  options: LookupOption[];
  chosen: string[];
  change: (values: string[]) => void;
  t: Translate;
}) {
  if (options.length === 0) return null;
  return (
    <fieldset>
      <legend>{legend}</legend>
      <div className="row tight">
        {options.map((option) => (
          <label key={option.value}>
            <input
              type="checkbox"
              checked={chosen.includes(option.value)}
              onChange={(event) =>
                change(
                  event.target.checked
                    ? [...chosen, option.value]
                    : chosen.filter((value) => value !== option.value),
                )
              }
            />{" "}
            {valueName(option.value, t, option.label || option.value)}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

function Flag({
  label,
  checked,
  change,
}: {
  label: string;
  checked: boolean;
  change: (checked: boolean) => void;
}) {
  return (
    <label>
      <input
        type="checkbox"
        checked={checked}
        onChange={(event) => change(event.target.checked)}
      />{" "}
      {label}
    </label>
  );
}

// The filters that most questions leave empty. The kinds, sources, and
// registers are the lists of the server.
export function MoreFilters({
  form,
  grain,
  kinds,
  sources,
  registers,
  invalid,
  change,
  t,
}: {
  form: QueryForm;
  grain: Grain;
  kinds: LookupOption[];
  sources: LookupOption[];
  registers: LookupOption[];
  invalid: DateField | null;
  change: (fields: Partial<QueryForm>) => void;
  t: Translate;
}) {
  return (
    <details className="more-filters">
      <summary>{t("moreFilters")}</summary>
      <Choices
        legend={t("kindLegend")}
        options={kinds}
        chosen={form.kinds}
        change={(values) => change({ kinds: values })}
        t={t}
      />
      <Choices
        legend={t("sourceLegend")}
        options={sources}
        chosen={form.sourceKinds}
        change={(values) => change({ sourceKinds: values })}
        t={t}
      />
      {grain === "records" ? (
        <Choices
          legend={t("registerLegend")}
          options={registers}
          chosen={form.registers}
          change={(values) => change({ registers: values })}
          t={t}
        />
      ) : null}
      <div className="row tight">
        <Flag
          label={t("flagUnanswered")}
          checked={form.unanswered}
          change={(checked) => change({ unanswered: checked })}
        />
        <Flag
          label={t("flagSays")}
          checked={form.says}
          change={(checked) => change({ says: checked })}
        />
        <Flag
          label={t("flagUnresolved")}
          checked={form.unresolved}
          change={(checked) => change({ unresolved: checked })}
        />
        <Flag
          label={t("flagVerified")}
          checked={form.verified}
          change={(checked) => change({ verified: checked })}
        />
      </div>
      {form.unanswered ? (
        <div className="grid">
          <label>
            {t("labelGrade")}
            <select
              value={form.grade}
              onChange={(event) =>
                change({ grade: event.target.value as Grade })
              }
            >
              {GRADES.map((grade) => (
                <option key={grade} value={grade}>
                  {valueName(grade, t)}
                </option>
              ))}
            </select>
          </label>
          <label>
            {t("labelAsOf")}
            <input
              id="q-asOf"
              type="text"
              autoComplete="off"
              placeholder="2024-12-31"
              aria-invalid={invalid === "asOf" ? true : undefined}
              value={form.asOf}
              onChange={(event) => change({ asOf: event.target.value })}
            />
          </label>
        </div>
      ) : null}
    </details>
  );
}
