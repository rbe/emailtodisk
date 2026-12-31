import { type FormEvent, useEffect } from "react";
import type { Translate } from "../language";
import { GRAINS, type DateField, type Grain, refusalText } from "./form";
import { GroupFilter } from "./GroupFilter";
import { MoreFilters } from "./MoreFilters";
import { NameField } from "./NameField";
import { PersonPicker } from "./PersonPicker";
import { SavedQueries } from "./SavedQueries";
import type { QueryControl } from "./useQueryPage";

const GRAIN_LABEL = {
  documents: "grainDocuments",
  records: "grainRecords",
  knowledge: "grainKnowledge",
} as const;

function GrainButtons({
  grain,
  choose,
  t,
}: {
  grain: Grain;
  choose: (grain: Grain) => void;
  t: Translate;
}) {
  return (
    <div className="row tight" role="group" aria-label={t("browse")}>
      {GRAINS.map((item) => (
        <button
          key={item}
          type="button"
          className="secondary"
          aria-pressed={grain === item}
          onClick={() => choose(item)}
        >
          {t(GRAIN_LABEL[item])}
        </button>
      ))}
    </div>
  );
}

// A date field. The field that the page refused is marked as invalid, and
// the reader reaches it with the keyboard.
function DateInput({
  field,
  label,
  value,
  invalid,
  onChange,
}: {
  field: DateField;
  label: string;
  value: string;
  invalid: DateField | null;
  onChange: (value: string) => void;
}) {
  return (
    <label>
      {label}
      <input
        id={`q-${field}`}
        type="text"
        autoComplete="off"
        placeholder="2024-03"
        aria-invalid={invalid === field ? true : undefined}
        value={value}
        onChange={(event) => onChange(event.target.value)}
      />
    </label>
  );
}

// The form: the text, the dates, the person, the roles of a record, and the
// filters that most questions leave empty.
export function SearchForm({
  control,
  copiesHidden,
  t,
}: {
  control: QueryControl;
  copiesHidden: number;
  t: Translate;
}) {
  const { form, refusal, people, lookups, change } = control;
  const invalid = refusal ? refusal.field : null;

  useEffect(() => {
    if (refusal) document.getElementById(`q-${refusal.field}`)?.focus();
  }, [refusal]);

  function submit(event: FormEvent) {
    event.preventDefault();
    control.submit();
  }

  return (
    <>
      <GrainButtons grain={control.grain} choose={control.chooseGrain} t={t} />
      <form className="query-form" onSubmit={submit}>
        <label>
          {t("queryText")}
          <input
            type="search"
            autoComplete="off"
            value={form.text}
            onChange={(event) => change({ text: event.target.value })}
          />
        </label>
        <div className="grid">
          <DateInput
            field="since"
            label={t("labelSince")}
            value={form.since}
            invalid={invalid}
            onChange={(value) => change({ since: value })}
          />
          <DateInput
            field="until"
            label={t("labelUntil")}
            value={form.until}
            invalid={invalid}
            onChange={(value) => change({ until: value })}
          />
        </div>
        <PersonPicker form={form} people={people} change={change} t={t} />
        <GroupFilter
          form={form}
          groupNames={control.groupNames}
          change={change}
          t={t}
        />
        <fieldset className="picker said-picker">
          <legend>{t("saidLegend")}</legend>
          <p className="caption">{t("saidHelp")}</p>
          <NameField
            label={t("labelSaidBy")}
            value={form.saidBy}
            people={people}
            placeholder={t("namePlaceholder")}
            onChange={(value) => change({ saidBy: value })}
            t={t}
          />
          <NameField
            label={t("labelSaidTo")}
            value={form.saidTo}
            people={people}
            placeholder={t("namePlaceholder")}
            onChange={(value) => change({ saidTo: value })}
            t={t}
          />
          <NameField
            label={t("labelAbout")}
            value={form.about}
            people={people}
            placeholder={t("namePlaceholder")}
            onChange={(value) => change({ about: value })}
            t={t}
          />
          <div className="grid">
            <DateInput
              field="saidSince"
              label={t("labelSaidSince")}
              value={form.saidSince}
              invalid={invalid}
              onChange={(value) => change({ saidSince: value })}
            />
            <DateInput
              field="saidUntil"
              label={t("labelSaidUntil")}
              value={form.saidUntil}
              invalid={invalid}
              onChange={(value) => change({ saidUntil: value })}
            />
          </div>
          <div className="row tight">
            <label>
              <input
                type="checkbox"
                checked={form.withCopies}
                onChange={(event) =>
                  change({ withCopies: event.target.checked })
                }
              />{" "}
              {t("showQuotedCopies")}
            </label>
            {copiesHidden ? (
              <span className="caption">
                {t("copiesHidden", { count: copiesHidden })}
              </span>
            ) : null}
          </div>
        </fieldset>
        <MoreFilters
          form={form}
          grain={control.grain}
          kinds={lookups?.event_kinds ?? []}
          sources={lookups?.source_kinds ?? []}
          registers={lookups?.registers ?? []}
          invalid={invalid}
          change={change}
          t={t}
        />
        {refusal ? (
          <p className="error" role="alert">
            {refusalText(refusal, t)}
          </p>
        ) : null}
        <div className="row tight">
          <button type="submit">{t("runQuery")}</button>
        </div>
        <SavedQueries control={control} t={t} />
      </form>
    </>
  );
}
