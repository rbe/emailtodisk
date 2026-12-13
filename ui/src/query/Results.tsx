import type { QueryAnswer } from "../api";
import { Failed } from "../Failed";
import type { Translate } from "../language";
import { PAGE, type Grain } from "./form";
import { RecordHit } from "./RecordHit";
import { RefusedSection } from "./RefusedSection";
import { statementLines } from "./statements";
import { unitHeading } from "./hitText";
import { UnitHit } from "./UnitHit";
import type { AnswerState } from "./useQueryPage";

// A question of records, of when they were said, or of obligations is
// answered with records. The server says so with these fields.
function asksRecords(answer: QueryAnswer): boolean {
  return Boolean(
    answer.role_coverage ||
    answer.said_at_unknown != null ||
    answer.minimum_grade != null,
  );
}

function metaText(answer: QueryAnswer, grain: Grain, t: Translate): string {
  const units = answer.units ?? [];
  const offset = answer.offset ?? 0;
  const found = answer.matched_units;
  const range = { from: offset + 1, to: offset + units.length };
  const records = grain === "records";
  const base = found
    ? t(records ? "metaRecords" : "metaUnits", {
        found: records ? (answer.matched_records ?? 0) : found,
        shown: units.length,
        ...range,
      })
    : t(records ? "metaRecordsNone" : "metaUnitsNone");
  const notes = (answer.notes ?? []).filter(Boolean).join(" ");
  return notes ? `${base} - ${notes}` : base;
}

function Pager({
  answer,
  offset,
  page,
  t,
}: {
  answer: QueryAnswer;
  offset: number;
  page: (offset: number) => void;
  t: Translate;
}) {
  const shown = (answer.units ?? []).length;
  if (answer.matched_units <= PAGE && offset === 0) return null;
  return (
    <div className="row tight">
      <button
        type="button"
        className="secondary"
        disabled={offset === 0}
        onClick={() => page(Math.max(0, offset - PAGE))}
      >
        {t("previousPage")}
      </button>
      <button
        type="button"
        className="secondary"
        disabled={offset + shown >= answer.matched_units}
        onClick={() => page(offset + PAGE)}
      >
        {t("nextPage")}
      </button>
    </div>
  );
}

function Hits({
  answer,
  grain,
  t,
}: {
  answer: QueryAnswer;
  grain: Grain;
  t: Translate;
}) {
  const units = answer.units ?? [];
  if (grain === "records") {
    const rows = units.flatMap((unit) =>
      (unit.records ?? []).map((record) => ({ unit, record })),
    );
    if (rows.length === 0) return <p className="muted">{t("noRecordHits")}</p>;
    return (
      <>
        {rows.map(({ unit, record }, position) => (
          <RecordHit
            key={`${unit.path}#${record.ordinal ?? position}`}
            record={record}
            path={unit.path}
            unitName={unitHeading(unit, t)}
            withQuote={Boolean(answer.role_coverage)}
            t={t}
          />
        ))}
      </>
    );
  }
  if (units.length === 0) return <p className="muted">{t("noHits")}</p>;
  return (
    <>
      {units.map((unit) => (
        <UnitHit
          key={unit.path}
          unit={unit}
          withRecords={asksRecords(answer)}
          t={t}
        />
      ))}
    </>
  );
}

// The answer of the server: how many it found, what it could not see, the
// hits, and the obligations that a refusal closed.
function Answer({
  answer,
  grain,
  offset,
  page,
  t,
}: {
  answer: QueryAnswer;
  grain: Grain;
  offset: number;
  page: (offset: number) => void;
  t: Translate;
}) {
  const coverage = statementLines(answer, t);
  return (
    <>
      <p className="caption" role="status">
        {metaText(answer, grain, t)}
      </p>
      {coverage.length ? (
        <ul className="caption coverage" aria-label={t("coverage")}>
          {coverage.map((line, position) => (
            <li key={position}>{line}</li>
          ))}
        </ul>
      ) : null}
      <Pager answer={answer} offset={offset} page={page} t={t} />
      <div className="results">
        <Hits answer={answer} grain={grain} t={t} />
        <RefusedSection answer={answer} t={t} />
      </div>
    </>
  );
}

export function Results({
  state,
  page,
  reload,
  t,
}: {
  state: AnswerState;
  page: (offset: number) => void;
  reload: () => void;
  t: Translate;
}) {
  if (state.phase === "loading") {
    return <p role="status">{t("loadingQuery")}</p>;
  }
  if (state.phase === "failed") {
    return (
      <Failed
        title="queryErrorTitle"
        status={state.status}
        message={state.message}
        reload={reload}
        t={t}
        level={2}
      />
    );
  }
  return (
    <Answer
      answer={state.answer}
      grain={state.grain}
      offset={state.offset}
      page={page}
      t={t}
    />
  );
}
